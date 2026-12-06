"""HI-40: a recording says when the simulator's replies reached the program
(kind ``msfs_reply``), as evidence only: replay neither delivers nor waits for
it, and goldens do not contain it."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from wilcoatc import engine as E
    from wilcoatc.replay import core, normalise as N
    from tests.test_replay_seam3 import record_flow, replayer

need = unittest.skipUnless(HAVE, "engine dependencies missing")


@need
class ReplyEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        saved = E.Engine._situation_loop
        cls.addClassCleanup(setattr, E.Engine, "_situation_loop", saved)
        cls.rec, cls.db, cls.msfs = record_flow(3)
        cls.addClassCleanup(cls.msfs.release)
        cls.replies = [i for i in cls.rec.items if i["kind"] == "msfs_reply"]

    def test_the_assigned_ids_are_in_the_recording(self):
        assigned = [i for i in self.replies if i["what"] == "assigned"]
        created = self.msfs.counts["AICreateNonATCAircraft"]
        self.assertGreater(created, 0)
        self.assertEqual(len(assigned), created)       # one reply per request
        ids = [i["object"] for i in assigned]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertTrue(all(i >= 100 for i in ids))    # the mock's counter
        for item in assigned:
            self.assertIn("tk", item)
            self.assertIn("tm", item)

    def test_a_request_is_asked_in_one_tick_and_answered_in_a_later_one(self):
        syncs = [i for i in self.rec.items if i["kind"] == "cmd"
                 and i["o"] == "simtraffic" and i["m"] == "sync"
                 and i["args"][0]]
        asked = syncs[0]["tk"]
        answered = min(i["tk"] for i in self.replies if i["what"] == "assigned")
        self.assertGreater(answered, asked)       # HI-37, now visible in the file

    def test_replay_ignores_it_and_goldens_do_not_hold_it(self):
        self.assertTrue(core.EVIDENCE_KINDS >= {"msfs_reply", "raw_in"})
        cursor = core.Cursor(self.rec.items)
        self.assertFalse(any(i["kind"] == "msfs_reply" for i in cursor.inbound))
        run = replayer(self.rec, self.db).run()
        self.assertEqual(N.normalise(run), N.normalise(self.rec))
        self.assertFalse(any("msfs_reply" in line for line in N.normalise(self.rec)))


if __name__ == "__main__":
    unittest.main()
