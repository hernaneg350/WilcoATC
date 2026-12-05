"""The recording file: JSON Lines, versioned, with gap-free sequence numbers.

Line 1   header   {"type":"header","format":"wilcoatc-replay","version":1,...}
Lines    items    {"seq":0,"t":0.0,"tw":0.0,"dir":"in|out|ctl","kind":...,...}
Last     footer   {"type":"footer","items":N,"sha256":"..."}

``seq`` starts at 0 and has no gaps; file order is seq order. ``t`` is
monotonic seconds since session start, ``tw`` the same on the wall clock.
The footer's sha256 is over the exact bytes of every item line (each with its
trailing newline), so a truncated or edited file is detected.
A recording with no footer (the app was killed) is still readable; it is
reported as ``complete=False``.

Gzip (HI-30): the recorder writes the same text through gzip when the output
path ends in ``.gz``; readers detect gzip by its magic bytes (1f 8b), never by
extension, and stream it. While recording a gzip file the writer sync-flushes
about every second or every 500 items, so a killed recorder leaves a file that
is readable up to the last flush. A gzip stream that ends early is read as far
as it goes and reported as truncated, like a plain file with no footer.
"""

from __future__ import annotations

import gzip
import hashlib
import os
import json
import time as _time
import zlib
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator

from . import FORMAT_NAME, FORMAT_VERSION

DIRECTIONS = ("in", "out", "ctl")


class FormatError(ValueError):
    pass


