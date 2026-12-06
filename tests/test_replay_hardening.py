"""Tests for the harness hardening (docs/HARNESS_ISSUES.md HI-xx).

Each class names the issue it proves. They drive the unchanged engine
headlessly like tests/test_replay_engine.py and need the same dependencies.
"""
import io
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE_ENGINE_DEPS = True
except ImportError:
    HAVE_ENGINE_DEPS = False

if HAVE_ENGINE_DEPS:
    from wilcoatc.replay import clock as C, core, engine_hooks as EH
    from wilcoatc.replay import fixture, scenario
    from wilcoatc.replay import normalise as N
    from wilcoatc.replay.fileformat import read_lines
    from wilcoatc.replay.recorder import Recorder

need_engine = unittest.skipUnless(HAVE_ENGINE_DEPS, "engine dependencies missing")


def fresh_engine(config=None):
    """A headless engine over the fixture nav database, data root in a temp
    folder. Nothing is recorded yet."""
    from wilcoatc.navdata.db import NavDB
    tmp = Path(tempfile.mkdtemp(prefix="wilcoatc-hard-"))
    os.environ["WILCOATC_DATA"] = str(tmp)
    from wilcoatc import paths
    paths._data_root = None
    db = fixture.build_navdb(tmp)
    return EH.build_headless_engine(config or scenario.scenario_config(),
                                    NavDB(db), stt_script=[]), db


def items_of(rec: "Recorder", out: io.StringIO):
    rec.close()
    return read_lines(out.getvalue().splitlines(True)).items


@need_engine
class AliasesHI11(unittest.TestCase):
    """HI-11: an alias of a boundary object bypassed the proxy. The one the
    old list missed was ``crew.player`` (the cabin player, crew.py:323);
    its ``busy`` decides when the cabin may speak (crew.py:1128, 1651)."""

    def setUp(self):
        self.engine, _ = fresh_engine()
        self.out = io.StringIO()
        self.rec = Recorder(self.out)
        self.addCleanup(EH.H.uninstall)

    def test_crew_player_is_the_recorded_cabin(self):
        EH.wrap_record_boundaries(self.engine, self.rec)
        self.assertIs(self.engine.crew.player, self.engine.cabin)
        self.assertIs(self.engine.brain.ground, self.engine.gsx)

    def test_a_read_through_the_alias_is_a_recorded_answer(self):
        EH.wrap_record_boundaries(self.engine, self.rec)
        self.assertFalse(self.engine.crew.player.busy)
        feeds = [i for i in items_of(self.rec, self.out)
                 if i["kind"] == "feed"]
        self.assertEqual([(f["o"], f["m"]) for f in feeds],
                         [("cabin", "@busy")])

    def test_generic_scan_finds_an_alias_nobody_listed(self):
        # A holder the static list does not know: it must still be re-pointed.
        holder = type("Holder", (), {})()
        holder.__class__.__module__ = "wilcoatc.fake"
        holder.link = self.engine.simground
        holder.many = [self.engine.simground, 1]
        holder.by_name = {"a": self.engine.simground}
        holder.method = self.engine.simground.layout
        self.engine.brain.extra_holder = holder
        EH.wrap_record_boundaries(self.engine, self.rec)
        self.assertIs(holder.link, self.engine.simground)
        self.assertIs(holder.many[0], self.engine.simground)
        self.assertIs(holder.by_name["a"], self.engine.simground)
        self.assertEqual(holder.method.__name__, "call")   # the proxy's wrapper

    def test_replay_stubs_replace_aliases_too(self):
        cursor = core.Cursor([])
        out = Recorder(io.StringIO())
        EH.wrap_replay_boundaries(self.engine, cursor, out)
        self.assertIs(self.engine.brain.ground, self.engine.gsx)
        self.assertIsInstance(self.engine.brain.ground, EH.B.BoundaryStub)


def replay_of(rec, db):
    return EH.Replayer(rec, EH.prepare_data_dir(db)).run()


def prelude(d):
    """The first minutes of the ktst scenario: on the ramp, clearance
    frequency tuned."""
    d.state(latitude=40.004, longitude=-99.998, altitude_ft=1000.0,
            altitude_agl_ft=0.0, on_ground=True, com1_active=121.8,
            engines_running=False, type_code="B738", callsign="DAL123",
            battery_master=True, avionics_master=True, heading_true=90.0,
            heading_magnetic=90.0, parking_brake=True, source="simconnect")
    d.e.refresh_state()
    d.e.begin_session()
    d.tick(4)
    d.tune(121.8)


CALL = "Test Clearance, Delta one two three, IFR to Destination, request clearance"


