"""Engine-dependent half of the harness: record hooks, fakes, replay driver.

Nothing in wilcoatc imports this. It patches the UNCHANGED engine from
outside (class-level wrappers, module-attribute swaps) and undoes it.

Three layers, all driven by one :class:`Hooks` instance:

* **observers** (record and replay): every outbound thing the engine does
  that a user or the simulator could notice. ``Engine.speak`` -> ``tx``,
  ``Engine.emit`` -> ``ui``, ``RADIO.write`` -> ``radio_log``, source writes
  -> ``sim_write``, boundary commands -> ``cmd``.
* **drivers** (record only): what makes the engine act. Ticks, typed or
  transcribed pilot calls, entry points, worker threads. Each is a *unit*
  (recorder.py); the replay delivers them back in the recorded order.
* **answers** (record: capture; replay: serve): state frames, simvar reads,
  STT results, boundary query results, device status.

Behaviour changes while recording (also in docs/REPLAY_FORMAT.md):
  1. unit lock (each tick / entry-point call / worker body is atomic);
  2. ``hash()`` shim in atc.traffic and atc.live;
  3. unseeded ``random.Random()`` in three atc modules gets a derived seed,
     and global ``random`` is seeded;
  4. ``threading`` in ``wilcoatc.engine`` is a proxy whose Thread wraps worker
     bodies in units;
  5. proxies on the boundary objects (engine.facilities, ...) and on the
     player/cabin/microphone/recogniser/provider objects.
"""

from __future__ import annotations

import atexit
import asyncio
import contextlib
import dataclasses
import functools
import hashlib
import inspect
import os
import platform
import random
import sys
import tempfile
import threading as _real_threading
import time as _time
import types
from pathlib import Path
from typing import Any

from . import boundary as B
from . import clock as C
from . import commitinfo, core, seeding, shutdown
from .codec import decode, encode
from .fileformat import Recording, open_for_write, read_file
from .recorder import Recorder, UnitBusy

# ---------------------------------------------------------------------------
# what is wrapped
# ---------------------------------------------------------------------------

#: Public Engine methods that something outside the tick/pilot path calls
#: (the panel, the CLI, tests). Wrapped as drivers when outermost.
ENTRY_POINTS = ("start", "play_atis", "set_radio", "swap_radio", "set_squawk",
                "begin_session", "apply_flight_plan", "load_flight_plan",
                "use_route",
                "load_route_text", "first_officer_transmits", "tune",
                "refresh_state",
                # HI-31: they look like reads but write engine state (the
                # weather and ATIS caches, the letter roll, the approaches
                # worker, engine.py:1905-2083). The panel's snapshot() calls
                # them from its own thread every ~0.4 s, so each call is a
                # unit and replay makes the same call at the same position.
                "weather_for", "atis_for")

#: Entry points the panel POLLS from its asyncio event loop (``snapshot()``,
#: every 0.4 s, ``web/server.py:2153``). A unit holds the unit lock for as long
#: as it runs, and a tick can run for 20 s or more (a slow simulator call, a
#: speech synthesis), so waiting for it froze the event loop and the in-game
#: panel lost its connection (HI-38). On the loop thread these do not wait:
#: when another unit is running the last result is returned and nothing is
#: recorded, which replay reproduces because nothing happened.
PANEL_POLLED = ("weather_for", "atis_for")

#: The label of the worker thread ``Engine.end_transmission`` starts for a
#: spoken call (engine.py:2804). Replay does not run ``end_transmission``; it
#: delivers this unit as a ``handle_transmission`` call (HI-06).
TRANSMISSION_WORKER = "Engine._handle_transmission"

#: Thread bodies that loop for the life of the process. They are NOT units
#: (one would hold the unit lock for ever); their ``_one_tick`` calls are.
LOOPING_TARGETS = frozenset({"Engine._situation_loop"})

#: engine attribute -> (queries, commands). Properties among the queries are
#: found automatically. Classified from the signatures in integrations/*;
#: anything not listed is forwarded unrecorded (evidence tier, see docs).
BOUNDARIES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "facilities": (("available", "frequencies", "describe"),
                   ("open", "close")),
    "simground": (("layout",), ()),
    "simapproaches": (("approaches",), ()),
    "simrunways": (("for_airport", "patterns"), ()),
    "simtraffic": (("available", "count", "refused", "has", "failed",
                    "title_of", "level_of", "swapping", "target_level",
                    "has_detailed", "livery_matches", "livery_of",
                    "objects_of", "object_id", "read_position",
                    "height_above_ground", "resting_pitch", "drawing",
                    "describe"),
                   ("attach", "detach", "sync")),
    "simvehicles": (("available", "refused", "count", "has", "discovering",
                     "listed_gsx", "title_for", "smooth", "rates", "raised",
                     "describe"),
                    ("attach", "detach", "sync", "set_prefer_gsx")),
    "simdoors": (("available", "is_the_pilot", "can_push", "moving",
                  "open_now", "phase", "plan", "describe"),
                 ("attach", "detach", "register", "want", "forget", "carry",
                  "sync", "tick")),
    "simsystems": (("available", "is_the_pilot", "plan", "describe"),
                   ("attach", "detach", "sync", "tick")),
    "servicepoints": (("available", "points", "standing"),
                      ("attach", "detach", "ask")),
    "simwatch": (("available", "count", "poll", "describe"),
                 ("attach", "detach", "request")),
    "gsx": (("can_ask", "poll", "notice", "asking", "changed", "state"),
            ("attach", "request", "start_pushback")),
    "online": (("enabled", "controllers", "error", "age_s", "known",
                "working", "atis_for", "at", "on_frequency", "refresh"),
               ("poll",)),
    "weather_provider": (("metar", "nearest_metar"), ()),
    # The pilot's recorded cabin announcements on disk (engine.py:260,
    # audio/announcements.py): which file plays is a recorded answer (HI-23).
    "announcements": (("pick", "available", "count", "airlines"), ("forget",)),
}

#: The version of the seam a recording was made with, in its header as
#: ``seam``. 1 (also: no field) is the original seam: every member of
#: ``BOUNDARIES`` is a recorded answer and replay serves it. 2 (HI-32): the
#: members of ``RUN_REAL`` are not recorded and replay runs them for real.
#: 3 (HI-35): the simulator-side classes (``RUN_REAL_3``) run for real in
#: replay, their commands included, against the happy-path MSFS mock
#: (``fakemsfs.py``); their answers are not recorded. Replay keeps the strict
#: old behaviour for a file with no ``seam`` (seam 1) and for seam 2.
SEAM = 3

#: Members that are class B in docs/SEAM_AUDIT.md (internal bookkeeping) AND
#: provably safe to run for real in replay today: everything that fills the
#: state they read is code that also runs in replay, or an input that is
#: recorded. Every other class-B member stays a recorded answer; why, member
#: by member, is in docs/SEAM_AUDIT.md "Stage 1 outcome". Only members of
#: ``BOUNDARIES`` queries may be listed.
#:   online.enabled: ``self.provider in PROVIDERS`` (integrations/network.py:
#:     229); ``provider`` is assigned once, in ``__init__`` from
#:     ``config.network.provider`` (network.py:217; no other writer in
#:     wilcoatc/), and replay builds its engine from the recorded config.
#:   simtraffic.has_detailed: ``_titles_at(DETAILED, ...)`` reads only
#:     ``lod_models`` (set in ``Engine.__init__`` from config, engine.py:424)
#:     and module tables (aitraffic.py:841-885, 613-623). ``liveries`` is
#:     consulted but dropped on the detailed level, hence ``_ReplayLiveries.
#:     models``.
RUN_REAL: dict[str, tuple[str, ...]] = {
    "online": ("enabled",),
    "simtraffic": ("has_detailed",),
}


#: Seam 3 (HI-35), on top of ``RUN_REAL``: the queries of WilcoATC's own
#: simulator-side classes whose state is produced ONLY by code that runs in
#: replay (the class's own commands and the dispatch callbacks the mock
#: delivers) and by the happy-path mock, or by config. Evidence member by
#: member: docs/SEAM_AUDIT.md section 9. Left recorded on purpose, and why:
#:   simtraffic.livery_matches, livery_of: functions of the FSLTL table on
#:     the user's disk and of MSFS's livery enumeration (a private DLL
#:     session replay stubs to []); real data, not a happy-path event.
#:   simtraffic.read_position, height_above_ground, resting_pitch: MSFS's own
#:     measurements (the scenery's ground altitude, the model's static pitch);
#:     the mock cannot know them (an unwritten variable reads 0.0).
#:   simvehicles.title_for, listed_gsx, discovering: the list of ground
#:     vehicles MSFS has installed (private DLL session, a worker thread).
#:   servicepoints.points, standing: where the doors of each model are; the
#:     mock answers every model with no points.
#:   simwatch.count, poll, describe: the world's other aircraft.
#:   gsx, facilities, simground, simapproaches, simrunways, simfixes: not
#:     simulator-side classes of this kind, or real world data (unchanged).
RUN_REAL_3: dict[str, tuple[str, ...]] = {
    "simtraffic": ("available", "count", "refused", "has", "failed",
                   "title_of", "level_of", "swapping", "target_level",
                   "objects_of", "object_id", "drawing", "describe"),
    "simvehicles": ("available", "refused", "count", "has", "smooth",
                    "rates", "raised", "describe"),
    "simdoors": ("available", "is_the_pilot", "can_push", "moving",
                 "open_now", "phase", "plan", "describe"),
    "simsystems": ("available", "is_the_pilot", "plan", "describe"),
    "servicepoints": ("available",),
    "simwatch": ("available",),
}

#: Seam 3: the commands of these objects call the real object in replay (and
#: are still recorded as ``cmd`` outputs and compared). Every command of every
#: object in ``RUN_REAL_3``; none of them is answered from the recording.
REAL_COMMANDS: dict[str, tuple[str, ...]] = {
    attr: BOUNDARIES[attr][1] for attr in RUN_REAL_3}


