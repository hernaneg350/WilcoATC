"""Replay core: lockstep, single-threaded, deterministic.

The harness walks the recording's *inbound* items (dir == "in") in seq order.
Driver items (``unit_begin``) start a piece of engine work; the other inbound
items inside it are *answers* that fakes serve to the engine when it asks.
Outbound items (dir == "out") are never delivered; they are what the engine
must reproduce, compared afterwards by the differ, in order.

Divergence: if the engine asks for an answer and the next unconsumed inbound
item is not that answer, :class:`Divergence` is raised with both sides. That
is the signal the refactor must investigate.

Capture order vs causality: see recorder.py. Items flagged ``overlap`` were
captured while another thread's unit was open (only with ``--no-serialize``);
replay still delivers them in seq order, atomically between units, and the
result carries ``ordering_ambiguous`` so the diff can say so.
"""

from __future__ import annotations

import io
import json
from typing import Any, Callable

from .clock import ClockPatch, VirtualClock
from .codec import encode
from .fileformat import Recording, dumps, read_lines
from .recorder import Recorder


class Divergence(AssertionError):
    def __init__(self, message: str, expected: dict | None = None,
                 got: dict | None = None):
        super().__init__(message)
        self.expected = expected
        self.got = got


_TOL = 1e-5


def _close(a: Any, b: Any) -> bool:
    """Structural equality of two encoded values; floats within 1e-5 (a
    replayed timestamp is rebuilt from a value rounded to microseconds)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= _TOL * max(1.0, abs(float(a)))
    if isinstance(a, dict):
        return (isinstance(b, dict) and a.keys() == b.keys()
                and all(_close(a[k], b[k]) for k in a))
    if isinstance(a, (list, tuple)):
        return (isinstance(b, (list, tuple)) and len(a) == len(b)
                and all(_close(x, y) for x, y in zip(a, b)))
    return a == b


def _same(recorded: Any, live: Any) -> bool:
    """``recorded`` is as read from the file (already encoded); ``live`` is
    what the engine passed now, so it is encoded here."""
    return _close(recorded, json.loads(dumps(encode(live))))


#: Inbound items that are evidence only: kept in the file, never delivered and
#: never waited for (``raw_in``: DLL payloads; ``msfs_reply``: when the
#: simulator's replies reached the program, HI-40).
EVIDENCE_KINDS = frozenset({"raw_in", "msfs_reply"})


def _tick_of(item: dict) -> str:
    """", tick N" for a divergence message, when the item says which tick."""
    return f", tick {item['tk']}" if "tk" in item else ""


class Cursor:
    """Position in the inbound stream."""

    def __init__(self, items: list[dict]):
        self.items = items
        # raw_in (DLL dispatch payloads) is evidence only in v1: it is not
        # delivered, so it must not be waited for either. Neither are
        # ``amb`` items (emitted outside any unit, see recorder.py): nothing
        # replayed asks for them.
        self.inbound = [i for i in items
                        if i["dir"] == "in" and i["kind"] not in EVIDENCE_KINDS
                        and not i.get("amb")]
        self.pos = 0
        # Called with every inbound item once it is consumed. ``run`` sets it
        # to move the virtual clock to that item's recorded time (HI-37).
        self.observer: Callable[[dict], None] | None = None
        # Divergences raised inside the engine. The engine has many broad
        # ``except Exception`` blocks that would swallow one, so every
        # divergence is also listed here and ``run`` re-raises the first
        # after each delivered item.
        self.failures: list[Divergence] = []
        self._writes: dict[str, list[dict]] = {}
        self._writes_used: dict[str, int] = {}
        for i in items:
            if i["dir"] == "out" and i["kind"] == "sim_write" \
                    and not i.get("amb"):
                self._writes.setdefault(i["call"], []).append(i)
        self._out_by_key: dict[tuple, list[dict]] = {}
        for i in items:
            if i["dir"] == "out" and i["kind"] == "cmd" \
                    and not i.get("amb"):
                self._out_by_key.setdefault((i["o"], i["m"]), []).append(i)
        self._out_used: dict[tuple, int] = {}

    def done(self) -> bool:
        return self.pos >= len(self.inbound)

    def peek(self) -> dict | None:
        return None if self.done() else self.inbound[self.pos]

    def fail(self, message: str, expected=None, got=None) -> "Divergence":
        exc = Divergence(message, expected, got)
        self.failures.append(exc)
        return exc

    def take(self, kind: str | None = None) -> dict:
        item = self.peek()
        if item is None:
            raise self.fail("recording exhausted")
        if kind is not None and item["kind"] != kind:
            raise self.fail(f"expected inbound {kind!r}, recording has "
                            f"{item['kind']!r} at seq {item['seq']}", item)
        self.pos += 1
        if self.observer is not None:
            self.observer(item)
        return item

    def answer(self, kind: str, **match: Any) -> dict:
        """Consume the next inbound item, which must be ``kind`` and agree
        with ``match`` on every given field."""
        item = self.peek()
        if item is None:
            raise self.fail(f"engine asked for {kind} {match} but the "
                            f"recording has no more answers", None, match)
        bad = item["kind"] != kind or any(
            not _same(item.get(k), v) for k, v in match.items()
            if not (v is None and k not in item))
        if bad:
            raise self.fail(
                f"engine asked for {kind} {match}; recording (seq "
                f"{item['seq']}{_tick_of(item)}) has {item['kind']} "
                f"{ {k: item.get(k) for k in match} }", item, match)
        self.pos += 1
        if self.observer is not None:
            self.observer(item)
        return item

    def peek_out(self, kind: str, o: str, m: str) -> dict | None:
        key = (o, m)
        n = self._out_used.get(key, 0)
        seq = self._out_by_key.get(key, [])
        if n >= len(seq):
            return None
        self._out_used[key] = n + 1
        return seq[n]

    def next_write(self, call: str) -> dict | None:
        """The next recorded ``sim_write`` of this call (its result is what
        the fake source returns)."""
        n = self._writes_used.get(call, 0)
        seq = self._writes.get(call, [])
        if n >= len(seq):
            return None
        self._writes_used[call] = n + 1
        return seq[n]


Handler = Callable[[dict, Cursor], None]


def run(recording: Recording, handlers, *,
        clock: VirtualClock | None = None, patch: ClockPatch | None = None,
        quiesce: Callable[[], None] | None = None,
        out_header: dict | None = None) -> tuple[Recording, "Recorder"]:
    """Deliver every driver item and return the replay's own recording.

    ``handlers`` maps a driver item's ``name`` (for ``unit_begin``) or ``kind``
    to a function ``f(item, cursor)`` that makes the engine do the work and
    consumes that unit's answers through the cursor. It may instead be a
    factory ``f(cursor, recorder) -> dict``, called once they exist, for
    callers whose fakes need them at construction. After each item,
    ``quiesce`` runs deferred workers etc. until the engine is idle, then any
    divergence the engine swallowed is re-raised.
    """
    hdr = recording.header
    clock = clock or VirtualClock(hdr.get("wall_start", 0.0),
                                  hdr.get("mono_start", 0.0),
                                  hdr.get("utc_offset_s", 0))
    cursor = Cursor(recording.items)
    if clock is not None:
        cursor.observer = lambda item: clock.advance_to(item["t"])
    sink = io.StringIO()
    # The replay writes with the virtual clock so its own stamps are
    # reproducible too.
    rec = Recorder(sink, dict(out_header or {}, replay_of=hdr.get("id", "")),
                   serialize=False, mono=clock.monotonic, wall=clock.time)
    rec.sink = sink
    if callable(handlers):
        handlers = handlers(cursor, rec)
    ambiguous = False
    while not cursor.done():
        item = cursor.take()
        if item.get("overlap"):
            ambiguous = True
        clock.set(item["t"])
        if patch is not None:
            patch.refresh()
        key = item.get("name") if item["kind"] == "unit_begin" else item["kind"]
        fn = handlers.get(key) or handlers.get(item["kind"])
        if fn is None:
            raise cursor.fail(
                f"no handler for driver item {key!r} (seq {item['seq']}); "
                f"if this is an answer, the engine did not ask for it", item)
        with rec.unit(key):
            fn(item, cursor)
        if quiesce is not None:
            quiesce()
        if cursor.failures:
            raise cursor.failures[0]
    rec.header["ordering_ambiguous"] = ambiguous
    rec.close()
    out = read_lines(sink.getvalue().splitlines(True))
    out.header["ordering_ambiguous"] = ambiguous
    return out, rec
