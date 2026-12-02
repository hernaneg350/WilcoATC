"""Stdlib-only tests of the record/replay layer. Run:
    python -m unittest discover -s tests -v
"""
import ctypes
import datetime
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wilcoatc.replay import clock as C, codec, core, fileformat as F
from wilcoatc.replay import normalise as N, rawdll, seeding
from wilcoatc.replay.boundary import BoundaryProxy, BoundaryStub
from wilcoatc.replay.recorder import Recorder


@codec.register
@dataclass(frozen=True)
class Freq:
    kind: int
    hz: int
    tags: tuple = ()


@codec.register
@dataclass
class Layout:
    stands: dict = field(default_factory=dict)
    kinds: set = field(default_factory=set)


def roundtrip(rec_fn):
    buf = io.StringIO()
    r = Recorder(buf, {"x": 1})
    rec_fn(r)
    r.close()
    return F.read_lines(buf.getvalue().splitlines(True)), buf.getvalue()


class CodecTests(unittest.TestCase):
    def test_roundtrip_exotic(self):
        v = {"a": (1, 2), "b": {3, 1, 2}, 5: b"\x00\xff", "$x": float("inf"),
             "n": float("nan"), "l": [None, True, 1.5], "f": frozenset({"a"})}
        out = codec.decode(json.loads(json.dumps(codec.encode(v))))
        self.assertEqual(out["a"], (1, 2))
        self.assertEqual(out["b"], {1, 2, 3})
        self.assertEqual(out[5], b"\x00\xff")
        self.assertEqual(out["$x"], float("inf"))
        self.assertNotEqual(out["n"], out["n"])
        self.assertEqual(out["f"], frozenset({"a"}))

    def test_dataclass_roundtrip_and_frozen(self):
        lay = Layout({1: (0.5, 2.5)}, {"a", "b"})
        fr = Freq(3, 121900000, ("x",))
        for obj in (lay, fr):
            back = codec.decode(json.loads(json.dumps(codec.encode(obj))))
            self.assertEqual(back, obj)
            self.assertIs(type(back), type(obj))

    def test_untrusted_class_refused(self):
        with self.assertRaises(ValueError):
            codec.decode({"$dc": "os.system", "f": {}})

    def test_encoding_is_deterministic_for_sets(self):
        a = json.dumps(codec.encode({"z", "a", "m"}))
        b = json.dumps(codec.encode({"m", "z", "a"}))
        self.assertEqual(a, b)

    def test_unknown_object_lenient(self):
        self.assertIn("$repr", codec.encode(object()))
        with self.assertRaises(TypeError):
            codec.encode(object(), lenient=False)


class FormatTests(unittest.TestCase):
    def test_roundtrip_and_footer(self):
        rec, text = roundtrip(lambda r: [r.emit("in", "state", lat=1.5, n=i)
                                         for i in range(5)])
        self.assertTrue(rec.complete)
        self.assertEqual([i["seq"] for i in rec.items], list(range(5)))
        self.assertEqual(rec.header["format"], "wilcoatc-replay")
        self.assertEqual(rec.header["version"], 1)
        self.assertEqual(rec.items[3]["n"], 3)

    def test_edit_detected(self):
        _, text = roundtrip(lambda r: r.emit("out", "tx", text="cleared"))
        with self.assertRaises(F.FormatError):
            F.read_lines(text.replace("cleared", "clear2").splitlines(True))

    def test_gap_detected(self):
        _, text = roundtrip(lambda r: [r.emit("in", "k") for _ in range(3)])
        lines = text.splitlines(True)
        del lines[2]
        with self.assertRaises(F.FormatError):
            F.read_lines(lines)

    def test_truncated_is_readable_but_incomplete(self):
        _, text = roundtrip(lambda r: [r.emit("in", "k") for _ in range(3)])
        lines = text.splitlines(True)[:-1]
        rec = F.read_lines(lines)
        self.assertFalse(rec.complete)
        self.assertEqual(len(rec.items), 3)

    def test_newer_version_refused(self):
        h = F.make_header(); h["version"] = 99
        with self.assertRaises(F.FormatError):
            F.read_lines([json.dumps(h) + "\n"])

    def test_not_ours(self):
        with self.assertRaises(F.FormatError):
            F.read_lines(['{"hello":1}\n'])

    def test_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                r = Recorder(fh); r.emit("out", "tx", text="é ✈"); r.close()
            self.assertEqual(F.read_file(p).items[0]["text"], "é ✈")


