"""HI-35: seam version 3. WilcoATC's own simulator-side classes run for real in
replay, against the happy-path MSFS mock (wilcoatc/replay/fakemsfs.py); their
answers are no longer recorded, their commands still are (as `cmd` outputs).

The "live simulator" of the recordings here is the same mock, standing in for
MSFS. NOT proven: anything about real SimConnect or a real MSFS recording.
"""
import io
import os
import sys
import unittest
from collections import Counter
from dataclasses import replace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from wilcoatc import engine as E
    from wilcoatc.replay import engine_hooks as EH, scenario
    from wilcoatc.replay import normalise as N
    from wilcoatc.replay.fakemsfs import FakeMSFS, USER_OBJECT_ID
    from wilcoatc.sim.state import AircraftState

need = unittest.skipUnless(HAVE, "engine dependencies missing")

STATE = dict(latitude=40.004, longitude=-99.998, altitude_ft=1000.0,
             altitude_agl_ft=0.0, on_ground=True, com1_active=121.8,
             engines_running=False, type_code="B738", callsign="DAL123",
             battery_master=True, avionics_master=True, heading_true=90.0,
             heading_magnetic=90.0, parking_brake=True)


def record_flow(seam, ticks=40):
    """The synthetic flight with traffic on, in the simulator, a fixed
    ``traffic.seed``, and a stand-in live simulator (the mock). Returns
    (recording, nav db, the mock the recording was made against)."""
    msfs = FakeMSFS()
    if seam < 3:
        # Replay below seam 3 hands ``attach`` a bare ``object()``; make the
        # stand-in print the same so that command compares equal.
        msfs.label("<object object>")
    shared = AircraftState(connected=True, source="simconnect", **STATE)

    class SimConnectSource:        # the name is what the header keys on
        def __init__(self, *a, **k):
            self._sim = None

        @property
        def connected(self):
            return True

        def connect(self):
            self._sim = msfs.session
            return True

        def close(self):
            return None

        def read(self):
            import time
            shared.timestamp = time.monotonic()
            return replace(shared)

        def set_com(self, *a, **k):
            return True

        swap_com = set_squawk = set_com

        def pushback(self, *a, **k):
            return False

    cfg = scenario.scenario_config()
    cfg.sim.enabled = True
    cfg.ptt.mode = "none"
    cfg.traffic.enabled = True
    cfg.traffic.seed = 7            # the invented traffic is the same each time

    def loop(self):                 # no real-time thread in a test
        return None
    loop.__qualname__ = "Engine._situation_loop"

    def prepare(engine):
        EH._wrap_source_class(SimConnectSource)

    def flow(d):
        d.e.start(connect_sim=True)
        d.tick(4)
        d.tune(121.8)
        for _ in range(ticks):
            d.tick(5, every=10.0)

    saved = E.SimConnectSource, E.Engine._situation_loop
    E.SimConnectSource, E.Engine._situation_loop = SimConnectSource, loop
    try:
        rec, db = scenario.record(None, script_fn=flow, prepare=prepare,
                                  config=cfg, msfs=msfs, seam=seam)
    finally:
        E.SimConnectSource, E.Engine._situation_loop = saved
    return rec, db, msfs


def replayer(rec, db):
    return EH.Replayer(rec, EH.prepare_data_dir(db))


def feeds(rec, o=None, m=None):
    return sum(1 for i in rec.items if i["kind"] == "feed"
               and (o is None or i.get("o") == o)
               and (m is None or i.get("m") == m))


