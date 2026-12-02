"""Tests of the engine-dependent half of the record/replay harness.

They drive the UNCHANGED engine headlessly (fake audio, fake source, a
synthetic nav database built by the real builder). They need the engine's own
dependencies (numpy, PyYAML, ruamel.yaml, requests, rich, scipy) and are
skipped without them. Run:

    python -m unittest discover -s tests -t . -v

The stored golden (tests/golden/ktst_ifr_departure.golden) is what today's
engine says in the synthetic flight. It locks behaviour in; it does not say
the behaviour is right.
"""
import copy
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
GOLDEN = os.path.join(ROOT, "tests", "golden", "ktst_ifr_departure.golden")

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE_ENGINE_DEPS = True
except ImportError:
    HAVE_ENGINE_DEPS = False

if HAVE_ENGINE_DEPS:
    from wilcoatc.replay import clock as C, core, engine_hooks as EH
    from wilcoatc.replay import fixture, scenario
    from wilcoatc.replay import normalise as N
    from wilcoatc.replay.fileformat import Recording
    from wilcoatc.replay.recorder import Recorder

need_engine = unittest.skipUnless(HAVE_ENGINE_DEPS, "engine dependencies missing")


def replay(recording, db):
    dest = EH.prepare_data_dir(db)
    return EH.Replayer(recording, dest).run()


@need_engine
class Synthetic(unittest.TestCase):
    """One synthetic recording, made once, shared (read-only) by the tests."""

    @classmethod
    def setUpClass(cls):
        cls.rec, cls.db = scenario.record(None)
        cls.lines = N.normalise(cls.rec)

    # -- the recording -------------------------------------------------

    def test_recording_is_valid_and_complete(self):
        self.assertTrue(self.rec.complete)
        self.assertEqual([i["seq"] for i in self.rec.items],
                         list(range(len(self.rec.items))))

    def test_header_has_what_replay_needs(self):
        h = self.rec.header
        for key in ("config", "navdb", "seed", "hash", "language", "python",
                    "source_kind", "llm", "wall_start", "mono_start",
                    "utc_offset_s"):
            self.assertIn(key, h)
        self.assertEqual(h["seed"], scenario.SEED)
        self.assertEqual(len(h["navdb"]["sha256"]), 64)

    def test_api_key_is_redacted_in_the_header_snapshot(self):
        cfg = scenario.scenario_config()
        cfg.ai.api_key = "sk-secret-123"
        snap = EH.config_snapshot(cfg)
        self.assertNotIn("sk-secret-123", repr(snap))
        self.assertEqual(snap["ai"]["api_key"], "<redacted>")
        self.assertNotIn("sk-secret", repr(self.rec.header))

    def test_covers_the_driver_kinds_it_claims_to(self):
        names = {i["name"] for i in self.rec.items if i["kind"] == "unit_begin"}
        for want in ("tick", "handle_text", "handle_transmission",
                     "set_radio", "swap_radio", "begin_session", "play_atis",
                     "refresh_state", "worker:WilcoATC-taxi-KTST",
                     "worker:WilcoATC-approaches-KDST"):
            self.assertIn(want, names)

    def test_outbound_kinds_present(self):
        kinds = {i["kind"] for i in self.rec.items if i["dir"] == "out"}
        self.assertTrue({"tx", "ui", "radio_log", "sim_write", "cmd"} <= kinds)

    def test_state_frames_are_delta_encoded(self):
        frames = [i for i in self.rec.items if i["kind"] == "state"]
        self.assertTrue(frames[0]["full"])
        self.assertGreater(len(frames[0]["f"]), 50)
        self.assertTrue(all(not f["full"] for f in frames[1:]))
        self.assertLess(sum(len(f["f"]) for f in frames[1:]) / len(frames),
                        10)

    def test_no_nested_effects_recorded_inside_a_boundary_call(self):
        # gsx.start_pushback calls source.pushback internally; only the
        # boundary command is an item (replay would not re-run the inside).
        cmds = [i for i in self.rec.items
                if i["kind"] == "cmd" and i["m"] == "start_pushback"]
        pushes = [i for i in self.rec.items
                  if i["kind"] == "sim_write" and i["call"] == "pushback"]
        self.assertEqual(len(cmds), 1)
        self.assertEqual(pushes, [])

    # -- replay ---------------------------------------------------------

    def test_replay_reproduces_the_outbound_stream(self):
        run = replay(self.rec, self.db)
        self.assertEqual(N.normalise(run), self.lines)
        self.assertGreater(len(self.lines), 50)

    def test_replay_does_not_depend_on_the_real_clock(self):
        import time
        real_time, real_mono = time.time, time.monotonic
        time.time = lambda: real_time() + 9e6
        time.monotonic = lambda: real_mono() + 9e6
        try:
            run = replay(self.rec, self.db)
        finally:
            time.time, time.monotonic = real_time, real_mono
        self.assertEqual(N.normalise(run), self.lines)

    def test_replay_twice_is_identical_including_times(self):
        a = N.normalise(replay(self.rec, self.db), keep_time=True)
        b = N.normalise(replay(self.rec, self.db), keep_time=True)
        self.assertEqual(a, b)

    def test_replay_times_follow_the_recording(self):
        run = replay(self.rec, self.db)
        rec_t = [i["t"] for i in self.rec.items if i["kind"] == "tx"]
        run_t = [i["t"] for i in run.items if i["kind"] == "tx"]
        self.assertEqual(run_t, rec_t)

    def test_changed_pilot_input_changes_the_output(self):
        edited = copy.deepcopy(self.rec)
        calls = [i for i in edited.items if i["kind"] == "pilot_text"]
        calls[1]["text"] = "Test Clearance, Delta one two three, say again"
        run = replay(edited, self.db)
        self.assertNotEqual(N.normalise(run), self.lines)

    def test_missing_answer_is_a_divergence_even_if_the_engine_swallows_it(self):
        broken = copy.deepcopy(self.rec)
        i = next(n for n, it in enumerate(broken.items)
                 if it["kind"] == "state" and n > 40)
        del broken.items[i]
        with self.assertRaises(core.Divergence):
            replay(broken, self.db)

    def test_hooks_leave_nothing_behind(self):
        from wilcoatc import engine as E
        import threading as th
        self.assertIs(E.threading, th)
        self.assertNotIn("replay", E.Engine.speak.__module__)
        self.assertIsNone(EH.H.rec)
        self.assertEqual(EH.H.undo, [])

    # -- the stored golden ----------------------------------------------

    def test_matches_the_stored_golden(self):
        self.assertTrue(os.path.exists(GOLDEN), "run the approve command")
        golden = N.read_golden(GOLDEN)[1]
        self.assertEqual(N.diff_lines(golden, self.lines), [],
                         N.unified(golden, self.lines))

    def test_golden_is_the_controller_actually_talking(self):
        said = [i["text"] for i in self.rec.items if i["kind"] == "tx"]
        self.assertGreaterEqual(len(said), 10)
        self.assertTrue(any("cleared for takeoff" in t for t in said))
        self.assertTrue(any("push and start approved" in t for t in said))


