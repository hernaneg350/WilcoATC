# Concurrency review of the legacy engine (branch `brain-migration`, 2026-12-05)

Read-only review. Method: grep of every thread/timer/executor/callback/clock, then reading the code around each hit, the harness
(`replay/engine_hooks.py`, `recorder.py`, `boundary.py`, `clock.py`) and a streamed pass over `recordings/S0/S0-console.wreplay`
(scripts in `$TMPDIR`, nothing written to the repo but this file). Every claim has `file:line` or is marked UNVERIFIED.
"Tick" is `Engine._one_tick` (`engine.py:3363`); "unit" is the harness's atomic block (`recorder.py:104`).

## 1. Summary

1. The engine is not serial. In a normal run there is no lock around the session; the only engine-level guards are `_busy` (spoken calls only,
   `engine.py:560,2809`) and `_atis_lock` (`:555`, a dict walk only). Everything else relies on luck.
2. The one engine loop is `_situation_loop` (`:3351`): tick, then `wait(poll_interval_s)`. Measured on S0: 2490 ticks in 2684 s, tick median 0.42 s,
   period median 0.67 s (p90 1.70 s), poll 0.25 s. It is a paced loop with no catch-up, and tick duration is part of the cadence.
3. At least ten other threads touch engine state: pilot-call threads (pynput, joystick, web `to_thread`, console main), the web event loop, five
   engine-started workers, SimConnect's dispatch thread, metar/network/ADS-B/lvars pollers, audio threads. Section 2 lists them.
4. The worst Break 1 finding is not in the audio path, it is the **panel's `snapshot()`**: it looks read-only but calls `atis_for`/`weather_for`
   (`web/server.py:2015-2025`), which roll ATIS letters, build generators and start workers. In S0 all six ATIS letter rolls happened on that thread.
5. Typed/web pilot calls (`handle_text`) run on a different thread from the tick with no lock. Concrete lost-event interleavings exist for the
   takeoff/touchdown edge (`refresh_state` steals it), `session` replacement mid-tick (`begin_session`), `_held_reply`, `session.pending`.
6. Break 2 is large: ~50 clock reads in `engine.py`, 23 in `crew.py`, readback/handoff/landing/rollout deadlines, five worker types, the
   traffic `confirm/materialise` loop, reconnect, METAR TTL, network TTL, ADS-B poll, 60 Hz joystick poll, per-frame SimConnect draw loops.
7. Completion of effects is **polled, not signalled**: `player.busy`, `cabin.busy`, `microphone.recording`, `_busy.locked()` are read each tick
   (`engine.py:5233-5253,5362`). `on_done`/`on_start` exist in `audio/io.py` but nothing in the engine uses them (grep: no caller). So H5 has no
   existing completion callback to hook; it must be created.
8. The harness serialises only units. While recording it also **changes behaviour**: a spoken call's worker holds the unit lock for 6.5-9.1 s
   (STT included) and ticks wait; so a recording hides the unit-vs-unit races of section 2 and shows only the races with the unlocked ambient thread.
9. The ambient thread of S0 is, on the evidence, the web server's snapshot caller (section 4), with one contradiction the user must resolve:
   the file is a `console` recording and `console` starts no web server.
10. For the new core: the five things that must become events are PilotCall (one input queue), SimTick/StateRead, ClockTick, WorkerDone(kind, result),
    PlaybackDone(id); and the panel must become a pure reader of a published state, never a caller of `atis_for`/`weather_for`/`ground_layout`.

### Table of concurrency sources

Risk: H/M/L. B1 = parallelism, B2 = self-spawned work.

