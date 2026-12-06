"""A happy-path stand-in for Microsoft Flight Simulator's SimConnect (HI-34).

WilcoATC's own simulator-side classes (``SimTraffic``, ``SimVehicles``,
``SimDoors``, ``SimSystems``, ``SimServicePoints``, ``SimAircraft``) talk to
the simulator through one object, the SimConnect wrapper session: its
``hSimConnect`` handle, its ``dll`` (a table of ctypes functions) and its
message hook (``my_dispatch_proc`` / ``my_dispatch_proc_rd``). This module is
a fake of exactly that layer, so those classes run UNCHANGED against it, with
no MSFS and no ``SimConnect`` package.

THE ASSUMPTION, STATED PLAINLY: this is a HAPPY-PATH mock. Every request the
classes make succeeds IMMEDIATELY:

* an AI aircraft / ground object create request is answered at once (at the
  next :meth:`FakeMSFS.pump`) with a fresh object id taken from a counter;
* moves, sets, events, removals are accepted; a read returns the last value
  written to that object (0.0 for a variable nobody wrote);
* door toggle and engine / light events change the matching variable at once;
* the pilot's own aircraft has the fixed object id :data:`USER_OBJECT_ID` and
  is the only object a by-type request reports;
* the one-per-second read-backs come every virtual second.

NOT reproduced: latency, refusals (``Exception`` messages), silence, delays,
swap failures, the simulator's own ground altitude / model data, other
aircraft in the world. Nothing here has been checked against the real
SimConnect library or a running MSFS: the classes' use of ``dll`` and the
message layouts were read from their code, not observed.

It is made easy to extend later: every DLL call's result code comes from
:meth:`FakeMSFS.result` (override it, or pass ``result=``, to refuse a call),
and ``queue_exception`` already builds the refusal message.

DETERMINISM: object ids and packet ids come from counters; nothing reads a
clock. Time is whatever the caller passes to :meth:`FakeMSFS.pump` (the
engine's virtual clock in the harness).

Unsupported calls FAIL LOUDLY: a DLL entry point the classes do not use today
raises :class:`FakeMSFSUnsupported` and is listed in ``FakeMSFS.unsupported``
(the classes catch exceptions, so tests assert that list is empty). The two
entry points that a 2020 library lacks (``AICreateNonATCAircraft_EX1`` and the
raw ``SimConnect`` library) are reported as absent, as the classes expect.
"""

from __future__ import annotations

import ctypes
import struct
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from ..integrations import aitraffic as _ai
from ..integrations import simaircraft as _sa

#: The pilot's own aircraft (SimConnect's "user" object, by its real id).
USER_OBJECT_ID = 1
#: The first id a created object gets; the next one is this plus one, ...
FIRST_OBJECT_ID = 100
#: The one-per-second read-back interval (virtual seconds).
SECOND_S = 1.0

# SIMCONNECT_PERIOD
PERIOD_NEVER = 0
PERIOD_ONCE = 1
PERIOD_SECOND = 4

_FLOAT64 = 4

#: Entry points a 2020 library does not have: reported absent, not unsupported.
ABSENT = frozenset({"AICreateNonATCAircraft_EX1", "SimConnect"})


class FakeMSFSUnsupported(RuntimeError):
    """The classes asked for something the mock does not implement."""


@dataclass
class FakeObject:
    object_id: int
    kind: str                       # "aircraft" | "simulated" | "user"
    title: str = ""
    callsign: str = ""
    request: int = 0
    vars: dict = field(default_factory=dict)       # NAME -> float
    frozen: set = field(default_factory=set)       # event names set to 1
    raw: dict = field(default_factory=dict)        # def id -> last raw bytes
    gear_down: bool | None = None


@dataclass
class _Sub:
    request: int
    definition: int
    object_id: int
    due: float | None = None        # None: at the next pump


