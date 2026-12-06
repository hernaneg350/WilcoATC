# wilcoatc-replay format, version 1

Status: both layers are implemented (`wilcoatc/replay/`) and tested with
`tests/test_replay_core.py` (stdlib only) and `tests/test_replay_engine.py`
(drives the real, unchanged engine headlessly; needs the engine's own
dependencies and is skipped without them). **Never run against a real
simulator or on Windows**; see "Verified / not verified" at the end.

## SCOPE (read this)
SimConnect is recorded at two tiers but replayed at one.
* Replay-grade: the wrapper seam (state frames, simvars, events, writes) and
  public methods of the SimFacilities/SimGround/SimApproaches/SimRunways/
  SimTraffic/... classes (`feed` in, `cmd` out).
* Evidence only in v1: raw ctypes DLL calls (`raw_out`) and dispatch payloads
  (`raw_in`). Their item shapes are final (see `rawdll.py` docstring), so a
  later DLL-level fake can replay them with no format change.

## File
JSON Lines, UTF-8, `\n`. Line 1 header, then items, then a footer.
* header: `{"type":"header","format":"wilcoatc-replay","version":1,
  "wall_start","mono_start","utc_offset_s","serialize", ...}`; `seam` (engine
  recordings, HI-32, HI-35): 3 = the simulator-side classes (`engine_hooks.RUN_REAL_3`)
  also run for real in replay against the happy-path MSFS mock and their answers are
  not recorded (their commands still are, as `cmd`); 2 = only the members of
  `engine_hooks.RUN_REAL` are not recorded and replay runs them for real; absent or 1 =
  every boundary member is a recorded answer and replay serves it (the original
  behaviour, kept for old files); the engine layer
  adds `code_commit` (HI-42: `git` = the checkout's HEAD, branch and `dirty` (tracked files changed), `config` = the `commit:` line of the config file the recording was started with, `match` = whether they agree; the recorder prints `recording on commit ...` and warns on a mismatch), config (api key redacted), plan/route, nav.sqlite sha256, seeds,
  PYTHONHASHSEED status (`hash_unpinned` flag), initial state, versions.
* item: `{"seq","t","tw","tk","tm","dir","kind", ...}`; `seq` is gap-free from 0 and file
  order is seq order; `t`/`tw` are monotonic/wall seconds since start; `tk`/`tm` (HI-39, new, optional) are the ordinal of the last `tick` unit begun (0 before the first) and the milliseconds since it began, from a finer clock than `t` in a real recording (`header.time_model`). `time.monotonic` on Windows moves in steps of about 15.6 ms (in the S0b recording the smallest step between two different `t` values is 15 to 16 ms), so `t` cannot tell apart items a few ms apart; `tm` can. Replay still sets its clock from `t`, because `t` is what the engine's own `time.monotonic()` returned; `tk`/`tm` are for ordering and diagnostics (divergence messages name the tick) and are ignored by goldens;
  `dir` is `in` (engine receives), `out` (engine emits) or `ctl`.
  `overlap:[unit ids]` marks an item captured while another thread's unit was
  open (only with `--no-serialize`). `amb:true` (engine recordings only, new,
  optional, so older files are unchanged) marks an item emitted by a thread
  with no unit open (panel, push-to-talk, SimConnect callback). It stays in the
  file as evidence; replay does not wait for it (inbound) and `normalise`
  leaves it out of the golden (outbound); `inspect` lists it as ambient.
* footer: `{"type":"footer","items":N,"sha256":...,"ticks":N,"closed_by":...}`; `ticks` (HI-39) is the number of tick units; `closed_by` (HI-29) says how the recorder ended: `quit`, `sigint`, `sigterm`, `sigbreak`, `console_close`, `logoff`, `shutdown`, `stop_file`, `atexit`, `error`, or `finalize` (a truncated file closed by `python -m wilcoatc.replay finalize`, into a new file). A footer without it was not written by the recorder (hand-made or older format); `validate` says so. sha256 over the item
  lines. Missing footer = truncated (readable, reported incomplete). Optional
  extra keys (engine recordings): `source_kind_final`, `sim_attached_final` (the
  source held at close; the header's `source_kind`/`sim_attached` are the
  INITIAL source, which replay builds its first source from; HI-26).
* Values are codec-encoded (`codec.py`): `$t` tuple, `$s` set, `$b` bytes hex,
  `$d` non-string-key dict, `$dc` dataclass, `$e` enum, `$f` nan/inf, `$o` (new, only in
  results of boundary queries) an instance of a plain wilcoatc class as `{$o: class, d: attributes}`,
  e.g. `atc.ground.GroundLayout`.

## Kinds
in: `unit_begin` (driver: `tick`, `handle_text`, `handle_transmission`,
`worker:<thread name>` (`worker:Engine._handle_transmission`, the thread
`end_transmission` starts for a spoken call, is replayed as
`handle_transmission` and carries `seconds`, `sample_rate`), or an entry point: `begin_session`, `set_radio`, ...),
`state`, `simvar`, `feed`, `pilot_text`, `stt`, `raw_in`, and `msfs_reply` (HI-40: evidence only, like `raw_in`, never delivered or waited for; `what` is `assigned` with `request` and `object`, `exception` with `exception` and `send`, or `first_data` with `request` and `object`: when the simulator's replies reached the program, with `tk`/`tm` saying in which tick and how far into it; not the routine readings or frames; recorded from the shared message pump's first reader, so it stops if that reader is detached).
out: `tx`, `ui`, `radio_log`, `cmd`, `sim_write`, `raw_out`, `entry_exc` (`{name, exc}`: an outermost entry point raised; replay re-creates it and carries on). ctl: `unit_end`.

Shapes added by the engine layer:
* `unit_begin` of an entry point: `{name, args, kwargs}` (codec-encoded).
* `pilot_text`: `{text, language, speaker, confidence, mhz}` (inside a
  `handle_text` unit; nested calls, e.g. from the STT path, are not items).
* `stt`: `{text, confidence, language, language_confidence, duration_s}`.
* `state`: `{src, full, ts, f}`; `f` is the changed AircraftState fields only
  (all of them when `full`), `ts` the original `state.timestamp` as seconds
  since `mono_start`. Replay rebuilds `timestamp = mono_start + ts`.
* `simvar`: `{attribute, value}` (`read_now`). `sim_write`: `{call, args,
  kwargs, ret|exc}` for set_com/swap_com/set_squawk/pushback/connect/close.
* `tx`: `{text, station{ident,position,mhz,facility,callsign}, atis,
  language}`. `ui`: `{ev, text, speaker, key, action, params}`. `radio_log`:
  `{rk, fields}`. `feed`/`cmd`: `{o, m, args, kwargs, result|exc}` (also `o=synth m=speak|speaks|cast` (speak: result `{n, rate, voice_key, speaker, duration_s}`, the audio's length, never the audio), `o=announcements m=load` (length and rate of the pilot's file), `o=simbrief m=fetch`, args `[user]`, result the plan dataclass or `exc`; and `o=simfixes m=resolve`, args `[ident, region, kind]`, result `(lat, lon)` or null: the `.pln` fix resolver); `m` starting
  with `@` is a property read (player/cabin/microphone status are these).
* Anything that happens *inside* a recorded boundary call or source call is
  part of that call: no separate `tx`/`ui`/`sim_write`/`feed`/`cmd` is recorded for it, and
  replay (which answers the call from the recording and never runs it) does
  not produce one. Example: `gsx.start_pushback` calls `source.pushback`.

Replay of `start` (new): `Engine.start` is an entry point. Replay runs the real
method, with these replaced for the duration of the run: `SimConnectSource`
(fake: `connect`/`close` answered from the recorded `sim_write`, frames from the
recorded `state` items), `PushToTalk`/`JoystickPushToTalk` (inert), the ADS-B
feed thread's `start` (inert), `groundvehicles.enumerate_simobjects` (empty),
`lvars.open_bridge` and `fsltl.load_installed` (served from `feed lvars/open_bridge`,
`feed fsltl/load_installed` and `feed fsltl/has_livery`), and the runway cache
(`feed runway_cache/load`, `cmd runway_cache/save`). Header gains `user_files`
(override files present in the data root, with sha256; optional).

## Ordering and causality
One leaf lock + counter orders every item (`recorder.py`). With
serialization on (default) an RLock makes each unit atomic, so capture order
is causal order; otherwise overlaps are flagged and replay marks the result
`ordering_ambiguous`. Lock order: unit lock, SimConnect lock, recorder lock.

## Replay
Lockstep and single-threaded (`core.py`): inbound items delivered in seq order,
virtual clock set to each driver item's `t` (the start of a unit) and moved forward to the `t` of every inbound item the engine consumes inside it (HI-37), answers served strictly in order; a
mismatch raises `Divergence`. Outbound items are compared afterwards.

### Seam 3 and the MSFS mock (HI-34, HI-35)
At seam 3 replay builds the real `SimTraffic`, `SimVehicles`, `SimDoors`,
`SimSystems`, `SimServicePoints` and `SimAircraft` and binds them to
`wilcoatc/replay/fakemsfs.py`, a fake of the SimConnect wrapper layer they use.
**The mock is happy path only: every request succeeds instantly.** An AI create
request is answered with a fresh object id from a counter, **delivered at the start of the next tick, never inside the command that asked** (`engine_hooks.deliver_replies`, HI-37; live, MSFS's reply reached the program after the asking tick had gone on), moves, sets,
events and removals are accepted, a read returns the last value written (0.0 if
never written), the pilot's own object id is a fixed value, door and engine/light
events change their variable at once. Not reproduced: latency, refusals,
silence, swap failures, other aircraft in the world, MSFS's own ground altitude
and model data. A live recording in which MSFS was slow or refused something can
therefore replay differently. The commands of these classes are recorded as
outputs and compared as before; the members listed in `engine_hooks.RUN_REAL_3`
are not recorded. What stays recorded and why is in `docs/SEAM_AUDIT.md`
section 9. Unproven: the mock has never met the real SimConnect library.
`validate` prints the seam and, for seam 3, a line saying so.

`replay` prints `replaying on commit ...` and `recorded on commit ...` and notes when they differ; the output file (`-o`) starts with a line holding `replay_commit` and `recorded_commit`; `validate` prints `recorded on commit ...` (HI-42).

## Golden workflow
`python -m wilcoatc.replay diff RUN GOLDEN` (read-only, exit 1 on change),
`... approve RUN GOLDEN` (keeps `GOLDEN.prev`). A golden is the normalised
outbound stream (timestamps, session ids, thread names stripped; floats
rounded to 3 places).

## Behaviour changes when recording/replay is enabled
1. unit lock: each tick, entry-point call, pilot call and worker body is
   atomic (`--no-serialize` disables it; overlaps are then only flagged); the panel's polled reads (`weather_for`, `atis_for`) do not wait for it on the event-loop thread (HI-38);
2. `hash()` shim in atc.traffic and atc.live (process-independent hash);
3. randomness: global `random` seeded from a fresh recorded seed; an unseeded
   `random.Random()` in atc.centre_traffic / atc.traffic / atc.handling gets a
   seed derived from it and the construction order (so a `traffic.seed` of 0
   no longer means "fresh each session"; the user's config is not modified);
4. `threading` inside `wilcoatc.engine` only is a proxy whose `Thread` wraps
   each worker body in a unit (the situation loop is excluded);
5. proxies replace `engine.facilities, simground, simapproaches, simrunways,
   simtraffic, simvehicles, simdoors, simsystems, servicepoints, simwatch, gsx,
   online, weather_provider, announcements, player, cabin, microphone`, and a recording wrapper stands in for `engine.synth` (replay: `FakeSynth` serves the recorded lengths), the LLM provider and
   `recognizer.transcribe`; `brain.ground` and `crew.player` are re-pointed, and any other holder of a
   replaced object that is reachable from the engine is found by identity and re-pointed too;
6. class-level wrappers on Engine (speak, emit, handle_text,
   _handle_transmission, _one_tick, stop, the entry points, `__init__`),
   `RadioLog.write` (only for `logs.RADIO`), `integrations.fixes.SimFixes` (record: wrapped; replay: served),
   and in replay `engine.SimConnectSource` (a fake: replay never reaches a simulator), and SimConnectSource/ManualSource
   (read, read_now, set_com, swap_com, set_squawk, pushback, connect, close);
7. `Engine.start` is a unit and `Engine._use_runway_cache` is wrapped (record) so the
   runway cache is a boundary; `integrations.simbrief.fetch`, `integrations.fixes.SimFixes`,
   `integrations.lvars.open_bridge` and `integrations.fsltl.load_installed` are wrapped (record) and
   served (replay);
8. CLI replay re-execs with PYTHONHASHSEED=0 (`--no-reexec` disables).
All are removed again by the undo function; with the recorder off none is
installed and nothing imports the package.

## Commands
```
python -m wilcoatc.replay record -o session.wreplay -- <app args>
python -m wilcoatc.replay replay session.wreplay [--navdb nav.sqlite] [--golden G] [-o RUN]
python -m wilcoatc.replay synth -o s.wreplay --navdb-out n.sqlite   # synthetic flight
python -m wilcoatc.replay validate|inspect FILE
python -m wilcoatc.replay diff RUN GOLDEN      # exit 1 if different
python -m wilcoatc.replay approve RUN GOLDEN   # keeps GOLDEN.prev
```
`record` creates the file when the first `Engine` finishes `__init__` (its
header needs the config) and says on exit if no Engine was ever created.
`replay` copies the nav database into a throwaway `WILCOATC_DATA` (the engine
writes nav.sqlite, navdata/localdata.py:144) and never touches the original;
it warns when the database's sha256 differs from the header's.

## The synthetic scenario (`scenario.py`, `fixture.py`)
Two fictional US airports (KTST, KDST) written as CSVs and built with the real
`navdata.build.build`. The engine is driven headlessly through `ManualSource`
under a virtual clock and fixed seed: ATIS, IFR clearance, pushback, taxi,
tower, takeoff, departure, a spoken (STT) call, a frequency swap. It exercises
87 units, including four real worker threads (taxi and approach reads) and the
boundary queries they make. Stored golden: `tests/golden/ktst_ifr_departure.golden`
(59 outbound items).

### What the synthetic golden does not prove
It locks in today's behaviour, bugs included. Examples visible in it that look
questionable and were NOT investigated: ground says "runway 9 ... hold short
of runway 27" (opposite end of the same runway); clearance delivery answers a
full readback with "negative, climb and maintain eight thousand, read back";
tower repeats "read back the frequency" twice. They may be correct for the
engine's rules, wrong, or artefacts of the synthetic data (the first
transmission, "you have entered runway niner without a clearance", was a
scenario bug, fixed by placing the aircraft on a ramp). Treat a diff as "the
behaviour changed", not "it became wrong".

## Verified / not verified
Verified by running (72 tests pass under unittest and under pytest on Python
3.13.5 with the engine deps; on the system Python 3.9.6, which lacks them, the
43 stdlib-layer tests pass and the 29 engine tests are skipped):
* record then replay of the synthetic flight gives an identical outbound
  stream (59 items), identical across PYTHONHASHSEED values, independent of the
  real clock (tested by skewing `time.time`/`monotonic` by 9e6 s) and across
  two separate recordings;
* the golden detects a change (a one-phrase mutation of phraseology gave a
  one-block diff); an edited pilot call changes the output; a deleted state
  frame raises `Divergence` even though the engine's own `except Exception`
  blocks would swallow it (failures are collected on the cursor and re-raised);
* hooks, the threading proxy, the random proxy and the hash shim are removed
  again; the engine imports no torch/audio libraries; the launcher wiring
  (`record -o F -- args`) works around a stand-in CLI main.

NOT verified, and known gaps:
* **No real SimConnect, no Windows, no real audio.** `SimConnectSource` is
  wrapped with the same generic code as `ManualSource` but never exercised;
  neither are the real `RadioPlayer`/`CabinPlayer`/`MicrophoneCapture`,
  recogniser or provider objects (they are replaced by fakes in the synthetic
  runs; only their proxy code paths are shared).
* The boundary classification (which methods are queries, commands or props)
  was made from reading signatures in integrations/*. Since HI-12 every wired
  object is exercised on a real disabled object (record, then stub), but the
  payloads of a RUNNING simulator for simtraffic, simvehicles, simdoors,
  simsystems, servicepoints are not: the first recording is that test. The
  DLL-driven callbacks into them (`on_read`, `on_frame`, `on_assigned`, ...) and
  the DispatchProc payloads (`raw_in`) are evidence only: a callback from
  SimConnect into the engine is not replayed (see below: assessed, HI-06).
* Commands whose real implementation calls back into the engine (for example
  `simtraffic.sync` firing `on_swapped`) are stubbed in replay, so that
  callback's effect on engine state is not reproduced. Checked (HI-06): the
  only engine callbacks, `_model_swapped` and `_model_removed`, call
  `simdoors.carry/forget`, so their only effect is inside a boundary object.
  A boundary call nested in another is no longer recorded.
* Work done by a panel, push-to-talk or SimConnect thread outside any unit is
  recorded flagged `amb` and not replayed. If such a call changes engine state
  that later decisions use (HI-04: panel actions that are not entry points) the
  replay will not have that change.
  Since HI-31 `Engine.weather_for` and `Engine.atis_for` are entry points (units
  with their arguments), so the panel's `snapshot()` is no longer such a case
  for recordings made after that change; older recordings still have those calls
  as `amb` items.
* Aliases of a boundary object are re-pointed by an identity scan of the
  engine and the wilcoatc objects reachable from it (3 levels, one level of
  list/tuple/dict values, bound methods). A reference held inside a closure or
  a `functools.partial` is not found; the engine has none for these objects.
* `--no-serialize` recordings are flagged but strict replay of one is not
  promised (a worker's items can interleave with a tick's answers).
* The scenario never turns on LLM, online weather, ADS-B, VATSIM, or invented
  traffic, so the hash() shim and the derived-seed Random proxy are installed
  and unit-tested but not shown to matter in a replay. The recording header's
  `hash_unpinned` is true for a normal record (only replay pins
  PYTHONHASHSEED=0); run the app with PYTHONHASHSEED=0 to record a pinned one.
* Inside a unit the clock moves only when an inbound item is consumed (HI-37), to that item's `t`; the time spent between two items is not reproduced (typically under 15 ms). Timestamps are quantised to 1 microsecond; float comparison of answers uses
  a 1e-5 tolerance (`core._close`).
* Windows: the code uses only stdlib, `open(..., newline="\n")` and atexit; the
  `os.execve` re-exec in `cli.py` is replay-only and unverified there.

## Run the tests
`python -m unittest discover -s tests -t .` (engine tests need numpy, PyYAML,
ruamel.yaml, requests, rich, scipy; pytest also works).
