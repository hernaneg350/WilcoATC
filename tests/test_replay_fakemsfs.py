"""HI-34: the happy-path MSFS mock (wilcoatc/replay/fakemsfs.py) against each
simulator-side class directly, WITHOUT the harness: no recording, no engine.

The mock is a fake of the SimConnect wrapper layer the classes already use
(``hSimConnect``, ``dll.*``, the message hook). Nothing here needs MSFS or the
``SimConnect`` package. What is NOT proven: that the real library behaves the
way the classes' code (and so the mock) assumes.
"""
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from wilcoatc.integrations.aitraffic import SimTraffic
    from wilcoatc.integrations.doors import DoorTable, SimDoors
    from wilcoatc.integrations.groundvehicles import POSE_VARS, SimVehicles
    from wilcoatc.integrations.servicepoints import SimServicePoints
    from wilcoatc.integrations.simaircraft import SimAircraft
    from wilcoatc.integrations.systems import SimSystems
    from wilcoatc.atc.systems import Systems
    from wilcoatc.atc import handling
    from wilcoatc.replay import fakemsfs
    from wilcoatc.replay.fakemsfs import (FakeMSFS, FakeMSFSUnsupported,
                                          USER_OBJECT_ID)

need = unittest.skipUnless(HAVE, "engine dependencies missing")


def plane(callsign="DAL1", **over):
    base = dict(callsign=callsign, type="B738", operator="DAL", lat=40.0,
                lon=-100.0, altitude_ft=1000.0, heading=90.0,
                ground_speed_kt=0, on_ground=True)
    base.update(over)
    return base


class Base(unittest.TestCase):
    def setUp(self):
        self.msfs = FakeMSFS(keep_log=True)
        self.addCleanup(self.msfs.release)
        self.now = 10.0
        # The classes read the clock when a message arrives (a frame); under
        # the harness that is the virtual clock, here it is ``self.now``.
        clock = types.SimpleNamespace(
            monotonic=lambda: self.now, perf_counter=lambda: self.now,
            time=lambda: 1e9 + self.now)
        for name in ("aitraffic", "simaircraft", "groundvehicles", "doors",
                     "systems", "servicepoints", "motion"):
            patcher = mock.patch(f"wilcoatc.integrations.{name}.time", clock)
            patcher.start()
            self.addCleanup(patcher.stop)

    def pump(self, step=0.0):
        self.now += step
        return self.msfs.pump(self.now)

    def tearDown(self):
        self.assertEqual(self.msfs.unsupported, [])