def boundaries_for(seam: int = SEAM) -> dict[str, tuple[tuple[str, ...], tuple[str, ...]]]:
    """``BOUNDARIES`` as the given seam records and replays it: at seam 2 the
    ``RUN_REAL`` members are left out (forwarded, never recorded or served),
    at seam 3 the ``RUN_REAL_3`` members as well."""
    if int(seam) < 2:
        return BOUNDARIES
    left_out = dict(RUN_REAL)
    if int(seam) >= 3:
        for attr, names in RUN_REAL_3.items():
            left_out[attr] = tuple(left_out.get(attr, ())) + tuple(names)
    return {attr: (tuple(n for n in queries if n not in left_out.get(attr, ())),
                   commands)
            for attr, (queries, commands) in BOUNDARIES.items()}


# ---------------------------------------------------------------------------
# seam 3: the stand-in simulator
# ---------------------------------------------------------------------------


def _virtual_now() -> float:
    """The engine's own clock (virtual under the harness): what the engine
    passes to ``sync`` and friends, and so what the mock is pumped with."""
    return sys.modules["wilcoatc.engine"].time.monotonic()


def _real_run(msfs, attr: str, target) -> "B.RealRun":
    """How a replay stub (or a recording with a stand-in simulator) runs
    ``attr``'s commands for real: inside a boundary call. The mock's answers
    are NOT delivered here but at the start of the next tick
    (:func:`deliver_replies`, HI-37): live, MSFS's reply reaches the program
    after the tick that asked has gone on, never inside the call."""
    def after(command, result):
        with _inside_source():
            if attr == "simwatch" and command == "attach" and result:
                # The first thing a live ``poll`` does: ask MSFS what aircraft
                # it has. The mock answers with the pilot's own, whose object
                # id is how ``user_object_id`` becomes known (the gap found in
                # stage 1). Real code, real request, mock answer.
                target.request()
    return B.RealRun(_inside_source, _quiet, after)


def deliver_replies() -> None:
    """Hand the stand-in simulator's queued answers to the sim-side classes.
    Called once, at the start of every tick unit, in a recording with a
    stand-in simulator and in replay alike (HI-37): an aeroplane asked for in
    tick N is drawn from tick N+1 on, as it was live. Without this the mock
    answered inside the same tick, ``traffic.confirm`` saw it drawn at once,
    and every invented aeroplane joined and was flown one tick early."""
    msfs = H.msfs
    if msfs is not None:
        with _inside_source():
            msfs.pump(_virtual_now())


#: Devices whose status the engine reads (props only). ``play`` etc. are not
#: recorded: ``speak`` already records the text, audio is out of scope.
DEVICES: dict[str, tuple[str, ...]] = {
    "player": ("busy",),
    "cabin": ("busy", "ducked"),
    "microphone": ("recording", "recording_for"),
}

#: Instance attributes that hold an alias of an engine boundary object made in
#: ``Engine.__init__``: ``brain.ground`` is ``engine.gsx`` (engine.py:349) and
#: ``crew.player`` is ``engine.cabin`` (engine.py:262; crew.py:323). Re-pointed
#: after wrapping so calls through the alias are recorded/served too. This
#: list is the known set; :func:`_repoint_aliases` also finds any other by
#: identity (HI-11), so a new alias cannot silently bypass a proxy.
ALIASES = (("brain", "ground", "gsx"), ("crew", "player", "cabin"))

RANDOM_MODULES = ("wilcoatc.atc.centre_traffic", "wilcoatc.atc.traffic",
                  "wilcoatc.atc.handling")


def _members(obj, queries, commands):
    cls = type(obj)
    q, p = [], []
    for name in queries:
        static = inspect.getattr_static(cls, name, None)
        (p if isinstance(static, property) else q).append(name)
    return q, list(commands), p


# ---------------------------------------------------------------------------
# shared state and patch bookkeeping
# ---------------------------------------------------------------------------


class Hooks:
    def __init__(self):
        self.rec: Recorder | None = None
        self.mode = ""                      # "record" | "replay"
        self.undo: list = []
        self.depth = _real_threading.local()    # source-seam re-entrancy
        self.last_state: dict[int, dict] = {}
        self.seed = 0
        self.workers: list = []             # replay: started, not yet run
        self.cursor: core.Cursor | None = None
        self.msfs = None                    # seam 3: the stand-in simulator
        self.panel_cache: dict = {}         # HI-38: last result of a polled read

    def patch(self, owner, name, new):
        old = owner.__dict__[name] if isinstance(owner, type) \
            else getattr(owner, name)
        setattr(owner, name, new)
        self.undo.append((owner, name, old))

    def uninstall(self):
        for owner, name, old in reversed(self.undo):
            setattr(owner, name, old)
        self.undo.clear()
        self.panel_cache.clear()


H = Hooks()


@contextlib.contextmanager
def _inside_source():
    """Calls a source makes on itself are not separate items."""
    depth = getattr(H.depth, "n", 0)
    H.depth.n = depth + 1
    try:
        yield depth == 0
    finally:
        H.depth.n = depth


def _quiet() -> bool:
    """True inside a boundary call or a source call. Whatever such a call
    does internally is part of it: replay answers it from the recording and
    never runs it, so recording the pieces as well would not replay."""
    return getattr(H.depth, "n", 0) > 0


def _guarded(fn):
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        with _inside_source():
            return fn(*args, **kwargs)
    return inner


def _station_view(station) -> dict:
    return {"ident": getattr(station, "ident", ""),
            "position": getattr(station, "position", ""),
            "mhz": getattr(station, "mhz", 0.0),
            "facility": getattr(station, "facility", ""),
            "callsign": getattr(station, "callsign", "")}


# ---------------------------------------------------------------------------
# observers: outbound items, installed in record AND replay
# ---------------------------------------------------------------------------


def install_observers():
    from .. import logs
    from ..engine import Engine

    orig_speak, orig_emit = Engine.speak, Engine.emit

    @functools.wraps(orig_speak)
    def speak(self, text, station, atis=False, language="en"):
        rec = H.rec
        if rec is not None and not _quiet():
            rec.emit("out", "tx", text=text, station=_station_view(station),
                     atis=bool(atis), language=language)
        return orig_speak(self, text, station, atis, language)

    @functools.wraps(orig_emit)
    def emit(self, kind, text, speaker="", *, key="", action="", **params):
        rec = H.rec
        if rec is not None and not _quiet():
            rec.emit("out", "ui", ev=kind, text=text, speaker=speaker,
                     key=key, action=action,
                     params={k: str(v) for k, v in params.items()})
        return orig_emit(self, kind, text, speaker, key=key, action=action,
                         **params)

    H.patch(Engine, "speak", speak)
    H.patch(Engine, "emit", emit)

    orig_write = logs.RadioLog.write

    @functools.wraps(orig_write)
    def write(self, kind, **fields):
        rec = H.rec
        if rec is not None and self is logs.RADIO and not _quiet():
            rec.emit("out", "radio_log", rk=kind, fields=fields)
        return orig_write(self, kind, **fields)

    H.patch(logs.RadioLog, "write", write)


# ---------------------------------------------------------------------------
# record: drivers
# ---------------------------------------------------------------------------


def _bind(orig, self, args, kwargs):
    bound = inspect.signature(orig).bind(self, *args, **kwargs)
    bound.apply_defaults()
    values = dict(bound.arguments)
    values.pop("self", None)
    return values


def install_reply_evidence():
    """HI-40: record WHEN the simulator's replies reach the program, as
    diagnostic evidence only (kind ``msfs_reply``; replay never delivers or
    waits for it). Seam 3 runs the sim-side classes for real and records none
    of their answers, so without this a recording could not say how long MSFS
    took to create an aeroplane, which is what HI-37 had to infer. Recorded:
    ``assigned`` (an object id was given), ``exception`` (a request failed),
    and ``first_data`` (the first per-second reading of a request). Nothing
    else: frames and the routine readings would flood the file. Each item
    carries the tick and millisecond offset like any other.

    There is one shared message pump per session; its first reader is wrapped
    and sees every message. If that reader is detached, the evidence stops."""
    import ctypes
    from ..integrations import aitraffic as A
    import importlib

    mods = []
    for name in ("aitraffic", "doors", "systems", "servicepoints",
                 "simaircraft", "groundvehicles"):
        try:
            mod = importlib.import_module(f"wilcoatc.integrations.{name}")
        except Exception:
            continue
        if hasattr(mod, "install_dispatch"):
            mods.append(mod)
    original = A.install_dispatch
    first: set = set()
    seen_requests: set = set()

    def watch(data) -> None:
        rec = H.rec
        if rec is None or H.mode != "record":
            return
        try:
            kind = int(data.contents.dwID)
            if kind == A._assigned_message_id():
                r = ctypes.cast(data, ctypes.POINTER(A._AssignedObjectId)).contents
                rec.emit("in", "msfs_reply", what="assigned",
                         request=int(r.dwRequestID), object=int(r.dwObjectID))
            elif kind == A._exception_message_id():
                r = ctypes.cast(data, ctypes.POINTER(A._Exception)).contents
                rec.emit("in", "msfs_reply", what="exception",
                         exception=int(r.dwException), send=int(r.dwSendID))
            elif kind == A._RECV_SIMOBJECT_DATA:
                r = ctypes.cast(data, ctypes.POINTER(A._ObjectData)).contents
                request = int(r.dwRequestID)
                if request not in seen_requests:
                    seen_requests.add(request)
                    rec.emit("in", "msfs_reply", what="first_data",
                             request=request, object=int(r.dwObjectID))
        except Exception:
            pass                       # evidence must never disturb the pump

    def install(simconnect, handler):
        if simconnect is None or handler is None or id(simconnect) in first:
            return original(simconnect, handler)
        first.add(id(simconnect))

        @functools.wraps(handler)
        def reporting(data):
            watch(data)
            return handler(data)
        return original(simconnect, reporting)

    for mod in mods:
        H.patch(mod, "install_dispatch", install)