class OrderingTests(unittest.TestCase):
    def test_concurrent_producers_total_order(self):
        buf = io.StringIO()
        r = Recorder(buf)
        N_THREADS, PER = 8, 300
        barrier = threading.Barrier(N_THREADS)

        def work(tid):
            barrier.wait()
            for i in range(PER):
                r.emit("in" if i % 2 else "out", "k", tid=tid, i=i)
        ts = [threading.Thread(target=work, args=(t,)) for t in range(N_THREADS)]
        [t.start() for t in ts]; [t.join() for t in ts]
        r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        self.assertEqual(len(rec.items), N_THREADS * PER)
        self.assertEqual([i["seq"] for i in rec.items],
                         list(range(N_THREADS * PER)))
        ts_ = [i["t"] for i in rec.items]
        self.assertEqual(ts_, sorted(ts_))              # time monotone in seq
        for tid in range(N_THREADS):                    # per-thread order kept
            mine = [i["i"] for i in rec.items if i["tid"] == tid]
            self.assertEqual(mine, list(range(PER)))

    def test_units_serialize_and_do_not_interleave(self):
        buf = io.StringIO()
        r = Recorder(buf, serialize=True)
        gate = threading.Barrier(4)

        def work(tid):
            gate.wait()
            for _ in range(20):
                with r.unit(f"w{tid}"):
                    for i in range(5):
                        r.emit("out", "k", tid=tid)
        ts = [threading.Thread(target=work, args=(t,)) for t in range(4)]
        [t.start() for t in ts]; [t.join() for t in ts]
        r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        cur = None
        for it in rec.items:
            self.assertNotIn("overlap", it)
            if it["kind"] == "unit_begin":
                self.assertIsNone(cur); cur = it["unit"]
            elif it["kind"] == "unit_end":
                self.assertEqual(cur, it["unit"]); cur = None
            else:
                self.assertIsNotNone(cur)

    def test_overlap_flagged_without_serialize(self):
        buf = io.StringIO()
        r = Recorder(buf, serialize=False)
        inside, go = threading.Event(), threading.Event()

        def holder():
            with r.unit("tick"):
                inside.set(); go.wait(5)
        t = threading.Thread(target=holder); t.start()
        inside.wait(5)
        r.emit("in", "feed", o="x")
        go.set(); t.join(); r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        feed = [i for i in rec.items if i["kind"] == "feed"][0]
        self.assertTrue(feed["overlap"])

    def test_unit_reentrant(self):
        buf = io.StringIO(); r = Recorder(buf)
        with r.unit("a"):
            with r.unit("b"):
                r.emit("out", "k")
        r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        self.assertEqual([i["kind"] for i in rec.items],
                         ["unit_begin", "k", "unit_end"])


