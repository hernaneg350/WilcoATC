"""Proxies for the objects that stand on the SimConnect / data-feed boundary.

Record mode: :class:`BoundaryProxy` wraps a real object (SimFacilities,
SimGround, SimApproaches, SimTraffic, ...). A method named in ``queries`` is a
read: its result is recorded as an inbound ``feed`` item at the moment it
returns. A method in ``commands`` is a write: recorded as an outbound ``cmd``
item (args and result). ``props`` are attribute reads recorded as inbound
feed items with ``m="@name"``. Everything else is forwarded unrecorded, and
attribute writes are forwarded to the target.

Replay mode: :class:`BoundaryStub` has the same surface but no real object.
Queries are answered from the recording through a :class:`~.core.Cursor`
(strictly in order; a mismatch raises ``Divergence``); commands append to the
run's own outbound stream through the replay recorder and return the recorded
result.
"""

from __future__ import annotations

from typing import Any, Iterable

from .codec import Rich, decode, encode


class BoundaryProxy:
    def __init__(self, target: Any, name: str, recorder, *,
                 queries: Iterable[str] = (), commands: Iterable[str] = (),
                 props: Iterable[str] = (), quiet=None, after=None):
        # ``quiet``: a callable that says whether a boundary call is already
        # open on this thread. What happens inside one is part of that call
        # (a stubbed ``sync`` that fires ``on_swapped``, which calls another
        # boundary object): replay answers the outer call from the recording
        # and never runs the inside, so the inside is not recorded (HI-06).
        object.__setattr__(self, "_quiet", quiet)
        # ``after(command, result)``: called once a recorded command has
        # returned (seam 3, only when a stand-in simulator is attached: the
        # simulator's answers to it are delivered then, see fakemsfs.py).
        object.__setattr__(self, "_after", after)
        object.__setattr__(self, "_t", target)
        object.__setattr__(self, "_n", name)
        object.__setattr__(self, "_r", recorder)
        object.__setattr__(self, "_q", frozenset(queries))
        object.__setattr__(self, "_c", frozenset(commands))
        object.__setattr__(self, "_p", frozenset(props))

    def __getattr__(self, attr: str):
        t = object.__getattribute__(self, "_t")
        value = getattr(t, attr)
        quiet = object.__getattribute__(self, "_quiet")
        if quiet is not None and quiet():
            return value
        rec = object.__getattribute__(self, "_r")
        name = object.__getattribute__(self, "_n")
        if attr in object.__getattribute__(self, "_p"):
            rec.emit("in", "feed", o=name, m="@" + attr, args=[],
                     result=Rich(value))
            return value
        is_q = attr in object.__getattribute__(self, "_q")
        is_c = attr in object.__getattribute__(self, "_c")
        if not (is_q or is_c) or not callable(value):
            return value

        def call(*args, **kwargs):
            packed = {"args": list(args)}
            if kwargs:
                packed["kwargs"] = kwargs
            try:
                result = value(*args, **kwargs)
            except BaseException as exc:
                if is_q:
                    rec.emit("in", "feed", o=name, m=attr,
                             exc=f"{type(exc).__name__}: {exc}", **packed)
                else:
                    rec.emit("out", "cmd", o=name, m=attr,
                             exc=f"{type(exc).__name__}: {exc}", **packed)
                raise
            if is_q:
                rec.emit("in", "feed", o=name, m=attr, result=Rich(result),
                         **packed)
            else:
                rec.emit("out", "cmd", o=name, m=attr, result=result, **packed)
                after = object.__getattribute__(self, "_after")
                if after is not None:
                    after(attr, result)
            return result
        return call

    def __setattr__(self, attr, value):
        setattr(object.__getattribute__(self, "_t"), attr, value)


class FeedError(RuntimeError):
    """A recorded exception re-raised in replay."""


class RealRun:
    """What a replay stub needs to run commands of its target for real (seam
    3, HI-35). ``guard()`` is a context manager marking "inside a boundary
    call" (what the record side's ``_guarded`` does), ``quiet()`` says whether
    one is open on this thread, and ``after(command, result)`` is called when
    an outermost real command has returned."""

    def __init__(self, guard, quiet, after=None):
        self.guard, self.quiet, self.after = guard, quiet, after


class BoundaryStub:
    def __init__(self, name: str, cursor, out, *, queries: Iterable[str] = (),
                 commands: Iterable[str] = (), props: Iterable[str] = (),
                 attrs: dict | None = None, target: Any = None,
                 real_commands: Iterable[str] = (), run: RealRun | None = None):
        # ``target``: an object that keeps what is not a query, command or
        # prop (plain attributes the engine set on it). Replay never calls its
        # listed methods, so a real one built disabled is harmless.
        self.__dict__["_t"] = target
        self._n = name
        self._cur = cursor
        self._out = out                 # a Recorder for this replay run
        self._q = frozenset(queries)
        self._c = frozenset(commands)
        self._p = frozenset(props)
        # Seam 3: these commands call the target (see ``RealRun``); the
        # others are still answered from the recording.
        self._real = frozenset(real_commands)
        self._run = run
        self.__dict__.update(attrs or {})

    def __setattr__(self, attr, value):
        target = self.__dict__.get("_t")
        if attr.startswith("_") or target is None:
            object.__setattr__(self, attr, value)
        else:
            setattr(target, attr, value)

    def __getattr__(self, attr: str):
        if attr.startswith("_"):
            raise AttributeError(attr)
        if (self._run is not None and self._t is not None
                and self._run.quiet()):
            # Inside a command that runs for real: whatever it calls is part
            # of it, exactly as on the record side (``quiet`` there). Nothing
            # is recorded and nothing is taken from the recording.
            return getattr(self._t, attr)
        if attr in self._p:
            return self._cur.answer("feed", o=self._n, m="@" + attr, args=[])["result"]
        if attr in self._q:
            def query(*args, **kwargs):
                ans = self._cur.answer("feed", o=self._n, m=attr,
                                       args=list(args), kwargs=kwargs or None)
                if "exc" in ans:
                    raise FeedError(ans["exc"])
                return decode(ans.get("result"))
            return query
        if attr in self._c and attr in self._real and self._t is not None:
            return self._real_command(attr)
        if attr in self._c:
            def command(*args, **kwargs):
                recorded = self._cur.peek_out("cmd", self._n, attr)
                packed = {"args": list(args)}
                if kwargs:
                    packed["kwargs"] = kwargs
                if recorded and "exc" in recorded:
                    # The real command raised in the recording (HI-12): same
                    # item, same exception for the engine to deal with.
                    self._out.emit("out", "cmd", o=self._n, m=attr,
                                   exc=recorded["exc"], **packed)
                    raise FeedError(recorded["exc"])
                self._out.emit("out", "cmd", o=self._n, m=attr,
                               result=recorded.get("result") if recorded else None,
                               **packed)
                return decode(recorded.get("result")) if recorded else None
            return command
        if self._t is not None:
            return getattr(self._t, attr)
        raise AttributeError(attr)

    def _real_command(self, attr: str):
        method = getattr(self._t, attr)
        run = self._run

        def command(*args, **kwargs):
            packed = {"args": list(args)}
            if kwargs:
                packed["kwargs"] = kwargs
            try:
                with run.guard():
                    result = method(*args, **kwargs)
            except BaseException as exc:
                self._out.emit("out", "cmd", o=self._n, m=attr,
                               exc=f"{type(exc).__name__}: {exc}", **packed)
                raise
            self._out.emit("out", "cmd", o=self._n, m=attr, result=result,
                           **packed)
            if run.after is not None:
                run.after(attr, result)
            return result
        return command