def _on_event_loop() -> bool:
    """Whether the calling thread is running an asyncio event loop (the
    panel's): a thread that must never wait for a tick."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


_MISSING = object()


def install_drivers():
    from ..engine import Engine

    for name in ENTRY_POINTS:
        orig = getattr(Engine, name)

        def make(name, orig):
            polled = name in PANEL_POLLED

            def run(self, rec, args, kwargs, nowait):
                with rec.unit(name, args=list(args), kwargs=kwargs or None,
                              _nowait=nowait) as outermost:
                    try:
                        result = orig(self, *args, **kwargs)
                    except Exception as exc:
                        # The caller (the panel) gets it; replay re-creates
                        # the same item so a changed failure is a diff.
                        if outermost is not None:
                            rec.emit("out", "entry_exc", name=name,
                                     exc=f"{type(exc).__name__}: {exc}")
                        raise
                    if polled:
                        try:
                            H.panel_cache[(name, repr(args), repr(kwargs))] = result
                        except Exception:
                            pass
                    return result

            @functools.wraps(orig)
            def wrapper(self, *args, **kwargs):
                rec = H.rec
                if rec is None:
                    return orig(self, *args, **kwargs)
                if polled and _on_event_loop():
                    try:
                        return run(self, rec, args, kwargs, True)
                    except UnitBusy:
                        cached = H.panel_cache.get(
                            (name, repr(args), repr(kwargs)), _MISSING)
                        if cached is not _MISSING:
                            return cached
                        # Nothing to show yet (the first poll): wait once.
                return run(self, rec, args, kwargs, False)
            return wrapper
        H.patch(Engine, name, make(name, orig))

    orig_tick = Engine._one_tick

    @functools.wraps(orig_tick)
    def one_tick(self):
        rec = H.rec
        if rec is None:
            return orig_tick(self)
        with rec.unit("tick"):
            deliver_replies()
            return orig_tick(self)

    H.patch(Engine, "_one_tick", one_tick)

    orig_text = Engine.handle_text

    @functools.wraps(orig_text)
    def handle_text(self, *args, **kwargs):
        rec = H.rec
        if rec is None:
            return orig_text(self, *args, **kwargs)
        with rec.unit("handle_text") as outermost:
            if outermost is not None:
                v = _bind(orig_text, self, args, kwargs)
                rec.emit("in", "pilot_text", text=v["text"],
                         language=v["language"], speaker=v["speaker"],
                         confidence=v["confidence"],
                         mhz=getattr(self.state, "com1_active", 0.0))
            return orig_text(self, *args, **kwargs)

    H.patch(Engine, "handle_text", handle_text)

    orig_tx = Engine._handle_transmission

    @functools.wraps(orig_tx)
    def handle_transmission(self, captured):
        rec = H.rec
        if rec is None:
            return orig_tx(self, captured)
        with rec.unit("handle_transmission",
                      seconds=getattr(captured, "seconds", None),
                      sample_rate=getattr(captured, "sample_rate", None)):
            return orig_tx(self, captured)

    H.patch(Engine, "_handle_transmission", handle_transmission)

    orig_stop = Engine.stop

    @functools.wraps(orig_stop)
    def stop(self):
        try:
            return orig_stop(self)
        finally:
            close_recording()

    H.patch(Engine, "stop", stop)


# ---------------------------------------------------------------------------
# record: the SimConnect-wrapper seam
# ---------------------------------------------------------------------------

_STATE_SKIP = frozenset({"timestamp"})


def state_fields(state) -> dict:
    return {f.name: getattr(state, f.name) for f in dataclasses.fields(state)
            if f.name not in _STATE_SKIP}


def install_source_seam():
    from ..sim import source as S

    for cls in (S.SimConnectSource, S.ManualSource):
        _wrap_source_class(cls)


def _wrap_source_class(cls):
    kind = "simconnect" if cls.__name__ == "SimConnectSource" else "manual"

    orig_read = cls.read

    @functools.wraps(orig_read)
    def read(self):
        rec = H.rec
        if rec is None:
            return orig_read(self)
        with _inside_source() as top:
            try:
                state = orig_read(self)
            except BaseException as exc:
                if top:
                    rec.emit("in", "state", src=kind,
                             exc=f"{type(exc).__name__}: {exc}")
                raise
            if top:
                now = state_fields(state)
                last = H.last_state.get(id(self))
                delta = now if last is None else {
                    k: v for k, v in now.items() if encode(v) != encode(last.get(k))}
                H.last_state[id(self)] = now
                rec.emit("in", "state", src=kind, full=last is None,
                         ts=round(state.timestamp - rec.header["mono_start"], 6),
                         f=delta)
            return state

    cls.read = read
    H.undo.append((cls, "read", orig_read))

    if hasattr(cls, "read_now"):
        orig_now = cls.read_now

        @functools.wraps(orig_now)
        def read_now(self, attribute):
            rec = H.rec
            if rec is None:
                return orig_now(self, attribute)
            with _inside_source() as top:
                value = orig_now(self, attribute)
                if top:
                    rec.emit("in", "simvar", attribute=attribute, value=value)
                return value

        cls.read_now = read_now
        H.undo.append((cls, "read_now", orig_now))

    for call in ("set_com", "swap_com", "set_squawk", "pushback", "connect",
                 "close"):
        orig = getattr(cls, call, None)
        if orig is None:
            continue

        def make(call, orig):
            @functools.wraps(orig)
            def wrapper(self, *args, **kwargs):
                rec = H.rec
                if rec is None:
                    return orig(self, *args, **kwargs)
                with _inside_source() as top:
                    try:
                        ret = orig(self, *args, **kwargs)
                    except BaseException as exc:
                        if top:
                            rec.emit("out", "sim_write", call=call,
                                     args=list(args), kwargs=kwargs or None,
                                     exc=f"{type(exc).__name__}: {exc}")
                        raise
                    if top:
                        rec.emit("out", "sim_write", call=call,
                                 args=list(args), kwargs=kwargs or None,
                                 ret=ret)
                    return ret
            return wrapper
        setattr(cls, call, make(call, orig))
        H.undo.append((cls, call, orig))


# ---------------------------------------------------------------------------
# record: threads
# ---------------------------------------------------------------------------


def _worker_label(name, target):
    if name:
        return name
    return getattr(target, "__qualname__", "worker")


class _ThreadingProxy:
    """Stands in for ``threading`` in ``wilcoatc.engine`` only."""

    def __init__(self, thread_cls):
        self.Thread = thread_cls

    def __getattr__(self, name):
        return getattr(_real_threading, name)


def make_record_thread():
    class RecordThread(_real_threading.Thread):
        def __init__(self, group=None, target=None, name=None, args=(),
                     kwargs=None, *, daemon=None):
            super().__init__(group=group, target=target, name=name,
                             args=args, kwargs=kwargs, daemon=daemon)
            self._label = _worker_label(name, target)
            self._looping = getattr(target, "__qualname__", "") in LOOPING_TARGETS

        def run(self):
            rec = H.rec
            if rec is None or self._looping:
                return super().run()
            with rec.unit("worker:" + self._label, **self._unit_fields()):
                return super().run()

        def _unit_fields(self):
            # The push-to-talk path (Engine.end_transmission) hands the
            # captured audio to a thread running _handle_transmission; replay
            # calls it directly, with what the unit says about the capture.
            if self._label == TRANSMISSION_WORKER:
                captured = (self._args[0] if getattr(self, "_args", None)
                            else None)
                return {"seconds": getattr(captured, "seconds", None),
                        "sample_rate": getattr(captured, "sample_rate", None)}
            return {}
    return RecordThread


class ReplayThread:
    """``Thread.start()`` defers; the body runs when its recorded unit is
    delivered (``run_worker``)."""

    def __init__(self, group=None, target=None, name=None, args=(),
                 kwargs=None, *, daemon=None):
        self._target, self._args = target, tuple(args)
        self._kwargs = dict(kwargs or {})
        self.name = name or ""
        self.daemon = daemon
        self._label = _worker_label(name, target)
        self._started = False

    def start(self):
        self._started = True
        H.workers.append(self)

    def is_alive(self):
        return self in H.workers

    def join(self, timeout=None):
        return None

    def run(self):
        if self._target is not None:
            self._target(*self._args, **self._kwargs)


def run_worker(item, cursor):
    label = item["name"][len("worker:"):]
    for i, w in enumerate(H.workers):
        if w._label == label:
            del H.workers[i]
            w.run()
            return
    near = [i for i in cursor.items[max(0, item.get("seq", 0) - 16):item.get("seq", 0)]
            if i.get("amb") and i.get("kind") != "ui"]
    hint = ""
    if near:
        hint = (f"; {len(near)} item(s) flagged amb sit just before it "
                f"(seq {near[0]['seq']}..{near[-1]['seq']}): a thread outside "
                "any unit (panel, status poll) probably started it, and "
                "replay does not run such threads (HI-31)")
    raise cursor.fail(f"recorded worker {label!r} was never started by the "
                      f"engine (pending: {[w._label for w in H.workers]})"
                      + hint, item)


# ---------------------------------------------------------------------------
# record: boundaries, devices, recogniser, provider
# ---------------------------------------------------------------------------


def wrap_record_boundaries(engine, rec, seam: int = SEAM, msfs=None):
    """``msfs``: a stand-in simulator (tests, HI-35). A live recording has
    none: MSFS delivers its own answers and nothing here changes."""
    swapped: dict[int, Any] = {}
    for attr, (queries, commands) in boundaries_for(seam).items():
        real = getattr(engine, attr, None)
        if real is None:
            continue
        q, c, p = _members(real, queries, commands)
        for name in q + c:
            method = getattr(real, name, None)
            if callable(method):
                setattr(real, name, _guarded(method))
        after = None
        if msfs is not None and attr in REAL_COMMANDS:
            after = _real_run(msfs, attr, real).after
        proxy = B.BoundaryProxy(real, attr, rec, queries=q, commands=c,
                                props=p, quiet=_quiet, after=after)
        swapped[id(real)] = proxy
        setattr(engine, attr, proxy)
    for attr, props in DEVICES.items():
        real = getattr(engine, attr, None)
        if real is not None:
            proxy = B.BoundaryProxy(real, attr, rec, props=props,
                                    quiet=_quiet)
            swapped[id(real)] = proxy
            setattr(engine, attr, proxy)
    synth = getattr(engine, "synth", None)
    if synth is not None:
        wrapped = _RecordedSynth(synth, rec)
        swapped[id(synth)] = wrapped
        engine.synth = wrapped
    _fix_aliases(engine, swapped)

    understanding = getattr(engine, "understanding", None)
    provider = getattr(understanding, "provider", None)
    if provider is not None:
        q, c, p = _members(provider, ("classify", "available"), ())
        understanding.provider = B.BoundaryProxy(provider, "provider", rec,
                                                  queries=q, props=p,
                                                  quiet=_quiet)

    recog = engine.recognizer
    real_transcribe = recog.transcribe

    def transcribe(audio, sample_rate, *a, **k):
        t = real_transcribe(audio, sample_rate, *a, **k)
        rec.emit("in", "stt", text=t.text, confidence=t.confidence,
                 language=t.language,
                 language_confidence=t.language_confidence,
                 duration_s=t.duration_s)
        return t
    recog.transcribe = transcribe


def _fix_aliases(engine, swapped=None):
    for holder, attr, source in ALIASES:
        obj = getattr(engine, holder, None)
        if obj is not None and hasattr(obj, attr):
            setattr(obj, attr, getattr(engine, source))
    if swapped:
        _repoint_aliases(engine, swapped)


def _repoint_aliases(engine, swapped, depth: int = 3) -> list[str]:
    """Find every other holder of a replaced object, by identity, and point it
    at the replacement (HI-11). ``swapped`` maps ``id(original)`` to the
    proxy or stub that took its place on the engine.

    Looks in the instance attributes of the engine and of the wilcoatc objects
    reachable from it (``depth`` levels), including one level of list, tuple
    and dict values, and bound methods of an original. Closures and
    ``functools.partial`` objects are not looked into; the engine uses none
    for these objects (its lambdas read ``self.<name>`` when called).
    Returns the places it changed, for the tests."""
    changed: list[str] = []
    skip = {id(v) for v in swapped.values()}
    seen = {id(engine)}
    stack = [(engine, "engine", 0)]
    while stack:
        obj, path, level = stack.pop()
        try:
            members = list(vars(obj).items())
        except TypeError:
            continue
        for key, value in members:
            where = f"{path}.{key}"
            new = swapped.get(id(value))
            if new is not None:
                if obj is engine and getattr(engine, key, None) is new:
                    continue
                try:
                    setattr(obj, key, new)
                    changed.append(where)
                except Exception:
                    pass
                continue
            owner = getattr(value, "__self__", None)
            if owner is not None and id(owner) in swapped \
                    and inspect.ismethod(value):
                try:
                    setattr(obj, key, getattr(swapped[id(owner)],
                                              value.__name__))
                    changed.append(where)
                except Exception:
                    pass
                continue
            if isinstance(value, (list, tuple)) and level < depth:
                if any(id(x) in swapped for x in value):
                    fixed = [swapped.get(id(x), x) for x in value]
                    try:
                        setattr(obj, key, type(value)(fixed))
                        changed.append(where + "[]")
                    except Exception:
                        pass
                continue
            if isinstance(value, dict) and level < depth:
                for k2, x in list(value.items()):
                    if id(x) in swapped:
                        value[k2] = swapped[id(x)]
                        changed.append(f"{where}[{k2!r}]")
                continue
            if (level < depth and id(value) not in seen
                    and id(value) not in skip
                    and (type(value).__module__ or "").startswith("wilcoatc.")
                    and not (type(value).__module__ or "").startswith(
                        "wilcoatc.replay")
                    and not isinstance(value, type)):
                seen.add(id(value))
                stack.append((value, where, level + 1))
    return changed


# ---------------------------------------------------------------------------
# the synthesiser: what the engine can see of it is the audio's LENGTH (HI-22)
# ---------------------------------------------------------------------------

#: Samples per character of text, per second of sample rate, that the inert
#: synthesiser pretends to speak at (about 14 characters a second).
_FAKE_CHARS_PER_S = 14.0


def _transmission_info(t) -> dict:
    audio = getattr(t, "audio", None)
    return {"n": 0 if audio is None else len(audio),
            "rate": getattr(t, "sample_rate", 16000),
            "voice_key": getattr(t, "voice_key", ""),
            "speaker": getattr(t, "speaker", ""),
            "duration_s": getattr(t, "duration_s", 0.0)}


class _RecordedSynth:
    """The real synthesiser, seen by the engine and the crew. Crew timing is
    built on how long a rendered line is (``len(audio) / rate``, crew.py:1888,
    1993), which differs between the real voice and a fake. Each ``speak`` is
    a ``feed synth/speak`` item holding the length, rate and voice, not the
    audio; ``speaks`` (which languages have a voice here) and ``cast`` (who
    would speak) are recorded too. Everything else is forwarded."""

    def __init__(self, real, rec):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_rec", rec)

    def _record(self, method, args, call):
        rec = object.__getattribute__(self, "_rec")
        if _quiet():
            return call()
        try:
            with _inside_source():
                result = call()
        except BaseException as exc:
            rec.emit("in", "feed", o="synth", m=method, args=args,
                     exc=f"{type(exc).__name__}: {exc}")
            raise
        return result

    def speak(self, text, *a, **k):
        real = object.__getattribute__(self, "_real")
        t = self._record("speak", [text], lambda: real.speak(text, *a, **k))
        if not _quiet():
            object.__getattribute__(self, "_rec").emit(
                "in", "feed", o="synth", m="speak", args=[text],
                result=_transmission_info(t))
        return t

    def speaks(self, code):
        real = object.__getattribute__(self, "_real")
        found = self._record("speaks", [code], lambda: real.speaks(code))
        if not _quiet():
            object.__getattribute__(self, "_rec").emit(
                "in", "feed", o="synth", m="speaks", args=[code], result=found)
        return found

    def cast(self, facility, position, *a, **k):
        real = object.__getattribute__(self, "_real")
        found = self._record("cast", [facility, position],
                             lambda: real.cast(facility, position, *a, **k))
        if not _quiet():
            object.__getattribute__(self, "_rec").emit(
                "in", "feed", o="synth", m="cast", args=[facility, position],
                result=found)
        return found

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_real"), name)

    def __setattr__(self, name, value):
        setattr(object.__getattribute__(self, "_real"), name, value)


def _record_load_recording():
    """``crew.play`` reads the pilot's announcement file from disk to know how
    long it is (crew.py:1875). Record the length; replay has no such file."""
    from ..atc import crew as crew_mod
    real = crew_mod.load_recording

    @functools.wraps(real)
    def load(path, *a, **k):
        rec = H.rec
        if rec is None or _quiet():
            return real(path, *a, **k)
        name = Path(path).name
        try:
            with _inside_source():
                audio, rate = real(path, *a, **k)
        except BaseException as exc:
            rec.emit("in", "feed", o="announcements", m="load", args=[name],
                     exc=f"{type(exc).__name__}: {exc}")
            raise
        rec.emit("in", "feed", o="announcements", m="load", args=[name],
                 result={"n": len(audio), "rate": rate})
        return audio, rate

    H.patch(crew_mod, "load_recording", load)


def _replay_load_recording(cursor):
    from ..atc import crew as crew_mod

    def load(path, *a, **k):
        ans = cursor.answer("feed", o="announcements", m="load",
                            args=[Path(path).name])
        if "exc" in ans:
            raise B.FeedError(ans["exc"])
        import numpy as np
        info = ans["result"]
        return np.zeros(int(info["n"]), dtype="float32"), info["rate"]

    H.patch(crew_mod, "load_recording", load)


# ---------------------------------------------------------------------------
# objects the engine builds on demand and calls (not attributes of the engine)
# ---------------------------------------------------------------------------


class _RecordedFixes:
    """``SimFixes`` as ``Engine.load_route_text`` builds it (engine.py:1807)
    and ``atc.route.resolver`` calls it: ``fixes(ident, region, kind)`` gives
    (lat, lon) or None, and decides where a ``.pln`` route goes (HI-01). Each
    answer is a ``feed`` item (``o="simfixes"``, ``m="resolve"``); what the
    simulator does to produce it is not."""

    def __init__(self, real):
        self._real = real

    def __call__(self, ident, region, kind):
        rec = H.rec
        if rec is None or _quiet():
            return self._real(ident, region, kind)
        args = [ident, region, kind]
        with _inside_source():
            try:
                found = self._real(ident, region, kind)
            except BaseException as exc:
                rec.emit("in", "feed", o="simfixes", m="resolve", args=args,
                         exc=f"{type(exc).__name__}: {exc}")
                raise
        rec.emit("in", "feed", o="simfixes", m="resolve", args=args,
                 result=found)
        return found

    def __getattr__(self, name):
        return getattr(self._real, name)


class _ReplayFixes:
    """Replay's ``SimFixes``: answers from the recording, never the simulator."""

    def __init__(self, cursor, *_a, **_k):
        self._cur = cursor

    def __call__(self, ident, region, kind):
        ans = self._cur.answer("feed", o="simfixes", m="resolve",
                               args=[ident, region, kind])
        if "exc" in ans:
            raise B.FeedError(ans["exc"])
        return decode(ans.get("result"))


