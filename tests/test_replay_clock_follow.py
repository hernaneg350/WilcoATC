"""HI-37: inside a unit the replay clock follows the inbound items the engine
consumes, so a read of the clock after a slow call returns the time the live
run had, not the frozen start of the unit."""

import io
import unittest

from wilcoatc.replay import clock as C, core, fileformat as F
from wilcoatc.replay.recorder import Recorder


def _recording(slow_calls):
    """One tick whose inbound items come back at the given offsets (s)."""
    buf = io.StringIO()
    now = [1000.0]
    r = Recorder(buf, {"id": "hi37"}, mono=lambda: now[0],
                 wall=lambda: 1.7e9 + now[0])
    with r.unit("tick"):
        for offset in slow_calls:
            now[0] = 1000.0 + offset
            r.emit("in", "state", alt=offset)
        now[0] = 1000.0 + slow_calls[-1] + 0.5
    now[0] = 1000.0 + slow_calls[-1] + 1.0
    with r.unit("tick"):
        r.emit("in", "state", alt=-1.0)
    r.close()
    return F.read_lines(buf.getvalue().splitlines(True))


def _replay(rec):
    clock = C.VirtualClock(1.7e9, 1000.0, 0)
    seen = []

    def tick(item, cur):
        seen.append(("start", clock.offset))
        while not cur.done() and cur.peek()["kind"] == "state":
            cur.answer("state")
            seen.append(("after", clock.offset))

    core.run(rec, {"tick": tick}, clock=clock)
    return seen


class ClockFollowsItems(unittest.TestCase):
    def test_clock_moves_to_each_consumed_item(self):
        seen = _replay(_recording([0.5, 16.0]))
        self.assertEqual(seen[0], ("start", 0.0))
        self.assertEqual(seen[1], ("after", 0.5))
        self.assertEqual(seen[2], ("after", 16.0))

    def test_next_unit_starts_at_its_own_recorded_time(self):
        seen = _replay(_recording([0.5, 16.0]))
        starts = [v for k, v in seen if k == "start"]
        self.assertEqual(starts, [0.0, 17.0])

    def test_never_goes_back(self):
        clock = C.VirtualClock(1.7e9, 1000.0, 0)
        clock.advance_to(5.0)
        clock.advance_to(3.0)
        self.assertEqual(clock.offset, 5.0)

    def test_observer_is_called_by_take_and_answer(self):
        rec = _recording([1.0, 2.0])
        cur = core.Cursor(rec.items)
        seen = []
        cur.observer = lambda item: seen.append(item["kind"])
        cur.take()                       # the unit_begin
        cur.answer("state")
        self.assertEqual(seen, ["unit_begin", "state"])

    def test_no_clock_no_observer(self):
        cur = core.Cursor(_recording([1.0]).items)
        self.assertIsNone(cur.observer)
        cur.take()                       # must not need one


if __name__ == "__main__":
    unittest.main()
