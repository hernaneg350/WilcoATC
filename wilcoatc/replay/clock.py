"""The virtual clock, and the proxies that make wilcoatc code read it.

In replay the only clock is :class:`VirtualClock`. It starts at the recorded
session's wall/monotonic origin and moves only when the harness calls
:meth:`VirtualClock.set` or :meth:`VirtualClock.advance_to` with an item's
recorded offset: at every driver item (the start of a unit) and at every
inbound item the engine consumes inside it (HI-37), so a read of the clock
returns the time of the last thing the engine observed, as it did live after
a slow call. Between two observed items time is still frozen (the CPU time
spent between them is not reproduced).

How reads are intercepted. wilcoatc modules do ``import time`` and call
``time.monotonic()`` (no ``from time import`` anywhere), so each such module's
global ``time`` is replaced by a :class:`TimeProxy`; the real ``time`` module,
the stdlib, threading and pytest are untouched. ``datetime`` is bound by
``from datetime import datetime`` in a few modules (atis, svfr, afis, magvar,
live_dry); each gets :class:`FakeDatetime` instead. Modules imported lazily
after :func:`install` are caught by calling ``handle.refresh()`` (the replay
core does it before every delivered item).
"""

from __future__ import annotations

import datetime as _dtmod
import sys
import time as _realtime
from typing import Callable, Iterable

_RealDatetime = _dtmod.datetime


class VirtualClock:
    def __init__(self, wall_start: float, mono_start: float,
                 utc_offset_s: int = 0):
        self.wall_start = float(wall_start)
        self.mono_start = float(mono_start)
        self.utc_offset_s = int(utc_offset_s)
        self.offset = 0.0
        self.sleeps = 0

    def set(self, offset: float) -> None:
        if offset < self.offset - 1e-9:
            raise ValueError(f"clock cannot go backwards "
                             f"({offset} < {self.offset})")
        self.offset = max(self.offset, float(offset))

    def advance_to(self, offset: float) -> None:
        """Move forward to ``offset``; never back (an item recorded earlier
        than the last observed one leaves the clock where it is)."""
        if offset > self.offset:
            self.offset = float(offset)

    # What the proxies call.
    def time(self) -> float:
        return self.wall_start + self.offset

    def monotonic(self) -> float:
        return self.mono_start + self.offset

    perf_counter = monotonic

    def time_ns(self) -> int:
        return int(round(self.time() * 1e9))

    def monotonic_ns(self) -> int:
        return int(round(self.monotonic() * 1e9))

    def sleep(self, seconds: float) -> None:
        # Nothing waits in replay; time moves only on delivery.
        self.sleeps += 1

    def tz(self) -> _dtmod.timezone:
        return _dtmod.timezone(_dtmod.timedelta(seconds=self.utc_offset_s))


class TimeProxy:
    """Stands in for the ``time`` module in one wilcoatc module's namespace."""

    def __init__(self, clock: VirtualClock):
        self._clock = clock

    def time(self): return self._clock.time()
    def monotonic(self): return self._clock.monotonic()
    def perf_counter(self): return self._clock.perf_counter()
    def time_ns(self): return self._clock.time_ns()
    def monotonic_ns(self): return self._clock.monotonic_ns()
    def sleep(self, seconds): return self._clock.sleep(seconds)
    def process_time(self): return self._clock.perf_counter()

    def _tz_struct(self, secs, fn):
        # Local time is the recorded session's zone, not the replay machine's.
        if secs is None:
            secs = self._clock.time()
        return fn(secs + self._clock.utc_offset_s)

    def localtime(self, secs=None):
        return self._tz_struct(secs, _realtime.gmtime)

    def gmtime(self, secs=None):
        return _realtime.gmtime(self._clock.time() if secs is None else secs)

    def strftime(self, fmt, t=None):
        return _realtime.strftime(fmt, self.localtime() if t is None else t)

    def __getattr__(self, name):
        return getattr(_realtime, name)


def make_fake_datetime(clock: VirtualClock) -> type:
    class FakeDatetime(_RealDatetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                real = _RealDatetime.fromtimestamp(clock.time(), clock.tz())
                real = real.replace(tzinfo=None)
            else:
                real = _RealDatetime.fromtimestamp(clock.time(), tz)
            return cls(real.year, real.month, real.day, real.hour,
                       real.minute, real.second, real.microsecond, real.tzinfo)

        @classmethod
        def utcnow(cls):
            real = _RealDatetime.fromtimestamp(clock.time(), _dtmod.timezone.utc)
            return cls(real.year, real.month, real.day, real.hour,
                       real.minute, real.second, real.microsecond)

        @classmethod
        def today(cls):
            return cls.now()

    FakeDatetime.__name__ = "datetime"
    return FakeDatetime


class ClockPatch:
    """Installed patches, so they can be refreshed and removed."""

    def __init__(self, clock: VirtualClock, prefix: str = "wilcoatc",
                 skip_prefix: str = "wilcoatc.replay",
                 modules: Callable[[], Iterable] | None = None):
        self.clock = clock
        self.prefix = prefix
        self.skip_prefix = skip_prefix
        self._proxy = TimeProxy(clock)
        self._fake_dt = make_fake_datetime(clock)
        self._undo: list[tuple[object, str, object]] = []
        self._seen: set[tuple[int, str]] = set()
        self._modules = modules or (lambda: list(sys.modules.items()))

    def refresh(self) -> int:
        """Patch any wilcoatc module not patched yet. Returns how many
        attributes were replaced this call."""
        n = 0
        for name, mod in self._modules():
            if mod is None or not (name == self.prefix
                                   or name.startswith(self.prefix + ".")):
                continue
            if name.startswith(self.skip_prefix):
                continue
            d = getattr(mod, "__dict__", None)
            if d is None:
                continue
            if d.get("time") is _realtime and (id(mod), "time") not in self._seen:
                self._undo.append((mod, "time", _realtime))
                mod.time = self._proxy
                self._seen.add((id(mod), "time"))
                n += 1
            if d.get("datetime") is _RealDatetime \
                    and (id(mod), "datetime") not in self._seen:
                self._undo.append((mod, "datetime", _RealDatetime))
                mod.datetime = self._fake_dt
                self._seen.add((id(mod), "datetime"))
                n += 1
        return n

    def uninstall(self) -> None:
        for mod, attr, original in reversed(self._undo):
            setattr(mod, attr, original)
        self._undo.clear()
        self._seen.clear()


def install(clock: VirtualClock, **kw) -> ClockPatch:
    patch = ClockPatch(clock, **kw)
    patch.refresh()
    return patch