def install_fixes_record():
    """Record every ``SimFixes`` the engine builds."""
    from ..integrations import fixes
    real_cls = fixes.SimFixes
    H.patch(fixes, "SimFixes", lambda *a, **k: _RecordedFixes(real_cls(*a, **k)))


def install_simbrief_record():
    """The SimBrief fetch (``integrations.simbrief.fetch``, called from
    ``Engine.load_flight_plan``, engine.py:889) is the network. Its answer
    (the plan, or the error) is recorded as ``feed simbrief/fetch``."""
    from ..integrations import simbrief
    real = simbrief.fetch

    @functools.wraps(real)
    def fetch(user, *a, **k):
        rec = H.rec
        if rec is None or _quiet():
            return real(user, *a, **k)
        try:
            with _inside_source():
                plan = real(user, *a, **k)
        except BaseException as exc:
            rec.emit("in", "feed", o="simbrief", m="fetch", args=[user],
                     exc=f"{type(exc).__name__}: {exc}")
            raise
        rec.emit("in", "feed", o="simbrief", m="fetch", args=[user],
                 result=plan)
        return plan

    H.patch(simbrief, "fetch", fetch)


def install_simbrief_replay(cursor):
    """Replay never reaches SimBrief: the plan or the error is served."""
    from ..integrations import simbrief

    def fetch(user, *a, **k):
        ans = cursor.answer("feed", o="simbrief", m="fetch", args=[user])
        if "exc" in ans:
            kind, _, text = str(ans["exc"]).partition(": ")
            if kind == "SimBriefError":
                raise simbrief.SimBriefError(text)
            raise B.FeedError(ans["exc"])
        return decode(ans.get("result"))

    H.patch(simbrief, "fetch", fetch)


