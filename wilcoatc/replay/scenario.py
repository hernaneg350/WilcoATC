"""A synthetic end-to-end flight, scripted, for recording with the real hooks.

KTST (departure) to KDST over the fictional navdata in :mod:`fixture`: IFR
clearance, pushback, taxi, tower, takeoff, departure. It drives the UNCHANGED
engine headlessly through ``ManualSource`` and typed pilot calls, under a
virtual clock (so elapsed-time logic is exercised and the recording is
reproducible) and a fixed seed.

This is a regression anchor, not a statement that the controller is right:
the golden made from it locks in today's behaviour, bugs included (see
docs/REPLAY_FORMAT.md, "What the synthetic golden does not prove").
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import tempfile
import types
from pathlib import Path

from . import clock as C
from . import engine_hooks as EH
from .fileformat import Recording, read_lines

WALL_START = 1768478400.0          # 2026-01-15T12:00:00Z
MONO_START = 5000.0
SEED = 20260115


def scenario_config():
    from ..config import Config
    cfg = Config()
    f = cfg.flight
    f.callsign, f.aircraft_type = "DAL123", "B738"
    f.departure, f.destination = "KTST", "KDST"
    f.ifr, f.profile, f.cruise_altitude_ft = True, "airliner", 24000
    cfg.weather.online = False
    cfg.traffic.enabled = False
    cfg.sim.enabled = False
    cfg.network.provider = "none"
    cfg.immersion.enabled = False
    cfg.ai.provider = "none"
    return cfg


class Driver:
    """What a person and a simulator would do, one step at a time."""

    def __init__(self, engine, clock, patch, stt):
        self.e, self.clock, self.patch, self.stt = engine, clock, patch, stt

    def wait(self, seconds: float):
        self.clock.set(self.clock.offset + seconds)
        self.patch.refresh()

    def tick(self, n: int = 1, every: float = 0.25):
        for _ in range(n):
            self.wait(every)
            self.e._one_tick()

    def state(self, **fields):
        self.e.source.update(**fields)

    def tune(self, mhz: float):
        self.e.set_radio(mhz)
        self.tick()

    def say_over_stt(self, text: str):
        """A spoken call: the recogniser (scripted) hears ``text``."""
        self.stt.append(text)
        self.wait(1.0)
        self.e._handle_transmission(types.SimpleNamespace(
            audio=None, sample_rate=16000, seconds=2.0))
        self.tick(2)

    def say(self, text: str, language=None):
        self.wait(1.0)
        self.e.handle_text(text, language)
        self.tick(2)


def script(d: Driver):
    e = d.e
    d.state(latitude=40.004, longitude=-99.998, altitude_ft=1000.0,
            altitude_agl_ft=0.0, on_ground=True, com1_active=121.8,
            engines_running=False, type_code="B738", callsign="DAL123",
            battery_master=True, avionics_master=True, heading_true=90.0,
            heading_magnetic=90.0, parking_brake=True,
            # Says "a simulator is here" without one: it is what makes the
            # engine ask for the airport's taxiways on a worker thread.
            source="simconnect")
    e.refresh_state()
    e.begin_session()
    d.tick(4)
    e.play_atis("KTST")
    d.wait(20)
    d.tune(121.8)
    d.say("Test Clearance, Delta one two three, IFR to Destination, "
          "request clearance")
    d.say("Delta one two three, cleared to the Destination airport via radar "
          "vectors then as filed, runway zero nine, maintain eight thousand, "
          "expect flight level two four zero, departure one two five decimal "
          "seven, squawk five seven six zero")
    d.wait(15)
    d.tune(121.9)
    d.say("Test Ground, Delta one two three, at the ramp, request pushback")
    d.wait(30)
    d.state(parking_brake=False, engines_running=True)
    d.tick(8, every=1.0)
    d.say("Test Ground, Delta one two three, request taxi")
    d.state(latitude=40.002, longitude=-100.010, ground_speed_kt=12.0)
    d.tick(10, every=2.0)
    d.state(latitude=40.0006, longitude=-100.0155, ground_speed_kt=0.0)
    d.tune(118.3)
    d.say("Test Tower, Delta one two three, holding short runway zero nine, "
          "ready for departure")
    d.say("Delta one two three, say again")
    d.state(latitude=40.0, longitude=-100.0, ground_speed_kt=80.0)
    d.tick(6, every=1.0)
    d.state(on_ground=False, altitude_ft=1450.0, altitude_agl_ft=450.0,
            ground_speed_kt=150.0, vertical_speed_fpm=2200.0,
            latitude=40.0, longitude=-99.97)
    d.tick(6, every=2.0)
    d.state(altitude_ft=4200.0, altitude_agl_ft=3200.0, ground_speed_kt=220.0,
            latitude=40.05, longitude=-99.85)
    d.tick(8, every=5.0)
    d.say_over_stt("Test Departure, Delta one two three, passing four "
                   "thousand two hundred, climbing eight thousand")
    d.state(altitude_ft=8000.0, altitude_agl_ft=7000.0,
            latitude=40.2, longitude=-99.6)
    d.tick(8, every=10.0)
    e.swap_radio()
    d.tick(2)


def record(out, *, serialize: bool = True, navdb_path=None, config=None,
           script_fn=None, prepare=None, seam: int = EH.SEAM,
           msfs=None) -> Recording:
    """Run the scenario under the record hooks and return the recording.

    ``out`` is a path or a text stream. The nav database is built from the
    fixture into a temp folder unless ``navdb_path`` is given.

    ``config``, ``script_fn`` (a function of the :class:`Driver`) and
    ``prepare`` (a function of the engine, run after it is built and
    wrapped for recording, before the script) let a test record another
    flow with the same hooks; the defaults are the ktst scenario. ``seam``
    is the recording's seam version (1: every boundary member recorded).
    ``msfs`` is a stand-in simulator (fakemsfs.FakeMSFS) the sim-side classes
    attach to, for seam 3."""
    from . import fixture
    stream = io.StringIO() if out is None else out
    tmp = Path(tempfile.mkdtemp(prefix="wilcoatc-synth-"))
    os.environ["WILCOATC_DATA"] = str(tmp)
    try:
        from .. import paths
        paths._data_root = None
    except Exception:
        pass
    db = Path(navdb_path) if navdb_path else fixture.build_navdb(tmp)

    from ..engine import Engine  # noqa: F401  (imports the engine modules)
    from ..navdata.db import NavDB
    clock = C.VirtualClock(WALL_START, MONO_START, 0)
    patch = C.install(clock)
    undo = EH.install_record(stream, serialize=serialize, seed=SEED, seam=seam,
                             msfs=msfs,
                             clock_fns=(clock.monotonic, clock.time),
                             header_extra={"utc_offset_s": 0,
                                           "scenario": "ktst-ifr-departure"})
    try:
        stt: list = []
        engine = EH.build_headless_engine(config or scenario_config(),
                                          NavDB(db), stt_script=stt)
        patch.refresh()
        if prepare is not None:
            prepare(engine)
        (script_fn or script)(Driver(engine, clock, patch, stt))
    finally:
        EH.close_recording(by="quit")
        undo()
        patch.uninstall()
    if isinstance(stream, io.StringIO):
        return read_lines(stream.getvalue().splitlines(True)), db
    return None, db


def main(rest, *, serialize=True) -> int:
    p = argparse.ArgumentParser(prog="python -m wilcoatc.replay synth")
    p.add_argument("-o", "--out", default="synth.wreplay")
    p.add_argument("--navdb-out", default="",
                   help="keep the fixture nav.sqlite here (needed to replay)")
    a = p.parse_args(rest)
    _, db = record(a.out, serialize=serialize)
    if a.navdb_out:
        import shutil
        shutil.copyfile(db, a.navdb_out)
    print(f"wrote {a.out} (nav database: {a.navdb_out or db})")
    return 0