class FakeSession:
    """What the SimConnect wrapper object looks like to the classes."""

    def __init__(self, msfs: "FakeMSFS", label: str = ""):
        self._msfs = msfs
        self.label = label or "<wilcoatc.replay.fakemsfs.FakeSession object>"
        self.hSimConnect = ctypes.c_void_p(0x5143)
        self.dll = FakeDll(msfs)
        self.my_dispatch_proc_rd = self.dll.DispatchProc(self.my_dispatch_proc)

    def __repr__(self) -> str:
        return self.label

    def my_dispatch_proc(self, data, size, context):
        """The wrapper's own dispatcher: what the message pump hands a message
        on to when no reader of ours took it ("Not Handled" in the real one)."""
        self._msfs.unhandled.append(int(data.contents.dwID))


class FakeDll:
    """The wrapper's ``dll``: the entry points the classes use, nothing else."""

    @staticmethod
    def DispatchProc(function):                 # noqa: N802 (the library's name)
        # The real one is a CFUNCTYPE factory; a Python function does the
        # same job when the "simulator" and the program share a process.
        return function

    def __init__(self, msfs: "FakeMSFS"):
        self._m = msfs

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        if name in ABSENT:
            raise AttributeError(name)
        self._m.unsupported.append(name)
        raise FakeMSFSUnsupported(
            f"the happy-path MSFS mock does not implement {name!r}")

    # -- definitions, events, subscriptions -----------------------------------

    def AddToDataDefinition(self, handle, definition, name, unit, datatype,
                            epsilon=0, datum_id=-1):          # noqa: N802
        m = self._m
        code = m._call("AddToDataDefinition", definition)
        if code == 0:
            m.definitions.setdefault(int(definition), []).append(
                (_name(name), int(datatype)))
        return code

    def MapClientEventToSimEvent(self, handle, event, name):  # noqa: N802
        code = self._m._call("MapClientEventToSimEvent", event)
        if code == 0:
            self._m.events[int(event)] = _name(name)
        return code

    def SubscribeToSystemEvent(self, handle, event, name):    # noqa: N802
        code = self._m._call("SubscribeToSystemEvent", event)
        if code == 0:
            self._m.system_events[int(event)] = _name(name)
        return code

    def UnsubscribeFromSystemEvent(self, handle, event):      # noqa: N802
        code = self._m._call("UnsubscribeFromSystemEvent", event)
        self._m.system_events.pop(int(event), None)
        return code

    def GetLastSentPacketID(self, handle, packet):            # noqa: N802
        # Not a send: it does not move the packet counter.
        packet = getattr(packet, "_obj", packet)
        packet.value = self._m.packet
        self._m.counts["GetLastSentPacketID"] = \
            self._m.counts.get("GetLastSentPacketID", 0) + 1
        return 0

    # -- objects -----------------------------------------------------------------

    def AICreateNonATCAircraft(self, handle, title, callsign, start,
                               request):                      # noqa: N802
        return self._m._create("aircraft", title, callsign, start, request)

    def AICreateSimulatedObject(self, handle, title, start, request):  # noqa: N802
        return self._m._create("simulated", title, b"", start, request)

    def AIRemoveObject(self, handle, object_id, request):     # noqa: N802
        return self._m._remove(object_id)

    def SetDataOnSimObject(self, handle, definition, object_id, flags,
                           array_count, size, data):          # noqa: N802
        return self._m._set(definition, object_id, array_count, size, data)

    def TransmitClientEvent(self, handle, object_id, event, value, group,
                            flags):                           # noqa: N802
        return self._m._event(object_id, event, value)

    def RequestDataOnSimObject(self, handle, request, definition, object_id,
                               period, flags=0, origin=0, interval=0,
                               limit=0):                      # noqa: N802
        return self._m._request(request, definition, object_id, period)

    def RequestDataOnSimObjectType(self, handle, request, definition, radius,
                                   kind):                     # noqa: N802
        return self._m._request_by_type(request, definition, radius, kind)


def _name(raw) -> str:
    if isinstance(raw, (bytes, bytearray)):
        raw = bytes(raw).decode("ascii", "ignore")
    return str(raw).strip().upper()


