# WilcoATC brain migration: Phase 0.2 scenario list

Status: DRAFT for the user's sign-off (plan section 6.3, step 0.2). Nothing here has been recorded.
Author: the Scenario agent. Branch `brain-migration`, repo `/Users/herno/WilcoATC`. No file under
`wilcoatc/` or `tests/` was touched; the only files written are in `docs/scenarios/`.

Companion file: `RECORDING_GUIDE.md` (commands, config files, how to validate a recording).

Every `file:line` below was read in the current tree (`brain-migration` = `v2.0.0` + harness + plan
docs; the legacy code under `wilcoatc/` outside `wilcoatc/replay/` is byte-identical to `v2.0.0`,
checked with `git diff --stat v2.0.0 brain-migration -- wilcoatc ':!wilcoatc/replay'`, empty).

## 0. Settled decisions (2026-12-05) and still open

Settled by the user (applied throughout both files):

1. Airports: SAEZ (Ezeiza, EZE) and SABE (Aeroparque, AEP). The user confirmed both have GND and TWR and both have ATIS
   (the user can tune it). The flight is normally SAEZ -> SABE. SAEZ has two intersecting runways (believed 11/29 and 17/35,
   user to confirm), which suits W5; the user can force weather. The scenarios are assigned to SAEZ (departures, circuits,
   runway change) and SABE (arrivals, ILS); the code does not care that neither is a GA field. No US field and no AFIS field is assumed.
2. Region: Argentina is ICAO. `flight.region` stays auto (not pinned). Expected controller answers are region-neutral: where
   the code's answer differs by region (`controller.py:2625` "land after", `:2633` FAA branch, `:3232`/`:3268` joins and VRPs,
   `:1673` `region_for` in the SVFR conditions) the scenarios say "observe, do not assert wording" and record only the structure
   (intent, instruction kind, readback items). ICAO/FAA differences are not analysed further (user decision).
3. Input: MIC (push to talk) is the default for every scenario, to catch unexpected dialogue. The recording stores the recognised text
   as an `stt` item (the harness stores no audio, `engine_hooks.py:1884` passes `audio=None`); replay uses the recorded transcript.
   No recording is typed (W1 was removed, 2026-12-06).
4a. Time of day: several scenarios have a real-clock daylight requirement (listed as `Time requirement` in each scenario's preconditions). The simulator's time and weather do not count.
4. ADS-B OFF in every scenario. VATSIM off. LLM off. Panel traffic buttons (spawn on runway, GSX vehicles toggle, debug triggers) must
   NOT be used during a recording.
5. Routes: SimBrief loaded from the panel AFTER start-up (recorded path `apply_flight_plan`). Never a `.pln`, never SimBrief
   `load_on_start`. Reason: logged OPEN-1 (section 6.6).
6. W2 and W4 use a SEED-SEARCH procedure instead of "opportunistic attempts" (see W2, W4, section 6.10).
7. G5 (AFIS) is DEFERRED: no suitable airport. Text kept, removed from the active count and the time total.
8. Synthetic twins (section 7) stay drafts; the decision to build them is postponed to Phase 2. Section 8 is unchanged.
9. Aircraft and profile: every flown scenario except A1 is flown in the MSFS Cessna 172 (IFR-capable) with `flight.profile: general_aviation`
   and an explicit `flight.callsign` (the aircraft's registration as the user will say it; the configs below carry `N172SP` as a
   placeholder until the user confirms the real one, see "Still open"). Levels are cleared by the controller: the user normally flies
   FL040 or FL045, so scenarios say "observe, do not assert" and use C172 levels (FL040, FL045, FL060), never an airliner level.
   Argentina's transition altitude is 3000 ft in WilcoATC (VERIFIED: `transition_altitude("SAEZ")` and `("SABE")` both return 3000,
   `navdata/db.py:403`), so every one of those levels is spoken as a flight level ("flight level zero four five", VERIFIED with
   `speech.altitude(4500.0, "faa", 3000)`).
10. The one airliner recording is R6 = A1 plus the old W3 (section 4a): a medium airliner, `flight.profile: airliner`, an airliner SimBrief plan with a STAR from SAEZ to a field about 90 nm or more away (the old A1 was SAEZ to SABE with no plan; the
    old W3 was a C172 arrival from 90 nm, too long to fly, so it moved here: user, 2026-12-06). The code paths that depend on the airliner profile are covered ONLY by A1: approach lines (`approaches.py:255-357`, called from
    `controller.py:3639` and `arrival.py:931`); the arrival stand (`controller.py:2130`, `ground.py:448-494`); the callsign form (`engine.py:1627`); the wake caution (`controller.py:3016`, `trafficinfo.py:205`); cabin crew and the
    airliner-only touchdown callouts (`crew.py:713,750-752,1108,1508`, `profile.py:83`). GIVEN UP by the merge: the default cruise level (`controller.py:4662-4671`), because a plan's level overrides it (`engine.py:937-938`) and the arrival
    needs the plan. The first officer is NOT gated by the profile, only by `immersion.copilot` (`crew.py:722-723`); G1 no longer has one, A1 is the only recording with the crew on and the gate for the Phase 3 deletion of `last_clearance` and `log`.
11. The list is FINAL (user, 2026-12-06: "commit to this"; no further merging): 6 recordings now (R1 to R6, section 1a) plus W2 and W4 after the seed-search script; W1 removed, G5 deferred. One flight per recording: one takeoff,
    one landing, nothing after a landing.

Still open:

* NEW, pre-flight: a SimBrief plan for a C172 (SID, STAR, step climb) is not confirmed: the user has not checked that his SimBrief has a C172
  profile. G1 and W6 need it (their preconditions say so); without it those two cannot be recorded as designed.
* NEW: which airliner the user owns in MSFS 2024 (A320 or B738, NOT a heavy) for A1.
* NEW: whether SABE's layout has airline stands (A1 taxi-in; `ground.py:448-494`). UNVERIFIED.
* NEW: how the real registration is spoken and recognised. The code side is VERIFIED on the Mac: `every_language("LV-ABC", "C172", dialect="icao",
  airline=True)` gives the spoken form "Lima Victor Alpha Bravo Charlie" and the short form "Alpha Bravo Charlie", and `IntentParser` parsed
  clearance, taxi and takeoff calls with either form (`request_taxi`, `request_takeoff`). Whether the speech recogniser hears an Argentine
  registration the same way is UNVERIFIED: a pre-flight item (try it in Scenario 0, step 5).
