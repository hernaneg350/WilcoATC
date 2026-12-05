"""Tests for the harness hardening (docs/HARNESS_ISSUES.md HI-xx).

Each class names the issue it proves. They drive the unchanged engine
headlessly like tests/test_replay_engine.py and need the same dependencies.
"""
import io
import os
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
