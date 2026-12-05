"""Child process for tests/test_replay_shutdown.py: a synthetic recording that
runs until it is stopped (HI-29). Usage: _shutdown_child.py OUT MODE
(MODE: forever | quit)."""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wilcoatc.replay import clock as C, engine_hooks as EH, fixture
from wilcoatc.replay import scenario as S

out, mode = sys.argv[1], sys.argv[2]
tmp = Path(tempfile.mkdtemp(prefix="wilcoatc-shut-"))
os.environ["WILCOATC_DATA"] = str(tmp)
from wilcoatc import paths
paths._data_root = None
db = fixture.build_navdb(tmp)
from wilcoatc.engine import Engine  # noqa: F401
from wilcoatc.navdata.db import NavDB

clock = C.VirtualClock(S.WALL_START, S.MONO_START, 0)
patch = C.install(clock)
undo = EH.install_record(out, serialize=True, seed=S.SEED,
                         clock_fns=(clock.monotonic, clock.time),
                         header_extra={"utc_offset_s": 0})
stt = []
engine = EH.build_headless_engine(S.scenario_config(), NavDB(db), stt_script=stt)
patch.refresh()
d = S.Driver(engine, clock, patch, stt)


def run():
    print("ready", flush=True)
    if mode == "quit":
        d.tick(3)
        return 0
    while True:
        d.tick()
        time.sleep(0.02)


code = EH.record_run(out, run)
undo()
patch.uninstall()
print("exit", code, flush=True)
sys.exit(code)
