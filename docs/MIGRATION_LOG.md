# Migration log

One entry per step: what, commit, replay result, decisions taken without the user.
Read this first when resuming.

## Open items

- **OPEN-1 (FIXED by the HI-01 harness commit below; harness must be extended; affects ATC decisions): `.pln` routes use `SimFixes`, which the harness does not record.**
  Evidence: `engine.py:1803-1811` builds `SimFixes(self.config.sim.simconnect_dll)` when `config.sim.enabled`
  and passes it to `atc/route.py:633 resolver`, which asks the simulator first and falls back to `nav.sqlite`
  (navaids and airports only; "offline a `.pln` keeps its navaids and its airports and loses its intersections").
  The resolved fixes become the route the brain, `RouteWatch` and `ArrivalWatch` read, so a replay without the
  same answers can produce a different route and different ATC decisions. The SimBrief path (`apply_flight_plan`)
  does not use `SimFixes`.
  Decision (user, 2026-12-05): extend the harness (not now; in its own commit with its own entry, per the brief).
  Until then scenarios load the plan from SimBrief from the panel after start-up, never from a `.pln`.
- **OPEN-2 (harness gaps, user decided how to treat each):**
  - live ADS-B thread (`engine.py:1445`, `integrations/adsb.py`) is not recorded: ADS-B is OFF in recordings (user: leave off);
  - mid-session config changes (traffic toggle `engine.py:3523-3537`, Settings, `/flight`) are not recorded
    (the config goes in the header once, `engine_hooks.py:591`);
  - panel actions that are not entry points (`spawn_on_runway` `engine.py:2178`, `use_gsx_vehicles` `:2200`,
    debug triggers `:2213`+): do not use them during a recording.
- **OPEN-3 (3a, 3b, 3c, 3d, 3f handled by the HI-05/06/08/10/01 harness commits below; harness audit, 2026-12-05; candidates for the same harness extension, only OPEN-3a is shown to matter):**
  `BOUNDARIES` / `ENTRY_POINTS` / `DEVICES` are at `engine_hooks.py:60-122`. Compared with what `Engine.__init__`
  builds (`engine.py:194-563`):
  - **3a (verified) `Engine.start` is never run by replay**, so `RunwayCache(data_root()/"airports")` (`engine.py:3773`)
    is state outside the recording: a stale or missing cache on disk changes runway data. Mitigation now: the
    clean-start ritual in `RECORDING_GUIDE.md`. Fix: record what the cache returns, or record the header with it.
  - **3b (verified) callbacks from SimConnect and from stubbed commands are not replayed**
    (`docs/REPLAY_FORMAT.md` "NOT verified"): e.g. `simtraffic.sync` firing `on_swapped`.
  - **3c (verified) `SimFixes` is not a boundary** (OPEN-1). No other `Sim*` class built in `Engine.__init__` is missing
    from `BOUNDARIES` except `lod` (`atc/lod.py:187`, `engine.py:429`), whose effect on ATC decisions was not assessed.
  - **3d (suspected, not assessed) threads outside `wilcoatc.engine`** are not wrapped as units:
    `integrations/network.py`, `weather/metar.py`, `integrations/lvars.py`, `integrations/groundvehicles.py`,
    `integrations/live_dry.py`, `audio/controllers.py`. Whether any feeds the brain without passing through a recorded
    boundary needs reading each one.
  - **3e (checked, fine) the real clock**: `time.localtime/gmtime/sleep` and `datetime` are virtualised
    (`replay/clock.py:59-163`); `datetime.now` in `atis.py`, `svfr.py`, `afis.py` is covered by the module patch.
    The `time.localtime()` calls in `crew.py:1549,3222,3409` go through the same patched `time` (not checked for
    modules that did `from time import ...`).
  - **3f (not assessed) user files on disk** read by the engine besides `nav.sqlite` and the airport cache:
    `adsb_cache.json`, the announcement library (`engine.py:260`), config files. They matter only if they change a
    decision.
- **OPEN-4: seed-search script** for W2/W4 (replay a base recording with different `traffic.seed`, scan for the
  wanted condition). Not built; to be a script outside `wilcoatc/replay/`. Untested: how often a changed seed makes
  the replay diverge.
  Update (user, 2026-12-05): the lenient replay mode is postponed; noted in W2/W4 as "might need building". Preferred design if
  needed: headless injector run with static answers taken from the base recording by object+method+args, so query order does not matter.
- **OPEN-5: derived recordings** (inject inbound items into a real recording, keep the engine's output as a golden
  labelled "derived"). Proposal only; it needs a lenient replay mode, which is a harness change.
- **OPEN-6 (user to check on their machine):** `python -m wilcoatc freq SAEZ` and `freq SABE` list DEL/GND/TWR/ATIS (and
  SIDs, STARs, ILS where a scenario needs them); the controller speaks English there; no region is pinned; SAEZ runway
  numbers for W5; G5 (AFIS) deferred, no suitable airport.

## Plan discrepancies found by the Scenario agent (Phase 0.2), to resolve before they are acted on

Source: `docs/scenarios/SCENARIOS.md` section 8. None of these changes a step before Phase 3.

1. (checked) Phase 3's dead-field list is wrong for at least four names. `contacted` is read (`session.py:540`),
   `ifr_setting` is read (`engine.py:1613`), `log` and `last_clearance` are read through `getattr(session, ...)`
   (`atc/crew.py:2243-2248`), which a plain `session.X` grep does not see. Phase 3 must use the all-alias scan and also
   search `getattr`/`setattr` strings.
2. (agent claim, not checked) H4 ordering: `_congested` runs before `respond`, not after.
3. (agent claim, not checked) H5: the readback clock restarts while the line is busy, not at the end of playback.
4. (agent claim, not checked) `traffic.py`'s 27 `.phase` writes are on AI `Flight.phase`, not on `FlightSession`.
5. (agent claim, not checked) A fifth `brain.traffic` read at `arrival.py:977`; the brain also reads `brain.sim_traffic`.
6. (checked) `ArrivalWatch` keeps `_star_logged` (`arrival.py:221`), so "keeps nothing itself" (4.6) is false.
7. (partly checked) `Phase.PUSHBACK` and `Phase.PARKED` are read (`checklist.py:741,754`, `engine.py:724`); that they are
   never assigned is the agent's claim.

## Decisions by the user (2026-12-05)

- Airports: SAEZ (EZE) and SABE (AEP) for all scenarios. Argentina is ICAO; the ICAO/FAA differences are not to be
  analysed further, replay is the net for what we did not foresee.
- Mic input by default (the recording stores the recognised text as an `stt` item, no audio); typed input only where
  exact timing matters (W1).
- W2/W4 become reproducible by a seed search (OPEN-4), then flown with the found seed.
- ATIS: same thing as the code's ATIS; settled.
- Work in a worktree for now (`.claude/worktrees/scenarios-fork-a`, branch `scenarios-fork-a`, cut from `brain-migration`).

## Steps

### P0.2 Scenario suite: written, pre-recording (commits 629fcb4, 1915970)
Suite revised by the user in a worktree (`scenarios-fork-a`), then fast-forwarded into `brain-migration` and the
worktree removed (2026-12-05). Baseline: `.venv/bin/python -m unittest discover -s tests -t .` gives 72 tests, OK, 0 skipped.
Decisions (user, 2026-12-05, after the summary round):
- The recording commit must include our latest harness changes. After any harness fix (OPEN-1, HI-05, HI-12...) the
  commit named in `RECORDING_GUIDE.md` section 1 is updated; recordings made earlier are re-evaluated then.
- File transfer from the Windows machine is the user's concern; not tracked here.
- Open items OPEN-6 (freq output, SimBrief C172 profile, which airliner) are settled inside Scenario 0.
- C172 speeds (105/110 kt) are fine: slow pattern below 160 kt (`vectors.py:50`, `arrival.py:721,765`). Only W4 gets a
  speed instruction (210/160 kt, `arrival.py:873-920`) that a C172 cannot follow; the pilot reads it back and flies what it can.
- Plan discrepancies 2 to 5 and the "never assigned" half of 7 stay unverified; H4 ordering (2) is verified before W2.

