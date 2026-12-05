"""HI-29: every way to stop a recording ends in a footer that says how.

The POSIX paths (SIGTERM, SIGINT, the stop file) are exercised on a real
recording subprocess. The Windows console events and SIGBREAK cannot be
exercised here: they are written behind ``sys.platform`` checks and are
UNVERIFIED on a real Windows machine."""
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wilcoatc.replay import cli, fileformat, shutdown
from wilcoatc.replay.fileformat import FormatError, finalize_file, read_file

CHILD = os.path.join(ROOT, "tests", "_shutdown_child.py")


def _slurp(path, mode="r"):
    with open(path, mode, **({"encoding": "utf-8"} if "b" not in mode else {})) as fh:
        return fh.read()


def _spit(path, data, mode="w"):
    with open(path, mode, **({"encoding": "utf-8"} if "b" not in mode else {})) as fh:
        fh.write(data)
POSIX = os.name == "posix"


def run_child(out, mode, how=None, *, wait_s=60):
    """Start the child, wait for 'ready', stop it as ``how`` says, return
    (exit code, stdout)."""
    env = dict(os.environ, PYTHONHASHSEED="0")
    p = subprocess.Popen([sys.executable, CHILD, out, mode], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True)
    line = p.stdout.readline()
    assert line.strip() == "ready", (line, p.stderr.read())
    if how == "sigterm":
        p.send_signal(signal.SIGTERM)
    elif how == "sigint":
        p.send_signal(signal.SIGINT)
    elif how == "stop_file":
        cli.main(["stop", out])
    try:
        out_text, err = p.communicate(timeout=wait_s)
    except subprocess.TimeoutExpired:
        p.kill()
        raise
    return p.returncode, out_text, err


