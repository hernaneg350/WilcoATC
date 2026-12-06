# Seam audit: what the record/replay harness treats as a boundary (branch `brain-migration`, 2026-12-06)

Read-only audit. Facts carry file:line or the command that produced them; recommendations are marked **REC**; anything unproven is **UNVERIFIED**.
S0 = `recordings/S0/S0-console.wreplay` (224,770 items, 42,253,927 B, 2,684 s, 2,490 ticks, Windows, real MSFS). Numbers below come from streaming scripts over it (`$TMPDIR/stat2.py`, `amb.py`, `tr.py`).
Classes: **A** truly external (record), **B** internal bookkeeping (run for real), **C** mixed (split), **D** looks like a read, has engine side effects (replay as an entry).

## 1. Summary and recommendation
1. Of 208,937 `feed` items in S0, 205,597 (98.40%) repeat the previous answer for the same (object, method, args). By class: B 119.7k items / 17.1 MB, devices 85.3k / 10.8 MB (only 489 value changes), `gsx.poll` 2.0k / 4.8 MB, `simwatch.poll` 1.8k / 2.3 MB (580 changes), real external answers < 200 items.
2. The harness's boundary is one level too high: it wraps WilcoATC's own classes (`SimTraffic`, `SimVehicles`, `SimDoors`, ...) and records their answers, although those answers are dicts/sets that the engine itself fills (aitraffic.py:803-837). The real crossings are the SimConnect dispatch messages and DLL calls under them, files, `requests`/`urlopen`, device completion, the clock.
3. Your direction (1) is feasible and well supported: every wrapped integration class is injectable at one low point (`ask_facility`, `opener=`, `bridge.read`, `self._dll.*`, `requests.get`), and the decode/decision code above those points is pure.
4. The lower raw tier already exists as a format (`raw_out`/`raw_in`, rawdll.py) but is NOT installed by the recorder (no call in engine_hooks.py; S0 has 0 raw items) and covers only the wrapper's DLL (`sim.serial.locked`), not the five private `ctypes.WinDLL` sessions (facilities.py:195, taxiways.py:165, groundvehicles.py:~470).
5. Direction (2) (timeline + query answerer) fits: device flags, `simwatch`, `gsx` lvars, METAR text, online feed, state frames. It does NOT fit: `ask_facility`/`simbrief`/LLM/STT/TTS (keyed one-shot responses), object-id assignment and refusals (event queue keyed by callsign/title), `AIRemoveObject` etc. (outputs).
6. The traffic model needs the SimConnect inbound messages (`AssignedObjectId`, `Exception`, 1 Hz read-back `SimObjectData`, door/systems readings), keyed by what was asked (callsign+title), delivered at recorded virtual time between ticks. With those, `has/failed/titles/levels/target_level/swapping/object_id` fill themselves.
7. `player.busy` / `cabin.busy` / `microphone.recording` are effect-completion state (H5). Real external events: `sd.play(...,blocking=True)` returning (io.py:480), `sd.OutputStream` finishing (io.py:782), PTT key/joystick/HTTP down-up (io.py:252-266). Everything else (queue, `_playing`, stall timer, `recording_for`) is bookkeeping.
8. The ambient panel thread is the main remaining hole: `snapshot()` (server.py:1993) calls `weather_for` (2015) and `atis_for` (2025) which write engine caches and start workers (engine.py:1905-1990, 2051 -> 3792). S0 has 52,866 `amb` items, all skipped in replay (core.py:73-76). These two methods must be recorded as entries (class D), not answered.
9. Expected A-only inbound recording for S0: about 10k items and 2.3-3 MB (5-7% of today) plus the new lowest-level traffic read-backs (UNVERIFIED, estimated <= 0.5 MB); outputs kept for the golden add ~5.7 MB unless stored as digests.
10. **REC**: do it in two steps: (a) keep today's seam but tap-and-run-for-real class B (drop B feeds, keep `cmd` as outputs), add `weather_for`/`atis_for`/`begin_transmission`/`end_transmission` as units; (b) move to the lowest seam per object, recording DLL-level inbound messages with time and outbound calls as evidence.
11. **REC**: do not add a polling sampler on the engine's SimConnect session (it shares `serial.LOCK` and the wrapper's request cache); tap the dispatch the engine already receives. A sampler is acceptable only for files/METAR/devices it reads without calling engine code.
12. Biggest risks: decisions that count external reads or race them (section 6), the quantisation of virtual time to unit start (time is frozen inside a unit), and the Windows-only parts nobody has run here (section 7).

## 2. Classification
`rep` = share of S0 items repeating the previous answer for the same args. `n/bytes` from S0 `feed`/`cmd` items (amb = emitted outside any unit). Evidence = file:line of the implementation.

