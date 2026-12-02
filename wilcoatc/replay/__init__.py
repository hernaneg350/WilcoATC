"""Record/replay (golden-master) harness around the unchanged WilcoATC engine.

Nothing in the engine imports this package. With the recorder off it is never
imported, so behaviour cannot differ. See docs/REPLAY_FORMAT.md.

This layer is stdlib-only and Windows-safe. Engine-dependent parts live in
``engine_hooks`` and are imported lazily by the CLI.
"""

FORMAT_NAME = "wilcoatc-replay"
FORMAT_VERSION = 1
