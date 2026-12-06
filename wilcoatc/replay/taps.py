"""Compare a recording's ``tap`` items with what a replay computed (HI-33).

``record --tap-internal`` writes, for every member the harness runs for real
at seam 2 (``engine_hooks.RUN_REAL``), the answer the real object gave as a
``tap`` item (direction ``ctl``). Replay and the golden never read it. On a
real flight the real objects (SimConnect, the simulator) fill the state those
members read; replay fills it from the recorded inputs only. If the two give
different answers the recording does not contain everything the object
depended on, which is what this finds.

Taps are consumed in order, as the engine asks. Taps flagged ``amb`` (emitted
outside any unit) are counted but not compared: replay does not ask for them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .codec import Rich
from .core import _same


@dataclass
class TapReport:
    taps: int = 0                  # taps in the recording (not ambient)
    ambient: int = 0               # taps outside any unit: not compared
    compared: int = 0
    problems: list = field(default_factory=list)
    replay_error: str = ""

    @property
    def ok(self) -> bool:
        return not self.problems and not self.replay_error

    def render(self) -> str:
        lines = []
        if self.problems:
            first = self.problems[0]
            lines.append("FIRST DIFFERENCE: " + first["text"])
            if len(self.problems) > 1:
                lines.append(f"({len(self.problems) - 1} more difference(s) "
                             "after it)")
        if self.replay_error:
            lines.append(f"replay stopped before the end: {self.replay_error}")
        lines.append(f"taps: {self.compared} compared of {self.taps} "
                     f"({self.ambient} ambient, not compared)"
                     + ("; all equal" if self.ok else ""))
        return "\n".join(lines)


class TapChecker:
    """``tap`` callback for the replay stubs (``BoundaryStub(tap=...)``)."""

    def __init__(self, items):
        self.items = [i for i in items if i.get("kind") == "tap"]
        self.taps = [i for i in self.items if not i.get("amb")]
        self.report = TapReport(taps=len(self.taps),
                                ambient=len(self.items) - len(self.taps))
        self.pos = 0

    def _problem(self, text, tap=None):
        self.report.problems.append(
            {"text": text, "seq": None if tap is None else tap["seq"]})

    def __call__(self, o, m, args, kwargs, result=None, exc=None):
        asked = f"{o}.{m}{list(args) if args else ''}"
        if self.pos >= len(self.taps):
            self._problem(f"replay asked {asked} but the recording has no "
                          "more taps")
            return
        tap = self.taps[self.pos]
        self.pos += 1
        where = f"tap seq {tap['seq']} (t={tap.get('t')})"
        if (tap.get("o") != o or tap.get("m") != m
                or not _same(tap.get("args") or [], list(args))
                or not _same(tap.get("kwargs") or {}, kwargs or {})):
            self._problem(f"{where}: the recording tapped "
                          f"{tap.get('o')}.{tap.get('m')}"
                          f"{tap.get('args') or ''}, replay asked {asked} "
                          "(a different question at this position)", tap)
            return
        self.report.compared += 1
        if exc is not None:
            same = tap.get("exc") == exc
            got = {"exc": exc}
        else:
            same = "exc" not in tap and _same(tap.get("result"), Rich(result))
            got = {"result": result}
        if not same:
            want = ({"exc": tap["exc"]} if "exc" in tap
                    else {"result": tap.get("result")})
            self._problem(f"{where}: {asked} answered {got} in replay, "
                          f"the real object answered {want}", tap)

    def finish(self) -> TapReport:
        left = self.taps[self.pos:]
        if left:
            t = left[0]
            self._problem(f"tap seq {t['seq']} (t={t.get('t')}): "
                          f"{t.get('o')}.{t.get('m')} was tapped in the "
                          f"recording and replay never asked for it "
                          f"({len(left)} such tap(s))", t)
        return self.report
