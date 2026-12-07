"""HI-43: a recording whose output folder is missing must fail clearly, not
look like a first run. Missing folder -> ``FileNotFoundError`` from
``Engine()`` -> ``wilcoatc gui`` serves the setup panel with no engine:
settings work, nothing else does, and the recorder says "nothing recorded"."""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from wilcoatc.replay import engine_hooks as EH, scenario

need = unittest.skipUnless(HAVE, "engine dependencies missing")


@need
class MissingOutputFolder(unittest.TestCase):
    def _record(self, out):
        err = io.StringIO()
        with redirect_stderr(err):
            code = EH.main("record", ["-o", out, "--", "--version"])
        return code, err.getvalue()

    def test_record_says_so_and_starts_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "recordings", "R2", "R2.wreplay.gz")
            code, text = self._record(out)
            self.assertEqual(code, 2)
            self.assertIn("cannot record: the folder for", text)
            self.assertIn("does not exist", text)
            self.assertFalse(os.path.exists(os.path.dirname(out)))   # not created

    def test_a_failure_to_open_is_not_a_file_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = os.path.join(d, "afile")
            open(blocker, "w").close()
            with self.assertRaises(RuntimeError) as ctx:
                scenario.record(os.path.join(blocker, "R2.wreplay"))
            self.assertNotIsInstance(ctx.exception, FileNotFoundError)
            self.assertIn("cannot write the recording", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