@need_engine
class CallbacksAndThreadsHI06HI08(unittest.TestCase):
    """HI-06 / HI-08: work that reaches the engine from a thread that is not
    the engine's own, or from inside a boundary call."""

    def test_nested_boundary_calls_are_part_of_the_outer_call(self):
        # simtraffic.sync fires on_swapped, which calls simdoors.carry
        # (engine.py:4162). Replay stubs sync and never runs the inside, so
        # recording the inside would leave a cmd item replay cannot produce.
        from wilcoatc.replay import boundary as B
        out = io.StringIO()
        rec = Recorder(out)
        EH.H.rec = rec
        self.addCleanup(setattr, EH.H, "rec", None)
        doors = types.SimpleNamespace(carry=lambda *a: None)
        doors_proxy = B.BoundaryProxy(doors, "simdoors", rec, commands=["carry"],
                                      quiet=EH._quiet)
        traffic = types.SimpleNamespace()
        traffic.sync = EH._guarded(lambda *a: doors_proxy.carry(1, 2, "t"))
        proxy = B.BoundaryProxy(traffic, "simtraffic", rec, commands=["sync"],
                                quiet=EH._quiet)
        with rec.unit("tick"):
            proxy.sync({}, 1.0)
            doors_proxy.carry(3, 4, "u")          # not nested: recorded
        cmds = [(i["o"], i["m"]) for i in items_of(rec, out)
                if i["kind"] == "cmd"]
        self.assertEqual(cmds, [("simtraffic", "sync"), ("simdoors", "carry")])

    def test_engine_proxies_are_quiet_inside_a_boundary_call(self):
        engine, _ = fresh_engine()
        EH.wrap_record_boundaries(engine, Recorder(io.StringIO()))
        self.addCleanup(EH.H.uninstall)
        for name in ("simtraffic", "simdoors", "gsx", "cabin", "weather_provider"):
            self.assertIs(object.__getattribute__(getattr(engine, name),
                                                  "_quiet"), EH._quiet, name)

    def test_a_spoken_call_through_end_transmission_replays(self):
        # engine.py:2804: the push-to-talk path starts a thread whose body is
        # _handle_transmission; it was recorded as a worker unit replay could
        # not start, so every recording made with the microphone failed.
        def prepare(engine):
            engine.microphone.recording = True
            engine.microphone.stop = lambda: types.SimpleNamespace(
                too_quiet=False, audio=None, sample_rate=16000, seconds=2.5)

        def flow(d):
            prelude(d)
            d.stt.append(CALL)
            before = set(threading.enumerate())
            d.wait(1.0)
            d.e.end_transmission()
            for t in set(threading.enumerate()) - before:
                t.join(10)
            d.tick(2)

        rec, db = scenario.record(None, script_fn=flow, prepare=prepare)
        names = [i["name"] for i in rec.items if i["kind"] == "unit_begin"]
        self.assertIn("worker:" + EH.TRANSMISSION_WORKER, names)
        unit = [i for i in rec.items if i["kind"] == "unit_begin"
                and i["name"] == "worker:" + EH.TRANSMISSION_WORKER][0]
        self.assertEqual(unit["seconds"], 2.5)
        said = [i for i in rec.items if i["kind"] == "tx"]
        self.assertTrue(said, "the controller answered the spoken call")
        run = replay_of(rec, db)
        self.assertEqual(N.normalise(run), N.normalise(rec))

    def test_items_from_a_foreign_thread_are_flagged_and_not_replayed(self):
        # A panel/PTT thread calls the engine outside any unit: an emit
        # (out) and a device read (in). Before, the read was an inbound item
        # nothing could deliver, and replay stopped on it.
        def flow(d):
            prelude(d)

            def panel():
                d.e.emit("info", "the panel says hello")
                d.e.microphone.recording

            t = threading.Thread(target=panel)
            t.start(); t.join()
            d.say(CALL)

        rec, db = scenario.record(None, script_fn=flow)
        amb = [i for i in rec.items if i.get("amb")]
        self.assertEqual({(i["dir"], i["kind"]) for i in amb},
                         {("out", "ui"), ("in", "feed")})
        self.assertFalse([i for i in rec.items
                          if i.get("amb") and i["kind"].startswith("unit")])
        self.assertTrue(rec.complete)
        run = replay_of(rec, db)
        self.assertEqual(N.normalise(run), N.normalise(rec))
        self.assertNotIn("the panel says hello", "".join(N.normalise(rec)))


PLN = """<?xml version="1.0" encoding="UTF-8"?>
<SimBase.Document Type="AceXML" version="1,0"><FlightPlan.FlightPlan>
<DepartureID>KTST</DepartureID><DestinationID>KDST</DestinationID>
<FPType>IFR</FPType><CruisingAlt>24000</CruisingAlt>
<ATCWaypoint id="ALPHA"><ATCWaypointType>Intersection</ATCWaypointType>
<ICAO><ICAORegion>K1</ICAORegion><ICAOIdent>ALPHA</ICAOIdent></ICAO></ATCWaypoint>
<ATCWaypoint id="BRAVO"><ATCWaypointType>Intersection</ATCWaypointType>
<ICAO><ICAORegion>K1</ICAORegion><ICAOIdent>BRAVO</ICAOIdent></ICAO></ATCWaypoint>
</FlightPlan.FlightPlan></SimBase.Document>"""


class _FakeSimFixes:
    """What a running simulator would answer for two intersections the
    database does not have."""
    POS = {"ALPHA": (40.2, -99.8), "BRAVO": (40.4, -99.5)}

    def __init__(self, dll_path=""):
        pass

    def __call__(self, ident, region, kind):
        return self.POS.get(ident)


