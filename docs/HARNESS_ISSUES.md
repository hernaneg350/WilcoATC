# Harness issues (record/replay, `wilcoatc/replay/`)

One or two lines per issue. Status: OPEN (to fix, in its own harness commit with its own `MIGRATION_LOG.md`
entry), WORKAROUND (avoided in scenarios, not fixed), UNASSESSED (suspected, not read yet), ACCEPTED (by design).
Sources: `docs/REPLAY_FORMAT.md` "NOT verified", the Scenario agent's report, the tech lead's audit (2026-12-05).

| ID | Issue | Status |
|----|-------|--------|
| HI-01 | `.pln` routes use `SimFixes` (`engine.py:1803-1811`), not a recorded boundary; its answers decide the route, so a replay can change ATC decisions. | OPEN (user: extend the harness). Workaround: SimBrief only |
| HI-02 | Live ADS-B thread (`engine.py:1445`) is not recorded; replay would start the real feed. | WORKAROUND: ADS-B off |
| HI-03 | Mid-session config changes (traffic toggle `engine.py:3523-3537`, Settings, `/flight`) are not recorded; only the header snapshot is. | WORKAROUND: never change config in a recording; H9 stays unverified by recordings |
| HI-04 | Panel actions that are not entry points (`spawn_on_runway` `engine.py:2178`, GSX vehicles `:2200`, debug triggers `:2213`+) are lost on replay. | WORKAROUND: do not use them |
| HI-05 | `Engine.start` is not run by replay, so the on-disk runway cache (`engine.py:3773`) is state outside the recording. | WORKAROUND: delete the cache before each recording; OPEN to record it |
| HI-06 | Callbacks from SimConnect into the engine (`on_read`, `on_frame`, `on_assigned`...) and from stubbed commands (`simtraffic.sync` firing `on_swapped`) are not replayed. | OPEN (effect unknown) |
| HI-07 | Raw DLL calls and dispatch payloads (`raw_out`, `raw_in`) are evidence only; no DLL-level fake exists. | ACCEPTED for now |
| HI-08 | Threads created outside `wilcoatc.engine` (`integrations/network.py`, `weather/metar.py`, `lvars.py`, `groundvehicles.py`, `live_dry.py`, `audio/controllers.py`) are not wrapped as units. | UNASSESSED |
| HI-09 | `Lod` (`atc/lod.py:187`, `engine.py:429`) and `lod_windows` act on the sim and are not a boundary. | UNASSESSED (probably irrelevant to ATC decisions) |
| HI-10 | User files read by the engine besides `nav.sqlite` and the runway cache (`adsb_cache.json`) are not captured. The announcement library is HI-23. | UNASSESSED |
| HI-11 | Aliases of a boundary object are re-pointed only for `brain.ground` and `crew.cabin`; any other alias would bypass the proxy. | FIXED (commit below in MIGRATION_LOG). Audit found the list was wrong: `crew.cabin` does not exist, the alias is `crew.player` (`crew.py:323`), so the cabin player's `busy` reads (`crew.py:1128,1651,2338,2540`) were never recorded. Aliases are now found by identity (`engine_hooks._repoint_aliases`). Test: `tests/test_replay_hardening.py::AliasesHI11` (3 of 4 fail on the old code). |
| HI-12 | Boundary classification (query vs command) was made from signatures and exercised only for gsx, weather, simwatch, online, simground, simapproaches, simrunways, devices; simtraffic, simvehicles, simdoors, simsystems, servicepoints, facilities are wired but untested. | OPEN (first real recording is the test) |
| HI-13 | Never run on real SimConnect, Windows or real audio devices; `os.execve` re-exec in `cli.py` unverified on Windows (avoided by `PYTHONHASHSEED=0`). | OPEN (Phase 0.3 is the test) |
| HI-14 | Replay is strict and lockstep: any different question from the engine raises `Divergence`; there is no lenient mode, which blocks seed search and derived recordings. | POSTPONED (user). Might be needed by W2/W4 only. Idea: serve static queries (layout, runways, approaches, METAR) by object+method+args, never by position; moving data (positions, polls) is not served leniently. Alternative: headless injector run fed from the base recording. Query order stability on real runs is unmeasured. |
| HI-15 | SimBrief `load_on_start` fetches on a worker thread that replay would run against the real network (Scenario agent's claim, `engine.py:910-926`, not checked). | WORKAROUND: press the SimBrief button after start-up |
| HI-16 | `--no-serialize` recordings can interleave a worker's items with a tick's answers; strict replay not promised. | ACCEPTED: serialisation stays on |
| HI-17 | Time inside one delivered item is frozen and timestamps are quantised to 1 microsecond; answers compare with 1e-5 tolerance. | ACCEPTED |
| HI-18 | A normal record has `hash_unpinned: true` unless the app is launched with `PYTHONHASHSEED=0`. | WORKAROUND: set it (guide, ritual step 6) |
| HI-19 | No audio is stored (`engine_hooks.py:982`), so the recogniser is never exercised in replay; only the recorded transcript is. | ACCEPTED |
| HI-20 | A human controller on the frequency (`self.human`, `engine.py:2978-2987`, VATSIM) cannot be arranged, so that branch has no coverage. | ACCEPTED (plan keeps it in the engine) |
| HI-21 | The crew (first officer, cabin crew) has never run under the harness: the synthetic scenario sets `immersion.enabled = False` (`scenario.py:44`). Crew lines go out through `Engine.emit("crew", ...)` (`crew.py:1893,2006`; `engine.py:262-264`), which the harness wraps and records as `ui` items (`engine_hooks.py:218`), so they should be captured and compared. Not verified. | UNVERIFIED (first test: the airliner scenario) |
| HI-22 | `Synthesizer` is replaced by `FakeSynth` in replay (`audio=None`, `engine_hooks.py:813,889`) but is real in a live recording. Anything that depends on the audio's length or content (crew PA durations `crew.py:1888`, the timing of cabin and first-officer cues) can differ between the live run and its replay. How much is unmeasured. | OPEN (suspected gap) |
| HI-23 | Which cabin PA recording plays is decided by the announcement library on the user's disk (`engine.py:131-150`, `announcement_roots`), and its name is the text of the `ui` crew item (`crew.py:1893`). Replay on another machine, or after the library changes, can differ. | OPEN. Workaround: the airliner scenario records the library's contents and replays on a copy of it |
| HI-24 | Crew behaviour depends on the immersion settings (`immersion.copilot`, `immersion.cabin`, `crew.py:721-724`) and on `profile.cabin` (`crew.py:713,1108,1508`); these are in the header config, but the scenarios' base config turns immersion off. | ACCEPTED: only the airliner scenario and G1 turn it on |