class _FakePtt:
    """Replay's push-to-talk: no keyboard hook, no joystick thread. The
    presses themselves arrive as recorded units (``handle_transmission``)."""
    controller = None

    def __init__(self, *a, **k):
        pass

    def start(self):
        pass

    def stop(self):
        pass


class _RecordedLiveries:
    """FSLTL's table as the engine holds it (``traffic.has_livery`` is its
    bound method, engine.py:1063): the answers decide which aircraft the
    invented traffic is. ``has_livery`` is recorded, the rest is forwarded."""

    def __init__(self, real):
        self._real = real

    def has_livery(self, airline, type_code):
        found = self._real.has_livery(airline, type_code)
        rec = H.rec
        if rec is not None and not _quiet():
            rec.emit("in", "feed", o="fsltl", m="has_livery",
                     args=[airline, type_code], result=found)
        return found

    def __len__(self):
        return len(self._real)

    def __bool__(self):
        return bool(self._real)

    def __getattr__(self, name):
        return getattr(self._real, name)


class _ReplayLiveries:
    def __init__(self, info, cursor):
        self._cur = cursor
        self.source, self.airlines = info["source"], info["airlines"]
        self._n = info["n"]

    def has_livery(self, airline, type_code):
        return decode(self._cur.answer("feed", o="fsltl", m="has_livery",
                                       args=[airline, type_code])["result"])

    def models(self, operator, type_code):
        # The table itself is not recorded. ``SimTraffic.has_detailed`` (run
        # for real at seam 2) asks for the painted models and drops them on
        # the detailed level (aitraffic.py:866-871); the callers that use
        # them for a result are boundary commands or recorded queries, which
        # replay never runs.
        return ()

    def __len__(self):
        return self._n


class _ReplayBridge:
    """What ``open_bridge`` gave in the recording, as far as the engine looks
    (engine.py:1141-1157); its repr is the recorded one, because the bridge is
    an argument of ``gsx.attach`` and the argument is compared."""

    def __init__(self, info):
        self.available, self.name = bool(info["available"]), info["name"]
        self._repr = info["repr"]

    def __repr__(self):
        return self._repr


def install_start_record():
    """The pieces of ``Engine.start`` / ``attach_simulator`` that read the
    machine rather than the simulator: the LVAR bridge, FSLTL's table on
    disk, the runway cache on disk (HI-05, HI-10)."""
    from ..engine import Engine
    from ..integrations import fsltl, lvars

    real_bridge = lvars.open_bridge

    @functools.wraps(real_bridge)
    def open_bridge(kind="auto", path="", simconnect=None, client="WilcoATC"):
        rec = H.rec
        if rec is None or _quiet():
            return real_bridge(kind, path, simconnect, client)
        with _inside_source():
            bridge = real_bridge(kind, path, simconnect, client)
            info = {"available": bool(bridge.available),
                    "name": str(getattr(bridge, "name", "")),
                    "repr": repr(bridge)}
        rec.emit("in", "feed", o="lvars", m="open_bridge",
                 args=[kind, path], result=info)
        return bridge

    H.patch(lvars, "open_bridge", open_bridge)

    real_load = fsltl.load_installed

    @functools.wraps(real_load)
    def load_installed(environ=None, override=""):
        rec = H.rec
        if rec is None or _quiet():
            return real_load(environ, override)
        with _inside_source():
            found = real_load(environ, override)
        info = None if not found else {
            "source": str(found.source), "airlines": found.airlines,
            "n": len(found)}
        rec.emit("in", "feed", o="fsltl", m="load_installed",
                 args=[override], result=info)
        return _RecordedLiveries(found) if found else found

    H.patch(fsltl, "load_installed", load_installed)

    orig_cache = Engine._use_runway_cache

    @functools.wraps(orig_cache)
    def use_runway_cache(self):
        orig_cache(self)
        rec, real = H.rec, self.runway_cache
        if rec is None or real is None:
            return
        q, c, p = _members(real, ("load", "age_days"), ("save",))
        proxy = B.BoundaryProxy(real, "runway_cache", rec, queries=q,
                                commands=c, props=p, quiet=_quiet)
        self.runway_cache = proxy
        _repoint_aliases(self, {id(real): proxy})

    H.patch(Engine, "_use_runway_cache", use_runway_cache)


def install_start_replay(cursor, out):
    """Replay runs the real ``Engine.start``; everything in it that touches the
    machine or the simulator is a fake, or is served from the recording."""
    from ..engine import Engine
    from ..integrations import adsb, fsltl, groundvehicles, lvars

    E = sys.modules["wilcoatc.engine"]
    H.patch(E, "PushToTalk", _FakePtt)
    H.patch(E, "JoystickPushToTalk", _FakePtt)
    # ADS-B stays off in recordings (HI-02): never start a feed thread.
    H.patch(adsb.LiveFeedThread, "start", lambda self: None)
    # The AI-livery listing is a DLL call on a worker; what it finds only
    # shapes the models simtraffic picks, which are recorded queries.
    H.patch(groundvehicles, "enumerate_simobjects", lambda *a, **k: [])

    def open_bridge(kind="auto", path="", simconnect=None, client="WilcoATC"):
        info = decode(cursor.answer("feed", o="lvars", m="open_bridge",
                                    args=[kind, path])["result"])
        return _ReplayBridge(info)

    H.patch(lvars, "open_bridge", open_bridge)

    def load_installed(environ=None, override=""):
        info = decode(cursor.answer("feed", o="fsltl", m="load_installed",
                                    args=[override])["result"])
        return _ReplayLiveries(info, cursor) if info else None

    H.patch(fsltl, "load_installed", load_installed)

    orig_cache = Engine._use_runway_cache

    @functools.wraps(orig_cache)
    def use_runway_cache(self):
        orig_cache(self)
        real = self.runway_cache
        if real is None:
            return
        q, c, p = _members(real, ("load", "age_days"), ("save",))
        stub = B.BoundaryStub("runway_cache", cursor, out, queries=q,
                              commands=c, props=p, target=real)
        self.runway_cache = stub
        _repoint_aliases(self, {id(real): stub})

    H.patch(Engine, "_use_runway_cache", use_runway_cache)


def install_simconnect_replay(cursor, out, header, msfs=None):
    """With ``sim.enabled`` the engine's ticks build a real
    ``SimConnectSource`` and connect it (``attach_simulator``, engine.py:1277,
    from ``_watch_simulator``). Replay must never reach a simulator, so that
    name in the engine module builds a fake that answers ``connect``/``close``
    from the recording and serves the recorded state frames."""
    E = sys.modules["wilcoatc.engine"]
    hdr = dict(header, source_kind="simconnect", sim_attached=False)
    H.patch(E, "SimConnectSource",
            lambda *a, **k: FakeSource(cursor, out, hdr, msfs))


def install_fixes_replay(cursor):
    from ..integrations import fixes
    H.patch(fixes, "SimFixes", lambda *a, **k: _ReplayFixes(cursor))


# ---------------------------------------------------------------------------
# record: header, install, close
# ---------------------------------------------------------------------------


def _sha256_file(path) -> str:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()
    except OSError:
        return ""


def _sha256_text_normalised(path) -> str:
    """sha256 of a user file with CRLF turned into LF (HI-27): a Windows
    checkout (autocrlf) and a Mac one hold the same file and must hash the
    same. Streamed in blocks; a CR at a block edge is carried over."""
    try:
        h = hashlib.sha256()
        carry = b""
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                block = carry + block
                carry = b""
                if block.endswith(b"\r"):
                    block, carry = block[:-1], b"\r"
                h.update(block.replace(b"\r\n", b"\n"))
        h.update(carry)
        return h.hexdigest()
    except OSError:
        return ""


#: Files in the writable data root that the engine reads and that override the
#: ones that ship with the program (atc/airlines.py:47, atc/taxi.py:327,
#: atc/checklist_files.py:83). Nothing records their content; a recording made
#: with any of them present cannot be replayed on a data root without them.
USER_FILE_GLOBS = ("data/navdata/icao_callsigns.json",
                   "data/navdata/taxiway_words.csv", "checklists/**/*")

