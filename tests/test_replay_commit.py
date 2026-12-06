"""HI-42: a recording says which commit it was made on, a replay says which
commit it ran on."""

import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout

from wilcoatc.replay import cli, commitinfo, fileformat as F
from wilcoatc.replay.recorder import Recorder

HAVE_GIT = shutil.which("git") is not None


class FromGit(unittest.TestCase):
    @unittest.skipUnless(HAVE_GIT, "git not installed")
    def test_this_checkout(self):
        info = commitinfo.from_git()
        want = subprocess.run(["git", "rev-parse", "HEAD"], cwd=commitinfo.ROOT,
                              capture_output=True, text=True).stdout.strip()
        self.assertEqual(info["commit"], want)
        self.assertEqual(info["short"], want[:7])
        self.assertIn(info["dirty"], (True, False))

    def test_a_folder_that_is_not_a_checkout_says_why(self):
        with tempfile.TemporaryDirectory() as d:
            info = commitinfo.from_git(d)
        self.assertIsNone(info["commit"])
        self.assertTrue(info["reason"])

    def test_no_git_program_is_reported_not_raised(self):
        old = commitinfo._git
        commitinfo._git = lambda *a, **k: (None, "FileNotFoundError")
        try:
            info = commitinfo.from_git()
        finally:
            commitinfo._git = old
        self.assertEqual(info["reason"], "FileNotFoundError")


class PinnedInTheConfig(unittest.TestCase):
    def _read(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.yaml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            return commitinfo.pinned_in_config(path)

    def test_plain_quoted_and_commented(self):
        self.assertEqual(self._read("commit: 92cc1e4\nai: {}\n"), "92cc1e4")
        self.assertEqual(self._read("commit: '92cc1e4'  # the harness\n"), "92cc1e4")
        self.assertEqual(self._read('ai: {}\ncommit: "92cc1e4"\n'), "92cc1e4")

    def test_absent_nested_or_missing_file(self):
        self.assertIsNone(self._read("ai: {}\n"))
        self.assertIsNone(self._read("flight:\n  commit: abc1234\n"))   # not top level
        self.assertIsNone(commitinfo.pinned_in_config("/no/such/file.yaml"))
        self.assertIsNone(commitinfo.pinned_in_config(None))

    def test_the_cli_argument(self):
        self.assertEqual(commitinfo.config_argument(["--config", "a.yaml", "gui"]),
                         "a.yaml")
        self.assertEqual(commitinfo.config_argument(["--config=b.yaml", "gui"]),
                         "b.yaml")
        self.assertIsNone(commitinfo.config_argument(["gui"]))


class Describe(unittest.TestCase):
    def _with(self, pinned, full="92cc1e4" + "0" * 33):
        old_git, old_pin = commitinfo.from_git, commitinfo.pinned_in_config
        commitinfo.from_git = lambda root=None: {
            "commit": full, "short": full[:7], "branch": "brain-migration",
            "dirty": False, "source": "git"} if full else {
            "commit": None, "source": "git", "reason": "no git"}
        commitinfo.pinned_in_config = lambda path: pinned
        try:
            return commitinfo.describe("x.yaml")
        finally:
            commitinfo.from_git, commitinfo.pinned_in_config = old_git, old_pin

    def test_match(self):
        self.assertTrue(self._with("92cc1e4")["match"])
        self.assertFalse(self._with("1b3b123")["match"])
        self.assertFalse(self._with("92c")["match"])           # too short to trust
        self.assertIsNone(self._with(None)["match"])
        self.assertIsNone(self._with("92cc1e4", full=None)["match"])

    def test_the_line_says_what_is_off(self):
        self.assertIn("92cc1e4 on brain-migration", commitinfo.line(self._with(None)))
        self.assertIn("asks for 1b3b123", commitinfo.line(self._with("1b3b123")))
        self.assertIn("from the config", commitinfo.line(self._with("92cc1e4", full=None)))
        self.assertIn("predates", commitinfo.line(None))


class InTheFile(unittest.TestCase):
    def test_validate_prints_the_recorded_commit(self):
        info = {"git": {"commit": "a" * 40, "short": "aaaaaaa",
                        "branch": "brain-migration", "dirty": False,
                        "source": "git"}, "config": None, "match": None}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.wreplay")
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                r = Recorder(fh, {"code_commit": info})
                r.emit("in", "state", alt=1.0)
                r.close()
            out = io.StringIO()
            with redirect_stdout(out):
                cli.main(["validate", path])
            header = F.read_file(path).header
        self.assertIn("recorded on commit aaaaaaa on brain-migration", out.getvalue())
        self.assertEqual(header["code_commit"]["git"]["commit"], "a" * 40)


if __name__ == "__main__":
    unittest.main()