@need_engine
class SimFixesHI01(unittest.TestCase):
    """HI-01: a .pln route is placed by SimFixes (engine.py:1807), whose
    answers decide the route; replay asked the simulator (nobody) instead."""

    def test_pln_route_replays_with_the_recorded_fixes(self):
        from wilcoatc.integrations import fixes
        original = fixes.SimFixes
        cfg = scenario.scenario_config()
        cfg.sim.enabled = True
        routes = {}

        def flow(d):
            prelude(d)
            routes["record"] = d.e.load_route_text(PLN)
            d.tick(2)

        fixes.SimFixes = _FakeSimFixes
        try:
            rec, db = scenario.record(None, script_fn=flow, config=cfg)
        finally:
            fixes.SimFixes = original
        feeds = [(i["args"], i["result"]) for i in rec.items
                 if i["kind"] == "feed" and i.get("o") == "simfixes"]
        self.assertEqual([a[0][0] for a in feeds[:2]], ["ALPHA", "BRAVO"])
        self.assertEqual(feeds[0][1], {"$t": [40.2, -99.8]})
        self.assertIn("ALPHA", routes["record"])
        run = replay_of(rec, db)
        self.assertEqual(N.normalise(run), N.normalise(rec))
        self.assertIs(fixes.SimFixes, original)

    def test_replay_without_the_recorded_answers_would_lose_the_fixes(self):
        # What the old replay did: the real SimFixes finds no simulator and
        # the database has no intersections, so the route changes.
        from wilcoatc.atc.route import from_pln, resolver
        engine, _ = fresh_engine()
        lost = from_pln(PLN, resolver(engine.navdb, None))
        kept = from_pln(PLN, resolver(engine.navdb, _FakeSimFixes()))
        self.assertNotEqual(lost.described(), kept.described())


@need_engine
class SimBriefHI15(unittest.TestCase):
    """HI-15 (panel path): the SimBrief button calls Engine.load_flight_plan
    from a web thread (web/server.py:996). It was not an entry point, so the
    "SimBrief: ..." line it emits was an unreproducible output and the fetch
    was the real network."""

    def _plan(self):
        from wilcoatc.integrations.simbrief import Ofp
        return Ofp(callsign="DAL123", aircraft_type="B738", origin="KTST",
                   destination="KDST", cruise_altitude_ft=24000)

    def test_button_press_is_one_unit_and_replays_without_the_network(self):
        from wilcoatc.integrations import simbrief
        original = simbrief.fetch
        calls = []

        def fake(user, *a, **k):
            calls.append(user)
            if user == "bad":
                raise simbrief.SimBriefError("No such pilot.")
            return self._plan()

        def flow(d):
            prelude(d)
            d.e.load_flight_plan("pilot1")
            with self.assertRaises(simbrief.SimBriefError):
                d.e.load_flight_plan("bad")
            d.tick(2)

        simbrief.fetch = fake
        try:
            rec, db = scenario.record(None, script_fn=flow)
        finally:
            simbrief.fetch = original
        self.assertEqual(calls, ["pilot1", "bad"])
        units = [i["name"] for i in rec.items if i["kind"] == "unit_begin"]
        self.assertEqual(units.count("load_flight_plan"), 2)
        self.assertNotIn("apply_flight_plan", units)     # nested in the first
        text = "".join(N.normalise(rec))
        self.assertIn("SimBrief: ", text)
        self.assertIn('"entry_exc"', text)       # the failed press is compared
        # Replay with a fetch that would fail the test if it were called.
        simbrief.fetch = lambda *a, **k: self.fail("the network was reached")
        try:
            run = replay_of(rec, db)
        finally:
            simbrief.fetch = original
        self.assertEqual(N.normalise(run), N.normalise(rec))


@need_engine
class StartHI05HI15(unittest.TestCase):
    """HI-05: Engine.start (the on-disk runway cache, engine.py:3773) and
    HI-15 (the SimBrief worker it starts, engine.py:924) are outside what a
    replay re-ran. The real app always calls start()."""

    def setUp(self):
        from wilcoatc.engine import Engine
        from wilcoatc.integrations import simbrief
        self.Engine, self.simbrief = Engine, simbrief
        self.orig_loop = Engine._situation_loop
        self.orig_fetch = simbrief.fetch

        def loop(self):                 # no real-time thread in a test
            return None
        loop.__qualname__ = "Engine._situation_loop"
        Engine._situation_loop = loop
        self.addCleanup(setattr, Engine, "_situation_loop", self.orig_loop)
        self.addCleanup(setattr, simbrief, "fetch", self.orig_fetch)

    def config(self):
        cfg = scenario.scenario_config()
        cfg.ptt.mode = "none"
        cfg.simbrief.load_on_start = True
        cfg.simbrief.username = "pilot1"
        return cfg

    def test_start_replays_with_the_cache_and_the_simbrief_worker(self):
        from dataclasses import replace
        from wilcoatc.navdata.runway_cache import RunwayCache
        from wilcoatc.paths import data_root
        calls = []

        def fake(user, *a, **k):
            calls.append(user)
            from wilcoatc.integrations.simbrief import Ofp
            return Ofp(callsign="DAL123", aircraft_type="B738",
                       origin="KTST", destination="KDST",
                       cruise_altitude_ft=24000)
        self.simbrief.fetch = fake

        def prepare(engine):
            # What an earlier session with the simulator left on disk.
            rws = [replace(r, he_ident="27") for r in
                   engine.navdb.db_runways("KTST")]
            RunwayCache(data_root() / "airports").save("KTST", rws)

        def flow(d):
            prelude_state(d)
            d.e.start(connect_sim=False)
            d.e._plan_thread.join(10)
            d.tick(3)
            d.say(CALL)

        rec, db = scenario.record(None, script_fn=flow, prepare=prepare,
                                  config=self.config())
        self.assertEqual(calls, ["pilot1"])
        names = [i["name"] for i in rec.items if i["kind"] == "unit_begin"]
        self.assertIn("start", names)
        self.assertIn("worker:WilcoATC-simbrief", names)
        loads = [i for i in rec.items if i["kind"] == "feed"
                 and i.get("o") == "runway_cache" and i["m"] == "load"]
        self.assertTrue(loads)
        self.assertTrue(any(i["result"] for i in loads),
                        "the cached runways were read by the engine")
        self.simbrief.fetch = lambda *a, **k: self.fail("network reached")
        rp = EH.Replayer(rec, EH.prepare_data_dir(db))
        run = rp.run()
        self.assertEqual(N.normalise(run), N.normalise(rec))
        self.assertEqual(rp.engine.navdb.runway_source("KTST"), "cache")
        # The replay's data root has no airports/ folder at all.
        self.assertFalse((data_root() / "airports").exists())


