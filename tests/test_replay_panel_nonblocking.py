"""HI-38: the in-game panel lost its connection in a recorded run. The panel
polls ``snapshot()`` from its asyncio event loop, which calls ``weather_for``
and ``atis_for``; each is a recorded unit and a unit waits for the unit lock,
which a tick holds for as long as it runs (20 s and more in a real flight).
The event loop was frozen for that long. On the loop thread these two calls
now return the last result instead of waiting, and record nothing."""

import asyncio
import os
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wilcoatc.replay.recorder import Recorder, UnitBusy

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from wilcoatc.replay import engine_hooks as EH, scenario

need = unittest.skipUnless(HAVE, "engine dependencies missing")


class NoWait(unittest.TestCase):
    def test_a_busy_unit_raises_instead_of_waiting(self):
        import io
        rec = Recorder(io.StringIO(), serialize=True)
        held, release = threading.Event(), threading.Event()

        def holder():
            with rec.unit("tick"):
                held.set()
                release.wait(5)

        t = threading.Thread(target=holder)
        t.start()
        self.assertTrue(held.wait(2))
        started = time.monotonic()
        with self.assertRaises(UnitBusy):
            with rec.unit("weather_for", _nowait=True):
                pass
        self.assertLess(time.monotonic() - started, 1.0)
        release.set()
        t.join()
        with rec.unit("weather_for", _nowait=True) as uid:     # free now
            self.assertIsNotNone(uid)

    def test_without_the_lock_nothing_ever_waits(self):
        import io
        rec = Recorder(io.StringIO(), serialize=False)
        with rec.unit("tick"):
            with rec.unit("x", _nowait=True):
                pass


@need
class PanelPollOnTheEventLoop(unittest.TestCase):
    def test_the_loop_is_not_frozen_by_a_long_tick(self):
        seen = {}

        def script(d):
            e = d.e
            rec = EH.H.rec
            first = e.atis_for("KTST")                 # a normal call: cached
            held, release = threading.Event(), threading.Event()

            def tick_holds_the_lock():
                with rec.unit("tick"):
                    held.set()
                    release.wait(10)

            holder = threading.Thread(target=tick_holds_the_lock)
            holder.start()
            self.assertTrue(held.wait(2))

            def panel():
                async def poll():
                    began = time.monotonic()
                    seen["result"] = e.atis_for("KTST")
                    seen["seconds"] = time.monotonic() - began
                asyncio.run(poll())

            thread = threading.Thread(target=panel)
            thread.start()
            thread.join(3)
            seen["finished"] = not thread.is_alive()
            seen["same"] = seen.get("result") is first

            def worker():                              # not an event loop
                began = time.monotonic()
                e.atis_for("KTST")
                seen["worker_seconds"] = time.monotonic() - began
            w = threading.Thread(target=worker)
            w.start()
            time.sleep(0.5)
            seen["worker_waiting"] = w.is_alive()      # still waits, as before
            release.set()
            holder.join()
            w.join(5)

        recording, _ = scenario.record(None, script_fn=script)
        self.assertTrue(seen["finished"], "the event-loop call is still blocked")
        self.assertLess(seen["seconds"], 1.0)
        self.assertTrue(seen["same"], "it did not return the last result")
        self.assertTrue(seen["worker_waiting"],
                        "a thread that is not an event loop must still wait")
        names = [i.get("name") for i in recording.items
                 if i.get("kind") == "unit_begin"]
        # the first call and the worker's call are units; the loop's is not
        self.assertEqual(names.count("atis_for"), 2)


if __name__ == "__main__":
    unittest.main()
