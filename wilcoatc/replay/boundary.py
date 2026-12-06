"""Proxies for the objects that stand on the SimConnect / data-feed boundary.

Record mode: :class:`BoundaryProxy` wraps a real object (SimFacilities,
SimGround, SimApproaches, SimTraffic, ...). A method named in ``queries`` is a
read: its result is recorded as an inbound ``feed`` item at the moment it
returns. A method in ``commands`` is a write: recorded as an outbound ``cmd``
item (args and result). ``props`` are attribute reads recorded as inbound
feed items with ``m="@name"``. Everything else is forwarded unrecorded, and
attribute writes are forwarded to the target.

A member can also be *tapped* (HI-33, ``record --tap-internal``): it is
forwarded to the real object exactly as an unlisted member is, and its answer
is additionally written as a ``tap`` item (direction ``ctl``). Replay and the
golden ignore ``tap`` items; ``python -m wilcoatc.replay taps`` compares them
with what a replay computed for the same call.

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
                 props: Iterable[str] = (), quiet=None,
                 taps: Iterable[str] = (), tap_props: Iterable[str] = ()):
        # ``quiet``: a callable that says whether a boundary call is already
        # open on this thread. What happens inside one is part of that call
        # (a stubbed ``sync`` that fires ``on_swapped``, which calls another
        # boundary object): replay answers the outer call from the recording
        # and never runs the inside, so the inside is not recorded (HI-06).
        object.__setattr__(self, "_quiet", quiet)
        object.__setattr__(self, "_t", target)
        object.__setattr__(self, "_n", name)
        object.__setattr__(self, "_r", recorder)
        object.__setattr__(self, "_q", frozenset(queries))
        object.__setattr__(self, "_c", frozenset(commands))
        object.__setattr__(self, "_p", frozenset(props))
        object.__setattr__(self, "_tq", frozenset(taps))
        object.__setattr__(self, "_tp", frozenset(tap_props))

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
        if attr in object.__getattribute__(self, "_tp"):
            rec.emit("ctl", "tap", o=name, m="@" + attr, args=[],
                     result=Rich(value))
            return value
        if attr in object.__getattribute__(self, "_tq") and callable(value):
            def tapped(*args, **kwargs):
                packed = {"args": list(args)}
                if kwargs:
                    packed["kwargs"] = kwargs
                try:
                    result = value(*args, **kwargs)
                except BaseException as exc:
                    rec.emit("ctl", "tap", o=name, m=attr,
                             exc=f"{type(exc).__name__}: {exc}", **packed)
                    raise
                rec.emit("ctl", "tap", o=name, m=attr, result=Rich(result),
                         **packed)
                return result
            return tapped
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
            return result
        return call

    def __setattr__(self, attr, value):
        setattr(object.__getattribute__(self, "_t"), attr, value)


class FeedError(RuntimeError):
    """A recorded exception re-raised in replay."""


class BoundaryStub:
    def __init__(self, name: str, cursor, out, *, queries: Iterable[str] = (),
                 commands: Iterable[str] = (), props: Iterable[str] = (),
                 attrs: dict | None = None, target: Any = None,
                 taps: Iterable[str] = (), tap_props: Iterable[str] = (),
                 tap=None):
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
        # Members run for real (seam 2). ``tap`` (``taps`` command only) is
        # called with each answer: ``tap(o, m, args, kwargs, result, exc)``.
        self._tq = frozenset(taps)
        self._tp = frozenset(tap_props)
        self._tapcb = tap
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
        if self._tapcb is not None and self._t is not None:
            if attr in self._tp:
                value = getattr(self._t, attr)
                self._tapcb(self._n, "@" + attr, [], None, value, None)
                return value
            if attr in self._tq:
                real = getattr(self._t, attr)

                def tapped(*args, **kwargs):
                    try:
                        result = real(*args, **kwargs)
                    except BaseException as exc:
                        self._tapcb(self._n, attr, list(args), kwargs or None,
                                    None, f"{type(exc).__name__}: {exc}")
                        raise
                    self._tapcb(self._n, attr, list(args), kwargs or None,
                                result, None)
                    return result
                return tapped
        if self._t is not None:
            return getattr(self._t, attr)
        raise AttributeError(attr)
