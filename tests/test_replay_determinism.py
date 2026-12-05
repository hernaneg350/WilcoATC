"""HI-28: a replay started from the command line must install the same seeded
randomness and string-hash shim the recording had."""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE_ENGINE_DEPS = True
except ImportError:
    HAVE_ENGINE_DEPS = False

CODE = r"""
import sys
from wilcoatc.replay import engine_hooks as EH
assert "wilcoatc.atc.traffic" not in sys.modules      # fresh, like the CLI
undo_r = EH._install_randomness(5)
undo_h = EH.seeding.install_hash_shim()
t = sys.modules["wilcoatc.atc.traffic"]
print(type(t.random).__name__, hasattr(t, "hash"))
a = t.random.Random().random()
undo_r(); undo_h()
undo_r2 = EH._install_randomness(5)
b = sys.modules["wilcoatc.atc.traffic"].random.Random().random()
print(a == b)
"""


@unittest.skipUnless(HAVE_ENGINE_DEPS, "engine dependencies missing")
class FreshInterpreterHI28(unittest.TestCase):
    def test_seeded_random_and_hash_shim_reach_modules_not_yet_imported(self):
        env = dict(os.environ, PYTHONPATH=ROOT, PYTHONHASHSEED="0")
        out = subprocess.run([sys.executable, "-c", CODE], env=env, cwd=ROOT,
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        first, second = out.stdout.split("\n")[:2]
        self.assertEqual(first, "_RandomProxy True")
        self.assertEqual(second, "True")


if __name__ == "__main__":
    unittest.main()
