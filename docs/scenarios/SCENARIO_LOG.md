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