| # | Source | file:line | Started by | Break | Risk |
|---|--------|-----------|------------|-------|------|
| S1 | situation loop thread | engine.py:1188, 3351 | `Engine.start` | B2 (and the thread everything races with) | H |
| S2 | pilot call, typed/web (`/api/say` -> `to_thread(handle_text)`) | web/server.py:911-919; engine.py:2880 | HTTP request | B1 | H |
| S3 | pilot call, console main thread | cli.py:1494-1505 | user typing | B1 | M |
| S4 | pilot call, spoken: pynput thread / joystick thread / `/api/ptt` | audio/io.py:250-266; audio/controllers.py:578-580; web/server.py:900 | key/button/HTTP | B1 | M |
| S5 | `_handle_transmission` thread (STT then `handle_text`) | engine.py:2804, 2808 | `end_transmission` | B1 | M |
| S6 | web handlers that mutate the engine on the event loop | web/server.py:776-1044, 1196-1262 | HTTP | B1 | H |
| S7 | state pump + `snapshot()` (ambient) | web/server.py:139, 1993, 2153; ws connect :1056 | `startup` task | B1 and B2 | H |
| S8 | taxi layout worker | engine.py:3746-3765 | tick, web `/api/scene`, `ground_layout` | both | M |
| S9 | approaches/runways worker | engine.py:3792-3841 | `atis_for` (:2051) from any thread | both | H |
| S10 | frequency-from-sim worker | engine.py:1093-1130 | tick `follow_facilities` | both | M |
| S11 | SimBrief load-on-start worker | engine.py:897-926 | `start` | both | M |
| S12 | AI-liveries worker | engine.py:1039 | traffic attach | both | L |
| S13 | SimConnect dispatch callbacks (`on_assigned`, `on_read`, per-frame `on_frame`, doors/systems/simaircraft/servicepoints hooks) | integrations/aitraffic.py:354-380,1477,1588,1732; groundvehicles.py:1213; doors.py:356; systems.py:176; simaircraft.py:343; servicepoints.py:110 | the simulator's message thread (wrapper not installed here, UNVERIFIED) | both | M |
| S14 | ground-vehicle discovery thread | integrations/groundvehicles.py:746 | attach | B1 | L |
| S15 | lvars pump | integrations/lvars.py:475-490 | bridge open | both | L |
| S16 | METAR background fetch | weather/metar.py:315 | `weather_for` -> `metar(wait=False)` | both | M |
| S17 | online-network poll | integrations/network.py:266 | tick `online.poll()` (:3431) | both | L |
| S18 | ADS-B live feed | integrations/adsb.py:565; engine.py:1449 | `start_live_feed` | both | L |
| S19 | audio: RadioPlayer, CabinPlayer, mic callback, level meter | audio/io.py:460,704,117,1010 | `player.start`, `cabin.start`, PTT | B1 (+B2 polling) | M |
| S20 | crew timers (no thread; clock inside `crew.follow`) and `/api/crew-test` | atc/crew.py (23 clock reads, lock :346); web/server.py:874 | tick / HTTP | both | M |
| S21 | tick-internal deadlines | section 3 | tick | B2 | M |
| S22 | simulator reconnect | engine.py:1342-1385 | tick | B2 (+B1 via `want_simulator`) | M |
| S23 | voice pick-up / clone-model switch | web/server.py:630,1177; engine.py:845,860 | installer callback / settings | B1 | L |
| S24 | update/installer/setup/browser-open threads | update.py:409,427,579; install.py:187; installer/app.py:182; cli.py:1412,1432 | UI | B1 (do not touch engine state, not read in depth) | L |
| S25 | harness `RecordThread`, recorder lock | replay/engine_hooks.py:469; recorder.py | record mode only | n/a | n/a |

## 2. BREAK 1: parallelism and non-serialisability

Guard vocabulary: `_busy` = non-blocking lock around one spoken call (`engine.py:2809`); `quiet_enough()`/`radio_busy()` = advisory polls
(`:5233-5253`), not locks; `serial.LOCK` = one RLock per SimConnect call (`sim/serial.py:26`), never a sequence.

