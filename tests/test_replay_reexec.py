"""HI-25: the PYTHONHASHSEED re-exec. POSIX keeps os.execve; Windows runs a
child process and the parent can never be left unstoppable. Everything is
tested with fakes (nothing is executed, ``sys.platform`` is patched): the
Windows branch is UNVERIFIED on a real Windows machine."""
import os
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wilcoatc.replay import cli


class FakeChild:
    """``waits`` is consumed by successive wait() calls: an int is the exit
    code, an exception is raised."""

    def __init__(self, waits):
        self.waits = list(waits)
        self.timeouts = []
        self.terminated = self.killed = False

    def wait(self, timeout=None):
        self.timeouts.append(timeout)
        item = self.waits.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


def expired():
    return subprocess.TimeoutExpired("x", 1)


class Err:
    def __init__(self):
        self.text = ""

    def write(self, s):
        self.text += s

    def flush(self):
        pass


class ReexecHI25(unittest.TestCase):
    def env(self, **kw):
        base = {k: v for k, v in os.environ.items() if k != "PYTHONHASHSEED"}
        base.update(kw)
        return mock.patch.dict(os.environ, base, clear=True)

    def test_posix_keeps_the_in_place_reexec_with_the_seed_pinned(self):
        with self.env(), mock.patch.object(cli.sys, "platform", "linux"), \
                mock.patch.object(cli.os, "execve") as ex, \
                mock.patch.object(cli.subprocess, "Popen") as popen:
            cli._reexec_if_needed(["record", "-o", "x"])
        ex.assert_called_once()
        _exe, cmd, env = ex.call_args[0]
        self.assertEqual(cmd[1:3], ["-m", "wilcoatc.replay"])
        self.assertEqual(cmd[3:], ["record", "-o", "x"])
        self.assertEqual(env["PYTHONHASHSEED"], "0")
        popen.assert_not_called()

    def test_windows_never_calls_execve_and_returns_the_childs_code(self):
        child = FakeChild([7])
        with self.env(), mock.patch.object(cli.sys, "platform", "win32"), \
                mock.patch.object(cli.os, "execve") as ex, \
                mock.patch.object(cli.subprocess, "Popen",
                                  return_value=child) as popen:
            code = cli._reexec_if_needed(["record", "-o", "x"])
        self.assertEqual(code, 7)
        ex.assert_not_called()
        self.assertEqual(popen.call_args[1]["env"]["PYTHONHASHSEED"], "0")
        self.assertEqual(popen.call_args[0][0][1:3], ["-m", "wilcoatc.replay"])

    def test_nothing_to_do_when_pinned_or_no_reexec(self):
        for argv, env in ((["record"], {"PYTHONHASHSEED": "0"}),
                          (["--no-reexec", "record"], {})):
            with self.env(**env), mock.patch.object(cli.os, "execve") as ex:
                self.assertIsNone(cli._reexec_if_needed(argv))
            ex.assert_not_called()

    def test_first_ctrl_c_waits_for_the_child_with_a_deadline(self):
        child = FakeChild([KeyboardInterrupt(), 0])
        err = Err()
        code = cli._run_child(["x"], {}, popen=lambda *a, **k: child,
                              grace=10.0, err=err)
        self.assertEqual(code, 0)
        self.assertIsNone(child.timeouts[0])             # no deadline yet
        self.assertIsNotNone(child.timeouts[1])          # deadline after Ctrl+C
        self.assertLessEqual(child.timeouts[1], 10.0)
        self.assertFalse(child.terminated)
        self.assertIn("Ctrl+C again to force", err.text)

    def test_second_ctrl_c_terminates_the_child(self):
        child = FakeChild([KeyboardInterrupt(), KeyboardInterrupt(), 0])
        err = Err()
        code = cli._run_child(["x"], {}, popen=lambda *a, **k: child, err=err)
        self.assertEqual(code, 130)
        self.assertTrue(child.terminated)
        self.assertFalse(child.killed)
        self.assertIn("terminated", err.text)

    def test_a_hung_child_is_terminated_after_the_grace_period(self):
        child = FakeChild([KeyboardInterrupt(), expired(), 0])
        code = cli._run_child(["x"], {}, popen=lambda *a, **k: child,
                              err=Err())
        self.assertEqual(code, 130)
        self.assertTrue(child.terminated)

    def test_a_child_that_ignores_terminate_is_killed(self):
        child = FakeChild([KeyboardInterrupt(), expired(), expired(), 0])
        code = cli._run_child(["x"], {}, popen=lambda *a, **k: child,
                              err=Err())
        self.assertEqual(code, 130)
        self.assertTrue(child.terminated and child.killed)

    def test_main_returns_the_childs_code_on_windows(self):
        with self.env(), mock.patch.object(cli.sys, "platform", "win32"), \
                mock.patch.object(cli, "_run_child", return_value=3) as rc, \
                mock.patch.dict(sys.modules, {"wilcoatc.replay.engine_hooks":
                                              mock.MagicMock()}):
            self.assertEqual(cli.main(["record", "-o", "x"]), 3)
        rc.assert_called_once()


if __name__ == "__main__":
    unittest.main()