@need
class SeamHI35(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        saved = E.Engine._situation_loop
        cls.addClassCleanup(setattr, E.Engine, "_situation_loop", saved)
        cls.s3, cls.db3, cls.m3 = record_flow(3)
        cls.s2, cls.db2, cls.m2 = record_flow(2)
        cls.s1, cls.db1, cls.m1 = record_flow(1)
        for m in (cls.m1, cls.m2, cls.m3):
            cls.addClassCleanup(m.release)

    def test_new_recordings_say_seam_3(self):
        self.assertEqual(EH.SEAM, 3)
        self.assertEqual([r.header["seam"] for r in (self.s1, self.s2, self.s3)],
                         [1, 2, 3])

    def test_the_traffic_really_was_created_in_the_recording(self):
        # (without this the rest would prove nothing)
        self.assertGreater(self.m3.counts["AICreateNonATCAircraft"], 0)
        syncs = [i for i in self.s3.items
                 if i["kind"] == "cmd" and i["o"] == "simtraffic"
                 and i["m"] == "sync"]
        self.assertTrue(any(i["args"][0] for i in syncs))

    def test_a_seam_3_recording_replays_twice_identically_and_equals_itself(self):
        a, b = replayer(self.s3, self.db3), replayer(self.s3, self.db3)
        run_a, run_b = a.run(), b.run()
        self.assertEqual(N.normalise(run_a), N.normalise(run_b))
        self.assertEqual(N.normalise(run_a), N.normalise(self.s3))
        self.assertGreater(len(N.normalise(run_a)), 100)

    def test_replay_runs_the_classes_for_real_against_the_mock(self):
        rp = replayer(self.s3, self.db3)
        rp.run()
        self.assertEqual(rp.msfs.unsupported, [])
        self.assertEqual(rp.msfs.unhandled, [])
        # The same aircraft were asked for: the real SimTraffic ran.
        self.assertEqual(rp.msfs.counts["AICreateNonATCAircraft"],
                         self.m3.counts["AICreateNonATCAircraft"])
        self.assertEqual(rp.msfs.counts["AIRemoveObject"],
                         self.m3.counts["AIRemoveObject"])
        self.assertEqual(rp.msfs.alive(), self.m3.alive())
        # ... and the pilot's own object id is the mock's (stage 1's gap).
        self.assertEqual(rp.engine.simwatch.user_object_id, USER_OBJECT_ID)
        self.assertTrue(rp.engine.simtraffic.available)
        self.assertEqual(rp.engine.simtraffic.count, len(self.m3.alive()))

    def test_moved_members_are_not_recorded_but_their_commands_are(self):
        moved = [(o, m) for o, names in EH.RUN_REAL_3.items() for m in names]
        for o, m in moved:
            self.assertEqual(feeds(self.s3, o, m), 0, (o, m))
            self.assertEqual(feeds(self.s3, o, "@" + m), 0, (o, m))
        cmds = Counter((i["o"], i["m"]) for i in self.s3.items
                       if i["kind"] == "cmd")
        for o in ("simtraffic", "simvehicles", "simdoors", "simsystems"):
            self.assertGreater(cmds[(o, "sync")], 100, o)
        for o in EH.RUN_REAL_3:
            self.assertGreater(cmds[(o, "attach")], 0, o)
        # What stays recorded, on purpose.
        self.assertGreater(feeds(self.s3, "simvehicles", "title_for"), 0)
        self.assertGreater(feeds(self.s3, "simwatch", "poll"), 0)

    def test_the_feed_volume_drops(self):
        n1, n2, n3 = (feeds(r) for r in (self.s1, self.s2, self.s3))
        self.assertLess(n3, n2)
        self.assertLess(n2, n1)
        total = lambda r: len(r.items)               # noqa: E731
        print(f"\n[HI-35 volume] feeds seam1={n1} seam2={n2} seam3={n3}; "
              f"items {total(self.s1)} / {total(self.s2)} / {total(self.s3)}")
        # Nothing else changed: the outputs of the three are one stream
        # (the creates happen at the same ticks on the same seed).
        def outputs(rec):                  # (the session's printed name differs)
            return [l for l in N.normalise(rec) if '"m":"attach"' not in l]
        self.assertEqual(outputs(self.s2), outputs(self.s3))

    def test_seam_2_and_seam_1_recordings_replay_as_before(self):
        for rec, db in ((self.s2, self.db2), (self.s1, self.db1)):
            rp = replayer(rec, db)
            run = rp.run()
            self.assertEqual(N.normalise(run), N.normalise(rec))
            self.assertIsNone(rp.msfs)      # no mock below seam 3

    def test_boundaries_for_each_seam(self):
        b1, b2, b3 = (EH.boundaries_for(s) for s in (1, 2, 3))
        self.assertIn("has", b1["simtraffic"][0])
        self.assertIn("has", b2["simtraffic"][0])
        self.assertNotIn("has", b3["simtraffic"][0])
        self.assertIn("livery_matches", b3["simtraffic"][0])
        self.assertIn("title_for", b3["simvehicles"][0])
        # The data answers are untouched at every seam.
        for attr in ("facilities", "simground", "simapproaches", "simrunways",
                     "gsx", "weather_provider", "announcements"):
            self.assertEqual(b1[attr], b3[attr], attr)
        self.assertEqual(b3["simground"], EH.BOUNDARIES["simground"])
        self.assertEqual(b3["facilities"], EH.BOUNDARIES["facilities"])
        self.assertEqual(b3["gsx"], EH.BOUNDARIES["gsx"])

    def test_every_moved_member_exists_and_is_a_listed_query(self):
        for attr, names in EH.RUN_REAL_3.items():
            queries = EH.BOUNDARIES[attr][0]
            for name in names:
                self.assertIn(name, queries, (attr, name))
        for attr, names in EH.REAL_COMMANDS.items():
            self.assertEqual(names, EH.BOUNDARIES[attr][1])


@need
class ValidateHI36(unittest.TestCase):
    def run_validate(self, rec):
        import contextlib
        import tempfile
        from wilcoatc.replay import cli
        from wilcoatc.replay.fileformat import dumps
        path = os.path.join(tempfile.mkdtemp(prefix="wilcoatc-val-"), "r.wreplay")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(dumps(rec.header) + "\n")
            for item in rec.items:
                fh.write(dumps(item) + "\n")
            fh.write(dumps(rec.footer) + "\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["validate", path])
        return out.getvalue()

    def test_validate_names_the_seam_and_the_assumption(self):
        rec, _, msfs = record_flow(3, ticks=3)
        self.addCleanup(msfs.release)
        said = self.run_validate(rec)
        self.assertIn("seam: 3", said)
        self.assertIn("replays the simulator-object classes against a "
                      "happy-path MSFS mock (instant success); real latency "
                      "and refusals are not reproduced", said)

    def test_validate_of_older_seams_says_nothing_about_the_mock(self):
        rec, _, msfs = record_flow(2, ticks=3)
        self.addCleanup(msfs.release)
        said = self.run_validate(rec)
        self.assertIn("seam: 2", said)
        self.assertNotIn("MSFS mock", said)


if __name__ == "__main__":
    unittest.main()
