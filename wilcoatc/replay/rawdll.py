"""Raw ctypes tier: every call across a SimConnect DLL, as evidence.

v1 RECORDS this tier but does not REPLAY it (replay is at the wrapper/proxy
level). The item shapes below are fixed now so a later DLL-level fake can be
built without a format change:

``out/raw_out``  {"fn": "SimConnect_SetDataOnSimObject",
                  "args": [ARG, ...], "ret": ARG|null, "after": {idx: ARG}}
``in/raw_in``    {"cb": "dispatch", "size": N, "hex": "..."}   (payload bytes)

ARG is one of
  {"t": "i", "v": int} | {"t": "f", "v": float} | {"t": "s", "v": str}
  {"t": "b", "hex": str}                    bytes / c_char_p value
  {"t": "mem", "ctype": "Name", "hex": str} a ctypes object or ``byref`` of
                                            one, by value (struct bytes)
  {"t": "ptr"}                              an address (not stable, dropped)
  {"t": "none"} | {"t": "repr", "v": str}
``after`` holds out-parameters whose bytes changed during the call (for
example the buffer GetNextDispatch fills), keyed by argument index.

Hook points on Windows (UNTESTED against real SimConnect, tested here against
fake functions): ``wilcoatc.sim.serial.locked`` wraps every entry point of
the wrapper's DLL object, so patching it sees every outbound call;
``wrap_dispatch_maker`` taps the DispatchProc factory for inbound payloads.
"""

from __future__ import annotations

import ctypes
import functools
from typing import Any, Callable


def _mem(obj) -> dict:
    size = ctypes.sizeof(obj)
    return {"t": "mem", "ctype": type(obj).__name__,
            "hex": ctypes.string_at(ctypes.addressof(obj), size).hex()}


def encode_arg(a: Any) -> dict:
    if a is None:
        return {"t": "none"}
    if isinstance(a, bool):
        return {"t": "i", "v": int(a)}
    if isinstance(a, int):
        return {"t": "i", "v": a}
    if isinstance(a, float):
        return {"t": "f", "v": a}
    if isinstance(a, str):
        return {"t": "s", "v": a}
    if isinstance(a, (bytes, bytearray)):
        return {"t": "b", "hex": bytes(a).hex()}
    inner = getattr(a, "_obj", None)            # byref(x)
    if inner is not None and not isinstance(a, ctypes._SimpleCData):
        try:
            return _mem(inner)
        except Exception:
            return {"t": "ptr"}
    if isinstance(a, ctypes._SimpleCData):
        v = a.value
        if isinstance(v, (int, float, str)):
            return encode_arg(v)
        if isinstance(v, bytes):
            return encode_arg(v)
        return {"t": "ptr"}
    if isinstance(a, (ctypes.Structure, ctypes.Union, ctypes.Array)):
        return _mem(a)
    if isinstance(a, ctypes._Pointer):
        return {"t": "ptr"}
    return {"t": "repr", "v": repr(a)}


def _mem_args(args) -> dict[int, bytes]:
    out: dict[int, bytes] = {}
    for i, a in enumerate(args):
        enc = encode_arg(a)
        if enc.get("t") == "mem":
            out[i] = bytes.fromhex(enc["hex"])
    return out


def wrap_function(fn: Callable, name: str, recorder) -> Callable:
    """Record each call of ``fn``: args before, return value, and any
    memory argument that changed during the call."""
    if getattr(fn, "_wilco_raw", False):
        return fn

    @functools.wraps(fn)
    def call(*args, **kwargs):
        before = [encode_arg(a) for a in args]
        mems = _mem_args(args)
        ret = fn(*args, **kwargs)
        after = {}
        for i, a in enumerate(args):
            if i in mems:
                now = encode_arg(a)
                if bytes.fromhex(now["hex"]) != mems[i]:
                    after[str(i)] = now
        fields = {"fn": name, "args": before, "ret": encode_arg(ret)}
        if after:
            fields["after"] = after
        recorder.emit("out", "raw_out", **fields)
        return ret
    call._wilco_raw = True
    return call


def wrap_dll(dll, recorder, prefix: str = "SimConnect_") -> int:
    """Wrap, in place, every ctypes entry point on a DLL-like object (the
    ones with ``argtypes``, as sim.serial.serialize decides). Returns count."""
    n = 0
    for attr in dir(dll):
        if attr.startswith("_") or attr == "DispatchProc":
            continue
        try:
            value = getattr(dll, attr)
        except Exception:
            continue
        if callable(value) and hasattr(value, "argtypes"):
            name = getattr(value, "__name__", None) or prefix + attr
            try:
                setattr(dll, attr, wrap_function(value, name, recorder))
                n += 1
            except Exception:
                continue
    return n


def patch_serial_locked(recorder):
    """Make ``wilcoatc.sim.serial.locked`` also record. Returns an undo."""
    from ..sim import serial

    original = serial.locked

    def locked(function):
        name = getattr(function, "__name__", repr(function))
        return original(wrap_function(function, name, recorder))
    serial.locked = locked

    def undo():
        serial.locked = original
    return undo


def wrap_dispatch_maker(maker: Callable, recorder) -> Callable:
    """``maker`` is a CFUNCTYPE class (DispatchProc). The returned factory
    builds callbacks that log the inbound payload before delegating."""
    def make(py_callback):
        def tapped(data, size, context):
            try:
                addr = ctypes.cast(data, ctypes.c_void_p).value
                payload = ctypes.string_at(addr, int(size)) if addr else b""
                recorder.emit("in", "raw_in", cb="dispatch", size=int(size),
                              hex=payload.hex())
            except Exception:
                pass
            return py_callback(data, size, context)
        return maker(tapped)
    return make
