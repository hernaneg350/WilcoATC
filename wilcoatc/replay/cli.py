"""``python -m wilcoatc.replay <command>``.

validate FILE            check format, sequence and checksum
inspect FILE             counts per kind and direction
diff RUN GOLDEN          normalise RUN (a recording/replay output) and diff
                         against GOLDEN; exit 1 when they differ, never writes
approve RUN GOLDEN       replace GOLDEN with RUN's normalised outbound stream
                         (the old golden is kept as GOLDEN.prev)
record / replay / synth  need the engine's dependencies (numpy, PyYAML,
                         ruamel.yaml); see engine_hooks (not in this layer)

Re-exec: replay runs with PYTHONHASHSEED=0 so set/str ordering is
pinned; ``--no-reexec`` disables that.
"""

from __future__ import annotations

import argparse
import collections
import os
import sys

from . import normalise as N
from .fileformat import (FormatError, effective_source, open_text,
                         read_file)


def _reexec_if_needed(argv) -> None:
    if os.environ.get("PYTHONHASHSEED") == "0" or "--no-reexec" in argv:
        return
    env = dict(os.environ, PYTHONHASHSEED="0")
    os.execve(sys.executable, [sys.executable, "-m", "wilcoatc.replay"]
              + list(argv), env)


def _load_normalised(path, keep_time):
    try:
        with open_text(path) as fh:
            first = fh.readline().encode("utf-8")
    except (EOFError, OSError, ValueError):
        first = b""      # unreadable start: read_file reports it properly
    if b'"type":"golden"' in first.replace(b" ", b""):
        return N.read_golden(path)[1]
    return N.normalise(read_file(path), keep_time=keep_time)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(prog="python -m wilcoatc.replay")
    p.add_argument("--no-reexec", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "inspect"):
        s = sub.add_parser(name); s.add_argument("file")
    for name in ("diff", "approve"):
        s = sub.add_parser(name)
        s.add_argument("run"); s.add_argument("golden")
        s.add_argument("--keep-time", action="store_true")
    for name in ("record", "replay", "synth"):
        # Their own options (-o, --navdb, ...) are parsed by engine_hooks.
        s = sub.add_parser(name, add_help=False)
        s.add_argument("--no-serialize", action="store_true")
    a, extra = p.parse_known_args(argv)
    if a.cmd in ("validate", "inspect", "diff", "approve") and extra:
        p.error(f"unrecognized arguments: {' '.join(extra)}")
    a.rest = extra

    try:
        if a.cmd == "validate":
            rec = read_file(a.file)
            print(f"ok: {len(rec.items)} items, "
                  f"{'complete' if rec.complete else 'NO FOOTER (truncated?)'}"
                  + (f" [{rec.note}]" if rec.note else ""))
            src = effective_source(rec)
            print(f"source: {src['kind']} (from {src['from']}); header "
                  f"(initial source): {rec.header.get('source_kind')}, "
                  f"sim_attached {rec.header.get('sim_attached')}")
            return 0 if rec.complete else 2
        if a.cmd == "inspect":
            rec = read_file(a.file)
            c = collections.Counter((i["dir"], i["kind"], bool(i.get("amb")))
                                    for i in rec.items)
            for (d, k, amb), n in sorted(c.items()):
                print(f"{d:4} {k:12} {n}" + ("  (ambient: outside any unit, "
                                              "not replayed)" if amb else ""))
            return 0
        if a.cmd == "diff":
            g = _load_normalised(a.golden, a.keep_time)
            r = _load_normalised(a.run, a.keep_time)
            d = N.diff_lines(g, r)
            if not d:
                print("identical")
                return 0
            sys.stdout.write(N.unified(g, r))
            print(f"{len(d)} difference block(s). If intended: "
                  f"python -m wilcoatc.replay approve {a.run} {a.golden}")
            return 1
        if a.cmd == "approve":
            lines = N.normalise(read_file(a.run), keep_time=a.keep_time)
            N.write_golden(a.golden, lines, {"from": os.path.basename(a.run)})
            print(f"approved {len(lines)} outbound lines -> {a.golden}")
            return 0
        # record / replay / synth
        try:
            from . import engine_hooks            # engine-dependent layer
        except ImportError as exc:
            print(f"{a.cmd}: the engine layer is not available here ({exc})",
                  file=sys.stderr)
            return 3
        _reexec_if_needed(argv)
        return engine_hooks.main(a.cmd, a.rest, serialize=not a.no_serialize)
    except FormatError as exc:
        print(f"format error: {exc}", file=sys.stderr)
        return 2
