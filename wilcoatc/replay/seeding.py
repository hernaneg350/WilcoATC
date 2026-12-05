"""Seeds and hash determinism.

* :func:`hash_status` says whether string hashing is pinned (PYTHONHASHSEED).
  An unpinned recording is flagged ``hash_unpinned`` in the header.
* :func:`stable_hash` is a process-independent replacement for ``hash()`` on
  strings. :func:`install_hash_shim` puts it into the named wilcoatc modules
  (atc.traffic line 1260 and atc.live line 547 use ``hash``). This is a
  behaviour change when recording/replaying, listed in the docs.
* :func:`force_seed` picks a recorded seed when a config seed is unset.
"""

from __future__ import annotations

import hashlib
import os
import random
import sys

HASH_SHIM_MODULES = ("wilcoatc.atc.traffic", "wilcoatc.atc.live")


def hash_status() -> dict:
    env = os.environ.get("PYTHONHASHSEED")
    pinned = env is not None and env != "random"
    return {"PYTHONHASHSEED": env, "randomization": bool(
        sys.flags.hash_randomization), "pinned": pinned}


def stable_hash(value) -> int:
    data = value if isinstance(value, bytes) else repr(value).encode("utf-8")
    return int.from_bytes(hashlib.sha256(data).digest()[:8], "big", signed=True)


def _loaded(name: str):
    """The module, imported now if need be (HI-28). Patching only modules that
    happen to be imported already left a replay started from the command line
    (nothing but ``wilcoatc.replay`` imported yet) with no shim and no seeded
    randomness, while the recording, which imports the engine first, had
    both."""
    mod = sys.modules.get(name)
    if mod is None:
        try:
            import importlib
            mod = importlib.import_module(name)
        except ImportError:
            return None
    return mod


def install_hash_shim(modules=HASH_SHIM_MODULES):
    patched = []
    for name in modules:
        mod = _loaded(name)
        if mod is not None and "hash" not in mod.__dict__:
            mod.hash = stable_hash
            patched.append(mod)

    def undo():
        for mod in patched:
            try:
                del mod.hash
            except AttributeError:
                pass
    return undo


def force_seed(configured, fallback=None) -> int:
    """The seed to use: the configured one if set, else a fresh one that the
    caller must write to the recording header."""
    if configured:
        return int(configured)
    return int(fallback if fallback is not None else
               random.SystemRandom().randrange(1, 2 ** 31))


def seed_everything(seed: int) -> None:
    random.seed(seed)
