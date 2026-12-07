# Recording guide (Phase 0.3): how to record the 12 active scenarios on Windows

For the user, with Windows, MSFS 2024 and real SimConnect. The scenarios are in `SCENARIOS.md`
(the recordings are R1 to R6, made of the segments G1 to G4, W3, W5 to W7 and A1: `SCENARIOS.md` section 1a; W1 was removed; G5 is DEFERRED, no suitable airport, user to decide later; W2 and W4 wait for the seed-search script). One recording per R. Each recording becomes a regression golden
after the Phase 0.4 verifier has checked it.

Honesty first. Every command in this file was read against `wilcoatc/replay/cli.py`,
`wilcoatc/replay/engine_hooks.py` and `wilcoatc/cli.py`. The ones marked VERIFIED I also ran on the
Mac against a synthetic recording or the CLI parser. Nothing was run on Windows, with MSFS or with real
SimConnect, and the harness has never done so either (`docs/REPLAY_FORMAT.md:149-179`). Where I could not
verify something it says UNVERIFIED. If a step fails, stop and tell me the exact message instead of working around it.

## 0. Settled decisions (2026-12-05), as they affect recording

* Airports: SAEZ (Ezeiza) and SABE (Aeroparque), flight normally SAEZ -> SABE. Both have GND, TWR and a tunable ATIS (user-confirmed).
  Their nav data (frequencies, SIDs, STARs, ILS) is UNVERIFIED: run `python -m wilcoatc freq SAEZ` and `freq SABE` first. Also confirm the
  controller speaks English, and SAEZ's runway numbers (believed 11/29 and 17/35). Leave `flight.region` on auto.
* Input: MIC (push to talk) in every recording. The recording keeps the recognised text as an `stt`
  item, not the audio (`engine_hooks.py:1884` passes `audio=None`); replay uses the recorded transcript.
