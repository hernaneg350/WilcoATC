"""JSON-safe, reversible encoding of the values that cross a boundary.

Plain JSON cannot carry tuples, sets, bytes, non-string dict keys, NaN or
dataclasses, and the facility/taxi/approach results are made of exactly those.
Anything not plain is wrapped in a one-key object whose key starts with ``$``.
A real dict that has a ``$`` key is escaped as ``{"$d": [[k, v], ...]}``.
"""

from __future__ import annotations

import dataclasses
import re
import datetime as _dt
import enum
import importlib
import math
from pathlib import PurePath
from typing import Any

#: Classes that may be rebuilt on decode, besides anything under ``wilcoatc.``
#: Tests register their own with :func:`register`.
_REGISTRY: dict[str, type] = {}
_ADDRESS = re.compile(r" at 0x[0-9a-fA-F]+")
_TRUSTED_PREFIXES = ("wilcoatc.",)


def register(cls: type) -> type:
    _REGISTRY[f"{cls.__module__}.{cls.__qualname__}"] = cls
    return cls


def _qual(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


def _resolve(name: str) -> type:
    if name in _REGISTRY:
        return _REGISTRY[name]
    if not name.startswith(_TRUSTED_PREFIXES):
        raise ValueError(f"refusing to rebuild untrusted class {name!r}")
    module, _, rest = name.partition(".")
    parts = name.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        try:
            obj: Any = importlib.import_module(".".join(parts[:cut]))
        except ImportError:
            continue
        for attr in parts[cut:]:
            obj = getattr(obj, attr)
        return obj
    raise ImportError(name)


def _sort_key(item: Any) -> str:
    return repr(item)


def encode(value: Any, lenient: bool = True) -> Any:
    """``value`` as something ``json.dumps`` accepts and :func:`decode` undoes.

    With ``lenient`` an object of unknown type becomes ``{"$repr": ...}``
    (decoded as that string) instead of raising.
    """
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, enum.Enum):
        return {"$e": _qual(type(value)), "v": encode(value.value, lenient)}
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if math.isnan(value):
            return {"$f": "nan"}
        if math.isinf(value):
            return {"$f": "inf" if value > 0 else "-inf"}
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$b": bytes(value).hex()}
    if isinstance(value, list):
        return [encode(v, lenient) for v in value]
    if isinstance(value, tuple):
        return {"$t": [encode(v, lenient) for v in value]}
    if isinstance(value, (set, frozenset)):
        items = sorted(value, key=_sort_key)
        return {"$s": [encode(v, lenient) for v in items],
                "fz": isinstance(value, frozenset)}
    if isinstance(value, dict):
        if all(isinstance(k, str) and not k.startswith("$") for k in value):
            return {k: encode(v, lenient) for k, v in value.items()}
        return {"$d": [[encode(k, lenient), encode(v, lenient)]
                       for k, v in value.items()]}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {"$dc": _qual(type(value)),
                "f": {f.name: encode(getattr(value, f.name), lenient)
                      for f in dataclasses.fields(value)}}
    if isinstance(value, PurePath):
        return {"$p": str(value)}
    if isinstance(value, _dt.datetime):
        return {"$dt": value.isoformat()}
    if lenient:
        # Addresses differ per process; drop them so two runs compare equal.
        return {"$repr": _ADDRESS.sub("", repr(value))}
    raise TypeError(f"cannot encode {type(value).__name__}")


def decode(value: Any) -> Any:
    if isinstance(value, list):
        return [decode(v) for v in value]
    if not isinstance(value, dict):
        return value
    if len(value) >= 1 and next(iter(value)).startswith("$"):
        if "$b" in value:
            return bytes.fromhex(value["$b"])
        if "$t" in value:
            return tuple(decode(v) for v in value["$t"])
        if "$s" in value:
            items = [decode(v) for v in value["$s"]]
            return frozenset(items) if value.get("fz") else set(items)
        if "$d" in value:
            return {decode(k): decode(v) for k, v in value["$d"]}
        if "$f" in value:
            return float(value["$f"])
        if "$p" in value:
            from pathlib import Path
            return Path(value["$p"])
        if "$dt" in value:
            return _dt.datetime.fromisoformat(value["$dt"])
        if "$repr" in value:
            return value["$repr"]
        if "$e" in value:
            return _resolve(value["$e"])(decode(value["v"]))
        if "$dc" in value:
            cls = _resolve(value["$dc"])
            obj = object.__new__(cls)           # bypass __init__ and frozen
            for k, v in value["f"].items():
                object.__setattr__(obj, k, decode(v))
            return obj
    return {k: decode(v) for k, v in value.items()}