#: Where the program ships the copy of an override file, relative to the
#: bundle root: the navdata files at the same path, the pilot's own
#: ``checklists/`` against the packaged ``wilcoatc/atc/checklists/``.
_SHIPPED_CHECKLISTS = "wilcoatc/atc/checklists"


def _shipped_copy(rel: str, bundle: Path) -> Path:
    if rel.startswith("checklists/"):
        return bundle / _SHIPPED_CHECKLISTS / rel[len("checklists/"):]
    return bundle / rel


def user_files(root=None, shipped=None) -> dict:
    """relative path -> sha256 of every file in the data root that really
    overrides a shipped one (HI-10, HI-27).

    The hash is over the content with CRLF turned into LF. A file is listed
    only if it has no shipped counterpart or differs from it (same
    normalisation), so a plain checkout, where the data root IS the bundle
    root, lists nothing. ``shipped`` is the bundle root (tests pass one)."""
    try:
        from .. import paths
        base = Path(root) if root else Path(paths.data_root())
        bundle = Path(shipped) if shipped else Path(paths.bundle_root())
    except Exception:
        return {}
    found = {}
    for pattern in USER_FILE_GLOBS:
        for path in sorted(base.glob(pattern)):
            if not path.is_file():
                continue
            rel = path.relative_to(base).as_posix()
            digest = _sha256_text_normalised(path)
            copy = _shipped_copy(rel, bundle)
            if copy.is_file() and _sha256_text_normalised(copy) == digest:
                continue
            found[rel] = digest
    return found


def config_snapshot(config) -> dict:
    data = dataclasses.asdict(config)
    ai = data.get("ai")
    if isinstance(ai, dict) and ai.get("api_key"):
        ai["api_key"] = "<redacted>"
    return encode(data)


def make_header(engine, *, seed: int, serialize: bool, extra=None,
                seam: int = SEAM) -> dict:
    navdb = getattr(engine, "navdb", None)
    path = getattr(navdb, "path", None)
    try:
        from .. import config as _cfg
        cfg_path = Path(getattr(_cfg, "CONFIG_PATH", "config.yaml"))
    except Exception:
        cfg_path = Path("config.yaml")
    source = engine.source
    head = {
        "id": hashlib.sha256(os.urandom(8)).hexdigest()[:12],
        "config": config_snapshot(engine.config),
        "config_sha256": _sha256_file(cfg_path),
        "navdb": {"path": str(path or ""), "sha256": _sha256_file(path)
                  if path else ""},
        "user_files": user_files(),
        "seed": seed,
        "seam": seam,
        "hash": seeding.hash_status(),
        "hash_unpinned": not seeding.hash_status()["pinned"],
        "language": list(getattr(engine, "languages", []) or []),
        # The INITIAL source (HI-26): replay builds its first source from
        # these two. What the run ended with is in the footer.
        "source_kind": _source_kind(source),
        "sim_attached": getattr(source, "_sim", None) is not None,
        "llm": {"provider": engine.config.ai.provider,
                "available": bool(getattr(engine.understanding,
                                          "model_available", False))},
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "utc_offset_s": -(__import__("time").timezone),
    }
    head.update(extra or {})
    return head


_recording: dict = {}


def final_source_fields(engine) -> dict:
    """The source the engine holds NOW (HI-26). The header's own fields are
    written at the end of ``Engine.__init__``, before ``Engine.start`` swaps
    the manual source for SimConnect (engine.py:1277-1284), so they describe
    the initial source; this is what the run ended with."""
    source = getattr(engine, "source", None) if engine is not None else None
    if source is None:
        return {}
    return {"source_kind_final": _source_kind(source),
            "sim_attached_final": getattr(source, "_sim", None) is not None}


def _source_kind(source) -> str:
    return ("simconnect" if type(source).__name__ == "SimConnectSource"
            else "manual")


def start_recording(engine, out, *, serialize=True, seed=None, mono=None,
                    wall=None, extra=None, seam: int = SEAM) -> Recorder:
    """Called once the engine exists. ``out`` is a path or a text stream."""
    seed = seeding.force_seed(None, seed)
    try:
        stream = open_for_write(out) \
            if isinstance(out, (str, os.PathLike)) else out
    except OSError as exc:
        # NOT left as an OSError: a missing folder is a FileNotFoundError, and
        # ``wilcoatc gui`` answers a FileNotFoundError from ``Engine()`` with
        # the first-run setup panel (nothing downloaded): no engine, and no
        # word about the recording (HI-43).
        raise RuntimeError(f"cannot write the recording {out}: {exc}") from None
    gz = isinstance(out, (str, os.PathLike)) and str(out).lower().endswith(".gz")
    kw = {}
    if mono:
        kw["mono"] = mono
    else:
        kw["fine"] = _time.perf_counter     # HI-39: finer than monotonic
    if wall:
        kw["wall"] = wall
    rec = Recorder(stream, make_header(engine, seed=seed, serialize=serialize,
                                       extra=extra, seam=seam),
                   serialize=serialize,
                   flag_ambient=True, sync_flush=gz, **kw)
    H.rec = rec
    H.mode = "record"
    _recording["started"] = True
    _recording["engine"] = engine
    wrap_record_boundaries(engine, rec, seam=seam, msfs=H.msfs)
    _recording["stream"] = stream if stream is not out else None
    return rec


def close_recording(by=None):
    """Write the footer. ``by`` says how the recording ended (``closed_by``):
    the caller's reason, else the stop request's, else ``atexit`` (the
    interpreter is going away and nobody closed it first)."""
    shutdown.state.closing = True      # a repeated signal must not cut the footer
    rec = H.rec
    engine = _recording.pop("engine", None)
    if rec is not None and H.mode == "record":
        rec.footer_extra.update(final_source_fields(engine))
        rec.footer_extra["closed_by"] = by or shutdown.state.reason or "atexit"
        rec.close()
        H.rec, H.mode = None, ""
        H.last_state.clear()
    stream = _recording.pop("stream", None)
    if stream is not None:
        try:
            stream.close()
        except OSError:
            pass


def record_run(out, run, **install_kw) -> int:
    """Run ``run()`` (the application) with every stop path wired (HI-29) and
    close the recording when it ends, saying how in the footer.

    A stop is a ``KeyboardInterrupt`` in the main thread, as Ctrl+C always
    was; the reason comes from the signal, console event or stop file that
    raised it. Returns the exit code (130 after an interrupt)."""
    stop = shutdown.install(
        out, close=lambda why: close_recording(by=why),
        is_closed=lambda: not (H.rec is not None and H.mode == "record"),
        **install_kw)
    reason, code = None, 0
    try:
        code = int(run() or 0)
    except KeyboardInterrupt:
        reason, code = stop.reason or "sigint", 130
    except BaseException:
        reason = "error"
        raise
    finally:
        close_recording(by=reason or stop.reason or "quit")
        stop.uninstall()
    return code


def install_record(out, *, serialize=True, seed=None, clock_fns=None,
                   header_extra=None, seam: int = SEAM, msfs=None):
    """Patch everything for recording. The recorder itself is created when the
    first Engine finishes ``__init__`` (its header needs the config).

    ``seed``, ``clock_fns`` ((mono, wall)) and ``header_extra`` exist for the
    synthetic scenario, which records under a virtual clock and a fixed seed."""
    from ..engine import Engine

    seed = seeding.force_seed(None, seed)
    seeding.seed_everything(seed)
    H.msfs = msfs
    modules = _install_randomness(seed)
    install_observers()
    install_drivers()
    install_source_seam()
    install_fixes_record()
    install_simbrief_record()
    install_start_record()
    install_reply_evidence()
    _record_load_recording()
    H.patch(sys.modules["wilcoatc.engine"], "threading",
            _ThreadingProxy(make_record_thread()))
    undo_hash = seeding.install_hash_shim()
    orig_init = Engine.__init__

    @functools.wraps(orig_init)
    def init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        if H.rec is None:
            mono, wall = clock_fns or (None, None)
            start_recording(self, out, serialize=serialize, seed=seed,
                            mono=mono, wall=wall, extra=header_extra,
                            seam=seam)

    H.patch(Engine, "__init__", init)
    atexit.register(close_recording)

    def undo():
        undo_hash()
        modules()
        H.uninstall()
        H.msfs = None
    return undo


# ---------------------------------------------------------------------------
# randomness: both modes
# ---------------------------------------------------------------------------


class _RandomProxy:
    """``random`` as seen by three atc modules: an unseeded ``Random()`` gets
    a seed derived from the recorded one and the construction order."""

    def __init__(self, base: int):
        self._base, self._n = base, 0

    def Random(self, seed=None):          # noqa: N802 (module API)
        if seed is None:
            self._n += 1
            seed = f"{self._base}:{self._n}"
        return random.Random(seed)

    def __getattr__(self, name):
        return getattr(random, name)


def _install_randomness(base: int):
    proxy = _RandomProxy(base)
    patched = []
    for name in RANDOM_MODULES:
        mod = seeding._loaded(name)       # imported now if need be (HI-28)
        if mod is not None and getattr(mod, "random", None) is random:
            mod.random = proxy
            patched.append(mod)

    def undo():
        for mod in patched:
            mod.random = random
    return undo


# ---------------------------------------------------------------------------
# replay: fakes
# ---------------------------------------------------------------------------


