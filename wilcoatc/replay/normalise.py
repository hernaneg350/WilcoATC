"""Normalise a replay run for comparison, diff it, and approve goldens.

A golden is the *normalised outbound stream*: only ``dir == "out"`` items,
each reduced to its deterministic content. Stripped: seq, t, tw, overlap,
``at``/``time``/``session``/``thread``/``id`` anywhere (including inside
``radio_log`` rows), and unit ids. Floats are rounded to 3 places. Times can
be kept with ``keep_time=True`` (rounded to 1 ms) for timing-sensitive diffs.
Items flagged ``amb`` (emitted outside any unit, so no replay can reproduce
them) are left out. Order is preserved: the diff is an in-order sequence diff, not a set compare.
"""

from __future__ import annotations

import difflib
import json
import os
import shutil
from typing import Any

from .fileformat import dumps, read_file, Recording

VOLATILE = frozenset({"seq", "t", "tw", "tk", "tm", "overlap", "at", "time", "session",
                      "thread", "threadName", "id", "unit", "created",
                      "duration_ms", "ms"})


def _clean(value: Any, drop: frozenset) -> Any:
    if isinstance(value, dict):
        return {k: _clean(v, drop) for k, v in sorted(value.items())
                if k not in drop}
    if isinstance(value, list):
        return [_clean(v, drop) for v in value]
    if isinstance(value, float):
        r = round(value, 3)
        return 0.0 if r == 0 else r        # no "-0.0"
    return value


def normalise(rec: Recording | list[dict], *, keep_time: bool = False,
              extra_drop: tuple = ()) -> list[str]:
    items = rec.items if isinstance(rec, Recording) else rec
    drop = set(VOLATILE) | set(extra_drop)
    if keep_time:
        drop.discard("t")
    drop = frozenset(drop)
    lines = []
    for it in items:
        if it.get("dir") != "out" or it.get("amb"):
            continue
        lines.append(dumps(_clean(it, drop)))
    return lines


def diff_lines(golden: list[str], run: list[str]) -> list[dict]:
    """Structured in-order differences: [{op, golden_at, run_at, golden, run}]."""
    out = []
    sm = difflib.SequenceMatcher(a=golden, b=run, autojunk=False)
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            continue
        out.append({"op": op, "golden_at": a0, "run_at": b0,
                    "golden": golden[a0:a1], "run": run[b0:b1]})
    return out


def unified(golden: list[str], run: list[str], gname="golden", rname="run") -> str:
    def pretty(ls):
        return [json.dumps(json.loads(x), sort_keys=True, ensure_ascii=False)
                + "\n" for x in ls]
    return "".join(difflib.unified_diff(pretty(golden), pretty(run),
                                        gname, rname, n=2))


def write_golden(path, lines: list[str], meta: dict | None = None) -> None:
    path = os.fspath(path)
    if os.path.exists(path):
        shutil.copyfile(path, path + ".prev")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(dumps({"type": "golden", "version": 1, **(meta or {}),
                        "lines": len(lines)}) + "\n")
        for ln in lines:
            fh.write(ln + "\n")


def read_golden(path) -> tuple[dict, list[str]]:
    with open(path, "r", encoding="utf-8", newline="\n") as fh:
        rows = fh.read().splitlines()
    head = json.loads(rows[0])
    if head.get("type") != "golden":
        raise ValueError("not a golden file")
    return head, rows[1:]