### 2.1 Engine-level boundaries (engine_hooks.py:78-114 BOUNDARIES, 118-122 DEVICES)
| member | cls | what it reads / who writes it / where the real crossing is | S0 n / bytes / rep |
|---|---|---|---|
| facilities.available (prop) | B | `_handle is not None and not _failed` (facilities.py:181); written by open() | 2001 / 255 KB / 100% |
| facilities.open / close (cmd) | A | own `ctypes.WinDLL` + `SimConnect_Open` (facilities.py:195-209); real crossing = DLL | 1 / - |
| facilities.frequencies | C | `_cache` dict (B) + `_ask` loop `SimConnect_RequestFacilityData`/`GetNextDispatch` with `time.monotonic` deadline (facilities.py:242-292) (A, keyed by icao) | 0 |
| simground.layout | C | cache dict + `ask_facility` (taxiways.py:126-147,149) + pure `decode`; seam = `ask_facility` returns `dict[int,list[bytes]]|None` | 3 / 380 B |
| simapproaches.approaches | C | same, approaches.py:88-103 | 3 / 402 B |
| simrunways.for_airport / patterns | C | `_ask` injected (runways.py:297,302-345) -> `ask_facility`; extras merged by pure `merge_extras` | 3+3 / 783 B |
| simfixes.resolve (engine_hooks.py:802) | C | cache + `ask_facility` (fixes.py:~38-70) | 0 in S0 |
| simtraffic: available, count, refused, has, failed, title_of, level_of, swapping, target_level, has_detailed, livery_matches, livery_of, objects_of, object_id, read_position, height_above_ground, resting_pitch, drawing, describe | B | pure reads of its own dicts/sets (`_objects`,`_failed`,`_titles`,`_levels`,`_swapping`,`_swap_pending`,`_drawn`,`_bad_titles`,`liveries`,`lod_models`) (aitraffic.py:772-991). Writers: `sync`/`_create`/`_reskin` (engine call) and `on_assigned`/`on_refused`/`on_read`/`on_frame` (SimConnect pump thread, aitraffic.py:1061-1111,1477,1588,1732,1776) | has 29862/4.4 MB/99.9% (24977 amb); target_level 9710/1.4 MB; objects_of 4861; has_detailed 4861; swapping 4849; @drawing 4002; @refused 2001; failed 12; object_id 6 |
| simtraffic.attach (cmd) | A | `AddToDataDefinition`, `MapClientEventToSimEvent`, `SubscribeToSystemEvent` on the live DLL (aitraffic.py:993-1030,1032-1059) | 1 |
| simtraffic.sync (cmd) | D | engine -> `AICreateNonATCAircraft(_EX1)`, `SetDataOnSimObject`, `AIRemoveObject`, `TransmitClientEvent`, `RequestDataOnSimObject` (aitraffic.py:1141-1270,1372-1480,1684-1730). It is an OUTPUT to compare, never an answer | 2001 / 4.18 MB (args = positions) |
| simvehicles: available, refused, count, has, smooth, rates, raised, describe | B | own dicts (groundvehicles.py:627-641,1129,1243,1332) | title_for 32016 / 4.9 MB / 100% |
| simvehicles.title_for, listed_gsx, discovering | C | `titles`/`_listed` filled by the discovery worker (`enumerate_simobjects`, own DLL session, groundvehicles.py:459-521,724-750) minus `_bad_titles` from refusals; `discovering` = thread liveness + clock (752-758) | (in the 32016 above) |
| simvehicles.sync/attach/detach/set_prefer_gsx | D / A / A / B | as simtraffic (sync 837); set_prefer_gsx only mutates own state (986) | sync 2001 / 268 KB |
| simdoors: available, is_the_pilot, can_push, moving, open_now, phase, plan, describe | B | `_plans` (doors.py:282-292,385,619-668), filled by `sync/register/want` (engine) and `on_reading` (dispatch `SimObjectData` for a `RequestDataOnSimObject` ONCE, doors.py:551-590) | can_push 4855 / 634 KB / 99.8%; @available 2001 |
| simdoors register/want/forget/carry/tick (cmds) | B | pure state mutators; `tick` is called by `sync` (doors.py:471-499). Not crossings | 0 in S0 (only sync/attach) |
| simdoors.sync / attach | D / A | sync -> `TransmitClientEvent` toggles (doors.py:471,~600); attach -> DLL | 2001 / 262 KB |
| simsystems: available, is_the_pilot, plan, describe | B | systems.py:118,189,301; readings via `on_reading` (292) | @available 2001 |
| simsystems.sync/attach | D / A | systems.py:196,224,276 | sync 2001 / 1.04 MB |
| servicepoints.available/points/standing | B | `_by_title`,`_standing` filled by `on_reading` (servicepoints.py:60,124,129,163) | @available 2001 |
| servicepoints.ask / attach | A out | `RequestDataOnSimObject` ONCE (134-160) | 1 |
| simwatch.available/count/describe | B | simaircraft.py:304-310,463 | 1 |
| simwatch.poll | C | clock gate + `RequestDataOnSimObjectType` out (request, 425); returns `_seen` filled by dispatch `on_aircraft` (376); staleness by `time.monotonic` (443-460). The world's AI aircraft = external | 1823 / 2.31 MB / 68%; 580 changes |
| gsx.state, notice, asking, changed | B | own fields (gsx.py:647-657,682) | changed 2001, notice 2001 |
| gsx.can_ask | C | `bridge.can_write` (A) + `menu_file()` filesystem glob under `%APPDATA%` (gsx.py:415-440,518-530) | 0 in S0 |
| gsx.poll | C+D | `bridge.read(LVARS)` (A: MobiFlight client data / file, lvars.py:129,621) + `menu_now()` file read in `_advance` (gsx.py:442,585-634) + `bridge.write` menu choice (A out) + pure `interpret`/`from_aircraft` | 2001 / 4.76 MB (args = whole AircraftState) / 0% by args, 44.5% by method |
| gsx.request / start_pushback | D | menu walk + `bridge.write` / `source.pushback` (gsx.py:532-583) | 0 |
| online.enabled | B | `provider in PROVIDERS` from config (network.py:229) | 10666 / 1.5 MB / 100% (8665 amb) |
| online.controllers, error, age_s, known, working, atis_for, at, on_frequency | C | read `_controllers` under lock (network.py:233-250,306-380); filled by `_fetch` worker (`urlopen`, 274-299 = A network); age_s/known use `time.monotonic` | on_frequency 4 / 673 B |
| online.poll / refresh | D | starts thread `WilcoATC-network`, reads clock (network.py:255-272) | 0 in S0 (provider none) |
| weather_provider.metar / nearest_metar | C+D | `time.time`, `_memory`, `_failed`, `_inflight` (B); starts a worker thread when `wait=False` (D, metar.py:246-315); real crossings: `requests.get` (317-323), cache file read at `__init__` (224) and write (240); `nearest_metar` also reads navdb (local sqlite, B) | metar 45 (40 amb) / 30.6 KB / 0% (age_s differs each call) |
| announcements.pick/available/count/airlines/forget | C | `_maybe_scan` walks the user's folders (A filesystem) every `RESCAN_S` on `time.monotonic` (announcements.py:243-251,255+) | 10 (all amb) |
| announcements.load (engine_hooks.py:756) | A | `crew.load_recording` reads a user file (crew.py:1875) | 0 |
| runway_cache.load/age_days/save | C | json files + `clock=time.time` bound at def time (runway_cache.py:~40): in a real run it can bypass VirtualClock (UNVERIFIED) | load 3 / 381 B |
| player.@busy | C | `_playing.is_set() or not queue.empty()` (io.py:444); set/cleared by player thread around `sd.play` (463-491) | 34630 / 4.3 MB / 99.8% (9533 amb); 64 changes |
| cabin.@busy, @ducked | C | `queue` + `_playing` + stall timer on `time.monotonic` (io.py:664-690); `ducked` is WRITTEN by the engine (engine.py:3505) | busy 18401 / 2.2 MB; 34 changes |
| microphone.@recording, @recording_for | C | `_recording` set by start()/stop()/abandon() (io.py:72-160); `recording_for = monotonic - _opened_at` (77-85) | 29755 / 4.0 MB (9640 amb), 108 changes; recording_for 2490, 283 changes |

