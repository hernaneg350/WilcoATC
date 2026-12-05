"""HI-30: gzip recordings. Recorder writes gzip for ``.gz`` paths, readers
detect gzip by magic bytes, a cut-off gzip is 'no footer', not a crash."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wilcoatc.replay import cli, fileformat as F
from wilcoatc.replay.fileformat import Writer, make_header, read_file

try:
    import numpy, yaml, ruamel.yaml, requests, rich, scipy   # noqa: F401,E401
    HAVE_ENGINE_DEPS = True
except ImportError:
    HAVE_ENGINE_DEPS = False

REAL = os.path.join(ROOT, "recordings", "S0", "S0-console.wreplay")


def write_items(path, n, *, close=True, sync=True):
    stream = F.open_for_write(path)
    w = Writer(stream, make_header(), sync_flush=sync)
    for i in range(n):
        w.write_item({"seq": i, "t": 0.0, "tw": 0.0, "dir": "out",
                      "kind": "tx", "text": f"line {i} " * 20})
    if close:
        w.close()
        stream.close()
    return stream, w


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class GzipFormat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def p(self, name):
        return os.path.join(self.tmp, name)

    def test_gz_path_is_gzip_and_plain_path_is_plain(self):
        write_items(self.p("a.wreplay.gz"), 5)
        write_items(self.p("a.wreplay"), 5)
        self.assertTrue(F.is_gzip(self.p("a.wreplay.gz")))
        self.assertFalse(F.is_gzip(self.p("a.wreplay")))
        a, b = read_file(self.p("a.wreplay.gz")), read_file(self.p("a.wreplay"))
        self.assertTrue(a.complete and b.complete)
        self.assertEqual(a.items, b.items)

    def test_detected_by_magic_not_by_extension(self):
        write_items(self.p("x.gz"), 3)
        os.rename(self.p("x.gz"), self.p("looks-plain.wreplay"))
        write_items(self.p("plain.gz"), 3, sync=False)   # gz name, then...
        # a plain file named .gz must also read
        plain = self.p("really-plain.gz")
        with open(plain, "w", encoding="utf-8", newline="\n") as fh:
            Writer(fh, make_header()).close()
        self.assertTrue(read_file(self.p("looks-plain.wreplay")).complete)
        self.assertTrue(read_file(plain).complete)

    def test_cli_validate_inspect_diff_approve_on_gz(self):
        gz, plain = self.p("a.gz"), self.p("a.wreplay")
        write_items(gz, 4); write_items(plain, 4)
        self.assertEqual(run_cli("validate", gz)[0], 0)
        self.assertEqual(run_cli("inspect", gz)[0], 0)
        golden = self.p("g.golden")
        self.assertEqual(run_cli("approve", gz, golden)[0], 0)
        self.assertEqual(run_cli("diff", plain, golden)[0], 0)
        self.assertEqual(run_cli("diff", gz, golden)[0], 0)

    def test_truncated_gz_reports_truncated_not_a_traceback(self):
        full = self.p("full.gz")
        write_items(full, 400)
        with open(full, "rb") as fh:
            data = fh.read()
        cut = self.p("cut.gz")
        with open(cut, "wb") as fh:
            fh.write(data[:len(data) * 2 // 3])
        rec = read_file(cut)
        self.assertFalse(rec.complete)
        self.assertGreater(len(rec.items), 0)
        self.assertTrue(rec.note)
        code, out, _ = run_cli("validate", cut)
        self.assertEqual(code, 2)
        self.assertIn("NO FOOTER", out)
        self.assertIn("gzip stream ends early", out)

    def test_gz_cut_before_the_header_is_a_format_error(self):
        full = self.p("full.gz")
        write_items(full, 3, sync=False)
        with open(full, "rb") as fh:
            data = fh.read()
        cut = self.p("tiny.gz")
        with open(cut, "wb") as fh:
            fh.write(data[:12])
        code, _, err = run_cli("validate", cut)
        self.assertEqual(code, 2)
        self.assertIn("format error", err)

    def test_sync_flush_leaves_a_killed_file_readable(self):
        old = F.SYNC_ITEMS
        F.SYNC_ITEMS = 10
        self.addCleanup(setattr, F, "SYNC_ITEMS", old)
        path = self.p("live.gz")
        stream, _w = write_items(path, 25, close=False)
        # the recorder is "killed" here: copy what is on disk, never closed
        snap = self.p("snap.gz")
        shutil.copyfile(path, snap)
        stream.close()
        rec = read_file(snap)
        self.assertFalse(rec.complete)
        self.assertGreaterEqual(len(rec.items), 20)   # up to the last flush
        self.assertEqual([i["seq"] for i in rec.items],
                         list(range(len(rec.items))))
        code, out, _ = run_cli("validate", snap)
        self.assertEqual(code, 2)

    def test_sync_flush_is_off_for_plain_streams(self):
        buf = io.StringIO()
        w = Writer(buf, make_header())
        self.assertFalse(w._sync)

    @unittest.skipUnless(os.path.exists(REAL), "no S0 recording here")
    def test_real_s0_recording_still_validates(self):
        code, out, _ = run_cli("validate", REAL)
        self.assertEqual(code, 0, out)


@unittest.skipUnless(HAVE_ENGINE_DEPS, "engine dependencies missing")
class GzipRoundTrip(unittest.TestCase):
    def test_record_gz_validate_replay_equals_plain_replay(self):
        from wilcoatc.replay import engine_hooks as EH, scenario
        from wilcoatc.replay import normalise as N
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        gz, plain = os.path.join(tmp, "s.wreplay.gz"), os.path.join(tmp, "s.wreplay")
        _, db = scenario.record(plain)
        scenario.record(gz, navdb_path=db)
        self.assertTrue(F.is_gzip(gz))
        self.assertFalse(F.is_gzip(plain))
        self.assertEqual(run_cli("validate", gz)[0], 0)
        self.assertEqual(run_cli("validate", plain)[0], 0)
        self.assertEqual(len(read_file(gz).items), len(read_file(plain).items))
        a = N.normalise(EH.replay_file(gz, db))
        b = N.normalise(EH.replay_file(plain, db))
        self.assertEqual(a, b)
        self.assertGreater(len(a), 10)


if __name__ == "__main__":
    unittest.main()