@need_engine
class MachineReadsHI10(unittest.TestCase):
    """The LVAR bridge and FSLTL's table are read from the machine inside
    Engine.start/attach_simulator; both are recorded and served in replay."""

    def tearDown(self):
        EH.H.rec = None
        EH.H.uninstall()

    def test_bridge_and_fsltl_round_trip(self):
        from wilcoatc.integrations import fsltl, lvars

        class Bridge:
            available, name = True, "FakeBridge"

        class Table:
            source, airlines = "rules.json", 12

            def has_livery(self, airline, type_code):
                return airline == "DAL"

            def __len__(self):
                return 3

            def __bool__(self):
                return True

        saved = (lvars.open_bridge, fsltl.load_installed)
        lvars.open_bridge = lambda *a, **k: Bridge()
        fsltl.load_installed = lambda *a, **k: Table()
        try:
            out = io.StringIO()
            rec = Recorder(out)
            EH.H.rec = rec
            EH.install_start_record()
            b = lvars.open_bridge("auto", "", object())
            t = fsltl.load_installed(None, "")
            self.assertEqual((b.name, t.has_livery("DAL", "B738"),
                              t.has_livery("XXX", "B738")),
                             ("FakeBridge", True, False))
            self.assertEqual(t.airlines, 12)
            items = items_of(rec, out)
            EH.H.uninstall()
            EH.H.rec = None
            cur = core.Cursor(items)
            EH.install_start_replay(cur, Recorder(io.StringIO()))
            b2 = lvars.open_bridge("auto", "", None)
            t2 = fsltl.load_installed(None, "")
            self.assertEqual((b2.available, b2.name), (True, "FakeBridge"))
            self.assertEqual((t2.has_livery("DAL", "B738"),
                              t2.has_livery("XXX", "B738"), t2.airlines,
                              len(t2)), (True, False, 12, 3))
            self.assertTrue(cur.done())
        finally:
            EH.H.uninstall()
            lvars.open_bridge, fsltl.load_installed = saved


@need_engine
class UserFilesHI10(unittest.TestCase):
    def test_manifest_lists_override_files_and_nothing_else(self):
        root = Path(tempfile.mkdtemp(prefix="wilcoatc-uf-"))
        self.assertEqual(EH.user_files(root), {})
        (root / "data" / "navdata").mkdir(parents=True)
        (root / "data" / "navdata" / "taxiway_words.csv").write_text("x")
        (root / "data" / "navdata" / "nav.sqlite").write_text("db")
        (root / "checklists").mkdir()
        (root / "checklists" / "a320.yaml").write_text("y")
        (root / "adsb_cache.json").write_text("{}")
        found = EH.user_files(root)
        self.assertEqual(sorted(found), ["checklists/a320.yaml",
                                         "data/navdata/taxiway_words.csv"])
        self.assertEqual(len(found["checklists/a320.yaml"]), 64)

    def test_the_header_carries_it(self):
        rec, _ = scenario.record(None)
        self.assertEqual(rec.header["user_files"], {})


def _dummy_args(fn):
    import inspect
    out = []
    for prm in inspect.signature(fn).parameters.values():
        if prm.default is prm.empty and prm.kind in (prm.POSITIONAL_ONLY,
                                                     prm.POSITIONAL_OR_KEYWORD):
            out.append("KTST")
    return out


