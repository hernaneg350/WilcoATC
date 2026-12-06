"""HI-39: every item says which tick it belongs to and how many milliseconds
into it it was recorded, besides the timestamps (``t``, ``tw``)."""

import io
import unittest

from wilcoatc.replay import core, fileformat as F, normalise as N
from wilcoatc.replay.recorder import Recorder


def _record(fine=None):
    buf = io.StringIO()
    now = [100.0]
    fine_now = [0.0]
    kw = {"fine": (lambda: fine_now[0])} if fine else {}
    r = Recorder(buf, {"id": "hi39"}, mono=lambda: now[0],
                 wall=lambda: 1.7e9 + now[0], **kw)
    r.emit("in", "state", alt=0.0)                     # before the first tick
    for k in range(3):
        now[0] += 1.0; fine_now[0] += 1.0
        with r.unit("tick"):
            now[0] += 0.25; fine_now[0] += 0.2504
            r.emit("in", "state", alt=float(k))
        with r.unit("pilot"):
            now[0] += 0.5; fine_now[0] += 0.5
            r.emit("in", "pilot_text", text="x")
    r.close()
    return F.read_lines(buf.getvalue().splitlines(True))


class TickIds(unittest.TestCase):
    def test_items_carry_the_tick_and_the_offset(self):
        rec = _record()
        first = rec.items[0]
        self.assertEqual((first["tk"], first["tm"]), (0, 0.0))
        begins = [i for i in rec.items
                  if i["kind"] == "unit_begin" and i["name"] == "tick"]
        self.assertEqual([i["tk"] for i in begins], [1, 2, 3])
        self.assertTrue(all(i["tm"] == 0.0 for i in begins))
        states = [i for i in rec.items if i["kind"] == "state" and i["tk"]]
        self.assertEqual([i["tm"] for i in states], [250.0] * 3)
        # a non-tick unit after a tick keeps counting from that tick's start
        pilot = [i for i in rec.items if i["kind"] == "pilot_text"]
        self.assertEqual([(i["tk"], i["tm"]) for i in pilot],
                         [(1, 750.0), (2, 750.0), (3, 750.0)])

    def test_a_finer_clock_is_used_for_the_offset_when_given(self):
        rec = _record(fine=True)
        self.assertEqual(rec.header["time_model"]["tm_clock"], "fine")
        states = [i for i in rec.items if i["kind"] == "state" and i["tk"]]
        self.assertEqual([i["tm"] for i in states], [250.4] * 3)

    def test_footer_and_header_say_it(self):
        rec = _record()
        self.assertEqual(rec.footer["ticks"], 3)
        self.assertEqual(rec.header["time_model"]["tm_clock"], "mono")

    def test_goldens_ignore_it(self):
        a = N.normalise(_record())
        self.assertFalse(any('"tk"' in line or '"tm"' in line for line in a))

    def test_a_divergence_names_the_tick(self):
        rec = _record()
        cur = core.Cursor(rec.items)
        with self.assertRaises(core.Divergence) as ctx:
            cur.take()                   # unit_begin of tick 1, 'state' wanted
            cur.answer("pilot_text")
        self.assertIn("tick 1", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