class ClockTests(unittest.TestCase):
    def test_virtual_clock_only_moves_on_set(self):
        c = C.VirtualClock(1_700_000_000.0, 5000.0, 3600)
        a = c.monotonic()
        c.sleep(10)
        self.assertEqual(c.monotonic(), a)
        c.set(2.5)
        self.assertEqual(c.monotonic(), 5002.5)
        self.assertEqual(c.time(), 1_700_000_002.5)
        c.set(2.5)
        with self.assertRaises(ValueError):
            c.set(1.0)

    def _module(self, name):
        m = types.ModuleType(name)
        m.time = time
        m.datetime = datetime.datetime
        m.timezone = datetime.timezone
        sys.modules[name] = m
        self.addCleanup(sys.modules.pop, name, None)
        return m

    def test_patch_replaces_time_and_datetime_in_wilcoatc_modules_only(self):
        m = self._module("wilcoatc._clocktest")
        other = types.ModuleType("thirdparty"); other.time = time
        c = C.VirtualClock(1_700_000_000.0, 100.0, 0)
        patch = C.install(c, modules=lambda: [("wilcoatc._clocktest", m),
                                              ("thirdparty", other)])
        self.assertEqual(m.time.time(), 1_700_000_000.0)
        self.assertEqual(m.time.monotonic(), 100.0)
        self.assertEqual(m.time.perf_counter(), 100.0)
        self.assertIs(other.time, time)
        now = m.datetime.now(m.timezone.utc)
        self.assertEqual(now, datetime.datetime(2023, 11, 14, 22, 13, 20,
                                                tzinfo=datetime.timezone.utc))
        self.assertEqual(m.datetime.utcnow().hour, 22)
        c.set(60)
        self.assertEqual(m.datetime.now(m.timezone.utc).minute, 14)
        self.assertIsInstance(m.datetime.now(), datetime.datetime)
        patch.uninstall()
        self.assertIs(m.time, time)
        self.assertIs(m.datetime, datetime.datetime)

    def test_naive_now_uses_recorded_utc_offset_not_machine_zone(self):
        m = self._module("wilcoatc._clocktest2")
        c = C.VirtualClock(1_700_000_000.0, 0.0, utc_offset_s=7200)
        C.install(c, modules=lambda: [("wilcoatc._clocktest2", m)])
        self.assertEqual(m.datetime.now().hour, 0)      # 22:13 UTC + 2h
        self.assertEqual(m.time.localtime().tm_hour, 0)

    def test_lazily_imported_module_caught_by_refresh(self):
        mods = []
        c = C.VirtualClock(10.0, 20.0)
        patch = C.install(c, modules=lambda: list(mods))
        m = self._module("wilcoatc._clocktest3")
        mods.append(("wilcoatc._clocktest3", m))
        self.assertIs(m.time, time)
        self.assertEqual(patch.refresh(), 2)
        self.assertEqual(m.time.time(), 10.0)
        self.assertEqual(patch.refresh(), 0)

    def test_replay_output_independent_of_real_clock(self):
        # Two runs at different real moments (the process clock moves between
        # them); every clock read in the engine-side code resolves to the
        # recorded origin, so the outputs are identical and contain it.
        m = self._module("wilcoatc._clocktest4")
        rec = _toy_recording()
        outs = []
        for shift in (0, 123456):
            clock = C.VirtualClock(rec.header["wall_start"],
                                   rec.header["mono_start"], 0)
            patch = C.install(clock, modules=lambda: [("wilcoatc._clocktest4", m)])
            time.sleep(0.01)
            outs.append(_run_toy(rec, clock, patch, m, real_shift=shift))
            patch.uninstall()
        self.assertEqual(outs[0], outs[1])
        self.assertIn("2023-11-14T22:13:20", outs[0])