### [HARNESS] HI-11 aliases of boundary objects
Harness only (`wilcoatc/replay/engine_hooks.py`, `tests/test_replay_hardening.py`, docs). Found by scanning a built engine for
attributes that are one of the boundary objects: two exist, `brain.ground` (handled) and `crew.player` (the cabin player,
`crew.py:323`). The old `ALIASES` entry `("crew", "cabin", "cabin")` named an attribute that does not exist, so it did nothing and
every `crew.player.busy` read (`crew.py:1128,1651,2338,2540`) went to the real device unrecorded while replay's fake served a
different answer. Now `ALIASES` is corrected and `_repoint_aliases` finds any holder by identity (engine plus wilcoatc objects
below it, 3 levels, list/tuple/dict values, bound methods).
Run: `.venv/bin/python -m unittest discover -s tests -t .` gives 76 tests OK (72 baseline + 4 new; 3 of the 4 fail on the old
code). The synthetic golden is unchanged (the scenario never reads the cabin). Not verified: real `CabinPlayer` on Windows.

### [HARNESS] HI-06 + HI-08 callbacks and threads outside the engine's units
Harness only (`boundary.py`, `recorder.py`, `core.py`, `normalise.py`, `cli.py`, `engine_hooks.py`, `scenario.py`, tests, docs).
Three things, found by reading `engine.py` for what runs outside a unit:
1. A boundary call nested in another (`simtraffic.sync` -> `on_swapped` -> `simdoors.carry`, `engine.py:4162`) was recorded as its own
   `cmd` item; replay stubs `sync`, never runs the inside, so the item was missing from the replay. `BoundaryProxy` now takes
   `quiet=` and passes through inside a boundary call (the rule `REPLAY_FORMAT` already stated for `tx`/`ui`/`sim_write`).
2. Items emitted with no unit open (panel thread, push-to-talk thread `audio/controllers.py`, SimConnect callbacks) were inbound items
   nothing could deliver: replay stopped with "no handler for driver item 'feed'". Now flagged `amb` (engine recordings only),
   skipped by replay, left out of the golden, listed by `inspect`. Format: new optional field, older files read unchanged.
3. The push-to-talk path (`end_transmission`, `engine.py:2804`) starts a thread with body `_handle_transmission`; recorded as
   `worker:Engine._handle_transmission` which replay could not start. Replay now delivers it as `handle_transmission`; the unit
   records the capture's `seconds` and `sample_rate`.
HI-08 assessed: the other threads reach the engine only through recorded boundary objects (details in HARNESS_ISSUES).
Run: `unittest discover -s tests -t .` gives 80 tests OK (76 + 4 new; the two behavioural ones fail with the flag and the worker
mapping disabled). The synthetic golden is unchanged (nothing in it is ambient). `scenario.record` gained optional `config`,
`script_fn`, `prepare` so tests can record other flows. Not verified: a real PTT thread, Windows.
Observation for the user (HI-04, not fixed here): the panel calls `engine.atis_for` / `weather_for` / `load_flight_plan` from web
threads (`web/server.py:555,2015,996`); `atis_for` can change engine state, and those calls are now `amb`, i.e. not replayed.
`load_flight_plan` is handled in the HI-15 commit.