@need
class TrafficOnTheMock(Base):
    def setUp(self):
        super().setUp()
        self.t = SimTraffic(enabled=True, settle_s=3.0)
        self.assertTrue(self.t.attach(self.msfs.session))
        self.addCleanup(self.t.detach)

    def test_attach_is_accepted_and_smooth_drawing_is_ready(self):
        self.assertTrue(self.t.available)
        self.assertTrue(self.t._smooth_ready)
        self.assertTrue(self.t.drawing)
        self.assertEqual(self.msfs.counts["SubscribeToSystemEvent"], 1)

    def test_a_create_request_is_answered_at_once_with_a_fresh_id(self):
        self.t.sync([plane("DAL1"), plane("UAL2", lon=-100.1)], self.now)
        # The request is out; the answer is a message, delivered by the pump.
        self.assertFalse(self.t.has("DAL1"))
        self.pump()
        self.assertTrue(self.t.has("DAL1") and self.t.has("UAL2"))
        self.assertEqual((self.t.object_id("DAL1"), self.t.object_id("UAL2")),
                         (100, 101))
        self.assertEqual(self.t.count, 2)
        self.assertEqual(self.t.title_of("DAL1"),
                         "Asobo PassiveAircraft B737-800")
        self.assertEqual(self.t.level_of("DAL1"), "")
        self.assertEqual(self.t.target_level("DAL1"), "")
        self.assertFalse(self.t.failed("DAL1"))
        self.assertFalse(self.t.swapping("DAL1"))
        self.assertFalse(self.t.refused)
        self.assertEqual(self.t.objects_of("DAL1"), [100])
        self.assertEqual(self.msfs.unhandled, [])

    def test_ids_are_deterministic_across_two_mocks(self):
        other = FakeMSFS()
        self.addCleanup(other.release)
        again = SimTraffic(enabled=True)
        again.attach(other.session)
        again.sync([plane("DAL1")], 10.0)
        other.pump(10.0)
        self.t.sync([plane("DAL1")], 10.0)
        self.pump()
        self.assertEqual(again.object_id("DAL1"), self.t.object_id("DAL1"))
        again.detach()

    def test_the_created_aircraft_stands_where_it_was_asked_for(self):
        self.t.sync([plane(lat=41.5, lon=-99.25, heading=270.0)], self.now)
        self.pump()
        obj = self.msfs.object_by_callsign("DAL1")
        self.assertEqual(obj.object_id, self.t.object_id("DAL1"))
        self.assertEqual(obj.vars["PLANE LATITUDE"], 41.5)
        self.assertEqual(obj.vars["PLANE LONGITUDE"], -99.25)
        self.assertEqual(obj.vars["PLANE HEADING DEGREES TRUE"], 270.0)
        # It is frozen at once (the class asks for three freeze events).
        self.assertEqual(len(obj.frozen), 3)

    def test_a_move_is_written_and_read_back(self):
        self.t.sync([plane()], self.now)
        self.pump()
        moved = plane(lat=40.25, lon=-100.5, altitude_ft=3000.0,
                      on_ground=False, ground_speed_kt=150.0)
        self.now += 1.0
        self.t.sync([moved], self.now)
        self.pump()                                 # a frame draws it
        obj = self.msfs.object_by_callsign("DAL1")
        self.assertAlmostEqual(obj.vars["PLANE LATITUDE"], 40.25, delta=0.05)
        self.assertAlmostEqual(obj.vars["PLANE LONGITUDE"], -100.5, delta=0.05)
        self.assertGreater(obj.vars["PLANE ALTITUDE"], 3000.0)
        self.assertGreater(obj.vars["AIRSPEED TRUE"], 0.0)
        # ... and the one-per-second read-back returns what was written.
        self.pump(1.0)
        lat, lon, altitude = self.t.read_position("DAL1")
        # (the read-back is delivered before this pump's frame writes again)
        self.assertAlmostEqual(lat, obj.vars["PLANE LATITUDE"], delta=0.01)
        self.assertAlmostEqual(lon, obj.vars["PLANE LONGITUDE"], delta=0.01)
        self.assertGreater(altitude, 3000.0)

    def test_the_old_style_move_without_frames(self):
        t = SimTraffic(enabled=True, smooth=False)
        other = FakeMSFS()
        self.addCleanup(other.release)
        t.attach(other.session)
        t.sync([plane(on_ground=False, altitude_ft=2000.0)], 1.0)
        other.pump(1.0)
        t.sync([plane(lat=40.5, on_ground=False, altitude_ft=2500.0)], 2.0)
        self.assertEqual(other.var(100, "PLANE LATITUDE"), 40.5)
        self.assertEqual(other.var(100, "PLANE ALTITUDE"), 2500.0)
        t.detach()

    def test_an_aircraft_that_is_no_longer_wanted_is_removed(self):
        gone = []
        self.t.on_removed = lambda object_id, what: gone.append((object_id, what))
        self.t.sync([plane()], self.now)
        self.pump()
        self.t.sync([], self.now + 1)
        self.assertFalse(self.t.has("DAL1"))
        self.assertEqual(self.msfs.alive(), [])
        self.assertEqual(gone, [(100, "DAL1")])
        self.assertEqual(self.t.count, 0)

    def test_the_level_swap_creates_the_new_object_then_removes_the_old(self):
        swapped = []
        self.t.on_swapped = lambda *a: swapped.append(a)
        self.t.lod_models = {"B738": {"detailed": "Detailed 738",
                                      "light": "Light 738"}}
        self.t.sync([plane(level="light")], self.now)
        self.pump()
        self.assertEqual((self.t.title_of("DAL1"), self.t.level_of("DAL1")),
                         ("Light 738", "light"))
        self.now += 1.0
        self.t.sync([plane(level="detailed")], self.now)
        self.assertTrue(self.t.swapping("DAL1"))
        self.assertEqual(self.t.target_level("DAL1"), "detailed")
        self.pump()                    # the new object is named
        self.assertEqual(self.t.objects_of("DAL1"), [100, 101])
        self.assertTrue(self.t.swapping("DAL1"))
        self.now += 1.0
        self.t.sync([plane(level="detailed")], self.now)    # settles from here
        self.assertEqual(self.msfs.alive(), [100, 101])
        self.now += 4.0                                     # settle_s is 3
        self.t.sync([plane(level="detailed")], self.now)
        self.assertFalse(self.t.swapping("DAL1"))
        self.assertEqual(self.t.object_id("DAL1"), 101)
        self.assertEqual(self.t.level_of("DAL1"), "detailed")
        self.assertEqual(self.t.title_of("DAL1"), "Detailed 738")
        self.assertEqual(self.msfs.alive(), [101])
        self.assertEqual(swapped, [("DAL1", 100, 101, "Detailed 738")])

    def test_detach_takes_everything_out(self):
        self.t.sync([plane("A1"), plane("A2")], self.now)
        self.pump()
        self.t.detach()
        self.assertEqual(self.msfs.alive(), [])
        self.assertEqual(self.msfs.session.my_dispatch_proc_rd.__name__,
                         self.msfs.session.my_dispatch_proc.__name__)