@need_engine
class BoundariesHI12(unittest.TestCase):
    """HI-12: the boundary classification was only exercised for the objects
    the synthetic flight reaches. Every listed member of every wired object
    is called here on a real (disabled) object, recorded through the proxy and
    served back by the stub on a second engine; values and exceptions must
    match, and the members must exist."""

    def calls(self, engine):
        for attr, (queries, commands) in EH.BOUNDARIES.items():
            real = getattr(engine, attr)
            q, c, p = EH._members(real, queries, commands)
            for name in q:
                yield attr, name, "q"
            for name in p:
                yield attr, name, "p"
            for name in c:
                yield attr, name, "c"

    def run_calls(self, engine, results):
        for attr, name, kind in self.calls(engine):
            obj = getattr(engine, attr)
            try:
                if kind == "p":
                    value = getattr(obj, name)
                else:
                    fn = getattr(obj, name)
                    real = getattr(getattr(obj, "_t", obj), name)
                    value = fn(*_dummy_args(real))
                results.append((attr, name, "ok", repr(EH.encode(value))))
            except EH.core.Divergence:
                raise
            except Exception as exc:
                results.append((attr, name, "exc", type(exc).__name__ if
                                not isinstance(exc, EH.B.FeedError) else
                                str(exc).split(":")[0]))

    def test_every_listed_member_exists(self):
        engine, _ = fresh_engine()
        for attr, (queries, commands) in EH.BOUNDARIES.items():
            real = getattr(engine, attr)
            for name in list(queries) + list(commands):
                self.assertTrue(hasattr(real, name), f"{attr}.{name}")

    def test_all_wired_objects_round_trip(self):
        engine, _ = fresh_engine()
        out = io.StringIO()
        rec = Recorder(out)
        EH.H.rec = rec
        self.addCleanup(setattr, EH.H, "rec", None)
        self.addCleanup(EH.H.uninstall)
        EH.wrap_record_boundaries(engine, rec)
        recorded = []
        self.run_calls(engine, recorded)
        items = items_of(rec, out)
        feeds = [i for i in items if i["kind"] == "feed"]
        self.assertGreater(len(feeds), 60)
        engine2, _ = fresh_engine()
        out2 = io.StringIO()
        rec2 = Recorder(out2)
        EH.wrap_replay_boundaries(engine2, core.Cursor(items), rec2)
        replayed = []
        self.run_calls(engine2, replayed)
        cmds = [i for i in items if i["kind"] == "cmd"]
        self.assertGreater(len(cmds), 20)
        self.assertEqual(N.normalise([i for i in items_of(rec2, out2)]),
                         N.normalise(cmds))
        self.assertEqual(len(recorded), len(replayed))
        for a, b in zip(recorded, replayed):
            if a[2] == "exc":
                self.assertEqual(b[2], "exc", a)
            else:
                self.assertEqual(a, b)
        objects = {i["o"] for i in items if i["kind"] in ("feed", "cmd")}
        for want in ("simtraffic", "simvehicles", "simdoors", "simsystems",
                     "servicepoints", "facilities"):
            self.assertIn(want, objects)

    def test_a_ground_layout_survives_the_round_trip(self):
        # SimGround.layout returns an atc.ground.GroundLayout, a plain class:
        # it used to be stored as its repr and replay got a string.
        from wilcoatc.atc import ground
        from wilcoatc.replay import boundary as B
        points = [("t", 0, 0.0, 0.0), ("t", 0, 100.0, 0.0), ("t", 0, 200.0, 0.0)]
        parkings = [(1, 0, 0, "", 1, 0, 90.0, 20.0, 0.0, 30.0)]
        paths = [(ground.PATH_TAXI, 20.0, 0, 0, 0, 1, 0),
                 (ground.PATH_TAXI, 20.0, 0, 0, 1, 2, 0)]
        layout = ground.GroundLayout("KTST", 40.0, -100.0, points, parkings,
                                     paths, ["A"])
        target = types.SimpleNamespace(layout=lambda ident: layout)
        out = io.StringIO()
        rec = Recorder(out)
        proxy = B.BoundaryProxy(target, "simground", rec, queries=["layout"])
        proxy.layout("KTST")
        items = items_of(rec, out)
        stub = B.BoundaryStub("simground", core.Cursor(items),
                              Recorder(io.StringIO()), queries=["layout"])
        got = stub.layout("KTST")
        self.assertIsInstance(got, ground.GroundLayout)
        self.assertEqual(got.xy, layout.xy)
        self.assertEqual(got.edges, layout.edges)
        self.assertEqual(got.stands, layout.stands)
        self.assertEqual(got.runway_nodes, layout.runway_nodes)


@need_engine
class CrewHI21to24(unittest.TestCase):
    """HI-21..24: the crew (first officer, cabin) under the harness, with the
    synthesiser's audio length (HI-22) and the announcement library on disk
    (HI-23) as recorded answers, and the immersion settings carried by the
    header config (HI-24)."""

    def setUp(self):
        self.had_sf = sys.modules.get("soundfile")
        self.addCleanup(self._restore_soundfile)

    def _restore_soundfile(self):
        if self.had_sf is None:
            sys.modules.pop("soundfile", None)
        else:
            sys.modules["soundfile"] = self.had_sf

    def config(self):
        cfg = scenario.scenario_config()
        cfg.immersion.enabled = True
        cfg.immersion.copilot = True
        cfg.immersion.cabin = True
        return cfg

    def test_the_whole_crew_flight_records_and_replays(self):
        import numpy as np
        from wilcoatc.paths import announcements_dir

        # No decoder is installed here; a stand-in reads "a 1.5 s file".
        sys.modules["soundfile"] = types.SimpleNamespace(
            read=lambda path, **k: (np.zeros((24000, 1), dtype="float32"),
                                    16000))

        def prepare(engine):
            folder = announcements_dir() / "Announcements"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "CaptainWelcome.wav").write_bytes(b"RIFF")

        rec, db = scenario.record(None, config=self.config(), prepare=prepare)
        crew = [i for i in rec.items if i["kind"] == "ui"
                and i.get("ev") == "crew"]
        self.assertGreaterEqual(len(crew), 10)
        speakers = {i["speaker"] for i in crew}
        self.assertTrue({"First officer", "Cabin manager"} <= speakers,
                        speakers)
        # The pilot's own file was picked and its length recorded (HI-23).
        picks = [i for i in rec.items if i["kind"] == "feed"
                 and i.get("o") == "announcements" and i["m"] == "pick"]
        self.assertTrue(any(i["result"] for i in picks), "a recording was picked")
        loads = [i for i in rec.items if i["kind"] == "feed"
                 and i.get("o") == "announcements" and i["m"] == "load"]
        self.assertEqual(loads[0]["result"], {"n": 24000, "rate": 16000})
        self.assertTrue(any("CaptainWelcome" in i["text"] for i in crew))
        # HI-22: the audio length of every rendered line is an answer.
        speaks = [i for i in rec.items if i["kind"] == "feed"
                  and i.get("o") == "synth" and i["m"] == "speak"]
        self.assertGreater(len(speaks), 20)
        self.assertTrue(all(i["result"]["n"] > 0 for i in speaks))
        # Replay on a data root with no announcements folder and no decoder.
        sys.modules.pop("soundfile", None)
        rp = EH.Replayer(rec, EH.prepare_data_dir(db))
        run = rp.run()
        self.assertEqual(N.normalise(run, keep_time=True),
                         N.normalise(rec, keep_time=True))
        from wilcoatc.paths import data_root
        self.assertFalse((data_root() / "announcements" / "Announcements"
                          / "CaptainWelcome.wav").exists())
        # HI-24: the immersion settings come from the header config.
        import dataclasses
        want = EH.decode(rec.header["config"])["immersion"]
        self.assertEqual(dataclasses.asdict(rp.engine.config.immersion), want)
        self.assertTrue(rp.engine.config.immersion.cabin)

