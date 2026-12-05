"""HI-26 (header source fields vs the late SimConnect attach) and HI-27
(user_files only lists real overrides, line endings normalised)."""
import io
import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE_ENGINE_DEPS = True
except ImportError:
    HAVE_ENGINE_DEPS = False

if HAVE_ENGINE_DEPS:
    from wilcoatc.replay import core, engine_hooks as EH, scenario
    from wilcoatc.replay import fileformat as F
    from wilcoatc.replay.recorder import Recorder

need_engine = unittest.skipUnless(HAVE_ENGINE_DEPS, "engine dependencies missing")


class ManualSource:            # same class name the engine's own source has
    pass


class SimConnectSource:        # make_header keys on the class name
    def __init__(self):
        self._sim = object()


@need_engine
class SourceFieldsHI26(unittest.TestCase):
    """Engine.__init__ holds a ManualSource (engine.py:535); the header is
    written at the end of __init__; Engine.start/attach_simulator swaps in
    SimConnect later (engine.py:1277-1284). A fake mimics that order."""

    def setUp(self):
        self.engine = types.SimpleNamespace(
            config=scenario.scenario_config(), navdb=None,
            source=ManualSource(), languages=[], understanding=None)

    def record_with_late_attach(self, out):
        head = EH.make_header(self.engine, seed=1, serialize=True)
        rec = Recorder(out, head)
        rec.emit("in", "state", src="manual", full=True, ts=0.0, f={})
        self.engine.source = SimConnectSource()            # the late attach
        rec.emit("in", "state", src="simconnect", full=False, ts=1.0, f={})
        rec.footer_extra.update(EH.final_source_fields(self.engine))
        rec.close()
        return head

    def test_header_describes_the_initial_source_footer_the_final_one(self):
        out = io.StringIO()
        head = self.record_with_late_attach(out)
        # initial source: what replay builds its first FakeSource from
        self.assertEqual((head["source_kind"], head["sim_attached"]),
                         ("manual", False))
        rec = F.read_lines(out.getvalue().splitlines(True))
        self.assertTrue(rec.complete)
        self.assertEqual(rec.footer["source_kind_final"], "simconnect")
        self.assertTrue(rec.footer["sim_attached_final"])
        eff = F.effective_source(rec)
        self.assertEqual((eff["kind"], eff["sim_attached"], eff["from"]),
                         ("simconnect", True, "footer"))

    def test_a_killed_recording_falls_back_to_the_state_items(self):
        out = io.StringIO()
        self.record_with_late_attach(out)
        lines = out.getvalue().splitlines(True)[:-1]        # no footer
        rec = F.read_lines(lines)
        self.assertFalse(rec.complete)
        eff = F.effective_source(rec)
        self.assertEqual((eff["kind"], eff["sim_attached"], eff["from"]),
                         ("simconnect", True, "state items"))

    def test_replay_still_builds_its_first_source_from_the_header(self):
        # the header's initial fields are untouched: manual -> FakeSource
        # with an `update`, exactly as before.
        src = EH.FakeSource(core.Cursor([]), None,
                            {"source_kind": "manual", "sim_attached": False})
        self.assertTrue(hasattr(src, "update"))

    def test_a_run_that_never_attached_says_manual(self):
        self.assertEqual(EH.final_source_fields(self.engine),
                         {"source_kind_final": "manual",
                          "sim_attached_final": False})


if __name__ == "__main__":
    unittest.main()