@need
class SimWatchOnTheMock(Base):
    def test_the_pilots_own_object_id_is_the_fixed_value(self):
        watch = SimAircraft(enabled=True)
        self.assertTrue(watch.attach(self.msfs.session))
        self.assertIsNone(watch.user_object_id)
        self.assertTrue(watch.request())
        self.pump()
        self.assertEqual(watch.user_object_id, USER_OBJECT_ID)
        self.assertEqual(watch.poll(self.now), [])      # the pilot is no traffic
        self.assertEqual(watch.count, 0)
        watch.detach()

    def test_the_by_type_definition_is_accepted(self):
        watch = SimAircraft(enabled=True)
        self.assertTrue(watch.attach(self.msfs.session))
        self.assertTrue(watch.available)
        watch.detach()


@need
class VehiclesOnTheMock(Base):
    def setUp(self):
        super().setUp()
        self.v = SimVehicles(enabled=True, limit=8, discover=False)
        self.assertTrue(self.v.attach(self.msfs.session))
        self.addCleanup(self.v.detach)

    def stairs(self, **over):
        pose = {name.decode(): 1.5 for name, _ in POSE_VARS[handling.STAIRS]}
        base = dict(id="v1", kind=handling.STAIRS, lat=40.0, lon=-100.0,
                    heading=45.0, altitude_ft=1000.0, moving=False,
                    pose=pose)
        base.update(over)
        return base

    def test_a_vehicle_is_created_posed_and_its_pose_reads_back(self):
        self.assertTrue(self.v.available and self.v.smooth)
        self.v.sync([self.stairs()], self.now)
        self.assertFalse(self.v.has("v1"))
        self.pump()
        self.assertTrue(self.v.has("v1"))
        self.assertEqual(self.v.count, 1)
        object_id = self.msfs.alive()[0]
        # Posed once the id is known (next sync), read back as written.
        self.now += 1.0
        self.v.sync([self.stairs()], self.now)
        self.assertEqual(
            self.msfs.var(object_id, "BOARDINGRAMP ELEVATION TARGET"), 1.5)
        self.assertFalse(self.v.raised("v1", self.now))
        self.pump()
        self.assertTrue(self.v.raised("v1", self.now))
        self.assertFalse(self.v.refused)

    def test_a_vehicle_that_goes_is_removed(self):
        self.v.sync([self.stairs()], self.now)
        self.pump()
        self.v.sync([], self.now + 1.0)
        self.assertFalse(self.v.has("v1"))
        self.assertEqual(self.msfs.alive(), [])


@need
class DoorsOnTheMock(Base):
    def setUp(self):
        super().setUp()
        table = DoorTable({"Testplane": {"match": ["TESTPLANE"],
                                         "doors": {"pax_l1": 0,
                                                   "cargo_fwd": 1}}})
        self.d = SimDoors(enabled=True, table=table)
        self.assertTrue(self.d.attach(self.msfs.session))
        self.addCleanup(self.d.detach)
        self.t = SimTraffic(enabled=True)
        self.t.attach(self.msfs.session)
        self.t.sync([plane()], self.now)
        self.pump()
        self.id = self.t.object_id("DAL1")

    def tearDown(self):
        self.t.detach()
        super().tearDown()

    def step(self, wanted, seconds=1.0):
        self.now += seconds
        self.d.sync(wanted, self.now)
        self.pump()

    def test_doors_open_and_shut_by_the_toggle_event_and_read_back(self):
        want = {self.id: ("Testplane A1", "DAL1", {"pax_l1"})}
        self.step(want)                 # registered, asked
        self.step(want)                 # read shut: toggled open
        self.assertEqual(self.msfs.var(self.id, "INTERACTIVE POINT OPEN:0"), 1.0)
        self.assertEqual(self.msfs.var(self.id, "INTERACTIVE POINT OPEN:1"), 0.0)
        self.step(want, 4.0)            # read again: open
        self.assertTrue(self.d.open_now(self.id))
        self.assertFalse(self.d.can_push(self.id))
        self.assertEqual(self.d.phase(self.id), "turnaround")
        # Nothing wanted open any more: it is toggled shut and read shut.
        none = {self.id: ("Testplane A1", "DAL1", set())}
        self.step(none, 16.0)
        self.step(none, 1.0)
        self.step(none, 4.0)
        self.assertEqual(self.msfs.var(self.id, "INTERACTIVE POINT OPEN:0"), 0.0)
        self.assertTrue(self.d.can_push(self.id))
        self.assertFalse(self.d.open_now(self.id))
        self.assertEqual(self.d.phase(self.id), "ready_for_push")
        self.assertTrue(self.d.available)

    def test_the_pilot_is_never_touched(self):
        watch = SimAircraft(enabled=True)
        watch.attach(self.msfs.session)
        watch.request()
        self.pump()
        self.d.user_object_id = watch.user_object_id
        self.assertTrue(self.d.is_the_pilot(USER_OBJECT_ID))
        self.assertFalse(self.d.is_the_pilot(self.id))
        self.assertFalse(self.d.register(USER_OBJECT_ID, "Testplane", "me"))
        watch.detach()


