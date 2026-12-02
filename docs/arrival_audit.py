# Run from wilcoatc/atc/:  python3 ../../docs/arrival_audit.py
# Static audit of every ControllerBrain member that ArrivalWatch uses: writes, logging, traffic reads,
# and whether each call site uses the return value. Follows calls between brain methods.
# Limit: it cannot see writes through getattr/setattr or through aliases.
import ast,sys,collections
src=open('controller.py').read(); tree=ast.parse(src)
cls=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ControllerBrain'][0]
M={n.name:n for n in cls.body if isinstance(n,ast.FunctionDef)}
MUT={'append','add','pop','clear','update','setdefault','extend','remove','discard','insert','sort'}
def root(n):
    while isinstance(n,(ast.Attribute,ast.Subscript)): n=n.value
    return n.id if isinstance(n,ast.Name) else None
def direct(fn):
    w=set();m=set();calls=set();eff=set()
    for n in ast.walk(fn):
        tg=[]
        if isinstance(n,ast.Assign): tg=n.targets
        elif isinstance(n,(ast.AugAssign,ast.AnnAssign)): tg=[n.target]
        for t in tg:
            for x in ast.walk(t):
                if isinstance(x,(ast.Attribute,ast.Subscript)):
                    r=root(x)
                    if r and r!='_': w.add(r+'.'+(x.attr if isinstance(x,ast.Attribute) else '[]')); break
        if isinstance(n,ast.Call):
            f=n.func
            if isinstance(f,ast.Attribute):
                if f.attr in MUT and root(f.value) in ('self',)+tuple(a.arg for a in fn.args.args[1:]) and isinstance(f.value,ast.Attribute):
                    m.add(root(f.value)+'.'+f.value.attr+'.'+f.attr)
                if isinstance(f.value,ast.Name) and f.value.id=='self': calls.add(f.attr)
                if isinstance(f.value,ast.Name) and f.value.id=='time': eff.add('clock')
            if isinstance(f,ast.Name) and f.id in('decision',): eff.add('log')
        if isinstance(n,ast.Attribute) and n.attr=='traffic' and root(n)=='self': eff.add('traffic')
    return w,m,calls,eff
D={k:direct(v) for k,v in M.items()}
def trans(name,seen=None):
    seen=seen if seen is not None else set()
    if name in seen or name not in D: return set(),set(),set()
    seen.add(name); w,m,c,e=D[name]; W=set(w);Mm=set(m);E=set(e)
    for x in c:
        a,b,d=trans(x,seen); W|=a;Mm|=b;E|=d
    return W,Mm,E
# usage in arrival.py
a=ast.parse(open('arrival.py').read())
par={}
for n in ast.walk(a):
    for c in ast.iter_child_nodes(n): par[c]=n
use=collections.defaultdict(lambda:[0,0,0]) # calls, discarded, used
attrs=collections.Counter()
for n in ast.walk(a):
    if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Attribute) and n.value.attr=='brain' and isinstance(n.value.value,ast.Name) and n.value.value.id=='self':
        p=par.get(n)
        if isinstance(p,ast.Call) and p.func is n:
            u=use[n.attr]; u[0]+=1
            u[1 if isinstance(par.get(p),ast.Expr) else 2]+=1
        else: attrs[n.attr]+=1
names=sorted(set(use)|set(attrs))
for nm in names:
    if nm in use:
        c,d,u=use[nm]
        if nm in M:
            W,Mm,E=trans(nm); 
            print(f"{nm:22} METHOD calls={c} discarded={d} used={u} | writes={sorted(W)[:6]} mut={sorted(Mm)[:4]} eff={sorted(E)}")
        else: print(f"{nm:22} CALL-NOT-A-METHOD-OF-BRAIN calls={c}")
    else:
        print(f"{nm:22} ATTR reads={attrs[nm]}")