class FakeSource:
    """StateSource + RadioWriter that serves the recorded state frames."""

    def __init__(self, cursor, out, header, msfs=None):
        self._cur, self._out = cursor, out
        self._fields: dict = {}
        self._mono_start = header.get("mono_start", 0.0)
        self._kind = header.get("source_kind", "manual")
        # Seam 3: the session the sim-side classes attach to is the mock's.
        self._session = msfs.session if msfs is not None else object()
        if self._kind == "simconnect" and header.get("sim_attached"):
            self._sim = self._session   # attach_simulator_traffic keys on it

    @property
    def connected(self) -> bool:
        if self._kind == "manual":
            return True
        return bool(self._fields.get("connected", True))

    def connect(self):
        ok = self._write("connect", (), {}, True)
        if ok and self._kind == "simconnect":
            self._sim = self._session   # a connected link has a handle
        return ok

    def close(self):
        return self._write("close", (), {}, None)

    def read(self):
        from ..sim.state import AircraftState
        item = self._cur.answer("state")
        if "exc" in item:
            raise B.FeedError(item["exc"])
        if item.get("full"):
            self._fields = {}
        self._fields.update(decode(item["f"]))
        state = AircraftState(**self._fields)
        state.timestamp = self._mono_start + item["ts"]
        return state

    def read_now(self, attribute):
        return decode(self._cur.answer("simvar", attribute=attribute)["value"])

    def _write(self, call, args, kwargs, default):
        recorded = self._cur.next_write(call)
        ret = decode(recorded.get("ret")) if recorded else default
        self._out.emit("out", "sim_write", call=call, args=list(args),
                       kwargs=kwargs or None, ret=ret)
        return ret

    def set_com(self, *a, **k):
        return self._write("set_com", a, k, False)

    def swap_com(self, *a, **k):
        return self._write("swap_com", a, k, False)

    def set_squawk(self, *a, **k):
        return self._write("set_squawk", a, k, False)

    def pushback(self, *a, **k):
        return self._write("pushback", a, k, False)

    def __getattr__(self, name):
        # ManualSource has ``update``; SimConnectSource does not. The engine
        # keys on hasattr (engine.py:1685).
        if name == "update" and self._kind == "manual":
            return lambda **fields: None
        raise AttributeError(name)


class FakeDevice:
    """player / cabin / microphone: status is served, actions are no-ops."""

    def __init__(self, name, props, cursor):
        self._n, self._props, self._cur = name, frozenset(props), cursor

    def __getattr__(self, attr):
        if attr.startswith("_"):
            raise AttributeError(attr)
        if attr in self._props:
            if self._cur is None:           # recording a synthetic run
                return 0.0 if attr.endswith("_for") else False
            return decode(self._cur.answer("feed", o=self._n, m="@" + attr,
                                           args=[])["result"])
        return lambda *a, **k: None


class FakeSynth:
    """Replay (``cursor`` given): serves the recorded ``speak``/``speaks``/
    ``cast`` answers, with silence of the recorded length, so the crew's
    timing sees what the real voice gave. Recording a synthetic run (no
    cursor): silence whose length follows the text, deterministically."""

    def __init__(self, cursor=None):
        self._cur = cursor

    @staticmethod
    def _silence(n):
        import numpy as np
        return np.zeros(int(n), dtype="float32")

    def speak(self, text, *a, **k):
        if self._cur is None:
            rate = 16000
            n = int(rate * max(0.5, len(text or "") / _FAKE_CHARS_PER_S))
            return types.SimpleNamespace(text=text, audio=self._silence(n),
                                         sample_rate=rate, voice_key="fake",
                                         speaker="", duration_s=n / rate)
        # The text is not matched: an edited pilot call changes what the
        # engine says, and that must show as a different output, not a stop.
        ans = self._cur.answer("feed", o="synth", m="speak")
        if "exc" in ans:
            kind, _, msg = str(ans["exc"]).partition(": ")
            if kind == "VoicesMissing":
                from ..audio.voices import VoicesMissing
                raise VoicesMissing(Path(""))
            raise B.FeedError(ans["exc"])
        info = ans["result"]
        return types.SimpleNamespace(
            text=text, audio=self._silence(info["n"]),
            sample_rate=info["rate"], voice_key=info["voice_key"],
            speaker=info["speaker"], duration_s=info["duration_s"])

    def speaks(self, code):
        if self._cur is None:
            return None
        ans = self._cur.answer("feed", o="synth", m="speaks")
        if "exc" in ans:
            raise B.FeedError(ans["exc"])
        return decode(ans["result"])

    def cast(self, facility, position, *a, **k):
        if self._cur is None:
            return None
        ans = self._cur.answer("feed", o="synth", m="cast")
        if "exc" in ans:
            raise B.FeedError(ans["exc"])
        return decode(ans["result"])

    def __getattr__(self, attr):
        if attr.startswith("_"):
            raise AttributeError(attr)
        return lambda *a, **k: None


class FakeRecognizer:
    """Replay: serves the recorded transcript. Recording a synthetic run:
    pops the next line of ``script`` (there is no audio, only text)."""

    allow_download = False

    def __init__(self, cursor, script=None):
        self._cur, self._script = cursor, script

    def transcribe(self, audio, sample_rate, *a, **k):
        from ..audio.stt import Transcript
        if self._cur is None:
            text = self._script.pop(0) if self._script else ""
            return Transcript(text=text, confidence=0.9, duration_s=2.0,
                              language="en", language_confidence=1.0)
        item = self._cur.answer("stt")
        return Transcript(text=item["text"], confidence=item["confidence"],
                          duration_s=item.get("duration_s", 0.0),
                          language=item.get("language", "en"),
                          language_confidence=item.get("language_confidence",
                                                       1.0))

    def __getattr__(self, attr):
        if attr.startswith("_"):
            raise AttributeError(attr)
        return lambda *a, **k: None


class ReplayProvider:
    def __init__(self, cursor, available):
        self._cur, self._available = cursor, available
        self.name, self.model = "replay", "recorded"

    @property
    def available(self):
        return self._available

    def classify(self, prompt, system):
        ans = self._cur.answer("feed", o="provider", m="classify",
                               args=[prompt, system])
        if "exc" in ans:
            raise B.FeedError(ans["exc"])
        return decode(ans["result"])


def config_from_header(header):
    from .. import config as cfg_mod
    cfg = cfg_mod.Config()
    cfg_mod._merge(cfg, decode(header["config"]))
    return cfg


def build_headless_engine(config, navdb, *, cursor=None, header=None,
                          stt_script=None):
    """An Engine with every device faked. In replay (``cursor`` given) the
    fakes serve recorded answers; with no cursor (recording a synthetic
    scenario) they are inert and the boundaries are wrapped by the record
    hooks as usual."""
    from .. import engine as E

    undo = []

    def swap(name, value):
        undo.append((E, name, getattr(E, name)))
        setattr(E, name, value)

    swap("Synthesizer", lambda *a, **k: FakeSynth(cursor))
    swap("Recognizer", (lambda *a, **k: FakeRecognizer(cursor))
         if cursor else (lambda *a, **k: FakeRecognizer(None, stt_script)))
    for attr, cls_name in (("player", "RadioPlayer"), ("cabin", "CabinPlayer"),
                           ("microphone", "MicrophoneCapture")):
        swap(cls_name, (lambda attr=attr: lambda *a, **k: FakeDevice(
            attr, DEVICES[attr], cursor))())
    if cursor is not None:
        provider_on = (header or {}).get("llm", {}).get("provider", "none") \
            not in ("", "none", "off", "disabled")
        swap("build_provider",
             lambda *a, **k: ReplayProvider(
                 cursor, bool(header["llm"]["available"])) if provider_on
             else None)
    try:
        engine = E.Engine(config, navdb)
    finally:
        for mod, name, old in reversed(undo):
            setattr(mod, name, old)
    return engine


def wrap_replay_boundaries(engine, cursor, out, seam: int = SEAM, msfs=None):
    """``msfs`` (seam 3): the happy-path mock the real sim-side classes run
    against. Without one, seam 3 members still run for real but nothing
    answers them."""
    swapped: dict[int, Any] = {}
    real_seam = int(seam) >= 3
    for attr, (queries, commands) in boundaries_for(seam).items():
        real = getattr(engine, attr, None)
        if real is None:
            continue
        q, c, p = _members(real, queries, commands)
        run, real_commands = None, ()
        if real_seam:
            run = (_real_run(msfs, attr, real) if msfs is not None
                   and attr in REAL_COMMANDS
                   else B.RealRun(_inside_source, _quiet))
            real_commands = REAL_COMMANDS.get(attr, ())
        stub = B.BoundaryStub(attr, cursor, out, queries=q, commands=c,
                              props=p, target=real,
                              real_commands=real_commands, run=run)
        swapped[id(real)] = stub
        setattr(engine, attr, stub)
    _fix_aliases(engine, swapped)


# ---------------------------------------------------------------------------
# replay: the driver
# ---------------------------------------------------------------------------


def _decode_args(item):
    args = [decode(a) for a in (decode_list(item.get("args")))]
    kwargs = decode(item.get("kwargs")) or {}
    return args, kwargs


def decode_list(value):
    value = decode(value)
    return list(value) if value else []


def _recorded_session_label(recording) -> str:
    """How the recorded ``attach`` command printed the simulator session (its
    repr, address removed): replay's mock says the same, so that command
    compares equal. Empty if the file has none."""
    for item in recording.items:
        if item.get("kind") == "cmd" and item.get("m") == "attach":
            args = item.get("args") or []
            if args and isinstance(args[0], dict) and "$repr" in args[0]:
                return str(args[0]["$repr"])
    return ""