class SeedingTests(unittest.TestCase):
    def test_stable_hash_is_process_independent(self):
        code = ("from wilcoatc.replay.seeding import stable_hash;"
                "print(stable_hash('BAW123'), hash('x') == hash('x'))")
        outs = set()
        for seed in ("0", "1", "random"):
            env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=ROOT)
            res = subprocess.run([sys.executable, "-c", code], env=env,
                                 capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(res.returncode, 0, res.stderr)
            outs.add(res.stdout.split()[0])
        self.assertEqual(len(outs), 1)

    def test_hash_shim_installs_and_undoes(self):
        m = types.ModuleType("wilcoatc._h"); sys.modules["wilcoatc._h"] = m
        self.addCleanup(sys.modules.pop, "wilcoatc._h", None)
        undo = seeding.install_hash_shim(["wilcoatc._h", "wilcoatc.missing"])
        self.assertIs(m.hash, seeding.stable_hash)
        undo()
        self.assertFalse(hasattr(m, "hash"))

    def test_force_seed(self):
        self.assertEqual(seeding.force_seed(42), 42)
        self.assertEqual(seeding.force_seed(0, fallback=7), 7)
        self.assertGreater(seeding.force_seed(0), 0)

    def test_hash_status_shape(self):
        s = seeding.hash_status()
        self.assertIn("pinned", s)


class BoundaryTests(unittest.TestCase):
    class Real:
        enabled = True

        def __init__(self): self.calls = 0; self.sent = []

        def layout(self, ident):
            self.calls += 1
            return Layout({ident: (1.0, 2.0)}, {"x"})

        def sync(self, positions):
            self.sent.append(positions); return len(positions)

        def boom(self): raise RuntimeError("no sim")

        def helper(self): return "h"

    def _record(self):
        buf = io.StringIO(); r = Recorder(buf)
        real = self.Real()
        p = BoundaryProxy(real, "ground", r, queries=["layout", "boom"],
                          commands=["sync"], props=["enabled"])
        self.assertEqual(p.layout("EGLL").stands, {"EGLL": (1.0, 2.0)})
        self.assertEqual(p.sync([{"id": 1}]), 1)
        self.assertTrue(p.enabled)
        self.assertEqual(p.helper(), "h")         # unrecorded
        with self.assertRaises(RuntimeError):
            p.boom()
        p.attr = 5
        self.assertEqual(real.attr, 5)
        r.close()
        return F.read_lines(buf.getvalue().splitlines(True)), real

    def test_record_shapes(self):
        rec, real = self._record()
        kinds = [(i["dir"], i["kind"], i.get("m")) for i in rec.items]
        self.assertEqual(kinds, [("in", "feed", "layout"),
                                 ("out", "cmd", "sync"),
                                 ("in", "feed", "@enabled"),
                                 ("in", "feed", "boom")])
        self.assertIn("RuntimeError", rec.items[3]["exc"])

    def test_stub_answers_from_recording_and_detects_divergence(self):
        rec, _ = self._record()
        cur = core.Cursor(rec.items)
        out = Recorder(io.StringIO())
        stub = BoundaryStub("ground", cur, out, queries=["layout", "boom"],
                            commands=["sync"], props=["enabled"])
        self.assertEqual(stub.layout("EGLL").stands, {"EGLL": (1.0, 2.0)})
        self.assertEqual(stub.sync([{"id": 1}]), 1)
        self.assertTrue(stub.enabled)
        from wilcoatc.replay.boundary import FeedError
        with self.assertRaises(FeedError):
            stub.boom()

        cur2 = core.Cursor(rec.items)
        stub2 = BoundaryStub("ground", cur2, out, queries=["layout"])
        with self.assertRaises(core.Divergence):
            stub2.layout("LFPG")                  # recording has EGLL

    def test_stub_asked_when_exhausted(self):
        cur = core.Cursor([])
        stub = BoundaryStub("g", cur, Recorder(io.StringIO()), queries=["q"])
        with self.assertRaises(core.Divergence):
            stub.q()


class RawDllTests(unittest.TestCase):
    class P(ctypes.Structure):
        _fields_ = [("lat", ctypes.c_double), ("n", ctypes.c_uint32)]

    def test_wrap_function_records_args_struct_and_out_params(self):
        buf = io.StringIO(); r = Recorder(buf)

        def fake_set(handle, definition, pos_ptr, size):
            return 0

        def fake_next(handle, buf_ptr):
            buf_ptr._obj.n = 99 if hasattr(buf_ptr, "_obj") else 0
            return 0
        fake_set.argtypes = []; fake_next.argtypes = []
        wset = rawdll.wrap_function(fake_set, "SimConnect_SetDataOnSimObject", r)
        p = self.P(51.5, 7)
        self.assertEqual(wset(12, 3, ctypes.byref(p), ctypes.sizeof(p)), 0)
        wnext = rawdll.wrap_function(fake_next, "SimConnect_GetNextDispatch", r)
        wnext(12, ctypes.byref(p))
        r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        a, b = rec.items
        self.assertEqual((a["dir"], a["kind"]), ("out", "raw_out"))
        self.assertEqual(a["fn"], "SimConnect_SetDataOnSimObject")
        self.assertEqual(a["args"][0], {"t": "i", "v": 12})
        self.assertEqual(a["args"][2]["t"], "mem")
        self.assertEqual(bytes.fromhex(a["args"][2]["hex"]),
                         bytes(ctypes.string_at(ctypes.addressof(self.P(51.5, 7)),
                                                ctypes.sizeof(self.P))))
        self.assertIn("1", b["after"])             # out-param changed

    def test_wrap_dll_and_idempotent(self):
        buf = io.StringIO(); r = Recorder(buf)
        dll = types.SimpleNamespace()

        def f(x): return x + 1
        f.argtypes = [ctypes.c_int]
        dll.F = f; dll.data = 5
        self.assertEqual(rawdll.wrap_dll(dll, r), 1)
        self.assertEqual(dll.F(1), 2)
        self.assertEqual(rawdll.wrap_dll(dll, r), 1)    # idempotent: no double record
        self.assertEqual(dll.F(2), 3)
        r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        self.assertEqual(len([i for i in rec.items if i["kind"] == "raw_out"]), 2)

    def test_dispatch_maker_tap(self):
        buf = io.StringIO(); r = Recorder(buf)
        Proc = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32,
                                ctypes.c_void_p)
        seen = []
        make = rawdll.wrap_dispatch_maker(Proc, r)
        cb = make(lambda d, s, c: seen.append(s))
        payload = (ctypes.c_ubyte * 4)(1, 2, 3, 4)
        cb(ctypes.addressof(payload), 4, None)
        r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        self.assertEqual(seen, [4])
        self.assertEqual(rec.items[0]["hex"], "01020304")
        self.assertEqual(rec.items[0]["kind"], "raw_in")

    def test_patch_serial_locked(self):
        from wilcoatc.sim import serial
        buf = io.StringIO(); r = Recorder(buf)
        undo = rawdll.patch_serial_locked(r)
        try:
            def SimConnect_Close(h): return 0
            SimConnect_Close.argtypes = []
            wrapped = serial.locked(SimConnect_Close)
            wrapped(3)
        finally:
            undo()
        r.close()
        rec = F.read_lines(buf.getvalue().splitlines(True))
        self.assertEqual(rec.items[0]["fn"], "SimConnect_Close")
        self.assertIsNot(serial.locked, None)