def dumps(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def make_header(**fields: Any) -> dict:
    head = {"type": "header", "format": FORMAT_NAME, "version": FORMAT_VERSION}
    head.update(fields)
    return head


@dataclass
class Recording:
    header: dict
    items: list[dict]
    complete: bool = False
    footer: dict = field(default_factory=dict)
    #: why the file ended without a footer, when the reader knows ("" if not)
    note: str = ""


#: sync-flush a gzip recording after this many items or seconds (HI-30)
SYNC_ITEMS = 500
SYNC_SECONDS = 1.0
_monotonic = _time.monotonic

GZIP_MAGIC = b"\x1f\x8b"


def is_gzip(path) -> bool:
    """True when the file starts with the gzip magic bytes."""
    with open(path, "rb") as fh:
        return fh.read(2) == GZIP_MAGIC


def open_text(path):
    """Open a recording for reading as text lines, gzip or plain, detected by
    magic bytes. Streams; nothing is unpacked to disk."""
    if is_gzip(path):
        return gzip.open(path, "rt", encoding="utf-8", newline="\n")
    return open(path, "r", encoding="utf-8", newline="\n")


def open_for_write(path):
    """Text stream for a new recording: gzip when ``path`` ends in ``.gz``."""
    if str(path).lower().endswith(".gz"):
        return gzip.open(path, "wt", encoding="utf-8", newline="\n",
                         compresslevel=6)
    return open(path, "w", encoding="utf-8", newline="\n", buffering=1)


class Writer:
    """Writes one recording to a text stream. Not thread-safe by itself: the
    Recorder calls it under its lock."""

    def __init__(self, stream, header: dict, *, sync_flush: bool = False):
        self._s = stream
        self._hash = hashlib.sha256()
        self.count = 0
        # TextIOWrapper.flush() on a gzip stream is a Z_SYNC_FLUSH.
        self._sync = sync_flush
        self._since = 0
        self._last = _monotonic()
        stream.write(dumps(header) + "\n")
        self._sync_now()

    def _sync_now(self) -> None:
        if self._sync:
            self._s.flush()
            self._since = 0
            self._last = _monotonic()

    def write_item(self, item: dict) -> None:
        if item["seq"] != self.count:
            raise FormatError(f"seq {item['seq']} written at position {self.count}")
        line = dumps(item) + "\n"
        self._hash.update(line.encode("utf-8"))
        self._s.write(line)
        self.count += 1
        if self._sync:
            self._since += 1
            if (self._since >= SYNC_ITEMS
                    or _monotonic() - self._last >= SYNC_SECONDS):
                self._sync_now()

    def close(self, extra: dict | None = None) -> None:
        footer = dict(extra or {})
        footer.update({"type": "footer", "items": self.count,
                       "sha256": self._hash.hexdigest()})
        self._s.write(dumps(footer) + "\n")
        try:
            self._s.flush()
        except Exception:
            pass


def effective_source(rec: "Recording") -> dict:
    """What the run really read its aircraft state from (HI-26).

    The header's ``source_kind``/``sim_attached`` describe the source the
    engine held when it was *constructed* (always the manual one on a real
    run: ``Engine.start`` swaps in SimConnect later, engine.py:1277-1284), and
    replay builds its first source from them, so they stay as they are. The
    truth for the run is the footer's ``source_kind_final`` when the recorder
    closed cleanly, else the ``src`` of the ``state`` items."""
    foot = rec.footer or {}
    if foot.get("source_kind_final"):
        return {"kind": foot["source_kind_final"],
                "sim_attached": bool(foot.get("sim_attached_final")),
                "from": "footer"}
    srcs = []
    for item in rec.items:
        if item.get("kind") == "state" and item.get("src") not in srcs:
            srcs.append(item.get("src"))
    return {"kind": srcs[-1] if srcs else rec.header.get("source_kind"),
            "sim_attached": "simconnect" in srcs, "from": "state items",
            "seen": srcs}


def read_lines(lines: Iterable[str]) -> Recording:
    it: Iterator[str] = iter(lines)
    try:
        header = json.loads(next(it))
    except StopIteration:
        raise FormatError("empty recording")
    except (EOFError, gzip.BadGzipFile, zlib.error):
        raise FormatError("recording is cut off before its header "
                          "(gzip stream ends early)")
    if header.get("type") != "header" or header.get("format") != FORMAT_NAME:
        raise FormatError("not a wilcoatc-replay file")
    if int(header.get("version", 0)) > FORMAT_VERSION:
        raise FormatError(f"format version {header.get('version')} is newer "
                          f"than this reader ({FORMAT_VERSION})")
    digest = hashlib.sha256()
    items: list[dict] = []
    footer: dict = {}
    note = ""
    while True:
        try:
            raw = next(it)
        except StopIteration:
            break
        except (EOFError, gzip.BadGzipFile, zlib.error) as exc:
            # gzip stream cut off (recorder killed): keep what was read.
            note = f"gzip stream ends early ({exc})"
            footer = {}
            break
        if not raw.strip():
            continue
        if footer:
            raise FormatError("data after footer")
        try:
            obj = json.loads(raw)
        except ValueError:
            # A half-written last line is tolerated only when the gzip stream
            # also ends early; anywhere else a bad line is an error.
            try:
                next(it)
            except (EOFError, gzip.BadGzipFile, zlib.error):
                note = "gzip stream ends early (last line cut off)"
                break
            except StopIteration:
                pass
            raise
        if obj.get("type") == "footer":
            footer = obj
            continue
        if obj.get("seq") != len(items):
            raise FormatError(f"sequence gap: expected {len(items)}, "
                              f"got {obj.get('seq')}")
        if obj.get("dir") not in DIRECTIONS:
            raise FormatError(f"item {obj.get('seq')}: bad dir {obj.get('dir')!r}")
        digest.update((raw if raw.endswith("\n") else raw + "\n")
                      .encode("utf-8"))
        items.append(obj)
    if footer:
        if footer.get("items") != len(items):
            raise FormatError("footer item count does not match")
        if footer.get("sha256") != digest.hexdigest():
            raise FormatError("footer checksum does not match: file was edited")
    return Recording(header, items, complete=bool(footer), footer=footer,
                     note=note)


def read_file(path) -> Recording:
    with open_text(path) as handle:
        return read_lines(handle)


def finalized_name(src) -> str:
    """``x.wreplay`` -> ``x.finalized.wreplay``; ``x.wreplay.gz`` likewise."""
    s = str(src)
    gz = s.lower().endswith(".gz")
    base = s[:-3] if gz else s
    root, ext = os.path.splitext(base)
    return f"{root}.finalized{ext}" + (".gz" if gz else "")


def finalize_file(src, dst=None) -> tuple[str, int]:
    """Close a recording that has no footer (the recorder was killed).

    Writes a NEW file with every item that could be read and a footer saying
    ``closed_by: finalize``; ``src`` is never modified. Refuses a file that
    already has a footer. Returns (dst, item count)."""
    rec = read_file(src)
    if rec.complete:
        raise FormatError("already has a footer; nothing to finalize")
    dst = str(dst) if dst else finalized_name(src)
    if os.path.abspath(dst) == os.path.abspath(str(src)):
        raise FormatError("refusing to overwrite the source file")
    stream = open_for_write(dst)
    try:
        w = Writer(stream, rec.header)
        for item in rec.items:
            w.write_item(item)
        w.close({"closed_by": "finalize",
                 "finalized_from": os.path.basename(str(src)),
                 **({"read_note": rec.note} if rec.note else {})})
    finally:
        stream.close()
    return dst, len(rec.items)