@need_engine
class Variants(unittest.TestCase):
    def test_two_records_have_identical_outbound(self):
        a, _ = scenario.record(None)
        b, _ = scenario.record(None)
        self.assertEqual(N.normalise(a), N.normalise(b))

    def test_no_serialize_records_and_flags_overlaps_instead_of_locking(self):
        # The workers run concurrently with the ticks here, so some items are
        # flagged "overlap". Strict replay of such a file is not promised
        # (docs/REPLAY_FORMAT.md): this mode is for diagnosing, not goldens.
        rec, _ = scenario.record(None, serialize=False)
        self.assertFalse(rec.header["serialize"])
        self.assertTrue(rec.complete)
        self.assertEqual(sorted(i["seq"] for i in rec.items),
                         list(range(len(rec.items))))

    def test_fixture_database_opens_and_has_the_fields(self):
        from wilcoatc.navdata.db import NavDB
        with tempfile.TemporaryDirectory() as tmp:
            db = fixture.build_navdb(Path(tmp))
            nav = NavDB(db)
            self.assertEqual(nav.airport("KTST").name, "Test Field")
            self.assertIsNotNone(nav.station_for("KTST", "TWR"))
            self.assertIsNotNone(nav.station_for("KDST", "APP"))

    def test_importing_the_engine_loads_no_heavy_audio_libraries(self):
        code = ("import sys, wilcoatc.engine; "
                "bad=[m for m in ('torch','faster_whisper','sounddevice',"
                "'pynput','kokoro') if m in sys.modules]; "
                "sys.exit(1 if bad else 0)")
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                           capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-500:])