class Replayer:
    def __init__(self, recording: Recording, navdb_path):
        self.recording = recording
        self.navdb_path = Path(navdb_path)
        self.engine = None

    def handlers(self, cursor, rec):
        hdr = self.recording.header
        # Nothing is observed while the engine is constructed: the recorder
        # did not exist yet when the original was.
        H.rec, H.mode, H.cursor = None, "replay", cursor
        seam = int(hdr.get("seam", 1))      # no field: seam 1 (HI-32)
        self.msfs = None
        if seam >= 3:
            from .fakemsfs import FakeMSFS
            self.msfs = FakeMSFS()
            label = _recorded_session_label(self.recording)
            if label:
                self.msfs.label(label)
        H.msfs = self.msfs
        cursor.rec_out = rec
        H.workers = []
        random.seed(hdr.get("seed", 0))
        self._undo_random = _install_randomness(hdr.get("seed", 0))
        self._undo_hash = seeding.install_hash_shim()
        install_observers()
        install_fixes_replay(cursor)
        install_simbrief_replay(cursor)
        install_start_replay(cursor, rec)
        _replay_load_recording(cursor)
        install_simconnect_replay(cursor, rec, hdr, self.msfs)
        H.patch(sys.modules["wilcoatc.engine"], "threading",
                _ThreadingProxy(ReplayThread))
        from ..navdata.db import NavDB
        config = config_from_header(hdr)
        engine = build_headless_engine(config, NavDB(self.navdb_path),
                                       cursor=cursor, header=hdr)
        engine.source = FakeSource(cursor, rec, hdr)
        # WHY (HI-44): when the simulator link drops (MSFS closed while the
        # recorder runs) the engine builds a real ManualSource and reads state
        # from it (engine.py _watch_simulator). The recorder wrapped that
        # class, so those reads are state items in the recording; replay only
        # served the first source, so the next item (a state) met a feed
        # query and diverged (R3b, tick 3496). This is the smallest fix: the
        # name the engine builds it with now returns a recorded-state source.
        # LIMITS: (1) it patches the name for the rest of the run, so any
        # ManualSource the engine builds later, for any reason, is served from
        # the recording too; (2) update() on it does nothing, the recorded
        # frames win; (3) writes after the swap (set_com, swap_com ...) are
        # served from the recorded sim_write items, which the recorder wraps
        # on ManualSource too: UNVERIFIED; (4) a reconnect after the loss
        # (the engine retries on a timer) is untested; (5) the only proof is
        # R3b, no unit test; (6) the ordering of that last tick is one the
        # replay now follows, not one it knows to be right.
        H.patch(sys.modules["wilcoatc.engine"], "ManualSource",
                lambda *a, **k: FakeSource(cursor, rec,
                                           dict(hdr, source_kind="manual")))
        if seam >= 3:
            # The discovery worker lists MSFS's ground vehicles on a private
            # session and a real thread; replay has neither, and a thread
            # race would decide when vehicles may be created. What it would
            # have found (title_for, listed_gsx, discovering) is recorded.
            engine.simvehicles.discover = False
        # A file with no ``seam`` is seam 1: strict old behaviour (HI-32).
        wrap_replay_boundaries(engine, cursor, rec, seam=seam,
                               msfs=self.msfs)
        self.engine = engine
        H.rec = rec

        def call(name):
            def handler(item, cur):
                args, kwargs = _decode_args(item)
                try:
                    getattr(engine, name)(*args, **kwargs)
                except core.Divergence:
                    raise
                except Exception as exc:
                    # The recorded caller (the panel) got this exception and
                    # dealt with it; it is an `entry_exc` item, compared.
                    cur.rec_out.emit("out", "entry_exc", name=name,
                                     exc=f"{type(exc).__name__}: {exc}")
            return handler

        def tick(item, cur):
            deliver_replies()
            engine._one_tick()

        def handle_text(item, cur):
            pt = cur.answer("pilot_text")
            engine.handle_text(pt["text"], pt.get("language"),
                               speaker=pt.get("speaker", ""),
                               confidence=pt.get("confidence", 1.0))

        def handle_transmission(item, cur):
            captured = types.SimpleNamespace(
                audio=None, sample_rate=item.get("sample_rate"),
                seconds=item.get("seconds"))
            engine._handle_transmission(captured)

        table = {name: call(name) for name in ENTRY_POINTS}
        table.update({"tick": tick, "handle_text": handle_text,
                      "handle_transmission": handle_transmission})

        class _Workers(dict):
            def get(self, key, default=None):
                if key == "worker:" + TRANSMISSION_WORKER:
                    return handle_transmission
                if isinstance(key, str) and key.startswith("worker:"):
                    return run_worker
                return super().get(key, default)
        return _Workers(table)

    def run(self):
        hdr = self.recording.header
        clock = C.VirtualClock(hdr.get("wall_start", 0.0),
                               hdr.get("mono_start", 0.0),
                               hdr.get("utc_offset_s", 0))
        patch = C.install(clock)
        try:
            out, rec = core.run(self.recording, self.handlers, clock=clock,
                                patch=patch,
                                out_header={"mode": "replay"})
        finally:
            patch.uninstall()
            for undo in (getattr(self, "_undo_random", None),
                         getattr(self, "_undo_hash", None)):
                if undo:
                    undo()
            H.uninstall()
            H.rec, H.mode, H.cursor = None, "", None
            H.msfs = None
            if getattr(self, "msfs", None) is not None:
                self.msfs.release()
        return out


def prepare_data_dir(navdb_src) -> Path:
    """A throwaway WILCOATC_DATA with a copy of nav.sqlite: replace_airport()
    writes it (navdata/localdata.py:144), so replay never touches the real one."""
    import shutil
    root = Path(tempfile.mkdtemp(prefix="wilcoatc-replay-"))
    nav = root / "data" / "navdata"
    nav.mkdir(parents=True)
    dest = nav / "nav.sqlite"
    shutil.copyfile(navdb_src, dest)
    os.environ["WILCOATC_DATA"] = str(root)
    try:
        from .. import paths
        paths._data_root = None
    except Exception:
        pass
    return dest


def replay_file(path, navdb=None) -> Recording:
    rec = read_file(path)
    src = navdb or rec.header.get("navdb", {}).get("path")
    if not src or not Path(src).exists():
        raise FileNotFoundError(
            f"nav database {src!r} not found; pass --navdb")
    sha = rec.header.get("navdb", {}).get("sha256")
    if sha and _sha256_file(src) != sha:
        print("warning: nav database differs from the recorded one "
              "(sha256 mismatch)", file=sys.stderr)
    extra = rec.header.get("user_files") or {}
    if extra:
        print("warning: the recording was made with user files that replay "
              "does not have, so decisions that read them can differ: "
              + ", ".join(sorted(extra)), file=sys.stderr)
    if int(rec.header.get("seam", 1)) >= 3 and any(
            i.get("kind") == "feed" and i.get("o") == "fsltl"
            and i.get("m") == "load_installed" and i.get("result")
            for i in rec.items):
        print("warning: the recording was made with an FSLTL livery table. "
              "Replay runs the traffic classes without it, so which model "
              "each aeroplane is drawn with (title_of, level_of, swapping, "
              "target_level) can differ from the recording.",
              file=sys.stderr)
    dest = prepare_data_dir(src)
    return Replayer(rec, dest).run()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(cmd, rest, *, serialize=True) -> int:
    import argparse
    p = argparse.ArgumentParser(prog=f"python -m wilcoatc.replay {cmd}")
    if cmd == "record":
        p.add_argument("-o", "--out", default="session.wreplay")
        p.add_argument("app", nargs=argparse.REMAINDER,
                       help="arguments for the wilcoatc CLI, after --")
        a = p.parse_args(rest)
        app = [x for x in a.app if x != "--"]
        from .. import cli
        _recording.pop("started", None)
        folder = os.path.dirname(os.path.abspath(a.out))
        if not os.path.isdir(folder):
            print(f"cannot record: the folder for {a.out} does not exist "
                  f"({folder}). Create it, then run the same command again.",
                  file=sys.stderr)
            return 2
        if not os.access(folder, os.W_OK):
            print(f"cannot record: the folder {folder} is not writable.",
                  file=sys.stderr)
            return 2
        info = commitinfo.describe(commitinfo.config_argument(app))
        print(f"recording on commit {commitinfo.line(info)}", file=sys.stderr)
        if info["match"] is False:
            print("warning: this checkout is not the commit the config file "
                  f"asks for ({info['config']})", file=sys.stderr)
        undo = install_record(a.out, serialize=serialize,
                              header_extra={"code_commit": info})
        started = False
        try:
            code = record_run(a.out, lambda: cli.main(app))
        finally:
            started = _recording.get("started")
            undo()
        if started:
            print(f"recorded -> {a.out}", file=sys.stderr)
        else:
            print("nothing recorded: that command never created an Engine "
                  "(run the app or a flight command)", file=sys.stderr)
        return code
    if cmd == "replay":
        p.add_argument("recording")
        p.add_argument("-o", "--out", default="")
        p.add_argument("--navdb", default="")
        p.add_argument("--golden", default="")
        a = p.parse_args(rest)
        run = replay_file(a.recording, a.navdb or None)
        from . import normalise as N
        lines = N.normalise(run)
        mine = commitinfo.describe(None)
        recorded = run.header.get("code_commit")
        print(f"replaying on commit {commitinfo.line(mine)}", file=sys.stderr)
        print(f"recorded on commit {commitinfo.line(recorded)}", file=sys.stderr)
        was = ((recorded or {}).get("git") or {}).get("commit")
        now = (mine.get("git") or {}).get("commit")
        if was and now and was != now:
            print("note: this is not the commit the recording was made on",
                  file=sys.stderr)
        if a.out:
            N.write_golden(a.out, lines, {"from": os.path.basename(a.recording),
                                          "replay_commit": mine,
                                          "recorded_commit": recorded})
        if a.golden:
            g = N.read_golden(a.golden)[1]
            d = N.diff_lines(g, lines)
            if d:
                sys.stdout.write(N.unified(g, lines))
                return 1
            print("identical to golden")
        else:
            print(f"replayed: {len(lines)} outbound items")
        return 0
    if cmd == "synth":
        from . import scenario
        return scenario.main(rest, serialize=serialize)
    print(f"unknown command {cmd}", file=sys.stderr)
    return 2