### 2.2 Objects wrapped outside BOUNDARIES (engine_hooks.py)
| object.member | cls | evidence / real crossing | S0 |
|---|---|---|---|
| synth.speak / speaks / cast (697-753) | C | local TTS model and voice files; result recorded as audio LENGTH only (`_transmission_info`); the true crossing is the model/voice files + CPU, not a process boundary, but non-portable | 50+1 / 17 KB |
| recognizer.transcribe (591-598) | A | mic audio -> STT model; input audio is not recorded (only text) | 10 stt |
| provider.classify/available (583-586) | A | `requests.post` to the LLM host (llm/providers.py:60,79) | 0 (provider off) |
| simbrief.fetch (853-876) | A | `urllib.request.urlopen` (simbrief.py:26,149), keyed by user | 0 |
| lvars.open_bridge (970-986) | A | opens MobiFlight client data / file bridge (lvars.py:350) | 1 / 243 B |
| fsltl.load_installed / has_livery (988-1004,915-933) | A then B | `load_installed` reads files (fsltl.py:94,143); `has_livery` is a dict lookup afterwards, so it should not be recorded | 1 / null |
| source.read / read_now / set_com / swap_com / set_squawk / pushback / connect / close (361-445) | C / A out | `read` = poll loop over `requests.get(name)` with rotation counters (source.py:548-600,633); real crossing = wrapper `AircraftRequests.get` (source.py:530-546). Writes cross at `_send`/events (724-870) | state 2501 / 855 KB; sim_write 2 |
| clock (`time.*`, `datetime`) | A | replay uses a virtual clock set per delivered item (clock.py), so it is already "recorded" as item `t` | - |
| not wrapped, external, not in the table | A | config yaml (config.py:1778-1783), `.pln` read (engine.py:1787), `taxiway_words.csv` (taxi.py:328), `icao_callsigns.json` (airlines.py:72), checklists (checklist_files.py:241), radio_power.py:58, adsb (adsb.py:195,407), `enumerate_simobjects` worker (engine_hooks.py:1036 stubs it to []) | header `user_files` only |

## 3. Deep dives

### 3.1 SimTraffic / traffic model (the real MSFS calls)
Lifecycle, all in `aitraffic.py` (S0 shows it: `has` False at tick t, True at the tick 0.6-0.7 s later, e.g. seq 10309 -> 10565, 13742 -> 13796):
1. engine tick: `_keep_traffic_real` (engine.py:3844) -> `traffic.positions(invented_only=True)` -> `_choose_models` -> `simtraffic.sync(positions, now)` -> `traffic.confirm(simtraffic.has, simtraffic.failed, now)` (3860; traffic.py:1864 calls `drawn(callsign)` once per materialising flight and once per static).
2. `_create` (1196): picks titles (`_titles_at`, `_bad_titles`, `liveries`, `lod_models`), builds `init_position_type()` struct, `_ask_for` -> `self._dll.AICreateNonATCAircraft(handle, title, callsign, start, request)` (909-919) (or `_EX1` with livery, from `ai_liveries`). Returns an int (0 = accepted). Then `GetLastSentPacketID` (1359) records packet->request for refusals.
3. later, on the SimConnect dispatch thread (`_Pump.dispatch`, 353-386; no unit, no lock): `heard` (1061) parses `AssignedObjectId` -> `on_assigned(request_id, object_id)` (1732) sets `_objects[callsign]`, `_titles`, `_levels`, freezes (3 `TransmitClientEvent`), starts the 1 Hz read-back `RequestDataOnSimObject(... _PERIOD_SECOND)` (1446). A refusal `Exception` message (dwSendID, dwException) -> `on_refused` (1776) adds to `_bad_titles` / `_tried` / `_refused`. Silence: `ANSWER_WITHIN_S=10` (1136) -> `on_refused(req, None)` inside `sync` (1152).
4. read-back `SimObjectData` -> `on_read` (1477) fills `_drawn[cs]["read_agl_ft"]`, `["static_pitch"]`, `_standing_ft`, `ground_offset`; consumed by `height_above_ground`/`resting_pitch` (engine.py:4107,4112).
5. `on_frame` (1588), once per visual frame, only WRITES (`SetDataOnSimObject` in `_draw`, 1638) but also sets `drawn["air"/"agl"/"model_ground"/"next"]`, which `height_above_ground` (968) and `_altitude` read.
6. removal: `_remove` -> `AIRemoveObject` (1707); callbacks `on_swapped/on_removed` -> `engine._model_swapped/_model_removed` -> `simdoors.carry/forget` (engine.py:4162-4170).

What a lowest-seam recording must hold for `has/failed/title_of/level_of/target_level/swapping/object_id/objects_of` to fill themselves:
- outbound (evidence, compared): every `AICreateNonATCAircraft(_EX1)` (title, livery, callsign, init struct bytes, request id) with its int return; `AIRemoveObject`; `TransmitClientEvent`; `RequestDataOnSimObject` setup. Per-frame `SetDataOnSimObject` is high volume: **REC** digest/sample, not full (volume UNVERIFIED).
- inbound, with virtual time `t` and keyed by what was asked (callsign+title, not request id, because `_next_request` is allocated in call order, aitraffic.py:1229): (a) the raw `AssignedObjectId` message (request id, object id) at its arrival time; (b) `Exception` messages with `dwSendID`/`dwException`; (c) the int result of each DLL call that can be non-zero (`AICreate`, `AddToDataDefinition`, `GetLastSentPacketID`); (d) 1 Hz `SimObjectData` read-back payloads per object; (e) the `RequestDataOnSimObject ONCE` replies for doors/systems/servicepoints; (f) the discovery lists (`enumerate_simobjects`, one-shot, keyed by `kind`) and the FSLTL table (`fsltl.load_installed`, files); (g) AI-livery enumeration (engine.py:1039 worker).
- S0 scale: 13 AI aircraft created, assignments at +0.6-0.7 s, 6 `object_id` reads; no refusals, no swaps (`target_level` 12 changes), no doors/systems/servicepoints readings (`can_push` never changed).
- Replay needs a fake `simconnect` (`dll` with `DispatchProc` CFUNCTYPE factory, `my_dispatch_proc`, `hSimConnect`) so `install_dispatch`/`subscribe_frames` (388,431) run unchanged and the recorded payload bytes are fed to `_Pump.dispatch` at their time, between ticks, as a driver unit (UNVERIFIED; `_assigned_message_id()` falls back to literal 12 without the `SimConnect` package, aitraffic.py:287-297).
- Frames: do not record each frame; either fire `on_frame` at a recorded/synthetic cadence or accept that `drawn["air"]` etc. differ (risk R9).

