# Scenario suite: changes and discoveries

## Changes
- SAEZ and SABE for everything; Argentina is ICAO; mic input by default.
- Every flown scenario uses a Cessna 172; one airliner scenario (A1) covers airliner-only paths.
- Scenario 0 added: guided setup that decides launch mode and file transfer (closed 2026-12-06).
- G5 (AFIS) deferred: no suitable airport.
- W2 and W4 depend on a seed-search script (not built).
- Daylight is a precondition where needed: real clock, not sim time.

## Discoveries
- The plan's dead-field list is wrong: `contacted`, `ifr_setting`, `log`, `last_clearance` are read.
- `.pln` routes use unrecorded `SimFixes`; scenarios use SimBrief.
- Crew never ran under the harness; speech synthesis and the announcement library may differ on replay.
- Arrival code assumes jet speeds (210/160 kt), which a C172 may not fly.
- The default cruise level (FL330) is spoken only in the IFR clearance.

## Where things are
- Harness gaps: `docs/HARNESS_ISSUES.md`. Open items and decisions: `docs/MIGRATION_LOG.md`.

## Still open
- `freq SAEZ` / `freq SABE` output, SimBrief C172 profile, which airliner, transfer route.

## Final list (user decision 2026-12-06)
- 6 recordings, one flight each (one takeoff, one landing): R1 G3+G4 (VFR at SAEZ), R2 G1 with the old W1 readback cases (IFR departure, no first officer), R3 G2 + W7's go-around (SABE arrival, hand flown, no early ILS request: user decision 2026-12-08), R4 W5, R5 W6, R6 A1+W3 (airliner with the route arrival, SAEZ to a field 90+ nm away). W2 and W4 wait for the seed-search script. W1 removed, G5 deferred.
- Given up: the taxi-layout "absent" case (W1) and the airliner default cruise level (A1 now files a plan).
- Still open: the A1 destination, whether the nav data has a centre for W6 (centre check, `SCENARIOS.md` section 2.5 step 3b).