def panel_snapshot_loop(engine, stop, errors, every=0.02, calls=None):
    """What the web panel's ``snapshot()`` does to the engine, from its own
    thread (web/server.py:2015-2025): ask for the weather and the ATIS of the
    field in view. ``wilcoatc.web.server`` needs a web stack that is not a
    dependency of the tests, so the two calls are made here."""
    import time as _t
    while not stop.is_set():
        try:
            station = engine.station
            ident = station.ident if station is not None else "KTST"
            engine.weather_for(ident)
            engine.atis_for(ident)
            if calls is not None:
                calls.append(1)
        except Exception as exc:                       # pragma: no cover
            errors.append(exc)
        _t.sleep(every)


def flow_with_panel(errors):
    def flow(d):
        # The simulated world changes between units, as it does in replay:
        # the clock moves under the unit lock.
        locked_wait = d.wait

        def wait(seconds):
            with EH.H.rec.unit_lock:
                locked_wait(seconds)
        d.wait = wait
        stop = threading.Event()
        calls = []
        t = threading.Thread(target=panel_snapshot_loop,
                             args=(d.e, stop, errors, 0.02, calls), name="panel")

        def panel_looks(n=3):
            # Let the panel look n more times before the world moves on.
            import time as _t
            want, end = len(calls) + n, _t.monotonic() + 10
            while len(calls) < want and _t.monotonic() < end:
                _t.sleep(0.01)
        t.start()
        try:
            d.state(sea_level_pressure_hpa=1013.0, ambient_wind_direction=90.0,
                    ambient_wind_velocity=5.0)
            panel_looks()
            scenario.script(d)
            # The weather changes and its minute is up: the letter rolls.
            d.state(ambient_wind_direction=200.0, ambient_wind_velocity=14.0,
                    sea_level_pressure_hpa=1004.0)
            d.wait(70)
            panel_looks()
            d.tick(3)
            d.wait(70)
            panel_looks()
            d.tick(3)
        finally:
            stop.set()
            t.join(10)
    return flow


@need_engine
class PanelThreadHI31(unittest.TestCase):
    """HI-31: the panel's ``snapshot()`` calls ``weather_for`` and ``atis_for``
    from its own thread. They write engine state (caches, the ATIS letter,
    the approaches worker), so they are recorded and replayed entry points."""

    @classmethod
    def setUpClass(cls):
        cls.errors = []
        cls.rec, cls.db = scenario.record(None,
                                          script_fn=flow_with_panel(cls.errors))

    def test_the_recording_holds_the_panel_calls_as_units(self):
        self.assertEqual(self.errors, [])
        self.assertTrue(self.rec.complete)
        names = [i["name"] for i in self.rec.items if i["kind"] == "unit_begin"]
        self.assertGreater(names.count("atis_for"), 2)
        self.assertGreater(names.count("weather_for"), 2)
        # Nothing the panel thread does is ambient any more.
        amb = [i for i in self.rec.items if i.get("amb")]
        self.assertEqual([i for i in amb if i["kind"] in ("radio_log", "tx")], [])
        # The approaches worker (engine.py:3792), started from atis_for, is
        # part of the recording and the replay starts it (HI-31).
        begin = [i for i in self.rec.items if i["kind"] == "unit_begin"]
        self.assertTrue([i for i in begin if i["name"].startswith(
            "worker:WilcoATC-approaches")])

    def test_the_atis_letters_rolled(self):
        rows = [i for i in self.rec.items if i["kind"] == "radio_log"
                and i["rk"] == "decision" and i["fields"].get("what") == "atis"]
        letters = [r["fields"]["letter"] for r in rows]
        self.assertGreaterEqual(len(set(letters)), 2, letters)

    def test_two_replays_are_complete_identical_and_match_the_recording(self):
        first = replay_of(self.rec, self.db)
        second = replay_of(self.rec, self.db)
        self.assertTrue(first.complete and second.complete)
        a, b = N.normalise(first), N.normalise(second)
        self.assertEqual(a, b)
        self.assertEqual(a, N.normalise(self.rec))
        atis = lambda lines: [x for x in lines if '"atis"' in x or "atis" in x]
        self.assertGreaterEqual(len(atis(a)), 2)
        self.assertEqual(atis(a), atis(N.normalise(self.rec)))


def feed_count(rec, o=None, m=None):
    return len([i for i in rec.items if i["kind"] == "feed"
                and (o is None or i["o"] == o) and (m is None or i["m"] == m)])


