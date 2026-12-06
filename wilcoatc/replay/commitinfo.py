"""Which commit a recording was made on, and which one a replay ran on (HI-42).

A recording is only meaningful against the code that made it, and the harness
changes (HI-37 to HI-40 each changed what a recording holds or how it replays).
Two sources, both written into the header as ``code_commit``:

* ``git``: the checkout's HEAD, its branch, and whether tracked files differ
  from it (``dirty``). Needs the ``git`` program and a checkout.
* ``config``: a ``commit:`` line at the top level of the config file the
  recording was started with, put there by whoever sets the scenario up. The
  program ignores the key (unknown top-level keys are not read), so it costs
  nothing; it is what a machine without git can still report, and it lets the
  recorder say when the checkout is not the commit the config asked for.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_PINNED = re.compile(r"""^commit\s*:\s*['"]?([0-9A-Za-z._/-]+)['"]?\s*(#.*)?$""")


def _git(*args: str, cwd=ROOT, timeout: float = 5.0):
    try:
        done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                              text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, type(exc).__name__
    if done.returncode != 0:
        return None, (done.stderr.strip() or f"exit {done.returncode}")[:120]
    return done.stdout.strip(), ""


def from_git(root=ROOT) -> dict:
    full, why = _git("rev-parse", "HEAD", cwd=root)
    if not full:
        return {"commit": None, "source": "git", "reason": why or "no output"}
    branch, _ = _git("rev-parse", "--abbrev-ref", "HEAD", cwd=root)
    changed, _ = _git("status", "--porcelain", "--untracked-files=no", cwd=root)
    return {"commit": full, "short": full[:7], "branch": branch or "",
            "dirty": bool(changed), "source": "git"}


def pinned_in_config(path) -> str | None:
    """The ``commit:`` value of a config file, or None (no file, no key)."""
    if not path:
        return None
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        found = _PINNED.match(line.rstrip())
        if found:
            return found.group(1)
    return None


def config_argument(app: list[str]) -> str | None:
    """The value of ``--config`` in the arguments given to the wilcoatc CLI."""
    for i, arg in enumerate(app):
        if arg == "--config" and i + 1 < len(app):
            return app[i + 1]
        if arg.startswith("--config="):
            return arg.split("=", 1)[1]
    return None


def _same(pinned: str, full: str) -> bool:
    pinned = pinned.lower()
    return len(pinned) >= 7 and full.lower().startswith(pinned)


def describe(config_path=None, root=ROOT) -> dict:
    """What goes into a header (and a replay's output): ``git``, ``config``
    (the pinned value or None) and ``match`` (None unless both are known)."""
    git = from_git(root)
    pinned = pinned_in_config(config_path)
    match = None
    if pinned and git.get("commit"):
        match = _same(pinned, git["commit"])
    return {"git": git, "config": pinned, "match": match}


def line(info: dict | None) -> str:
    """One human line: ``92cc1e4 on brain-migration`` and what is off."""
    if not info:
        return "an unknown commit (the recording predates HI-42)"
    git = info.get("git") or {}
    if git.get("commit"):
        text = f"{git['short']} on {git.get('branch') or '?'}"
        if git.get("dirty"):
            text += ", with changes to tracked files"
    elif info.get("config"):
        text = f"{info['config']} (from the config; git said: {git.get('reason')})"
    else:
        text = f"an unknown commit (git said: {git.get('reason')})"
    if info.get("match") is False:
        text += f"; the config asks for {info['config']}"
    return text
