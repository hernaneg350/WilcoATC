# Scenario log

One entry per scenario, written when it is closed. What is VERIFIED here was checked on the tech lead's Mac against the files received; what is not, is said.

## Scenario 0: setup and the rehearsal (S0b). CLOSED 2026-12-06 (user)

**Decisions made in Scenario 0**
* Launch mode for every scenario: `gui` (the panel). `console` stays the fallback.
* Push to talk: keyboard, SPACE (`ptt: {mode: keyboard, key: space}` in the config).
* Registration: LV-SKY (`flight.callsign`). The recogniser's handling of an Argentine registration is not separately verified; the S0b recording has 9 `stt` items.
* SimBrief: loaded from the panel after start-up ("Load latest flight"); never `load_on_start`, never `.pln`. The S0b recording has one `load_flight_plan` unit.
* Transfer from the Windows machine to the tech lead: the agent queue on the Mac (`http://192.168.0.225:8765`); worked for the recording (1,167,158 bytes) and its validation output.
* Config: `docs/scenarios/configs/S0.yaml` is the user's regular config with four edits (`traffic.seed` 12345, callsign `LV-SKY`, `ifr` true, profile `general_aviation`). The S0b recording itself was made with the user's old settings (callsign `LVSKY`, profile `airliner`) and only the traffic seed edited. No FSLTL fleet or AI livery packs (accepted gap).
* `nav.sqlite` baseline: sha256 `89a3f155…7867b4d`; the S0b header has the same sha.

