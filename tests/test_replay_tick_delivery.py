"""HI-37: the stand-in simulator's answers are delivered at the start of the
next tick, not inside the command that asked. Live, MSFS's reply reached the
program after the asking tick had gone on; answering inside the tick made
every invented aeroplane join the roster, and be flown, one tick early."""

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
    from wilcoatc import engine as _engine                    # noqa: F401
    from wilcoatc.integrations.aitraffic import SimTraffic
    from wilcoatc.replay import engine_hooks as EH
    from wilcoatc.replay.fakemsfs import FakeMSFS

need = unittest.skipUnless(HAVE, "engine dependencies missing")


def plane(callsign="DAL1"):
    return dict(callsign=callsign, type="B738", operator="DAL", lat=40.0,
                lon=-99.9, altitude_ft=5000.0, heading=90.0,
                ground_speed_kt=250.0, on_ground=False, level="light",
                phase="inbound", position="APP")


@need
class AnswersWaitForTheNextTick(unittest.TestCase):
    def setUp(self):
        self.msfs = FakeMSFS()
        self.addCleanup(self.msfs.release)
        self.t = SimTraffic(enabled=True)
        self.assertTrue(self.t.attach(self.msfs.session))
        self.addCleanup(self.t.detach)
        self.before = EH.H.msfs
        EH.H.msfs = self.msfs
        self.addCleanup(lambda: setattr(EH.H, "msfs", self.before))

    def test_the_command_does_not_deliver_its_own_answer(self):
        self.t.sync([plane()], 10.0)
        EH._real_run(self.msfs, "simtraffic", self.t).after("sync", None)
        self.assertFalse(self.t.has("DAL1"))

    def test_the_next_tick_delivers_it(self):
        self.t.sync([plane()], 10.0)
        EH._real_run(self.msfs, "simtraffic", self.t).after("sync", None)
        EH.deliver_replies()
        self.assertTrue(self.t.has("DAL1"))

    def test_without_a_stand_in_there_is_nothing_to_deliver(self):
        EH.H.msfs = None
        EH.deliver_replies()          # must not need one


if __name__ == "__main__":
    unittest.main()
