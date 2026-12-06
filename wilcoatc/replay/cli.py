"""``python -m wilcoatc.replay <command>``.

validate FILE            check format, sequence and checksum
inspect FILE             counts per kind and direction
diff RUN GOLDEN          normalise RUN (a recording/replay output) and diff
                         against GOLDEN; exit 1 when they differ, never writes
approve RUN GOLDEN       replace GOLDEN with RUN's normalised outbound stream
                         (the old golden is kept as GOLDEN.prev)
stop FILE                ask a running recorder to close FILE (creates
                         FILE.stop); needs no keyboard
finalize FILE [-o OUT]   close a recording that has no footer, into a NEW
                         file (closed_by: finalize); FILE is never modified
record / replay / synth  need the engine's dependencies (numpy, PyYAML,
                         ruamel.yaml); see engine_hooks (not in this layer)

Re-exec: replay runs with PYTHONHASHSEED=0 so set/str ordering is
pinned; ``--no-reexec`` disables that.
"""

from __future__ import annotations

import argparse
import collections
import os
import subprocess
import sys
import time

from . import normalise as N
from .fileformat import (FormatError, effective_source, finalize_file,
                         open_text, read_file)


#: how long the parent waits for its child to close the recording after the
#: first Ctrl+C, and then for it to die after terminate() (HI-25)
CHILD_GRACE_S = 10.0
CHILD_KILL_S = 5.0


def _run_child(cmd, env, *, popen=None, grace=CHILD_GRACE_S,
               kill_wait=CHILD_KILL_S, err=None) -> int:
    """Run ``cmd`` as a child on the same console and return its exit code.

    The console sends Ctrl+C to the child too, so it stops the recorder and
    writes the footer itself; the parent only has to outlive it. It waits at
    most ``grace`` seconds after the first Ctrl+C. A second Ctrl+C, or the
    timeout, stops the child (terminate, then kill) and returns 130: a child
    that hangs can never leave the parent unstoppable."""
    err = err or sys.stderr
    child = (popen or subprocess.Popen)(cmd, env=env)
    deadline = None
    while True:
        try:
            left = None if deadline is None else max(0.0, deadline - time.monotonic())
            return child.wait(timeout=left)
        except KeyboardInterrupt:
            if deadline is not None:
                break                                # second Ctrl+C: force
            deadline = time.monotonic() + grace
            print(f"stopping: waiting up to {grace:.0f} s for the recorder to "
                  "close its file (Ctrl+C again to force)", file=err)
        except subprocess.TimeoutExpired:
            break
    child.terminate()
    try:
        child.wait(timeout=kill_wait)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        child.kill()
        child.wait()
    print("the recorder did not stop in time and was terminated; the "
          "recording may have no footer", file=err)
    return 130


def _reexec_if_needed(argv):
    """Pin ``PYTHONHASHSEED=0`` by running the same command again.

    POSIX: ``os.execve`` replaces the process and never returns. Windows has
    no true ``execve`` (it segfaulted there, HI-25), so a child process runs
    the command and its exit code is returned. None: nothing to do."""
    if os.environ.get("PYTHONHASHSEED") == "0" or "--no-reexec" in argv:
        return None
    env = dict(os.environ, PYTHONHASHSEED="0")
    cmd = [sys.executable, "-m", "wilcoatc.replay"] + list(argv)
    if sys.platform == "win32":
        return _run_child(cmd, env)
    os.execve(sys.executable, cmd, env)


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
    s = sub.add_parser("stop"); s.add_argument("file")
    s = sub.add_parser("finalize"); s.add_argument("file")
    s.add_argument("-o", "--out", default="")
    for name in ("diff", "approve"):
        s = sub.add_parser(name)
        s.add_argument("run"); s.add_argument("golden")
        s.add_argument("--keep-time", action="store_true")
    for name in ("record", "replay", "synth"):
        # Their own options (-o, --navdb, ...) are parsed by engine_hooks.
        s = sub.add_parser(name, add_help=False)
        s.add_argument("--no-serialize", action="store_true")
    a, extra = p.parse_known_args(argv)
    if a.cmd in ("validate", "inspect", "diff", "approve", "stop",
                 "finalize") and extra:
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
            seam = rec.header.get("seam")
            print(f"seam: {seam}" if seam is not None else
                  "seam: 1 (no field in the header: the original seam, "
                  "every boundary member recorded)")
            if int(seam or 1) >= 3:
                print("replays the simulator-object classes against a "
                      "happy-path MSFS mock (instant success); real latency "
                      "and refusals are not reproduced")
            if rec.footer.get("ticks") is not None:
                print(f"ticks: {rec.footer['ticks']}")
            from . import commitinfo
            print(f"recorded on commit {commitinfo.line(rec.header.get('code_commit'))}")
            if rec.complete:
                by = rec.footer.get("closed_by")
                print(f"closed by: {by}" if by else
                      "footer not written by the recorder (hand-made or "
                      "older format): this is not proof of a clean stop")
            return 0 if rec.complete else 2
        if a.cmd == "stop":
            from . import shutdown
            path = shutdown.stop_path(a.file)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("stop\n")
            print(f"stop requested: {path} (the recorder removes it and "
                  "closes the recording)")
            return 0
        if a.cmd == "finalize":
            dst, n = finalize_file(a.file, a.out or None)
            print(f"finalized {n} items -> {dst} (closed_by: finalize; the "
                  "original is untouched)")
            return 0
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
        code = _reexec_if_needed(argv)
        if code is not None:
            return code
        return engine_hooks.main(a.cmd, a.rest, serialize=not a.no_serialize)
    except FormatError as exc:
        print(f"format error: {exc}", file=sys.stderr)
        return 2