### 3.2 Effect completion (`player.busy`, `cabin.busy`, `microphone.recording`; H5)
- Engine reads them in: `radio_busy()` (engine.py:5233-5243), `quiet_enough` (5253), `hold_off` while busy (5362), `begin/end_transmission` (2736-2810), `_watch_transmission` (2777), crew (crew.py:1128,1651,2338,2540,2548). `cabin.ducked` is written by the engine every tick (3505).
- `player.busy` goes False when the player thread's `sd.play(audio, rate, blocking=True)` returns (io.py:480) and `_playing.clear()` (io.py:491) and the queue is empty. The external event is "the audio device finished writing/playing", at wall time ~ play start + len/rate + device latency, or an exception (`log.error("playback failed")`, 483). Same for cabin: `_write` (io.py:770-797) and `_stall_at` fallback (686).
- `microphone.recording` goes True/False through `start()/stop()/abandon()` (io.py:87-160), driven by engine calls `begin/end_transmission`, which are called by the PTT threads (pynput io.py:250-266, joystick controllers.py:578-580, `/api/ptt` server.py:900). External events: key/button down/up, and whether `sd.InputStream` opened (io.py:117-130).
- Today: `player.play`/`cabin.play` are not recorded at all (only props are), replay's `FakeDevice` no-ops them (engine_hooks.py:1453-1468) and serves the recorded flag by position.
- **REC**: record at the device edge: `play_start(label, n_samples, rate)` (command, output), `play_end(label, t, exc?)` (external event); `ptt_down/ptt_up(t)` and `mic_open(ok|exc)`. In replay run the real `RadioPlayer/CabinPlayer/MicrophoneCapture` queue logic against a fake `sd` whose blocking call finishes at the recorded `play_end` time. Then `busy/recording/recording_for/ducked/stall` are B (clock-driven), and `begin/end_transmission` must be driven as units from `ptt_*` (they are not entry points today: ENTRY_POINTS, engine_hooks.py:60-64).
- S0 evidence the timeline is tiny: player 64 changes, cabin 34, mic 108+283 (the 283 are `recording_for` ticking, derived).

### 3.3 Weather path
- `weather_for` (engine.py:1905-1989): TTL cache `_weather_cache/_weather_checked` on `time.monotonic` (60 s hit, 10 s miss), `weather_provider.metar(station, wait=False)`, fallback `nearest_metar`, merge with `weather_from_sim(self.state)`; mutates engine caches => D when called from the panel (server.py:2015).
- `atis_for` (1991-2083): `online.atis_for`, `self._atis`/`_atis_stale` under `_atis_lock`, creates `AtisGenerator`, calls `_ask_for_approaches` (3792) which starts worker `WilcoATC-approaches-<ident>` => D (S9, HI-31). First S0 case: seq 10342-10346 amb items, then unit `worker:WilcoATC-approaches-KBFI`.
- `WeatherProvider.metar` (metar.py:246): fresh cache -> returns `age_s = time.time() - fetched`; else (`online`, not failed, not `_no_report`) -> `wait=False`: starts a daemon thread (302-315) that runs `_fetch_and_store` -> `_fetch` -> `requests.get(AWC_URL, params={ids, format=json}, timeout, headers)` (317-323), parses JSON, `parse_metar` (98), writes `metar_cache.json` (240).
- Real crossings to record: (1) `requests.get(url, params)` -> status code + body (keyed response; 204 = no report, errors -> exception text); (2) `metar_cache.json` content at construction (S0's first METAR was age 3928 s from the user's cache file: state outside the recording today, HI-10); (3) clock. Everything else (`parse_metar`, `_memory`, `reportable`, TTLs, `merge_weather`, `flight_category`) is B and runs for real. The `threading.Thread` at metar.py:315 is the module's own `threading`, NOT the engine's proxy (engine_hooks.py:1668): in replay it must be replaced (deferred, delivered as a unit at the recorded completion time) or the fetch made synchronous with the recorded completion time.
- Timeline form: `metar_text(station)` valid from t (observation time = fetch completion), plus keyed failure events. The answerer returns the body of the latest completed fetch for that (url, params) at virtual `t`, and the failure/204 otherwise.
- `online`: same, `urlopen(Request(url), timeout)` -> JSON bytes (network.py:274-290); `PROVIDERS` parse is pure.
- Note: `sample.age_s` differs on every call (0% repeat), but it is derived from the clock, so after the split it disappears from the recording.