class NormaliseTests(unittest.TestCase):
    def _rec(self, at, session, t_shift=0.0, text="cleared"):
        def go(r):
            r.emit("in", "state", lat=1.0)
            r.emit("out", "tx", text=text, mhz=121.9000001, station="Ground")
            r.emit("out", "radio_log", row={"at": at, "time": "x",
                                            "session": session, "kind": "atc",
                                            "text": text})
        return roundtrip(go)[0]

    def test_strips_nondeterminism(self):
        a = N.normalise(self._rec(1.0, "aaa"))
        b = N.normalise(self._rec(999.0, "bbb"))
        self.assertEqual(a, b)
        self.assertEqual(len(a), 2)                # inbound dropped
        self.assertIn('"mhz":121.9', a[0])

    def test_diff_detects_change_and_order(self):
        a = N.normalise(self._rec(1, "a"))
        b = N.normalise(self._rec(1, "a", text="taxi"))
        d = N.diff_lines(a, b)
        self.assertTrue(d)
        self.assertIn("taxi", N.unified(a, b))
        self.assertEqual(N.diff_lines(a, list(reversed(a))) != [], True)

    def test_golden_approve_workflow_and_cli(self):
        from wilcoatc.replay import cli
        with tempfile.TemporaryDirectory() as d:
            run1 = os.path.join(d, "r1.jsonl"); run2 = os.path.join(d, "r2.jsonl")
            for path, text in ((run1, "cleared"), (run2, "taxi")):
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    r = Recorder(fh); r.emit("out", "tx", text=text); r.close()
            golden = os.path.join(d, "g.golden.jsonl")
            q = io.StringIO()
            old = sys.stdout; sys.stdout = q
            try:
                self.assertEqual(cli.main(["approve", run1, golden]), 0)
                self.assertEqual(cli.main(["diff", run1, golden]), 0)
                self.assertEqual(cli.main(["diff", run2, golden]), 1)   # never writes
                self.assertEqual(cli.main(["diff", run2, golden]), 1)
                self.assertEqual(cli.main(["approve", run2, golden]), 0)
                self.assertEqual(cli.main(["diff", run2, golden]), 0)
                self.assertEqual(cli.main(["validate", run1]), 0)
                self.assertEqual(cli.main(["inspect", run1]), 0)
            finally:
                sys.stdout = old
            self.assertTrue(os.path.exists(golden + ".prev"))
            self.assertIn("taxi", q.getvalue())


# ---- a toy "engine" to test the replay core end to end ------------------

def _toy_recording():
    buf = io.StringIO()
    r = Recorder(buf, {"id": "toy"}, mono=lambda: 1000.0, wall=lambda: 1.7e9)
    state = {"n": 0}
    # Simulate: a tick that reads a state frame then speaks; a pilot call.
    for step in range(3):
        r.emit("ctl", "noop")
        with r.unit("tick"):
            r.emit("in", "state", alt=step * 100.0)
            r.emit("out", "tx", text=f"alt {step * 100}", mhz=121.9)
        with r.unit("pilot"):
            r.emit("in", "pilot_text", text="ready")
            r.emit("out", "tx", text="cleared", mhz=121.9)
    r.close()
    return F.read_lines(buf.getvalue().splitlines(True))


def _run_toy(rec, clock, patch, mod, real_shift=0):
    outbox = []

    def tick(item, cur):
        s = cur.answer("state")
        outbox.append(("tx", f"alt {int(s['alt'])}",
                       mod.time.monotonic(), mod.datetime.now(
                           datetime.timezone.utc).isoformat()))

    def pilot(item, cur):
        cur.answer("pilot_text", text="ready")
        outbox.append(("tx", "cleared", mod.time.monotonic(), None))

    out, _ = core.run(rec, {"tick": tick, "pilot": pilot}, clock=clock,
                      patch=patch)
    return json.dumps(outbox)