**The recording** (`S0.wreplay.gz`, received as message 6; kept UNTRACKED in the project folder under `recordings/S0/`, in no commit; the tech lead's sandbox cannot create a folder outside the project, so moving it elsewhere is one `mv` for the user)
* Saved with it: `recordings/S0/REPLAYED_WITH.txt`. Recorded on commit `1b3b123` (stated by the user; the file has no commit in its header, it predates HI-42). Replayed, with the final harness, on commit `746c88c` (clean tree): `python -m wilcoatc.replay replay recordings/S0/S0.wreplay.gz --navdb recordings/S0/nav.sqlite -o recordings/S0/runs/replayN.golden`; 5,748 outbound items; two replays byte-identical. sha256: recording `aa38ad63…cbf85a7`, `nav.sqlite` `89a3f155…7867b4d`.
* VERIFIED: `validate` ok, 83,995 items, complete, `closed by: sigint` (the clean-stop path of HI-29 works on a real Windows run), seam 3, source simconnect, `hash_unpinned: false`, traffic on with seed 12345, 1,690 ticks, 7,325 units (5,620 of them the panel's `weather_for` and `atis_for` polls).
* Replay: it did NOT run to the end at first. The investigation (HI-37) found two causes in the harness, both fixed on `brain-migration` (`b7fff90`, `03b6a6e`). With them the replay runs to the end (5,748 outbound items) and two replays are byte-identical (`cmp`). That satisfies the Scenario 0 criterion (the throwaway recording validates and replays identically twice).
* NOT equal to the recording: 27 output blocks differ after ignoring the mock's object ids, the `now` argument of the simulator commands and the `attach` repr: float-level noise from clock offsets under 15 ms, two extra lines "The radio has power.", and one decision (TAM986's order `land` in the recording, `handoff` in the replay at 923.6 s). Not investigated.
* The recording predates HI-37 to HI-40, so it has no `tk`/`tm` and no `msfs_reply`. It was not re-recorded.

**Found by the rehearsal**
* HI-37 (two replay causes), HI-38 (the in-game panel froze during a long tick; fixed for the polled reads, click handlers still wait), HI-39, HI-40 (diagnostics), plus the earlier HI-25 to HI-36.
* The live tick is often long: median 407 ms, 29 of 1,690 ticks over 5 s, the longest 37.3 s (slow simulator calls, speech synthesis). Recording overhead may add to it.

**Not verified**
* HI-25 (the Windows launcher child process): the user's `validate` ran with `--no-reexec`; whether the recording itself went through the launcher is not known.
* Console events and SIGBREAK on Windows; the panel modes' own signal handling.
* The mock against the real SimConnect library; `msfs_reply` against the real library.
* The fixes against a NEW recording made with them.
* The tick id, the evidence items and the panel fix in a real run.

**Next:** the scenarios at forkpoint B, one at a time, on commit `9f6707a` (see `RECORDING_GUIDE.md` section 1). Parked, not built: `replay-observed-channels` (design note `docs/REPLAY_CHANNELS_DESIGN.md`).

## Scenario R2 (G1: IFR departure at SAEZ, C172). CLOSED 2026-12-07 (user), with gaps listed below

**Recordings** (received through the comms queue, messages 7 to 10; kept UNTRACKED in `~/WilcoATC-recordings/R2/` beside `S0/`, in no commit; moved there 2026-12-07 and replayed again from there)

| File | sha256 | Items / ticks | What it is |
|---|---|---|---|
| `R2.wreplay.gz` | `ffd726c0…035c872` | 63,936 / 1,667 | Short run, NO SimBrief plan. Clearance, silence prompts, readbacks, then the handoff. Ends there |
| `R2b.wreplay.gz` | `ae986564…c4e345c3` | 108,049 / 2,209 | The full flight, plan loaded (cruise 4000, `SAEZ VANAR VANAR SABE`, no SID): clearance to the first Departure call |

* VERIFIED on the Mac: both `validate` ok (exit 0, complete, `closed by: sigint`); each replayed TWICE with the S0 `nav.sqlite` (sha `89a3f155…7867b4d`, equal to the header's) gives byte-identical output (R2 71 outbound items, R2b 123), no divergence.
* Recorded on commit `2684d78` (branch `brain-migration`, tracked files dirty, config asks `ef0969b`: the HI-44 line). Replayed on `013d707` (the HI-43 line). The two lines are not reconciled (the user said not to worry for now); the replay says "recorded on commit unknown (predates HI-42)" although the header carries a commit. What was dirty on Windows is not known.
* Config on Windows: `cruise_altitude_ft: 4000` in both headers (not the 0 of `configs/R2.yaml`).

**1. What was reproduced from the scenario** (R2b unless said; times are seconds on the recording clock)

| Step | Evidence |
|---|---|
| Clearance on Ground (no Delivery), radar vectors, no SID, no ATIS call | `request_clearance` at 130.1, `phase preflight`; clearance 130.2 with runway 35, climb FL040, departure 119.9, squawk |
| Case 1, silence | chase prompts at 187.3 and 231.2, "I say again" at 274.9 (see "Not as expected": the times) |
| Clearance read back (`readback correct`), `phase cleared` on the next call | 323.7 readback, 324.2 `readback correct`; the taxi call at 380.8 shows `phase cleared` |
| Case 4, say again | 423.9 verbatim repeat |
| Case 3, a request while a readback is owed | pushback request 495.6, answer "read back hold short instructions" (twice, the second unprompted at 547.8); nothing approved |
| Case 2, wrong readbacks | negative at 578.6, negative at 603.6, "I say again" (whole instruction) at 645.4, `readback correct` at 681.1 |
| Phases | `preflight`, `cleared`, `taxi_out`, `holding_short` (Tower frequency readback and takeoff call), `takeoff`, `departure`. No `pushback` row |
| Handoffs | unprompted Ground to Tower at 1005.1 (`read back the frequency` at 1048.8), Tower to Approach/Departure at 1431.8 |
| Takeoff | `decision takeoff said runway_heading why no SID cleared`; "cleared for takeoff" at 1206.6 |
| Departure | check-in at 1501.4, `decision climb direct VANAR`, "identified, proceed direct Vanar" |
| No crew, no GSX | the strings `gsx`, `interphone`, `crew` appear only in the header |

**2. What was NOT reproduced**

| Item | Why |
|---|---|
| The "expect flight level" clause (case 6, first half) | With cruise 4000 the clause cannot appear: it is added only when cruise is above the initial altitude (`phraseology.py:397`). R2b's initial altitude was 4000, equal to cruise |
| The taxi route from the simulator (`source simulator`) | `layout` came back null: the simulator's facility API was not available (below) |
| Case 7 (optional: request taxi again, call Tower unread) | not flown |
| One step climb | the recording stops at the direct to VANAR; `step_ft` is None |
| Readback clock times | see below |

**3. What was reproduced on top of the scenario**

* A readback REJECTED although it was correct (R2, 293 s): the recogniser wrote "flight level zero sixty" for "flight level zero six zero"; `IntentParser` takes no altitude from "zero sixty" (parsed values: frequency, runway, squawk only), so the controller says "negative, climb to flight level zero six zero, read back". Deterministic in replay (the transcript is recorded). Same line with "zero four zero" parses to 4000 and passes (R2b).
* The narrowing case (R2, 329 s): after that correction a readback with altitude right and squawk WRONG (7851 for 7551) gets `readback correct`.
* A clearance that climbs the C172 above its filed cruise (R2: no plan, runway 29, "climb to FL060", cruise 4000, no expect clause).
* The clearance ends "contact Ministro Pistarini Ground 121.75 when ready to taxi" although Ground is the station speaking (R2 and R2b): observed, not investigated.
* The taxi route is invented: "taxi via Echo, Sierra, Zulu, hold short of runway one one" for a departure on runway 35 (R2b). Runway one one is also where the pilot's real taxi crossed; no crossing clearance exists (`watch.py:26-32`).
* Misrecognitions in the recorded `stt`: "Venice filed" for "as filed", "Sulu" for "Zulu", "request clearing". They are part of the golden.
* The ATIS letter advances A, B, C during the flight (the panel's ATIS poll, HI-04), even though nobody pressed the button.
* `radio_power` flaps on and off at the end of R2 (COM1 "no electricity" / "working"), not investigated.

**4. Which recording reproduces what**

| | R2 | R2b |
|---|---|---|
| Plan loaded | no | yes (cruise 4000, no SID) |
| Runway in use | 29 (initial 6000) | 35 (initial 4000) |
| Clearance above filed cruise | yes | no |
| Rejected correct readback ("zero sixty") | yes | no |
| Narrowing case | yes | no |
| Silence prompts (case 1) | yes | yes |
| Cases 4, 3, 2, taxi, Tower, takeoff, Departure | no | yes |

**5. Learnings: the flight-level behaviour and the taxiways**

* The initial altitude is `4000 + {0, 1000, 2000, 4000, 5000}` picked by CRC32 of field, SID, runway and callsign (`climb.py:78-94`; `zlib.crc32`, so stable between runs). For `LVSKY` at SAEZ without a SID (computed, field 67 ft, floor 1300): runway 11 gives 9000, 17 gives 8000, 29 gives 6000, 35 gives 4000. Not a lottery: runway decides.
* "Expect flight level" appears only when cruise is above that initial altitude. To get it on any runway, the plan's cruise must be above 9000: FL100. FL080 is NOT enough (runways 11 and 17). With a plan loaded the departure runway was 35 in R2b (the plan's SID runway); without one it followed the ATIS (29). Inferred from two runs and the code, not proven.
* The rejection is a recogniser-and-parser interaction ("zero sixty"), not the "last altitude said" quirk the scenario text expected.
* Taxiways: the first `open facilities` was false and all 2,100 later availability checks too; `layout` for SAEZ returned null (S0 did the same for KBFI and SAEZ). The layout needs a SimConnect library with `SimConnect_RequestFacilityData` (`facilities.py:43`, searched in the MSFS SDK folders); the wrapper's own DLL has none. The airport data in the simulator is not the cause. NOT verified on Windows: whether no library was found or `SimConnect_Open` failed.
* DECISION (user, 2026-12-07): WilcoATC users are not expected to have the MSFS 2024 SDK, so the "no airport layout" case (invented taxi route) is the normal case and we go with it. Scenario H6 therefore covers the ABSENT case; the PRESENT case is not recorded.

**Not as expected (observed, not explained)**

* The readback clock: from the clearance (130.2) the prompts came at +57 s, +44 s and the full repeat at +145 s (scenario text: about 35 s, 40 s later, about 115 s). Candidates are the restart of the clock while the line is busy (plan H5) and long ticks; not investigated. A golden made from this pins today's times.
* The scenario's "within 2 s" check is therefore NOT met and was not asserted.

**Not verified:** the replay on the line the recording was made on (`ef0969b`); the dirty files; the long ticks on that run; the Windows cause of the missing facilities.

**Closed:** the user closed R2 on 2026-12-07. R2 and R2b are both kept as goldens' inputs. Next: R1.