**B1-1 Typed/web call vs tick (S2, S3, S6). High.** Shared: `self.state`, `self.session` and all its fields, `self.station`, `_held_reply`,
`_traffic_queue`, `brain` internals. Guard: none (`handle_text` does not take `_busy`; `/api/say` goes straight to `to_thread`,
server.py:919). Interleavings (each produces a result no serial order does):
 a. *Stolen edge.* `handle_text` calls `refresh_state()` (engine.py:2901) which does `self.state = source.read()` (:1900). The tick takes
    `previous = self.state` (:3372) and `state = refresh_state()` (:3373). If a call lands between two ticks while the aeroplane lifts off, the
    handler's refresh stores the airborne state; the next tick sees `previous` already airborne and the takeoff/touchdown edge is never seen. The
    code says "A takeoff is one poll wide" (`_watch_surface`, :4534+). Serial orders would see the edge.
 b. *Session swapped under a tick.* The tick binds `session = self.session` once (:3374) and uses it for ~25 watchers. `begin_session` (:1617;
    `self.session = session`, :1729) is reachable from `/api/flight` (server.py:1044), settings (`_apply_settings`, server.py:1216) and the
    SimBrief worker. A tick that straddles it writes phase/flags into the orphaned session and `crew.follow(previous, state, session)` runs on
    the old one. No serial order does that.
 c. *Lost held reply.* `_say_held_reply` reads `held = self._held_reply` (:4357-4361), later sets it None (:4373); `handle_text` assigns a new
    tuple at :3010/:3015. Handler writes between the tick's read and clear: the new answer is dropped though `respond()` already changed the session
    (cleared takeoff etc.). Serial: either it is spoken or it stays held.
 d. *Readback chased after it was given.* `_chase_readback` (:5344) skips only while `_busy.locked()` (:5362); a typed readback never takes `_busy`.
    The tick reads `session.pending`, the handler's `respond()` clears it, the tick then asks `brain.chase_readback` on the cleared state or says a
    chase for an instruction already read back.
 e. *Unprompted call mid-reply.* `_watch_surface` has no `quiet_enough()` check (:4534-4560, only `stand_down`), so it can speak while `respond()` has
    half changed the session and before the reply is enqueued.
 Event model needs: PilotCall(text) on the single input queue; refresh_state disappears (state arrives as SimTick); begin_session becomes
 FlightChanged(...). Serialised by the queue, a, b, c, d, e cannot occur.