* ADS-B off, VATSIM off, LLM off, in every scenario.
* Routes: SimBrief from the panel AFTER start-up (recorded path `load_flight_plan`). A `.pln` and SimBrief `load_on_start` are now replay-safe too (HI-01, HI-15, harness commits after `b340362`), but keep to the panel button unless a scenario says otherwise.
* W2 and W4 use a seed search (section 6a). G5 is deferred.
* Aircraft: every scenario except A1 is the MSFS Cessna 172 (IFR-capable) with `flight.profile: general_aviation` and an explicit `flight.callsign`
  (the registration you will say; `N172SP` in the blocks below is a placeholder until it is confirmed, and W2's is chosen by a hash, section 6). A1 is a medium
  airliner with `flight.profile: airliner`, no SimBrief plan and no filed cruise level. Levels are the controller's (the user flies FL040 or FL045).
  A SimBrief plan for a C172 (G1, W6) and an airliner plan with a STAR (A1) are pre-flight items: the user has a C172 plan (2026-12-06); what it gives (SID, step climb) is still to be seen.

Scenario 0 (setup, `SCENARIOS.md` section 2.5) is done first, step by step with the tech lead. It covers sections 1, 2 and 5 below, and it
fixes the launch mode for all recordings.

## 1. What to record on: the commit

"v2.0.0 plus the harness" is now `brain-migration` at commit `9f6707a` (the last `[HARNESS]` commit; later commits only change docs and configs, which you can check with `git diff --stat 9f6707a HEAD -- wilcoatc tests`). 211 tests pass here (Mac); no legacy file differs from `v2.0.0` (`git diff --stat v2.0.0 9f6707a -- wilcoatc ":!wilcoatc/replay"` prints nothing). Earlier recording commits are OUT OF DATE, including `2c38c59`, `1b3b123`, `92cc1e4` and `746c88c`: they lack, in turn, the replay fixes from the first real recording (HI-37), the panel fix (HI-38: the in-game panel froze during a long tick), the tick id and millisecond offset on every item (HI-39), the evidence of when the simulator's replies arrive (HI-40), the commit in the recording and the replay (HI-42) and the clear failure for a missing recording folder (HI-43). The tag `v2.0.0` alone has NO harness.

```
git fetch --all --tags
git checkout 9f6707a
git status                 # must say: HEAD detached at 9f6707a, nothing to commit
git diff --stat v2.0.0 HEAD -- wilcoatc ":!wilcoatc/replay"      # must print nothing
```

New in the launch command since the first recordings: name the output `.wreplay.gz` (gzip, about 16 times smaller, still readable if the recorder is killed); stop with `/quit` or Ctrl+C, or from another terminal with `python -m wilcoatc.replay stop <file>`; `validate` must print `closed by: <how>` (a footer without it was not written by the recorder).

If the harness changes again, this commit is updated here first (tech lead), and earlier recordings are re-evaluated.

## 2. One-time setup

1. Python 3.13 (what the harness tests ran on, `docs/OLD_TO_NEW_API_MAP.md:104-108`). A venv:
   `py -3.13 -m venv .venv` then `.venv\Scripts\activate`. UNVERIFIED on Windows.
2. `python -m pip install -r requirements.txt` (it pulls `SimConnect>=0.4.26` on Windows, `requirements.txt`).
   UNVERIFIED on Windows. The engine also needs numpy, scipy, PyYAML, ruamel.yaml, requests, rich.
3. `python -m wilcoatc setup` once, if you have not (downloads the nav data, voices and the recogniser; builds
   `nav.sqlite`; `cli.py:58-124`, `cmd_setup`). Then `python -m wilcoatc doctor` (`cli.py:127`) should report every
   component present.
4. Where the data lives. From a checkout the data root is the repo folder when it is writable, else
   `%LOCALAPPDATA%\WilcoATC` (`wilcoatc/paths.py:85-104,153-154`). Set `WILCOATC_DATA` to pin it elsewhere
   (a dedicated folder is cleaner). The files that matter, relative to the data root:
   * `config.yaml` (your normal config; scenarios use their own files, section 4)
   * `data\navdata\nav.sqlite` (the navigation database; VERIFIED path from the engine's own error message
     `Nav database missing at <root>\data\navdata\nav.sqlite`)
   * `airports\<ICAO>.json` (the simulator's runway cache, `engine.py:3769-3774`)
   * `logs\` (the program's own logs; keep them too)
5. MSFS 2024 running, SimConnect available. Do NOT start GSX unless a scenario says so. Close other add-ons that
   inject traffic (FSLTL, AIG) unless the scenario asks for the simulator's own AI.
   No FSLTL fleet and no custom AI livery packs for ANY recording: replay cannot reproduce them (user decision 2026-12-06, the gap is accepted; replay prints a warning when the recorded FSLTL answer is non-empty).

## 3. The ritual for EVERY recording

Do these in order. The reasons are in the right column.

| # | Step | Why |
|---|------|-----|
| 1 | Run `python -m wilcoatc freq SAEZ` (and `freq SABE` for arrivals) (`cli.py:1807-1823`). It must list the positions the scenario needs. Confirm the controller speaks English. | A scenario on an airport without the data records nothing useful. The data at these fields is UNVERIFIED |
| 2 | The runway cache no longer needs deleting: `Engine.start` is now a recorded unit and what the cache returns is recorded (HI-05). Instead check that you have no override files in the data root: `data\navdata\icao_callsigns.json`, `data\navdata\taxiway_words.csv`, anything under `checklists\`. The recording header lists any that exist (`user_files`) and replay warns about them; with none, nothing is lost. | These files override the ones that ship with the program and their content is not recorded (HI-10). |
| 3 | Only for W2: do a short warm-up run (not recorded) at SAEZ with the simulator connected, so the simulator's frequencies are imported into `nav.sqlite` (`sim.frequencies_from_sim` default true, `config.py:1236`), then run `freq SAEZ` again and compute the callsign (section 6). | The first-call-missed rule hashes the station's frequency as the engine sees it |
| 4 | Copy `nav.sqlite` to `recordings\<ID>\nav.sqlite` BEFORE starting. This is the pristine copy. | The session may rewrite it (`navdata/localdata.py` `replace_airport`, `docs/REPLAY_FORMAT.md:109-111`). The recording header stores the sha256 of the file at start-up (`engine_hooks.py:1322`); replay needs the same bytes. |
| 5 | Copy the scenario's config to `recordings\<ID>\<ID>.yaml` (section 4) and edit the airport/callsign only. Change nothing in the panel's Settings during the run (loading the flight plan is fine). | Config changes after start-up are NOT recorded (`web/server.py:1181-1196`, `cli.py:1666-1678`); the header snapshot is all replay has |
| 6 | S0b: leave `PYTHONHASHSEED` unset; the launcher pins `PYTHONHASHSEED=0` itself by running a child process on Windows (`replay/cli.py:75`, `_reexec_if_needed`, HI-25), and S0b is the first test of that on Windows. The header must say `hash_unpinned: false` (`docs/REPLAY_FORMAT.md:173-174`). Every other scenario: until S0b has shown the launcher works, set it first (PowerShell `$env:PYTHONHASHSEED = "0"`; cmd `set PYTHONHASHSEED=0`), which skips the child process. | Pins set ordering. If the launcher misbehaves in S0b, set the variable and record again; it is logged as a harness issue. |
| 7 | Launch with the command in section 5. | |
| 8 | Fly and talk as the scenario says. Speak with push to talk (section 5.1). Keep a note of the time (UTC), anything that went wrong, and the weather. Do not click the panel's ATIS or briefing buttons (HI-04). | |
| 9 | Stop cleanly: console `/quit`; panel modes: Ctrl+C in the terminal. Wait for `recorded -> <file>` on stderr. If nobody can reach the keyboard: `python -m wilcoatc.replay stop <file>` from another terminal (it creates `<file>.stop`; the recorder closes the file), or close the console window (Windows: UNVERIFIED). `validate` prints `closed by: <how>`; a footer without it was not written by the recorder and is not a clean stop. | A clean stop writes the footer; a killed process leaves a truncated file (`validate` exits 2; `finalize` can close it into a new file, marked `closed_by: finalize`) |
| 10 | Validate (section 7). Keep the terminal output as `recordings\<ID>\console.txt`. | |

Do not commit recordings. Put them under `recordings\<ID>\` outside the repo or in an untracked folder.

## 4. Config files

All scenarios start from the same base. Save it as `recordings\<ID>\<ID>.yaml` and add the block for the scenario.
VERIFIED: I merged the base with the G1, G2, G3, W2 and W4 blocks, loaded the result with `Config.load` and read the values back (keys exist and
merge over defaults; the other blocks use the same keys). The A1 block and the C172 G1/G2 blocks were loaded again with `Config.load` after they were rewritten
(profile, callsign, `cruise_altitude_ft` 0 when absent, the immersion switches and `gsx.enabled` read back as written); the C172 blocks of the other scenarios use the same keys. `Config.load` also reads a `config.local.yaml` beside the file if one exists
(`config.py:1781-1788`): make sure there is none next to your scenario files.

Base (every scenario):

```yaml
commit: 9f6707a               # the commit this is recorded on; the recorder copies it into the header and warns if the checkout differs (HI-42). The program ignores the key.
ai: {provider: none}               # no LLM: rules only, fewer variables
network: {provider: none}          # no VATSIM
weather: {online: false, prefer_sim: true}   # the simulator's weather drives
traffic:
  enabled: false
  live: {enabled: false}           # ADS-B off in every scenario (cannot be replayed)
gsx: {enabled: false}
simbrief: {load_on_start: false}   # never load SimBrief on start (it would hit the network on replay); load the plan from the panel AFTER start-up
# flight.region: leave it out (auto). Argentina is ICAO; do not pin a region.
immersion: {enabled: false}
sim: {enabled: true}
ptt: {mode: keyboard, key: space}   # push to talk on SPACE (user: in daily use, no clash with MSFS)
```

Per scenario (add to the base; `<...>` you fill in):

```yaml
# S0 and its S0b rehearsal: the whole file is `docs/scenarios/configs/S0.yaml`: the user's regular config with four edits (below). It keeps GSX, online weather and immersion on, as the user runs them.
# The four edits (SAEZ, C172; traffic stays on; load the plan from the panel after start-up; no FSLTL fleet or livery packs):
# traffic: {seed: 12345}      # was 0 (random each run)
# flight: {callsign: LV-SKY, ifr: true, profile: general_aviation}      # were LVSKY, false, airliner

# G1 = R2 (C172; set up SimBrief from the panel button after the recorder starts; no first officer, no cabin crew, no pushback; no ATIS, no Delivery at SAEZ)
immersion: {enabled: false}
gsx: {enabled: false}
flight: {callsign: LVSKY, ifr: true, profile: general_aviation}      # the cruise level comes from the plan

# G2 (C172, SABE, or SAEZ; start in the air about 25 nm out, FL060)
flight: {callsign: N172SP, destination: SABE, ifr: true, profile: general_aviation, cruise_altitude_ft: 6000}

# G3, G4 at SAEZ (departure: leave blank for G4, the airborne start finds its own field)
flight: {callsign: N172SP, aircraft_type: C172, departure: SAEZ, ifr: false, profile: general_aviation}

# G5: DEFERRED, no suitable airport; user to decide later
flight: {callsign: <GA callsign>, aircraft_type: C172, departure: <AFIS ICAO>, ifr: false, profile: general_aviation}

# W2 at SAEZ (callsign from section 6; seed from the seed search, section 6a; any integer for the base flight)
traffic:
  enabled: true
  density: 3.0
  seed: 20261203
  in_simulator: true
  from_simulator: true
  live: {enabled: false}
  debug: {status: true}
immersion: {enabled: false, controller: {congestion: true}}
flight: {callsign: <callsign from the helper>, ifr: true, profile: general_aviation}      # C172

# W6 (C172; destination and cruise level come from the SimBrief plan for a C172, an open pre-flight item; W3 is inside A1)
flight: {callsign: N172SP, ifr: true, profile: general_aviation}

# W4 at SABE (or SAEZ), invented traffic, seed from the seed search (section 6a)
traffic: {enabled: true, in_simulator: true, density: 3.0, seed: 20261204, live: {enabled: false}}
flight: {callsign: N172SP, destination: SABE, ifr: true, profile: general_aviation}      # C172, start about 11 nm out

# W5 at SAEZ
flight: {callsign: N172SP, aircraft_type: C172, departure: SAEZ, ifr: false, profile: general_aviation}

# W7 at SABE (C172, start about 12 nm out)
flight: {callsign: N172SP, destination: SABE, ifr: true, profile: general_aviation}

# A1 + W3 = R6, SAEZ -> a field 90+ nm away (medium airliner, live guided flight with the tech lead; the airliner SimBrief plan is loaded from the panel after start-up; no cruise_altitude_ft in the file, the plan sets it)
immersion: {enabled: true, copilot: true, cabin: true, confirmations: true, interphone: true, radio_readbacks: false}
gsx: {enabled: true}               # decided before the flight (SCENARIOS.md A1): the engine calls the pushback; UNVERIFIED in MSFS 2024
flight: {callsign: ARG123, ifr: true, profile: airliner}      # departure, destination and level come from the plan
```

Notes: the aircraft type follows the simulator, not the file (`engine.py:1635-1654`); the callsign in the file wins
over the simulator's (`engine.py:1627-1633`). `traffic.seed` (config `traffic.seed`, an integer, `config.py:1140`) makes the invented traffic's choices repeatable but not its timing relative
to your calls; that is why W2 and W4 use the seed search (section 6a).

## 5. The launch commands

All of them have the same shape (VERIFIED for the argument parsing, up to the point where the engine needs the nav
database: `record -o F -- --version` printed `WilcoATC 2.0.0`; `record -o F -- console --no-sim --callsign DAL123`
reached the engine, failed on the missing `nav.sqlite` and said `nothing recorded`, as designed):

```
python -m wilcoatc.replay record -o recordings\G3\G3.wreplay.gz -- --config recordings\G3\G3.yaml console
```

VERIFIED on the Mac at `1b3b123`: `record -o F.wreplay.gz -- --version` prints `WilcoATC 2.0.0`, and `gui --help` after `--config` parses. The Scenario 0 rehearsal (S0b) uses `gui` (the panel opens a browser; `--no-browser` is only for a machine with no browser):

```
python -m wilcoatc.replay record -o recordings\S0\S0b.wreplay.gz -- --config recordings\S0\S0.yaml gui
```

Launch it from your own terminal. Stop with ONE Ctrl+C and wait for `recorded -> <file>`.

* `--config <file>` is a top-level option and MUST come before the sub-command (`cli.py:1724`).
* Sub-commands after the `--` (`cli.py:1731-1779`): `console` (alias `run`; terminal, type your calls),
  `gui --no-browser` (serves the panel on http://127.0.0.1:8787, the default host and port; open it in a browser),
  `app` (own window, the default when nothing is given).
* Which mode for which scenario:
  * `console` (fallback only: Scenario 0 decided `gui` for every recording): G2, G3, G4, W2, W4, W5, W7, and A1 (no SimBrief; the ATIS is `/atis`; whether the panel shows the crew lines is not needed, the recording has them as `ui` items). all of them (A1 included, with the tech lead beside the user) are spoken with push to talk
    (console mode calls `engine.start` (`cli.py:1466`), which starts push to talk from `config.ptt.mode` (`engine.py:1185,1206`), so it should take it; not run on Windows, so UNVERIFIED there. Set `ptt.mode` and the key or joystick button in each config. If it does not work, use `gui --no-browser` and the panel's microphone for them
    and tell me). Tune COM1 in the
    aircraft, not with `/tune` (the simulator owns COM1, `cli.py:1525-1537`). `/atis` plays the ATIS (`cli.py:1539-1545`).
    `/where` shows phase and the owed readback, handy for checking (`cli.py:1556-1557`).
  * `gui --no-browser`: G1, W6, A1 (they need the panel's SimBrief button to load the plan, `web/server.py:987-996`; the typed text box
    is `POST /api/say`, `web/server.py:911-919`). I did not exercise `gui` or `app` under the recorder.
* The panel's SimBrief button calls `Engine.load_flight_plan` (now a recorded entry point; the fetch's answer, the plan or the error, is a
  recorded `feed simbrief/fetch`), so replay does not need the network (`engine.py:882-895`). A `.pln` route is replay-safe since HI-01
  (`SimFixes` answers are recorded as `feed simfixes/resolve`). Keep `simbrief.load_on_start: false` in the base config anyway.
* Changes made while recording (Settings, `/flight`, `/state`, the panel's flight form, the traffic debug buttons, the GSX vehicles toggle,
  "spawn on runway"; `engine.py:2178,2200,2213-2232`) are not recorded, so replay cannot reproduce their effect.

### 5.1 How to give a call

Default: push to talk (MIC), in every recording. Speak naturally, one transmission per press, the callsign you configured, the
controller's name first. The phrases in `SCENARIOS.md` section 2.1 are what the parser understands, not a script: the verifier checks the
parsed intent, not the exact words. Each call produces an `stt` item (the recognised text; no audio is stored, `engine_hooks.py:1884`), and
replay uses that transcript. Anything the controller says that you did not expect is welcome: it is the reason MIC is the default. If the
recogniser mishears a call, leave it in the recording and note it; do not retype it.

No recording is typed now (W1 was removed). For W2 and for W7 (inside R3) know the call by
heart and keep the push-to-talk key ready.

## 6a. W2 and W4: seed search (replaces "attempt up to N times")

1. Record a normal base flight at the field (W2: SAEZ departure; W4: SABE arrival) with invented traffic on and a fixed `traffic.seed`
   (config `traffic.seed`, an integer, `config.py:1140`). Fly it the way the scenario says but without trying to time anything.
2. TODO for the tech lead, NOT written: a script, as its own tool outside `wilcoatc/replay`, replays the base recording with many different
   `traffic.seed` values and scans the outbound stream for the wanted condition. W2: a `congestion` decision row, or "stand by" after a pilot
   call. W4: a traffic-ahead or landing-withheld answer. A seed whose replay raises Divergence is skipped. It prints, per good seed, the
   time window (seconds since start) in which your call would overlap the other traffic's exchange.
3. Fly the real scenario with the seed found (any integer) and time the call to that window.

Open risk: how often replay diverges when `traffic.seed` is changed is untested. If almost every seed diverges, the method does not work and
W2/W4 fall back to attempts. Until the script exists, W2 and W4 are the last two to record (section 8).

## 6. W2 only: choosing the callsign so the first-call case is deterministic

The engine decides whether the first call of a flight to a station goes unanswered during somebody else's exchange from
`sha256("<callsign>|<ident>:<POS>:<mhz 3 decimals>")`; the first byte divided by 255 below 0.12 means missed
(`engine.py:4341-4355`). The same flight and station always give the same answer, so you can choose a callsign.
VERIFIED: on the fixture `DAL127` at `KTST:GND:121.900` is missed (0.004) and `DAL123` is not (0.314), and the engine run agreed
(`session.first_call_missed == "KTST:GND:121.900"` for DAL127; no reply to its first call).

```python
# first_call_check.py : python first_call_check.py SAEZ:GND:<mhz> SAEZ:TWR:<mhz>   (keys from `freq SAEZ`; the frequencies here are placeholders)
# The hash is of the callsign AS WRITTEN (upper case, hyphen kept: `every_language("LV-ABC", ...)` gives written 'LV-ABC'). W2's C172 therefore uses a made-up
# registration printed here, not the real one, and the user says that one on the radio. Twenty candidates are printed: take any of them. (Run on the Mac with placeholder keys: it printed registrations.)
import hashlib, sys
def missed(callsign, key):
    v = hashlib.sha256(f"{callsign}|{key}".encode()).digest()[0] / 255.0
    return v < 0.12, round(v, 3)
import itertools, string
keys, shown = sys.argv[1:], 0
for letters in itertools.product(string.ascii_uppercase, repeat=3):
    cs = "LV-" + "".join(letters)      # a made-up Argentine-style registration; the C172's callsign as written
    r = [missed(cs, k) for k in keys]
    if r[0][0] and not any(x[0] for x in r[1:]):
        print(cs, r)          # first station missed, the others answered
        shown += 1
        if shown == 20:
            break
```

Keys come from the `freq SAEZ` table AFTER the simulator's frequencies were imported (step 3 of the ritual): ident, position
(`GND`, `TWR`), megahertz with three decimals (`session.py:624-628`).

## 7. After each recording

```
python -m wilcoatc.replay validate recordings\G3\G3.wreplay      # VERIFIED: "ok: N items, complete", exit 0; truncated gives exit 2
python -m wilcoatc.replay inspect  recordings\G3\G3.wreplay      # VERIFIED: counts per (direction, kind)
```

Check for yourself that the recording contains no panel traffic button, no `.pln` and no SimBrief on start (none of them is recorded; their
absence is a matter of how you flew). Expect plenty of `in feed` items (the synthetic 2-minute run has 3,231 of 3,548), `in state`, `in unit_begin` (`tick`, `handle_text`,
entry points and `worker:...`), `out tx`, `out radio_log`, `out ui`, and, with a real simulator, `raw_out`/`raw_in` evidence items.
There must be at least one `in stt` per call you spoke, and the `stt` text must say what the
scenario's intent says (the verifier compares it with the `pilot` row's `intent`; the exact words do not matter). File size: the synthetic run is 0.55 MB for 87 units; a real 12-minute
session will be tens of MB (UNVERIFIED).

Optional but useful if you can run Python 3.13 with the deps on the same machine: prove the recording replays.

```
python -m wilcoatc.replay replay recordings\G3\G3.wreplay --navdb recordings\G3\nav.sqlite -o recordings\G3\run1.golden
python -m wilcoatc.replay replay recordings\G3\G3.wreplay --navdb recordings\G3\nav.sqlite -o recordings\G3\run2.golden
python -m wilcoatc.replay diff recordings\G3\run1.golden recordings\G3\run2.golden       # must say: identical
```

VERIFIED on the synthetic recording (59 outbound items, `identical`). On Windows the replay command's re-exec (`replay/cli.py:75`, `_reexec_if_needed`; on Windows it now runs a child process, HI-25) is skipped
when `PYTHONHASHSEED=0` is already set, so set it first. If `replay` raises `Divergence` or the two runs differ, do not re-record yet: send
me the message and the `.wreplay` (it is the information I need to see where the harness and the real SimConnect differ).

A readable timeline of any recording (VERIFIED on the synthetic one; read-only). Save as `timeline.py`:

```python
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
head, items = rows[0], [r for r in rows[1:] if r.get("type") not in ("header", "footer")]
print("header:", {k: head.get(k) for k in ("version", "source_kind", "sim_attached", "hash_unpinned", "seed")},
      "navdb sha256:", (head.get("navdb") or {}).get("sha256", "")[:12])
for r in items:
    if r["dir"] != "out":
        continue
    t = f"{r['t']:8.1f}"
    if r["kind"] == "tx":
        st = r["station"]; print(t, "TX ", f"{st['ident']}:{st['position']}", r["text"][:110])
    elif r["kind"] == "radio_log":
        f, rk = r.get("fields", {}), r["rk"]
        if rk == "pilot":
            print(t, "YOU", f.get("intent"), f.get("phase"), "|", f.get("text", "")[:80])
        elif rk == "decision":
            print(t, "DEC", f.get("what"), {k: v for k, v in f.items() if k != "what"})
        elif rk == "atc" and f.get("unprompted"):
            print(t, "ATC*", f.get("why"), f.get("instruction"))
    elif r["kind"] == "ui" and r.get("ev") == "crew":      # A1 (and G1): first officer and cabin lines; fields ev, text, speaker (docs/REPLAY_FORMAT.md:51)
        print(t, "CREW", r.get("speaker"), "|", r.get("text", "")[:80])
```

`python timeline.py recordings\G3\G3.wreplay > recordings\G3\timeline.txt`. Read it against the scenario's "Verify" list in
`SCENARIOS.md` before you send it to me. In it: `YOU` rows show the intent the parser found and the phase the session was in; `DEC` rows are the
controller's logged decisions (what the verifier checks); `ATC*` rows are things the controller said without being asked (the watches and
handoffs); `TX` rows are everything that was spoken; `CREW` rows are the first officer's and the cabin's lines (the `ui` items with `ev == "crew"`; the `CREW` branch was added
for A1 and G1 and was not run against a real recording, only the field names were read).

### 7.1 A1 only: the crew and the announcement library

A1 is the first recording with the crew on for a whole flight; the crew now runs under the harness on the synthetic flight (HI-21 to HI-24 in `docs/HARNESS_ISSUES.md`: the synthesiser's audio length and the announcement library's answers are recorded) but never with a real voice, `CabinPlayer` or GSX. Besides the checks above:

1. Before the flight and again right after it, run the listing script in `SCENARIOS.md` (A1, Preconditions) on the announcements folder (`<data root>\announcements`) and on the
   `immersion.recordings_dir` folder if one is set. Keep the outputs as `recordings\A1\announcements.txt` (before) and `announcements_after.txt`; they must be identical. Do not add, remove or
   rename a file in those folders between the flight and the end of the replays.
2. Replay twice (the commands above) with the library unchanged, then compare the crew lines of the two runs and of the recording. With the timeline script, the `CREW` rows of each:
   `python timeline.py recordings\A1\A1.wreplay | findstr CREW > crew_live.txt`, the same for `run1.golden` and `run2.golden` if they are JSON lines in the same layout (UNVERIFIED: the
   golden files' layout was not read for this, check it, or use `replay ... -o` output and `diff`). Any difference is a harness finding (HI-21 to HI-24), to send to the tech lead,
   not a scenario failure and not a reason to re-fly.
3. Send `announcements.txt` and `announcements_after.txt` with the rest.

## 8. Order, time and what to send me

Order: Scenario 0 first (its smoke recording is the first test of the harness on real SimConnect), then the recordings in the order R2 (G1), R1 (G3 and G4), R3 (W7 and G2), R4 (W5), R5 (W6), then R6 (A1 and W3), and W2 and W4 last because they wait for the seed-search script (G5 deferred). R6 comes after R5 and before W2 and W4: it needs the tech lead present for the whole
flight (about 60 to 70 minutes), a decided set of MSFS options (SCENARIOS.md, A1), and it is the test of the crew under the harness, so a failure there should not be found after W2 and W4 are done. The user picks the next one at each stop; this is only
the default. (The earlier suggestion to record G3 first is dropped: Scenario 0 now carries that reason.)
About 3.3 hours of flying (199 minutes, of which A1 is about 38, estimates) plus set-up. W2 and W4 need the seed search (section 6a) and wait for the script; I would rather get
one clean recording than three half ones, and I will say what is missing (the verifier's checks are in `SCENARIOS.md`).

Send, per scenario: the `.wreplay`, `<ID>.yaml`, the pristine `nav.sqlite` (or its sha256 plus the file if I do not have it), `timeline.txt`,
`console.txt` and your notes (airport, runway, aircraft, UTC time, weather you set, anything odd).

## 9. Known risks, in one place

1. The harness has never run against real SimConnect, on Windows, or with a real recogniser/player (`docs/REPLAY_FORMAT.md:149-179`). The
   first recording (Scenario 0's smoke recording) is the test of that; expect to hear from me before you do the rest.
2. Raw DLL payloads and the live ADS-B thread are evidence only or not recorded at all; callbacks into the engine were assessed (HI-06) and only touch recorded boundary objects.
3. Recordings with invented traffic (W2, W4) may not replay identically; the replay-twice check tells. The seed search adds an untested risk:
   how often replay diverges with a changed `traffic.seed`.
4. Anything not in a recorded entry point is lost on replay: config edits, panel buttons for traffic (HI-03, HI-04). Work done by the panel,
   push-to-talk or SimConnect threads outside any unit is recorded flagged `amb` and not replayed (`inspect` lists it as ambient).
5. The "land after" branch (ICAO/UK/DE, daylight only) and SVFR "night" read the REAL clock, not MSFS time (`controller.py:2625-2626`,
   `svfr.py:93-100`; AFIS hours `afis.py:284-297` only matter for the deferred G5). Note the UTC time and whether it is day at Buenos Aires.
6. Pressing PTT while a typed line is processing is fine (the harness serialises units), but do not run two copies of the program.
7. Not verified: anything about SAEZ and SABE (nav data, English controllers, SAEZ runway numbers), and the `stt` (MIC) path on Windows.
   The ICAO/FAA wording differences were not analysed: expectations record structure, not words.
8. C172 scenarios: the arrival code skips its unprompted first descent below 100 kt ground speed (`arrival.py:362-363,487-488`), so fly 100 kt or more; the speed
   restrictions it gives (210 kt, then 160 kt) are fixed numbers whatever the aeroplane (`arrival.py:136-137`); a SimBrief plan for a C172 is not confirmed to exist.
   Whether the recogniser hears an Argentine registration is not verified.
9. A1: the crew has run under the harness only on the synthetic flight; the synthesiser's audio length and the announcement library are now recorded answers (HI-21 to HI-24), but the real voice, `CabinPlayer` and GSX cues are unverified; a crew
   difference between a replay and its recording is a harness finding, not a scenario failure. Every MSFS statement about the airliner, its pushback, its assistance
   options and its shut-down is UNVERIFIED until the flight is prepared with the tech lead. The only MSFS fact given by the user is Ctrl+E (automatic engine start).