@need
class SystemsOnTheMock(Base):
    def test_engines_and_lights_are_sent_and_read_back(self):
        t = SimTraffic(enabled=True)
        t.attach(self.msfs.session)
        t.sync([plane()], self.now)
        self.pump()
        oid = t.object_id("DAL1")
        s = SimSystems(enabled=True)
        self.assertTrue(s.attach(self.msfs.session))
        goal = Systems(engines=True, nav=True, beacon=True)
        wanted = {oid: ("DAL1", goal)}
        s.sync(wanted, self.now)        # asked and sent
        self.pump()                     # the read-back arrives
        self.assertEqual(self.msfs.var(oid, "LIGHT NAV"), 1.0)
        self.assertEqual(self.msfs.var(oid, "LIGHT BEACON"), 1.0)
        self.assertEqual(self.msfs.var(oid, "LIGHT TAXI"), 0.0)
        self.assertEqual(self.msfs.var(oid, "GENERAL ENG COMBUSTION:1"), 1.0)
        self.now += 6.0
        s.sync(wanted, self.now)
        self.pump()
        self.assertEqual(s.plan(oid).reading, goal)
        self.assertTrue(s.available)
        self.assertFalse(s.is_the_pilot(oid))
        s.detach()
        t.detach()


@need
class ServicePointsOnTheMock(Base):
    def test_one_reading_per_model_and_the_mock_has_no_points(self):
        t = SimTraffic(enabled=True)
        t.attach(self.msfs.session)
        t.sync([plane()], self.now)
        self.pump()
        oid = t.object_id("DAL1")
        sp = SimServicePoints(enabled=True)
        self.assertTrue(sp.attach(self.msfs.session))
        self.assertTrue(sp.available)
        self.assertIsNone(sp.points("T"))
        sp.ask(oid, "T", self.now)
        self.pump()
        self.assertEqual(sp.points("T"), [])     # the mock reports no doors
        self.assertIsNone(sp.standing("T"))
        sp.detach()
        t.detach()


@need
class UnsupportedFailsLoudly(Base):
    def test_a_call_the_classes_do_not_make_raises_and_is_listed(self):
        with self.assertRaises(FakeMSFSUnsupported):
            self.msfs.session.dll.SimConnect_Open
        with self.assertRaises(FakeMSFSUnsupported):
            self.msfs.session.dll.ClearDataDefinition(0, 1)
        self.assertEqual(self.msfs.unsupported,
                         ["SimConnect_Open", "ClearDataDefinition"])
        self.msfs.unsupported.clear()

    def test_a_2020_library_has_no_livery_call(self):
        self.assertIsNone(getattr(self.msfs.session.dll,
                                  "AICreateNonATCAircraft_EX1", None))
        self.assertIsNone(getattr(self.msfs.session.dll, "SimConnect", None))
        self.assertEqual(self.msfs.unsupported, [])

    def test_an_unknown_period_is_refused(self):
        with self.assertRaises(FakeMSFSUnsupported):
            self.msfs.session.dll.RequestDataOnSimObject(
                None, 1, 2, 3, 2, 0, 0, 0, 0)
        self.msfs.unsupported.clear()

    def test_a_refusal_can_be_added_by_overriding_result(self):
        class Refuses(FakeMSFS):
            def result(self, name, *args):
                return 1 if name == "AICreateNonATCAircraft" else 0

        refusing = Refuses()
        self.addCleanup(refusing.release)
        t = SimTraffic(enabled=True)
        t.attach(refusing.session)
        t.sync([plane()], 1.0)
        refusing.pump(1.0)
        self.assertFalse(t.has("DAL1"))
        self.assertEqual(refusing.alive(), [])
        t.detach()


if __name__ == "__main__":
    unittest.main()