**B1-2 Spoken call vs tick (S4, S5). Medium.** Same state as B1-1. Guard: `_busy` covers only (i) a second spoken call (returns "Still working on
the last transmission", :2809-2812) and (ii) tick code that consults `radio_busy()`/`quiet_enough()`/`_chase_readback`. It does not cover watchers
without that check (B1-1e), nor the tick's writers (`_update_phase`, `_debounced_ground`, `touchdown_at`) racing `respond()`. The spoken
call is the one with a long window (STT 6.5-9 s in S0, `unit` durations). `end_transmission` (:2796) is check-then-act on `microphone.recording`,
but `MicrophoneCapture` has its own lock (`audio/io.py:70,115`); a double release yields an empty capture, logged "Nothing heard".
 Event model: PttDown/PttUp (carry the capture), Transcribed(text, confidence) as the result of an STT effect (WorkerDone), then PilotCall.

**B1-3 Web mutators on the event-loop thread (S6). High for the first two.**
 - `want_simulator` (engine.py:1317) calls `attach_simulator()` (:1269) and `begin_session()` from the web thread while the tick's `_watch_simulator`
   (:1342) may call the same: two `SimConnectSource`s are built, `self.source` is assigned twice, the loser is closed. `_next_sim_try` is a plain float.
 - `tune`/`set_radio`/`swap_radio`/`set_squawk` (server.py:922-967; engine.py:2111,2422): `tune` writes `self.station` and `_last_com1`; the tick's
   `retuned` branch (:3395ff) writes the same, and `_read_facilities` calls `tune` from a worker (B1-5). Two writers, no lock.
 - `engine.config.flight.* =`, `engine.player.volume=`, `engine.synth.prosody=`, `engine.announcements.roots=` (server.py:994,1039,1202,1260,784): plain
   attribute writes that decision code reads mid-tick (config is read in decisions, e.g. `handoff_grace_s`).
 - `spawn_on_runway`, `debug_*` (server.py:969-985) mutate `engine.traffic` from another thread; the tick's `traffic.advance/poll/confirm`
   iterates the same lists. Not recorded either (HI-04).
 - `async def` handlers run synchronous engine code on the loop thread (e.g. `/api/scene` -> `ground_layout` starts workers; `tune`), blocking the
   panel and racing the tick.
 Event model: ConfigChanged(path, value), Tune(mhz), SetSquawk, WantSimulator(bool), SpawnTraffic; applied only by the core, in queue order.

**B1-4 Panel snapshot (S7), the ambient thread. High, and observed.** `snapshot()` (server.py:1993) is called every 0.4 s by `_state_pump`
(:2153) and by `/api/state`, the websocket connect (:1056) and `/api/flight` (:1045). It calls `engine.weather_for(ident)` (writes
`_weather_cache`/`_weather_checked`, :1919-1990; may start a METAR thread) and `engine.atis_for(ident)` (:1991). `atis_for` writes `_atis`,
rolls the letter in `AtisGenerator.update` (atc/atis.py:105-117), calls `decision()`, and on a new field calls `_ask_for_approaches` (:2051) which
adds to `_approaches_asked` (check-then-add, :3796-3800) and starts a thread. The tick reaches the same `atis_for` through `watch.py:528` (wired at
engine.py:332) and `play_atis` (:3323). Interleavings: (a) two threads pass `update`'s "materially changed" check on the same `current` and both
call `issue`: the letter advances twice, serial advances once. (b) both see `_atis.get(key) is None`, both build a generator and both ask
for approaches: two workers, two `set_sim_runways`/`cache.save`. (c) the pilot's `atis_letter` readback is judged against a letter that a polling
UI, not a request, produced. It also reads `engine.traffic.flights/positions()`, `engine.session`, `engine.state` while the tick mutates them (torn
UI reads only; exceptions are swallowed, server.py:2156-2160).
 Event model: the panel reads a published, immutable `PanelState` (an effect/projection of the core); AtisRequested(ident) is an event when the
 pilot asks; the letter-roll happens in the core on WeatherChanged/ClockTick, never on a read.

**B1-5 Worker completions (S8-S12). Medium.** Writers on foreign threads: `_ground_ready[ident]=` (engine.py:3762), `brain.approach_data[ident]=` (:3811)
and `navdb.set_sim_runways` and `runway_cache.save` and `brain.sim_patterns` (:3818-3836), `_atis_stale` under `_atis_lock` (:3816, the only
engine-level lock besides `_busy`), `simtraffic.ai_liveries` (:1034), and **`tune()` called from the frequency worker** (:1121), which runs the
station resolution and writes `self.station`. The SimBrief worker calls `load_flight_plan` and `begin_session` (:910-926, i.e. replaces the session
from a worker). Single dict-item stores are atomic in CPython, so each is "an event arriving between two reads"; the tick makes several reads
per tick of the same item (`approach_for` via brain, `_atis`), so a tick can see old then new: not equal to either serial order. Comment at :3810
admits the earlier race ("walking the table from this worker raced the engine adding to it").
 Event model: WorkerDone(kind=layout|approaches|runways|frequencies|plan, ident, result), delivered through the queue between steps.

**B1-6 SimConnect dispatch thread (S13). Medium-Low.** The `_Pump` (aitraffic.py:354-380) runs every reader on the simulator's message thread.
`on_assigned` writes `_objects[callsign]` (:1759-1762); the tick calls `simtraffic.has` many times (`confirm`, engine.py:3938,4031,4207) and the panel
too (S7), so `has` can flip within one tick. `on_frame` draws at frame rate using `time.monotonic()` and skips a frame when the tick holds
`_follow_lock` (aitraffic.py:1600): output depends on contention. `serial.LOCK` makes single calls atomic but a tick's `read()` is dozens of calls
(sim/source.py:548-590) and `set_com` confirms by sleeping and re-reading (:760,844-846) on whichever thread called it (web or tick). The
dispatch wrapper's own thread is third-party and not installed here: UNVERIFIED.
 Event model: SimConnect answers become events (ObjectAssigned, ObjectRead) on the queue; per-frame drawing stays an effect interpreter task that
 reads a snapshot and never decides.

**B1-7 Pollers (S16-S18, S15). Low-Medium.** Hand-off through their own locks and snapshot copies (`adsb.py:552,590-600`, `metar.py:205`,
`network.py:224`, `lvars.py:336`); no foreign write into the engine. Non-serialisability is in *when* the engine sees the data: `metar(wait=False)`
returns `default` then `metar`/`cache` depending on thread timing (`weather_for` :1929), and `weather_for` caches the decision for 60 s (10 s on a miss,
:1922,1986). Same engine inputs give different weather by thread timing (H6). Event model: WeatherArrived(station, metar), NetworkPicture, LiveTraffic.

**B1-8 Output order (S2/S4/S1). Low-Medium.** `speak` synthesises on the caller's thread (:3269, up to 4 s warn) and only then enqueues to the player
(:3301), while `emit("atc")` was already published. Two speakers (tick and handler) can enqueue in the opposite order to their decisions; the
UI transcript and audio then disagree. Event model: Say(id, text) effects, ordered by the core, interpreted in order.

**B1-9 Crew (S20). Low.** `CrewState` is under `self._lock` (crew.py:346, 20+ uses); web `crew.say` (server.py:874) and the tick both enter it. Residual:
`crew.follow` runs in the tick and calls `first_officer_transmits` -> `handle_text` (engine.py:753-763), a pilot call generated inside the tick
(B2-5).

**B1-10 Voice/clone-model switching (S23). Low.** `use_cloned_voices`/`voices_installed` (engine.py:845,860) run on installer/settings threads
while the tick synthesises. Not read in depth: UNVERIFIED beyond the call sites.

What the harness already serialises: units (tick, `ENTRY_POINTS` engine_hooks.py:55-60, `handle_text`, `_handle_transmission`, workers started via
the `threading` proxy in `wilcoatc.engine`, :1290). What it cannot: any call outside those (`atis_for`, `weather_for`, `ground_layout`,
`begin/end_transmission`, `want_simulator`, `use_*`, `rebind_ptt`, `spawn_on_runway`, direct attribute writes, `snapshot` reads); threads created
in other modules (HI-08: metar, network, lvars, groundvehicles, controllers, adsb); SimConnect callbacks (HI-06: only nested ones are muted). Also the
lock makes recording differ from production (summary 8). In S0, 39,813 of 52,975 ambient items carry `overlap`: they ran while a unit was open
on another thread, i.e. the interleaving is real in the recording, not hypothetical.

## 3. BREAK 2: work the engine spawns for itself

| # | Trigger / cadence | Code path reached | Replaced by |
|---|-------------------|-------------------|-------------|
| B2-1 | Tick loop: `poll_interval_s` 0.25 s + tick duration (S0: period median 0.67 s, tick up to 32 s, engine.py:3351-3357). A tick with a long `speak` (:3269) or a slow query stretches the period. | everything in `_one_tick` (:3363-3540): ~30 watchers, traffic, crew | ClockTick(t) (or SimTick(t, state)); the cadence belongs to the driver, not the core |
| B2-2 | Deadlines read from `time.monotonic()/time()` inside the tick: `_follow_region` 20 s (:4524-4531), `_explain_empty` (:2476), `weather_for` TTL 60/10 s (:1920-1922,1986), `_say_held_reply` gap 0.6 s (`_frequency_clear_at`), `TRAFFIC_STALE_S` 25, `EXCHANGE_MEMORY_S` 90 (:4290,4297), `CENTRE_CHECK_S` 10, `CENTRE_RETRY_S` 60 (:5745,5552), `BACK_AGAIN_S` 600, `REOFFER_AFTER_S` 90, `LAST_MOMENT_S` 30, handoff grace `handoff_grace_s` 25 (config; :6286,5421), touchdown/rollout `ROLLOUT_WINDOW_S` 60, `BOUNCE_S` 5, `FULL_STOP_AFTER_S` 20 (:4900-4995), `VECTOR_GAP_S` (arrival.py:884), controller.py:2546,2782,4807 (H7), `Instruction.issued_at` default clock (session.py:97) | readback chase, handoffs, vectoring, landing report, ATIS roll, held reply | every event carries `t`; the core compares `t` to stored deadlines; ClockTick only when nothing else arrives |
| B2-3 | Readback clock (H5): `Instruction` issued_at/prompted_at (session.py:129-156), `pending.hold_off()` re-armed every tick while `player.busy or microphone.recording or _busy.locked()` (engine.py:5362-5365), `COPILOT_READBACK_WAIT_S` 12 (:5386) | `_chase_readback` -> `brain.chase_readback` -> `speak` | Say(id) + PlaybackDone(id) -> clock starts at completion. No existing callback: `PlaybackItem.on_done` exists (audio/io.py:423,499) but is unused (grep) |
| B2-4 | Workers started by the engine: S8 `_ask_for_ground` (:3746, once per ident via `_ground_asked`; trigger: on-ground field, destination within 60 NM `LAYOUT_AHEAD_NM`, traffic field); S9 `_ask_for_approaches` (:3792; trigger: first `atis_for` of a (field, language, region)); S10 `follow_facilities` (:1082, once per airport); S11 SimBrief (:897); S12 liveries (:1039). Completion writes state (B1-5). Sim answers may be `None`: brain falls back to invented taxi routes (H6). | brain `approach_for`, taxi planning, ATIS, `tune` | StartWorker effect + WorkerDone(kind, ident, result \| unavailable); state holds unknown/loaded/unavailable |
| B2-5 | Crew: `crew.follow(previous,state,session)` every tick (engine.py:3507); scheduled lines (`BOOK_EVERY_S` 2, `ANSWER_DELAY_S` 1.2, `_radio_call_at` + `CALL_SLACK_S`, crew.py:2326-2345), and it calls `handle_text(speaker="first_officer")` (engine.py:753-763) i.e. the engine feeds itself a pilot call | decision path of a pilot call, with no external event | the crew becomes a sub-machine fed ClockTick that emits `PilotCall(speaker=FO)` into the same queue |
| B2-6 | Traffic injector: `traffic.advance(now)`, `poll(now,...)`, `confirm(has, failed, now)`, `simtraffic.sync(positions, now)` each tick (engine.py:3558,3571,3844ff); `_keep_traffic_real` creates AI via SimConnect, waits for `on_assigned` or `ANSWER_WITHIN_S` (aitraffic.py:1158) / `settle_s` 3 s swaps, then `confirm` promotes it to the frequency; `_traffic_queue` drained by `_speak_from_the_queue` (:4392) | invented flights speak and move without any pilot input | ClockTick for advance/poll; ObjectAssigned/ObjectRefused events for confirm; traffic stays outside the core per the plan |
| B2-7 | Simulator retry: `_next_sim_try = now + max(2.0, reconnect_interval_s=10)` (:1337-1360); `attach_simulator` is a blocking connect on the tick thread | rebuild of `source`, GSX bridge, traffic attach, `begin_session` (:1290-1310,1384) | SimLinkLost/SimLinkUp events from an adapter that owns the retry timer |
| B2-8 | Pollers with own cadence: ADS-B `poll_s` 6 s (adsb.py:605-611), METAR refresh, network `refresh_s` 120 s (network.py:253-267), lvars pump `PUMP_S` (lvars.py:480-486), joystick poll 60 Hz (controllers.py:565,578), controller watch (:176), level meter idle 0.5 s (io.py:1025), panel state pump 0.4 s (server.py:2153) | feed data the tick reads | adapters outside the core; their output arrives as events |
| B2-9 | Per-frame draw loops on the sim thread: `SimTraffic.on_frame` (aitraffic.py:1588, next-draw `1/rate_for(distance)`), vehicles `on_frame` (groundvehicles.py:1213), `MotionEngine` | write poses to the simulator | pure effect interpreters; not part of the core |
| B2-10 | Blocking self-confirm: `set_com` sends, sleeps `CONFIRM_STEP_S` 0.15 up to `CONFIRM_S` 1.2 and re-reads (sim/source.py:760,844-846), on the caller's thread | web `tune` or tick | SetFrequency effect + FrequencyConfirmed event from the next SimTick |
| B2-11 | Stuck-transmit watchdog: `microphone.recording_for` (device-side `time.monotonic`, audio/io.py:75) vs 60 s / 2x `max_transmission_s` (engine.py:2739-2790); ends the transmission from the tick | `end_transmission` -> new worker | ClockTick compares `t - ptt_down_t`; emits ForceRelease |
| B2-12 | Debounce: `_debounced_ground` counters (`_ground_seen`, `_ground_disagrees`, engine.py:4876) and `_tuned_by_us` | per-tick state | pure state in the core, fed by SimTick |

Everything in B2 is replayable today only because the harness virtualises the clock (`replay/clock.py`; time frozen inside an item, HI-17) and
replays workers as units. What it cannot do is replay a worker that **nothing in replay starts** (B1-4/HI-31).

## 4. The ambient thread of S0

Measured (stream pass over all 224,770 items; `amb` = 52,975, 23.6 %):

| ambient item | count | first / last (s) | median gap |
|---|---|---|---|
| `simtraffic.has` | 24,977 | 389.8 / 2684.1 | burst of 2 (`ARG2938`, `TAM2617`) |
| `microphone.@recording` | 9,640 | 13.7 / 2684.1 | 0.313 |
| `player.@busy` | 9,533 | 13.7 / 2684.1 | 0.328 |
| `online.@enabled` | 8,665 | 362.9 / 2684.1 | 0.297 |
| `weather_provider.metar` (+1 `nearest_metar`) | 40 | 362.9 / 2676.4 | 60.14 |
| `radio_log` (`atis`/`airport` decisions) | 9 | 13.7 / 1774.6 | 60.3 |
| `ui` ("Transmitting...", "Nothing heard"), warm-up lines | 99 | 0 / 2577 | n/a |

Evidence it is `snapshot()` (server.py:1993-2130) and nothing else:
 - Each burst is exactly `online.enabled` (via `atis_for` -> `_online_atis`, engine.py:2089), `microphone.recording` (server.py:2111),
   `player.busy` (:2112), then `simtraffic.has` once per traffic strip (`_traffic_strips`, :1915). Same order as the code, repeated 8,665 times.
 - Gap histogram of `microphone.@recording`: 4,305 of 9,639 gaps are 0.4 s (= `asyncio.sleep(0.4)` of `_state_pump`, :2153), the rest 0-0.3 s: a second
   caller (the sim toolbar panel polls `/api/state`; comment at server.py:1944 "asked twice a second by the panel in the simulator", `/api/state` :145).
   8,665 bursts in 2,322 s = 3.7 Hz against 2.5 Hz for the pump alone.
 - `metar` gap median 60.14 s = the 60 s TTL in `weather_for` (engine.py:1922). `online`/`metar` start at 362.875, the instant `ident` becomes known
   (the first station/position); `has` starts at 389.75 with the first strip; mic/player from 13.7 s, the first snapshot (`ident` empty skips weather).
 - Every ATIS letter roll in the session is ambient: `radio_log what=atis` R (363.0), R (390.2), S (450.4), T (1594.1), U (1654.3), V (1774.6), all
   `amb`; the one `airport` row of a worker (SABE, 510.2) is in a unit. The approaches worker for KBFI starts 0.03 s after the ambient `airport` row
   (362.9): HI-31's chain is `snapshot` -> `atis_for` -> `_ask_for_approaches`.
 - The ambient `ui` "Transmitting..."/"Nothing heard" and `radio_log powered` rows are the PTT thread (pynput) and the radio-power read; `Loading
   speech recognition...` is the main thread in `warm()` (engine.py:6479).
Still unknown: (1) the **thread name** (not recorded: `Recorder.emit` stores no thread, `recorder.py:92`; only unit ids in `overlap`); whether it is the
event-loop thread or an anyio `to_thread` pool thread. (2) **The contradiction**: the file is `console` (cli.py:1443-1470 `cmd_run`), which starts
no server and no `Broadcaster` (grep: uvicorn only in desktop.py and web/server.py), and the header has no argv. Either it was launched as `gui`/`app`
or something else reads these same five things; I found no other reader in `wilcoatc/` (grep). (3) What the second caller was (browser tab, MSFS panel).
UNVERIFIED: the real process; only the pattern is established.

## 5. What this means

Facts for the harness
 - The recorder's `amb` flag marks "no unit open on this thread" (recorder.py:99-103) and `overlap` lists open units of other threads; neither names the
   thread, so ambient items cannot be attributed. Replay stops at the first ambient-started worker (HI-31).
 - Only engine-module `threading` is proxied (engine_hooks.py:1290,1638); S13-S18 run unproxied and write only through recorded boundaries (HI-08).
 - Recording serialises units, replay is single-threaded lockstep. Production is neither.
Recommendations (not decided)
 - Record `threading.current_thread().name` on every item; make every foreign-thread entry a unit (at least `atis_for`, `weather_for`, `ground_layout`,
   `begin/end_transmission`, `want_simulator`, `use_*`, `crew.say`, `snapshot`, settings mutators), as HI-31 proposes. Cheapest honest option for the next
   recording: `snapshot()` wrapped as a unit named `panel:snapshot` (it decides ATIS letters, so it IS an input).
 - Until then record with no panel client attached (HI-31 already says so) and with a recorded launch command in the header.
 - Do not "fix" HI-31 by starting `_ask_for_approaches` in replay: S0 shows that is whack-a-mole (HI-31 text).
 - Measure separately recordings with the unit lock off (`--no-serialize`, HI-16) to see how often B1-1 interleavings occur.
Recommendations for the new core
 - Single input queue; one consumer; effects returned, never performed in `step`. Events: SimTick(t, AircraftState), ClockTick(t), PilotCall(t, text, lang,
   speaker, confidence), PttDown/PttUp(t), Transcribed, WorkerDone(kind, key, result|unavailable), WeatherArrived, NetworkPicture, LiveTraffic, ObjectAssigned/
   ObjectRefused, PlaybackDone(id), SimLinkUp/Lost, ConfigChanged, FlightChanged, Tune, AtisRequested.
 - Effects with ids: Say(id), StartWorker(kind, key), SetFrequency, SimWrite. Completion events carry the id (H5).
 - The panel reads a published `PanelState`; no UI endpoint may call a function that can write (`atis_for`, `weather_for`, `ground_layout`, `tune`).
 - Each worker completion is idempotent by key (`_ground_asked`, `_approaches_asked` become core state).
 - Deadlines are stored as absolute `t` in state and compared on every event; ClockTick only guarantees an event at least every N ms.

## 6. Open questions for the user

1. How exactly was S0 launched (`record -- console ...` or `gui`/`app`)? Was a browser or the MSFS toolbar panel open? Without it the ambient thread
   cannot be named, and a faithful re-recording cannot be planned.
2. Is the panel allowed to keep calling `atis_for`/`weather_for` in the new world (ATIS letter rolled by the UI today), or must the letter roll become a
   core decision on weather/clock events, accepting a behaviour change?
3. Is the unit lock acceptable as "the" definition of serial for recordings, given it removes ticks for 6-9 s during a spoken call (production does not)?
   Or should recordings run with `serialize=False` and units marked overlapping (HI-16)?
4. Should a typed call and a spoken call be one PilotCall path with one "busy" rule (today only spoken is refused when busy, typed always runs)?
5. Is `want_simulator`/settings-driven `begin_session` in the middle of a tick something to preserve (flight reset at any moment), or may
   FlightChanged be applied only between steps with the same results?
6. Which of B2-8's pollers stay in the new world as threads (adapters) versus being driven by ClockTick?

## Not verified
 - SimConnect wrapper threads (library not installed on this machine); whether `serve()` runs the loop on the main thread in `gui` mode.
 - Why one tick took 26.5 s at t=363 (seq 10354: only ~25 in-unit items; cause unread).
 - Voice/installer/update threads beyond their call sites; `llm/understanding.py` blocking calls (provider off in S0).
 - That any B1 interleaving actually occurred in production; all are derived from code order. Only B1-4 is observed in S0.