## 4. S0 quantification
| bucket (S0) | items | bytes | share of items | note |
|---|---|---|---|---|
| `feed` total | 208,937 | 35,061,585 | 93.0% | 205,597 repeat prev answer for same args (98.40%); 175,157 (83.8%) repeat prev answer of same method regardless of args |
| B feeds: simtraffic 60.2k, simvehicles 32.0k, simdoors 6.9k, simsystems+servicepoints+facilities 6.0k, online 10.7k, gsx changed/notice 4.0k | 119.7k | 17.1 MB | 53.3% | disappear if B is not recorded |
| device flags (player, cabin, microphone) | 85,276 | 10.84 MB | 37.9% | collapse to ~500 changes (timeline) |
| gsx.poll | 2,001 | 4.76 MB | 0.9% | args carry the full AircraftState; underlying lvars changed ~once |
| simwatch.poll | 1,823 | 2.31 MB | 0.8% | 580 changes |
| real external answers (weather 46, synth 51, facilities/ground/approaches/runways/fixes/cache 18, lvars/fsltl 2, announcements 10) | ~130 | ~70 KB | 0.06% | keep |
| `cmd` (outputs: sync x4 = 8,004, attach 7, open 1) | 8,012 | 5.75 MB | 3.6% | outputs, not answers; sync args = engine positions |
| units (begin/end) 5,014, state 2,501, ui 184, radio_log 99, tx 11, stt 10, sim_write 2 | 7,821 | ~1.7 MB | 3.5% | keep |
- simtraffic alone: has 29,862 + target_level 9,710 + objects_of 4,861 + has_detailed 4,861 + swapping 4,849 + @drawing 4,002 + @refused 2,001 + failed 12 + object_id 6 = 60,164 items / 8.6 MB (26.8% of all items).
- Ambient (`amb`, no unit, not replayed): feed 52,866 of which simtraffic.has 24,977, microphone 9,640, player 9,533, online.enabled 8,665 (all the panel's `snapshot()/status` polling, server.py:306,1602,1915,2111-2112), weather 41, announcements 10. They bloat the file and are skipped by `Cursor` (core.py:73-76).
- Per-method repeat in S0 for the biggest: title_for 100%, has 99.9%, @busy 99.8%, @recording 99.6%, target_level 99.8%, online.@enabled 100%; real value changes: has 16, player 64, cabin 34, microphone 108, simwatch 580, metar 42, gsx.changed 1.
- Expected recording that records only class A at the lowest level (ESTIMATE from the above, not measured): inbound ~10-11k items: units 5.0k + state 2.5k + device edges ~0.6k + simwatch changes 0.6k + one-shot answers ~0.15k + STT/pilot ~0.05k + new traffic dispatch ~1.5k (UNVERIFIED); bytes ~2.3-3 MB uncompressed (state 0.86 + units 0.5 + simwatch <=0.74 + devices 0.06 + rest 0.2 + traffic <=0.5). Today: 224,770 items / 42.25 MB. Keeping today's outputs verbatim adds 8.0k items / 5.75 MB (total ~8.5 MB); storing outputs as the golden only removes that.
- Where the bytes are: args duplicated into answers (gsx.poll and sync carry the whole AircraftState / positions: 4.76 + 4.18 + 1.04 + 0.27 + 0.26 MB of the 42 MB).

## 5. Proposed seam (REC)
Principle: record each crossing at the lowest point that is still one Python call or one message, never the result of WilcoATC's own code; tap commands (out) but run the object for real.
| object | record (lowest level) | runs for real in replay | answered by |
|---|---|---|---|
| state / simvars | per-variable value changes with t (`AircraftRequests.get(name)` result, or keep `state` deltas), `sim.paused/running` flags | `SimConnectSource.read` rotation, `_convert`, `_derive`, `_is_paused` (source.py:548-700) | timeline lookup at virtual t |
| SimConnect dispatch (traffic, vehicles, doors, systems, servicepoints, simwatch) | raw inbound messages with t (`wrap_dispatch_maker`, rawdll.py:150) except frames; outbound DLL calls as evidence (`wrap_function`) | whole classes `SimTraffic`, `SimVehicles`, `SimDoors`, `SimSystems`, `SimServicePoints`, `SimAircraft` + `traffic.confirm`, `lod`, `motion` | event queue: messages delivered as driver units at their t; DLL call return values from a keyed list by (function, args-digest) |
| facility reads | `ask_facility(...) -> blocks|None` (and `SimFacilities._ask`) keyed by (client, fields, ident, region) | `decode`, caches, `SimGround/SimApproaches/SimRunways/SimFixes` | keyed response (first match, then repeat-last); time not needed |
| weather | `requests.get` body/status keyed by (url, params), `metar_cache.json` at start | `WeatherProvider`, `parse_metar`, `weather_for` TTLs | keyed response with completion time: the fetch completes at recorded t |
| online | `urlopen` body keyed by url | `OnlineNetwork` | same |
| simbrief / LLM / geometry-free one-shots | `simbrief.fetch`, `provider.classify`, `lvars.open_bridge`, `fsltl.load_installed`, `recognizer.transcribe` as today | callers | keyed response / queue (STT: next transcript for the unit) |
| gsx / lvars | `bridge.read(names)` result changes with t; `menu_file()` content changes with t; `bridge.write` as output | `GsxLink` incl. `_advance`, `interpret`, `from_aircraft` | timeline lookup (value of lvar L / menu file at t) |
| devices | `play_start` (out), `play_end(t)`, `ptt_down/up(t)`, `mic_open` result, `sd` exceptions | `RadioPlayer`, `CabinPlayer`, `MicrophoneCapture` queue/stall logic against a fake `sd` | event queue (completion times) |
| files | content (or sha256 + copy) of every user-changeable file read: metar cache, announcements tree listing, runway cache, gsx menu, config, .pln, csv/json overrides | readers | keyed by path (+ t for the ones that change) |
| clock | virtual clock (exists) | everything | per delivered item; time inside a unit is frozen (clock.py docstring) |
Units/entries that must STILL be recorded and replayed (callers with side effects, class D): `Engine.weather_for`, `Engine.atis_for` (panel `snapshot`, `/api/atis` server.py:555), `begin_transmission`, `end_transmission`, `_watch_transmission` (PTT threads), `spawn_on_runway` and other panel actions (HI-04), `_ask_for_ground/_ask_for_approaches` workers (already units), `online.poll`/`weather metar(wait=False)` fetch workers (now module-level threads: need unit wrappers or synchronous replacement), `SimTraffic` callbacks `on_swapped/on_removed` (run inside the delivered dispatch unit).
Side-effect-free ambient reads (`simtraffic.has`, `player.busy`, `microphone.recording`, `online.enabled` from the panel) need no recording once B/C are real: they would read the same state.
Staging: step 1 changes only `BOUNDARIES` (move B members to "tap/run real": `BoundaryProxy` forwards, `BoundaryStub` calls `target`), keeps golden compatibility except the 119.7k feeds disappear. Step 2 adds the DLL fake. Step 3 adds the timeline answerer.

## 6. Risks and open questions
Decisions that depend on ORDER or COUNT of external reads (a key/time answerer changes the result):
| # | place | why |
|---|---|---|
| R1 | `SimConnectSource.read`: `_next_slow` rotation, `SILENT_BEFORE_MISSING=5`, `EMPTY_READS_BEFORE_GONE=8`, `_empty_reads` (source.py:548-600,633-653) | counts of `None` answers decide `_missing` and `connected=False` |
| R2 | `set_com` confirm loop `_took` (source.py:844-846): polls up to `CONFIRM_S` with sleeps | number of reads before the value shows |
| R3 | `SimTraffic.sync` timeout/unanswered counters: `ANSWER_WITHIN_S=10`, `_tried >= 2`, `_unanswered >= 6`, `_made == 0` -> `_refused` -> `drawing` -> `traffic.can_invent` (aitraffic.py:1136-1152,1221,1818-1826; engine.py:2191,3548) | decided by arrival time/absence of messages |
| R4 | `traffic.confirm`: `now > _materialise_by` vs assigned arrival (traffic.py:1883) | a message arriving between ticks must be delivered before the tick whose `t` it precedes; quantisation of arrival to unit `t` can flip a drop |
| R5 | `SimDoors.tick`: `READ_EVERY_S`, `STALE_S`, `TRIES`, `deaf`, `SWING_S` (doors.py:499-600) | counts of toggles and age of readings |
| R6 | `GsxLink._advance`: `walk.at`, `MENU_WAIT_S`, `fresh` menu compare (gsx.py:585-634) | depends on menu file content per poll and the number of polls |
| R7 | `weather_for` TTL (60 s / 10 s miss, engine.py:1920-1922,1986) and `metar` `started` limit of 2 fetches per `nearest_metar` call (metar.py:371-387), `_inflight`, `FAILURE_RETRY_S` | whether a later look "finds" the fetch; panel calls change who fills the cache (HI-31) |
| R8 | `crew`/`engine` readback clock: `hold_off()` re-armed each tick while busy (engine.py:5362); crew timers (crew.py:2338) | value at each tick (timeline OK) but the tick count while busy matters if ticks are refactored |
| R9 | `drawn["air"]` set only by `on_frame`, read by `height_above_ground` (aitraffic.py:968,1638) | frame cadence is not recorded |
| R10 | request ids and object ids: `_next_request` (aitraffic.py:1229), `_next_read`; MSFS object ids flow into `simdoors.sync(wanted)` and vehicles (engine.py:4147-4250) | a refactor creating aircraft in another order changes ids; key by callsign+title |
| R11 | any randomness consumed per call (`self.random` in traffic.py:2141-2689, `_RandomProxy`) | the number of `has()` calls does not draw, but call ORDER of positions/creates does |
| R12 | recorded `t` is stamped at unit start: a world change DURING a long tick (S0 tick up to 32 s, CONCURRENCY_REVIEW B2-1) is seen at the next unit | quantisation of timeline lookups |
| R13 | `runway_cache` `clock=time.time` default argument bound at import (runway_cache.py:~40) may bypass `VirtualClock` (UNVERIFIED) | |
Open questions for you:
1. Are goldens to include outputs at the DLL level (many `SetDataOnSimObject` per second) or only at the engine boundary (`cmd` items as today)? It decides recording size and refactor tolerance.
2. Is the pose-write stream (rate_for up to ~35 Hz near the pilot, aitraffic.py:262-272) part of "behaviour to preserve", or only the create/remove/events?
3. Should the record side keep today's `BOUNDARIES` taps as a second, redundant channel for a few flights (cross-check B really equals the real objects' answers) before dropping them?
4. Must `engine.weather_for/atis_for` calls from the panel be replayed verbatim (needs the panel's calls as entries), or may a refactored engine omit them (then caches differ, R7)?
5. Is a sampler for METAR/online/files wanted at all, or is "record when the engine fetched" enough (it only records what the engine asked)?

## 7. Not verified
- SimConnect Python package and DLL are not installed here (`python3 -c "import SimConnect"` -> ModuleNotFoundError). Nothing about `AircraftRequests.get`, its `_time` request cache (source.py:459), `my_dispatch_proc`, `dll.DispatchProc` was executed; I did not read the library.
- No Windows, no MSFS, no audio device: `ctypes.WinDLL` sessions (facilities, taxiways, groundvehicles), `sd.play`, pynput, MobiFlight client-data bridge, GSX menu path were read only.
- I did not run replay, the tests, or the fix for HI-31; whether S0 replays to the end today is per HI-28/HI-31 (it does not), not re-run.
- Message arrival latency (0.6-0.7 s) is the difference between recorded unit times of two ticks, not the true arrival time; the raw dispatch time is unrecorded.
- Frame message rate, per-frame `SetDataOnSimObject` volume, size of 1 Hz read-backs, and the "new traffic dispatch" item/byte estimate in section 4 are estimates.
- `rawdll.py` was tested only against fake functions (tests/test_replay_core.py:398-448,631); `wrap_dll`/`patch_serial_locked` on a real wrapper, idempotency with `serial.serialize`, and capture of `DispatchProc` payload bytes from a CFUNCTYPE are unproven.
- I read `announcements._scan/pick`, `lvars` bridges, `controllers` joystick path, `simbrief`, `llm` providers only partly (listed by entry points); `Engine` call sites of `simvehicles` (title_for 32k calls per 2,490 ticks) were not traced to their caller.
- S0 has no refusals, swaps, doors, systems, servicepoints, vehicles, online network, LLM, SimBrief, FSLTL: classes for those objects come from code reading only, not from data.
- The recording shows `online.enabled` False and `gsx` unchanged; GSX/lvars real behaviour with GSX installed is unseen.

## 8. Stage 1 outcome (2026-12-06, HI-31 to HI-33)
Written after doing stage 1 of section 5. Facts carry file:line; the rest of this document is unchanged.

### 8.1 What was done
- HI-31: `Engine.weather_for` and `Engine.atis_for` are recorded and replayed entry points (class D). `begin_transmission`, `end_transmission`, `_watch_transmission` were checked and left alone (reasons in HI-31).
- HI-32: header field `seam` (2 for new recordings; absent = 1 = the old behaviour, replay of such a file is unchanged). `engine_hooks.RUN_REAL` lists the class-B members that replay runs for real at seam 2. There are TWO: `online.enabled` and `simtraffic.has_detailed`.
- HI-33 (`record --tap-internal` and the `taps` tool) was REMOVED on 2026-12-06 by user decision: no tap flag of any kind, in any way.

### 8.2 Where the staging in section 5 is wrong
1. "Step 1 changes only `BOUNDARIES`: the 119.7k B feeds disappear" (section 5 last paragraph; summary 10; section 4) does not hold. A class-B query is a pure read of the object's own fields, but replay never fills those fields: commands on a boundary object are stubbed in replay (`boundary.py:125-141`: the stub emits the recorded `cmd` and returns the recorded result, it never calls the target), so `attach`, `sync`, `open`, `register`... never run, and the SimConnect dispatch callbacks (`on_assigned`, `on_refused`, `on_read`, `on_frame`, `on_reading`, `on_aircraft`) are not recorded. "Tap commands, run the object for real" is only possible if the commands run for real too, and they need a DLL, which replay does not have. That is stage 2 (the raw DLL tier and a fake DLL), not stage 1.
2. What drops at stage 1 is 15,527 items of S0's 224,770 (6.9%), 2.19 MB of 42.25 MB (5.2%), 7.4% of the feeds: `online.@enabled` 10,666 items / 1.50 MB (8,665 of them ambient, so replay never read them) and `simtraffic.has_detailed` 4,861 / 0.68 MB. The audit's "119.7k items / 17.1 MB" stays recorded.
3. Found while checking: the engine reads `simwatch.user_object_id` as a plain attribute (engine.py:4137, 4201-4203, 4610), filled only by a SimConnect dispatch callback (simaircraft.py:413). The `BoundaryStub` forwards unlisted attributes to the real, never-attached object, so in replay it is `None`; live it is an object id. It is neither recorded nor served today (HI-12/HI-06 did not list it). It decides `simdoors.is_the_pilot` / `simsystems.is_the_pilot` (engine writes it into both) and engine.py:4610. Stage 2 must record it (the first `AircraftObjectId` message) or `on_aircraft` must run for real.

### 8.3 Per member (class B in section 2.1): run for real at seam 2?
`stage 2 needs` = what must be recorded (or run for real) before the member can leave the recording.
| member | real? | why (evidence) | stage 2 needs |
|---|---|---|---|
| online.enabled | YES | `self.provider in PROVIDERS` (network.py:229); `provider` assigned once in `__init__` from `config.network.provider` (network.py:217; grep: no other writer); replay builds the engine from the recorded config | nothing |
| simtraffic.has_detailed | YES | `_titles_at(DETAILED...)` reads only `lod_models` (engine.py:424, from config) and the module tables `TITLES`/`titles_for` (aitraffic.py:613-623, 855-871); the FSLTL table is consulted but dropped on that level (866-871), so replay's `_ReplayLiveries` returns `()` from `models` | nothing |
| facilities.available | no | `_handle` set in `open()` (facilities.py:229), a command replay stubs; `_failed` (261) likewise | result of `SimConnect_Open` on the private session |
| simtraffic.available, drawing, refused | no | `_ready`/`_broken` set in `attach` (aitraffic.py:993-1023, stubbed command); `_refused` in `_create` (1217, from `sync`) and `on_refused` (1824, an Exception message) | DLL results of attach; Exception messages with time |
| simtraffic.count, has, failed, title_of, level_of, swapping, target_level, objects_of, object_id | no | `_objects/_titles/_levels` written by `_create`/`_reskin` (1342-1344, inside `sync`, stubbed) and `on_assigned` (1769-1771, AssignedObjectId dispatch, not recorded); `_failed` (1215, 1222) by `sync` | AssignedObjectId and Exception messages with time, int results of AICreate; `sync` run for real on a fake DLL |
| simtraffic.read_position, height_above_ground, resting_pitch | no | `_drawn` filled by `on_read` (1477, the 1 Hz read-back) and `on_frame` (1588) | read-back SimObjectData per object; frame cadence (risk R9) |
| simtraffic.livery_matches | no | filters `_bad_titles` (1251, 1317, 1799, 1811: refusals from `sync` and dispatch) and uses `ai_liveries`, filled by a DLL enumeration worker (engine.py:1035) that replay stubs to `[]` (engine_hooks `install_start_replay`) | refusals; the livery enumeration result |
| simtraffic.livery_of | no | `_painted` (1254, 1347) written by `sync` | `sync` for real |
| simtraffic.describe, simvehicles.describe, simdoors.describe, simsystems.describe, simwatch.describe, facilities.describe | no | strings built from the fields above | as their objects |
| simvehicles.available, refused, count, has | no | `_ready/_failed` by `attach` (groundvehicles.py:651-717), `_objects` by `sync`/`on_assigned` | as simtraffic |
| simvehicles.smooth, rates, raised | no | `_frames and _freeze` set by `attach`; `rates` reads `motion` and `frame_timing(self._sim)` (1243); `raised` reads `_raised`/`_posed_at` (1332) from `sync`/`on_read` | as simtraffic |
| simvehicles.title_for, listed_gsx, discovering (class C) | no | `titles`/`_listed` come from the discovery worker on its own DLL session, which replay stubs to `[]`; `_bad_titles` from refusals (groundvehicles.py:984-1030) | the discovery lists keyed by kind; refusals |
| simdoors.available | no | `_ready` set by `attach` (doors.py:322), `_refused` by `sync` (495) | DLL results of attach |
| simdoors.can_push, moving, open_now, phase, plan | no | `_plans` written by `register`/`sync` (stubbed, doors.py:417, 471) and `on_reading` (570-577, a ONCE reply) | door readings with time; `sync` for real |
| simdoors.is_the_pilot | no | `user_object_id` is written by the engine from `simwatch.user_object_id` (engine.py:4203), which is a dispatch value (section 8.2.3) | simwatch's first own-aircraft message |
| simsystems.available, plan, is_the_pilot | no | `_ready` (systems.py:149) by `attach`; `_plans` (212) by `sync`; readings (292-298) by `on_reading`; `user_object_id` as for doors (engine.py:4137) | as doors |
| servicepoints.available, points, standing | no | `_ready` (servicepoints.py:114) by `attach`; `_by_title`/`_standing` (146, 170, 175) by `ask` (stubbed) and `on_reading` | the ONCE replies per model title |
| simwatch.available, count | no | `_ready` (simaircraft.py:362) by `attach`; `_seen` (423) by `on_aircraft` (dispatch) | the aircraft messages, changed ones with time (580 in S0) |
| gsx.state, notice, asking, changed | no | `state` is written only by `poll` (gsx.py:662, 679), a recorded query replay serves and never executes; `_notice` (641-649) and `_walk` (556-631) by `request`/`start_pushback`/`_advance` (stubbed or reading files) | `bridge.read` per name with time; the menu file; `bridge.write` as output; then `GsxLink` runs for real |
| register, want, forget, carry, tick (simdoors commands, class B) | n/a | commands: they stay `cmd` outputs, as the decision says; running them needs the state above | |

### 8.4 Verified / not verified
Verified: the table above is from reading the code (file:line); the two members are exercised by `tests/test_replay_hardening.py::SeamHI32` (record at seam 1 and 2, replay twice identical, feed volume, old files). Not verified: nothing about real SimConnect; `has_detailed` with a real FSLTL table (the test uses a stand-in); that the engine under a new core keeps calling these two members the same way.

## 9. Stage 2 outcome (2026-12-06, HI-34 to HI-36)
Facts carry file:line; the rest of this document is unchanged. The user ruling (2026-12-06): WilcoATC's own traffic code runs FOR REAL in replay; MSFS's replies to its requests are MOCKED, HAPPY PATH ONLY (instant success; no latency, refusals, delays, swap failures).

### 9.1 What was done
- HI-34: `wilcoatc/replay/fakemsfs.py`, a fake of the SimConnect wrapper layer (`hSimConnect`, `dll.*`, `my_dispatch_proc(_rd)`, `dll.DispatchProc`) that the classes use. Calls implemented (all that `aitraffic.py`, `groundvehicles.py`, `motion.py`, `doors.py`, `systems.py`, `servicepoints.py`, `simaircraft.py` make on a session): `AddToDataDefinition`, `MapClientEventToSimEvent`, `SubscribeToSystemEvent`, `UnsubscribeFromSystemEvent`, `GetLastSentPacketID`, `AICreateNonATCAircraft`, `AICreateSimulatedObject`, `AIRemoveObject`, `SetDataOnSimObject`, `TransmitClientEvent`, `RequestDataOnSimObject` (periods never, once, second), `RequestDataOnSimObjectType`. Absent as on a 2020 library: `AICreateNonATCAircraft_EX1`, raw `dll.SimConnect`. Anything else raises `FakeMSFSUnsupported` and is listed. Not on this layer, so not supported: the private ctypes sessions of `enumerate_simobjects`, `facilities`, `taxiways` (replay stubs or records them).
- HI-35: seam 3 (`engine_hooks.SEAM`, `RUN_REAL_3`, `REAL_COMMANDS`, `BoundaryStub(real_commands=, run=)`). The stage 1 finding "commands are stubbed, so state never fills" (8.2.1) is fixed for the six objects: their commands run for real in replay, still compared as `cmd`.
- HI-36: `validate` prints the seam and, for seam 3, the one-line assumption.

### 9.2 Per member (8.3 table, now): run for real at seam 3?
| member | real now? | evidence / why not |
|---|---|---|
| simtraffic.available, count, refused, has, failed, drawing, describe | YES | fields written only by `attach` (aitraffic.py:1023), `_create` (1215-1268), `on_assigned` (1769), `_remove` (1695), all of which run; `on_assigned` is the mock's answer; `refused` is False without refusals |
| simtraffic.title_of, level_of, swapping, target_level, objects_of, object_id | YES, with a gap | `_titles/_levels/_objects/_swap_*` written by the same code (1342-1344, 1762, 1769-1771); but `_titles_at` reads the FSLTL table and `_livery_for` reads `ai_liveries` (855-903, 1295): replay has neither, so a recording made with them can replay with other models and swaps. `replay_file` warns when the recorded FSLTL answer is non-empty. USER DECISION: record `liveries.models`/the enumeration, or accept |
| simtraffic.livery_matches, livery_of | no | functions of exactly that FSLTL / enumeration data |
| simtraffic.read_position, height_above_ground, resting_pitch | no | MSFS's own ground altitude and static pitch (`on_read` 1477); the mock returns 0.0 for what nobody wrote |
| simvehicles.available, refused, count, has, smooth, rates, raised, describe | YES | groundvehicles.py:628-640, 1130, 1243, 1332, 1418; the pose read-back is the mock's (1317) |
| simvehicles.title_for, listed_gsx, discovering | no | the list of installed ground vehicles (724-758), a private DLL session on a real thread; replay sets `discover = False` so no thread races |
| simdoors (all queries) | YES | `_plans` by `register/sync/carry/forget` and `on_reading` (the mock's toggle and read-back), doors.py:281-668; `user_object_id` from the mock |
| simsystems (all queries) | YES | systems.py:118-312; readings from the mock |
| servicepoints.available | YES | `enabled and _ready` (servicepoints.py:60) |
| servicepoints.points, standing | no | where each model's doors are: MSFS data, the mock reports none |
| simwatch.available | YES | simaircraft.py:305 |
| simwatch.user_object_id (attribute) | YES (the stage 1 gap) | set by `on_aircraft` (413) from the mock's by-type reply; the harness makes the class's own `request()` once after `attach` |
| simwatch.count, poll, describe | no | the world's other aircraft; the mock has none |
| gsx.* | no | not shown safe: `state` is written by `poll`, a recorded query replay never runs, and by files |
| facilities, simground, simapproaches, simrunways, simfixes | no (unchanged) | real world data from MSFS, as decided |
| register, want, forget, carry, tick, sync, attach, detach, ask, set_prefer_gsx, request | commands run for real | still recorded as `cmd` |

### 9.3 Measured
Synthetic flight with traffic on (seed 7, the mock as the live simulator, 200 ticks, `tests/test_replay_seam3.py`): feeds 18,469 (seam 1), 17,682 (seam 2), 12,962 (seam 3); items 19,971 / 19,184 / 14,464. The outputs of seam 2 and 3 are the same stream; the seam 3 recording replays twice identical and equal to itself; the mock's create/remove counts in replay equal the recording's.
S0 (streamed, not loaded): 81,689 of 224,770 items (36.3%) and 11.48 of 42.25 MB (27.2%) are feeds of members now moved (of which seam 2's 15,527 / 2.19 MB). ESTIMATE: S0 is a seam 1 file; it was not re-recorded or replayed.

### 9.4 Not verified
Everything about real SimConnect and MSFS: the mock was built from the classes' code, never compared with a real message; a seam 3 recording from a real run; replay of a run with refusals or latency; Windows. Behaviour with FSLTL or AI liveries (above). The frame cadence is one `Frame` per command (risk R9 stays open: `drawn["air"]` follows it). A thread-timing difference between live message arrival and the mock's instant answer is exactly the approximation the user accepted.