@need_engine
class Seams(unittest.TestCase):
    """The pieces, on their own, with tiny fakes."""

    def setUp(self):
        self.out = io.StringIO()
        self.rec = Recorder(self.out)
        EH.H.rec, EH.H.mode = self.rec, "record"

    def tearDown(self):
        EH.H.rec, EH.H.mode = None, ""
        EH.H.uninstall()

    def items(self):
        self.rec.close()
        from wilcoatc.replay.fileformat import read_lines
        return read_lines(self.out.getvalue().splitlines(True)).items

    def test_record_thread_wraps_body_in_a_unit_and_skips_loops(self):
        Thread = EH.make_record_thread()
        ran = []
        t = Thread(target=lambda: ran.append(1), name="WilcoATC-x")
        t.start(); t.join()
        class Engine:
            def _situation_loop(self):
                ran.append(2)
        Engine._situation_loop.__qualname__ = "Engine._situation_loop"
        t2 = Thread(target=Engine()._situation_loop)
        t2.start(); t2.join()
        names = [i["name"] for i in self.items() if i["kind"] == "unit_begin"]
        self.assertEqual(ran, [1, 2])
        self.assertEqual(names, ["worker:WilcoATC-x"])

    def test_replay_thread_defers_until_its_unit_arrives(self):
        from wilcoatc.replay.core import Cursor
        EH.H.workers = []
        ran = []
        w = EH.ReplayThread(target=lambda: ran.append("a"), name="W-1")
        w.start()
        self.assertEqual(ran, [])
        self.assertTrue(w.is_alive())
        EH.run_worker({"name": "worker:W-1"}, Cursor([]))
        self.assertEqual(ran, ["a"])
        self.assertFalse(w.is_alive())
        with self.assertRaises(core.Divergence):
            EH.run_worker({"name": "worker:W-1"}, Cursor([]))

    def test_source_seam_records_deltas_writes_and_ignores_self_calls(self):
        from wilcoatc.sim import source as S

        class Fake(S.ManualSource):
            def read_now(self, attribute):
                self.read()                 # nested: must not be an item
                return 7

        EH._wrap_source_class(Fake)
        src = Fake()
        src.update(com1_active=121.9)
        src.read(); src.read()
        src.update(com1_active=118.3)
        src.read()
        self.assertEqual(src.read_now("x"), 7)
        self.assertTrue(src.set_com(121.8, radio=1))
        items = self.items()
        states = [i for i in items if i["kind"] == "state"]
        self.assertEqual(len(states), 3)
        self.assertTrue(states[0]["full"])
        self.assertEqual(list(states[2]["f"]), ["com1_active"])
        self.assertEqual(states[1]["f"], {})
        self.assertEqual([i["kind"] for i in items if i["kind"] == "simvar"],
                         ["simvar"])
        w = [i for i in items if i["kind"] == "sim_write"]
        self.assertEqual((w[0]["call"], w[0]["ret"]), ("set_com", True))

    def test_fake_source_serves_frames_and_matches_hasattr_update(self):
        cur = core.Cursor([
            {"seq": 0, "dir": "in", "kind": "state", "t": 0, "tw": 0,
             "full": True, "ts": 1.5, "f": {"latitude": 1.0, "connected": True}},
            {"seq": 1, "dir": "in", "kind": "state", "t": 0, "tw": 0,
             "full": False, "ts": 2.5, "f": {"latitude": 2.0}}])
        out = Recorder(io.StringIO())
        src = EH.FakeSource(cur, out, {"mono_start": 100.0,
                                       "source_kind": "manual"})
        a, b = src.read(), src.read()
        self.assertEqual((a.latitude, b.latitude), (1.0, 2.0))
        self.assertEqual((a.timestamp, b.timestamp), (101.5, 102.5))
        self.assertTrue(hasattr(src, "update"))
        sim = EH.FakeSource(core.Cursor([]), out, {"source_kind": "simconnect"})
        self.assertFalse(hasattr(sim, "update"))

    def test_random_proxy_seeds_unseeded_instances_from_the_base(self):
        a = EH._RandomProxy(5).Random()
        b = EH._RandomProxy(5).Random()
        c = EH._RandomProxy(6).Random()
        self.assertEqual(a.random(), b.random())
        self.assertNotEqual(a.random(), c.random())
        self.assertEqual(EH._RandomProxy(5).Random(3).random(),
                         EH._RandomProxy(9).Random(3).random())