def _header(size_after: int, message_id: int) -> bytes:
    return struct.pack("<III", 12 + size_after, 1, message_id)


class FakeMSFS:
    """The simulator. ``session`` is what the classes' ``attach`` takes."""

    def __init__(self, *, result: Callable[..., int] | None = None,
                 user_object_id: int = USER_OBJECT_ID,
                 first_object_id: int = FIRST_OBJECT_ID,
                 keep_log: bool = False):
        self._result = result
        self.user_object_id = int(user_object_id)
        self._next_object = int(first_object_id)
        self.packet = 0
        self.objects: dict[int, FakeObject] = {
            self.user_object_id: FakeObject(self.user_object_id, "user")}
        self.definitions: dict[int, list[tuple[str, int]]] = {}
        self.events: dict[int, str] = {}
        self.system_events: dict[int, str] = {}
        self.counts: dict[str, int] = {}
        self.log: list | None = [] if keep_log else None
        self.unsupported: list[str] = []
        self.unhandled: list[int] = []      # message ids no reader took
        self.stray: list[tuple] = []        # writes/reads naming no object
        self.removed: list[int] = []
        self._queue: deque[bytes] = deque()
        self._subs: dict[int, _Sub] = {}
        self._now = 0.0
        self.pumps = 0
        self.session = FakeSession(self)
        self._release_registries()      # a dead session's leftovers, same id
        # Held until released: a recycled id() must never meet a pump the
        # classes registered (aitraffic._PUMPS is keyed by id).
        _ALIVE.append(self)

    # ----------------------------------------------------------------- helpers

    def label(self, text: str) -> None:
        """What ``repr(session)`` says (replay copies the recorded one so the
        ``attach`` command's argument compares equal)."""
        self.session.label = text

    def result(self, name: str, *args) -> int:
        """The result code of one DLL call. 0 is success, always, here."""
        if self._result is not None:
            return int(self._result(name, *args))
        return 0

    def _call(self, name: str, *args) -> int:
        self.counts[name] = self.counts.get(name, 0) + 1
        self.packet += 1
        if self.log is not None:
            self.log.append((name,) + args)
        return self.result(name, *args)

    def _release_registries(self) -> None:
        key = id(getattr(self, "session", None))
        for registry in (_ai._PUMPS, _ai._FRAMES):
            registry.pop(key, None)

    def release(self) -> None:
        """Forget this session in the classes' module registries."""
        self._release_registries()
        if self in _ALIVE:
            _ALIVE.remove(self)

    def _canon(self, object_id: int) -> int:
        object_id = int(object_id)
        return self.user_object_id if object_id == 0 else object_id

    # ------------------------------------------------------------------ objects

    def _create(self, kind, title, callsign, start, request) -> int:
        code = self._call("AICreate" + ("NonATCAircraft" if kind == "aircraft"
                                        else "SimulatedObject"), request)
        if code != 0:
            return code
        object_id = self._next_object
        self._next_object += 1
        obj = FakeObject(object_id, kind, _text(title), _text(callsign),
                         int(request))
        obj.vars.update({
            "PLANE LATITUDE": float(start.Latitude),
            "PLANE LONGITUDE": float(start.Longitude),
            "PLANE ALTITUDE": float(start.Altitude),
            "PLANE PITCH DEGREES": float(start.Pitch),
            "PLANE BANK DEGREES": float(start.Bank),
            "PLANE HEADING DEGREES TRUE": float(start.Heading),
            "SIM ON GROUND": float(start.OnGround),
            "AIRSPEED TRUE": float(start.Airspeed),
        })
        self.objects[object_id] = obj
        # The answer: at the next pump, never inside this call (the caller
        # writes the request down only after the call returns).
        self._queue.append(
            _header(8, _ai._assigned_message_id())
            + struct.pack("<II", int(request), object_id))
        return 0

    def _remove(self, object_id) -> int:
        code = self._call("AIRemoveObject", object_id)
        if code != 0:
            return code
        object_id = int(object_id)
        if self.objects.pop(object_id, None) is None:
            self.stray.append(("remove", object_id))
        else:
            self.removed.append(object_id)
        for request, sub in list(self._subs.items()):
            if sub.object_id == object_id:
                del self._subs[request]
        return 0

    def _set(self, definition, object_id, array_count, size, data) -> int:
        code = self._call("SetDataOnSimObject", definition)
        if code != 0:
            return code
        obj = self.objects.get(self._canon(object_id))
        if obj is None:
            self.stray.append(("set", int(object_id)))
            return 0
        inner = getattr(data, "_obj", data)
        raw = ctypes.string_at(ctypes.addressof(inner), int(size))
        obj.raw[int(definition)] = raw
        entries = self.definitions.get(int(definition), [])
        if entries and int(array_count) == 0 \
                and all(kind == _FLOAT64 for _, kind in entries) \
                and len(raw) >= 8 * len(entries):
            values = struct.unpack("<%dd" % len(entries),
                                   raw[:8 * len(entries)])
            for (name, _), value in zip(entries, values):
                obj.vars[name] = float(value)
        return 0

    def _event(self, object_id, event, value) -> int:
        code = self._call("TransmitClientEvent", event)
        if code != 0:
            return code
        obj = self.objects.get(self._canon(object_id))
        name = self.events.get(int(event), "")
        if obj is None:
            self.stray.append(("event", int(object_id)))
            return 0
        value = float(value)
        if name == "TOGGLE_AIRCRAFT_EXIT":
            key = "INTERACTIVE POINT OPEN:%d" % (int(value) - 1)
            obj.vars[key] = 0.0 if obj.vars.get(key, 0.0) >= 0.5 else 1.0
        elif name == "ENGINE_AUTO_START":
            obj.vars["GENERAL ENG COMBUSTION:1"] = 1.0
            obj.vars["TURB ENG N1:1"] = 30.0
        elif name == "ENGINE_AUTO_SHUTDOWN":
            obj.vars["GENERAL ENG COMBUSTION:1"] = 0.0
            obj.vars["TURB ENG N1:1"] = 0.0
        elif name in _LIGHTS:
            obj.vars[_LIGHTS[name]] = 1.0 if value >= 0.5 else 0.0
        elif name.startswith("FREEZE_"):
            (obj.frozen.add if value >= 0.5 else obj.frozen.discard)(name)
        elif name in ("GEAR_UP", "GEAR_DOWN"):
            obj.gear_down = name == "GEAR_DOWN"
        return 0

    # ------------------------------------------------------------------ requests

    def _request(self, request, definition, object_id, period) -> int:
        code = self._call("RequestDataOnSimObject", request)
        if code != 0:
            return code
        period = int(period)
        if period == PERIOD_NEVER:
            self._subs.pop(int(request), None)
        elif period == PERIOD_ONCE:
            self._queue.append(("data", int(request), int(definition),
                                int(object_id)))
        elif period == PERIOD_SECOND:
            self._subs[int(request)] = _Sub(int(request), int(definition),
                                            int(object_id))
        else:
            self.unsupported.append("RequestDataOnSimObject period %d" % period)
            raise FakeMSFSUnsupported(
                f"the happy-path MSFS mock does not implement period {period}")
        return 0

    def _request_by_type(self, request, definition, radius, kind) -> int:
        code = self._call("RequestDataOnSimObjectType", request)
        if code != 0:
            return code
        # The world has no other aircraft here; the pilot's own is always
        # reported (IS USER SIM), which is how its object id becomes known.
        self._queue.append(("user", int(request), int(definition)))
        return 0

    def queue_exception(self, send_id: int, code: int, index: int = 0) -> None:
        """A refusal, for a later extension: the message the classes read."""
        self._queue.append(
            _header(12, _ai._exception_message_id())
            + struct.pack("<III", int(code), int(send_id), int(index)))

    # ------------------------------------------------------------------ messages

    def _data_message(self, request, definition, object_id) -> bytes | None:
        obj = self.objects.get(self._canon(object_id))
        if obj is None:
            self.stray.append(("read", int(object_id)))
            return None
        entries = self.definitions.get(int(definition), [])
        values = [obj.vars.get(name, 0.0) for name, _ in entries]
        body = struct.pack("<7I", int(request), int(object_id),
                           int(definition), 0, 1, 1, len(entries))
        body += struct.pack("<%dd" % len(values), *values)
        return _header(len(body), _ai._RECV_SIMOBJECT_DATA) + body

    def _user_message(self, request, definition) -> bytes:
        message = _sa._ByTypeMessage()
        message.dwSize = ctypes.sizeof(message)
        message.dwVersion = 1
        message.dwID = _sa._bytype_message_id()
        message.dwRequestID = int(request)
        message.dwObjectID = self.user_object_id
        message.dwDefineID = int(definition)
        message.dwentrynumber, message.dwoutof = 1, 1
        message.is_user = 1.0
        return bytes(message)

    def _frame_message(self, event) -> bytes:
        body = struct.pack("<IIIff", 0, int(event), 0, 60.0, 1.0)
        return _header(len(body), _ai._RECV_EVENT_FRAME) + body

    def _deliver(self, raw: bytes) -> None:
        buffer = ctypes.create_string_buffer(raw, len(raw))
        data = ctypes.cast(buffer, ctypes.POINTER(_ai._Received))
        self.session.my_dispatch_proc_rd(data, len(raw), None)

    def _drain(self) -> int:
        n = 0
        while self._queue:
            item = self._queue.popleft()
            if isinstance(item, tuple):
                if item[0] == "data":
                    item = self._data_message(*item[1:])
                else:
                    item = self._user_message(*item[1:])
                if item is None:
                    continue
            self._deliver(item)
            n += 1
            if n > 100000:
                raise FakeMSFSUnsupported("message loop: the readers keep "
                                          "asking for more")
        return n

    def pump(self, now: float) -> int:
        """Deliver everything due at virtual time ``now``: the answers queued
        since the last pump, each subscription whose second is up, then one
        visual frame if somebody subscribed to ``Frame``. Returns how many
        messages were delivered. Same ``now`` twice delivers each periodic
        message once."""
        self._now = float(now)
        self.pumps += 1
        n = self._drain()
        for sub in list(self._subs.values()):
            if sub.due is None or sub.due <= now:
                sub.due = now + SECOND_S
                self._queue.append(("data", sub.request, sub.definition,
                                    sub.object_id))
        n += self._drain()
        for event, name in sorted(self.system_events.items()):
            if name == "FRAME":
                self._queue.append(self._frame_message(event))
        n += self._drain()
        return n

    # --------------------------------------------------------------- inspection

    def object_by_callsign(self, callsign: str) -> FakeObject | None:
        for obj in self.objects.values():
            if obj.callsign == callsign:
                return obj
        return None

    def var(self, object_id: int, name: str, default: float = 0.0) -> float:
        obj = self.objects.get(self._canon(object_id))
        return default if obj is None else obj.vars.get(name.upper(), default)

    def alive(self) -> list[int]:
        """The ids of the objects the program created and has not removed."""
        return sorted(i for i, o in self.objects.items() if o.kind != "user")


_LIGHTS = {
    "NAV_LIGHTS_SET": "LIGHT NAV",
    "BEACON_LIGHTS_SET": "LIGHT BEACON",
    "STROBES_SET": "LIGHT STROBE",
    "TAXI_LIGHTS_SET": "LIGHT TAXI",
    "LANDING_LIGHTS_SET": "LIGHT LANDING",
}

_ALIVE: list[FakeMSFS] = []


def _text(raw) -> str:
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw).decode("ascii", "ignore")
    return str(raw or "")


__all__ = ["FakeMSFS", "FakeSession", "FakeDll", "FakeObject",
           "FakeMSFSUnsupported", "USER_OBJECT_ID", "FIRST_OBJECT_ID"]