### [HARNESS] HI-01 SimFixes recorded and replayed (closes OPEN-1)
Harness only. `load_route_text` builds `SimFixes` on demand (`engine.py:1807`) and `atc/route.py:644` asks it for every fix the file
does not place. `engine_hooks.install_fixes_record/replay` patch `integrations.fixes.SimFixes`: record wraps the real object and
stores each answer as `feed simfixes/resolve`; replay serves them. `.pln` loading is therefore replayable; the SimBrief-only
workaround in the scenarios can be dropped (the format is unchanged, a new `o` value only).
Prerequisite found while testing: with `sim.enabled` true (the real recording's setting) replay's ticks ran `attach_simulator`
(`_watch_simulator`, `engine.py:1351-1394`) which built a real `SimConnectSource` and tried to connect; on Windows that would have
reached a running simulator. Replay now substitutes a fake (`install_simconnect_replay`) that answers connect/close from the
recording and, when connect succeeded, serves the recorded state frames.
Run: unittest discover gives 82 tests OK (80 + 2); the HI-01 test fails with the new hooks removed. Golden unchanged.
Unverified: the real `SimFixes`/DLL path, Windows.

### [HARNESS] HI-15 SimBrief fetch recorded; load_flight_plan is an entry point
Harness only. The panel's SimBrief button runs `engine.load_flight_plan` on a web thread (`web/server.py:996`): fetch (network), then
`apply_flight_plan`, then an `emit("info", "SimBrief: ...")`. Only `apply_flight_plan` was an entry point, so on the old harness the
emit was an out item replay could not produce and the fetch had no recorded answer: the workaround "press the SimBrief button after
start-up" would itself have shown a diff. Now `load_flight_plan` is an entry point and `simbrief.fetch` is a recorded boundary.
New: an outermost entry point that raises (a failed fetch) leaves an `entry_exc` out item and replay re-creates it.
The worker path (`load_on_start`, `engine.py:924`) depends on `Engine.start` being replayed: finished in the HI-05 commit.
Run: unittest discover gives 83 tests OK (82 + 1). Golden unchanged. Unverified: the real network fetch.

### [HARNESS] HI-05 + HI-10 + HI-15 (worker) Engine.start is replayed; the machine reads are recorded
Harness only. Reading `Engine.start` (`engine.py:1157`) showed the gap is bigger than the stale cache: the real app always calls
`start()` (`cli.py:1466`), which calls `_use_runway_cache`, `attach_simulator`, `load_plan_on_start`, `start_live_feed`,
`_start_ptt` and starts the situation thread, none of it inside a unit. Consequences on the old harness: the cache changed
`navdb.runways()` in the live run only; `start()`'s boundary calls were items outside any unit; the SimBrief worker was recorded but
nothing in replay started it. Now `start` is an entry point and replay runs the real method with the machine-touching parts faked or
served (list in REPLAY_FORMAT). Recorded boundaries added: `runway_cache.load/save`, `lvars.open_bridge`, `fsltl.load_installed` and
`has_livery`. Header field `user_files` (HI-10) and a replay warning. RECORDING_GUIDE step 2 changed (no cache deletion; check for
override files) and its SimBrief/.pln/risk notes.
Run: unittest discover gives 87 tests OK (83 + 4); the start test fails when `start` is not an entry point. Golden unchanged.
Unverified (Windows only): real PTT, the LVAR bridge, FSLTL, the SimConnect attach inside `start`, that holding the unit lock for the whole
of `start()` cannot deadlock against a real device thread (read: none of `start`'s callees waits on a unit).

### [HARNESS] HI-12 boundary classification exercised for every wired object
Harness only (`codec.py`, `boundary.py`, tests, docs). The test calls every listed member of every object in `BOUNDARIES` on the real
disabled object through the record proxy, then on a second engine through the replay stub, and compares values, exceptions and the
`cmd` stream. It found two real bugs: `simground.layout` returns a plain `GroundLayout` (`atc/ground.py:191`), recorded as a
`$repr` string, so replay gave the engine a string where it expected the taxi network (only the synthetic flight, whose SimGround
returns None, hid it); and a boundary command that raised in the recording did not raise in replay. New codec form `$o` (query
results only, via `codec.Rich`; arguments and existing recordings encode as before) and the stub re-raises recorded command errors.
Audit of what the engine reads from these objects that is not a listed member: only attributes (`ai_liveries`, `liveries`,
`lod_models`, `viewer`, `user_object_id`, `motion`, `prefer_gsx`, `bridge`), which are forwarded to the real object in both modes.
Run: unittest discover gives 90 tests OK (87 + 3). Golden unchanged. Not verified: payloads from a running simulator.

### [HARNESS] HI-21 HI-22 HI-23 HI-24 crew under the harness
Harness only (`engine_hooks.py`, tests, docs). Turning immersion on in the synthetic flight showed the crew never spoke: `FakeSynth.speak`
returned `audio=None`, so `crew.say` raised at `len(audio)` (`crew.py:1992`) and the engine swallowed it (0 crew `ui` items). Fixes:
`synth.speak/speaks/cast` recorded by a wrapper on `engine.synth` (the crew's alias is re-pointed by the HI-11 scan), replay's
`FakeSynth` serves silence of the recorded length (the synthetic recording uses a text-length rule); `engine.announcements` is a boundary
(`pick` returns a `Recording` dataclass) and `crew.load_recording` is recorded (length, rate), so no announcements folder or decoder is
needed in replay; HI-24 checked and accepted (replay builds its config from the header).
Run: unittest discover gives 91 tests OK (90 + 1). Golden unchanged (it does not use the crew). Evidence before: 0 crew lines with
immersion on; after: 13, replay identical including times. Unverified: real voices, real `CabinPlayer`, A1 itself, `soundfile` decoding
(not installed in the venv; the test stands in for it).

### [HARNESS] HI-09 Lod assessed, no change
Docs only. `atc/lod.py` is pure (imports `logging`, `math`, `dataclasses`; no time, randomness, file or simulator); inputs are config, replayed
state and recorded `simtraffic` queries, output goes out through compared `cmd` items. Marked ACCEPTED in HARNESS_ISSUES with the evidence.
Final run for this series: `.venv/bin/python -m unittest discover -s tests -t .` gives 91 tests OK (baseline 72 + 19 new), synthetic golden unchanged.

### P0.2 Harness hardening merged (commits 731c95f..2169c64, 2026-12-05)
Harness agent fixed or assessed HI-01, 05, 06, 08, 09, 10, 11, 12, 15, 21 to 24 (see `docs/HARNESS_ISSUES.md`). Tech lead audit:
all 8 commits touch only `wilcoatc/replay/`, `tests/` (one new file, no existing test changed) and `docs/`; no trailers;
`.venv/bin/python -m unittest discover -s tests -t .` gives 91 tests, OK, 0 skipped; legacy code identical to `v2.0.0`.
Fast-forwarded into `brain-migration`. Recording commit in `RECORDING_GUIDE.md` section 1 is now `2169c64` (was `b340362`).
Unverified without Windows/SimConnect: payloads of simtraffic/simvehicles/simdoors/simsystems/servicepoints, unit lock held
through `start()` vs a real device thread, real push-to-talk, LVAR, FSLTL, real synthesiser. The first recording tests them.
Open: panel calls that change state (`atis_for`...) are `amb` and not replayed (HI-04); replay warns about user override
files (`icao_callsigns.json`, `taxiway_words.csv`, `checklists/`) but cannot supply them.

### P0.3 Scenario 0 (setup), in progress: step 3 nav data (2026-12-05)
- Recording machine: Windows, Python 3.12.10 (README.md:2183 asks for 3.11/3.12, not 3.13), running `6152127`
  (identical to `2169c64` for `wilcoatc/`, `tests/`, `requirements.txt`: verified with `git diff --stat`). Replay will run on the Mac's 3.13.5:
  the record-on-3.12 / replay-on-3.13 pairing is UNTESTED; step 10 tests it, and a replay on Windows 3.12 is the fallback.
- `doctor` on Windows: nav database (74k airports, 24k freqs), 11 piper + 70 supertonic voices, small.en, audio detected. MSFS was not running: SimConnect untested.
- `freq SAEZ`: ATIS 127.800, GND 121.750 (published "GND/CLNC DEL"), TWR 118.600, two APP (119.900 "Ezeiza Approach", 124.900 "Baires Con Approach"); runways 11/29, 17/35. No DEL, no DEP, no CTR.
- `freq SABE`: ATIS 127.600, DEL 129.300, GND 121.900, TWR 118.850, APP 120.600; one runway, 13/31. No DEP, no CTR.
- VERIFIED (code): a missing DEL falls back to GND, a missing DEP to APP then CTR (`navdata/db.py:1007-1019`). So G1 clearance goes to GND at SAEZ and the
  departure handoff to APP (user: normally 119.9). NOT verified: which of the two SAEZ approach stations the engine picks; how the controller handles a clearance call answered by GND. G1 observes, does not assert.
- Open, not blocking: whether SABE runway 31 has an ILS. Web search was inconclusive (nothing found for 31, only 13 mentioned). User decided not to chase it now.
  RISK, flagged as a possible blocker: any scenario that needs a wind-driven runway CHANGE at SABE cannot be recorded there (one runway, 13/31). W5 (runway change) stays at SAEZ,
  which has two runways. G2/W4/W7 need the ILS on the runway in use at SABE: if only 13 has an ILS, they are flown with 13 in use (force the wind). Recheck in the coverage matrix once the ILS is known.
- Open: `freq SAEF` (Buenos Aires FIR, a guess) to learn whether W6 has a centre.
- User asked for a new scenario with an airport pair that uses DEL, DEP and CTR positions (none exist at SAEZ/SABE). Pair not chosen; needs the user's `freq` output for candidates.
- `freq SAEF` (via the agent queue, message 3): the FIR exists in the user's database, with no published frequency; one row, 134.750, "invented placeholder ... not a real frequency"
  (`cli.py:416`). The row's position was labelled "Approach" by the sender, who says it was inferred: UNVERIFIED, the raw `freq SAEF` table (Kind column) is still wanted.
  VERIFIED (code, `navdata/db.py:1866-1880`): inside a FIR boundary `center_station` always returns a centre with a frequency, sourced or invented. So W6 has a centre,
  on an invented frequency the user must tune by hand (134.750). It does NOT cover a centre with a published frequency; that stays with the new DEL/DEP/CTR scenario (airport pair still open).

### P0.3 Scenario 0 step 4: nav database baseline (2026-12-05, via the agent queue, message 4)
- `nav.sqlite` is at `data/navdata/nav.sqlite` inside the repo checkout on the Windows machine (so the data root is the repo folder), HEAD `6152127` confirmed.
- 21,823,488 bytes, modified 2026-12-05 20:35, sha256 `89a3f1557a523a74ed188d0f3e4455f9dc6ca5201adadada7369750607867b4d`.
- Built locally by `wilcoatc setup` from the CSVs in `data/navdata`: a rebuild on the Mac would not necessarily give the same bytes, so the file itself must travel (step 9).
- This hash is the baseline only. Each recording still needs its own pristine copy made BEFORE launch (guide step 4), because the engine can rewrite the file in a session.

### P0.3 Scenario 0 step 5: push to talk (2026-12-05)
- User's push to talk is SPACE, in daily use with no clash with MSFS (user statement, not tested by me). Added `ptt: {mode: keyboard, key: space}` to the base config block of `RECORDING_GUIDE.md`.
- Keyboard PTT is a global pynput hook (`audio/io.py:250-266`), so the press is not swallowed. Still to test: that a press yields an `stt` item, and what the recogniser makes of the registration.

### P0.3 Scenario 0 step 6: first launch on Windows (2026-12-05)
- First real finding on Windows: HI-25. `python -m wilcoatc.replay record ...` segfaulted when `PYTHONHASHSEED` was not set (`replay/cli.py:28-31`, `os.execve`).
  Another agent made it run; per the user's relay, the difference from the working run is only that the launcher re-executes itself with `PYTHONHASHSEED=0`, skipped when the variable is already `0`.
  NOT yet confirmed: that nothing in the repo was edited (would change the recording commit). Asked the user for `git status` / `git diff --stat` on the Windows checkout.

### P0.3 Scenario 0: first recording received and checked (2026-12-05, files via the queue)
- Received `S0-console.wreplay` (42,253,927 bytes), `S0.yaml` (5,688 bytes), `nav.sqlite` (sha256 `89a3f155…7867b4d`, equal to the baseline), kept under `recordings/S0/` (untracked, not committed).
- VERIFIED: `validate` prints `ok: 224770 items, complete` on the Mac too. Header: Windows 11, Python 3.12.10, hash pinned (`PYTHONHASHSEED=0`), navdb sha256 = baseline, 10 `stt` items (push to talk on SPACE works; "Lima Victor Sierra Kilo Yankee" was recognised, other words mis-heard e.g. "Chesna 172", "runway 70"), 11 `tx`, 2 `sim_write`, `state` items with `src: simconnect`.
- NOT as planned: the recording used the user's regular config (not `S0.yaml`): profile airliner, callsign `LVSKY` (no hyphen), traffic, GSX, online weather and immersion all on. An unscripted rehearsal, not a golden.
- Replay on the Mac DIVERGED at seq 10307 (HI-28). Header issues HI-26 (`source_kind manual` / `sim_attached false` despite SimConnect data) and HI-27 (`user_files` lists shipped files whose hashes differ from the repo's).
- Next: record again with `S0.yaml` (traffic off), then replay twice. Ask the user for `git status` / `git diff --stat` on the Windows checkout (HI-27).
- CORRECTION (user, same day): the `complete` result above does NOT show a clean stop. The recorder was started by an agent, so `/quit` could not be typed; the process was ended another way and the footer of this file was added by hand. `validate` only checks that a footer exists, so a hand-made one passes. This file is a rehearsal, never a golden. Process rule from here: start the recorder yourself in a terminal you control; stop with `/quit`; a recording counts only if the recorder wrote `recorded -> <file>` itself. Also explains why the config was the user's regular one (the launching agent chose it), not `S0.yaml`.
- Refinement of HI-28 (cause still open): the S0 run had `traffic.enabled: true`, `from_simulator: true` and `traffic.seed: 0`; `config.py:1138-1140` says seed 0 means "the traffic differs every time" and the engine passes `seed or None` (`engine.py:354`). A randomly populated traffic list in the live run versus another in replay is a plausible cause of the divergence at seq 10307, NOT established. Traffic stays in the plan for W2 and W4 (fixed `traffic.seed`, guide section 4): a recording with a fixed seed must be replayed twice to show that the seed makes the population reproducible; to be tested with the W2/W4 base recording. The Python 3.12 / 3.13 difference and code differences remain candidates.
- HI-28 experiment (2026-12-05, temp copy `$TMPDIR/s0/S0-hdrfix.wreplay`, header only changed to `source_kind simconnect`, `sim_attached true`; the recording in `recordings/S0/` is untouched): replay still diverges at seq 10307, but the engine now asks `simtraffic.has('UAL2086')` where the first replay asked `has('JBU1718')` and the recording has `target_level('SWA3423')`. Two replays of one file therefore differ from each other: the engine's traffic population is not reproducible under replay with `traffic.seed: 0`. HI-26 is not the cause. The harness proxy (`engine_hooks.py:1244-1255`) derives seeds for unseeded `Random()` in `centre_traffic`, `traffic` and `handling` from the header seed and the construction order; what escapes it is NOT yet found. User's hypothesis ("we changed seeds") is consistent with this. Next: read where the traffic list is built (`atc/traffic.py`, `engine.py:354`) for an RNG or ordering source outside the three patched modules; and replay a recording with a fixed `traffic.seed` (the W2/W4 setting) to see if that pins it.
- Harness shortfalls logged at the user's request, NOT to be fixed now: HI-29 (graceful shutdown is far narrower than Ctrl+C / `/quit`; see HARNESS_ISSUES.md) and HI-25 (the `os.execve` re-exec in `replay/cli.py:28-31` crashes on Windows unless `PYTHONHASHSEED=0` is already set; workaround only). Both stay OPEN.

### [HARNESS] HI-30 gzip recordings (2026-12-05)
- `wilcoatc/replay/fileformat.py`: `open_for_write` (gzip for `.gz` paths), `open_text`/`is_gzip` (magic bytes `1f 8b`), `Writer(sync_flush=True)` flushes every 500 items or 1 s, `read_lines` treats a gzip that ends early as "no footer" (`Recording.note`). `recorder.py`, `engine_hooks.start_recording`, `cli.py` follow.
- VERIFIED: 100 tests OK (91 + 9 in `tests/test_replay_gzip.py`), synthetic golden unchanged. S0 recording 42,253,927 B -> 2,658,758 B gzipped; `validate` 2.0 s plain, 2.1 s gzipped. NOT verified: a real killed recorder on Windows.

### [HARNESS] HI-26 header source fields (2026-12-05)
- Cause from code: header is written at the end of `Engine.__init__` (source = `ManualSource`, `engine.py:535`), SimConnect is attached later in `start` (`engine.py:1277-1284`). Replay builds its first source from the header fields, so they stay as the INITIAL source.
- Added footer fields `source_kind_final` / `sim_attached_final` (`engine_hooks.final_source_fields`, `Recorder.footer_extra`), `fileformat.effective_source` (footer, else `state` items), and a `source:` line in `validate`. `docs/REPLAY_FORMAT.md` footer line updated.
- VERIFIED: tests in `tests/test_replay_header.py`. NOT verified on a real Windows recording.

### [HARNESS] HI-27 user_files (2026-12-05)
- LF -> CRLF of this machine's `icao_callsigns.json` and `taxiway_words.csv` reproduces the Windows hashes exactly: the difference is line endings only.
- `user_files` now hashes CRLF-normalised content and lists only files that differ from the shipped copy (`engine_hooks.py`). Tests: `UserFilesHI27` in `tests/test_replay_header.py`. NOT verified on a real new Windows recording.

### [HARNESS] HI-28 replay not reproducible (2026-12-05)
- Method: patched `Cursor.answer` to log every question, replayed S0 twice, diffed. Before: the two logs agree up to the first invented aircraft (seq 10307) and differ there (`SWA4960` vs `ACA360`, recording `SWA3423`).
- Cause: `_install_randomness` / `install_hash_shim` patch only modules already imported; on the command line replay had imported none of the engine, so the seeded `Random` and the stable hash never applied (the recording had them). Fix: `seeding._loaded`. After: the two logs are identical (7,272 questions) and replay passes 10307.
- Next divergence (same in both runs, seq 10346): an `amb`-started worker. Logged as HI-31, not fixed. S0 does NOT replay to the end. Python 3.12 vs 3.13 not tested (no 3.12 here).

### [HARNESS] HI-25 Windows re-exec: child process with a bounded wait (2026-12-06)
- Authorised by the user ("Yes") after the subagent's first version was blocked by the permission classifier. That version's parent swallowed Ctrl+C in an unbounded loop; this one cannot be left unstoppable (first Ctrl+C: wait 10 s, second or timeout: terminate then kill).
- `wilcoatc/replay/cli.py` (`_run_child`, `_reexec_if_needed`); POSIX path unchanged. Tests `tests/test_replay_reexec.py`. UNVERIFIED on real Windows.

### [HARNESS] HI-29 graceful shutdown (2026-12-06)
- Authorised by the user ("Yes"), implemented by the tech lead after the subagent's attempt was blocked. New `wilcoatc/replay/shutdown.py`; `engine_hooks.record_run`, `close_recording(by)`; footer `closed_by`; `validate`, `stop` and `finalize` commands (`cli.py`, `fileformat.finalize_file`). Item format unchanged; old footers still read.
- Design point: no signal is swallowed. Each stop path ends as the `KeyboardInterrupt` the legacy code already handles; a watchdog closes the recording and ends the process when the main thread does not (a stop request must never be ignored).
- UNVERIFIED on real Windows: console events, SIGBREAK. UNVERIFIED in the panel modes (uvicorn's own signal handling).


### P0.3 Concurrency and serializability review (2026-12-06, subagent, read-only)
- `docs/CONCURRENCY_REVIEW.md` (258 lines): 25 concurrency sources; Break 1 (parallelism) and Break 2 (self-spawned work) per finding; the ambient thread of S0; what a faithful harness seam and the new core's events must include; six open questions for the user. Spot-checked by the tech lead: `snapshot()` (`web/server.py:1993`) calls `weather_for` (`:2015`) and `atis_for` (`:2025`); `_situation_loop` is `engine.py:3351`.
- Main findings (from the report, only the snapshot one is OBSERVED in S0): the panel's `snapshot()` is called about every 0.4 s and is not read-only (it rolls ATIS letters and starts the approaches worker; all six ATIS letter rolls in S0 happened on the ambient thread); typed/web pilot calls run unlocked against the tick; clock reads are everywhere (about 50 in `engine.py`, 23 in `crew.py`); effect completion is polled (`PlaybackItem.on_done` exists but is unused, so H5 has no hook today); the unit lock changes behaviour under recording (a spoken call holds it 6.5-9.1 s).
- Open contradiction: S0 is a `console` recording, but `cmd_run` starts no web server. The ambient thread matches the panel's snapshot caller, so S0 was probably launched as `gui`/`app`, or something else reads the same five things (none found by grep). The recorder does not store thread names. User to say how S0 was launched.

### P0.3 Seam audit of the record/replay boundary (2026-12-06, subagent, read-only)
- `docs/SEAM_AUDIT.md` (180 lines). Spot-checked by the tech lead: S0 contains 0 `raw_in`/`raw_out` items (`inspect`), the 205,597 of 208,937 repeated feeds figure matches my own count. The agent did not re-read the file after a late edit that fixed some numbers; sections 5 to 7 were read by the tech lead, sections 1 to 4 not yet.
- Findings (agent, from code and S0): the seam is one level too high; about 119.7k feeds are WilcoATC's own bookkeeping (class B), about 85.3k are device flags that changed only 489 times, under 200 are genuinely external answers; a recording of only the external inputs would be about 10k items / 2.3-3 MB (estimate) against 224,770 items / 42 MB. `raw_in`/`raw_out` (`rawdll.py`) are the right format for a lower seam but the recorder never installs them. `weather_for`, `atis_for`, `begin_transmission`, `end_transmission` must be replayed as entries (class D). 13 places where a decision depends on the order or count of external reads (R1-R13), 5 open questions.
- Agent's staging: (1) stop recording class B and run it for real (change `BOUNDARIES` only; `cmd` outputs kept), add the class D entries as units; (2) add the DLL-level fake; (3) add the timeline answerer. Recommends against a polling sampler on the engine's SimConnect session (it shares `serial.LOCK` and the wrapper's request cache); tap the dispatch instead.

### Decision (user, 2026-12-06): how replay outputs are compared
- Outputs are compared in ORDER, not by timestamp (the default of `diff` / `normalise`, `keep_time` off). Time as an INPUT (the recorded virtual clock) is reproduced exactly, so time-driven decisions (readback chase, deadlines) still show as the presence or order of outputs. Time inside the CONTENT of an output (ATIS time, spoken times) is compared like any other words. A tolerance or relative-order check for specific scenarios (e.g. W4) stays an option for the migration phase.
- The traffic read sites in the plan (`controller.py:2110, 2501, 2546, 2956`) are not a recording or checking target: their effects are observable in outputs. They are a coverage pointer for choosing scenarios (W4).

### [HARNESS] HI-31 weather_for / atis_for are recorded and replayed entry points (2026-12-06, stage 1 of the seam audit, commit 1 of 3)
- `engine_hooks.ENTRY_POINTS` gains `weather_for` and `atis_for` (they write the engine's weather and ATIS caches, roll the letter and start the approaches worker; the panel's `snapshot()` calls them from its own thread). Recording: unit with args; replay: the same call at the same position. No legacy file touched (`git diff --stat v2.0.0 HEAD -- wilcoatc ':!wilcoatc/replay'` empty).
- Consequence, user-approved: panel-thread calls take the unit lock, so they are serialised with ticks while recording.
- Checked, not changed: `begin_transmission`, `end_transmission`, `_watch_transmission` (HI-06/HI-08 machinery already covers the only state they feed, the `_handle_transmission` worker; reasons in HI-31).
- Test `PanelThreadHI31`; fails without the change. Old recordings (S0) unchanged: their ambient items stay `amb` and are skipped. Synthetic golden unchanged.

### [HARNESS] HI-32 seam version 2: run provably-safe bookkeeping for real (2026-12-06, stage 1, commit 2 of 3)
- Header `seam` (2 now; absent = 1, replay unchanged). `engine_hooks.RUN_REAL` = `online.enabled`, `simtraffic.has_detailed`; `boundaries_for(seam)`; `wrap_record_boundaries/wrap_replay_boundaries(..., seam)`; `_ReplayLiveries.models`; `validate` prints the seam; `scenario.record(seam=)`.
- Decision with evidence: every other class-B member stays recorded exactly as today; their state is filled by stubbed commands and unrecorded SimConnect dispatch callbacks (the audit's step 1 overlooked it). `docs/SEAM_AUDIT.md` section 8 (per member, file:line, what stage 2 must record). The audit's staging is inconsistent on this point (8.2).
- Measured: S0 would shrink by 15,527 items (6.9%) / 2.19 MB (5.2%), not by 119.7k / 17.1 MB. Synthetic: -70 feeds. S0 validates and replays as before (stops at seq 10346). New gap noted: `simwatch.user_object_id` (8.2.3).
- Tests `SeamHI32`. Synthetic golden unchanged. No legacy file touched.

### [HARNESS] HI-33 record --tap-internal and the taps tool (2026-12-06, stage 1, commit 3 of 3)
- `BoundaryProxy(taps=, tap_props=)` writes `tap` items (dir `ctl`) for the `RUN_REAL` members; `BoundaryStub(tap=)` reports each replayed answer to `taps.TapChecker`; `engine_hooks.replay_taps`, `taps` command, `record --tap-internal`, header `tap_internal`. New module `wilcoatc/replay/taps.py`. Replay, golden, `Cursor` ignore `tap` items.
- Tests `TapsHI33`. Synthetic golden unchanged; S0 unchanged (no taps: the tool says so, exit 2).
- Stage 1 complete. What it did NOT do (all stage 2, `docs/SEAM_AUDIT.md` section 8.3): every other class-B member, the raw DLL tier, a fake DLL, `simwatch.user_object_id`.


### [HARNESS] Seam stage 1 done (2026-12-06, commits ed6eed1, 472a502, 3eef22d; subagent, verified by the tech lead)
- Verified by the tech lead: HEAD `3eef22d`, 158 tests OK, tree clean, `git diff --stat v2.0.0 HEAD -- wilcoatc ':!wilcoatc/replay'` empty, no trailers.
- HI-31: `weather_for` and `atis_for` are recorded and replayed entry points (a synthetic thread that mimics the panel's `snapshot()`; replays twice identical; fails without the change). The panel's calls now take the unit lock while recording (user-approved). `begin_transmission` / `end_transmission` left as they are (reasons in HI-31).
- HI-32: header `seam` (2 for new recordings; none = seam 1, replay as before). The audit's staging was WRONG at step 1: only `online.enabled` and `simtraffic.has_detailed` can run for real today (-70 feeds in the synthetic flight; 6.9% of S0's items); every other class-B member needs the raw DLL tier (stage 2) because its state is filled by dispatch callbacks nobody records and replay stubs the commands (`boundary.py:125-141`). New gap: `simwatch.user_object_id` (`engine.py:4137,4201-4203,4610`) is filled by a callback (`simaircraft.py:413`) and recorded nowhere; stage 2 must record it. Detail in `docs/SEAM_AUDIT.md` section 8.
- HI-33: `record --tap-internal` and `python -m wilcoatc.replay taps FILE`.
- S0 (seam 1) still stops at seq 10346 (the approaches worker); expected, it predates the fix. Not yet verified on a real recording: the next flight (S0b) on `3eef22d` is that test.
- Recording commit in `RECORDING_GUIDE.md` section 1 is now `3eef22d`.

### [HARNESS] HI-33 removed (2026-12-06, user decision)
- The user ruled: no `--tap-internal` flag of any kind, in any way. Cause of the mistake (tech lead): the tap cross-check was my proposed answer to audit question 3; I took the user's "make this change now" as approval of all three proposed answers and put it in the stage 1 brief. Not approved; removed.
- The code of commit `3eef22d` is reverted (`wilcoatc/replay/boundary.py`, `cli.py`, `engine_hooks.py`, `scenario.py`, `taps.py` deleted, tests `TapsHI33`, `docs/REPLAY_FORMAT.md`); the earlier log entries stay as history. The guide's tap sentence is removed. HI-31 and HI-32 are untouched.
- The stage 2 agent (happy-path MSFS mock) was stopped by the user before it changed anything (clean tree); it will be restarted without any tap work.


- Recording commit in `RECORDING_GUIDE.md` section 1 is now `19477ff` (HI-33 removed; 149 tests).

### [HARNESS] HI-34 happy-path MSFS mock (2026-12-06, stage 2, commit 1 of 3)
- New `wilcoatc/replay/fakemsfs.py`: a fake of the SimConnect wrapper layer (`hSimConnect`, `dll.*`, the message hook) that `SimTraffic`, `SimVehicles`, `SimDoors`, `SimSystems`, `SimServicePoints` and `SimAircraft` already use, so they run unchanged against it. Happy path only (user decision 2026-12-06): every request succeeds at once, a create is answered at the next `pump(now)` with a counter id, a read returns the last value written, the pilot's object id is fixed (1). Latency, refusals, silence, swap failures, the world's other aircraft and MSFS's own ground/model data are NOT reproduced (an unwritten variable reads 0.0). Any other DLL call fails loudly (`FakeMSFSUnsupported`, listed in `.unsupported`).
- Tests `tests/test_replay_fakemsfs.py` (21): each class driven directly, no harness. Nothing is wired into record or replay yet (HI-35). Synthetic golden unchanged; no legacy file touched.
- Unproven against the real SimConnect library: the mock is built from reading the classes, not from a real session.

### [HARNESS] HI-35 seam version 3: the simulator-side classes run for real (2026-12-06, stage 2, commit 2 of 3)
- Header `seam: 3` for new recordings; seam 1 (no field) and seam 2 files replay as before. At seam 3 replay builds the real `SimTraffic`, `SimVehicles`, `SimDoors`, `SimSystems`, `SimServicePoints` and `SimAircraft` bound to the HI-34 mock, runs their commands for real (still compared as `cmd` outputs) and no longer records or serves the members in `engine_hooks.RUN_REAL_3`. `simwatch.user_object_id` is set by the mock (the stage 1 gap). `BoundaryStub(real_commands=, run=RealRun)`, `FakeSource` hands out the mock's session, `Replayer` builds and releases the mock.
- ASSUMPTION: happy path only, every request succeeds at once; latency, refusals and MSFS's own scenery/model data are not reproduced. Stays recorded: `livery_matches`, `livery_of`, `read_position`, `height_above_ground`, `resting_pitch`, `simvehicles.title_for/listed_gsx/discovering`, `servicepoints.points/standing`, `simwatch.count/poll/describe`, `gsx`, all real-data answers. Known gap (needs a user decision): models and swaps depend on the FSLTL table / AI liveries, which replay does not have; a warning is printed. Evidence per member is in the HI-35 row.
- Synthetic flight (traffic on, seed 7, mock as the live simulator): feeds 18,469 -> 17,682 -> 12,962 (seam 1 -> 2 -> 3). S0 estimate: 81,689 of 224,770 items (11.48 of 42.25 MB) are moved feeds. Tests `tests/test_replay_seam3.py`; `SeamHI32` records seam 2 explicitly. Synthetic golden unchanged; no legacy file touched.

### [HARNESS] HI-36 validate says the seam; docs (2026-12-06, stage 2, commit 3 of 3)
- `validate` prints the seam and, for seam 3, the happy-path line. `docs/SEAM_AUDIT.md` section 9 (per-member outcome, measurements, what is not verified) and `docs/REPLAY_FORMAT.md` (seam 3, the mock, the assumption) added. Synthetic golden unchanged; no legacy file touched.

### [HARNESS] Seam stage 2 done (2026-12-06, commits 48b7e6e, 8e53377, 2c38c59; subagent, verified by the tech lead)
- Verified by the tech lead: HEAD `2c38c59`, 181 tests OK, tree clean, legacy diff empty, no trailers, no tap code (`git grep` finds only history entries in docs).
- HI-34 `fakemsfs.py`: happy-path MSFS mock (instant success, counter ids, no latency or refusals, unsupported calls raise). HI-35: seam 3, the simulator-side classes (`simtraffic`, `simvehicles`, `simdoors`, `simsystems`, `servicepoints`, `simwatch` incl. `user_object_id`) run for real in replay against the mock; their `cmd` outputs are still compared. Real-world data (facilities, taxiway layouts, GSX, livery and ground-vehicle enumerations, MSFS-measured values) stays recorded. HI-36: `validate` names the seam and the happy-path assumption. Synthetic flight: feeds 18,469 / 17,682 / 12,962 at seam 1 / 2 / 3; S0 estimate (not re-recorded): 36.3% of items, 27.2% of bytes are feeds of moved members.
- Not verified: the mock against the real SimConnect library or MSFS; any real seam 3 recording; Windows. Open: FSLTL table and AI liveries are not reproduced in replay (replay warns when the recorded FSLTL answer is non-empty).
- Recording commit in `RECORDING_GUIDE.md` section 1 is now `2c38c59`.

- Decision (user, 2026-12-06): accept the FSLTL / AI-livery gap in seam 3 replay. No FSLTL fleet or custom AI livery packs for any recording (added to `RECORDING_GUIDE.md` section 2, step 5). `livery_of` and `livery_matches` stay recorded; `title_of` and the swap members run for real, as the stage 2 agent split them.

- Scenario docs: citations into `wilcoatc/replay/engine_hooks.py` and `replay/cli.py` re-pointed to the current lines (audio=None `engine_hooks.py:1884`, header navdb sha `:1322`, BOUNDARIES `:84-120`, ui emit `:348-351`, re-exec `replay/cli.py:75`). Citations into legacy files are unchanged and still valid (the legacy diff against v2.0.0 is empty). The only commit named as the recording base is `2c38c59` (guide section 1).

### [P0.3] Scenario 0 rehearsal S0b: decisions and doc update (2026-12-06)
- Recording commit is now `1b3b123` (the latest commit). VERIFIED: `git diff --stat 2c38c59 1b3b123 -- wilcoatc tests` is empty, so the code is the harness commit `2c38c59`; the user had `1b3b123` checked out.
- Decision (user): traffic ON in S0b with `traffic.seed: 12345` ("last time we caught a nice set of bugs"). This does not change the rule that W2 and W4 are the traffic scenarios.
- Decision (tech lead, user agreed): do NOT set `PYTHONHASHSEED` by hand in S0b, so it tests the launcher's child process (HI-25) on Windows. Other scenarios keep setting it until S0b shows the launcher works. Fallback: set it and record again.
- Launch mode: `gui` (browser opens); "if it works it works". Command in guide section 5: `record -o recordings\S0\S0b.wreplay.gz -- --config recordings\S0\S0b.yaml gui`. VERIFIED on the Mac only that the arguments parse (`--version` and `gui --help`); not run on Windows.
- Open, user to decide: `weather.online`, `immersion`, `gsx` in S0b (suggestion: weather online and immersion on; AI, network and ADS-B off).
- Docs: `RECORDING_GUIDE.md` (section 1 commit, step 6, section 5 command, S0b config block) and `SCENARIOS.md` (section 0 launch mode, Scenario 0 steps 6 and 10).

- Docs (user request, 2026-12-06): removed prohibitions nobody would act on (traffic debug buttons, "never through an agent", "do not pin the region"); kept the ones with a reason a user could plausibly hit (panel ATIS and briefing buttons, HI-04; config changes after start-up). Settings wording now allows loading the flight plan.

- `docs/scenarios/configs/S0b.yaml` committed (2026-12-06). Until now S0b.yaml existed only as text in the conversation, not as a file. VERIFIED: `Config.load` reads traffic on seed 12345, ADS-B off, LV-SKY, general_aviation, SimBrief load_on_start false, ptt keyboard space, weather online false, immersion off. `S0.yaml` (the first recording's config) is not used by S0b.

- Correction (2026-12-06): the minimal S0b.yaml committed in f538f04 ignored that the user already had `S0.yaml`. S0b is a shakedown on the user's real settings, so the committed config is now `docs/scenarios/configs/S0.yaml` (renamed from S0b.yaml at the user's request; the recording stays `S0b.wreplay.gz`; launch uses `--config recordings\S0\S0.yaml`) and is the user's regular config with four edits: `traffic.seed` 0 -> 12345, `flight.callsign` LVSKY -> LV-SKY, `flight.ifr` false -> true, `flight.profile` airliner -> general_aviation. GSX, online weather and immersion stay on as in S0.yaml (the user's own settings). VERIFIED: `Config.load` reads these values; the diff against S0.yaml is those four lines plus a two-line comment. Not verified: GSX and online weather on a seam 3 replay (S0 itself never replayed past item 10346).

### [P0.3] First rehearsal recording on the fixed harness (2026-12-06)
- Received through the queue (ids 5 and 6): `S0.wreplay.gz` (1,167,158 bytes; 18,625,292 bytes uncompressed, about 16x) and the user's `validate` output. Kept as `recordings/S0/S0.wreplay.gz` (untracked). The older `S0-console.wreplay` is unchanged.
- VERIFIED here: `validate` ok, 83,995 items, complete, `closed by: sigint`, seam 3, source simconnect (footer). Header: `hash_unpinned: false` (PYTHONHASHSEED=0, pinned: the user validated with `--no-reexec` and the variable set, so the launcher child process was NOT tested), python 3.12.10, Windows 11, nav.sqlite sha `89a3f155...` (equal to the baseline), `user_files` empty, traffic enabled with seed 12345.
- NOT as planned: the header config is the user's old settings for the flight (callsign `LVSKY`, profile `airliner`, ifr false, GSX, online weather, immersion on); only `traffic.seed` carries the edit. The committed `S0.yaml` edits (callsign, ifr, profile) were not in the file used. The plan loaded from SimBrief may have replaced the callsign later; not checked.
- HI-25 (launcher child process on Windows) is therefore still unverified. HI-29 `sigint` on Windows IS verified by this footer (a clean stop on Ctrl+C). HI-30 gzip is verified on a real recording.
- Replay: DIVERGES at item 41961, 3 of 3 runs, same place: HI-37. No run reached the end, so the double-replay comparison could not be done. Runs are under `recordings/S0/runs/` (untracked).

- HI-37 narrowed (2026-12-06): see the row. Not a background thread; the invented-traffic queue is the likely difference (empty in replay, non-empty live). Cause of that difference open. The first hypothesis (a background thread) was wrong and is corrected in the HI-37 row.

- HI-37 cause found (2026-12-06): comparison of the recorded `simtraffic.sync` commands with the replay's, by index. 406 identical calls, then the same aircraft with a clock 16.2 s apart; the replay freezes the clock within a unit while the live tick ran seconds (blocking cabin speech on the tick thread). Pinning and the MSFS mock are not what differs first. Fix not made; needs the user's go (harness change, own commit). Details in the HI-37 row. The scratch scripts were in `$TMPDIR` and are not in the repo.

- HI-37 correction (2026-12-06): the 16.2 s in tick 406 was three slow simulator calls (sim_write 9.0 s, state 5.1 s, lvars open_bridge 1.5 s), not speech synthesis; the 22 s speech tick is the one at 659 s. Same mechanism: the replay freezes the clock inside a unit. Typical offset is the tick's own length: median 0.406 s over 951 sync calls, 947 under 1 s, 3 over 5 s.

- HI-37 second cause found (2026-12-06): the mock delivers replies in the same tick as the request, live they arrive after the tick's `confirm`; an invented aircraft therefore joins and is flown one tick earlier in the replay. Experiment with replies delivered at the start of the next tick (scratch only, not in the repo): the S0b replay completes, 1,485 sync calls with equal callsign sets, 27 output blocks differ (float noise, 2 extra radio-power lines, 1 `order` decision for TAM986 at 923.6 s). Uncommitted in the working tree: the clock change (`replay/clock.py`, `replay/core.py`, `tests/test_replay_clock_follow.py`). Nothing else changed.

### [HARNESS] HI-37 clock follows the consumed items (2026-12-06, cause 1 of 2)
- User decision (2026-12-06): use the two fixes on this branch. This is the first: `VirtualClock.advance_to`, `Cursor.observer`, and `core.run` moves the clock to each consumed inbound item's `t` (`replay/clock.py`, `replay/core.py`). Tests `tests/test_replay_clock_follow.py` (5; 3 fail without the `core.py` change). Docs: `REPLAY_FORMAT.md`.
- VERIFIED on the S0b recording (scratch scripts): `now` in the `simtraffic.sync` commands matches the recording within 15 ms (was off by up to 37 s). 186 tests OK. No legacy file touched.
- Not verified on Windows or on a new recording.

### [HARNESS] HI-37 the mock's answers arrive at the start of the next tick (2026-12-06, cause 2 of 2)
- The second fix. `engine_hooks.deliver_replies()` pumps the stand-in simulator once at the start of every tick unit (record with a stand-in, and replay); `_real_run.after` no longer pumps after each command. The replay's `traffic.confirm` therefore no longer sees an aeroplane drawn in the tick that asked for it.
- VERIFIED on the S0b recording (`recordings/S0/S0.wreplay.gz`, written before these fixes): the replay runs to the end (5,748 outbound items), two replays are byte-identical (`cmp`), all 1,485 `simtraffic.sync` calls have the recording's aircraft. Output diff against the recording, after ignoring the `now` argument of sync, the attach repr and the mock's object ids: 27 blocks (34 float-level differences in `motion` and `vertical_rate_fpm` from the 15 ms clock offsets, 2 extra lines 'The radio has power.' at output index 2191, 1 decision difference: TAM986 order `land` in the recording, `handoff` in the replay at 923.6 s). A variant that also pumped after `attach` gave the identical result.
- Tests `tests/test_replay_tick_delivery.py` (3). 189 tests OK. Not verified: against a recording made with these fixes; Windows.
- Open, not investigated: the two extra radio-power lines, the TAM986 order. Comparison rules to decide: object ids, the `now` argument of commands, the attach repr.

### [HARNESS] HI-38 the panel no longer freezes during a long tick (2026-12-06)
- User report: the in-game panel disconnected in the recorded version. Cause and fix in the HI-38 row of `HARNESS_ISSUES.md`. Tests `tests/test_replay_panel_nonblocking.py` (3); with `PANEL_POLLED` emptied the event-loop test fails (the call stays blocked), with the fix it passes. 192 tests OK expected.
- Not verified in MSFS or on Windows. Still open: click handlers on the loop thread that call other entry points.

### [HARNESS] HI-39 tick id and millisecond offset on every item (2026-12-06)
- User decision: use the tick id plus an offset, and keep the timestamps. `Recorder` adds `tk` and `tm` (a finer clock, `perf_counter`, in a real recording; the injected clock otherwise, so replays stay reproducible), `header.time_model`, `footer.ticks`; `validate` prints `ticks:`; `Divergence` messages name the tick; `normalise` ignores `tk`/`tm`. Tests `tests/test_replay_tick_ids.py` (5). 197 tests OK expected.
- Decision made by the tech lead, to be confirmed: the replay clock still follows `t`, not `tk`/`tm`, because the engine saw the quantised monotonic clock; a finer replay clock would show the engine times it never saw.
- Old recordings (no `tk`/`tm`) replay as before.

### [HARNESS] HI-40 evidence of when the simulator's replies arrive (2026-12-06)
- User: include diagnostic data if it would have helped. This is the data the HI-37 investigation lacked. Kind `msfs_reply` (assigned, exception, first_data) from the shared message pump, evidence only. Tests `tests/test_replay_reply_evidence.py` (3). 200 tests OK.
- Not verified: against the real SimConnect library (the wrapper's message layout was read from the code); on Windows. An error while recording the evidence is swallowed so the pump is never disturbed.

### [P0.3] Scenario 0 closed (2026-12-06, user: "this should close scenario 0")
- `docs/scenarios/SCENARIO_LOG.md` created with the S0 entry: decisions (gui, SPACE, LV-SKY, SimBrief from the panel, the queue), what the S0b recording verified and what it did not, and the findings (HI-37 to HI-40). Guide section 1: the recording commit is now `92cc1e4`, 200 tests. `SCENARIOS.md`: launch mode decided.
- Parked branch `replay-observed-channels` at `e637119` (one commit above `92cc1e4`): `docs/REPLAY_CHANNELS_DESIGN.md`, a design note only, nothing built. `brain-migration` does not contain it.
- The S0b recording was not re-recorded: with the fixes it replays to the end twice identically, but it differs from its own recording in 27 output blocks (not investigated), and it has no tick ids or reply evidence. New scenarios will have them.

### [HARNESS] HI-42 the commit in the recording and in the replay (2026-12-06)
- User: the recording should output the commit (hard-coded in the config file), and the replay its own commit. `wilcoatc/replay/commitinfo.py`: git HEAD / branch / dirty, plus the `commit:` line of the config file (unknown top-level keys are ignored by `Config.load`, VERIFIED); header `code_commit`; `record` and `replay` print the commit; `validate` prints it; the replay's output file holds both. Tests `tests/test_replay_commit.py` (9). 209 tests expected.
- Interpretation to confirm: "hard-coded in the config file" is read as a `commit:` line in the scenario's config, compared with git HEAD at record time; where git is missing the config's value is used.
- Verified here: record on a config pinning another commit prints the warning; replay of S0b prints `recorded on commit an unknown commit` (it predates HI-42) and writes `replay_commit` into the output. Not verified on Windows.

- Scenario 0 artefacts (2026-12-06): the S0b recording stays untracked under `recordings/S0/` (user: not in the repo; the sandbox cannot write outside the project folder, so the move out is the user's). `REPLAYED_WITH.txt` there names the commit used to replay: `746c88c` (clean tree), recorded on `1b3b123` (user's word). Scratch replay outputs deleted; `runs/replay1.golden` and `replay2.golden` kept (byte-identical). Guide section 1, the base config block and `configs/S0.yaml` now pin `commit: 746c88c`. `SCENARIO_LOG.md` updated.

### [P0.3] Scenario list condensed to 6 recordings (2026-12-06, user: "commit to this and refactor all scenarios")
- User decisions, in this order: pack scenarios only if they fit one flight (one takeoff, one landing, nothing after a landing); W1's taxi-layout race removed completely (unlikely to be hit); W1's readback cases folded into the G1 ground phase; no first officer in G1 (A1 carries the crew and the interphone gate); the 90 nm arrival (W3) moves to the airliner and merges with A1; add the centre check to Scenario 0.
- Result (`docs/scenarios/SCENARIOS.md` sections 1a and 1b): R1 = G3+G4, R2 = G1, R3 = W7+G2, R4 = W5, R5 = W6, R6 = A1+W3; W2 and W4 later (seed script); G5 deferred; W1 removed. 12 flown scenarios became 6 recordings (about 173 minutes). Old IDs stay as segment names.
- Given up, by design: the taxi-layout "absent" case (H6) and the airliner default cruise level (A1 now files a plan, which overrides it). Both are listed in `SCENARIOS.md` section 6.
- My choices to confirm: the A1+W3 merge uses option 1 (give up the default-level check); R3 asks for the ILS right after the check-in so the approach data is not loaded yet (the controller may skip the unprompted descent); R1 leaves the frequency and rejoins from outside to get from G3 to G4; the G1 facts from the user's reverted commit `1d47dcf` (no Delivery at SAEZ, no ATIS, callsign `LVSKY`) were applied to R2. `LV-SKY` in the Scenario 0 log and `LVSKY` differ.
- Not verified: every merged flight against the code (the segments were joined on paper; the unverified points are marked in SCENARIOS.md 1b and A1). Docs only; no code or test touched.

### [HARNESS] HI-43 a missing recording folder fails clearly (2026-12-07)
- User confirmed the cause (a missing recording folder made `gui` serve the first-run panel with no engine) and asked to `git reset` `brain-migration` to `c961411` and make a quick fix on top. DONE: the branch was reset to `c961411809da6d2f37d3321b36e3c3f5d6f288cb` (hard; the tree was clean); the seven commits above it, all from this session, are kept on branch `brain-migration-before-reset` (`a3df280`): HI-43 (fail-safe start-up), HI-44 (the panel's first poll; its reasoning was wrong for `gui` mode), HI-45 (start-up progress lines), HI-46 (the folder), and three pin updates. NOT in `brain-migration` any more.
- The quick fix: `record` checks the folder first and says so; a failure to open the file is a `RuntimeError`. The harness issue numbers HI-43 to HI-46 of the dropped commits are not used; this one is HI-43. 211 tests OK.

- Recording commit is now `9f6707a` (HI-43, after the reset); guide section 1, the base block and the pins in `configs/S0.yaml` and `configs/R2.yaml` updated. The S0 replay record still says `746c88c`: that is the commit the replay was run on.

### [P0.3] R3 prepared (2026-12-08, user)
- Decisions: R3 is hand flown (no autopilot) and starts 28 nm out on the ILS 13 centreline so there are about 5 minutes for knob work before the Tower handoff; W7's early ILS request is dropped (the "approach data not loaded" answer is a known bug, not to be preserved: it is not covered by any recording and the new core need not reproduce it; this narrows plan item H6 to loaded vs unavailable, by the user's decision); the check-in is natural. Daylight window today: the code's night rule (sun below -6 degrees) starts about 20:25 local at Buenos Aires in December. The taxi layout will be null (known), so the taxi-in is the database route.
- Files: `docs/scenarios/configs/R3.yaml` (R2.yaml with departure empty, destination SABE, cruise 6000), `docs/scenarios/R3_CHECKLIST.txt` (pilot checklist in the format of the user's checklist mod, from a sample the user sent through the queue; the mod itself is not documented here). `SCENARIOS.md` 1a, 1b and sections 6 and 596 updated; README final list updated. The earlier "My choices to confirm" note about R3's early ILS request is superseded.
- Not verified: the go-around wording and altitude; whether Approach asks for a check-in after the go-around handoff; the ILS 13 frequency (not in the nav data); the 90 to 100 kt final speed is an estimate.

### [P0.3] R3 recorded and kept as a test scenario (2026-12-08, user)
- Result: `recordings/R3/R3.wreplay.gz` (untracked, in the project folder: the sandbox cannot write `~/WilcoATC-recordings/R3`). Validates, replays twice byte-identically (194 outbound items) on `29a8ae8` with the S0 `nav.sqlite`; the harness is the same as `9f6707a` (empty diff on `wilcoatc` and `tests`). Entry in `docs/scenarios/SCENARIO_LOG.md`.
- Decision (user): keep R3 as it is, as a golden to use as a test, with its gaps. It covers the Approach vectors and descent, the approach clearance and Tower handoff (second approach), an announced go-around on Tower with its re-vectors and the handoff back to Approach, the landing, and the invented inbound taxi route. It does NOT cover: Tower's clear-runway clearance on a normal approach, the clearance after a go-around (`re_established`), the unprompted Tower clearance, or the occupied-runway clearance. Those go to R3b if flown, R6 and R1 (reply to a call), and W4 (unprompted and occupied: W4 is now described as covering them). R3b is not scheduled.
- Findings: `docs/scenarios/SCENARIOS.md` section 9, "Learnings on WilcoATC behaviour", as GIVEN/WHEN/THEN with the recording time, the code path and a status (L1 to L22). Notable: arrival headings are geometry to the selected runway's true line spoken in magnetic, with no fixes and no IAF (L3); the approach clearance and the handoff belong to the runway ATC picked, not the one flown (L5); the arrival watch only works the station the radio is tuned to (L6); three parser gaps ("Establish", "request clearance to land", "request go around") and a heading readback misread (L11, L12, L13, L16); the `decision landing_clearance` row is written for the unprompted and occupied paths only, never for a reply to a call (L8).
- Corrections to the scenario docs made in this step: the verify lines of R3, G2 and W7 no longer expect a `decision landing_clearance` row for an ordinary reply-path clearance; the R3 headings are magnetic (the nav data's 124 is true, the ILS 13 course is about 133 magnetic); the R3 start is 28 nm out in the doc, though the flight started 18 nm out. The G3, G4 and A1 verify lines that expect that row were not changed: their clearances may be the unprompted kind, which does write it (UNVERIFIED).
- The parser gaps and the stuck runway are today's behaviour and are in the golden. They are for the user to decide on, not fixes: the new core must reproduce them or the decision to change them must be made explicitly (Phase 6.2).
- Open: whether to fly R3b; where the recording should live (`mv` to `~/WilcoATC-recordings/R3`); whether `origin/brain-migration` (still at `2684d78`, on the line dropped by the reset) should be force-pushed over by the local branch (nothing pushed).

### [HARNESS] HI-44 replay a lost simulator mid-run (2026-12-09, user: the smallest, naivest fix)
- Found by R3b (`recordings/R3b/R3b.wreplay.gz`, untracked; 180,160 items, 3,538 ticks): the user closed MSFS before stopping the recorder, so the SimConnect link dropped at tick 3495 and the engine swapped to a `ManualSource` (`engine.py:1342-1377`). The recording is intact (the upload was complete and byte-identical to the server's copy, gzip and the footer check out), but replay stopped with `Divergence` at tick 3496 because it never served the replacement source.
- Fix: six lines in `wilcoatc/replay/engine_hooks.py`: after the engine is built, `ManualSource` in the engine module returns a recorded-state source. Result: R3b replays to the end (253 outbound items), twice, byte-identical; R3 unchanged (194 items; only the header's `dirty` flag differs, since the tree is dirty); 211 tests OK (1 skipped). NOT committed (user: no commit until told).
- Limits, all written next to the code and in `docs/HARNESS_ISSUES.md` HI-44: a name-level patch for the rest of the run; `update()` ignored; post-swap writes and any reconnect untested; no unit test.
- Found on the way, NOT caused by it: S0 diverges at seq 61890 (HARNESS_ISSUES HI-45). Investigated 2026-12-09 and 2026-12-10: deterministic; the same on a clean worktree at `746c88c`, where the log says it replayed to the end on 2026-12-06; independent of load, time zone and this fix; file, nav database and venv unchanged. Cause unknown. User decision (2026-12-10): record it and stop; S0 is not a working golden, and the plan's replay checks use R2, R3 and R3b.
- Consequences to settle when committing: the recording commit in the guide moves to the new commit; R2, R3 and R3b are to be replayed again on it; the R3b entry in `SCENARIO_LOG.md` is not written yet.
