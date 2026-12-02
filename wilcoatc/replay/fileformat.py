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
"""

from __future__ import annotations

import hashlib
import json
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


class Writer:
    """Writes one recording to a text stream. Not thread-safe by itself: the
    Recorder calls it under its lock."""

    def __init__(self, stream, header: dict):
        self._s = stream
        self._hash = hashlib.sha256()
        self.count = 0
        stream.write(dumps(header) + "\n")

    def write_item(self, item: dict) -> None:
        if item["seq"] != self.count:
            raise FormatError(f"seq {item['seq']} written at position {self.count}")
        line = dumps(item) + "\n"
        self._hash.update(line.encode("utf-8"))
        self._s.write(line)
        self.count += 1

    def close(self) -> None:
        self._s.write(dumps({"type": "footer", "items": self.count,
                             "sha256": self._hash.hexdigest()}) + "\n")
        try:
            self._s.flush()
        except Exception:
            pass


def read_lines(lines: Iterable[str]) -> Recording:
    it: Iterator[str] = iter(lines)
    try:
        header = json.loads(next(it))
    except StopIteration:
        raise FormatError("empty recording")
    if header.get("type") != "header" or header.get("format") != FORMAT_NAME:
        raise FormatError("not a wilcoatc-replay file")
    if int(header.get("version", 0)) > FORMAT_VERSION:
        raise FormatError(f"format version {header.get('version')} is newer "
                          f"than this reader ({FORMAT_VERSION})")
    digest = hashlib.sha256()
    items: list[dict] = []
    footer: dict = {}
    for raw in it:
        if not raw.strip():
            continue
        if footer:
            raise FormatError("data after footer")
        obj = json.loads(raw)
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
    return Recording(header, items, complete=bool(footer), footer=footer)


def read_file(path) -> Recording:
    with open(path, "r", encoding="utf-8", newline="\n") as handle:
        return read_lines(handle)
