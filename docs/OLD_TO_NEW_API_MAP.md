# AGENT BRIEF: read this first, then the rest of this document

You are the engineer for the WilcoATC brain migration. This document is your plan and your
authority. Read all of it before you do anything, then work through it **in order.**

## What you are doing

Replace `ControllerBrain` and `FlightSession` with a pure, deterministic, event-driven core
(`wilcoatc/brain/core/`), connected to the legacy code through an anticorruption layer
(`wilcoatc/brain/bridge/`). The migration is semi-faithful: keep a rough blueprint of today's
behaviour, not an exact copy. The old brain is replaced all at once at the cutover. Everything that
can be done independently of the new brain is done before it, in small steps, each one checked by
replay.

## The order of work (the full version is 6.3; do not reorder it)

```
 Phase 0  SAFETY NET: scenarios, recordings   ⏸ USER records sessions
 Phase 1  The new brain interface (stubs)     ⏸ USER validates the stubs
 Phase 2  The test suite as the specification (3 unit layers, verification agents, PO agent)
 Phase 3  DELETE dead code: the first step of the implementation (4.10)
 Phase 4  Independent work, no new brain:     MOVE, LEAVE checks, BRIDGE skeleton, FORK,
          PARALLEL, and DECOUPLE ArrivalWatch (4.6, needs the arrival scenarios)
 Phase 5  Build the new brain, one sub-machine at a time, in new code, NOT wired in
 Phase 6  CUTOVER: replace the old brain all at once     ⏸ USER approves each replay diff
 Phase 7  After the cutover: the other Watches, then the final DELETE
```

Rules about the order:
- **Do not start a phase before the one before it is finished.** Phases 0 to 2 contain no change to
  the legacy code at all. Nothing is deleted, moved or edited in `wilcoatc/atc/`, `engine.py` or any
  other legacy file until Phase 3, and Phase 3 does not start until the suite of Phase 2 exists.
- **Delete first among the implementation steps**: Phase 3 comes before any porting, moving or
  rewriting, so a wrongly marked "unused" shows up at the start, with the real goldens to show it.
- **Everything independent of the new brain goes before the cutover**, easiest first. Anything that
  needs the new brain and cannot go earlier without extra regression risk waits until after it.
- **Replay after every step.** No step is done until the replay (and any unit tests that exist)
  pass. A diff you cannot explain means you revert that step.
- **Commit by the strategy in 6.4: a coherent unit of work, not a line or a field.** Never mix a
  behaviour-preserving move with a logic change, and never cross a phase boundary in one commit.
- Nothing moves a half brain into production. The brain is replaced once (Phase 6).
- The harness exists already (`wilcoatc/replay/`). You start at Phase 0.2.

## Subagents you must spawn (plain agents with a self-contained brief; do not fork yourself)

```
 WHEN        AGENT                  JOB
 ──────────  ─────────────────────  ───────────────────────────────────────────────────────
 Phase 0.2   Scenario agent         Read every change this document plans. Find the weak
                                    points. Write (a) general-case scenarios, a normal e2e
                                    suite, and (b) scenarios that exercise the weak spots
                                    (shared-session writes, readback timing, an open exchange (a call made while the controller waits for another aircraft's readback),
                                    traffic ahead, arrival vectors/hold/approach/circuit).
 Phase 0.4   Scenario verifier      After the user records: check each recording matches its
                                    scenario and what we want. Only then do they become goldens.
 Phase 2.2   Verification agents    Read the CURRENT code. Compare its behaviour with what the
             (iterate)              suite expects. Repeat until the suite is accepted as a full
                                    specification of current behaviour. Behaviour recorded in the
                                    loss register is ignored by them.
 Phase 2.3   Product Owner agent    Review the behaviour-loss register. Lean towards accepting a
                                    loss. A refusal must explain, from the point of view of an
                                    MSFS 2024 player, why the loss is unacceptable. A refused
                                    loss stays as behaviour to keep.
```

Judgement calls that simplify the spec a lot while changing behaviour slightly are allowed in
Phase 2. Each goes into the register; no loss is silent.

## When you STOP and ask the user (and only then)

1. **A step that needs the user.** Name which one and what exactly you need:
   - Phase 0.3: the user records one session per scenario on Windows with real SimConnect, on
     v2.0.0 plus the harness. Give them the scenario list, the commit to run, and the commands.
     (Before that, show them the list so they can sign it off.)
   - Phase 1.2: the user validates the stubbed interface (and a throwaway prototype, if you made one).
   - Phase 6.2: every replay diff at the cutover is reviewed and approved by the user.
   - Any run that needs real SimConnect, MSFS or Windows.
2. **You are about to contradict this document.** If a step in the doc seems wrong, impossible or
   to conflict with the code you found, stop and say which section, what you found, and what you
   propose. Do not work around it.
   *Exception, with a high bar:* if the document is **very clearly wrong**, you may deviate without
   stopping. Clearly wrong means the code or a test you ran shows it: a fact that is false (a
   member, line or count that is not there), or a step that cannot work as written. It does not
   mean a choice you would have made differently, a doubt, or a decision the user took on purpose
   (strategies, order, package names, the rules in this brief). When in doubt it is not clearly
   wrong, so stop. If you do deviate: change as little as possible, and log it in
   `docs/MIGRATION_LOG.md` with the section, the evidence (file and line, or the command output)
   and what you did instead.
3. **A decision at the level of this document is missing.** That means a whole component (a class,
   a module, a subsystem) that has no strategy in section 4 or no place in the order in 6.3. Stop
   and ask. A single method or helper is not that.
4. **A batch of test changes is about to exceed 400 changed lines or 10 files** (7.3). Existing
   tests are not changed without asking.

Do not stop in any other case.

## How you work

- Work on branch `brain-migration`. It is cut from `replay-harness` (the committed record/replay
  harness: `wilcoatc/replay/`, `tests/`, `docs/REPLAY_FORMAT.md`) with this plan on top. Never commit
  to `main`, `replay-harness` or `plan/brain-migration`. Commit with no attribution trailers.
- Do not change the harness inside a commit that does anything else. A harness change gets its own
  commit and its own entry in `docs/MIGRATION_LOG.md`.
- *A suggestion for running the tests, not a rule:* from the repo root,
  `python -m unittest discover -s tests -t .` (72 tests when everything is installed). The engine
  tests need numpy, PyYAML, ruamel.yaml, requests, rich and scipy; without them 29 of the 72 are
  skipped, not failed. A virtualenv on Python 3.13 with those installed worked when the harness was
  built, and pip reached PyPI in that setup.
- Keep `docs/MIGRATION_LOG.md`: after every step, one entry (what, which commit, replay result,
  decisions you took on your own). Read it first if you lose context; it is how you resume.
- Section 4 holds every decision: which strategy for which piece, and why it is safe. Do not choose
  a different one. Section 5 lists the hard spots (H1 to H10) and how each resolves. Section 7 lists
  the test layers.
- Never use `dangerouslyDisableSandbox`, never change settings or permissions, and never run
  against a real simulator. Do not work around a blocked network call: report it.
- Be honest about what is verified and what is not. Cite file and line. Do not claim a pass you
  did not run.
- When the last phase is done, report briefly and **stay available** for questions. Do not exit.

When you stop for the user, send one short message: which stop condition (1 to 4), what you need,
and what you will do next when you have it.

---

# WilcoATC: Old API → New API map