* NEW, A1 only: whether the user has GSX, and how a pushback is done without it (UNVERIFIED), and the MSFS assistance options
  (autopilot, auto-rudder, takeoff assistance, AI copilot, MSFS's own ATC), all UNVERIFIED and to be decided together before the flight.

* Nav data at SAEZ and SABE (frequencies, SIDs, STARs, ILS) is UNVERIFIED. The user will run `python -m wilcoatc freq SAEZ` and
  `freq SABE` (pre-flight, section 2.3). Nothing in these files was checked against real SAEZ/SABE data.
* Controller speaks English at SAEZ/SABE: confirmed by the user (2026-12-05).
* SAEZ runways 11/29 and 17/35 and an ILS at SABE: confirmed by the user (2026-12-05). The user expects a centre position for a 300+ nm
  route out of SAEZ; the `freq` output in Scenario 0 confirms it.
* `freq SAEZ` / `freq SABE` output: not in the `SCENARIO_LOG.md` entry when Scenario 0 closed. The centre check (section 2.5, step 3b) collects it, together with the A1 destination.
* NEW (2026-12-06): the A1 destination (about 90 nm or more from SAEZ, with an ILS, a STAR, an arrival position, Tower, Ground and ideally an airline stand): to be chosen with the user from the `freq` output.
* Launch mode for all recordings: DECIDED, `gui` (S0b recorded and stopped cleanly in it, 2026-12-06; see `SCENARIO_LOG.md`).
* How the recordings get from the user's Windows machine to the tech lead's machine: decided in Scenario 0.
* G5 (AFIS) deferred: no suitable airport; user to decide later.
* Seed-search script not built (TODO for the tech lead, own tool outside `wilcoatc/replay`).
* Derived recordings (section 7) pending.
* OPEN-1 harness extension (record `SimFixes`) not built; will be its own commit.

## 1a. Summary (one screen)

FINAL LIST (user decision 2026-12-06, "commit to this": no further merging). Scenario 0 (setup) is closed (`SCENARIO_LOG.md`). The 12 flown scenarios of the first list are now 6 recordings to fly (R1 to R6) plus W2 and W4 after the seed-search
script; W1 was removed and G5 stays deferred. One recording is ONE flight: one takeoff, one landing, nothing after a landing (R1's touch and go belongs to G3's circuit work). The old IDs (G1 to G4, W2 to W7, A1) stay as the names of the SEGMENTS
that make up a recording: their sections below are the detail, and section 1b says how segments are joined. Aircraft: the MSFS Cessna 172 with `flight.profile: general_aviation`, except R6 (a medium airliner). Minutes are the author's estimates, not
measured. "Traffic" = needs other aeroplanes (invented by WilcoATC or the simulator's own AI). Nothing needs ADS-B or VATSIM (section 6).

| Rec | Segments | What you fly | Aircraft | Airport (nav data UNVERIFIED) | Needs | Min | Protects (plan item) |
|-----|----------|--------------|----------|-------------------------------|-------|-----|----------------------|
| 0 | Setup (closed) | nothing: machine, install, nav data, push to talk, launch mode, rehearsal | none | SAEZ and SABE data check | none | 45 | a recording that validates and replays identically twice (done); the centre check (3b) is a follow-up |
| R1 | G3 then G4 | VFR: taxi, takeoff, circuits with a touch and go, leave the frequency, rejoin from outside, unannounced go-around, land, taxi to parking | C172 | SAEZ | none; real-clock daylight | 30 | DECOUPLE circuit+tower; H3, H7; Circuit and VFR; `go_around` VFR branch |
| R2 | G1 (with the old W1 readback cases) | IFR departure from the ramp: Ground issues the clearance, readback cases (silence, three wrong, a request while owed, say again, wrong squawk), taxi, tower, takeoff, first step climb. No first officer | C172 | SAEZ, plan to SABE | SimBrief plan for a C172 | 22 | H3 phase inference, H5, H7, Readback, Clearance, Contact, GroundOps, RunwayOps, Departure/Climb/Sid watches, MOVE of `Instruction` |
| R3 | G2 plus W7's go-around | arrival, ILS, hand flown (no autopilot): start 28 nm out, natural check-in (approach data loaded, no early ILS request), descent and vectors, announced go-around at 500 ft, vectors again, ILS, land, taxi in | C172 | SABE | none; real-clock daylight | 30 | H1, DECOUPLE descent+vectors, approach clearance, tower; IFR go-around; GroundOps inbound |
| R4 | W5 | Special VFR refusal, then a runway change (weather edited live in MSFS) | C172 | SAEZ (two crossing runways) | real-clock daylight; weather edit | 12 | `RunwayWatch`, B3 (`arrival_runway` writes), `_special_vfr`, H3 |
| R5 | W6 | en route centre: from cruise, plan step climb, direct, deviation, off-route | C172 | SAEZ, route 300+ nm | centre check (3b); SimBrief plan with a step | 14 | `RouteWatch`/`routing.py`, Enroute, Contact |
| R6 | A1 then W3 | airliner gate to gate with the route arrival: crew on, clearance, pushback, taxi, takeoff, climb, centre, descent request, speed, hold, ILS, land, stand | medium airliner (A320 or B738; open) | SAEZ to a field 90+ nm away (to choose) | tech lead present, live; airliner plan with a STAR; HI-21 to HI-24 | 65 | airliner paths (decision 10), crew reads of the session and the Phase 3 gate, H1 (hold, speed, descent), H7, approach lines, arrival stand |
| later | W2 | open exchange (stand by, held reply, first call missed, emergency) | C172 | SAEZ | invented traffic, seed search | 12+ | H4, H2, H9, Router priority |
| later | W4 | arrival with traffic ahead (could move to the airliner: a C172 cannot fly the 210 kt it is told; undecided); the one scenario that covers the occupied-runway and the unprompted landing clearances | C172 | SABE (or SAEZ), ILS | traffic, seed search | 12 | H1, H2 (C edges), `landing_or_withheld`, `_runway_owed` |
| deferred | G5 | AFIS aerodrome circuit | C172 | none chosen | none | (12, not counted) | `afis.py` (5 `.phase` writes, 3 private brain calls), H3 |
| removed | W1 | (see section W1) | | | | | its readback cases are in R2; the taxi-layout race was dropped |

Total of R1 to R6: 30+22+30+12+14+65 = 173 minutes (R6 is 38 plus about 27 for the route arrival). Without R6: 108 minutes.

Depends on something not built yet (so the recording cannot be made until it exists):

* W2 and W4: the seed-search script (MIGRATION_LOG OPEN-4). They might also need a lenient replay mode for static queries (HI-14); undecided, postponed. The base flight is recorded first, the script runs, then the real recording is made.
* No recording depends on the harness extension for `SimFixes` (HI-01 in `docs/HARNESS_ISSUES.md`): all use SimBrief or no plan.
* R6 depends on the user's pre-flight choices (which airliner, GSX or not, assistance options), on the destination chosen in the centre check, and on the harness crew gaps HI-21 to HI-24 (`docs/HARNESS_ISSUES.md`): it is the first recording with the crew on for a full flight. It needs the tech lead present for the whole flight.
* R2 and R5 depend on a SimBrief plan for a C172; R5 also on a centre position existing for the route (section 2.5 step 3b).
* Derived recordings (section 7) are a proposal; no recording depends on them.
* Gaps that stay uncovered because the harness cannot record them are in `docs/HARNESS_ISSUES.md`.

Coverage gaps that no user recording can close are in section 6 (config toggles, ADS-B, VATSIM, panel buttons, exceptions as control flow). Given up on 2026-12-06: the taxi-layout "absent" case (W1) and the airliner default cruise level (A1 and W3 merged).
The traffic toggle (H9) has a synthetic stand-in; H4, H5 and H6 have cheap synthetic twins to run beside the recordings (section 7, drafts).
Contradictions between the plan and the code are in section 8.

## 1b. How the segments are joined (the flight plan of each recording)

Only R1, R3 and R6 join more than one segment; R2 is G1 rewritten, R4 is W5 and R5 is W6 as written. The detail of every step is in the segment's own section; this section gives the order, the join, and what changes.

### R1: G3 then G4 (VFR at SAEZ)
* Fly G3 steps 1 to 6 as written: taxi, takeoff, circuit 1 with the touch and go, circuit 2 with the base report left out so the tower chases it.
* Join: do NOT fly G3 steps 7 and 8 (the full stop). After the chase, climb out, `<CS>, leaving the frequency` (parser `report_leaving`; expect `frequency change approved`), and fly out 8 to 10 nm at 2,500 ft AGL, 100 kt, level. Turn back
  and flow into G4 step 1: tune the Tower and call `five miles <direction> at two thousand five hundred, inbound for landing` (say the information letter only if you have it; do not press the panel ATIS). Then G4 steps 2 to 4 (join, final,
  unannounced go-around below 500 ft, second circuit, landing with `full_stop`), and G3 step 8 (vacate, taxi to parking).
* UNVERIFIED: that the brain takes an inbound call after `report_leaving` as a fresh arrival and not as a continuing circuit flight (`session.contacted`, the circuit state): observe, do not assert; if it answers oddly, the recording is still valid
  (it is today's behaviour). One takeoff only besides the touch and go; one landing only (the touch and go is G3's own content).
* Verify: G3's verify without the `request_landing full_stop` of circuit 3 (that call is G4's), then G4's verify; add the `report_leaving` row.

### R3: G2 plus W7's go-around (arrival at SABE), pilot checklist in `R3_CHECKLIST.txt`
* Decision 2026-12-08 (user): W7's early ILS request is DROPPED. The "approach data not loaded yet" answer from the database is a known bug and is not to be preserved in the new core; record the case real users meet (data loaded). The `decision approach` source is noted, not asserted. The checklist and the config are `R3_CHECKLIST.txt` and `configs/R3.yaml`.
* Start: airborne 28 nm from SABE on the ILS 13 centreline (34.2977 S, 58.8835 W), 6,000 ft, about 110 kt (100 kt ground speed or more), magnetic heading about 133 (the ILS 13 course; the nav data's 124 is true), 1x. Hand flown: no autopilot. Config `configs/R3.yaml` (`destination: SABE`, `cruise_altitude_ft: 6000`, `departure` empty), no route, no SimBrief. Waypoints on the centreline (from the nav data): FDO VOR-DME 114.4 (10.5 nm out, 0.7 nm off), OP NDB 260 (4.3 nm), P NDB 280 (1.4 nm); the checklist uses them in place of distances.
* Tune Approach 120.6 about a minute before the recorder starts, then check in (`with you flight level zero six zero`, G2 step 1) and say nothing else until asked. Fly G2 steps 2 to 5 (unprompted first descent, expect-approach and vectors, approach clearance, tower, `established`, `cleared to land`), but at about 500 ft AGL on final say `<CS>, going around` as power goes in (W7 step 4; before climbing, or the tower calls it and it becomes the unannounced case) and climb to the missed-approach altitude.
  Expect the go-around instruction, the handoff back to Approach at about 700 ft AGL, the vectors and the approach clearance again, the tower again and `cleared to land` (W7 step 5); land and finish with G2 step 6 (rollout, Ground, inbound taxi to the stand).
* R3b targets (R3 of 2026-12-08 missed them: runway mismatch 31 vs 13, COM1 never on Tower after the second handoff, recogniser wrote \"Establish\"): (1) Tower's `cleared to land` on the first approach, in the 13 cone; (2) a second Tower `cleared to land` after the go-around (`re_established`), with COM1 on Tower; (3) Approach's `approach_clearance` decision and the handoff to Tower on the first approach. Gates: surface wind from about 130 at 10 to 12 kt so ATC works 13; Approach's first call names 13; COM1 active 118.85 before the call; read the heard text after each call.
* Landing clearance coverage (decision 2026-12-08): kind 1 (reply to a call: `_tower_check_in_on_final`, `_issue_landing`) by R3b, R6 and R1; kind 2 (unprompted, `ArrivalWatch._tower`) and kind 3 (runway occupied: `landing_or_withheld`, the `decision landing_clearance` row) by W4, where Tower says continue approach and then clears by itself. A check-in beyond 10 nm also gets \"continue approach\" from `_issue_landing`, but Approach hands off inside 10 nm in a normal arrival, so the reply path is what an ordinary arrival meets. (The unprompted clearance writes a plain `decision landing_clearance` row with no `said`; the occupied paths write `said`.)
* UNVERIFIED: the wording of the go-around instruction and the altitude (field elevation plus about 2,500 ft unless the data publishes one), and whether Approach asks for a check-in after the go-around handoff. Verify: W7's (`decision go_around seen false announced_on TWR`, two `cleared to land` transmissions (`rk atc` rows whose `instruction` is `landing_clearance`; the `decision landing_clearance` row is written by an unprompted clearance (`ArrivalWatch._tower`) and by the occupied-runway paths, never by a clearance given as the reply to a call, so none is expected when you say `established`: found on R3 2026-12-08)) and G2's (`descent`/`vectors`/`approach` decisions, `unprompted` rows, phases, `taxi_route inbound true`).

### R6: A1 then W3 (airliner, one flight)
* Fly A1 steps 1 to 6 (boarding, clearance with the first officer's interphone, pushback, taxi, takeoff), then the changed steps 7 to 9 (climb, centre and descent request, speed, hold, ILS: the old W3 at jet speed), then A1 steps 10 and 11
  (landing, taxi-in and parking). Everything else is A1 as written, with the changes listed there (plan filed, no default-level check, destination 90+ nm away).

## 1. How I verified, and what is not verified

Verified by running (macOS, `.venv/bin/python` 3.13, scratch scripts outside the repo, nothing written
under `wilcoatc/` or `tests/`):

* The phrases in section 2.1 (the sentences, with placeholders filled by "Delta one two three" and fixture-style station names) through
  `wilcoatc.atc.intents.IntentParser.parse` (rules only, no LLM). The intent shown is what the parser returned. The interphone sentences
  were checked with `interphone.parse` and a first-officer name of "first officer"; the engine's own list of names was not checked.
* Controller answers, readback chase times, the "narrowing" of a corrected readback, the open exchange
  with first-call-missed, the traffic toggle, a VFR circuit chain and an IFR arrival chain, by driving
  the real engine headlessly on the fictional KTST/KDST fixture (`wilcoatc/replay/fixture.py`) under the
  virtual clock, the same way `wilcoatc/replay/scenario.py` does. These prove behaviour of the code,
  not of any real airport.
* The recorder command line (`record -o F -- --version` and `record -o F -- console --no-sim ...`) up to
  the point where the engine needs `nav.sqlite`.
* For the C172 and airliner versions (2026-12-05, `.venv/bin/python` on the Mac): the spoken forms of `LV-ABC` (C172) and `ARG123`, `DAL123` (A320/B738)
  through `callsigns.every_language`, and `IntentParser.parse` on clearance, pushback, taxi and takeoff calls with those forms; the transition
  altitude of SAEZ and SABE (3000 ft, `navdata/db.py:403`); the spoken form of 3000, 3500, 4000, 4500, 6000 and 33000 ft with that
  transition (`speech.altitude`); `Route(()).minutes_to_cruise(33000.0)` (18, the rate rule, no plan). Nothing else was run, and nothing about
  MSFS, the C172 or the airliner in the simulator.

NOT verified, and I say so wherever it matters:

* Anything on Windows, with MSFS 2024 or real SimConnect (the harness itself has never run there,
  `docs/REPLAY_FORMAT.md:149-179`).
* Any real airport's data (frequencies, runways, ILS, STARs, taxi layout, circuit side).
* The panel (`gui`/`app`) path under the recorder. The `console` path is the one I exercised.
* Whether recordings with invented traffic replay identically (the harness never showed that the
  random proxy and hash shim matter, `docs/REPLAY_FORMAT.md:170-174`). The Phase 0.4 verifier must
  replay each recording twice and diff before accepting it.

## 2. Conventions shared by all scenarios

### 2.1 What the parser understands (verified with `IntentParser`; speak naturally)

The phrases below are what the parser understands, not a script. Speak naturally on the microphone: the verifier checks the parsed
intent (`radio_log` `pilot` rows), not the exact words. `<CS>` is the spoken callsign: the C172 registration ("Lima Victor Alpha Bravo
Charlie" for `LV-ABC`, short form "Alpha Bravo Charlie") or, in A1, the airline form ("Argentina one two three" for `ARG123`); both
checked with `IntentParser`, see section 1. The altitudes and levels in the table are examples: the C172 scenarios use FL040, FL045 or FL060
("flight level zero four five"), whatever the controller gives. Station names are whatever the controller calls itself (the nav data's name for the position, e.g. the Ezeiza or Aeroparque
Ground/Tower name; UNVERIFIED). Numbers are spoken digit by digit.

| You say | Parsed as |
|---|---|
| `<DEL>, <CS>, IFR to <city>, information <letter>, request clearance` | `request_clearance` (+`atis_letter`) |
| `<GND>, <CS>, at the ramp, request pushback` | `request_pushback` |
| `<GND>, <CS>, request taxi` / `request taxi, VFR, closed traffic` / `request taxi for circuits` | `request_taxi` |
| `<TWR>, <CS>, holding short runway two seven, ready for departure` | `request_takeoff` (+runway) |
| `... holding short runway two seven, ready for departure, closed traffic` / `ready for departure for circuits` / `request touch and go` / `request low approach` | `request_pattern_work` |
| `<CS>, ready for departure, request left traffic` | `request_takeoff` (+`pattern_direction`) |
| `<CS>, request lined up and wait` | `report_lined_up` |
| `<DEP>, <CS>, passing four thousand two hundred, climbing eight thousand` | `check_in` (+altitude) |
| `<CTR>, <CS>, flight level two four zero` / `with you flight level two four zero` / `descending flight level one eight zero` | `check_in` |
| `<CS>, request descent` / `request lower flight level one eight zero` | `request_descent` |
| `<CS>, request flight level two five zero` | `request_climb` (+altitude) |
| `<CS>, request direct Alpha Bravo Charlie` | `request_direct` (+fix) |
| `<CS>, request deviation twenty degrees left for weather` | `request_deviation` |
| `<CS>, request holding` / `request holding at the next fix` | `request_hold` |
| `<CS>, request speed two one zero` | `request_speed` (+speed) |
| `<CS>, request vectors ILS runway two seven` / `request ILS runway two seven` / `request ILS approach runway two seven` / `request visual approach runway two seven` | `request_vectors` / `request_approach` |
| `<CS>, established on the localizer runway two seven` / `checking in, established ILS runway two seven` | `report_established` |
| `<CS>, field in sight` / `runway in sight` | `report_field_in_sight` |
| `<CS>, request landing` / `request landing runway two seven` | `request_landing` (+`full_stop`) |
| `<CS>, five miles final runway two seven, request landing` | `request_landing` (+leg final) |
| `<CS>, downwind runway two seven, touch and go` | `request_pattern_work` (+leg) |
| `<CS>, downwind` / `base` / `final` / `short final runway two seven` | `position_report` (+`pattern_leg`) |
| `<CS>, final runway two seven, full stop` | `request_landing` (+leg, `full_stop`) |
| `<CS>, final runway two seven, touch and go` | `request_pattern_work` |
| `<CS>, going around` / `missed approach` | `going_around` / `missed_approach` |
| `<CS>, runway vacated` / `runway vacated, request taxi to parking` | `report_runway_vacated` |
| `<CS>, request taxi to parking` | `request_taxi_to_parking` |
| `<CS>, request transition through your airspace` | `request_transition` |
| `<CS>, request VFR departure` | `request_vfr_departure` |
| `<CS>, request special VFR` / `request special VFR to leave the zone` | `request_special_vfr` |
| `<CS>, request flight following` / `request radar advisories` | `request_flight_following` |
| `<CS>, request divert to <airport>` / `request return to <airport>` | `request_diversion` / `request_return` |
| `<CS>, radio check` | `radio_check` |
| `<CS>, say again` / `standby` / `unable` / `roger` / `wilco` / `affirm` / `negative` | the obvious |
| `<CS>, Mayday Mayday Mayday engine failure` / `pan pan pan pan pan pan, low fuel` / `minimum fuel` | `emergency` / `urgency` / `minimum_fuel` |
| `<CS>, souls on board two, fuel remaining forty five minutes` | `emergency_details` |
| `<CS>, request airfield information` / `request aerodrome information` | `request_weather` (AFIS asks via a regex on the text, `afis.py:543-545`) |
| `<CS>, request QDM` / `request position` | `request_qdm` / `request_position` |
| `<CS>, leaving the frequency` | `report_leaving` |
| first officer: `First officer, what was our clearance` / `what did they say` / `what is our squawk` | interphone `question` (needs `immersion.enabled`, `interphone`) |

Phrases that look right and are NOT understood (checked): `request radar vectors` (UNKNOWN; use
`request vectors ...`), `request field information`, `request information`, `hold position`,
`confirm squawk`, `request ident`, `request radar service` (use `radar advisories`). A reporting point
named alone (`over Whiskey`) is UNKNOWN to the parser and is rescued only by the brain when that point
was asked (`controller.py:399-404`).

Readbacks: read back what was actually said, numbers in words. The items the controller checks are
`altitude_ft, heading, runway, squawk, frequency, hold_short, speed_kt` (`session.py:192-197`);
a clearance narrows this (`required_items`), a corrected readback narrows it further (G1, step 4).

### 2.2 Input and config

Default for every scenario: MIC with push to talk, to catch unexpected dialogue. The recording then holds an `stt` item for
each call (the recognised text; the harness stores no audio, `engine_hooks.py:1884` passes `audio=None`), followed by the engine's handling
of that text; replay uses the recorded transcript, not a recogniser. The recogniser's mistakes are therefore part of the golden: the
verifier (V0.5) checks that each `stt` text says what the scenario's intent says, and a mis-recognised call is re-spoken, not edited.
No recording is typed (W1 was removed, 2026-12-06; G1's waits are by the clock, not by the line). If typed input is ever needed, typed lines go to the panel's text box (`POST /api/say` -> `engine.handle_text`,
`web/server.py:911-919`) or the `console` mode (`cli.py:1494-1505`); both end in `Engine.handle_text` and produce a `pilot_text` item
(confidence 1.0). The `stt` path on a real Windows machine is UNVERIFIED (section 6.11). Do not change Settings or use `/flight` during a recording: config
changes after start-up are not recorded (section 6.1). Set everything in the config file before you start.

Common config for every scenario (`CFG-BASE` = the base block in `RECORDING_GUIDE.md` section 4; `CFG-W2` and `CFG-W4` are that file's W2/W4 blocks): LLM off (`ai.provider: none`),
no network provider (VATSIM off), `weather.online: false` (the sim's weather drives), live ADS-B off in every scenario,
SimBrief `load_on_start` off, `gsx.enabled: false` (A1 may turn it on, decided before the flight). Per scenario differences are listed under
"Config": every scenario except A1 sets `flight.profile: general_aviation` and an explicit `flight.callsign` (the C172 registration; `N172SP` is
a placeholder until the user confirms it); A1 sets `flight.profile: airliner`. The immersion switches are on only in A1 (first officer and cabin); G1 has them off. Language: English throughout (whether the controller speaks English at SAEZ/SABE is open, section 0). `flight.region` is left
on auto: do not pin it. The real clock,
not MSFS time, matters in these code facts: `svfr.is_night` (`svfr.py:93-100`, `datetime.now` at `:97`; it feeds W5's Special VFR) and
the "land after" branch of `landing_or_withheld`, which is only taken by day at the field for the ICAO/UK/DE regions
(`controller.py:2625-2626`). Note the real UTC time and whether it is day at Buenos Aires (UTC-3) for every recording.

### 2.3 Pre-flight checks for every airport

`python -m wilcoatc freq <ICAO>` (`cli.py:1807-1823`, `cmd_freq` at `cli.py:298`) must list the positions the
scenario needs, for SAEZ and for SABE. The nav data at these two fields (frequencies, SIDs, STARs, ILS) is UNVERIFIED: this is an open
pre-flight item for the user. The user has confirmed GND and TWR exist at both and that the ATIS can be tuned; nothing else was checked.
Also check in MSFS: the runway you start on or arrive at (SAEZ runway numbers believed 11/29 and 17/35, user to confirm), ILS where
required, and for G1/W6 (C172) and A1 (airliner, with a STAR) that SimBrief has a profile and gives a SID/STAR/step climb for it (open, section 0). Confirm the controller speaks English. If something is missing, tell me.

### 2.4 Phase 0.4 checks that apply to EVERY recording (V0)

1. `python -m wilcoatc.replay validate F` prints `ok: N items, complete` and exits 0.
2. Header: `format wilcoatc-replay`, `version 1`, `source_kind simconnect`, `sim_attached true`,
   `hash_unpinned false`, `llm.provider none`, `config` snapshot equals the scenario's config, and
   `navdb.sha256` equals the sha256 of the pristine `nav.sqlite` copy kept for that recording.
3. Replay is stable: `replay F --navdb <pristine nav.sqlite> -o RUN1` and again `-o RUN2`, then
   `diff RUN1 RUN2` says `identical`. If not, the recording is rejected or flagged non-replayable.
4. Scenario-specific checks below. They read the recording as JSON lines: `tx` items (what ATC said, with
   `station.position`), `radio_log` items (`rk` = `pilot` rows carry `intent`, `values`, `phase`, `owed`;
   `rk` = `atc` rows carry `instruction`, `owed`, `unprompted`, `why`; `rk` = `decision` rows carry
   `fields.what`), `sim_write`, `cmd`. The guide has a 30-line timeline printer that shows exactly these.
5. Input check (every recording): each call the scenario lists has an `in stt` item, and the `stt` text (and the `pilot` row's
   `text`) says what the scenario's intent says (compare to the `pilot` row's `intent`; the words need not match 2.1). Flag as a recogniser
   miss any `stt` whose text does not match the intent the scenario expects, and any `stt` with no following `pilot` row. Also list every `stt` that is NOT in the scenario's steps: that
   is the unexpected dialogue the MIC default is meant to catch. There must be no `traffic`-button or config-change effect (none are recorded).

---

## 2.5 Scenario 0: Setup (guided)

Done first, with the tech lead, one step at a time, in the same way as every scenario: each step is explained, discussed until it is clear
and agreed, then the user does it, then the result is checked together. It is not skipped if the machine "already works": the smoke
recording at the end is the first test of the harness on real SimConnect (HI-13), and what it shows can change later scenarios.
Nothing in it is flown for a scenario. Time: about 45 minutes. It is logged in `SCENARIO_LOG.md` like the others.

Steps (each one is a stop point):

1. Machine and versions: Windows, MSFS 2024 with SimConnect, the version control tool, Python 3.13. Which commit to run (guide section 1).
2. Install: venv, `requirements.txt`, `python -m wilcoatc setup`, `python -m wilcoatc doctor` (guide section 2). Whatever fails is noted: HI-13 says
   none of this has been run on Windows.
3. Nav data: `python -m wilcoatc freq SAEZ` and `freq SABE` print the list of radio positions (Delivery, Ground, Tower, Approach, ATIS, centre...) with
   their frequencies that WilcoATC's own database holds for that airport; the printed list is pasted back. Why: WilcoATC only answers positions that are in
   that list, so a position missing from it means nobody answers that call, and a scenario that needs it would produce a useless recording. Checking first lets
   us change the scenario, the airport or the plan before any flying. The positions we are unsure of are Delivery, Departure, Approach and the centre.
   Together we check DEL, GND, TWR and ATIS at both,
   SIDs and STARs, the ILS at SABE, and that a centre position exists for the W6 route (the output of this step decides whether W6 stays).
3b. Centre check (added 2026-12-06 with the condensed list; Scenario 0 closed without it, so it is a follow-up that needs only the `freq` command and the SimBrief plans, no flying). What a centre is: the en-route
   controller (area control centre) that works an aeroplane between Departure and Approach. WilcoATC only answers a position that is in its data, so no centre in the data for the route means nobody answers W6's calls. What is known: the
   hand-kept files in `data/navdata/` (`sectors.csv`, `fir_frequencies.csv`) have no Argentine rows, and `sectors_faa.csv` is the 21 US centres, so the answer is only in `nav.sqlite` (built from the user's data), which the Mac does not have.
   Check, and paste the output back: (a) for W6 (R5): `freq SAEZ` lists a centre position with a frequency, and the sector covers a 300+ nm route out of SAEZ (note its name and the route's first fixes); if not, W6 is
   dropped; (b) for A1 (R6): choose the destination, about 90 nm or more from SAEZ, with `freq <ICAO>` listing an arrival position (Approach or Centre), Tower and Ground, and the SimBrief airliner plan giving a STAR and an ILS there;
   if the field has no airline stand, A1 observes that (open); (c) for R2: whether SAEZ has Delivery (the user says no), and the SID the C172 plan gives.
4. The pristine copy of `nav.sqlite`, its sha256, and sending a copy to the tech lead (replay and the seed search need the same bytes).
5. Push to talk: set `ptt.mode` and the key or joystick button in the config, and test that a press produces an `stt` item. Also say the
   registration you will use (for example "Lima Victor Alpha Bravo Charlie, request taxi") and look at the `stt` text: whether the recogniser
   hears an Argentine registration is UNVERIFIED, and the callsign goes in `flight.callsign` of every C172 config.
6. Launch mode. Decided by the user: launch with `gui` (the panel, browser opens) and, if it works, use it for every scenario; `console` stays the
   fallback if the panel does not record or stop cleanly (the guide's per-scenario modes in section 5 then apply). Only the `console` start-up was
   exercised under the recorder before S0b. S0b (step 10) shows whether `gui` takes push to talk, loads SimBrief from the panel, and stops
   cleanly and validates. Result: one mode for every scenario, or a reason for two.
7. SimBrief: pilot id set, the panel button loads a plan after start-up (never `load_on_start`, never `.pln`; HI-01, HI-15). Also: does the user's
   SimBrief have a C172 profile, and does it give a SID, a STAR and a step climb for a C172? (Open: G1, W3 and W6 need it.)
8. Simulator side: do not click the panel's ATIS or briefing buttons during any recording (HI-04, user decision 2026-12-05); no override files in the data root (`icao_callsigns.json`, `taxiway_words.csv`, `checklists/`; user has none). Add-ons that inject traffic (FSLTL, AIG) and GSX closed unless a scenario asks; how to force weather (W5); real-world daylight at
   the field for the scenarios that depend on it (section 2.2).
9. Transfer: how a finished recording, its config and its nav.sqlite copy get to the tech lead's machine.
10. Rehearsal, S0b (guide section 3, steps 1 to 10; it combines steps 6, 7 and 10 and is not a scenario): a short real flight at SAEZ, C172, callsign LV-SKY,
    record in `gui` mode on commit `1b3b123`. Config `S0.yaml` (`docs/scenarios/configs/S0.yaml`): the user's regular config with four edits (`traffic.seed` 12345, `flight.callsign` LV-SKY, `flight.ifr` true, `flight.profile` general_aviation). Traffic stays on (user, 2026-12-06: it caught the
    last bugs; no FSLTL fleet or livery packs, as ruled), SimBrief loaded from the panel ("Load latest flight") after start-up, push to talk on SPACE. Do NOT
    set `PYTHONHASHSEED` by hand: the launcher pins it, and S0b is its first test on Windows. Ground 121.750, Tower 118.600, take off, stop with ONE Ctrl+C
    after the Departure handoff, wait for `recorded -> <file>`, `validate`. Then the tech lead checks the header (seam 3, `closed by: sigint`,
    `hash_unpinned: false`, nav.sqlite sha `89a3f155...`, callsign, traffic on), replays it twice and the outputs must be identical (V0.3). If the replay
    diverges from its own recording, that is a harness finding, logged in `docs/HARNESS_ISSUES.md`, before any scenario is flown. What S0b checks for the first
    time on a real run: HI-25 (launcher), HI-29 (clean stop on Windows), HI-30 (gzip), HI-31 (panel `weather_for`/`atis_for` recorded), HI-35 (seam 3 with traffic).
    GSX, online weather and immersion are on, as in the user's regular config; AI, network and ADS-B are off.

Done when: the throwaway recording validates, replays identically twice, and the launch mode, the push-to-talk setup and the transfer path are written
in `SCENARIO_LOG.md`.

## 3. General-case scenarios

### G1. IFR departure, full chain, with the readback cases (C172) (recording R2)

Goal: one clean IFR departure from the ramp to the departure frequency's first step climb, in the C172, with the readback cases of the old W1 inside its ground phase (user decision 2026-12-06). There is no first officer in
this scenario any more (it is A1's, see "Crew" below) and no cabin crew (airliner profile only, `crew.py:713,1108,1508`, `profile.py:83`). The pushback and the cabin are A1's.

Exercises (verified):
* `Engine._update_phase` `engine.py:5018-5110` (PREFLIGHT -> TAXI_OUT -> HOLDING_SHORT -> DEPARTURE),
  `_reached_the_holding_point` `:4844`, `_debounced_ground` `:4876`: plan H3 (engine phase inference),
  4.5 Phase table.
* `_delivery`/`_issue_clearance` `controller.py:1236,1313`; readback `:1064` sets `Phase.CLEARED`
  `:1109`; ground `:2007-2060`; `_issue_taxi` `:2208`; `_tower`/`_issue_takeoff` `:2345,2679`
  (`cleared_takeoff`/`phase = TAKEOFF` `:2781-2783`, the lines the plan names in H4).
* The readback machine and its clocks (plan 4.3 MOVE of `Instruction`, 4.5 Readback, H5, H7): `READBACK_GRACE_S 35`, `READBACK_REPEAT_S 40` `session.py:68-69`, `PROMPTS_BEFORE_REISSUE 2` `:74`,
  `ATTEMPTS_BEFORE_REISSUE 3` `:80`; `Instruction.overdue` `:137`, `prompted` `:144`, `hold_off` `:148` (the clock restarts every tick while the player, microphone or a pilot call is busy, `Engine._chase_readback`
  `engine.py:5362-5364`; not a completion event: plan H5, see the discrepancies); `Engine._chase_readback` `:5344`, `ControllerBrain.chase_readback` `controller.py:1042`, `_insist` `:1019` (the third prompt rereads the whole
  instruction, `:1031-1036`), `_settle_pending` `:945`, `_check_readback` `:1064` (narrowing `outstanding` `:1134`; reissue after 3 wrong `:1137-1147`), `Instruction.mismatches` `session.py:168`, "pending dropped when you
  call another station" `controller.py:963-965`.
* Watches: `SurfaceWatch` `watch.py:65`, `DepartureWatch`/`ClimbWatch`/`SidWatch` `departure.py:61,173,247`
  (engine `_work_the_departure` `:4560`, `_work_the_climb` `:4589`), handoffs `_hand_off_on_phase` `:5395`.
* `Engine.apply_flight_plan` `engine.py:928` (config bag writes `plan_runways`, `plan_fixes`, `route`:
  4.9 PARALLEL "Config bag").
* Ground layout asked on a worker once the aeroplane is on the ground at a field
  (`follow_ground_layouts` `:3673`, `_ask_for_ground` `:3746`): H6, the PRESENT case only (the absent case went with W1).
* Crew: not exercised here. `crew.py:2243` reads `session.log` and `crew.py:2248` reads `session.last_clearance`, both on the plan's Phase 3 "dead field" list (see "Plan discrepancies"); the gate for that deletion is now
  A1 step 2 (the interphone), because A1 already runs the crew and a first officer is not tied to the profile (`crew.py:722-723`, only `immersion.copilot`).

Needs: no traffic. A SimBrief plan for a C172 (panel button, see guide): the user has one (2026-12-06, from the reverted G1 commit `1d47dcf`); whether it gives a SID and a step climb is still to be seen. Weak-spot role: the readback cases.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): none known. `is_night` is called only at `controller.py:2626` and `svfr.py:131`, and nothing in this scenario depends on them. Record in daylight anyway so every recording is comparable.

Preconditions:
* Airport: SAEZ (Ezeiza). GND, TWR and Approach exist; there is NO Delivery (user, 2026-12-06, from the reverted G1 commit `1d47dcf`), so Ground issues the clearance. A SID in the plan and the Departure frequency are UNVERIFIED
  (nav data check, section 2.3). Layout in the sim. Destination SABE. Aircraft: the MSFS C172 (IFR-capable), on the ramp; callsign `LVSKY` (no dash, the registration; SimBrief also sets it; user, 2026-12-06; config `flight.callsign`,
  wins over the sim's, `engine.py:1627-1633`; the Scenario 0 log says `LV-SKY`, the later user statement wins and is to be confirmed at the explanation). Weather: any, wind not calm.
* Config: CFG-BASE plus `immersion.enabled: false` (no first officer, no cabin, no interphone; A1 has them), `gsx.enabled: false` (a C172 is not pushed back; the `Ground("pushback")` effect, `engine.py:3045-3046`, is A1's),
  `flight: {callsign: LVSKY, ifr: true, profile: general_aviation}`.
* MSFS: on the ramp, battery and avionics on (the radio needs power, `engine.py:2920`), engine off (the user starts it, step 5), parking brake set. COM1 on Ground. Do not press the panel's ATIS or briefing buttons (HI-04) and do not tune
  the ATIS: the ATIS is not part of this scenario (user, 2026-12-06), so no call says "information <letter>".
* SimBrief plan for a C172 (SAEZ -> SABE) with a SID and a cruise level of FL040, FL045 or FL060. If SimBrief gives no SID, say so before flying. Its cruise level becomes `flight.cruise_altitude_ft` through `apply_flight_plan`
  (`engine.py:937-938`). Load it from the panel button AFTER the recorder started: recorded path `apply_flight_plan`. Never `load_on_start` (a worker thread that replay would run against the real network,
  `engine.py:910-926`) and never a `.pln` (OPEN-1, section 6.6).

Steps (do, say, expect). The clocks run from the end of YOUR transmission; real playback adds a few seconds before each one starts. Everything is by push to talk. Use a watch: the waits are the point.
1. Load the SimBrief plan from the panel (after the recorder started).
2. COM1 Ground. Say (naturally) `<GND>, <CS>, IFR to <city>, request clearance`. Expect: IFR clearance with SID (or radar vectors), altitude, departure frequency, squawk, and the "expect flight level" clause only if the level is above the
   initial altitude (observe which); `rk atc instruction ifr_clearance`, `owed` non-empty. SAEZ has no Delivery, so no handoff follows (`controller.py:2036-2052`, "no delivery here, so ground issues it").
3. READBACK CASE 1, silence. Do not read back for 2 minutes. Expect prompt 1 about 35 s after the end of the transmission (`why readback_chase`, `read back <items>`), prompt 2 about 40 s later, and at about 115 s the whole
   instruction repeated (`I say again, ...`).
4. READBACK CASE 6, the clearance read back. Read it back WITH the "expect flight level" clause exactly as spoken (if the clearance has none, say so: the first half of this case is lost, the second half stands). Expect
   `negative, climb and maintain <initial>, read back` (today's parser takes the last altitude said; the known quirk, `docs/REPLAY_FORMAT.md:129-131`). Then read back with ONE item wrong, a DIFFERENT item the second time
   (altitude right, squawk wrong). Expect `readback correct` anyway (after the first correction only the corrected item is judged, `outstanding`, `controller.py:1134`, `session.py:168-190`). Pin that. The next `pilot` row shows `phase cleared`.
5. Start the engine (the user's own C172 procedure). Stay on Ground. `<GND>, <CS>, at the ramp, request taxi`. No pushback in this scenario (the brain's pushback approval does not depend on the profile, `controller.py:2021-2023`, and
   with `gsx.enabled: false` an approval starts nothing, `engine.py:2382-2383`). Expect: route on the simulator's taxiways (`decision taxi_route source simulator`), hold short of the first runway crossed, readback required.
   Do NOT read it back yet.
6. READBACK CASES 4 and 3, while the taxi readback is owed. First `<CS>, say again`: expect `I say again, <instruction>` verbatim. Then `<GND>, <CS>, request pushback` (a different intent): expect `read back <items>` (the controller
   insists before working anything new, `_settle_pending` `:1017`); nothing is approved (if `push and start approved` comes instead, note it).
7. READBACK CASE 2, three wrong. Read back the runway wrong twice (`runway <wrong>, <CS>`). Expect a correction each time; the third wrong readback gets the whole instruction repeated. Then read back correctly: `readback correct`.
8. Taxi (4 to 8 minutes). Phase goes TAXI_OUT then HOLDING_SHORT at the runway end. OPTIONAL, READBACK CASE 7, only if Ground answers it: at the hold line say `<GND>, <CS>, request taxi` again, do not read the new instruction back, tune the
   Tower and call `<TWR>, <CS>, holding short runway <rwy>, ready for departure`. Expect the tower to answer normally (the old pending is cleared silently, `controller.py:963-965`). If Ground answers with something else, skip the case and note it.
9. Expect the Ground handoff to Tower (unprompted `why handoff`). COM1 to Tower. `<TWR>, <CS>, holding short runway <rwy>, ready for departure` (skip if step 8 already did it). Expect `cleared for takeoff` (with `rnav to <fix>`
   if the SID starts with an RNAV path, `controller.py:2791-2818`); read back `runway <rwy>, cleared for takeoff, <CS>` (answered with silence by design, `controller.py:1126-1127`).
10. Take off. Expect the tower's unprompted `contact Departure <f>` after about 700 ft AGL (`HANDOFF_ABOVE_AGL_FT` `engine.py:5392`). Read the frequency back and tune it.
11. `<DEP>, <CS>, passing <altitude>, climbing <altitude>` (C172 levels: the climb is to the plan's FL040, FL045 or FL060 or the controller's own step; the controller gives the level, observe, do not assert). Expect radar contact, then
    an unprompted step climb or direct as the plan dictates (`why climb`/`sid`). Stop after the first step climb or the handoff towards the centre, whichever comes first.

Verify (0.4): phases on the `pilot` rows read `preflight` (clearance call), `cleared` (taxi call), then `taxi_out`/`holding_short` on the Tower call, then `departure` on the Departure call; no row ever shows `pushback` (that phase is
never assigned in the code, see section 8). The readback clocks: the chase `rk atc` rows (`unprompted true, why readback_chase`) at 35 s, then about 40 s later, and a reissue text starting `I say again` at about 115 s, each within 2 s;
the narrowing case shows `readback correct` after a wrong squawk; the `pilot` row of the late clearance call shows `phase preflight` and the one after the readback `cleared`; the `owed` lists match the instruction kinds
(`ifr_clearance`, `taxi`). One `decision taxi_route` with `source simulator`. At least one `unprompted` row with `why` in {`handoff`, `climb`, `sid`, `departure`}. No `cmd` for `gsx.start_pushback`. No `interphone` row and no
`ui` item with `ev == "crew"` (the crew is off). If SAEZ does answer a Delivery call in the nav data, the scenario still uses Ground only: note it.

### G2. IFR arrival, ILS, no route, down to the taxi-in

Goal: the ordinary IFR arrival, in the C172, worked end to end with no flight plan route (distances to the airport),
the case the plan's 4.6 calls "descent and vectors, approach clearance, tower".

Exercises: `ArrivalWatch.look` `arrival.py:225`, `_radar` `:311` (order: approach clearance, vectors,
speed, expect approach, first descent, descent, expect lower), `_first_descent` `:465`,
`_descent` `:573`, `_radar_vectors` `:682`, `_intercept` `:810`, `_approach_clearance` `:1246`; the
radar-to-tower handoff `_radar_hands_on` `engine.py:5629` (calls the approach clearance before it);
tower `ArrivalWatch._tower` `arrival.py:1537` and `ControllerBrain.clear_to_land` `controller.py:3552`
via `_issue_landing` `:3461`; the touchdown and rollout path `_update_phase` `engine.py:5044-5077`;
inbound ground `_issue_taxi_in` `controller.py:2269` (`taxi.plan_arrival`, stands). Plan: 4.6 clusters
1, 3, 4; H1 (the engine calls `arrivals.look`, `engine.py:4805`); H3; H6 (approach data loads on a
worker, `_ask_for_approaches` `engine.py:3792`, written to `brain.approach_data` `:3811`).

Needs: none. Traffic off.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: the arrival's "land after" branch only runs in daylight (`controller.py:2625-2626`); a night recording would exercise another branch.

Preconditions:
* Airport: SABE (Aeroparque) with the ILS on the runway in use; SAEZ is the alternative. Approach (or whatever position covers the
  arrival), Tower, Ground and the ILS are UNVERIFIED in the nav data (section 2.3); GND and TWR are user-confirmed. Aircraft: the MSFS C172, IFR-capable. No route loaded (do not press SimBrief; the log says
  `no flight plan loaded`, `engine.py:1756-1760`).
* Config: CFG-BASE plus `flight: {callsign: N172SP, destination: SABE, ifr: true, profile: general_aviation,
  cruise_altitude_ft: 6000}` (FL060; the user normally flies FL040 or FL045, either is fine: the controller gives the levels).
* MSFS: start in the air about 25 nm from the field at about FL060, heading to it, level at about 105 to 110 kt, autopilot on, sim rate 1x.
  The engine starts the session in ENROUTE because the aeroplane is airborne (`engine.py:1728`). Fly at 100 kt ground speed or more:
  the unprompted first descent is not issued below 100 kt ground speed (`arrival.py:487-488`; the same test is at `:362-363`), and a C172
  into a headwind can be under it. If the first descent never comes, note the ground speed and the wind, do not re-fly the whole thing.
  If you cannot start there, start at the departure field and fly the leg (about 15 minutes more).

Steps:
1. Tune the Approach (or Centre) frequency the nav data gives for the field (if the field has no arrival position, the first radar call
   goes to Tower and the scenario is reduced to its tower and taxi-in half: note it). `<APP>, <CS>, with you
   flight level zero six zero` (or `descending flight level zero six zero`; say your real level). Expect `radar contact`.
2. Do nothing about the descent. Expect the unprompted first descent (`why arrival`, instruction
   `altitude`), with the QNH. Read it back each time (`descend and maintain <alt>`). Keep flying to what
   you were given.
3. Already inside 35 nm at the start, so expect `expect the ILS runway <rwy> approach` early (`EXPECT_APPROACH_NM` 35, `arrival.py:174`); radar vectors may
   come (heading, intercept; a C172 is vectored as a slow aeroplane, below 160 kt, `arrival.py:721`, `vectors.py:50`). Read back headings and altitudes.
   The levels are the controller's: with the 3000 ft transition, 3000 ft and below are spoken as altitudes and FL035 and above as flight levels.
4. About 18 nm out expect `cleared ILS runway <rwy> approach` with a descent if you are high. Read back.
5. About 10 to 15 nm out expect `contact <Tower> <f>`. Read back, tune. `<TWR>, <CS>, established ILS
   runway <rwy>`. Expect `cleared to land` (distance rule: within 10 nm, `LANDING_CLEARANCE_NM`
   `arrival.py:191`). Read back `runway <rwy>, cleared to land` (silent accept).
6. Land (autoland is fine). Rolling out, the tower hands you to Ground (`_tower_hands_on` `engine.py:5454`).
   `<GND>, <CS>, runway vacated, request taxi to parking`. Expect the inbound taxi with stand and, where it
   crosses a runway, a hold-short to read back. Taxi to the stand. Stop when parked.

Verify: `decision` rows in this order for the arrival: `descent`/`vectors`/`approach`, then a `cleared to land` transmission (`rk atc`, `instruction landing_clearance`; no `decision landing_clearance` row when it is a reply to your call; one is written for an unprompted clearance or an occupied runway); `unprompted` rows with `why arrival` for descent, expect-approach and approach clearance, and
`why handoff` for the tower handoff; `pilot` rows showing `phase` descent -> approach -> landing -> landed ->
taxi_in; `decision taxi_route inbound true`; the approach data decision (`approach`, believed or not)
appears; no `hold` decision (no route). If the tower says `continue approach` and no `cleared to land`,
the clearance was withheld: the aeroplane was not within 10 nm in the final's cone; re-fly.

### G3. VFR departure, circuits and a full stop (SAEZ)

Goal: the VFR half of the brain: taxi, closed traffic, takeoff, the circuit legs, cleared for the option,
a touch and go (phase inference of the rollout liftoff), a missed report chased, a full stop, taxi to parking.

Exercises: `_issue_vfr_release`/`_issue_takeoff` with `pattern_work` `controller.py:2742-2754`;
`_work_the_circuit` `:3079` and `_clear_the_circuit` `:3319`; `ArrivalWatch.circuit` `arrival.py:1384` (chases
a report once, `_chase_the_report` `:1515`; calls a base owed, `_call_the_base` `:1476`; this needs a second
aeroplane in the circuit, not covered here); the touch and go classification `_note_rollout_liftoff`
`engine.py:4905` and `_after_rollout_liftoff` `:4933` (sets `Phase.DEPARTURE`, `cleared_option` false,
`:4961-4968`), `_full_stop_after_touchdown` `:4997`; wall-clock windows (`ROLLOUT_WINDOW_S 60`, `BOUNCE_S 5`,
`FULL_STOP_AFTER_S 20`): plan H7. Plan: 4.5 Circuit and VFR, Phase table; 4.6 cluster circuit+tower; H3, H7.

Needs: none. Traffic off.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: the VFR and circuit decisions use the day/night rule (`svfr.py:131`, `controller.py:1673`).

Preconditions:
* Airport: SAEZ, Ground and Tower (user-confirmed). It is not a GA field; the code does not care. Whether the nav data has a circuit
  side for it is UNVERIFIED (the repo ships circuit sides only for the files in `data/navdata/`, e.g. `circuits_faa.csv`); if there is
  none, note what the controller does for the side and direction (observe, do not assert). Use the runway in use. Aircraft:
  the MSFS C172, callsign `N172SP` (`flight.callsign`; placeholder for the registration the user will say, section 0).
* Config: CFG-BASE plus `flight: {callsign: N172SP, ifr: false, profile: general_aviation, departure: SAEZ,
  destination: ""}`.
* MSFS: on the ramp, engines running, VMC, wind under 10 kt. Real-world day at Buenos Aires preferred (code facts in 2.2).

Steps (say `<CS>` = "November one seven two Sierra Papa"):
1. COM1 Ground. `<GND>, <CS>, at the ramp, request taxi, VFR, closed traffic`. Expect taxi to the runway with
   hold-short and altimeter; read it back (`runway <rwy>, hold short of <rwy2>, <CS>` if given).
2. Taxi to the hold line. Expect the Ground handoff to Tower. COM1 Tower. `<TWR>, <CS>, holding short runway
   <rwy>, ready for departure, closed traffic`. Expect `cleared for takeoff, make <left/right> closed traffic`.
   Read back the runway.
3. Take off, climb to pattern altitude, fly crosswind and downwind. On downwind: `<CS>, downwind runway
   <rwy>, touch and go`. Expect a request to report a later leg (which leg depends on the region: observe, do not assert).
4. On base: `<CS>, base`. Expect `cleared for the option` (the circuit's clearance).
5. Touch and go (land, keep rolling, take off within a few seconds). No call needed; expect nothing
   unprompted, and the phase back to departure.
6. Second circuit: report `downwind` as before (the tower asks for the base), then do NOT report base. Fly on to final. Expect one
   unprompted `say position` once you are past the point it asked for (`why circuit`, `_chase_the_report`, which needs a report
   to be outstanding: `session.expected_report`, set by the downwind answer and cleared by a later report, `controller.py:3128-3132,3218-3221`).
7. Third circuit: `<CS>, final runway <rwy>, full stop`. Expect `cleared to land`; land and stop.
8. Vacate and `<CS>, runway vacated, request taxi to parking` to the Tower, which hands you to Ground; taxi to parking.

Verify: pilot rows `intent request_pattern_work` (steps 2 and 3), `position_report` leg base,
`request_landing` with `full_stop` true; `decision circuit` rows (`said` in `join`/`circuit_report`/
`clearance`/`say_position`; the last one only in circuit 2); one `rk atc instruction option_clearance`; one `landing_clearance`; the
`pilot` row's `phase` returns to `departure` after the touch and go and reads `landing` -> `landed` ->
`taxi_in` for the last; `decision circuits_ended why landed and stayed down` is NOT required (the pilot ended
them by saying full stop, `controller.py:567-571`), but one of the two must appear.

### G4. VFR arrival: join, unannounced go-around, landing

Goal: join a circuit from outside, get sequenced, go around WITHOUT saying so (the tower sees it),
rejoin, land.

Exercises: `_work_the_circuit` join branch `controller.py:3229-3301`, `choose_join` (circuit.py);
`ArrivalWatch._tower` `arrival.py:1537` -> `_climbed_away` `:1682` -> `brain.go_around(..., told=True)`
(`controller.py:3739`) -> VFR branch `_back_into_the_circuit` `:3791`; `re_established` `:3832`; the
`go_around_after_touchdown` path is not reached. Plan: 4.6 cluster circuit+tower; H1 edge D (`go_around`
writes 18 session fields incl. phase); H3.

Needs: none. Traffic off.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: the VFR and circuit decisions use the day/night rule (`svfr.py:131`, `controller.py:1673`).

Preconditions: same field (SAEZ) and config as G3 (`flight.departure` blank or the same). MSFS: start in the air 8 to
10 nm from the field at 2,500 ft AGL, 100 kt, level, VMC.

Steps:
1. COM1 Tower. `<TWR>, <CS>, five miles <direction> at two thousand five hundred, inbound for landing, information <letter>`
   (parser: `request_landing` with altitude and ATIS letter, verified). Expect a join instruction
   (straight-in, base, downwind or overhead chosen from where you are) with runway and `report <leg>`.
2. Fly the join. Report the leg asked: `<CS>, downwind` etc. Expect the next report to make, then on final
   `cleared to land`.
3. On short final, below 500 ft AGL, climb away WITHOUT calling (pitch up, full power, stay on the runway
   heading). Expect an unprompted go-around call within about 4 s of a sustained climb of 200 ft
   (`GO_AROUND_SUSTAIN_S`, `GO_AROUND_GAIN_FT` `arrival.py:199-200`), `why arrival`, instruction `circuit_report`
   (the VFR rejoin; its wording is observed, not asserted).
4. Fly the circuit, report downwind, base; expect a second landing clearance; land; stop on the runway;
   `runway vacated, request taxi to parking`.

Verify: `decision go_around_seen` (climb sustained and gain), then `decision go_around` with `seen true`, `rules vfr`; `decision landing_clearance` appears twice (before and
after); the `phase` sequence `approach -> landing -> approach -> landing -> landed`; no `going_around` flag
semantics are required (VFR clears it). If the tower stayed silent after the climb, the climb was too gentle or
too far from the threshold (inside 5 nm and 1,500 ft AGL), re-fly.

### G5. AFIS aerodrome: information, "at your discretion", circuit

**DEFERRED, no suitable airport; user to decide later.** The text below is kept as written for that day. It is not one of the active
scenarios, is not in the count of 11, the time total or the V0 list, and nothing is to be recorded for it now.

Goal: the information-service branch, which has its own phase writes and calls private brain members.

Exercises: `afis.answer` `afis.py:340`, `_aerodrome` `:425-535` (`.phase` writes `LANDING`, `APPROACH`,
`LINED_UP` x2, `TAXI_OUT`: five, matches plan 2.4); private brain calls `brain._runway_blocked`,
`brain._circuit_at`, `brain._on_final`, `brain._pattern_direction`, `brain.circuit_traffic`
(`afis.py:414-422,445,480`); `kind_of` `:94` (which service a station is); opening hours (real clock).
Plan: 4.6 "other Watches" (assessed later), 2.1 (12 members, private calls), H3.

Needs: none (a quiet field has no traffic to report; `_traffic` returns empty).

Preconditions:
* Airport: a field whose only position is an information service ("<Name> Information"/"Radio") with no
  tower. None chosen (SAEZ and SABE have a tower). Check `freq <ICAO>` shows an `INFO` position and no `TWR`. If the field's language is not
  English, speak English anyway and say what you get. Aircraft C172. Real-world daytime and inside any hours
  in `service_hours.csv` (only LFAV has a row, `data/navdata/service_hours.csv`; outside hours the
  frequency is unstaffed, `controller.py:287-305`).
* Config: CFG-BASE plus `flight: {callsign: <GA callsign>, ifr: false, profile: general_aviation,
  departure: <ICAO>}`.

Steps:
1. Tune the information frequency. `<INFO>, <CS>, radio check`. Expect a radio check reply.
2. `<INFO>, <CS>, at the ramp, request taxi for circuits`. Expect the field information (runway in use, wind,
   pressure, traffic) and `report lined up`; phase `taxi_out`.
3. Taxi, hold short. `<INFO>, <CS>, ready for departure for circuits`. Expect `... at your discretion` with wind;
   phase `lined_up` (the code writes it here, `afis.py:504`).
4. Take off, fly the circuit. On downwind `<CS>, downwind`. Expect only what is new (traffic or roger).
5. On final `<CS>, final runway <rwy>, full stop`. Expect `runway free, wind ..., land at your discretion`
   (or `runway occupied` if something is on it).
6. After landing `<CS>, runway vacated`; then `<CS>, leaving the frequency`. Expect `frequency change approved`.

Verify: `decision afis` rows with `said` in {`departure_information`, `takeoff`, `circuit_report`, `land`}; pilot-row
`phase` taxi_out -> lined_up -> approach/landing; no `landing_clearance` decision (nobody clears anything,
`issues_clearances` false, `controller.py:307-313`); no unprompted `why surface` call.

---

## 4. Weak-spot scenarios

### W1. REMOVED (user decision 2026-12-06)

Removed as a scenario. The old text is in git history (`git show 51b39cd:docs/scenarios/SCENARIOS.md`).

* DROPPED for good: the taxi-layout race (first call within 5 s of the first tick, `decision taxi_route source invented`) and its "restart if you were too slow" risk: the user judged it unlikely to be hit in real use.
  Consequence: the "absent" half of H6 for the TAXI layout is covered by no recording. The approach-data half (answer before the data loads) is not recorded either: user decision 2026-12-08, it is a known bug and not to be preserved. R3 covers the loaded case only.
* DROPPED with it: the stale-ATIS-letter case (`decision atis_letter_old`; G1 has no ATIS and no Delivery), the optional `taxi_rest` cut route, and the "wait 60 s then `source simulator`" case (R2 gets `source simulator` anyway).
* FOLDED into R2 (section G1, ground phase), all by MIC now (the old typed-input reason, exact timing, goes away because only the waiting matters): the silence case with the chase prompts at about 35 s and 40 s and the
  full reissue at about 115 s, the three wrong readbacks, a new request while a readback is owed, "say again" while owed, the clearance read back with the expect-level clause (refused today) and then with a wrong squawk
  (the narrowing), and, optionally, a frequency change with a readback owed.
* The synthetic twin S-RB (section 7) covers the same clocks on the virtual clock; R2 adds real playback timing.

### W2. Open exchange: "stand by", the held reply, a first call that goes unanswered, an emergency that never waits

**DEPENDS ON SOMETHING NOT BUILT YET:** the seed-search script (MIGRATION_LOG OPEN-4). **MIGHT ALSO NEED BUILDING (decision postponed by the user):** a lenient replay mode that serves static queries (layout, runways, approaches, METAR) by object, method and arguments instead of by position (HARNESS_ISSUES HI-14). The alternative is a headless run of the injector with those answers taken from the base recording, which needs no lenient mode in the harness. Order: (1) record the base flight, (2) the tech lead builds the script and finds a seed, (3) record this scenario with that seed. Until then this scenario cannot be recorded as designed.

Goal: pin today's H4 behaviour before the core takes it over (plan H4 "A replay scenario with one congested
exchange is needed to see it (Phase 0.2)").

Exercises (verified in the fixture by injecting the open exchange; section 7 draft S-OPEN):
* `Engine.handle_text` `engine.py:2989-3021`: `congested = self._congested(station, parsed)` is evaluated BEFORE
  `brain.respond` (`:2993`), and a first call of a flight not yet worked returns `Reply("", silent=True)` before respond
  runs (`:2994-2996`); otherwise respond runs in full (`:2998-3001`), `session.remember(...)` (`:3003-3004`), then a
  held single-slot reply plus `standby` (`:3014-3021`); a readback's answer is held with nothing said (`:3006-3013`).
* `_congested` `:4317` (never for EMERGENCY, URGENCY, MINIMUM_FUEL `:4327-4329`), `_first_call_missed` `:4341`
  (`MISSED_FIRST_CALL 0.12`, seeded by `sha256(callsign|ident:POS:mhz)`, so deterministic per callsign and station),
  `_say_held_reply` `:4357` (restarts `issued_at` `:4377`), `_speak_from_the_queue` `:4392`, `_exchange_heard` `:4299`;
  the injector's `READBACK_GAP_S 2.6` and the randomised gaps in `traffic._exchange` `traffic.py:5864-5930`.
* `ControllerBrain.respond` priority order `controller.py:375-382` (emergency before everything, even an owed readback).
* The stale-state point: respond already set `cleared_takeoff` and `phase` when the "stand by" is spoken
  (`controller.py:2781-2783`), and a second call is answered "already cleared" and overwrites the held reply
  (`engine.py:3014-3015`, `controller.py:2692-2695`).
* Also touches H2 (`traffic.runway_is_busy` `controller.py:2546`, `traffic_ahead`) and H9 (`brain.traffic` wiring
  `engine.py:373,3580`).

Needs: INVENTED TRAFFIC (`traffic.enabled: true`; needs the simulator to draw AI aircraft, `engine.py:3548`,
`traffic.py` `can_invent`). No ADS-B, no VATSIM. You must call during somebody else's exchange, so the scenario uses the seed search below.

SEED-SEARCH procedure (replaces "attempt up to N times"; the search tool is NOT written yet, TODO for the tech lead):
(a) the user records a normal base flight at SAEZ (ground departure as in steps 1 and 2, no deliberate timing) with invented traffic on
and a fixed `traffic.seed` (config `traffic.seed`, an integer, `config.py:1140`); (b) a script, in its own tool outside `wilcoatc/replay`
(TODO, tech lead), replays the base recording with different `traffic.seed` values and scans the outbound stream for the wanted condition
(a `decision congestion` row, or "stand by" spoken after a pilot call), skipping a seed whose replay raises Divergence; (c) the user then
flies the real scenario with the seed found (any integer) and times the calls to the known overlap window from the scan (seconds
since the start). Open risk: how often replay diverges when `traffic.seed` is changed is untested; if most seeds diverge the method
fails and W2 reverts to attempts. The "first call missed" case does not depend on the seed: it stays deterministic per callsign and
station (`engine.py:4341-4355`, threshold 0.12 at `:4315`); keep the callsign helper (guide section 6).

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): none known. `is_night` is called only at `controller.py:2626` and `svfr.py:131`, and nothing in this scenario depends on them. Record in daylight anyway so every recording is comparable.

Preconditions:
* Airport: SAEZ, Ground and Tower on separate frequencies (user-confirmed); the invented traffic supplies the movements.
* Callsign: chosen so that the FIRST call to Ground during an exchange is missed and the first call to Tower is
  answered, using the helper in the guide (it reproduces `engine.py:4345-4350`). Example from the fixture: at
  station key `KTST:GND:121.900` the callsign DAL127 is missed (hash value 0.004) and DAL123 is not (0.314). Run the
  helper with the real station keys from `freq <ICAO>` and pick the callsign. The aircraft is the MSFS C172 (`flight.profile: general_aviation`), so the
  helper tries made-up registrations of the form `LV-ABC` (the hash is of the callsign as written, upper case, hyphen kept, `engine.py:4345-4350`; the
  written form of `LV-ABC` was checked, section 1): this is the one scenario where the callsign is chosen by the hash and not by the real registration, and
  the user says the chosen one on the radio.
* Config: `CFG-W2` (traffic on, `density: 3.0`, `traffic.seed` fixed (the searched one in step (c)), `immersion.controller.congestion: true`,
  `gsx.enabled: false`, `flight: {callsign: <from the helper>, ifr: true, profile: general_aviation}`, `traffic.debug.status: true` for a log row per AI flight).
* MSFS: C172 on the ramp, engine off, battery and avionics on. Know each call by heart and keep the push-to-talk key ready (MIC input; the timing comes from the seed scan).

Steps:
1. COM1 Ground. Wait. Watch the transcript: an AI pilot calls (`traffic` lines; the console prints them dim, the panel shows
   them). The moment the AI PILOT's first call has been spoken and before the AI readback finishes (about 8 to 12 s), send
   (by MIC) `<GND>, <CS>, at the ramp, request taxi` (a C172 asks for taxi, not pushback: the held-reply logic does not depend on the intent, `engine.py:2989-3021`). Expect SILENCE if this is the first call and your callsign
   is the missed one (`decision congestion said nothing why first call`; no `rk atc`). If it was answered, you picked the
   wrong callsign or hit a quiet moment (the overlap window from the scan is the thing to time against): repeat the same call at the next exchange.
2. At the next exchange send `<GND>, <CS>, request taxi` again. Expect `standby` at once (`decision congestion said
   standby held answer`) and, when the exchange ends, the taxi instruction (`said answered_after waited_s ...`).
3. Repeat step 2 twice in a row inside one exchange. Expect `standby` twice and one answer later (single slot).
4. COM1 Tower (taxi to the hold line first, or ask the Tower while on the ramp; a call from the ramp is answered "already on
   the ground" style, the aim is the exchange, not the content). During a tower exchange send `holding short runway <rwy>,
   ready for departure`. Expect `standby`; the takeoff clearance is already stored (`pilot` rows show phase `takeoff`
   one row later). Send it again in the same exchange: expect `standby` again and, later, only the latest answer.
   (If the runway is really busy with AI traffic you may instead get `line up and wait`, then the departure watch's release
   `why departure`: keep it, it is the DepartureWatch case.)
5. During an exchange, answer a held instruction with its readback: expect nothing said, answer held (`held readback`).
6. During the next exchange send `<CS>, pan pan pan pan pan pan, medical`. Expect an IMMEDIATE answer (`state the nature
   of your emergency, souls on board and fuel remaining`), no congestion decision, even though the exchange is open.
   Finish with `souls on board two, fuel remaining forty five minutes` (answered with priority and a runway). End the
   recording: after an emergency the arrival watch is off for the rest of the session (`arrival.py:260`).

Verify: at least one each of `decision congestion` with `said nothing why first call`, `said standby`, `said answered_after`;
`decision congestion held readback` if step 5 worked; the held `rk atc` row has `held true`; the urgency call has an
`rk atc` answer with no preceding `standby`. Every held answer comes after the AI exchange's last `traffic` line. Reject and
re-fly with the next seed from the scan if fewer than two of the three decision kinds occurred; report which are missing.

### W3. IFR arrival on a filed route: early descent, STAR, hold, speed

**MOVED INTO A1 (recording R6), user decision 2026-12-06:** a 90 nm arrival at C172 speed is too long to fly. The steps below are flown by the airliner inside A1 (steps 8 and 9 there, at jet speed, with the
`unable, above 250 kt` branch now reachable). The text is kept as the source of the code references and the checks; ignore its C172 preconditions (4x sim rate, 100 kt, C172 profile).

Goal: the route-aware branches of ArrivalWatch that need a loaded route (hold fix, STAR, crossing restrictions) and the
brain request handlers that call the watch's privates: the H1 cycle.

Exercises: `_answer_hold` `controller.py:4796` -> `arrivals._give_hold` `arrival.py:1081` and `_arrivals_queued` `:967`
(note `arrival.py:977` reads `brain.traffic`); `_answer_speed` `controller.py:4771` -> `arrivals._traffic_ahead`
`arrival.py:856`; `_descent_asked_early` `controller.py:4817` -> `arrivals._descent_point` `arrival.py:399`,
`_first_descent` `:465`; `_issue_approach` `controller.py:4425` ending a requested hold (`:4432-4435`) and
`ArrivalWatch._holding`/`_leave_hold` `arrival.py:1001,1127`; `_star_path`/`_on_a_star_to_the_final`/`_still_on_star`
`:1160-1209`; `hold_reason` `:951`; `time.time()` in `_give_hold` call (`controller.py:4807`) and `_holding` (`arrival.py:1014`):
plan H7. Plan: 4.6 clusters 1 to 3, H1, H7, 4.9 PARALLEL config (route, route_progress).

Needs: none (traffic off; with no traffic the sequence reason never fires, the hold is the pilot's request). A SimBrief plan for a C172 (OPEN pre-flight item: the user has not confirmed his SimBrief has a C172 profile, nor that it
gives a STAR and a step climb for one; section 0).

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: the arrival's "land after" branch only runs in daylight (`controller.py:2625-2626`); a night recording would exercise another branch.

Preconditions:
* Destination: SABE with an arrival position (Centre or Approach), Tower, an ILS and a STAR in the SimBrief plan (all UNVERIFIED; if SimBrief
  gives no STAR for SABE, try SAEZ as the destination or tell me). Record in real-world daytime at the field if you can (the ICAO "land
  after" branch uses the real clock, `controller.py:2625-2626`; the wording is observed, not asserted). Aeroplane: the MSFS C172, IFR-capable.
* Config: CFG-BASE plus `flight: {callsign: N172SP, ifr: true, profile: general_aviation}` (destination and cruise level come from the plan).
* MSFS: start in the air on the route about 90 nm before the destination at cruise (FL040, FL045 or FL060 as the plan says), about 105 to 110 kt, autopilot following the plan, sim rate 4x
  for the first part (the controller's timers run in real seconds; positions run 4x). 90 nm is about 50 minutes of sim time at that speed, 12 or 13 minutes at 4x.
  Fly at 100 kt ground speed or more, or the unprompted first descent is not issued (`arrival.py:487-488`). Load the SimBrief plan from the panel button after
  the recorder started (not a `.pln`, not `load_on_start`). The plan must start far enough away (a plan from SAEZ to SABE is only about
  30 nm: use an origin 90+ nm from SABE, e.g. a SimBrief plan from another Argentine or neighbouring field, the user's choice; a plan with a STAR and a
  route fix 30 to 60 nm out is needed for step 5).

Steps:
1. Tune the centre. `<CTR>, <CS>, flight level zero four five` (your level). Expect `radar contact`.
2. At least 15 minutes of sim flying before top of descent (about 25 nm at 100 kt; with no plan top of descent the code puts it 30 nm out at least, `arrival.py:424`,
   so ask at 55 nm or more): `<CS>, request descent`. Expect `expect lower in N minutes`
   (`DESCENT_ASK_MIN 15`, `controller.py:4766`). Closer than that you get the descent itself: also acceptable, note which.
3. Do not ask again. Expect the unprompted first descent (`descend via the <STAR>` / crossing restriction / a level,
   with QNH, `ifr_descent`). Read back.
4. After the handoff to Approach (`contact <APP>`): `<CS>, request speed one zero zero` (a C172 speed). Expect `no speed restrictions`
   (`controller.py:4791-4794`, no traffic ahead, nothing was given before). The "unable, above 250 kt below 10,000 ft" branch (`controller.py:4777-4780`) is not
   reachable with a C172 speed and is listed in section 6.
5. About 30 to 60 nm out: `<CS>, request holding`. Expect a hold over the STAR's or route's last fix (`hold clearance`,
   fix, side, legs, EFC). Read back the altitude. Do not fly the racetrack: wait 2 minutes; the hold stays (`hold_requested`).
6. `<CS>, request ILS runway <rwy>` (ends the requested hold, `controller.py:4432-4435`). Expect `cleared to leave the hold,
   proceed direct <fix>` (`_leave_hold`) and then the usual expect-approach / vectors / approach clearance.
7. Continue to the handoff to the Tower, call `established`, expect a landing clearance or a withheld one (observe, do not assert the wording). Land or stop
   after the tower's clearance, your choice; stopping there is fine.

Verify: `decision request asked descent answer expect lower|the descent now`; `decision hold event given reason requested`,
`left`; `decision request asked speed answer no restriction`; `decision route event loaded` and `leg` rows;
`decision star ...` once; instructions `hold`, `direct`, approach clearance in that order; if the hold decision says
`no fix`, the plan had no STAR or route fix 15 to 60 nm out: reject, change the plan.

### W4. Arrival with traffic ahead: sequence, speed control, runway occupied

**DEPENDS ON SOMETHING NOT BUILT YET:** the seed-search script (MIGRATION_LOG OPEN-4). **MIGHT ALSO NEED BUILDING (decision postponed by the user):** a lenient replay mode that serves static queries (layout, runways, approaches, METAR) by object, method and arguments instead of by position (HARNESS_ISSUES HI-14). The alternative is a headless run of the injector with those answers taken from the base recording, which needs no lenient mode in the harness. Order: (1) record the base flight, (2) the tech lead builds the script and finds a seed, (3) record this scenario with that seed. Until then this scenario cannot be recorded as designed.

Goal: the C edges of 4.6 (arrivals ahead, circuit traffic, runway occupants, the traffic attribute), where behaviour moves when
the traffic is passed as a snapshot (plan 4.6 C, "Replay scenarios with traffic ahead are needed to see it").
LANDING CLEARANCE COVERAGE (decision 2026-12-08): W4 is the scenario that covers two of the three kinds of landing clearance; R3b, R6 and R1 cover the third.
* Kind 3, runway occupied or traffic ahead: `landing_or_withheld` and the `decision landing_clearance` row (`said` land_after, anticipated or continue). The row is written by kinds 2 and 3, never by kind 1.
* Kind 2, unprompted: `ArrivalWatch._tower` and `_runway_owed`. It fires only when Tower first answered "established" with `continue approach` (traffic ahead, or the runway occupied) and then clears you by itself once the runway is free, with no call from you. A normal arrival does not reach it, because Approach hands you off inside 10 nm and Tower answers a call from there with the clearance at once.
* Kind 1, reply to a call (`_tower_check_in_on_final`, `_issue_landing` with a clear runway): not W4's job; R3b (first approach and after the go-around), R6 and R1.
So the expected sequence in W4 is: you say `established`, Tower says `continue approach` (or a clearance with `number two`), then, without a further call from you, `cleared to land` (`decision landing_clearance said runway_now_clear`) or a go-around order. The unprompted `cleared to land` is the thing to find in the recording.


Exercises: `_issue_landing` sequence `controller.py:3492-3499`; `landing_or_withheld` `:2582` (region branches: "land after" in
UK/ICAO/DE by day `:2625`, an anticipated clearance for a departing-then-landing flight in the FAA branch `:2633`, else `continue approach`;
which one fires here is observed, not asserted: record the `said` value only); `_tower_check_in_on_final` `:3425`,
`arrivals_ahead` `:2552`, `runway_occupants`/`arrivals_on_final` `:2566-2581`; `ArrivalWatch._speed_control` `arrival.py:873`,
`_traffic_ahead` `:856` (reads `brain.contacts()`, `controller.py:2943`, which merges `traffic.flights` and the simulator's own
aeroplanes through `brain.sim_traffic`, `engine.py:410,4604-4615`), `_arrivals_queued` `:967`, `_runway_owed` `:1606`,
`order_go_around` `controller.py:2660`; the held departure side `DepartureWatch` `departure.py:61` if an AI aeroplane is on the
runway when you are told to line up. Plan: 4.6 C, H1, H2.

Needs: TRAFFIC. Invented traffic (`traffic.enabled: true, in_simulator: true, density 3.0`), found by the SEED-SEARCH procedure (as W2; the
tool is NOT written yet, TODO for the tech lead): (a) the user records a normal base arrival at SABE (or SAEZ) with invented traffic and a
fixed `traffic.seed`; (b) the future script replays that recording with other `traffic.seed` values (config `traffic.seed`, `config.py:1140`)
and scans the outbound stream for the wanted condition: a traffic-ahead or landing-withheld answer (`decision landing_clearance` with
`said` other than a plain clearance, a `number two` sequence, or a `speed` decision with `behind` set), skipping seeds whose replay diverges;
(c) the user flies the real scenario with the seed found and times the approach so that it meets the known overlap window. Open risk:
how often replay diverges with a changed seed is untested. The simulator's own AI (`from_simulator`, `simwatch`) is not the primary plan any
more because its timing cannot be searched. No ADS-B.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: the arrival's "land after" branch only runs in daylight (`controller.py:2625-2626`); a night recording would exercise another branch. This is the scenario where it matters most.

Preconditions: SABE (or SAEZ) with an ILS (UNVERIFIED); the MSFS C172; start in the air about 11 nm out (10 to 12) at 3,000 to 4,000 ft (say 4,000: a level
above the 3000 ft transition, spoken as a flight level), about 100 kt, level, on the final's side, Approach tuned. Config `CFG-W4` with the searched `traffic.seed`
(`flight.profile: general_aviation`, callsign as in the guide). Fly 100 kt ground speed or more so the arrival code does not skip its descent (`arrival.py:362-363,487-488`). Record in real daylight at the field if you can (code facts in 2.2).

Steps:
1. `<APP>, <CS>, with you flight level zero four zero` (say your real level). Expect radar contact.
2. Look for an arrival on your final ahead of you. When one is within about 25 nm and below 8,000 ft AGL, expect the speed
   restriction (`why arrival`, instruction `speed` 210 kt) and later `speed until four miles` 160 kt; read them back as given and fly your normal
   approach speed. The code gives 210 kt then 160 kt to any aeroplane (constants `arrival.py:136-137`; `_speed_control`, `:873-916`, tests no profile and no
   type), so a C172 is told 210 kt: record it as a finding, not as a failure of the flight. The restriction needs vectors under way (`session.vector_leg`),
   below 10,000 ft (`arrival.py:131,879`).
3. `<CS>, request speed one zero zero` while the restriction stands and traffic is ahead. Expect `unable ... traffic` or
   `no speed restrictions` depending on whether it is still ahead (`controller.py:4782-4794`).
4. Continue to the Tower, `established ILS`, expect a landing clearance with a sequence (`number two ...`) or a withheld one (continue
   approach) if somebody is on the runway; wait for the unprompted clearance (`decision landing_clearance said
   runway_now_clear`) or a go-around order (`decision go_around_ordered`).
5. Land (or go around if ordered). Stop after the tower has spoken twice.

Verify: `decision speed event pattern|final` with `behind` set; `decision landing_clearance` with `said` in
{`land_after`, `anticipated`, `continue`, `runway_now_clear`} (record which, assert none); the sequence text contains `number two` in at least one clearance;
an unprompted `cleared to land` (an `rk atc` row with `instruction landing_clearance` and no `rk pilot` row just before it) after a `continue approach` (kind 2); the `picture` decision shows observed contacts; reject if none of these appear (no traffic came) and re-fly with the next seed from the scan.

### W5. Weather-driven decisions: Special VFR, then a runway change

Goal: two controller reactions that depend on the weather feed: refusal and Special VFR (`svfr.py`), and the tower
telling everybody the runway in use changed (`RunwayWatch`), which depends on `brain.arrival_runway`/`departure_runway`
writing `runway_in_use` and `runway_changes` (plan 4.6 B3).

Exercises: `_below_vmc` `controller.py:1676`, `_special_vfr` `:1705`, `svfr.conditions` `svfr.py:125` (the thresholds are per region; the
FAA values in the fixture are VMC 3 SM and SVFR 1 SM, the ICAO ones are not asserted here; the SIMULATOR's cloud layers are ignored, only its
visibility counts, `svfr.py:70-85`); `_wind_runway`
`controller.py:4588-4628` writes `runway_in_use`/`runway_changes` (only when the old runway is outside limits,
`:4610-4613`); `RunwayWatch.look` `watch.py:491` (said once per change to a flight that was given the old runway;
ground flights get `departure_moved`, `watch.py:558`); `weather_for` cache 60 s `engine.py:1922`. Plan: B3, 4.5
Circuit and VFR, H3 (`runway_change_heard`, `departure_runway`, `arrival_runway` written by watch and brain).

Needs: none. Needs you to edit MSFS weather live.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: Special VFR is refused at night (the "night" limit in `svfr.py` `Conditions`), so a night recording cannot show the decision this scenario is about.

Preconditions: SAEZ, which has two intersecting runways (believed 11/29 and 17/35; user to confirm the numbers). The user forces the
weather in MSFS. C172 `N172SP`. `CFG-BASE`, VFR GA (as G3), `weather.online: false`. MSFS: on the ramp. Start with visibility about
2 SM (3,200 m) and a wind that favours one runway (e.g. about 110 or 290 degrees 12 kt, depending on the real runway headings), then move
it about 90 degrees to favour the other. Whether the SVFR logic applies as in the fixture depends on the region the code picks for SAEZ
(auto; Argentina is ICAO): observe the answer, assert only the structure.

Steps (answers verified on the fixture KTST with wind and visibility edited in the state; wording varies by region, so assert the structure only):
1. COM1 Ground (or Tower where there is no Ground). `<CS>, at the ramp, request taxi, VFR`. Expect a normal taxi (from a Tower-only
   position: `expecting ready for departure, or request closed traffic`). Taxi to the hold line.
2. `<CS>, holding short runway <rwy>, ready for departure` (NOT closed traffic: circuits get no Special VFR offer,
   `controller.py:2698-2700`). Expect a below-minima answer asking for intentions (`decision vmc said below_minima`).
3. `<CS>, request special VFR to leave the zone`. Expect a Special VFR release or a refusal (`decision special_vfr said leave` for a release; wording and whether the region allows it are observed,
   not asserted; the conditions come from `svfr.conditions` with the region from `region_for`, `controller.py:1673`). Read it back
   (altitude and squawk; if you do not, the controller chases it at about 35 s, which is fine but muddies the next step). Do not take off.
4. In MSFS set visibility 10 SM and the wind to the other runway's, about 90 degrees from the first. Wait 90 s (the weather cache is 60 s).
5. Expect an unprompted `Attention all aircraft, <Tower>, runway <new> now in use. Information <X> is current, altimeter ...`
   (`why runway_change`; flight `departure_moved` because you had not lined up). Then `<CS>, ready for departure`. Expect the takeoff
   clearance on the NEW runway.
6. Optional (adds 5 minutes): take off, fly the circuit; on downwind set the wind back. Expect the broadcast again and, for an
   aircraft in the circuit that was not yet cleared to land, a rejoin instruction (`watch.py:536-560`).

Verify: `decision vmc`, `decision special_vfr`, `decision runway_change` (two: the brain's own with `weather` and `wind_*`, and the
watch's with `said broadcast flight departure_moved|rejoin`), unprompted row `why runway_change`, the later takeoff clearance names the
new runway, the old runway never appears after the change.

### W6. En route centre: plan step climb, direct, deviation, off-route

**DEPENDS ON YOUR PRE-FLIGHT:** a centre position must exist for the route in the nav data (see Preconditions). If it does not, this scenario is blocked or dropped.

Goal: `RouteWatch` and the centre request handlers (plan 4.5 Enroute, H3: `RouteWatch._follow_amendments` writes the session before it
checks the station, `routing.py:86` call, `:101-117` definition).

Exercises: `RouteWatch.look` `routing.py:76`; `_plan_step` (2 minutes before the planned step fix, `PLAN_STEP_LEAD_S`), `_shortcut`
(once per sector, at most every 15 min), `_off_route` (3 nm off for 60 s, not on a direct, heading or deviation); brain `_radar` handlers
`controller.py:3993-4163`: `_direct_on_the_plan` `:4950`, `_approve_deviation` `:4923`; centre handoffs
`_centre_hands_on` `engine.py:5766`; `engine._follow_route` `:1836` (`route_progress`).

Needs: SimBrief plan with fixes and a planned step climb; none else.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): none known. `is_night` is called only at `controller.py:2626` and `svfr.py:131`, and nothing in this scenario depends on them. Record in daylight anyway so every recording is comparable.

Needs a SimBrief plan for a C172 with fixes and a planned step climb: OPEN pre-flight item (section 0).

Preconditions: depart SAEZ on a SimBrief route of 300+ nm with a cruise fix planned higher than your level (a C172 level step such as FL040 or FL045 to FL060;
the destination is the user's choice; SABE is too close). The aeroplane is the MSFS C172 at about 110 kt, so the whole route is hours of flying and is NOT flown: the
recording starts at cruise on the route a few minutes before the planned step climb fix, and only the first part of the route is flown. WARNING, UNVERIFIED: the sector data the repo carries is the 21 US ARTCCs (`data/navdata/sectors_faa.csv`); whether
a centre position exists for Argentine airspace in the nav data is not known. If `freq` and the panel show no centre for the route, W6
cannot be recorded as designed: tell me. C172 callsign `N172SP` (placeholder, section 0). Config `CFG-BASE` plus `flight: {callsign: N172SP, ifr: true, profile: general_aviation}`
and `traffic.enabled: false`. MSFS: start on the route
at cruise (FL040 or FL045), about 6 to 8 minutes of flying (about 12 to 15 nm at 110 kt) before the planned step climb fix, autopilot following the plan. Sim-rate assumption:
2x until the step climb has been given and read back, then 1x for steps 3 to 6, because the 60 s off-route and 15 min shortcut limits are in the engine's seconds
(`routing.py:53,58`) while the ETA to the fix (the 2 minute lead, `routing.py:43,168`) follows the aeroplane; that is an assumption, UNVERIFIED, and the recording
keeps whatever rate was used. Load the SimBrief plan from the panel
after the recorder started (not a `.pln`).

Steps:
1. Tune the centre frequency for your position (the panel's frequency list shows it). `<CTR>, <CS>, flight level zero four five` (your level). Expect `radar contact`.
2. Wait for the planned step. Expect an unprompted `climb and maintain <level>` about 2 minutes before the fix (`why route`). Read back and climb.
3. `<CS>, request direct <fix two or three ahead on your route>`. Expect `proceed direct <fix>` (spoken fix name; if the fix is not recognised you
   get `unable`: keep that, it is a branch).
4. `<CS>, request deviation twenty degrees left for weather`. Expect approval with a fix to rejoin at. Turn left 20 degrees on the heading mode for about
   2 minutes, then return to NAV.
5. Switch the autopilot to heading mode and leave the route by 3 nm or more (`OFF_ROUTE_NM`, `routing.py:57`; a 30 degree offset opens it in roughly 3 to 4 minutes at 110 kt, arithmetic not a test), saying nothing, for more than 60 s. Expect `verify you are proceeding direct <fix>` once
   (`why route`). Return to NAV.
6. Stop when the centre hands you on or after 14 minutes.

Verify: `decision route event off route`, `back on course`, `plan step climb`; `decision enroute_direct` for step 3 (and `enroute_step_climb` only if
you asked for a level); instructions `altitude`, `direct` and the deviation answer present in order; `route_progress` legs logged (`decision route event leg`).

### W7. Short-notice ILS (approach data not loaded yet) and an announced go-around

Goal: the case where the destination's approach data is still being read when the first arrival decisions are taken (H6), and the IFR announced
go-around with re-vectors (plan 4.6 cluster D).

Exercises: `_ask_for_approaches` `engine.py:3792` (asked only once a station is tuned, `engine.py:4782-4786`), the worker writing
`brain.approach_data[ident]` `:3811` and `navdb.set_sim_runways` `:3833`; `approach_choice` `controller.py:3616` and `_sim_ils` `:3595` (None while the
data is missing, so the answer is from the database); `decision approach` rows; `go_around` `controller.py:3739` (IFR branch: `go_around_vectors` resets
`vector_leg`, `speed_given`, `joined_final` `:3763-3770`; clears the approach and handoff advisories `:3761-3762`); `re_established` `:3832`;
`order_go_around`. Plan: H6, 4.6 cluster D, 4.9 PARALLEL.

Needs: none. No traffic.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: the arrival's "land after" branch only runs in daylight (`controller.py:2625-2626`); a night recording would exercise another branch.

Preconditions: SABE with an ILS, Approach (or the arrival position) and Tower (ILS and Approach UNVERIFIED; SAEZ is the alternative), the MSFS C172, `CFG-BASE` plus `flight: {callsign: N172SP, destination: SABE, ifr: true, profile: general_aviation}`.
MSFS: start in the air about 12 nm out at 3,000 to 4,000 ft on the final's side, about 100 kt (fly 100 kt ground speed or more, `arrival.py:362-363,487-488`). IMPORTANT: have the Approach frequency tuned and the call ready to speak (MIC).

Steps:
1. As the recorder starts, tune the Approach and within 3 seconds send `<APP>, <CS>, request ILS runway <rwy>`. Expect an approach answer. Expect that the
   `decision approach` row says where the approach came from (database vs simulator); if the simulator's data had already loaded, note it, the recording
   is still valid but the weak case is not shown: repeat once.
2. Read back; fly the intercept. Expect the clearance and the handoff.
3. Tower: `established ILS runway <rwy>`; expect `cleared to land`; read back.
4. At about 500 ft AGL: `<CS>, going around`. Climb to the missed-approach altitude. Expect a go-around instruction with a climb and a readback (wording observed, not asserted).
5. Hand back to approach (the tower hands you on) and fly the vectors again; expect approach clearance and the tower again; land.

Verify: `decision go_around seen false announced_on TWR`; two `cleared to land` transmissions (see R3: the decision row is written only for an unprompted clearance or an occupied runway, not for a reply to a call); `decision approach` appears at the first request with a source
that differs from the second one if data arrived in between; `pilot` row `phase`: landing -> approach after the go-around.

## 4a. Airliner scenario

### A1. Airliner gate to gate, SAEZ to a field 90+ nm away, plan filed, with the route arrival of the old W3 (immersion on) (recording R6)

Kind: airliner, the only one. Aircraft: a medium airliner, A320 or B738, whichever the user has in MSFS 2024, NOT a heavy (open, section 0).
`flight.profile: airliner`, `flight.ifr: true`, an airliner SimBrief plan loaded from the panel after start-up (its level becomes `flight.cruise_altitude_ft`).

Callsign, checked on the Mac (not in the simulator): `every_language("ARG123", "A320", dialect="icao", airline=True)` gives "Argentina one two three" for the
full and the short form, and `IntentParser` parsed `request_clearance` and `request_pushback` calls that use it. `DAL123` gives "Delta one two three"
the same way. UNVERIFIED for the real flight: which airline form the user will say, and how the recogniser hears it.

Goal: the airliner profile's own code paths and the route arrival of the old W3 (early descent request, STAR, speed, hold, ILS) in one gate-to-gate flight, with the first officer and the cabin crew switched on. Covered here and in no other scenario
(section 0, decision 10): the airliner approach lines, the airline stand on the taxi-in, the airline callsign form, the airliner-only touchdown
callouts and the cabin crew (the `crew.py` reads of the session, the future SessionView).

HOW THIS ONE IS FLOWN: it is a LIVE GUIDED FLIGHT. The user does not know how to fly the airliner. He starts the engines with Ctrl+E (MSFS automatic
engine start, given by the user) and the tech lead gives close assistance live throughout, telling him at each phase below what to do, when, and
what to say on the radio. The steps are therefore written as what the tech lead says, then what is expected. The aircraft-specific values (switch
names, speeds, flap settings, the way to shut down) are NOT written here: they depend on the aircraft, the tech lead reads them from the
aircraft's own documentation, and they are UNVERIFIED for the type until it is chosen.

Exercises (every `file:line` read in this tree):
* The default cruise level is NOT exercised any more. The old A1 filed no plan so that `ControllerBrain._default_cruise` `controller.py:4662-4671` (33000 for a medium airliner) was spoken in the clearance ("expect flight level
  three three zero"). The old W3 arrival needs a filed plan (STAR, route fix), and a plan's level overrides the default (`engine.py:937-938`), so the two cannot be one flight (user decision 2026-12-06: merge, give up the default-level check).
  The clearance now says the plan's level. Where the default is read (`:1322`, `:4204`, `:4708`) is listed in section 6.12 as not covered by any recording.
* The old W3 arrival (section W3 has the code references): `_answer_hold` `controller.py:4796` -> `arrivals._give_hold` `arrival.py:1081`; `_answer_speed` `:4771`; `_descent_asked_early` `:4817` -> `_descent_point` `arrival.py:399`,
  `_first_descent` `:465`; `_issue_approach` `:4425` ending a requested hold; `ArrivalWatch._holding`/`_leave_hold`; `_star_path` family `arrival.py:1160-1209`; `time.time()` in `_give_hold` (`controller.py:4807`) and `_holding` (`arrival.py:1014`):
  plan H1 and H7. The code assumes jet speeds (210/160 kt, `arrival.py:136-137`), which this aeroplane can fly.
* The approach lines: `plan_approach(..., airliner=...)` `approaches.py:319-357` (AIRLINER_LINES LNAV/VNAV and LNAV `:257`, category C `:345`, RNP AR only for an
  airliner `:348,357`), called from `controller.py:3636-3639` and `arrival.py:931`. An ILS request does not show the difference between the two profiles; it shows
  that this path runs with `airliner=True`.
* The arrival stand: `controller.py:2130` -> `taxiplan.plan_arrival(airliner=True)`; stands that fit an airliner `ground.py:448-454`, `free_stand` `:456-494`.
* The callsign form for an airline flight: `engine.py:1627-1629`.
* The crew: `CrewDirector` (`engine.py:258-266`, `crew.py`) reads the session at 29 places (plan 2.4). The cues that can fire, read in the code: `boarding`, `boarding_music`
  (+30 s) and `boarding_complete` (+150 s) when the engines run at the stand (`crew.py:827-831`); `doors_closed`, `pushback` (+8 s) and `captain_welcome` (+26 s) when the parking brake
  is released on the ground (`:835-849`); `taxi`, `cabin_welcome` (+4 s), `pre_safety_briefing` (+18 s) and `safety_briefing` (+25 s) once taxiing above 5 kt
  (`:850-861`); `cabin_secure` holding short or lined up (`:862-865`); `before_takeoff` once cleared for takeoff (`:869-870`); the first officer's callouts
  (`crew_lines.py:2204-2227`); `cabin_ready` on the approach (`:1043-1048`); `approach` with the gear down below 2500 ft (`:1049-1050`); `touchdown`
  (the airliner's rollout calls, refused for any other class, `crew.py:750-752`), `landed` (+45 s), applause for a gentle touchdown (`:1061-1066`); `taxi_in`
  (`:1067`); `parked` and `disembark` (+25 s) when stopped with the brake on and the engines off after the flight went above 1000 ft (`:1068-1073`).
  Every cue is subject to the switches and to a refusal reason (`crew.py:700-752`), and some wait up to `SWITCH_PATIENCE_S` 300 s for a cockpit switch
  (`crew_lines.py:188`): a cue that does not play is not an ATC failure.
* `quiet_enough()` includes `cabin.busy` (`engine.py:5244-5253`): while a PA plays, unprompted ATC calls wait.
* The ATC chain as in G1 and G2 (clearance, ground, tower, departure, vectors, approach clearance, landing, taxi-in), without a plan: `no flight plan loaded` is logged
  (`engine.py:1756-1760`), so the clearance carries no planned SID and says radar vectors (`controller.py:1331-1338`, `p.ROUTE_RADAR_VECTORS`; UNVERIFIED that no SID is named for SAEZ).

Needs: no traffic; an airliner SimBrief plan with a STAR (panel button). The tech lead present, live, for the whole flight. ADS-B and VATSIM off as always.

Time requirement (a precondition, by the computer's REAL clock at the field, not the simulator's time or weather): record in real-world DAYLIGHT. In the ICAO region the code calls it night when the sun is more than 6 degrees below the horizon (`svfr.py:66-67,93-100`). Buenos Aires is UTC-3, so about 08:30 to 17:30 local is daylight all year. Why: the arrival's "land after" branch only runs in daylight (`controller.py:2625-2626`); a night recording would exercise another branch (and a night departure adds the cabin's `cabin_dim` cue, `crew.py:867-868`).

Preconditions:
* Airports: SAEZ departing; the destination is a field about 90 nm or more from SAEZ with an ILS, a STAR, an arrival position (Approach or Centre), Tower, Ground and, ideally, an airline stand. Which field is OPEN: it is chosen with
  the user in the centre check of Scenario 0 (section 2.5 step 3b), from the `freq` and nav data output. SABE is too close (about 17 nm), so the old A1 pair no longer works. The plan is an airliner SimBrief plan with a STAR and a route fix
  30 to 60 nm before the field. Delivery, Departure and Ground at SAEZ: UNVERIFIED nav data (section 2.3). Airline stands at the destination: UNVERIFIED and open (section 0).
* Config (CFG-BASE plus):
  `immersion: {enabled: true, copilot: true, cabin: true, confirmations: true, interphone: true, radio_readbacks: false}`;
  `gsx: {enabled: true}` (decided before the flight: with it the engine calls the pushback, GSX or the simulator's own tug, `engine.py:2375-2390`,
  `gsx.py:560-583`; how that behaves in MSFS 2024 is UNVERIFIED; with it off the engine calls nothing and the pushback is the user's own, method UNVERIFIED);
  `flight: {callsign: ARG123, ifr: true, profile: airliner}` (departure, destination and the cruise level come from the plan through `apply_flight_plan`).
  The aircraft type follows the simulator (`engine.py:1635-1654`).
* Harness gaps this recording meets (`docs/HARNESS_ISSUES.md`): the crew has never run under the harness (HI-21); `Synthesizer` is faked in replay, so anything that depends
  on audio length, such as PA durations and the timing of cues, can differ from the live run (HI-22); the announcement library on disk decides which cabin PA plays and its
  name is the text of the crew `ui` item (HI-23); the crew's behaviour depends on the immersion settings, which are in the header config (HI-24).
  Therefore, before the flight and again after it, the user records the announcement library: every file under the announcements folder (`<data root>/announcements`,
  `paths.py:176-188`) and under `immersion.recordings_dir` if one is set (`engine.py:131-150`), with size and sha256 of each and one hash of the listing, saved next to the
  recording as `announcements.txt`. The library is NOT touched until the replays are done, and replays run against a copy with the same hash. A one-line script that does it
  (checked on the Mac on another folder, not run on the user's machine; one run per folder):
  `python -c "import hashlib,pathlib,sys; L=[f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.stat().st_size}  {p.relative_to(sys.argv[1]).as_posix()}' for p in sorted(pathlib.Path(sys.argv[1]).rglob('*')) if p.is_file()]; print(chr(10).join(L)); print('LISTING', hashlib.sha256(chr(10).join(L).encode()).hexdigest())" <folder> > announcements.txt`
  A numbered variant of a recording is chosen by a hash of the text, not at random (`audio/announcements.py:361,451`, read, not run).
* Decide together before the flight, each UNVERIFIED because none of it was checked: whether MSFS's own ATC is off; use of the aircraft's autopilot; auto-rudder and takeoff
  assistance; an AI copilot; the way to push back without GSX; the way to shut the engines down at the stand; how to power the aircraft from cold at the gate. The tech lead
  assumes none of these.
* Weather: any, wind not calm. MSFS: at an airline gate at SAEZ, parking brake set, nothing started. COM1 on the ATIS. Load the SimBrief plan (SAEZ -> the destination) from the panel AFTER the recorder started (never a `.pln`, never `load_on_start`; do not press the panel's ATIS or briefing buttons).

Steps (the tech lead speaks first; every call is by push to talk and is recorded as an `stt` item; the user's words need not match the phrases):
1. BOARDING AND START. Tech lead: "Power up as I say" (the switches are the aircraft's own, read out). "Press ATIS in the panel; write down the letter." Expect an ATIS `tx`.
   Tech lead: "Now Ctrl+E" (automatic engine start). Expect, once the engines run with the aeroplane still at the stand: a cabin `ui` item (`ev == "crew"`) for the boarding announcement
   within seconds, boarding music (a bed, not a queue item) and a boarding-complete announcement about 150 s later (`crew.py:827-831`).
2. CLEARANCE. Tech lead: "Tune Delivery" (if the nav data has no Delivery at SAEZ, Ground issues it: the scenario in G1 says so). User: `<DEL>, Argentina one two three, IFR to <destination>, information <letter>, request clearance` (any natural words;
   the information letter only if the ATIS was heard; do not press the panel's ATIS or briefing buttons). Expect an IFR clearance with the planned SID or radar vectors, an initial altitude, the departure frequency, the squawk and, when the
   planned level is above the initial altitude, "expect flight level <the plan's level>, N minutes after departure". Tech lead: "Read back like this, and leave out the expect clause" (reading it back is refused today, see R2/G1 step 3):
   route, initial altitude, frequency and squawk. Expect `readback correct`. Then MANDATORY (this is now the only gate for the Phase 3 deletion of `last_clearance` and `log`, since G1 has no first officer):
   `First officer, what was our clearance`, then `First officer, what did they say`: no `tx`, an `interphone` row and crew speech (the crew's reads of `last_clearance` and `log`).
3. PUSHBACK. Tech lead: "Tune Ground." User: `<GND>, Argentina one two three, at <stand>, request pushback`. Expect `push and start approved` and, with `gsx.enabled`, a `cmd` for
   `gsx.start_pushback`. Tech lead: "Parking brake off now" (the crew watches that brake release, `crew.py:835`) and tells him what the pushback needs from him (UNVERIFIED, decided before the flight).
   Expect cabin `ui` items: the doors, the pushback checklist (8 s later) and the captain's welcome (26 s later).
4. TAXI. Tech lead: "When the pushback has finished, say: request taxi." Expect a route on the simulator's taxiways (`decision taxi_route source simulator`), hold short and readback (read back runway and
   hold-short). The tech lead says how much thrust to use, when to steer and when to brake. Expect cabin `ui` items once above 5 kt: the cabin welcome, then the safety briefing (`crew.py:850-861`),
   and the taxi checklist from the first officer. Expect the Ground handoff to Tower (unprompted `why handoff`).
5. HOLDING SHORT AND TAKEOFF CLEARANCE. Tech lead: "Tune Tower; say: holding short runway <rwy>, ready for departure." Expect `cleared for takeoff` (words not asserted), a cabin
   "cabin secure" item, then the before-takeoff checklist; read back `runway <rwy>, cleared for takeoff` (answered with silence by design, `controller.py:1126-1127`).
6. TAKEOFF. The tech lead says when to line up, when to set thrust, when to release the brake, at what speed to rotate, when to raise the gear and set the configuration (all read
   from the aircraft's own data, UNVERIFIED for the type). Expect the first officer's callouts as `ui` crew items ("Eighty knots.", "V one.", "Positive rate." are the texts in
   `crew_lines.py:2207-2212`; observe, assert only that some callouts appear). Expect the tower's unprompted `contact Departure <f>` after about 700 ft AGL (`HANDOFF_ABOVE_AGL_FT` `engine.py:5392`).
7. DEPARTURE AND CLIMB. Tech lead: "Read back, tune it, and say: passing <altitude>, climbing <altitude>" (the altitude from the instrument; above 3000 ft it is said as a flight level). Expect radar contact
   and the step climbs the plan and the controller give. The tech lead flies the climb to the plan's level (the aircraft's own procedure, UNVERIFIED for the type) and has him read each instruction back. Expect the
   handoff to the centre (`_centre_hands_on` `engine.py:5766`).
8. EN ROUTE AND DESCENT (old W3 steps 1 to 3, at jet speed: 90 nm is about 20 minutes, no 4x needed). Tech lead: "Tune the centre. Say: flight level <the plan's level>." Expect `radar contact`. At 55 nm or more from the
   destination, and at least 15 minutes of flying before the top of descent, he says: `<CS>, request descent`. Expect `expect lower in N minutes` (`DESCENT_ASK_MIN 15`, `controller.py:4766`); closer than that you get the descent
   itself: also acceptable, note which. He does not ask again. Expect the unprompted first descent (`descend via the <STAR>` / a crossing restriction / a level, with QNH, `ifr_descent`); he reads it back and the tech lead
   tells him how to fly it.
9. SPEED, HOLD AND ILS (old W3 steps 4 to 6, and old A1 step 8). After the handoff to Approach (`contact <APP>`): `<CS>, request speed two one zero`. Expect `no speed restrictions` (no traffic, nothing given before,
   `controller.py:4791-4794`). Optional, and now reachable with an airliner: `<CS>, request speed three one zero` below 10,000 ft. Expect `unable, above 250 knots below 10,000 feet` (`controller.py:4777-4780`); observe the
   wording. About 30 to 60 nm out: `<CS>, request holding`. Expect a hold over the STAR's or route's last fix (`hold clearance`: fix, side, legs, EFC); he reads back the altitude. He does NOT fly the racetrack: the tech lead
   tells him what to do with the aeroplane for 2 minutes (UNVERIFIED how; the engine sees only the position and `hold_requested`; the hold stays). Then `<CS>, request ILS runway <rwy>` (ends the requested hold,
   `controller.py:4432-4435`). Expect `cleared to leave the hold, proceed direct <fix>` and then the usual expect-approach, vectors or descent, the approach clearance, the handoff to Tower, then `cleared to land` within 10 nm
   (`LANDING_CLEARANCE_NM` `arrival.py:191`); the tech lead has him read each back as it comes and says when to start down and what to select (UNVERIFIED for the type). Whether the autopilot flies the approach is decided
   before the flight. Expect crew `ui` items: the cabin-ready exchange, the approach checklist, the one-thousand and five-hundred callouts, and a minimums callout if it applies.
10. LANDING. The tech lead says when to configure, the speeds, when to flare, when to brake (the aircraft's own data, UNVERIFIED). Expect the touchdown callout (airliner only), later "landed", and applause if gentle.
   The Tower hands to Ground (`_tower_hands_on` `engine.py:5454`).
11. TAXI-IN AND PARKING. User: `<GND>, Argentina one two three, runway vacated, request taxi to parking`. Expect an inbound taxi to an AIRLINE STAND (`controller.py:2130`, `ground.py:448-494`;
    `decision taxi_route inbound true`); what it says if SABE has none is observed, not asserted. The tech lead guides the taxi, the parking brake and the shut-down (UNVERIFIED how). Expect `taxi_in`, then `parked` and `disembark` cues
    once the brake is on and the engines are off. Stop the recorder after the `disembark` cue or after 90 seconds, whichever comes first.

About 60 to 70 minutes (the author's estimate: about 8 for steps 1 and 2, 10 for 3 to 5, 12 for 6 and 7, 20 to 25 for 8 and 9, 10 for 10 and 11; it was 35 to 40 before the old W3 arrival was added).

Verify (0.4), besides V0:
1. Header: `flight.profile` airliner, `flight.cruise_altitude_ft` absent or 0, `immersion` enabled, copilot and cabin true, `gsx` as decided; `announcements.txt` present.
2. The plan and the route arrival (the default cruise level is NOT checked any more: a filed plan's level overrides it, `engine.py:937-938`). The header has `flight.cruise_altitude_ft` from the plan
   and `flight.destination` of the chosen field; the `ifr_clearance` instruction carries the planned level in its "expect flight level" clause when it is above the initial altitude; `decision route event loaded`
   and `leg` rows; `decision request asked descent answer expect lower|the descent now`; `decision star ...` once; `decision request asked speed answer no restriction` for the speed inside 250 kt; the
   `decision hold event given reason requested` and `left`; instructions `hold`, `direct` and the approach clearance in that order (if the hold says `no fix`, the plan had no STAR or route fix 15 to 60 nm out: change the
   plan and re-fly). The `unable, above 250 kt below 10,000 ft` answer is observed if the optional request was made (`controller.py:4777-4780`).
3. The crew, from the `ui` items the harness records from `Engine.emit` (`engine_hooks.py:348-351`: fields `ev`, `text`, `speaker`): `ev == "crew"` items exist in these windows, in order: boarding (engines running, before the first
   brake release); doors and pushback (after the brake release); taxi and safety briefing (above 5 kt); cabin secure (holding short); takeoff callouts; approach (cabin ready, approach checklist, 1000 and 500);
   touchdown and landed; taxi-in; parked and disembark. A missing one is first looked up in the crew log (`CREW.write`, `crew.py:1505-1510`) for its refusal reason before it is called a failure.
   A `touchdown` item exists (airliner only, `crew.py:750-752`). Record the order of the crew items against the `phase` of the `pilot` rows and note any cue whose position looks wrong.
4. The ATC chain as G1 and G2: `pilot` row phases `preflight`, `cleared`, `taxi_out`, `holding_short`, `departure`, then `descent` or `approach`, `landing`, `landed`, `taxi_in`; a `decision approach` with the
   choice; `landing_clearance`; `decision taxi_route inbound true`, and the stand chosen (observe its kind).
5. Replay twice and compare the crew: `replay` the recording twice against the same pristine `nav.sqlite` and the same announcement library (same hash), `diff` the two outputs (V0.3), and then compare the
   lists of `ui` items with `ev == "crew"` of the two runs and of the live recording (text and order). Any difference between the two replays, or between a replay and the recording, is a HARNESS finding (HI-21 to HI-24:
   write it into `docs/HARNESS_ISSUES.md`), not a scenario failure and not a reason to re-fly.

---

## 5. Coverage matrix

Legend: `X` the scenario's purpose, `o` incidental but real. Blank means not covered.

### 5.1 ArrivalWatch clusters (4.6) and the other Watches

| | Descent + vectors | Holding | Approach clearance | Circuit + tower | SurfaceWatch | Departure/Climb/Sid | RouteWatch | RunwayWatch | AFIS | TrafficWatch |
|---|---|---|---|---|---|---|---|---|---|---|
| G1 | | | | | X | X | o | | | |
| G2 | X | | X | X (tower) | o | | | | | |
| G3 | | | | X | X | o | | | | |
| G4 | | | | X | o | | | | | |
| G5 (deferred) | | | | | | | | | X | |
| W2 | | | | | | X (if held) | | | | o |
| W3 | X | X | X | X (tower) | | | o | | | |
| W4 | X | o | X | X | | o | | | | X |
| W5 | | | | o | | | | X | | |
| W6 | | | | | | | X | | | |
| W7 | X | | X | X | | | | | | |
| A1 (+W3) | X | X | X | X (tower) | o | o (check-in step only) | o | | | |

### 5.2 Brain sub-machines (4.5)

| | Router | Phase table | Readback | Contact | Clearance | GroundOps | RunwayOps | Circuit+VFR | Approach cmds | Enroute | Emergency | TrafficView |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| G1 | o | X | X | X | X | X | X | | | o | | |
| G2 | o | X | o | X | | X (in) | X | | X | | | |
| G3 | o | X | o | o | | X | X | X | | | | |
| G4 | o | X | o | | | o | X | X | | | | |
| G5 (deferred) | o | X | | | | o | o | | | | | |
| W2 | X | o | o | o | | o | X | | | | X | X |
| W3 | o | o | o | X | | | X | | X | X | | |
| W4 | o | o | o | | | | X | | X | | | X |
| W5 | o | o | | | | X | X | X | | | | |
| W6 | o | o | o | X | X | | | | | X | | |
| W7 | o | X | o | o | | | X | | X | | | |
| A1 (+W3) | o | X | X | X | X | X | X | | X | X | | |

### 5.3 Hotspots H1 to H10 and strategies

| | H1 cycle | H2 traffic pull | H3 shared writers | H4 open exchange | H5 completion | H6 absent data | H7 clock | H8 exceptions | H9 wiring/toggles | H10 `state` |
|---|---|---|---|---|---|---|---|---|---|---|
| G1 | | | X (engine 10) | | X (readback clocks) | o | X (readback clocks) | | o | o |
| G2 | o | | X (arrival 5, engine) | | o | o | o | | o | o |
| G3 | | | X | | | | X | | o | o |
| G4 | o | | X (go_around) | | | | o | | o | o |
| G5 (deferred) | | | X (afis 5) | | | | o | | o | o |
| W2 | | X | | X | o | | o | | X (traffic at init) | o |
| W3 | X | o | o | | | o | X (`time.time()`) | | o | o |
| W4 | X | X | o | | | | | | o | o |
| W5 | | | X (watch writes) | | | | o | | o | o |
| W6 | | | X (`RouteWatch`) | | | | | | o | o |
| W7 | o | | | | | X | | | o | o |
| A1 (+W3) | X | | X (engine 10, arrival 5) | | o | o | X (`time.time()` in the hold) | | o | o |

### 5.4 Code paths that depend on the aircraft profile, and who covers them

Read in the code (the `file:line` are in section 0, decision 10, and in A1). `A1` = the airliner profile; `GA` = the general-aviation profile, which every other scenario uses.

| Path | Airliner branch | GA branch | Covered by | Not covered |
|---|---|---|---|---|
| Default cruise level (`controller.py:4662-4671`) | 33000 | 9000 | No recording: A1 files a plan (a plan's level overrides the default, `engine.py:937-938`; the old W3 arrival needs the plan), every C172 recording has a plan or a configured level | Both defaults, and 35000 for a heavy or super |
| Wake suffix on the callsign, by type not by profile (`phraseology.py:132-139`, `engine.py:1711`) | "heavy", "super" | none for a C172 | A1 shows the medium case (no suffix) | heavy and super suffix |
| Approach lines (`approaches.py:255-357`) | LNAV/VNAV, LNAV; RNP AR; category C | LPV, LP, LNAV/VNAV, LNAV; category A | A1 and the GA arrivals run the path with an ILS request | the RNAV line choice, LPV, RNP AR; a visual or RNAV approach for either profile |
| Arrival stand (`controller.py:2130`, `ground.py:448-494`) | airline stand | light ramp first | A1 (airline stand); G2 (GA stand) | an airliner at a field with no airline stand (A1 observes it, UNVERIFIED) |
| Callsign form (`engine.py:1627-1633`) | airline form | registration; explicit callsign wins | A1 (`ARG123`); every C172 scenario (a registration) | a company callsign on a business jet |
| Wake caution (`controller.py:3016`, `trafficinfo.py:205`) | never given to an airliner | given to a GA flight behind an airliner | A1 shows the airliner side (none); W4 only by chance if an invented or AI airliner is ahead | the GA caution as a designed case |
| Cabin crew, applause, boarding music (`crew.py:713,1108,1508`, `profile.py:83`) | yes | refused ("flight.profile") | A1 | the refusal side (G1 has the crew off now) |
| Touchdown callouts (`crew.py:750-752`) | airliner class only | no | A1 | turboprop and business jet classes |
| First officer (`crew.py:722-723`) | by `immersion.copilot` only | same | A1 (G1 no longer has one) | the C172 first-officer cues |
| Speed restrictions 210/160 kt (`arrival.py:136-137,873-916`) | given | given (no test of profile or type) | A1 (the airliner can fly them; a speed request only, nothing is given without traffic); W4 later (a C172 would be told 210 kt: a finding) | a speed fitted to the aircraft |

Plan items other than H1 to H10, and who protects them:

* DECOUPLE of ArrivalWatch (all four clusters): G2, W3, W4, W7 (descent, vectors, hold, approach), G2, W3, W4, W7, A1 (approach
  clearance), G3, G4 (circuit), G2/W3/W4/W7/A1 (tower). All of them except A1 with a C172.
* BRIDGE audio (`SayCompleted`): G1 (the readback clocks, real playback), and A1 for the crew's PA (HI-22). BRIDGE airport-data (`LayoutLoaded`, `AirportDataArrived`): G1 (layout present), W7 (approach data). BRIDGE weather: W5. BRIDGE
  traffic: W2, W4. BRIDGE sim-state: all.
* MOVE of `Instruction`/readback: G1. MOVE of `Phase`, `station_key`: all.
* PARALLEL config bag: G1 (`apply_flight_plan`), W3, W6 (route, plan fixes). PARALLEL clock: G1, W3, G3. PARALLEL traffic on/off: W2 (only
  "on at start", see section 6).
* DELETE (Phase 3 dead fields): A1 gates `last_clearance` and `log` (interphone, first officer, step 2; G1 no longer has the crew); every scenario gates `contacted`, `ifr_setting` (see discrepancies).
* REWRITE sub-machines: see 5.2.

---

## 6. What could NOT be covered by a user-recordable scenario

1. Mid-session config changes (the traffic toggle H9 `engine.py:3523-3537`; realism switches; `/flight`; Settings; `POST /api/flight`).
   The harness records the config once, in the header (`engine_hooks.py:1322`); `web/server.py:1181-1196` and `cli.py:1666-1678`
   mutate the live config with no recorded event, so a replay never makes the change. The plan's 4.9 "Traffic on/off ... TrafficEnabled/
   TrafficDisabled" cannot be checked against a recording. Stand-in: synthetic S-TOGGLE (section 7), which is script-based, not replayed.
2. ADS-B live traffic: `adsb.LiveFeedThread` (`engine.py:1445-1456`) is a thread of its own, not a recorded boundary (`BOUNDARIES`,
   `engine_hooks.py:84-120`); a replay would start the real network thread. Not recordable into a faithful golden.
3. VATSIM: `online` is a recorded boundary, but a human controller on your frequency cannot be arranged. The `self.human` branch
   (`engine.py:2978-2987`) is uncovered. (The plan keeps it in the engine.)
4. Panel buttons that are not entry points: `spawn_on_runway`, the traffic debug triggers, `use_gsx_vehicles` (`engine.py:2178,2213-2232,2200`).
   Their effect is lost on replay. Avoid them.
5. H8 (exceptions as control flow: `_layout_for`, `_ground_traffic`, `_safely_plan`): you cannot make a layout raise in MSFS. Only the
   "absent" half of H6 is covered by no recording: the taxi layout's case went with W1 (removed 2026-12-06) and the approach data's case with R3's early ILS request (dropped 2026-12-08).
6. Route loaded from a `.pln` or a typed route string: `load_route_text` creates `SimFixes` live (`engine.py:1803-1807`), an unrecorded
   boundary, so replay cannot reproduce fix resolution. Use SimBrief (`apply_flight_plan` carries the whole plan in its recorded arguments).
   SimBrief `load_on_start` runs `fetch()` on a worker (`engine.py:910-926`) which replay would run against the real network: do not use it.
   OPEN-1 (logged, not fixed): `SimFixes` at `engine.py:1803-1811` is not recorded by the harness, and its answers change the route and so ATC
   decisions. That is why every route comes from the panel's SimBrief button after start-up (the whole plan is in the recorded arguments of
   `apply_flight_plan`). The harness will be extended to record `SimFixes` later, in its own commit; until then no `.pln`, no typed route.
7. Languages other than English (whether SAEZ/SABE controllers speak English is open), bilingual fields, CTAF-only fields, ATIS-only fields, AFIS (G5 deferred), oceanic HF, centre-to-centre handoffs, VRP-based joins (the
   hand-kept data has points only at LFPN/LFQQ, in France; VRP codes of the FAA region are not spoken, `controller.py:3268`; the SAEZ/SABE region branch is observed, not asserted), night Special VFR, helicopters,
   first officer radio readbacks (`immersion.radio_readbacks`, `engine.py:5297-5342`; a cheap variant of G1 if you want it), the `taxi_rest` cut
   route (the old W1 step 6, dropped).
8. The panel's own projection of the session (`web/server.py`, 52 reads): not in any recording. The `ui` events of the recording show text only.
9. State outside the recording that changes what the engine does: `<data root>/airports/*.json` (the runway cache, loaded by `Engine.start`,
   `engine.py:3769-3774`, which replay never calls), and `nav.sqlite` (rewritten by `replace_airport`, `docs/REPLAY_FORMAT.md:109-111`).
   The guide has the clean-start steps; replay stability (V0.3) is the safety net.
10. Invented traffic replay determinism and timing control are unproven (see sections 1 and W2/W4). The seed-search method adds an untested risk:
    how often a replay diverges when `traffic.seed` is changed.
11. Spoken input path (`stt`): now the default for every recording, and the harness has not run it on Windows (`docs/REPLAY_FORMAT.md:149-179`).
    The recording keeps the recognised text, not the audio (`engine_hooks.py:1884`), so a recogniser mistake is frozen into the golden; replay itself
    does not exercise the recogniser.
12. Profile and aircraft-type paths no scenario reaches (all scenarios but A1 are a C172; A1 is one medium airliner; section 5.4):
    * the default cruise level for a medium airliner (33000: no recording files no plan any more, since A1 carries the old W3 plan), the 35000 ft default and the "heavy" or "super" wake suffix on the callsign (`controller.py:4668`, `phraseology.py:132-139`): they need a heavy
      or super type (A388, B744...), and A1 is medium by decision;
    * a turboprop or business-jet class (touchdown callouts are refused for it, `crew.py:750-752`; the approach lines and the speeds differ by class, UNVERIFIED);
    * the RNP AR approach choice, LPV and the other approach lines (`approaches.py:255-357`): every scenario asks for an ILS, which does not depend on the lines, and
      nothing in the nav data is known to carry an RNP AR procedure for SAEZ or SABE (UNVERIFIED);
    * the wake caution as a designed case (`controller.py:3016`, `trafficinfo.py:205`): given to a light aeroplane behind an airliner, it needs an airliner
      ahead on the final, which only W4's invented or AI traffic could produce, by chance (the invented traffic's types are not known here);
    * the answer "unable, above 250 kt below 10,000 ft" (`controller.py:4777-4780`): A1 (with the old W3 arrival) asks for 310 kt below 10,000 ft as an optional step, so the branch is observed there once flown (UNVERIFIED until then);
    * an airliner at an airline stand when the field's layout has none (observed in A1, UNVERIFIED), and a company callsign on a business jet (`engine.py:1627-1633`);
    * the crew with the harness's fake synthesiser (HI-22), the announcement library on another machine (HI-23): A1 records the library and compares replays,
      it does not remove the gap.

## 7. Synthetic headless scenarios worth adding (drafts, docs only; the decision to build them is postponed to Phase 2)

Style of `wilcoatc/replay/scenario.py`: virtual clock, `ManualSource`, the KTST/KDST fixture, `state()`/`say()`/`tick()`. I ran every
fragment below on the Mac (scratch files outside the repo; nothing was added to `wilcoatc/` or `tests/`). They are re-run regressions,
not replay inputs: they reach into engine internals or the live config, and a replay does not repeat those mutations. Keep their printed
transcript (or their normalised outbound stream, as `tests/golden/ktst_ifr_departure.golden` does) and compare after every phase.

Driver (what I used; the same setup as `scenario.record`, with a script and a config tweak, and an event sink):

```python
import io, os, sys, tempfile
from pathlib import Path
from wilcoatc.replay import clock as C, engine_hooks as EH, scenario as S, fixture

def run(script, tweak=None):
    tmp = Path(tempfile.mkdtemp(prefix="box-")); os.environ["WILCOATC_DATA"] = str(tmp)
    from wilcoatc import paths; paths._data_root = None
    db = fixture.build_navdb(tmp)
    from wilcoatc.engine import Engine                      # noqa: F401
    from wilcoatc.navdata.db import NavDB
    clock = C.VirtualClock(S.WALL_START, S.MONO_START, 0); patch = C.install(clock)
    undo = EH.install_record(io.StringIO(), serialize=True, seed=S.SEED,
                             clock_fns=(clock.monotonic, clock.time), header_extra={"utc_offset_s": 0})
    out = []
    try:
        cfg = S.scenario_config(); tweak and tweak(cfg)
        engine = EH.build_headless_engine(cfg, NavDB(db), stt_script=[])
        engine.on_event = lambda ev: out.append((round(clock.offset, 1), ev.kind, ev.text))
        patch.refresh(); script(S.Driver(engine, clock, patch, []))
    finally:
        EH.close_recording(); undo(); patch.uninstall()
    return out, engine
```

Start-up shared by the scripts (the first lines of `scenario.script`):

```python
def at_the_ramp(d, callsign="DAL123", com1=121.8):
    d.state(latitude=40.004, longitude=-99.998, altitude_ft=1000.0, altitude_agl_ft=0.0, on_ground=True,
            com1_active=com1, engines_running=False, type_code="B738", callsign=callsign,
            battery_master=True, avionics_master=True, heading_true=90.0, heading_magnetic=90.0,
            parking_brake=True, source="simconnect")      # source="simconnect" makes the engine read taxiways
    d.e.refresh_state(); d.e.begin_session(); d.tick(4)
```

S-RB (cheap twin of the old W1, now G1's readback cases, RAN; exercises `session.py:68-80,137-160`, `controller.py:945-1147`):

```python
def script(d):
    at_the_ramp(d); d.e.play_atis("KTST"); d.wait(20); d.tune(121.8)
    d.say("Test Clearance, Delta one two three, IFR to Destination, information Alpha, request clearance")
    d.tick(130, every=1.0)           # silence: chases at +35.6 s and +75.6 s, the full "I say again" at +115.6 s
    d.say("Delta one two three, maintain six thousand, squawk five seven six zero")          # altitude wrong: corrected
    d.say("Delta one two three, maintain eight thousand, squawk five seven six one")         # squawk wrong, but only the corrected item is judged
```

Observed (clearance issued at 22.2 s): `read back all instructions` at 57.8 and 97.8 s, `I say again, ...` at 137.8 s; the first readback is
answered `negative, climb and maintain 8000, read back` and the second (wrong squawk) `readback correct`. Also seen in the same fixture: a clearance
read back with the "expect flight level 240" clause is answered `negative, climb and maintain 8000, read back`; a readback with a wrong squawk and
nothing corrected before is answered `negative, squawk 5760, read back`; a Ground taxi instruction read back wrong three times gets corrections
twice, then `I say again, ...` the third time; `request pushback` while it is owed gets `read back hold short instructions`; `say again` gets the
instruction verbatim; a stale ATIS letter in the first call gets `Information Yankee is current, altimeter 2992` appended.

S-OPEN (cheap twin of W2, RAN; exercises `engine.py:2989-3021,4317-4390`; run it with `tweak = lambda c: setattr(c.flight, "callsign", "DAL127")`, because the
configured callsign wins over the state's):

```python
import time
from wilcoatc.atc.traffic import Call
def script(d):
    e = d.e; at_the_ramp(d, "DAL127", 121.9); d.tune(121.9)
    now = time.monotonic()
    e._traffic_queue.append(Call(text="x", language="en", from_pilot=False, position="GND", speaker="Test Ground",
                                 flight=None, at=now + 8, exchange=7, mhz=121.9))
    e._exchanges[7] = (True, now)                       # the exchange was opened and heard; its answer is still to come
    d.say("Test Ground, Delta one two seven, at the ramp, request pushback")    # first call, missed callsign: no reply
    assert e.session.first_call_missed == "KTST:GND:121.900"
    d.say("Test Ground, Delta one two seven, request pushback")                 # second call: "standby", reply held
    assert e._held_reply is not None
    e._traffic_queue.clear(); d.tick(4, every=1.0)       # exchange over: the held answer is spoken
```

With `DAL123` instead of `DAL127` the first call is answered `standby`. With the exchange open on the first call, `pan pan pan pan pan
pan, medical` is answered at once with `state the nature of your emergency, souls on board and fuel remaining`. After the migration
`_traffic_queue` and `_exchanges` no longer exist: re-aim the injection at the bridge's `ExchangeOpened` input.

S-TOGGLE (the only way to exercise H9's disable branch, RAN; `engine.py:3523-3537,3580`): run with `tweak = lambda c: setattr(c.traffic, "enabled",
True)`, `at_the_ramp(d, com1=121.9)`, `d.tune(121.9)`, `d.tick(5, every=2.0)`; then `d.e.brain.traffic is d.e.traffic` is true; set
`d.e.config.traffic.enabled = False`, `d.tick(2)`: `d.e.brain.traffic is None`; set it True, `d.tick(3, every=1.0)`: the injector again.

S-ARR (cheap twin of G2/W7 without the simulator, RAN, partly): aeroplane 42 nm north of KDST (40.6, -99.2) at FL120, heading 180,
`tune(120.4)`, a check-in, then 10-second ticks moving south and descending. The real engine produced radar contact, `descend and maintain 11000`,
`expect the ILS runway 18 approach`, `descend and maintain 4000, cleared ILS runway 18 approach`, `contact Destination Tower`, then
`Destination Tower, wind calm, runway 18, cleared to land`. Approach data is never available there (no simulator), which is the H6 "unknown"
state. Caveat: I did not give correct readbacks in that run, so the chase and reissue repeated between the steps (that is itself what W1
pins); a faithful S-ARR needs a script that reads each instruction back. I do not give code for it.

S-VFR (RAN, partly): the KTST circuit chain: taxi, `ready for departure, closed traffic`, `cleared for takeoff, make left closed traffic`,
`downwind ... touch and go` answered `report turning base`, `base` answered `cleared for the option`. Positions were set by hand each tick and
the late part of the script was not checked, so I only claim the chain up to the option clearance.

Which weak spots a synthetic script covers more cheaply or more exactly than a recording:

| Weak spot | Synthetic | Note |
|---|---|---|
| H4 open exchange, first call missed (both outcomes), emergency never deferred | S-OPEN | exact timing and callsign control; a recording (W2) is still needed for the real injector's exchange shape |
| H5 readback clocks, narrowing, reissue | S-RB | the virtual clock gives exact seconds; G1 adds real playback timing |
| H6 data absent | S-ARR (approach data), the fixture's `taxi_route source invented` | the "present" half needs the real simulator |
| H9 traffic disabled mid-flight | S-TOGGLE | the only way; not replayable |
| H1/H2 traffic ahead | stub `brain.sim_traffic` / `brain.traffic` (not run) | W4 is opportunistic; a stub is exact |
| H8 exceptions as control flow | make `engine.brain.ground_layout` raise (not run) | cannot be forced in MSFS |

Not drafted, not run, ideas only (I make no claim they work): a stub `brain.sim_traffic = lambda: [Seen(...)]` to force "number two" and a
speed restriction (the real engine sets that same attribute, `engine.py:410`); a stub `brain.traffic` whose `runway_is_busy` is true to force the
held departure and the DepartureWatch release.

### Derived recordings (proposal, pending)

Idea: take a real recording, inject inbound items into it (pilot calls, entry-point calls, toggles), run the engine in replay, and save the
new outbound stream as a golden labelled "derived". A derived golden records what today's engine does with the injected input, not
real-sim evidence, and must never be passed off as one. It would let one real flight cover cases the user cannot or should not fly
(a panel toggle, a call at an exact second, a second pilot call during an exchange). It needs a lenient-answer replay mode, because the
strict replay raises Divergence as soon as the engine's answers differ from the recorded ones, and an injected call changes them. That is a
harness change, so this is an OPEN item, not done now and not part of Phase 0.

## 8. Plan discrepancies (contradictions between OLD_TO_NEW_API_MAP.md and the code), with evidence

1. 5.3 H4 order of events. The plan says `respond()` runs, `remember` runs, "and only then does the engine check `_congested()`". In the code `_congested()` is
   evaluated BEFORE `respond()` (`engine.py:2993`), and the first-call-missed case returns before `respond()` ever runs (`engine.py:2994-2996`). Only the
   hold-the-reply decision is taken after (`engine.py:3006-3021`). So the "stale state" problem exists for every congested call except an unworked
   first call.
2. 5.3 H5 "the readback clock starts when the transmission has finished playing". The comment at `session.py:62-67` says so, but the code stamps `issued_at`
   at composition (`session.py:97`) and keeps it from running by restarting it every tick while the speaker, the transmit button or a recognition is busy
   (`engine.py:5362-5364`, `session.py:148-160`; also `_copilot_reads_back` `engine.py:5321` and the held reply `engine.py:4377`). It is equivalent to within a tick,
   but a `SayCompleted` event is a (small) behaviour change, and the replay can only see it through the recorded `player.busy` reads.
3. 2.4 / 5.3 H3 phase writer counts. "~70 writes to `.phase` ... traffic 27, controller 23, engine 10, arrival 5, afis 5": the 27 in `traffic.py` are writes to the
   AI flights' own string `Flight.phase` (`traffic.py:1458,1463,...,2232`), not `FlightSession.phase`; `traffic.py` does not import the session. The session phase
   has 43 writers (23+10+5+5), as 4.5 says. 2.4 overstates by 27.
4. 4.7 / 5.3 H2 "the brain's four traffic accesses (2110, 2501, 2546, 2956) are all reads". There is a fifth, in the watch: `arrival.py:977` (`traffic =
   self.brain.traffic`, iterates `traffic.flights`). And the brain pulls the simulator's aeroplanes through `brain.sim_traffic` = `Engine._sim_contacts`
   (`engine.py:410,4604-4615`, `controller.py:2943-2991`), a second pull of live data which the traffic bridge row ("TrafficInjector.flights, ADS-B,
   ground_occupancy, runway_is_busy") does not list.
5. 4.10 / 6.3 Phase 3 "7 session fields with no hits (last_clearance ifr_setting atis_letter contacted last_transmission_at log ...)". Checked by grep:
   `contacted` is read and written (`session.py:540,556`, behind `established_with`); `last_clearance` is written `session.py:572` and read `crew.py:2248`;
   `log` is appended `session.py:581` and read `crew.py:2243`; `ifr_setting` is read `engine.py:1613`; `atis_letter` is not a `FlightSession` field
   (the engine writes `atis_acknowledged`, `engine.py:2976`; the grep hits are other classes); `assigned_speed_kt` is written in `session.py:596` and never read
   (dead in effect); only `last_transmission_at` (`session.py:518`) has no other use. The plan says "real grep first" and that its scan was name-based, so this
   may be known; I list it because the list as written would delete live fields. G1 (interphone) gates `last_clearance` and `log`.
6. 4.6 "Its own state is only `self.navdb` and `self.brain`". `ArrivalWatch.__init__` also holds `self._star_logged` (`arrival.py:221`), a once-per-(field, runway,
   STAR) memo that decides whether a `decision star` row is written; it must travel with the decoupling or the log row (which is in the golden) changes.
7. 4.9 PARALLEL "Traffic on/off ... TrafficEnabled/Disabled event sent beside the old toggling" with replay as the check: the toggling is a live-config mutation by
   the panel (`web/server.py:1181-1196`) polled in `_one_tick` (`engine.py:3523-3537`); no event exists and the harness does not record it, so the check cannot be made
   from a recording (section 6.1).

Notes from reading, not contradictions: `Phase.PUSHBACK` and `Phase.PARKED` are never assigned anywhere in the code (`grep "phase = "` in
`controller.py`, `engine.py`, `arrival.py`, `afis.py` shows none), only consumed (`crew.py:212,1068`, `checklist.py:741,754`, `engine.py:724,2577`);
`Phase.LINED_UP` is only written by `afis.py:504,520`. The goldens will never show them and a new phase table that starts to emit them is a change.
`ControllerBrain` has 151 methods and `FlightSession` 114 fields (both match the plan).


## 9. Learnings on WilcoATC behaviour

What the R3 recording (2026-12-08, `recordings/R3/R3.wreplay.gz`, sha256 `8cf3f796…`, recorded on `29a8ae8`) and the code around it showed about how WilcoATC behaves. One entry per behaviour: GIVEN is what must hold, WHEN is the change that triggers it, THEN is what happens. `Seen` is the recording time in seconds; `Code` is where it is decided (file:line at the working tree of 2026-12-08, in `wilcoatc/`); `Status` says what was checked. Status words: SEEN (in the recording), CODE (read in the code, not seen), UNVERIFIED (a guess). These describe today's behaviour, not what is right: the new brain is checked against them, and where they look wrong (the parser items L11, L12, L13 and L16) they are a decision, not a given.

**L1. Nothing is said unprompted until you have called the station.**
GIVEN a flight that has tuned Approach (120.6 at about 130 s) but has not spoken to it, airborne inside 40 nm of SABE.
WHEN the pilot's first call to that station is answered.
THEN the station is added to `session.contacted` and the arrival watch starts working it; until then it says nothing, and it is never removed (so a station called once stays "contacted" for the rest of the flight).
Seen: R3, silence from 130 s to 437 s (only `picture` decisions); first reply 437.2 s. Code: `atc/arrival.py:254`, `atc/session.py:539-541,555-556`; no `contacted` removal anywhere (grep). Status: SEEN and CODE.

**L2. The first call is answered "identified", then vectors start within about 30 s.**
GIVEN `contacted` just set for Approach, ground speed 114 kt (above the 100 kt floor), 38 nm from SABE, no route loaded, 4,554 ft.
WHEN the check-in is accepted (437.2 s).
THEN "…Approach, identified." at once, then a vector (left heading 089, "vectoring for ILS approach runway tree one") at 470.6 s, "expect the ILS runway tree one approach" at 478.6 s, and, after the heading readback, "descend to tree thousand" at 507.4 s (`decision descent`, `floor_source intercept, field+2500`, `starts_nm 30`).
Code: `atc/arrival.py:116` (`VECTOR_FROM_NM` 40), `:119` (`VECTOR_GAP_S` 30), `:465` `_first_descent`, `:487-488` (100 kt), `:682` `_radar_vectors`. Status: SEEN; the 33 s before the first vector is not explained (probably the 30 s gap, UNVERIFIED).

**L3. Headings are geometry to the runway line, in true, spoken in magnetic. No navaid, no fix, no IAF.**
GIVEN the runway end's true heading from the nav data (SABE 13: 124.0 true, `le_heading_degT`), an aircraft position, no route or STAR.
WHEN a vector is computed.
THEN the controller works out a true heading that joins, bases or intercepts (about 30°) the extended centreline of that runway, converts it with its own magnetic-variation model (-10.3° at SABE, so 124 true is about 134 magnetic) and speaks the magnetic heading. It never names a fix, a VOR or an IAF (no IAF concept exists in the code), and the localiser course in the sim is not read.
Seen: R3 470.6 (heading 089), 1084.1 (179), 1138.3 (044), 1189.8 (344). Code: `atc/final.py:103-123`, `atc/vectors.py:122-144`, `atc/arrival.py:749,768,828,934-937`, `navdata/magvar.py`. Status: CODE and SEEN; the model against the simulator's variation is UNVERIFIED (a degree or two is possible).

**L4. The runway in use comes from the wind, is kept, and may start from cached weather.**
GIVEN `weather.online false`, a fresh session, runways 13 and 31 at SABE, a cached observation with wind about 020 at 5 kt.
WHEN the first runway decision is taken (99.2 s, `decision approach`, `why nothing known`, `runway 31`).
THEN runway 31 is chosen and kept: it changes only when the tailwind on it exceeds about 5 kt.
Seen: R3 99.2 and the ATIS (letter T, `weather cached SABE`), 831.8 (`sim SABE (observed wind)`, letter U, at 4.4 nm and 2,412 ft AGL), 1500.7 (`sim surface wind`, letter V); all say 31; the sim's ambient wind at the aircraft was 269 at 2 kt. Code: `atc/controller.py:4588-4627` (`_wind_runway`, `runway_in_use`), `engine.py:1905-1956` (`weather_for`), `weather/metar.py:421-425,461-472` (`NEAR_FIELD_NM` 5, `NEAR_FIELD_AGL_FT` 2500, `SURFACE_WIND_AGL_FT` 500), `weather/metar.py:42,220-228,263-271` (the cache file `metar_cache.json`, `{station: {fetched, raw}}`, served as source `cache` however old when `weather.online` is false). Status: SEEN and CODE. The sim's wind is used for a field only inside 5 nm and below 2,500 ft AGL, so the wind set in MSFS cannot change the runway ATC picks at 18 nm (found when a 20 kt wind from 130 set in MSFS still gave runway 31, R3b attempt 2026-12-09, not recorded): to choose the runway, edit the field's entry in the cache. No SABE entry exists in `preferred_runways.csv`.

**L5. The approach clearance and the handoff belong to the runway it picked, not the one you fly.**
GIVEN ATC working runway 31 (cone on the 304° side) and the pilot on the opposite final, runway 13.
WHEN the pilot flies the 13 final from 4.4 nm to the threshold.
THEN no approach clearance and no Approach handoff are given; the Tower, if tuned, can only answer calls.
Seen: R3 first approach, 810 s to 972 s (no `approach_clearance` decision until 1189.8). Code: `atc/arrival.py:1246-1302` (`_approach_clearance`), `atc/final.py` (`in_cone`, `CONE_DEG` 30). Status: SEEN (absence) and CODE.

**L6. The arrival watch only works the station the radio is tuned to.**
GIVEN a flight that has called both Approach and Tower (both in `contacted`).
WHEN COM1 is on Approach (120.6) for the whole second approach, 1199 s to 1481 s.
THEN only the Approach branch runs: no landing clearance, no "cleared to land", the calls meant for Tower are answered by Approach ("roger", "you are airborne, say intentions").
Seen: R3 1273.0, 1406.1, 1432.5, 1449.0, 1473.0 (all `TX[APP]`); COM1 state unchanged from 1180 s to the end. Code: `engine.py:4795-4812` (`arrivals.look` called with the tuned station), `atc/arrival.py:277-283` (`field` for APP/DEP/CTR versus TWR). Status: SEEN and CODE.

**L7. Approach hands the flight to Tower only when cleared and established, and about 6 nm out.**
GIVEN an approach clearance given and the aircraft in the final's cone, 6.4 nm from the threshold.
WHEN the aircraft is established.
THEN "contact Jorge Newbery Tower one one eight decimal eight fife. Good day" with `decision handoff to tower why "cleared and established on the final"`.
Seen: R3 1199.3 (second approach only). Code: `engine.py:5629` (`_radar_hands_on`), `:5736`. Status: SEEN; the function itself not read in full.

**L8. A landing clearance comes in three kinds, and only two write the `decision landing_clearance` row.**
GIVEN an IFR flight, airborne, on Tower.
WHEN (a) the pilot calls and the runway is clear and within 10 nm: reply path, no row. (b) the pilot's call arrives beyond 10 nm or before `re_established`, or the runway is occupied: "continue approach" (a `tower` decision with `event continue` or `landing_clearance said continue`), then the arrival watch clears by itself later: unprompted path, a plain `decision landing_clearance` row (no `said`). (c) a runway occupied or a departing aircraft ahead: `landing_clearance` with `said` land_after, anticipated, continue or runway_now_clear.
THEN the clearance text and the instruction `landing_clearance` are the same in all three; only the row differs.
Seen: (a) R3 887.4 (cleared to land, no row). (b) and (c): not seen. Code: `atc/controller.py:2358-2364`, `:3425-3459` (`_tower_check_in_on_final`), `:3478-3486` (`_issue_landing`: over 10 nm or not re-established gives continue approach), `:2596-2650` (`landing_or_withheld`, occupied paths), `atc/arrival.py:1580-1602` (`_tower`, plain row then `clear_to_land`), `:1606-` (`_runway_owed`). Status: CODE for (b) and (c); the call that produced R3's clearance (a "readback" with `pattern_leg final`) was not traced to `_tower_check_in_on_final`.

**L9. An IFR arrival that calls Tower beyond 10 nm is told to continue, then cleared on its own.**
GIVEN an IFR flight, airborne, established with Tower, more than 10 nm from the airport (or just after a go-around, not yet descending 300 fpm in the cone).
WHEN the pilot says "established" or checks in.
THEN Tower says its "runway X, continue" line (no readback owed); once the aircraft is in the cone within 10 nm of the threshold and arriving, the watch clears it unprompted.
Code: `atc/controller.py:2358-2364`, `:3425-3459`, `:3478-3486`, `atc/arrival.py:1580-1602`. Status: CODE only (planned for W4, or R3b if the early check-in is flown).

**L10. After an occupied-runway "continue", the watch gives the clearance when the runway frees, or orders a go-around.**
GIVEN a landing withheld, an occupant on the runway.
WHEN the occupant clears, or the aircraft gets within `GO_AROUND_NM` of the threshold or below 200 ft above the field with the runway still occupied.
THEN `cleared to land` (`landing_clearance said runway_now_clear`) in the first case, `order_go_around` in the second.
Code: `atc/arrival.py:1606-1650`, `atc/controller.py:2660`. Status: CODE only (W4).

**L11. "Establish" (without the -ed) is not "established".**
GIVEN a call to Tower or Approach with the recogniser writing "Establish ILS runway one three".
WHEN the parser classifies it.
THEN it is a readback with a runway value (runway "01", "31" or "13" from the digits), not `report_established`, and the station answers "roger".
Seen: R3 829.8 (readback runway `01`), 1273.0, 1406.1; parser run on the transcripts confirms. Code: `atc/intents.py:831-833` (needs "established"). Status: SEEN and run on the parser.

**L12. "Request clearance to land" is an IFR clearance request.**
GIVEN an aircraft in the air.
WHEN the pilot says "request clearance to land".
THEN the parser gives `request_clearance`, and the controller answers "you are airborne, say intentions".
Seen: R3 864.0 (Tower), 1432.5 (Approach); the parser gives `request_landing` only for "request land" or "request landing". Code: `atc/controller.py:2426-2428`, `atc/phraseology.py:2163`. Status: SEEN.

**L13. "Request go around" is not understood; "going around" is.**
GIVEN an aircraft on short final cleared to land.
WHEN the pilot says "request go around".
THEN `unknown`, and the tower says "say again". "Going around" (or "go missed", "executing missed") is a go-around.
Seen: R3 955.8, then 972.8. Code: `atc/intents.py:723`. Status: SEEN and run on the parser.

**L14. An announced go-around on Tower is a runway-heading climb to field elevation plus about 2,500 ft, then back to Approach at about 700 ft.**
GIVEN an IFR arrival cleared to land on Tower, 160 ft AGL, 0.1 nm from the threshold.
WHEN the pilot says "going around".
THEN `decision go_around seen false announced_on TWR runway 31 altitude 3000 source field+2500`; "go around, fly runway heading, climb to tree thousand"; `going_around` set, the landing clearance spent, the approach clearance and both Tower handoffs re-armed, the vector state reset; at about 700 ft AGL the Tower says "contact Approach one two zero decimal six".
Seen: R3 972.8, 1002.2 (readback accepted), 1055.4 (handoff, 653 ft AGL at 1053 s). Code: `atc/controller.py:3714-3789`, `config.py:1409` (`go_around_vectors` default true), `engine.py:5392,5463-5466`. Status: SEEN.

**L15. After the go-around Approach re-vectors you unprompted, within 30 s of the handoff.**
GIVEN `going_around` true, the aircraft tuned to Approach, climbing away.
WHEN the pilot reads back the handoff and the radio is on 120.6.
THEN Approach gives vectors from where the aircraft is ("turn right heading one seven niner", then base 044, then "cleared ILS … report established" at 344): without any new check-in.
Seen: R3 1084.1 (29 s after the handoff call, a second after the readback), 1138.3, 1189.8. Code: `atc/arrival.py:1287` (no clearance while `going_around` until re-vectored), `atc/controller.py:3761-3770`. Status: SEEN.

**L16. The readback "one seventy nine" is heard as heading 1.**
GIVEN a heading instruction "one seven niner".
WHEN the pilot reads it back as "one seventy nine".
THEN the parser takes heading 1 and the controller says "negative, fly heading one seven niner, read back".
Seen: R3 1111.1 and 1111.6 (`values {'heading': 1, 'runway': '31'}`). Code: not traced. Status: SEEN (the parser line is UNVERIFIED).

**L17. After a go-around the clearance waits for `re_established`.**
GIVEN `going_around` true.
WHEN the aircraft is back in the final's cone within 10 nm and descending faster than 300 fpm.
THEN `re_established` clears the flag and the clearance can be given again; before then Tower answers a call with "continue approach".
Code: `atc/controller.py:3832-3854`, `:3478-3486`. Status: CODE only (not exercised: the second approach never reached Tower).

**L18. Landing without a clearance is called by whichever station is tuned.**
GIVEN `cleared_landing` false, the aircraft airborne at the previous look.
WHEN it touches down and ground speed passes 20 kt.
THEN "you landed runway tree one without a landing clearance, an occurrence report will be filed", once per flight, from the tuned station (here Approach).
Seen: R3 1481.2. Code: `atc/watch.py:152-165` (`ROLLING_KT` 20 at `:62`), `atc/phraseology.py:2214`. Status: SEEN.

**L19. The inbound taxi route is invented when the simulator gives no layout.**
GIVEN `layout` null (the simulator's facility data not available) and a Ground call from the runway.
WHEN the pilot says "runway vacated, request taxi to parking".
THEN `decision taxi_route inbound true source invented why "the simulator has not described this airport"`, "taxi to the ramp via Victor, Delta, Hotel".
Seen: R3 1592.7. Status: SEEN (known: the layout is always null in recordings).

**L20. With COM1 left on the departure Tower at the start, that Tower speaks.**
GIVEN a recording that starts in the air near SAEZ with COM1 on Ezeiza Tower (118.6) and `flight.departure` empty.
WHEN the session begins.
THEN Ezeiza Tower says unprompted "contact Baires Control one tree fife decimal tree seven fife. So long" (11.0 s) and "read back the frequency" (57.6 s), and the SAEZ ATIS runs (15.8 s).
Seen: R3. Status: SEEN; the cause is UNVERIFIED (probably the session anchoring to the field under the aircraft, `engine.py:1656-1680`).

**L21. No speed instruction without traffic; jets' speeds otherwise.**
GIVEN nobody ahead on the approach (traffic off).
WHEN the arrival watch looks for speed control.
THEN `decision speed event none why "nobody ahead on the approach"`, no instruction. With traffic ahead it gives 210 kt then 160 kt to any aircraft, a C172 included.
Seen: R3 507.4 (none). Code: `atc/arrival.py:135-137,873-916`. Status: SEEN (none), CODE (with traffic, W4).

**L22. Night, for the code, starts at the sun's centre 6° below the horizon (ICAO default).**
GIVEN region ICAO, SABE at 34.56 S, 58.42 W, the real clock.
WHEN the sun is below -6°.
THEN `is_night` is true; the "land after" clearance is only given by day for the UK, ICAO and DE regions. On 2026-12-08 the sun was at +27.7° at 17:30 local and sets past -6° at about 20:25 local.
Code: `atc/svfr.py:93-100`, `atc/controller.py:2625-2626`; computed with `atc/afis.py` `_sun_elevation`. Status: CODE and computed.