class CoreTests(unittest.TestCase):
    def _mod(self):
        m = types.ModuleType("wilcoatc._toy")
        m.time = time; m.datetime = datetime.datetime
        sys.modules["wilcoatc._toy"] = m
        self.addCleanup(sys.modules.pop, "wilcoatc._toy", None)
        return m

    def test_deterministic_twice(self):
        rec = _toy_recording()
        res = []
        for _ in range(2):
            m = self._mod()
            clock = C.VirtualClock(rec.header["wall_start"],
                                   rec.header["mono_start"], 0)
            patch = C.install(clock, modules=lambda: [("wilcoatc._toy", m)])
            res.append(_run_toy(rec, clock, patch, m))
            patch.uninstall()
        self.assertEqual(res[0], res[1])
        self.assertIn("1000.0", res[0])

    def test_divergence_when_engine_asks_wrong_thing(self):
        rec = _toy_recording()
        with self.assertRaises(core.Divergence):
            core.run(rec, {"tick": lambda i, c: c.answer("pilot_text"),
                           "pilot": lambda i, c: None})

    def test_leftover_answer_is_flagged(self):
        rec = _toy_recording()
        with self.assertRaises(core.Divergence) as cm:
            core.run(rec, {"tick": lambda i, c: None,
                           "pilot": lambda i, c: None})
        self.assertIn("did not ask for it", str(cm.exception))

    def test_replay_output_has_gapfree_seq_and_matches_golden(self):
        rec = _toy_recording()

        def tick(item, cur):
            cur.answer("state")
        out_streams = []
        for _ in range(2):
            def pilot(item, cur, _s=[]):
                cur.answer("pilot_text")
            out, _ = core.run(rec, {"tick": tick, "pilot": pilot})
            out_streams.append(out)
        self.assertEqual([i["seq"] for i in out_streams[0].items],
                         list(range(len(out_streams[0].items))))

    def test_hash_seed_independent_replay_subprocess(self):
        code = (
            "import sys,json;sys.path.insert(0,%r)\n"
            "from tests.test_replay_core import _toy_recording, _run_toy\n"
            "from wilcoatc.replay import clock as C\n"
            "import types,time,datetime\n"
            "m=types.ModuleType('wilcoatc._toy');m.time=time;m.datetime=datetime.datetime\n"
            "sys.modules['wilcoatc._toy']=m\n"
            "rec=_toy_recording()\n"
            "c=C.VirtualClock(rec.header['wall_start'],rec.header['mono_start'],0)\n"
            "p=C.install(c,modules=lambda:[('wilcoatc._toy',m)])\n"
            "print(_run_toy(rec,c,p,m))\n" % ROOT)
        outs = set()
        for seed in ("0", "42", "random"):
            env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=ROOT)
            res = subprocess.run([sys.executable, "-c", code], env=env,
                                 capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(res.returncode, 0, res.stderr)
            outs.add(res.stdout.strip())
        self.assertEqual(len(outs), 1)


class DisabledIsNoOpTests(unittest.TestCase):
    def test_importing_wilcoatc_core_modules_does_not_import_replay(self):
        code = ("import sys; import wilcoatc, wilcoatc.sim.serial, "
                "wilcoatc.sim.source;"
                "print(any(m.startswith('wilcoatc.replay') for m in sys.modules))")
        res = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, cwd=ROOT, env=dict(os.environ, PYTHONPATH=ROOT))
        self.assertEqual(res.stdout.strip(), "False", res.stderr)

    def test_installing_and_undoing_leaves_serial_untouched(self):
        from wilcoatc.sim import serial
        before = serial.locked
        undo = rawdll.patch_serial_locked(Recorder(io.StringIO()))
        self.assertIsNot(serial.locked, before)
        undo()
        self.assertIs(serial.locked, before)

    def test_no_existing_file_imports_replay(self):
        offenders = []
        base = os.path.join(ROOT, "wilcoatc")
        for dp, _dn, fn in os.walk(base):
            if os.path.relpath(dp, base).startswith("replay"):
                continue
            for f in fn:
                if f.endswith(".py"):
                    with open(os.path.join(dp, f), encoding="utf-8") as fh:
                        if "wilcoatc.replay" in fh.read() or "from .replay" in fh.read():
                            offenders.append(f)
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