@need_engine
class Launcher(unittest.TestCase):
    """``record -o FILE -- <app args>`` with the app's CLI main stood in for
    (the real one needs audio and a simulator)."""

    def test_record_launcher_wires_hooks_around_cli_main_and_undoes_them(self):
        from wilcoatc import cli, engine as E
        from wilcoatc.replay.fileformat import read_file
        original = (E.Engine.speak, E.Engine.__init__, cli.main)
        seen = {}

        def fake_main(argv):
            seen["argv"] = list(argv)
            with tempfile.TemporaryDirectory() as tmp:
                db = fixture.build_navdb(Path(tmp))
                from wilcoatc.navdata.db import NavDB
                eng = EH.build_headless_engine(scenario.scenario_config(),
                                               NavDB(db))
                eng.refresh_state()
                eng.begin_session()
                eng.stop()
            return 0

        cli.main = fake_main
        try:
            with tempfile.TemporaryDirectory() as out_dir:
                out = os.path.join(out_dir, "x.wreplay")
                code = EH.main("record", ["-o", out, "--", "fly", "--fast"])
                rec = read_file(out)
        finally:
            cli.main = original[2]
        self.assertEqual(code, 0)
        self.assertEqual(seen["argv"], ["fly", "--fast"])
        self.assertTrue(rec.complete)
        names = [i["name"] for i in rec.items if i["kind"] == "unit_begin"]
        self.assertEqual(names, ["refresh_state", "begin_session"])
        self.assertIs(E.Engine.speak, original[0])
        self.assertIs(E.Engine.__init__, original[1])
        self.assertIsNone(EH.H.rec)

    def test_launcher_says_when_nothing_was_recorded(self):
        from wilcoatc import cli
        real = cli.main
        cli.main = lambda argv: 0
        try:
            with tempfile.TemporaryDirectory() as d:
                err = io.StringIO()
                old, sys.stderr = sys.stderr, err
                try:
                    code = EH.main("record", ["-o", os.path.join(d, "n"), "--", "x"])
                finally:
                    sys.stderr = old
        finally:
            cli.main = real
        self.assertEqual(code, 0)
        self.assertIn("nothing recorded", err.getvalue())


@need_engine
class Cli(unittest.TestCase):
    """The commands as a user runs them, in subprocesses."""

    def run_cli(self, *args, env=None):
        e = dict(os.environ, PYTHONPATH=ROOT)
        e.update(env or {})
        return subprocess.run([sys.executable, "-m", "wilcoatc.replay", *args],
                              cwd=ROOT, capture_output=True, text=True, env=e)

    def test_synth_then_replay_against_golden_and_hash_reexec(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec, nav = os.path.join(tmp, "s.wreplay"), os.path.join(tmp, "n.sqlite")
            r = self.run_cli("synth", "-o", rec, "--navdb-out", nav,
                             env={"PYTHONHASHSEED": "7"})
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            # without --no-reexec the CLI restarts itself with PYTHONHASHSEED=0
            r = self.run_cli("replay", rec, "--navdb", nav, "--golden", GOLDEN,
                             env={"PYTHONHASHSEED": "random"})
            self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
            self.assertIn("identical", r.stdout)
            r = self.run_cli("validate", rec)
            self.assertEqual(r.returncode, 0)

    def test_replay_against_a_different_golden_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec, nav = os.path.join(tmp, "s.wreplay"), os.path.join(tmp, "n.sqlite")
            self.run_cli("synth", "-o", rec, "--navdb-out", nav)
            lines = N.read_golden(GOLDEN)[1]
            other = os.path.join(tmp, "other.golden")
            N.write_golden(other, lines[:-1] + [lines[-1].replace("a", "b", 1)])
            r = self.run_cli("replay", rec, "--navdb", nav, "--golden", other)
            self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