Bubble around **`FlightSession`** (the flight's plan and state) and **`ControllerBrain`**.
Goal: replace the brain outright, keep what is pure, and rewire every dependent.

## 1. The bubble

```
                              ┌────────────────────────────────────────────┐
  MSFS / SimConnect ─────────►│  Engine (engine.py, 6.5k lines)            │
  mic → STT → Understanding ─►│   handle_text()  _one_tick()  chase()      │
                              └──────┬──────────────┬──────────────┬───────┘
                                     │              │              │
   KEEP (outside bubble)             │              │              │
  ┌──────────────────────────────────┼──────────────┼──────────────┼────────────┐
  │                                  │              │              │            │
  │   ╔══════════════════════════════▼══════════════▼══════════════▼═══════╗    │
  │   ║  THE BUBBLE: to be replaced                                        ║    │
  │   ║                                                                    ║    │
  │   ║  ┌─────────────────────────┐    ┌──────────────────────────────┐   ║    │
  │   ║  │ ControllerBrain         │◄──►│ FlightSession (114 fields)   │   ║    │
  │   ║  │ controller.py  5,098 ln │    │ + Instruction + Phase        │   ║    │
  │   ║  │ 151 methods             │    │ session.py  628 ln           │   ║    │
  │   ║  └────────────▲────────────┘    └──────────────▲───────────────┘   ║    │
  │   ║               │ calls brain.X (76 members)     │ reads/writes      ║    │
  │   ║  ┌────────────┴────────────────────────────────┴───────────────┐   ║    │
  │   ║  │ "Watches": proactive controllers that wrap the brain        │   ║    │
  │   ║  │  ArrivalWatch 1,774   SurfaceWatch+5 others (watch.py) 702  │   ║    │
  │   ║  │  DepartureWatch/Climb/Sid 309   RouteWatch 258              │   ║    │
  │   ║  │  AFIS 624   TrafficWatch 288                                │   ║    │
  │   ║  └─────────────────────────────────────────────────────────────┘   ║    │
  │   ╚════════════════════════════════════════════════════════════════════╝    │
  │                                                                              │
  │   Pure leaf modules, reuse as is     Output side, reuse behind a renderer    │
  │   ground.py  taxi.py  flying.py      phraseology*.py  speech*.py  audio/     │
  │   follow.py  circuit.py  climb.py    intents*.py (parser)  llm/              │
  │   approaches.py  procedures.py       navdata/  integrations/  sim/           │
  └──────────────────────────────────────────────────────────────────────────────┘

  Read-only consumers of FlightSession: crew.py (29 reads), web/server.py (52 reads)
  Phase-only importers: checklist.py  callouts.py  notices.py  copilot.py (Instruction)
```

---

## 2. Who depends on the bubble

### 2.1 Callers of `ControllerBrain` (distinct members used from outside)

```
 consumer                     lines   distinct   notes
 ───────────────────────────  ──────  ─────────  ─────────────────────────────────────────
 engine.py                     6,511    41       constructs brain; WRITES its config bag
 atc/arrival.py  ArrivalWatch  1,774    38       heaviest satellite; 4 private members (the audit, 4.6)
 atc/watch.py    6 watches       702    12
 atc/afis.py                     624    12       private calls: _circuit_at, _on_final ...
 atc/departure.py                309     9
 atc/routing.py                  258     7
 atc/trafficinfo.py              288     3       (also imports Reply)
 web/server.py                 2,450     2       controller_at, for_station
 ───────────────────────────────────────────────
 76 distinct members total; 28 uses of for_station(), 23 of .realism
```

Encapsulation leaks: **13 private (`_x`) members are called from outside the class**:
`_circuit_at _where_in _pattern_direction _transition_altitude _runway_blocked
_arrival_runway _departure_runway _on_final _climbing_out _climb_blocked_by _caution
_distance_to _clear_the_circuit`. These are part of the real API whether or not the
underscore says so.

### 2.2 The brain is also a shared config bag

The engine **writes** these onto the brain, and the satellites read them. This is state
smuggled through an object, and the core must replace it with an explicit `Context`.

```
 attribute        who sets it     who reads it
 ───────────────  ──────────────  ───────────────────────────────
 realism          engine          arrival, departure, routing, watch, engine
 hearing          engine          brain (confirm_below)
 profile          engine          brain, engine
 plan_runways     engine (8x)     brain
 plan_fixes       engine          brain
 route            engine          brain, arrival, departure, routing
 route_progress   engine          brain, arrival, routing
 approach_data    engine          brain, arrival
 sim_patterns     engine          brain
 runway_in_use    brain           brain
 runway_changes   brain           watch.RunwayWatch
 arrivals         engine          brain (a back-reference to ArrivalWatch!)
 traffic          engine          brain (ground_occupancy, contacts)
 ground_layout    engine          brain (callable; becomes an event)
 weather_for      engine          brain, afis (callable; becomes an event)
 atis, sim_traffic, ground, ground_control, navdb
```

The brain ↔ `ArrivalWatch` link is **circular**: the brain holds `arrivals`, and
`ArrivalWatch` holds the brain.

### 2.3 Outbound: what the brain depends on

```
 ControllerBrain ──► phraseology.py / phraseology_fr.py   (text)       KEEP, behind renderer
                 ──► intents.py  (Intent, ParsedIntent)               KEEP
                 ──► session.py                                       REPLACE
                 ──► navdata (NavDB, Station, terrain, channels)      KEEP
                 ──► taxi.py / ground.py                              KEEP (pure)
                 ──► circuit.py climb.py approaches.py procedures.py  KEEP (pure helpers)
                 ──► final.py  occupancy.py  svfr.py  enroute.py      KEEP (check purity)
                 ──► route.py (Route)                                 KEEP (pure)
                 ──► routing.py  watch.py  arrival.py  traffic.py     CIRCULAR, see 2.1
                 ──► trafficinfo.py  restate.py  speech.py  language  KEEP
                 ──► config.py  logs.py (decision())                  KEEP; decision() → effect/log
```

### 2.4 `FlightSession` consumers (attribute touches, approximate)

```
 file                 touches   writes      how it uses it
 ───────────────────  ───────  ──────────  ────────────────────────────────────────
 atc/controller.py       579      177       the owner; mutates everything in place
 engine.py               291       64       phase inference from sim state, handoff, taxi
 atc/arrival.py          239       44       vectors, descent, circuit, landing clearance
 atc/watch.py             95       12
 web/server.py            52        0       read-only UI projection
 atc/routing.py           45       11
 atc/departure.py         41        4
 atc/crew.py              29        0       reads phase, pending (crew callouts)
 atc/afis.py              28       15
 atc/trafficinfo.py        8        0
 ──────────────────────────────────────
 ≈ 70 writes to `.phase` across 5 files: traffic 27, controller 23, engine 10, arrival 5, afis 5
```

---

## 3. The new architecture

```
                  EVENTS (discrete cycles, one queue, single consumer)
 ┌──────────────┬──────────────┬─────────────────┬──────────────┬─────────────┐
 │ PilotCall    │ SimTick      │ ClockTick       │ TrafficMoved │ PlanLoaded  │
 │ (ParsedIntent│ (AircraftState│ (t only; timers│ (flights,    │ ConfigSet   │
 │  + station)  │  + t)        │  for readback)  │  AI, ADS-B)  │ AirportData │
 └──────┬───────┴──────┬───────┴────────┬────────┴──────┬───────┴──────┬──────┘
        └──────────────┴────────┬───────┴───────────────┴──────────────┘
                                ▼
                    ┌─────────────────────────┐
                    │ Router / priorities     │   explicit, testable ordering
                    │  emergency > readback   │   (replaces the early-return chain
                    │  > contact > request    │    in respond(), controller.py:343)
                    └────────────┬────────────┘
        ┌─────────────┬──────────┼───────────┬──────────────┬──────────────┐
        ▼             ▼          ▼           ▼              ▼              ▼
  ┌──────────┐ ┌───────────┐ ┌─────────┐ ┌──────────┐ ┌───────────┐ ┌───────────┐
  │ Phase    │ │ Readback  │ │ Contact │ │ Clearance│ │ GroundOps │ │ RunwayOps │
  │ table    │ │ (pending, │ │ (handoff│ │ (IFR, SID│ │ (taxi,    │ │ (takeoff, │
  │ + guards │ │  chase,   │ │  check- │ │  squawk, │ │  hold     │ │  landing, │
  │          │ │  reissue) │ │  in)    │ │  levels) │ │  short)   │ │  go-round)│
  └────┬─────┘ └─────┬─────┘ └────┬────┘ └────┬─────┘ └─────┬─────┘ └─────┬─────┘
       │             │            │           │             │             │
  ┌──────────┐ ┌───────────┐ ┌─────────┐ ┌──────────┐ ┌───────────┐       │
  │ Circuit  │ │ Approach  │ │ Enroute │ │ Emergency│ │ FlightPlan│       │
  │ & VFR    │ │ & arrival │ │ & radar │ │          │ │ (state)   │       │
  └────┬─────┘ └─────┬─────┘ └────┬────┘ └────┬─────┘ └─────┬─────┘       │
       └─────────────┴────────────┴───────────┴──────┬──────┴─────────────┘
                                                     ▼
                          ┌─────────────────────────────────────────┐
                          │ AerodromeTracker (graph + occupancy)    │ shared, read by
                          │ nodes/edges · movers · runway occupancy │ GroundOps, RunwayOps,
                          │ uses ground.py + taxi.py                │ Circuit, TrafficPicture
                          └─────────────────────────────────────────┘
        sub-states combine:  root_state = f(phase, readback, contact, ... )
                                ▼
                 step(state, event) → (state', [effects])
                                ▼
 EFFECTS  Say(kind, values, station) · Remember(instr) · Handoff(to) · Ground("pushback")
          SetPhase is NOT an effect: it is part of state'.   Log(decision) · CrewConfirm
                                ▼
                 Renderer (strategy per language/facility) → phraseology → TTS
```

Rules of the shape:
- `step()` is pure. Time and randomness arrive as event fields or a seeded input.
- Sub-machines each own a slice of state and listen to the events they care about.
- Only the root reads across slices, via an explicit priority router.
- The renderer is the only code that knows about English/French words.

---

## 4. Migration strategies: how each piece of old code gets to the new world

This section is about **how code moves**, not how the new design looks. Each strategy is exactly
one mechanic. If something needs two mechanics, it appears twice, once under each.

For every strategy:
- **Mechanic**: what we physically do to the code.
- **Old code afterwards**: what is left behind, and whether it still runs.
- **Why it won't break things**: the risk, and how we contain it.

### 4.0 The nine strategies

```
 ID        MECHANIC                           OLD CODE AFTERWARDS        NEW CODE        COST
 ────────  ─────────────────────────────────  ─────────────────────────  ──────────────  ──────
 LEAVE     share in place, new code imports   untouched, same path       none            ░
 MOVE      cut verbatim, leave a re-export    a shim line                none            ░░
 FORK      copy, then edit the copy           untouched, frozen          edited copy     ██
 REWRITE   write fresh from the blueprint     untouched until cutover    all new         ████
 DECOUPLE  split reads from writes in place   edited, same file         small (+apply)  ███
 BRIDGE    new code translates legacy ↔ core  untouched, read-only use   all new (thin)  ██
 FACADE    new code wearing the old API       callers untouched          all new (thin)  ██
 PARALLEL  add new path beside old, then drop old goes after the switch   small           ██
 DELETE    remove when nothing references it  gone                       none            ░
```

(The cost marks are my rough ordering of effort, not estimates.)

### 4.1 Choosing a strategy: the decision rule

> **This section is reference, not a place to decide.** Whoever implements the migration, human
> or agent, does not choose a strategy themselves. Every decision is already made in this
> section 4, item by item. If an item has no strategy here, or the strategy does not seem to
> fit, stop and raise it, don't improvise. This is about components. A single method or helper
> is not a decision at this level (see the brief at the top).


The question is always "what is the simplest way to get this across without breaking it?",
which is sometimes the old code and sometimes new code.

```
  Is it pure, and does it live outside the bubble?
        │ yes ──────────────────────────────────────────────► LEAVE
        │ no
  Is it pure, but in a file we will delete (session.py)?
        │ yes ──────────────────────────────────────────────► MOVE
        │ no
  Is it a read-only decision that just needs its inputs made explicit?
        │ yes ──────────────────────────────────────────────► FORK
        │ no
  Does it mutate the shared session in an order-dependent way?
        │ yes ──────────────────────────────────────────────► REWRITE
        │ no
  Is it a whole subsystem we are NOT replacing now (traffic, sim, audio)?
        │ yes ──────────────────────────────────────────────► BRIDGE
        │ no
  Is it entangled with the brain so it can't be ported yet (ArrivalWatch)?
        │ yes ──────────────────────────────────────────────► DECOUPLE
        │ no
  Do old callers still need the old API?
        │ yes ──────────────────────────────────────────────► FACADE
        │ no
  Is it a data flow (config, clock, phase writes) that must change?
        │ yes ──────────────────────────────────────────────► PARALLEL
        │ no
  Nobody references it any more? ───────────────────────────► DELETE
```

---

### 4.2 LEAVE: share in place

**Mechanic.** Do nothing to the file. The new core imports it from where it already is.

**Old code afterwards.** Byte-identical and still used by the old world.

**Why it won't break things.**
- No code changes, so the act of "migrating" it cannot introduce a bug.
- The risk is a pure module quietly depending on something it shouldn't. Mitigation: tests, in
  particular the static guards and the replay layer (section 7).
- Both worlds share the file, so a later edit affects both. Mitigation: it is frozen during the
  migration (see FORK), and these modules are leaves, so there is little reason to edit them.

```
 CONFIRMED PURE (imports read)        PURITY NOT YET CHECKED (verify first)
 ───────────────────────────────      ──────────────────────────────────────────────
 ground.py   (GroundLayout, route)    circuit.py  climb.py  approaches.py  procedures.py
 taxi.py     (plan_*, avoid_near)     final.py  svfr.py  occupancy.py  enroute.py
 flying.py   (step, Target)           route.py  language.py  restate.py
 follow.py   (Follower)
 OUTSIDE THE BUBBLE, untouched:       phraseology*.py  speech*.py  intents*.py  navdata/
                                      audio/  llm/  integrations/  sim/
```

Caveat for `ground.py`: `advance()` mutates the `Taxiing` object it is given (index, speed).
Leave the function alone and copy the `Taxiing` in the new code that calls it.

---

### 4.3 MOVE: cut verbatim, leave a re-export

**Mechanic.** Take a section of a legacy file that must survive the file's deletion and cut it,
unchanged, into the new package. In the old file, replace it with `from core.x import Name`.

**Old code afterwards.** The old file is shorter; every old import path still resolves.

**Why it won't break things.**
- Zero logic change. The commit contains only the move and the re-export, nothing else
  (the clock fix below is a separate step under PARALLEL).
- Old callers don't notice: the re-export keeps `from .session import Phase` working.
- Verification is mechanical: import every module, compile everything, run the import guard.
- A single commit, so reverting it fully undoes it.

```
 FROM session.py                          TO
 ───────────────────────────────────────  ──────────────────────────────
 Phase enum (:23)                         brain/core/phase.py
 Instruction (:84) + owed_items,          brain/core/readback.py
   mismatches, overdue, ...
 nearly_matches  _matches  _edits         brain/core/readback.py
   _figures (:204-260)
 READBACK_GRACE_S  READBACK_REPEAT_S      brain/core/readback.py
   PROMPTS_BEFORE_REISSUE  ATTEMPTS_...
 station_key (:624)                       brain/core/station.py
```

Why move rather than leave: `session.py` is in the bubble and will be deleted, and these pieces
are the ones that outlive it. Why not rewrite: they are already pure and are the readback logic
the controller depends on; rewriting adds risk for no gain.

---

### 4.4 FORK: copy, then edit the copy

**Mechanic.** Copy the body of a read-only brain method into a new pure function under
`brain/core/policy/`. Edit the **copy** so it takes `(context, state, ...)` instead of reading `self.*`.
The original is not touched.

**Old code afterwards.** Untouched and still running. It is deleted only after its last caller
has been switched to the copy.

**Why it won't break things.**
- The original keeps running, so nothing can break until the moment of switching.
- Both are pure, so they can be **differential-tested**: call the old method and the new function
  with the same recorded inputs and compare the results. A mismatch points at the exact edit that
  introduced it.
- The real risk is divergence: a fix applied to the original while the copy exists. Mitigation: We
  won't make any modifications in this branch, and will rely on manual ports + replay tests to 
  port any changes implemented in other branches to this one.
- Why copy, not rewrite: these methods hold accumulated fixes (for example approach choice with
  and without an ILS, runway choice by wind). Rewriting would drop them silently; copying keeps
  them and only changes where the inputs come from.

```
 OLD (brain methods)                                     NEW (pure functions)
 ──────────────────────────────────────────────────────  ───────────────────────────
 approach_for approach_choice _sim_ils _published        policy.approach
 approach_said circle_said altitude_source
 intercept_altitude go_around_altitude descent_floor
 descent_terms minimum_for out_of_the_layer
 _procedure_default
 departure_runway arrival_runway _wind_runway            policy.runway_in_use
 _departure_runway _arrival_runway _note_runway
 transition_altitude _transition_altitude                policy.altitude
 vrp_ahead vrp_toward _points _pattern_direction         policy.vfr
 _vfr_ceiling _airspace_class circuit_height zone_weather
 _planned _planned_sid _default_cruise _valid_level      policy.plan
 _next_level_up/down _sid_for_runway _plan_idents
 _departure_altitudes
 atis_briefing _old_information                          policy.atis
 bearing_to _bearing_to _distance_to _nearest_airport    core.geo
 _destination_tower
 controller_at staffed closed issues_clearances          roster
 station_name _station_name
 squawk_for _stable _airborne (module functions)         policy.clearance / geo
```

Some of these are not purely read-only, since I've classified by name. Any method that turns out
to write to the session is moved to REWRITE instead.

---

### 4.5 REWRITE: write fresh from the blueprint

**Mechanic.** Write new reducers from the behaviour blueprint (sections 2 to 4 of this doc).
The old method bodies are read as reference. **No code is copied.**

**Old code afterwards.** Untouched until its sub-machine is cut over, then deleted.

**Why it won't break things.**
- Rewriting carries the highest semantic-drift risk, which is why it is only used where copying
  is worse. We have already accepted semi-faithful behaviour.
- *Scenario tests first:* event lists in, effect lists out, written from the blueprint before the
  reducer.
- *One sub-machine at a time* is how it is built and tested. The brain is cut over once, not per machine (6.3, Phase 6); independent pieces are moved incrementally before that.
- *Shadow run:* the bridge feeds the same recorded events to the old brain and the new core and
  logs the differences. This is information, not a gate. It catches the obviously wrong.
- Why not copy: these methods mutate the 114-field session in about 184 places inside an
  order-dependent early-return chain. Copying would carry that entanglement into the new design,
  and the shape (command to reducer) is different anyway.
- **Drift risk is mitigated by the replay tests (7.1).** This is where the harness pays for itself.
  A rewrite is new code, so it can differ from the old in ways nobody thought of. Replaying the
  recorded sessions against the old and new brain shows where the output moves, and the spec
  suite (7.2) states which moves we accept.

```
 NEW COMPONENT          REPLACES (old, read as reference)                     SESSION FIELDS OWNED
 ─────────────────────  ────────────────────────────────────────────────────  ────────────────────
 Router                 respond() :343-626 (priority order)                    -
 Phase table            43 `.phase =` writes in controller 23, engine 10,      phase
                        arrival 5, afis 5  (traffic.py's 27 stay, see BRIDGE)
 Readback machine       _check_readback _settle_pending _insist _repeat        pending last_instruction
                        chase_readback _vfr_items_wrong expected_calls         advisories expected_*
 Contact machine        _checking_in_after_handoff _send_on _called_elsewhere  current_station
                        _hand_off_departure _*_check_in                        handoff_* with_since ...
 Clearance machine      _delivery _issue_clearance _hear_procedure             squawk altimeter
                                                                               assigned_* level_*
 GroundOps              _ground _issue_taxi(_in) _plan_taxi rest_of_taxi       taxi_* lined_up
                        _hold_short_candidate _stuck_on_the_stand              cleared_runway ...
 RunwayOps              _tower _issue_takeoff _issue_landing go_around         cleared_* going_around
                        landing_or_withheld release_for_takeoff ...            touchdown_* rollout_*
 Circuit & VFR          _work_the_circuit _clear_the_circuit _issue_vfr_*      pattern_* orbiting
                        _special_vfr _below_vmc                                vfr_* special_vfr ...
 Approach (commands)    _issue_approach _issue_visual_approach _on_final        approach_* vector_*
 Enroute                _radar _issue_flight_following _answer_* _divert       deviating off_route_*
                        _approve_deviation _direct_on_the_plan                 shortcut_at oceanic
 Emergency              _emergency _emergency_runway                           emergency*
 TrafficView            the 4 traffic reads in the brain                       -
                        (ground occupancy, ahead, runway busy, contacts)       (event-fed snapshot)
 Renderer               every `p.<template>(...)` call in the brain            -
                        becomes one Say(kind); mapping written mechanically
```

TrafficView is a plain event-fed snapshot and the four queries the brain uses today. The
graph-and-conflict tracker is deliberately not here: it is a later replacement behind the same queries.

---

### 4.6 DECOUPLE: separate reads from writes in place, behind replay

**Mechanic.** Edit a legacy component, in its own file, so that it no longer reaches into the brain.
It keeps its logic. What changes is how it touches the world:

```
 INFLOW (read-only)              THE COMPONENT                 OUTFLOW (data, not action)
 ─────────────────────           ─────────────────────         ──────────────────────────────
 an inputs object the brain  ──► decides, as it does today ──► a decision the brain applies:
 hands in: state, traffic,       (no writes, no calls that       • the reply to say (or none)
 config, constants, the           act, no clock, no logging)     • state changes to make
 clock reading                                                   • commands to run
                                                                 • log lines
```

The brain absorbs the decision: it stores the state, sets the phase, runs the commands, speaks the
reply. The component has no side effects and no external interactions of its own.

It is an intermediate step, not a purity exercise. The test for "good enough" is: **could the new
core use this component as it is, or turn part of it into a sub-machine step with little work?**
Where it is simple to leave a read as a read (a constant, a lookup), we leave it.

**Why not an island.** The earlier candidate (lift the cluster and run it unchanged on a live old
brain) keeps two owners of the same fields and delays deleting the old brain.
Now that replay exists, untangling in place is affordable, and it ends with no old brain to keep.

**Old code afterwards.** The same file, edited. The logic is not rewritten. Writes and calls move
out of the component, and the brain gains an "apply the decision" step.

**Why it won't break things.**
- **Replay first.** No edit starts until replay scenarios cover the component (6.3, Phase 0). The
  existing synthetic scenario is a departure and never reaches arrival code.
- **Behaviour-preserving only.** "Move the write, not the decision." No logic changes in the same
  commit.
- **One cluster at a time, one commit each,** replayed after each, so a diff points at one change.
- **Order is the real risk.** Inside these methods the code writes a field and then reads it a few
  lines later. A returned state change applied at the end would change behaviour. Fallback if that
  turns into a mess: the methods become generators that `yield` each change or command as data.
  The brain applies each one immediately and resumes the generator, so the code reads and orders
  as before and a "write" is still visible to the next line.
- No new features in the component while this runs.

**The decision for every dependency edge.** An edge is one thing the component uses from outside.
There are three possible decisions, and what each costs:

```
 SEVER    Remove the dependency. The thing it needed moves to a place both sides can import (a
          pure shared module), or turns out not to be needed.
          Cost: the old owner (the brain) loses it, so it must call the shared copy too.
          Arrow afterwards:   brain ──► shared ◄── component

 INVERT   Flip the arrow. The component stops pulling or calling. The brain pushes data in, and
          receives results out.
          Cost: (1) the component no longer gets an answer inline: a value it used to read
          mid-method is a snapshot taken at the start; (2) if it used a command's return value,
          the method must split in two, or become a generator; (3) the brain now owns the
          apply step, and the order of applying must match the old order.
          Arrow afterwards:   brain ──► component ──► decision ──► brain

 KEEP     Leave it a read, but explicit: passed in as an argument or at construction.
          Cost: almost none. It is only allowed for reads that cannot change during one look.
```

**The edges of `ArrivalWatch`.** Verified by an AST pass over the bodies (`docs/arrival_audit.py`),
which follows calls between brain methods. Re-run it before editing: it is static, so it cannot
see writes through `getattr`/`setattr` or through aliases. Facts it established:
- `ArrivalWatch` is the only class in `atc/arrival.py` (lines 214 to 1765, no module-level
  functions), so the file is the whole component.
- It uses **38 distinct brain members: 29 methods and 9 attributes.** (An earlier scan said 37.)
- Its own state is only `self.navdb` and `self.brain`, set in `__init__`. It keeps nothing itself.
- It writes **46 `session.*` sites (24 distinct fields)**, plus **5 in-place writes on the
  `session.hold` object** (`arrival.py:1022-1054`, through the alias `hold = session.hold`).
- It is called from the **engine**, not the brain: `engine.py:4800` (`circuit`) and `:4805`
  (`look`); built at `engine.py:333`, back-reference set at `:336`.

```
 EDGE                                          TODAY                    DECISION
 ────────────────────────────────────────────  ───────────────────────  ───────────────────────
 A  Config and constants (attributes):          component pulls          KEEP as explicit input:
    realism (9 reads), approach_data (2),                                the brain hands them in
    route, route_progress (2), constants                                 (constructor/Init for the
    CIRCUIT_FULL, CIRCUIT_SPACING_NM,                                    static ones, per call for
    GO_AROUND_NM, MSA_RADIUS_NM                                          route_progress)

 B1 Pure queries, no writes, no logging:        component calls          SEVER: move to a shared
    approach_said, circle_said, bearing_to,                              pure module; the brain
    out_of_the_layer, station_name, staffed,                             calls it too. This is the
    controller_at, transition_altitude,                                  FORK of policy functions
    descent_terms (writes a local dict only)                             already planned (4.4)

 B2 Queries that only log through               component calls          SEVER, same as B1. The
    decision(): altitude_source,                                         decision() calls stay
    intercept_altitude, descent_floor,                                   inside (see G)
    _caution

 B3 "Queries" that WRITE state, verified:       component calls          SPLIT each into a pure
    approach_choice  -> session.approach_choice,                         query (SEVER) plus its
                        session.approach_key (+log)                      write, returned as a
    _circuit_at      -> session.pattern_direction                        state change (INVERT).
    _pattern_direction -> session.pattern_direction,                     The brain-owned ones
                        pattern_direction_said                           (runway_in_use,
    arrival_runway   -> brain.runway_in_use,                             runway_changes) are shared
                        brain.runway_changes (+log)                      with non-arrival code, so
    for_station      -> brain._phraseology (memo cache)                  the write goes through
                                                                         the brain. for_station:
                                                                         INVERT, the brain passes
                                                                         the phraseology in

 C  Live-traffic reads, verified read-only:     component pulls live     INVERT: the brain (later
    arrivals_ahead, circuit_traffic,            data                     the bridge's TrafficView)
    contacts, runway_occupants, and the                                  passes a snapshot in
    `traffic` attribute

 D  Commands, every one writes session and      component calls and      INVERT: returned as a
    every call site USES the return value       uses the result          command (data); the brain
    except log_circuit:                                                  runs it. Each method
    clear_to_land (6 writes incl. phase)                                 splits in two or becomes
    go_around (18 incl. phase)                                           a generator, because the
    order_go_around (20 incl. phase)                                     caller uses the Reply.
    _clear_the_circuit (5 incl. phase)                                   log_circuit: result
    orbit_complete (3 + brain._circuit_logged)                           discarded, so it is
    re_established (session.going_around; bool)                          returned directly.
    log_circuit (brain._circuit_logged)                                  clear_to_land,
                                                                         go_around, order_go_around
                                                                         also write runway_in_use
                                                                         via arrival_runway (B3).

 E  Session writes made by the component        component writes         INVERT: returned as state
    itself: 46 sites, 24 fields (phase x5,                               changes (or yielded). The
    assigned_altitude_ft, vector_*, speed_*,                             session keeps them: the
    hold, expected_report*, orbit_*,                                     brain stores state. This
    star_join, ...) + 5 in-place writes on                               is the "arrival slice" the
    the session.hold object                                              Approach machine owns later

 F  Clock: 5 reads of time.monotonic/time()     component reads wall     INVERT: `now` is an input
    (the brain also passes time.time() into     clock                    (this is H7)
    _give_hold)

 G  Logging: logs.decision calls, here and in   component writes to     KEEP, direct calls stay
    B2/B3/D members                             a process singleton      for now (see below)

 H  Imports: `from .controller import           component imports        SEVER: Reply is data and
    ControllerBrain, Reply`; ControllerBrain    the brain's module       moves to a shared leaf
    is used only as a type and in docstrings                             module (MOVE); the
                                                                         ControllerBrain import is
                                                                         dropped

 I  Calls INTO the component:                   engine and brain call    KEEP as the one arrow,
    engine.py:4800 circuit, :4805 look;         it                       outer ──► component.
    brain request handlers call five privates:                           look/circuit return a
    _traffic_ahead (controller.py:4785),                                 decision that the brain's
    _give_hold (:4804), _arrivals_queued                                 apply step applies. The
    (:4806), _descent_point (:4834),                                     five become public:
    _first_descent (:4846).                                              queries stay queries
    Verified: _traffic_ahead, _arrivals_queued,                          (given a snapshot);
    _descent_point write nothing; _give_hold                             _give_hold and
    writes session.hold/vector_leg/                                      _first_descent return a
    assigned_heading; _first_descent writes                              decision the handler
    session.assigned_altitude_ft/descend_via/                            applies
    phase
```

**Logging (G) is KEPT, and why.** `logs.decision` writes to the radio log, a process-wide
singleton. That is an external interaction, but it is observation, not state, and the replay
harness records those writes in order and compares them. Leaving the calls where they are keeps
their order identical for free. They become returned log lines when each piece turns into a core
step, where the core emits log effects anyway. This is the one place we deliberately do not
remove an external interaction in this step.

What each decision means for `ArrivalWatch` in particular:
- **B1, B2 (SEVER)** are the cheapest and cover 13 of the 29 methods. A body that reads `self.*`
  needs those values as parameters first, which is what the FORK strategy (4.4) already does.
- **B3 needs care**: it looks like a query but writes. The split has to keep the write in the same
  place in the sequence, or the next read sees a different value.
- **C (INVERT) is the first place behaviour can move**: a method that reads traffic, acts, and
  reads again will see the first reading. Replay scenarios with traffic ahead are needed to see it.
- **D (INVERT) is the hardest.** All the commands but `log_circuit` return a `Reply` that the caller
  uses, and they write 3 to 20 session fields each, including `phase` in four of them. So the phase
  is written in the component (5 sites) and in four brain commands it calls.
- **E (INVERT)** turns the writes into an explicit "arrival slice". They stay in the brain's
  session. Later the Approach sub-machine owns them.
- **I**: the brain's request handlers (speed, hold and descent requests) call into the watch, so the
  arrow between brain and watch exists in both directions today. After DECOUPLE there is one, from
  the outside into the component.

**Order of work.** (1) Re-run `docs/arrival_audit.py` and confirm the table still holds. (2) Introduce the inputs and decision types, with the brain's
apply step. (3) Go cluster by cluster: descent and vectors, holding, approach clearance, circuit and
tower. Replay after each. (4) When no `self.brain` reference remains, `brain.arrivals` is deleted.

**Where it applies.** `ArrivalWatch` first. The other Watches (`watch.py`, `afis.py`,
`departure.py`...) have similar coupling on a smaller scale and are assessed the same way, one at a
time, when their turn comes. Nothing is assumed about them yet.

---

### 4.7 BRIDGE: translate at the boundary (the anticorruption layer)

**Mechanic.** New code that sits beside the legacy subsystem. It reads legacy objects and turns
them into events, and it runs the core's effects against legacy. The legacy code is not edited.

**Old code afterwards.** Untouched. It still runs the invented traffic, the sim link and the audio.

**Why it won't break things.**
- **Read-only toward legacy where it counts:** the brain's four traffic accesses
  (`controller.py:2110, 2501, 2546, 2956`) are all reads, so the traffic bridge cannot change
  what the injector does.
- **No decisions in the bridge.** It translates and executes. Any aviation `if` belongs in a
  core sub-machine. This keeps the bridge from becoming a new god object.
- **Everything is logged.** Every event in and effect out is recorded, so any run can be
  replayed and compared.
- **Failures are contained.** Exceptions from legacy are caught in the bridge and reported to the
  core as state (`unavailable`), not propagated.
- **Cycle trigger:** a tick OR a pilot call. A pilot call must not wait for the next tick, since
  ticks have measured up to 9 s in real sessions (`follow.py` docstring).

```
 BRIDGE                 OBSERVES (legacy)                      EMITS EVENTS / RUNS EFFECTS
 ─────────────────────  ─────────────────────────────────────  ──────────────────────────────────
 Traffic bridge         TrafficInjector.flights, ADS-B,        TrafficMoved (diffed snapshots)
                        ground_occupancy, runway_is_busy       -
 Sim-state bridge       AircraftState, route progress          SimTick (with t)
 Airport-data bridge    facility layout (async), approach      LayoutLoaded  AirportDataArrived
                        data, weather, ATIS                    WeatherUpdated  AtisUpdated
 Audio bridge           TTS playback                           runs Say → emits SayCompleted(id)
 Effect interpreter     engine.py:3000-3050 (the tail of       runs Remember, Handoff, Ground,
                        handle_text)                           CrewConfirm, Log; Say waits for
                                                               a free air (physical only)
 Init                   engine.py:306-410 attribute wiring     Init  TrafficEnabled/Disabled
```

Note: `traffic.py` stays outside the bubble, including its own 27 `.phase` writes. The bridge
reads those phases; it doesn't change them.

---

### 4.8 FACADE: new code wearing the old API

**Mechanic.** A thin class that exposes the old API shape and answers from the new core. Old
callers are not edited.

**Old code afterwards.** The callers are untouched; the thing they call is now the façade.

**Why it won't break things.**
- It contains no logic, only one-line delegations to a core query or event, so there is almost
  nothing in it to be wrong.
- **Fail loud.** A member that has no new equivalent yet raises `NotImplementedError` with its
  name, instead of returning a default that hides the gap.
- **Differential test:** every façade method is compared against the old brain on recorded inputs.
- It is deleted caller by caller as callers are ported. It is a migration scaffold, not a design.

```
 FAÇADE                       EXPOSES                                   FOR
 ───────────────────────────  ────────────────────────────────────────  ────────────────────────
 LegacyBrainAdapter           the 76 members used from outside,         ArrivalWatch (38), AFIS,
                              incl. the 13 private ones, public here    watch.py, departure.py,
                                                                        routing.py, trafficinfo.py
 SessionView (read-only)      the FlightSession fields as attributes,   crew.py (29 reads),
                              projected from core state                 web/server.py (52 reads),
                                                                        cli.py
```

---

### 4.9 PARALLEL: expand, then contract

**Mechanic.** For a data flow that must change: add the new path next to the old one, run both,
check they agree, then remove the old one. Three steps, each independently revertible.

**Old code afterwards.** The old path stays until the contract step, then goes.

**Why it won't break things.**
- At every step both paths work, so there is no moment when the system depends on something
  half-built.
- Agreement can be checked while both run (for example, the new `Init` data compared to the
  attribute values the engine still assigns).

```
 DATA FLOW             EXPAND                          CONTRACT (after the switch)
 ────────────────────  ──────────────────────────────  ──────────────────────────────────
 Config bag            engine keeps assigning          remove `brain.x = ...` lines
 (realism, hearing,    brain.realism, brain.plan_*,    (engine.py:306-410, 953, 1597, ...)
  plan_*, profile)     AND also sends Init/PlanLoaded
 Clock in Instruction  core always passes the time     remove the default_factory
                       explicitly; the default stays   when the legacy callers are gone
                       for legacy constructors
 time.monotonic() in   core code takes `t` from the    remove the clock calls
 brain paths           event; old methods unchanged    (controller.py:2546, 2782, 4807)
 Traffic on/off        TrafficEnabled/Disabled event   remove `brain.traffic = None/obj`
                       sent beside the old toggling    (engine.py:3526, 3580)
```

---

### 4.10 DELETE

**Mechanic.** Remove code once nothing references it.

**When.** DELETE is the **first implementation step** (6.3, Phase 3): after the safety net, the
interface and the spec exist, and before any porting. It is not the last step. Dead code is cheap to
remove and the removal is a probe: if something marked unused was in fact used, we find out at the
start, with the real replay goldens to show it. Only the scaffolding we build ourselves
(shims, façade, the old brain) is deleted at the end, because until then it is in use.

**Why it won't break things.**
- Each deletion is gated by: (1) an AST scan and a grep over **all** aliases (my earlier scan only
  matched `session.X`, so it can't be trusted for deletion), (2) the import guard passes, and
  (3) a dry-delete cycle where the code is replaced by something that raises, run under the replay
  goldens (7.1).
- Commits follow 6.4: one per category of dead code, so each category reverts as a unit.

```
 ITEM                                        GATE (and WHEN)
 ──────────────────────────────────────────  ────────────────────────────────────────────
 FIRST (Phase 3)
 7 session fields with no hits               real grep first: assigned_speed_kt
 (last_clearance ifr_setting atis_letter                    last_clearance ifr_setting
  contacted last_transmission_at log ...)                   atis_letter contacted
                                                            last_transmission_at log
 other dead code the all-alias scan finds    list produced in Phase 3
 LAST (Phase 7)
 re-export shims in session.py               when all imports point at brain/core/
 LegacyBrainAdapter                          when the last caller is ported
 brain.arrivals back-reference               when ArrivalWatch is decoupled (4.6)
 ControllerBrain, FlightSession              last. Nothing may still reference them
```

---

### 4.11 Where we weighed old against new

Because a migration prefers whichever is simpler, here is each real decision with the options
considered.

```
 COMPONENT            OPTIONS CONSIDERED        CHOSEN    WHY, IN MIGRATION TERMS
 ───────────────────  ────────────────────────  ────────  ───────────────────────────────────
 Instruction/readback leave / move / rewrite    MOVE      already pure; rewriting = risk, no gain
  matching            
 Leaf modules         leave / copy              LEAVE     identical bytes can't regress
  (ground, taxi, ...)
 Policy queries       copy / rewrite / leave    FORK      keeps accumulated fixes; testable
  (approach, runway)                                      differentially against the original
 Command handlers     copy / rewrite            REWRITE   copying carries 184 shared-state
                                                          mutations and the early-return order
 Traffic injector     rewrite / bridge          BRIDGE    6.2k lines, 27 phase writes; you said
                                                          it is not the time
 ArrivalWatch         island / untangle / port  DECOUPLE  replay now makes untangling in place
                      / façade                            affordable; no island, no old brain kept
 Old callers          edit all / façade         FACADE    76 members across 8 files; one
                                                          adapter beats editing every caller
 Config bag           rewrite at once / par.    PARALLEL  both paths run; revert per step
 Phraseology          rewrite / leave           LEAVE     it works; the Renderer only calls it
```

---

## 5. Inversion-of-control hotspots (the tricky part)

Today the brain **pulls**: mid-decision it asks collaborators for data, calls back into the code
that called it, and reads the clock. The target core only **receives**: events in, effects out.
Anything that depends on pulling needs a different shape. These are the places where it does.

```
   TODAY (pull)                                  TARGET (push)

   Engine ──respond()──► Brain                   Engine ──events──► core.step()
                          │ asks ▲ answers                            │ returns
                          ▼      │                                    ▼
        traffic ◄─────────┤      │                  effects ──► interpreter ──► world
        arrivals (back-ref)┤     │                                      │
        ground_layout()   ─┤     │                                      ▼
        time.monotonic()  ─┘     │                       completion / sim / traffic events
                                 │                                      │
   watches ◄──► Brain ◄──────────┘                                      └──► back into the queue
```

### 5.1 Not tricky (data, no callback)

Constructor or `Init` event, then nothing: `navdb`, `ground_control`, `realism`, `hearing`,
initial `profile`. See PARALLEL (4.9) for how the config bag moves.

### 5.2 Tricky: ranked

```
 #   HOTSPOT                          EVIDENCE                              DIFFICULTY
 ──  ───────────────────────────────  ────────────────────────────────────  ──────────
 H1  Brain ↔ ArrivalWatch cycle       controller.py:4785-4846, arrival.py   ████████░░  hard
 H2  Pull of live traffic data        controller.py:2110, 2501, 2546, 2956  ██████░░░░  medium
 H3  Shared session, many writers     ~150 writes outside the controller    ██████░░░░  medium
 H4  An open exchange delays answer   engine.py:2975-3030, :4317, :4357     █████░░░░░  medium
 H5  Effect completion feeds back     session.py (readback clock)           ████░░░░░░  medium
 H6  Async data that may be absent    controller.py:2095-2149               ███░░░░░░░  lower
 H7  Wall-clock inside decisions      controller.py:2546, 2782, 4807        ███░░░░░░░  lower
 H8  Exceptions as control flow       _layout_for, _ground_traffic, ...     ██░░░░░░░░  lower
 H9  Late wiring, runtime toggles     engine.py:306-410, 3526, 3580         ██░░░░░░░░  easy
 H10 `state` threaded through args    257 mentions in controller.py         █░░░░░░░░░  easy, wide
```

(Bars are my rough ranking, not measurements.)

### 5.3 What each one is, and how it resolves

**H1. Brain ↔ ArrivalWatch cycle (hardest).**
The arrow runs both ways. The brain's request handlers (speed, hold and descent requests) call five
private methods of the watch to get "what it would have said unprompted": `_traffic_ahead`
(`controller.py:4785`), `_give_hold` and `_arrivals_queued` (`:4804-4806`), `_descent_point`
(`:4834`), `_first_descent` (`:4846`). The watch in turn uses 38 brain members (29 methods, 9
attributes), writes 46 session sites and calls four brain commands that also write the phase. The
engine calls the watch directly (`engine.py:4800, 4805`). So the request path and the unprompted
path share logic by calling each other, and both mutate the session.
*Fix:* DECOUPLE (4.6), in place and before the new brain: the watch receives its inputs, returns a
decision, and the brain applies it. Edge by edge it is in 4.6. After that the watch has no
reference to the brain, and it can be ported into the Approach machine in Phase 5.

**H2. Pull of live traffic data.**
The brain reaches into `TrafficInjector`: `ground_occupancy(layout)`, `traffic_ahead`,
`runway_is_busy(time.monotonic())`, and it iterates `traffic.flights` directly (the injector's
live objects) to build the traffic picture.
*Fix:* the injector (outside the bubble, not edited) is **read once per cycle by the bridge** (4.7),
which emits `TrafficMoved` snapshots. The TrafficView (4.5) holds the latest copy and the
sub-machines query that. The core never asks the injector.

**H3. Shared session with many writers.**
Outside the controller, other files write session fields (counted by name, so aliases are
missed): engine 63, arrival 48, watch 13, afis 12, routing 11, departure 4, about 150 in all. The
controller itself has about 184. Some "queries" write brain-owned state too, for example
`arrival_runway` writes `runway_in_use` and `runway_changes` (4.6, B3). The engine infers the user's phase from sim state and writes it
(`engine.py:4965-5110`).
*Fix:* every write becomes an event handled by the slice's single owner (REWRITE, 4.5). The engine's
phase inference becomes `SimTick` into the phase table (REWRITE, 4.5). Mechanical, but it touches the most files.

**H4. An open exchange delays the answer (today: the engine decides around the reply).**
When the controller is mid-exchange with another aircraft and still waiting for its readback, a
new request is not answered at once. Today the order is: `brain.respond()` runs in full at call
time and changes the session (for a takeoff: `cleared_takeoff`, `phase = TAKEOFF`,
`controller.py:2781-2783`); `session.remember(reply.instruction)` runs; and only then does the
engine check `_congested()` (`engine.py:2975-3030`), keep the reply in a single-slot
`_held_reply`, and say "stand by". `_say_held_reply` (`:4357`) speaks the stale reply later. So the
session can claim a clearance nobody has heard, a second call is answered "already cleared" and
overwrites the held reply, and the answer is spoken on state that is seconds old.
The name "frequency busy" is wrong. This is a fact about the ATC conversation (an exchange is open
and awaiting a readback), next to runway and airspace congestion. It belongs in the core.
*Fix (decided):* **the engine only does I/O and keeps no holding logic about the conversation.**
- The bridge reads the injector's exchange state (read-only, 4.7) and emits
  `ExchangeOpened(id, with, awaiting)` and `ExchangeClosed(id)`.
- The core owns open exchanges, the "stand by", the deferred call, and the rule that the first call
  of a flight the controller has not worked yet may go unanswered (`_first_call_missed`).
- A request that arrives during an open exchange gets `Say(standby)` and is stored as deferred. The
  core does **not** run the handler, so it sets no `cleared_takeoff` or `phase` and records no
  instruction. On `ExchangeClosed` it evaluates the deferred call with the state of that moment.
- A readback is never deferred: it is part of the exchange and updates state at once. Emergency,
  urgency and minimum-fuel calls are never deferred (as today).
- The engine's remaining job is physical: a `Say` waits until the air is free (`quiet_enough()`,
  `player.busy`, the 0.6 s gap) and is then spoken. `SayCompleted` comes back as in H5.
- Gone from the engine: `_held_reply`, `_congested()`, `_first_call_missed()`, the `remember()` call
  and the composing of "stand by".
*Behaviour change, on purpose:* in a congested exchange the answer is decided at release time, not
at call time. A replay scenario with one congested exchange is needed to see it (Phase 0.2).
*Left to the sub-machine, not to this document:* how several deferred calls from one pilot
combine, and how this meets runway and airspace congestion. The `self.human` check (a person
working the frequency) is not an ATC-conversation fact and stays in the engine; that is my
assumption, not a decision.

**H5. Effect completion feeds back.**
The readback clock starts when the transmission has **finished playing** (per the `session.py`
comment), not when it was composed. The core can't know that, because playback happens outside.
*Fix:* each `Say` carries an id; the interpreter emits `SayCompleted(id, t)` back into the queue.
This is the general pattern for any effect whose completion matters (it is also how a pushback
or a crew confirm would report back).

**H6. Async data that may be absent.**
`ground_layout(ident)` returns `None` until the read finishes, and the brain falls back to an
invented taxi route. `approach_data` is "filled in as the answers arrive".
*Fix:* `LayoutLoaded` and `AirportDataArrived` events, and the state carries an explicit
`unknown | loaded | unavailable`. The invented-route fallback stays as a deterministic function.

**H7. Wall-clock inside decisions.**
`time.monotonic()` at `controller.py:2546` and `:2782`, `time.time()` at `:4807`, five clock reads
in `arrival.py`, and `Instruction.issued_at` defaults to the clock. The engine also stamps `handoff_offered_at`.
*Fix:* every event carries `t`. The core never reads a clock. Mechanical.

**H8. Exceptions as control flow.**
`_layout_for`, `_ground_traffic` and `_safely_plan` wrap collaborators in `try/except` and fall
back to a default ("scenery is data somebody else wrote").
*Fix:* absence is explicit state (H6), so the core sees no exceptions from outside. Effect
failures are caught in the interpreter, which can emit a `Failed(effect)` event if the core needs it.

**H9. Late wiring and runtime toggles.**
The engine assigns collaborators onto the brain after construction (`engine.py:306-410`) and
toggles `brain.traffic` to `None` and back (`:3526`, `:3580`).
*Fix:* `Init` event, plus `TrafficEnabled` / `TrafficDisabled`.

**H10. `state` threaded through arguments.**
The sim's `AircraftState` is passed through nearly every method (257 mentions).
*Fix:* the core stores the latest `SimTick`; sub-machines read it from state. Wide but mechanical.

### 5.4 Which migration strategy resolves each hotspot

```
 HOTSPOT                                 STRATEGY (section 4)
 ──────────────────────────────────────  ──────────────────────────────────────────────
 H1  Brain ↔ ArrivalWatch cycle          DECOUPLE (4.6): reads in, decision out, brain applies
 H2  Pull of live traffic data           BRIDGE (4.7) + TrafficView (REWRITE, 4.5)
 H3  Session written by many files       REWRITE slices own fields; engine tail → BRIDGE;
                                         watches → DECOUPLE, then REWRITE
 H4  An open exchange delays answer      REWRITE (the core owns it) + BRIDGE (exchange events,
                                         Say waits for a free air)
 H5  Effect completion feeds back        BRIDGE (audio bridge emits SayCompleted)
 H6  Async data that may be absent       BRIDGE (LayoutLoaded etc.) + explicit unknown state
 H7  Wall-clock inside decisions         PARALLEL (4.9): core takes `t`; old calls remain
 H8  Exceptions as control flow          BRIDGE (caught at the boundary)
 H9  Late wiring, runtime toggles        PARALLEL: Init + Enabled/Disabled beside old wiring
 H10 `state` threaded through args       FORK / REWRITE: inputs become explicit as we go
```

---

## 6. How to rewire

### 6.1 The seam

```
  today                                      target (during migration)
  ─────                                      ─────────────────────────
  Engine ──► ControllerBrain                 Engine ──► BRIDGE ──► core.step()
     │            ▲   ▲                                 │  ▲            │
     │            │   │ (76 members)                    │  └─ events ◄──┘ effects
     └─► Watches ─┘   └── Session                      ▼
                                                  legacy (traffic, sim, audio,
                                                  old brain until cutover)
```

### 6.2 The façade (FACADE, 4.8): what keeps old callers working

Write `LegacyBrainAdapter` exposing the 76 members. Each one delegates to a query or
event on the new core, so `ArrivalWatch`, `AFIS` and friends keep working while their
logic is ported one at a time.

```
  Watches (old) ──► LegacyBrainAdapter ──► core queries / events
                         ▲
        the 13 private members get public names here, then die when
        their callers are ported
```

### 6.3 Migration order

This consolidates the earlier cut list (steps 0 to 12, grouped by strategy) with the order you set.
Phases run top to bottom. Inside a phase, easy and independent work goes first. Strategy names
refer to section 4, and the tests to section 7.

```
 PHASE 0  SAFETY NET
 ─────────────────────────────────────────────────────────────────────────────────────────
  0.1  Record/replay harness around the unchanged old engine: DONE, in `wilcoatc/replay/`
       (format and gaps: docs/REPLAY_FORMAT.md). Built and tested on synthetic data only.
  0.2  A scenario agent reads every change this document plans, finds the weak points, and
       writes (a) general-case scenarios, a normal e2e suite, and (b) scenarios that exercise
       the weak spots (shared-session writes, readback timing, an open exchange (a call made
       while the controller waits for another aircraft's readback), ArrivalWatch...).
  0.3  You record a session per scenario on Windows with real SimConnect, on v2.0.0 plus the
       harness. The agent shows you the scenario list first.
  0.4  The agent checks each recording matches its scenario and what we want. Approved
       recordings become the regression goldens (7.1, replay layer).

 PHASE 1  THE NEW BRAIN INTERFACE
 ─────────────────────────────────────────────────────────────────────────────────────────
  1.1  `brain/core/` skeleton, just enough to run tests against: events, effects, `step()`, the
       sub-machine protocol, a stub router. Import-guard test (4.2).
  1.2  You validate the stubs against the design you want. Optionally a dumbed-down throwaway
       prototype, so we see how the code reads. It is discarded.

 PHASE 2  THE SUITE AS SPECIFICATION
 ─────────────────────────────────────────────────────────────────────────────────────────
  2.1  Write the three unit layers (7.1): routing, state-machine, smoke.
  2.2  Verification agents read the current code, compare it with what the suite expects, and
       iterate until we accept the suite as a full spec of current behaviour.
  2.3  Behaviour we choose to lose goes in a register (7.2). A Product Owner agent reviews it.

 PHASE 3  DELETE, the first implementation step            (DELETE, 4.10)
 ─────────────────────────────────────────────────────────────────────────────────────────
  3.1  Remove dead code: the 7 session fields with no hits, and whatever else an
       all-aliases scan finds unreferenced. Commit per category of dead code (6.4).
       Gates (4.10): all-alias scan, import guard, dry-delete (replace with something that
       raises), and the real goldens from Phase 0. It goes first among the implementation
       steps because it is cheap and because it is a probe: if something marked unused was in
       fact used, we learn it now. A replay diff means: revert that deletion.

 PHASE 4  INDEPENDENT WORK, no new brain needed   easy first, replay-checked
 ─────────────────────────────────────────────────────────────────────────────────────────
  4.1  Move the survivors (Phase, Instruction + helpers, station_key)      MOVE
  4.2  AST purity scan of the unchecked leaf modules                       LEAVE
  4.3  Bridge skeleton: cycle runner, clock stamping, Init, read-only
       traffic bridge                                                      BRIDGE
  4.4  Policy functions: approach, runway, altitude, vfr, plan, atis       FORK
  4.5  Config bag: Init/PlanLoaded beside the `brain.x = ...` lines        PARALLEL
  4.6  ArrivalWatch: reads in, decision out, brain applies, cluster by      DECOUPLE
       cluster (needs the arrival scenarios from Phase 0)

 PHASE 5  BUILD THE NEW BRAIN, one sub-machine at a time, in new code, not yet wired in
 ─────────────────────────────────────────────────────────────────────────────────────────
  5.1  Phase table + Readback          smallest and most self-contained        REWRITE
  5.2  Contact, Clearance              small, high fan-in (established_with 45x)
  5.3  GroundOps, RunwayOps            use ground.py/taxi.py (LEAVE) + TrafficView
  5.4  Circuit & VFR, Enroute, Emergency, Approach       the large ones
  5.5  Router + respond() priorities   decided on purpose, last
       Existing tests are not changed without asking you (7.3).

 PHASE 6  CUTOVER: replace the old brain altogether
 ─────────────────────────────────────────────────────────────────────────────────────────
  6.1  Shadow run first: the bridge feeds the recorded events to old and new and logs the
       differences (information, not a gate).
  6.2  Swap, through the FACADE (4.8) so unported callers still work. Replay goldens must pass,
       or each diff is reviewed and approved by you.

 PHASE 7  AFTER THE CUTOVER: whatever depends on the new brain
 ─────────────────────────────────────────────────────────────────────────────────────────
  7.1  The other Watches, each assessed for DECOUPLE then ported (ArrivalWatch is already
       decoupled in Phase 4 and ported with the Approach machine in Phase 5.4)
  7.2  Final DELETE: re-export shims, LegacyBrainAdapter, the old brain, the back-references.
       These cannot go first: until now they are in use.
```

The rule behind the phases: **do first everything that can be done independently of the new
brain.** Anything that needs the new brain, and cannot be done earlier without extra regression
risk or effort, waits until after the cutover. That is because the replay goldens can say
something failed but not where, and tracing a failure through a half-migrated brain is the costly
part.

### 6.4 Commit strategy

A high-level guide anchored on the phases above. The rule behind it: **a commit is a coherent unit
a reviewer can hold in their head and that can be reverted on its own. It is not a line, a field or
a method.** The step numbers in 6.3 are the upper bound on how finely work is split; most steps are
one commit, and several small things of the same kind in one step are one commit.

Three rules apply everywhere:
- **A commit leaves things green.** The replay goldens and the unit tests that exist pass at every
  commit, and the step's gate (4.x) has been run. Work in progress is not committed.
- **One strategy per commit.** A MOVE is never mixed with a logic change, and a REWRITE is never
  mixed with a deletion. This is what keeps a replay diff pointing at one cause.
- **The log travels with the work.** The `docs/MIGRATION_LOG.md` entry for a step is in the same
  commit as the step. A harness change is the exception: its own commit (see the brief).

```
 PHASE   COMMIT UNIT                                          TYPICAL COUNT
 ──────  ───────────────────────────────────────────────────  ──────────────────────────────
 0       scenario suite (the scenario agent's output): 1      3 to 5 in total
         goldens, once approved: 1 per group of recordings
 1       `brain/core/` skeleton, import guard: 1              2
         changes after you validate the stubs: 1
         (the throwaway prototype is not committed to the branch)
 2       tests by layer: routing 1, smoke 1, state-machine    5 to 8
         tests 1 per group of sub-machines; the loss
         register: 1
 3       DELETE by category, not by item: session fields,     3 to 5
         brain methods, helpers and modules. If a replay
         diff shows a wrong "unused", split that one
         category to find the item
 4       one per step 4.1 to 4.5, with its tests              ~ 5 to 8
         FORK: 1 per policy family (approach, runway,
         altitude, vfr, plan, atis) with its differential tests
         DECOUPLE: 1 per cluster (4), as in 4.6
 5       1 per sub-machine, its code and its tests together   ~ 8 to 10
         the router last: 1
 6       shadow run: 1. THE CUTOVER: 1 commit, the swap and   2 to 3
         nothing else, so it reverts as a unit. Fixes after
         your review of the diffs: separate commits
 7       1 per Watch (decouple, then port)                     ~ 6 to 8
         final DELETE by category: shims, the FACADE, the
         old brain (the old brain last, alone)
```

The counts are rough, to show the scale. Too many commits is the failure to avoid: if a step has
produced several commits of the same kind, they should have been one.

A commit message names the phase and step and says what was run. For example
`[P3.1] Delete dead FlightSession fields` with a body listing the gates that passed. There are no
attribution trailers. In doubt, prefer fewer, larger coherent commits over many small ones, as long
as the commit stays on one strategy and one side of a phase boundary.

---

## 7. Tests

Referenced from the strategies in section 4. This section says what kinds of test the migration
relies on. It does not list individual tests.

### 7.1 The layers

```
 LAYER           WHAT IT SEES                 WHAT IS FAKED          WHAT IT PROVES              WHEN
 ──────────────  ───────────────────────────  ─────────────────────  ──────────────────────────  ──────────
 Replay          the old engine, whole,       the outside world,     behaviour at the engine     from Phase 0,
 (e2e)           later the new brain too      replayed from a        edge is the same, or we     every phase
                                              recording              know where it moved
 Routing         the root router only         every sub-machine      an event reaches the right  Phase 2
 (unit)                                                              machine and its data flows
 State-machine   one sub-machine alone        all others, no router  its transitions and         Phase 2
 (unit)                                                              effects, in isolation
 Smoke / e2e     router + the real            only the outside       the whole core hangs        Phase 2
 (unit, thin)    sub-machines together                               together
 Differential    a FORKed function next to    nothing                same answer as the          Phase 4
                 its original                                        original, same input
 Static guards   imports and AST              nothing                core imports no legacy;     every commit
                                                                     LEAVE modules stay pure
```

Routing, state-machine and smoke are the three unit layers you specified. Replay is the only layer
that is not a unit test. Differential tests and static guards are from earlier sections (4.4, 4.2,
4.10) and are listed so the picture is whole.

**Replay layer.** It is the safety net that lets Phases 4 to 6 move quickly: it is what makes
REWRITE and PARALLEL (4.5, 4.9) safe enough to attempt. It compares the transmissions the engine
produces, so a change in wording shows up as a diff to review, not necessarily as a bug. Its limits
are in docs/REPLAY_FORMAT.md ("Verified / not verified"): it has only run on synthetic data so far,
never against real SimConnect, and callbacks from SimConnect into the engine are not replayed. Real
recordings (Phase 0.3) are what make it count.

### 7.2 The suite is the specification

The three unit layers together are meant to be a **full specification of the brain's current
behaviour**, not a sample of it.

- Verification agents read the current code and compare its behaviour with what the suite
  expects, then iterate, until we agree the suite is complete.
- We may make judgement calls that change behaviour slightly where they simplify the spec a lot.
  Each is written in a **behaviour-loss register** (file name to be chosen). Verification agents
  treat registered items as ignored.
- A separate **Product Owner agent** then reviews the register. It leans towards accepting a loss.
  When it refuses one, it must explain why, from the point of view of an MSFS 2024 player.

### 7.3 Rules for changing tests

- No test is changed without asking you.
- Exceptions: a pure test refactor, or the fix of a bug in a test. Even then, stop and ask you to
  read it **before a batch exceeds 400 changed lines or 10 files**, whichever comes first. That is the
  usual code-review rule of thumb (reviews of about 200 to 400 lines find more than larger ones).

---

