"""The recorder: one lock and one counter that order everything.

Every inbound answer, outbound emission, unit boundary and spawn goes through
:meth:`Recorder.emit`. Inside a single leaf lock it takes the next ``seq``,
reads the clock, and writes the line, so file order, seq order and the time
stamps are one total order however many threads produce items.

Causality: a seq is stamped when an item *crosses the seam*, not when its side
effect lands in the engine. Units (:meth:`Recorder.unit`) close that gap: with
``serialize=True`` an RLock makes each unit (a tick, an entry-point call, a
worker body) atomic, so capture order is causal order. With ``serialize=False``
any item emitted by one thread while another thread has a unit open carries
``"overlap": [unit ids]`` and replay treats it as ordering-ambiguous.

Lock order, always: unit lock, then any SimConnect lock, then this recorder's
leaf lock. The leaf lock is never held while calling out.
"""

from __future__ import annotations

import contextlib
import threading
import time as _time
from typing import Any, Callable

from .codec import encode
from .fileformat import Writer, make_header

# Bound at import so a patched ``time`` module in wilcoatc namespaces never
# changes the recorder's own stamps.
_real_monotonic = _time.monotonic
_real_time = _time.time
_real_perf = _time.perf_counter


class UnitBusy(Exception):
    """A unit was asked for without waiting and another one is running."""


class Recorder:
    def __init__(self, stream, header: dict | None = None, *,
                 serialize: bool = True, flag_ambient: bool = False,
                 sync_flush: bool = False,
                 mono: Callable[[], float] = _real_monotonic,
                 wall: Callable[[], float] = _real_time,
                 fine: Callable[[], float] | None = None):
        self._mono = mono
        self._wall = wall
        self._mono0 = mono()
        self._wall0 = wall()
        # HI-39: every item says which tick it belongs to (``tk``) and how
        # many milliseconds into it it was recorded (``tm``), besides ``t``
        # and ``tw``. ``fine`` is a clock finer than ``mono`` for ``tm``:
        # on Windows ``time.monotonic`` moves in steps of 15.6 ms, so ``t``
        # cannot tell two items apart that are a few ms apart. Without
        # ``fine`` (a virtual clock, a replay's own recorder) ``tm`` comes
        # from ``mono`` and is as reproducible as it.
        self._fine = fine or mono
        self._tick = 0
        self._tick_fine0 = self._fine()
        head = make_header(wall_start=self._wall0, mono_start=self._mono0,
                           serialize=bool(serialize),
                           time_model={"tick": "tk: ordinal of the last tick "
                                       "unit begun; tm: ms since it began",
                                       "tm_clock": "fine" if fine else "mono"},
                           **(header or {}))
        self.header = head
        self._writer = Writer(stream, head, sync_flush=sync_flush)
        self._lock = threading.Lock()
        self.unit_lock = threading.RLock()
        self.serialize = serialize
        # Engine recordings turn this on: every item must belong to a unit
        # there. A bare Recorder (the core layer's tests, a replay's own
        # output) has no units and flags nothing.
        self.flag_ambient = flag_ambient
        self._seq = 0
        self._unit_ids = 0
        self._open_units: dict[int, tuple[int, str]] = {}   # id -> (thread, name)
        self._local = threading.local()
        self.closed = False
        #: extra keys written into the footer by close()
        self.footer_extra: dict = {}

    # -- items ---------------------------------------------------------

    def emit(self, direction: str, kind: str, **fields: Any) -> int:
        """Record one item and return its seq. Fields are codec-encoded
        *before* the lock is taken, so a slow ``repr`` cannot hold it."""
        body = {k: encode(v) for k, v in fields.items()}
        me = threading.get_ident()
        with self._lock:
            if self.closed:
                return -1
            seq = self._seq
            self._seq += 1
            now_fine = self._fine()
            if kind == "unit_begin" and body.get("name") == "tick":
                self._tick += 1
                self._tick_fine0 = now_fine
            item = {"seq": seq,
                    "t": round(self._mono() - self._mono0, 6),
                    "tw": round(self._wall() - self._wall0, 6),
                    "tk": self._tick,
                    "tm": round((now_fine - self._tick_fine0) * 1000.0, 3),
                    "dir": direction, "kind": kind}
            item.update(body)
            others = sorted(i for i, (th, _n) in self._open_units.items()
                           if th != me)
            if others and not kind.startswith("raw_"):
                item["overlap"] = others
            # Emitted by a thread that has no unit open (a panel or
            # push-to-talk thread, a SimConnect callback): nothing in a replay
            # can cause it, so replay neither waits for it nor must reproduce
            # it. Kept in the file as evidence, flagged (HI-06, HI-08).
            if (self.flag_ambient and kind not in ("unit_begin", "unit_end")
                    and not getattr(self._local, "depth", 0)):
                item["amb"] = True
            self._writer.write_item(item)
        return seq

    # -- units ---------------------------------------------------------

    @contextlib.contextmanager
    def unit(self, name: str, *, _nowait: bool = False, **fields: Any):
        """One logical unit of engine work. Re-entrant: only the outermost
        unit on a thread is recorded. ``_nowait`` (HI-38): raise
        :class:`UnitBusy` instead of waiting when another unit is running,
        for a caller that must not block (the panel's event loop)."""
        depth = getattr(self._local, "depth", 0)
        if depth:
            self._local.depth = depth + 1
            try:
                yield None
            finally:
                self._local.depth = depth
            return
        if self.serialize:
            if _nowait:
                if not self.unit_lock.acquire(blocking=False):
                    raise UnitBusy(name)
            else:
                self.unit_lock.acquire()
        try:
            with self._lock:
                self._unit_ids += 1
                uid = self._unit_ids
                self._open_units[uid] = (threading.get_ident(), name)
            self._local.depth = 1
            self.emit("in", "unit_begin", unit=uid, name=name, **fields)
            try:
                yield uid
            finally:
                self.emit("ctl", "unit_end", unit=uid, name=name)
                self._local.depth = 0
                with self._lock:
                    self._open_units.pop(uid, None)
        finally:
            if self.serialize:
                self.unit_lock.release()

    # -- lifecycle -----------------------------------------------------

    def close(self) -> None:
        with self._lock:
            if self.closed:
                return
            self.closed = True
            self._writer.close(dict(self.footer_extra, ticks=self._tick))

    @property
    def count(self) -> int:
        return self._seq