@unittest.skipUnless(POSIX, "POSIX signals")
class StopPathsHI29(unittest.TestCase):
    def check(self, how, expect):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.wreplay")
            code, stdout, err = run_child(out, "forever", how)
            rec = read_file(out)
            self.assertTrue(rec.complete, err)
            self.assertEqual(rec.footer.get("closed_by"), expect)
            self.assertEqual(code, 130)
            self.assertFalse(os.path.exists(out + ".stop"))

    def test_sigterm(self):
        self.check("sigterm", "sigterm")

    def test_sigint(self):
        self.check("sigint", "sigint")

    def test_stop_file(self):
        self.check("stop_file", "stop_file")

    def test_a_normal_end_is_quit(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.wreplay")
            code, _o, err = run_child(out, "quit")
            self.assertEqual(code, 0, err)
            self.assertEqual(read_file(out).footer.get("closed_by"), "quit")

    def test_gzip_recording_is_closed_too(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.wreplay.gz")
            code, _o, err = run_child(out, "forever", "sigterm")
            rec = read_file(out)
            self.assertTrue(rec.complete, err)
            self.assertEqual(rec.footer["closed_by"], "sigterm")


class StateAndWatchdogHI29(unittest.TestCase):
    def setUp(self):
        shutdown.state.reset()
        self.addCleanup(shutdown.state.reset)

    def test_the_first_reason_wins(self):
        self.assertTrue(shutdown.state.note("sigterm"))
        self.assertFalse(shutdown.state.note("sigint"))
        self.assertEqual(shutdown.state.reason, "sigterm")

    def install(self, out, **kw):
        calls = {"closed": [], "exit": [], "interrupt": 0}
        closed = threading.Event()

        def close(why):
            calls["closed"].append(why)
            closed.set()

        def interrupt():
            calls["interrupt"] += 1

        h = shutdown.install(out, close=close, is_closed=closed.is_set,
                             exit_fn=calls["exit"].append,
                             interrupt=interrupt, install_signals=False,
                             poll=0.02, **kw)
        self.addCleanup(h.uninstall)
        return h, calls, closed

    def test_stop_file_requests_a_stop_once_and_is_removed(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.wreplay")
            h, calls, closed = self.install(out, grace=30)
            cli.main(["stop", out])
            for _ in range(100):
                if calls["interrupt"]:
                    break
                time.sleep(0.02)
            self.assertEqual(calls["interrupt"], 1)
            self.assertEqual(h.reason, "stop_file")
            self.assertFalse(os.path.exists(out + ".stop"))

    def test_a_stale_stop_file_does_not_stop_a_new_recording(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.wreplay")
            _spit(out + ".stop", "")
            h, calls, closed = self.install(out, grace=30)
            time.sleep(0.2)
            self.assertEqual(calls["interrupt"], 0)
            self.assertFalse(os.path.exists(out + ".stop"))

    def test_the_watchdog_closes_and_exits_when_the_main_thread_does_not(self):
        with tempfile.TemporaryDirectory() as d:
            h, calls, closed = self.install(os.path.join(d, "r"), grace=0.1)
            h.request_stop("console_close")
            for _ in range(100):
                if calls["exit"]:
                    break
                time.sleep(0.02)
            self.assertEqual(calls["closed"], ["console_close"])
            self.assertEqual(calls["exit"], [0])

    def test_the_watchdog_stays_quiet_when_the_recording_closed_in_time(self):
        with tempfile.TemporaryDirectory() as d:
            h, calls, closed = self.install(os.path.join(d, "r"), grace=0.2)
            h.request_stop("stop_file")
            closed.set()
            time.sleep(0.5)
            self.assertEqual(calls["exit"], [])
            self.assertEqual(calls["closed"], [])

    @unittest.skipUnless(POSIX, "POSIX signals")
    def test_signals_raise_keyboard_interrupt_with_the_reason_and_are_restored(self):
        with tempfile.TemporaryDirectory() as d:
            before = {s: signal.getsignal(s)
                      for s in (signal.SIGINT, signal.SIGTERM)}
            h = shutdown.install(os.path.join(d, "r"), close=lambda w: None,
                                 is_closed=lambda: True, grace=30)
            try:
                with self.assertRaises(KeyboardInterrupt):
                    signal.raise_signal(signal.SIGTERM)
                self.assertEqual(h.reason, "sigterm")
                with self.assertRaises(KeyboardInterrupt):
                    signal.raise_signal(signal.SIGINT)    # same stop path
                self.assertEqual(h.reason, "sigterm")     # first reason wins
            finally:
                h.uninstall()
            for s, old in before.items():
                self.assertEqual(signal.getsignal(s), old)

    @unittest.skipUnless(POSIX, "POSIX signals")
    def test_signals_are_ignored_only_while_the_footer_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            h = shutdown.install(os.path.join(d, "r"), close=lambda w: None,
                                 is_closed=lambda: True, grace=30)
            try:
                shutdown.state.closing = True
                signal.raise_signal(signal.SIGINT)        # does not raise
            finally:
                h.uninstall()


class ValidateAndFinalizeHI29(unittest.TestCase):
    def recorded(self, d, name="r.wreplay"):
        from wilcoatc.replay import scenario
        out = os.path.join(d, name)
        scenario.record(out)
        return out

    def run_cli(self, *argv):
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(list(argv))
        return code, buf.getvalue()

    def test_validate_says_how_the_recording_was_closed(self):
        with tempfile.TemporaryDirectory() as d:
            out = self.recorded(d)
            code, text = self.run_cli("--no-reexec", "validate", out)
            self.assertEqual(code, 0)
            self.assertIn("closed by: quit", text)

    def test_a_footer_without_closed_by_is_flagged_not_trusted(self):
        with tempfile.TemporaryDirectory() as d:
            out = self.recorded(d)
            lines = _slurp(out).splitlines(True)
            import json
            foot = json.loads(lines[-1])
            foot.pop("closed_by")
            lines[-1] = fileformat.dumps(foot) + "\n"
            old = os.path.join(d, "old.wreplay")
            _spit(old, "".join(lines))
            code, text = self.run_cli("--no-reexec", "validate", old)
            self.assertEqual(code, 0)                  # structurally complete
            self.assertIn("footer not written by the recorder", text)

    def test_finalize_closes_a_truncated_file_into_a_new_one(self):
        with tempfile.TemporaryDirectory() as d:
            out = self.recorded(d)
            lines = _slurp(out).splitlines(True)
            cut = os.path.join(d, "cut.wreplay")
            _spit(cut, "".join(lines[:-1]))
            self.assertFalse(read_file(cut).complete)
            before = _slurp(cut, "rb")
            code, text = self.run_cli("--no-reexec", "finalize", cut)
            self.assertEqual(code, 0)
            dst = os.path.join(d, "cut.finalized.wreplay")
            rec = read_file(dst)
            self.assertTrue(rec.complete)
            self.assertEqual(rec.footer["closed_by"], "finalize")
            self.assertEqual(len(rec.items), len(read_file(cut).items))
            self.assertEqual(_slurp(cut, "rb"), before)   # untouched

    def test_finalize_a_truncated_gzip(self):
        import gzip
        with tempfile.TemporaryDirectory() as d:
            plain = self.recorded(d)
            gz = os.path.join(d, "r.wreplay.gz")
            data = _slurp(plain, "rb")
            with gzip.open(gz, "wb") as f:
                f.write(data)
            raw = _slurp(gz, "rb")
            cut = os.path.join(d, "cut.wreplay.gz")
            _spit(cut, raw[: len(raw) // 2], "wb")
            dst, n = finalize_file(cut)
            self.assertTrue(dst.endswith("cut.finalized.wreplay.gz"))
            self.assertTrue(read_file(dst).complete)
            self.assertGreater(n, 0)

    def test_finalize_refuses_a_file_that_already_has_a_footer(self):
        with tempfile.TemporaryDirectory() as d:
            out = self.recorded(d)
            with self.assertRaises(FormatError):
                finalize_file(out)

    def test_stop_command_creates_the_stop_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.wreplay")
            code, text = self.run_cli("--no-reexec", "stop", out)
            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(out + ".stop"))


if __name__ == "__main__":
    unittest.main()