@need_engine
class SeamHI32(unittest.TestCase):
    """HI-32: seam version 2. The members in ``engine_hooks.RUN_REAL`` are no
    longer recorded and replay runs them for real; a recording with no
    ``seam`` (or ``seam: 1``) replays exactly as before."""

    @classmethod
    def setUpClass(cls):
        cls.new, cls.db2 = scenario.record(None)
        cls.old, cls.db1 = scenario.record(None, seam=1)

    def test_the_header_says_which_seam(self):
        self.assertEqual(self.new.header["seam"], 2)
        self.assertEqual(self.old.header["seam"], 1)

    def test_run_real_members_are_not_recorded_at_seam_2(self):
        self.assertGreater(feed_count(self.old, "online", "@enabled"), 10)
        self.assertEqual(feed_count(self.new, "online", "@enabled"), 0)
        self.assertEqual(feed_count(self.new, "simtraffic", "has_detailed"), 0)

    def test_the_volume_drops_by_exactly_the_run_real_feeds(self):
        gone = sum(feed_count(self.old, o, m if m.startswith("@") else m)
                   for o, names in EH.RUN_REAL.items() for m in
                   [("@" + n if n == "enabled" else n) for n in names])
        self.assertEqual(feed_count(self.old) - feed_count(self.new), gone)
        self.assertGreater(gone, 0)
        # Nothing else changed: the outputs are the same stream.
        self.assertEqual(N.normalise(self.old), N.normalise(self.new))

    def test_a_seam_2_recording_replays_twice_identically(self):
        a = replay_of(self.new, self.db2)
        b = replay_of(self.new, self.db2)
        self.assertEqual(N.normalise(a), N.normalise(b))
        self.assertEqual(N.normalise(a), N.normalise(self.new))

    def test_a_seam_1_recording_replays_as_before(self):
        run = replay_of(self.old, self.db1)
        self.assertEqual(N.normalise(run), N.normalise(self.old))

    def test_a_file_with_no_seam_field_is_seam_1(self):
        old = scenario.read_lines(
            [__import__("json").dumps({k: v for k, v in
                                       self.old.header.items() if k != "seam"})
             + "\n"] + [__import__("json").dumps(i) + "\n"
                        for i in self.old.items])
        self.assertNotIn("seam", old.header)
        self.assertEqual(N.normalise(replay_of(old, self.db1)),
                         N.normalise(self.old))

    def test_replay_does_not_consume_a_recorded_answer_for_a_run_real_member(self):
        # The recording of seam 1 has `online @enabled` answers; replayed as
        # seam 2 they would be unexpected items in the way of the next answer.
        # Replay of seam 2 never asks for them (the test above is the proof);
        # here the stub itself: no cursor item is consumed.
        engine, _ = fresh_engine()
        cursor = core.Cursor([])
        EH.wrap_replay_boundaries(engine, cursor, Recorder(io.StringIO()), seam=2)
        self.assertFalse(engine.online.enabled)           # config: provider none
        self.assertEqual(cursor.pos, 0)
        self.assertIsInstance(engine.simtraffic.has_detailed("B738", ""), bool)
        self.assertEqual(cursor.pos, 0)

    def test_has_detailed_does_not_need_the_fsltl_table_in_replay(self):
        engine, _ = fresh_engine()
        cursor = core.Cursor([])
        EH.wrap_replay_boundaries(engine, cursor, Recorder(io.StringIO()), seam=2)
        real = engine.simtraffic._t
        want = real.has_detailed("B738", "")
        real.liveries = EH._ReplayLiveries(
            {"source": "x", "airlines": [], "n": 3}, cursor)
        self.assertEqual(engine.simtraffic.has_detailed("B738", ""), want)
        self.assertEqual(engine.simtraffic.has_detailed("B738", "DAL"),
                         real.has_detailed("B738", "DAL"))

    def test_run_real_members_are_class_b_members_that_exist(self):
        engine, _ = fresh_engine()
        for attr, names in EH.RUN_REAL.items():
            queries = EH.BOUNDARIES[attr][0]
            for name in names:
                self.assertIn(name, queries)
                self.assertTrue(hasattr(getattr(engine, attr), name))


@need_engine
class TapsHI33(unittest.TestCase):
    """HI-33: ``record --tap-internal`` writes the answers of the members
    replay runs for real as ``tap`` items (ignored by replay and the golden);
    ``python -m wilcoatc.replay taps FILE`` replays and reports the first
    answer that differs from its tap."""

    @classmethod
    def setUpClass(cls):
        cls.plain, cls.db = scenario.record(None)
        cls.tapped, cls.db_t = scenario.record(None, tap_internal=True)

    def taps_of(self, rec):
        return [i for i in rec.items if i["kind"] == "tap"]

    def test_taps_are_off_by_default_and_recorded_on_request(self):
        self.assertEqual(self.taps_of(self.plain), [])
        self.assertNotIn("tap_internal", self.plain.header)
        taps = self.taps_of(self.tapped)
        self.assertTrue(self.tapped.header["tap_internal"])
        self.assertGreater(len(taps), 10)
        self.assertEqual({(t["o"], t["m"]) for t in taps},
                         {("online", "@enabled")})
        self.assertTrue(all(t["dir"] == "ctl" for t in taps))
        # One tap per call that seam 1 recorded as a feed.
        old, _ = scenario.record(None, seam=1)
        self.assertEqual(len(taps), feed_count(old, "online", "@enabled"))

    def test_taps_change_nothing_else(self):
        a = [i for i in self.tapped.items if i["kind"] != "tap"]
        self.assertEqual(N.normalise(self.tapped), N.normalise(self.plain))
        self.assertEqual(len(a), len(self.plain.items))
        # Replay ignores them: same outputs, same answers.
        run = replay_of(self.tapped, self.db_t)
        self.assertEqual(N.normalise(run), N.normalise(self.tapped))

    def test_the_tool_finds_nothing_in_a_faithful_recording(self):
        report = EH.replay_taps(self.tapped, self.db_t)
        self.assertTrue(report.ok, report.render())
        self.assertEqual(report.compared, len(self.taps_of(self.tapped)))
        self.assertIn("all equal", report.render())

    def test_a_corrupted_tap_is_the_first_difference(self):
        import copy
        rec = copy.deepcopy(self.tapped)
        taps = self.taps_of(rec)
        victim = taps[7]
        self.assertIs(victim["result"], False)
        victim["result"] = True
        later = taps[12]
        later["result"] = True
        report = EH.replay_taps(rec, self.db_t)
        self.assertFalse(report.ok)
        self.assertEqual(len(report.problems), 2)
        self.assertEqual(report.problems[0]["seq"], victim["seq"])
        text = report.render()
        self.assertIn(f"tap seq {victim['seq']}", text)
        self.assertIn("online.@enabled", text)
        self.assertIn("1 more difference", text)

    def test_a_tap_that_replay_never_asks_for_is_reported(self):
        import copy
        rec = copy.deepcopy(self.tapped)
        extra = dict(self.taps_of(rec)[-1])
        extra["seq"] = rec.items[-1]["seq"] + 1
        rec.items.append(extra)
        report = EH.replay_taps(rec, self.db_t)
        self.assertFalse(report.ok)
        self.assertIn("replay never asked for it", report.render())

    def test_ambient_taps_are_not_compared(self):
        import copy
        rec = copy.deepcopy(self.tapped)
        t = dict(self.taps_of(rec)[3])
        t.update(amb=True, result=True, seq=rec.items[-1]["seq"] + 1)
        rec.items.append(t)             # would differ, but nobody replays it
        report = EH.replay_taps(rec, self.db_t)
        self.assertTrue(report.ok, report.render())
        self.assertEqual(report.ambient, 1)

    def _run(self, path, *args):
        import subprocess
        env = dict(os.environ, PYTHONHASHSEED="0")
        return subprocess.run([sys.executable, "-m", "wilcoatc.replay", "taps",
                               str(path), *args], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=120)

    def _write(self, rec, path):
        from wilcoatc.replay.fileformat import Writer
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            w = Writer(fh, rec.header)
            for item in rec.items:
                w.write_item(item)
            w.close({"closed_by": "quit"})

    def test_the_command(self):
        import copy
        tmp = Path(tempfile.mkdtemp(prefix="wilcoatc-taps-"))
        good = tmp / "good.wreplay"
        self._write(self.tapped, good)
        r = self._run(good, "--navdb", self.db_t)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("all equal", r.stdout)
        bad_rec = copy.deepcopy(self.tapped)
        self.taps_of(bad_rec)[5]["result"] = True
        bad = tmp / "bad.wreplay"
        self._write(bad_rec, bad)
        r = self._run(bad, "--navdb", self.db_t)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FIRST DIFFERENCE", r.stdout)
        plain = tmp / "plain.wreplay"
        self._write(self.plain, plain)
        r = self._run(plain, "--navdb", self.db)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--tap-internal", r.stderr)

    def test_a_tapped_method_is_recorded_and_checked(self):
        # simtraffic.has_detailed is a method (online.enabled is a property).
        engine, _ = fresh_engine()
        out = io.StringIO()
        rec = Recorder(out)
        EH.H.rec = rec
        self.addCleanup(setattr, EH.H, "rec", None)
        self.addCleanup(EH.H.uninstall)
        EH.wrap_record_boundaries(engine, rec, tap_internal=True)
        want = engine.simtraffic.has_detailed("B738", "DAL")
        items = items_of(rec, out)
        self.assertEqual([(i["kind"], i["dir"], i["o"], i["m"], i["args"],
                           i["result"]) for i in items],
                         [("tap", "ctl", "simtraffic", "has_detailed",
                           ["B738", "DAL"], want)])
        from wilcoatc.replay import taps
        engine2, _ = fresh_engine()
        checker = taps.TapChecker(items)
        EH.wrap_replay_boundaries(engine2, core.Cursor([]),
                                  Recorder(io.StringIO()), tap=checker)
        self.assertEqual(engine2.simtraffic.has_detailed("B738", "DAL"), want)
        self.assertTrue(checker.finish().ok)
        # A different answer, and a different question, are told apart.
        items[0]["result"] = not want
        checker = taps.TapChecker(items)
        EH.wrap_replay_boundaries(engine2, core.Cursor([]),
                                  Recorder(io.StringIO()), tap=checker)
        engine2.simtraffic.has_detailed("B738", "DAL")
        self.assertIn("answered", checker.finish().problems[0]["text"])
        checker = taps.TapChecker(items)
        EH.wrap_replay_boundaries(engine2, core.Cursor([]),
                                  Recorder(io.StringIO()), tap=checker)
        engine2.simtraffic.has_detailed("A320", "DAL")
        self.assertIn("different question", checker.finish().problems[0]["text"])

    def test_a_recording_with_taps_validates_and_inspects(self):
        from wilcoatc.replay import cli
        tmp = Path(tempfile.mkdtemp(prefix="wilcoatc-taps-"))
        path = tmp / "t.wreplay"
        self._write(self.tapped, path)
        self.assertEqual(cli.main(["validate", str(path)]), 0)
        self.assertEqual(cli.main(["inspect", str(path)]), 0)


def prelude_state(d):
    d.state(latitude=40.004, longitude=-99.998, altitude_ft=1000.0,
            altitude_agl_ft=0.0, on_ground=True, com1_active=121.8,
            engines_running=False, type_code="B738", callsign="DAL123",
            battery_master=True, avionics_master=True, heading_true=90.0,
            heading_magnetic=90.0, parking_brake=True, source="simconnect")


if __name__ == "__main__":
    unittest.main()
