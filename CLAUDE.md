# Contributor / Agent Guide

This file is for anyone — human or AI — picking up this codebase to add a class, fix a workbook,
or extend the tooling. It captures conventions and pitfalls that were only discovered by building
all 12 classes; following them will save you from re-discovering the same bugs.

**Current priority** (see README.md's "Future work" section): a full 12-class data audit against
`maplestoryidle.info`'s embedded game tables was completed 2026-10-21 (findings, the user's per-item
decisions and the raw source snapshots live in `data/ref_maplestoryidle_info/`, start with
`VERIFICATION_FINDINGS_2026-10-20.md`); see "Ground truth sourcing → game tables" below for what
changed in the method. Divine Protection follows graph 22 and is already included in preset Defense. Companions (all 16 kits) and the Status Effect Damage / KO timeline engine are modelled in ALL 12 classes
(FP-Mage 2026-11-11..14, the other 11 ported 2026-11-14..17 incl. each class's own stun skills; shared modules
`src/companion_model.py`, `src/status_timeline.py`; see KNOWN_GAPS "Companions"); MP
consumption has no scaling data on either source (see that section) and may stay permanently out of scope. Artifacts (Equip Effects
for all 36 workbook artifacts (40 in the app since the 2026-11-26 patch and the 2026-12-17 Arkarium Statue), plus a reference-only Artifact Potentials calculator) has already shipped for
all 12 classes — see the "Artifacts (\<Class\>)" sections in `KNOWN_GAPS.md` for each class's own
wiring decisions.

**What 2026-12-24 added (one integration branch of five finished pieces; details in KNOWN_GAPS, the owner's rules in the bullets of "The web app" below):**
(1) Breakthrough boss / normal weights come from the goal progress of the replay (no Emphasis input), the 250 ms tie rule of the clear choice and the replay rules (survivors first after the boss spawns, stun skills jump to the boss, the first boss contact is an outcome);
(2) Stat rows that can only help (Cooldown Decrease, Buff Duration, Summoning Time, Max MP probes) never read below 100 - the better of the probe and the baseline schedule replayed - and Skill Cooldown Decrease is read off the plan (`cooldown_chains.py`);
(3) performance: bit-identical memos + the strip probe without a search, and the warm start of the placement search by MACRO signature through a SIGNED plan hint (`compute` is a pure function of (inputs, optional hint); the four cheap dungeons never start warm);
(4) Cubes / Equipment compare / Artifact potentials blend boss / pack growth with the weights limited to 30:70 (`engine/common/weight_band.py`; Stat values and the plan keep the derived weights);
(5) `docs/combat/goal_weight_estimate.md` (research only: a cheap formula for the goal weights was measured and NOT built; its prototype lives on the history of branch `claude/goal-estimate`).
The convergence table's Breakthrough sample is the near-goal stage 20-2 (Flat ATTACK 7e7), not a hopeless 28-9 (`tests/golden/convergence_measure.py`).

## What this project is

Per-class Excel DPS calculators for MapleStory Idle RPG. Each class gets:
- `<Class>/<Class>-DPS-Calculator.xlsx` — a live-formula workbook (Inputs, FactorTable, Skills,
  Calc, Summary, Sensitivity, Artifacts, ArtifactsInput, CubeData, PotentialCubes sheets).
- `src/build_<class>_workbook.py` — generates that workbook from a `SKILL_ROWS` data table.
- `src/verify_<class>_workbook.py` — an independent, from-scratch Python re-derivation of the
  same DPS math, checked cell-for-cell against the live Excel formulas via the `formulas` package.
- `src/_reverse_engineer_<class>_factors.py` (where wiki data supports it) — resolves each
  skill's `(baseDamage, factorIndex)` tuple from its wiki per-level curve.

Read `KNOWN_GAPS.md` before touching any class's data — it lists every place a class relies on an
assumption instead of a verified wiki value, and why.

## The web app (engine/, api/, web/) — the successor to the workbooks

One app for every class listed by `/api/classes` (the user picks the class; the first 12 classes are workbook-verified (the engine is checked against their Excel workbooks) and the Cygnus classes are engine-native (no workbook; validated against the user's in-game numbers)); `APP.md` is the overview, `deploy/README.md` the deployment guide, `APP_ACCOUNTS_DESIGN.md` the accounts design,
`engine/README.md` the engine layout. The user intends to STOP using the Excel workbooks once the app is live, so the workbooks/builders/verify scripts are now the
frozen reference (not extended: e.g. the 5th artifact slot exists only in the app); fix a workbook only when an app bug needs the reference corrected.
- `engine/` — plain-Python (stdlib only) calculation package: `engine/classes/<id>.py` (`compute/defaults/fields`), `engine/common/*` (content/fight/schema/blend/...),
  `engine/artifacts.py` (40 effects: 36 of the workbooks + 3 from the 2026-11-26 patch + the no-effect Arkarium Statue (2026-12-17) in `engine/data/artifacts_extra.py`; `MAX_SLOTS=5`; stars 0-5, Legendary 0-7), `engine/sensitivity.py` + `engine/sens_specs/<id>.py` (stat values), `engine/cubes.py`, `engine/equipment.py`,
  `engine/potentials.py`. It imports the shared `src/companion_kits.py`, `src/companion_python_model.py`, `src/status_timeline.py` (through `engine/_src.py`).
- `api/` — stateless FastAPI (Cloud Run): classes/schema/defaults/compute/sensitivity/cubes/equipment-compare/artifact-potentials, rate limits, caches, CORS via env.
- `web/` — React + TypeScript + Vite (Firebase Hosting): schema-driven forms, profiles (localStorage, optional Google account sync to Firestore through an explicit
  "Save to account"), Excel import in the browser (`xlsx_map.json` is GENERATED by `web/scripts/gen_xlsx_map.py`; `--check` must say "up to date"), dark mode, Help tab.
- **Testing = ONE command: `python3 tests/run_all.py`** (about 80 s, prints ~5 lines when green and only the failing suites' last lines when red; exit 0 green / 1 failure / 2 environment).
  Agents: run it instead of hand-running goldens/pytest/vitest, and do not paste more of its output than the verdict lines. While iterating use `--changed` (only what the uncommitted
  changes can affect; web-only = ~10 s, docs-only = nothing), `--class <id>` (one class: its goldens + API tests, ~5 s), `--only golden|api|web`, `-x`; run the full thing once before
  finishing. It sets `PYTHONHASHSEED=0` itself and refuses any Python but 3.11 (the goldens depend on 3.11's `sum()` rounding; use `/Library/Frameworks/Python.framework/Versions/3.11/bin/python3`).
  The suites: `tests/golden/test_<class>.py` asserts engine == the class's `verify_*_workbook.py` BIT-EXACT; the `*_artifacts` / `*_sensitivity` goldens are checked by ONE parametrised
  script each (`tests/golden/test_artifacts.py` / `test_sensitivity.py`, `--class <id>`; the class list, file names and options are `tests/golden/registry.py`, the class-specific sensitivity
  tests `tests/golden/sens_extras/<id>.py`) and were evaluated from the workbooks with the `formulas` package (that evaluation is slow and is NOT part of a regression run: only when regenerating a golden, one at a time, never `pkill` broadly); `api/tests` (pytest, `.venv`);
  `web` (vitest, `tsc`, `gen_xlsx_map.py --check`). CI (`.github/workflows/app-tests.yml`) runs the same script.
- **Changing a model rule** = change the engine class module AND (while the workbooks are still the reference) the builder + verify script, regenerate the affected golden,
  and say so in `KNOWN_GAPS.md`. Never edit a `*_golden.json` by hand to make a test pass.
- **Refreshing goldens after an ON-PURPOSE model change (Excel retired)**: `python3 tests/golden/update_goldens.py --class <id>` is a DRY RUN (compact summary: cases / values changed, max relative
  difference, the 10 most-changed fields, untracked / unrefreshable checks; `--kind class|artifacts|sensitivity`, `--case <substr>`, `--class all`); review it, then re-run with
  `--write --reason "<why the model changed>"` (refused without a reason; appends a line to `tests/golden/golden_refresh_log.md`; a no-op refresh is byte-identical). A refreshed golden PINS THE
  ENGINE's behaviour (it is no longer an independent workbook / verify-script value) - say so in `KNOWN_GAPS.md`, never hand-edit a golden, never loosen a tolerance. Tests: `tests/golden/test_update_goldens.py`.
- **Skill-level growth past 300** (2026-11-24): the growth curves (`engine/common/factors.py`: `LINEAR_CURVES`, `linear_factor`, `get_factor`) are exact piecewise-linear formulas that CONTINUE past level 300 with their
  last slope (the user's Night Walker readings at total level 322 match the straight-line continuation of curves 12, 21, 22, 23); `data/factor_table.json` (levels 1..300) is only used for the columns
  without a formula and as the check of the formulas (`tests/golden/test_factor_formulas.py`). The engine therefore INTENTIONALLY differs from the frozen workbooks for characters whose skill total level exceeds 300
  (4th job: `(char level - 100) x 3 + skill4 + all`, common at level 200). A LEGACY CLAMP mode (`factors.set_legacy_clamp(True)` / `with factors.legacy_clamp():` / env `MSI_FACTOR_LEGACY_CLAMP=1`, default OFF,
  production never sets it) clamps every curve at 300 bit-exactly like the old code; it exists ONLY to keep the workbook-derived goldens (`<id>_golden` / `_artifacts_golden` / `_sensitivity_golden`, cubes, equipment, potentials)
  independent and unedited. Every test module declares its mode through `tests/golden/factor_mode.py` (`FACTOR_MODE = pin("legacy"|"extended")` at import, so it holds however the script is started; the
  autouse fixture of `tests/golden/conftest.py` re-applies it per test in a shared pytest session): workbook-golden modules are legacy, engine-native classes (snapshots, `test_engine_native.py`,
  `test_<id>_displayed.py`) and the factor tests (`test_factor_formulas.py`, `test_factor_extension.py`: below 300 extended == legacy bit-exact, above 300 extended >= legacy) are extended; `update_goldens.py` refreshes a
  workbook class in legacy and a native class in extended mode; in `api/tests` only tests marked `@pytest.mark.workbook_golden` run legacy. A new test that compares with a workbook golden must pin legacy, anything else stays extended.
- **Typed stats include the equipped artifacts** (user decision 2026-11-25: "when an artifact is equipped it means it is already in your stats": the preset page numbers contain every equipped artifact's bonus).  Engine input
  `typed_includes_artifacts` (optional boolean outside the schema fields, like `artifacts`; **engine default False** = the workbook convention, so every workbook-pinned golden stays bit-exact; **the API fills it True** when a request omits it:
  `api/validation.py`).  True = `engine/typed_artifacts.py::strip` (called once, in `ModelBase.__init__`; `sensitivity._Base` and `cubes.pricing_from_sensitivity` strip once and clear the flag) derives the character WITHOUT the equipped artifacts'
  effects from the typed values - the exact inverse of how each effect composes into its typed stat: additive buckets subtract, Final Damage / Hexagon Damage divide, Arwen's Glass Shoes subtract from Summoning Time, Rainbow Snail Shell + Ring of
  Cycles jointly from Crit Rate (the ring's mode follows the base value) - and the unchanged pipeline adds them back live; equip toggles are what-ifs on that base.  A typed value below an effect clamps at 0 with
  `artifacts.typed.notes` `typed_below_artifact:<id>`.  Artifacts without a typed counterpart (Chalice, Fire Flower, Peach Tree, Silver Pendant, Soul Contract, Contract of Darkness, the baked-in and no-effect ones) are untouched.  A NEW live artifact
  with a typed counterpart needs a row in `typed_artifacts.ADD_ROWS` / `FACTOR_ROWS` (`tests/golden/test_typed_includes_artifacts.py` fails otherwise), and a class that composes an artifact bucket differently needs
  `TYPED_DAMAGE_COMPOSITION`-style data on its `_Model`.  Tests that compare with a workbook golden pass nothing (engine default False); API tests that do must send `typed_includes_artifacts: false`.  Attack% artifacts are NOT stripped (their Attack% stacks with the buffs in its own bucket, unrelated to the preset page ATTACK %; user, 2026-11-26).  Seven during-the-fight artifacts (Hexagon, Charm, Candle, Horn Flute, Old Music Box, Rainbow Snail Shell, Ring of Cycles) are also NOT stripped (`STRIP_EXEMPT`; user, 2026-11-26).  Limits (time-averaged
  effects, Ring of Cycles window): KNOWN_GAPS "Typed stats include the equipped artifacts".
- **Publish gate** (a class under development must exist in the repo and be tested but NOT reach the live site): an engine class module may export `PUBLISHED` (bool); a missing attribute means
  published, so the 13 shipped classes have none. A NEW class starts with `PUBLISHED = False` in `engine/classes/<id>.py` and flips to `True` (or the line is deleted) ONLY after the user has confirmed the
  skill scaling. Effects: `api.registry.discover()` hides it (not in `/api/classes`, every route 404 `unknown class`) unless `MSI_INCLUDE_UNPUBLISHED=1`; `tests/run_all.py` exports that variable to every
  subprocess (`child_env`) and `api/tests/conftest.py` does a `setdefault`, so it is still tested (engine goldens, `test_engine_native.py`, `test_<id>_*.py`, the generic API tests); its snapshot is OPTIONAL
  (`registry.skipped_jobs()`: the job is skipped with the note "unpublished: no snapshot required" until `<id>_snapshot.json` exists, then it is compared like any other; a PUBLISHED native class
  REQUIRES it); `web/scripts/gen_fixtures.py` writes fixtures for published classes only (`--include-unpublished` for a local preview); `engine.published_classes()` (not `engine.CLASSES`, the full list of
  known ids) is what `deploy/redeploy.sh` expects the live API to list; `deploy/deploy_api.sh` / `redeploy.sh` never forward `MSI_INCLUDE_UNPUBLISHED` to Cloud Run. Tests: `api/tests/test_publish_gate.py`,
  `tests/golden/test_publish_gate.py`.
- **Adding an engine-native class** (no workbook / builder / verify script / workbook goldens: the Cygnus classes, `dawn_warrior` first; the first 12 classes are the workbook-verified ones):
  0. Start the class module with `PUBLISHED = False` (publish gate above); nothing of it reaches the live site until step 6.
  1. Write `engine/data/<id>.py` (`UNLOCK_LEVEL`, skill and mastery tables - the level sweep reads its thresholds from them), `engine/classes/<id>.py` (`CLASS_ID`, `CLASS_NAME`, `compute/defaults/schema`
     through `classapi.make`) and `engine/sens_specs/<id>.py` (without a spec the stat values AND the cube / equipment / potential tabs are off: `test_engine_native.py` and the API tests fail).
  2. Register the class in `engine/__init__.py` CLASSES, `engine/sens_specs/__init__.py` CLASS_IDS and `api/registry.py` FAMILIES (+ the SENSITIVITY_CLASSES fallback). `tests/golden/registry.py` needs
     NOTHING: every `engine/classes/<id>.py` that is not one of the 12 workbook classes is discovered as engine-native (`registry.NATIVE`; `MSI_NATIVE_CLASSES=hero` lets a workbook class stand in for a test).
  3. The independent check is the user's in-game text: `tests/golden/test_<id>_displayed.py` (any `test_<id>_*.py` is a global script of the full run and one of the class's own jobs under `--class <id>`).
  4. Pin it: `python3 tests/golden/update_goldens.py --create --class <id> --reason "..."` writes `tests/golden/<id>_snapshot.json` from the CURRENT engine (generic case matrix from the class's schema + data module:
     10 content types x stat sets x companion on/off, level sweep at every unlock / mastery threshold, all artifacts, 2-5 slots, sensitivity runs, cube / equipment / potential pricing; < 3 MB; logged as
     "engine-native snapshot: pins the engine, no independent source"). After an ON-PURPOSE model change: `update_goldens.py --class <id>` (dry-run diff), review, `--write --reason "..."`.
  5. `python3 tests/run_all.py --class <id>` runs `test_snapshots.py` + `test_engine_native.py` (equip-toggle direction invariance, Final Damage +1% exact, hooks are no-ops, API shape, no-DPS-effect artifacts, content sweep,
     LEVEL SWEEP 1-200 that flags every DPS decrease; an understood one goes into `tests/golden/native_level_allowlist.json` with a reason, a stale entry fails) + its API tests. Then regenerate the web fixtures
     (`.venv/bin/python web/scripts/gen_fixtures.py`; sample inputs come from `tests/golden/snapshot_common.py::sample_inputs`, no golden needed), check `python3 web/scripts/gen_xlsx_map.py --check` (it skips a class
     without a builder; the Excel import says "No Excel layout is known for this class" and does not list it) and run the full `python3 tests/run_all.py`.
  6. PUBLISHING (only after the user confirmed the skill scaling in game): flip `PUBLISHED = True` (or delete the line), run `update_goldens.py --create --class <id> --reason "..."` (the snapshot is now required),
     regenerate the fixtures with `web/scripts/gen_fixtures.py` (published classes only; use `--include-unpublished` beforehand if you want to preview them locally), run the full `tests/run_all.py`, then
     `deploy/redeploy.sh` (it expects `engine.published_classes()` classes live).
- **Breakthrough weights from the goal progress** (2026-12-24, `engine/common/goals.py`, KNOWN_GAPS "Breakthrough weights from the goal progress"; owner 2026-12-23: "our math should do it on its own"): the Boss/Normal Emphasis no longer applies to Chapter Breakthrough
  (`INPUT_APPLICABLE_CONTENT_TYPES["boss_normal_weight_choice"] = ["Hero Dungeon"]`: the API / saved profiles / Excel import accept the old value and ignore it like any inapplicable field; the frozen workbooks keep it: `factors.legacy_clamp_enabled()`).
  The two goals are "clear the pack" (every normal monster dies, none escapes) and "kill the boss"; the progress `p_k` of each = the share of the baseline's own damage the replay needs to just reach it (`1 / m*`, found by bisection on `rush_replay.simulate(scale=...)`, ~10 replays of
  12 ms per goal, uncapped by HP so it can exceed 100 %), every goal is extended by 20 % (`MARGIN` 1.2), and `weight_k` is proportional to the distance left to it: `w_normal = (1.2 - p_n)+ / ((1.2 - p_n)+ + (1.2 - p_b)+)` (90 % / 75 % -> 40 : 60; a goal at 100 % keeps weight 20, at >= 120 % weight 0
  but never below the 2 % `FLOOR`, so Breakthrough never reads as a single-branch content; both met -> equal).  **One pair per character, computed ONCE, no circularity**: from the PLAIN rotation (no placement: it is ranked by the weights; the MP potion is the constant rule),
  memoised on the character (`goals.character_of`: no plan / what-if keys), carried as the engine input `_goal` (a `goals.Goal`) by `goals.attach` - `ModelBase.__init__`, `placement.choose_hold` and `sensitivity._choose_plan` all call it, so every build of the character
  (search candidates, Sensitivity blocks, what-if baselines through `typed_inputs`, cubes / equipment pricing) reads `Content.normal_weight = goal.weight`: placement `branch_weight` / `objective`, `weighted_ratio`, `growth_summon`, `plan_vs_plain`, `result["weights"]` stay as they were.
  **A NEW path that builds a model from changed inputs must carry `_goal`** (or start from `base.inputs`), never derive its own weights (`tests/golden/test_goal_weights.py` counts derivations).  No replay data (chapter < 20, a stage the HP tables lack, Average mode): EQUAL weights and a `result["notes"]` line; `result["goals"]` carries the two
  progresses.  When NO plan clears and neither goal is met, `rush_replay.fastest_clear` ranks the plans by `goals.need_weighted_progress` (`sum_k w_k min(1.2, p_k)`) instead of the fixed-order tuple (all plans equally far: the tuple decides, as before).  **The replay's targeting (2026-12-24, KNOWN_GAPS "Breakthrough replay: survivors first")**: after the boss spawns the SURVIVORS stay the target (one escape fails the run): ordinary attacks aim at the leader and hit the boss only when a known area covers him and his place in the line is within the cap (an unknown area: only when no normal is ahead of him), the player's CAST stun skills (`DATA.PLAYER_STUN` typ `cast`, through `timeline.stuns`, never by name) jump to the boss and back at once, the companion hits the line (its boss-phase contacts carry the normal AND the boss damage: `boss_ally_n`); the first hit on the boss (`outcome["boss_first_ms"]`, `boss_hits`) is an outcome and the goal progress `p_boss` reads it.
- **Shared character pool** (2026-12-21, `api/pool.py`, `api/hint.py`, `engine/common/memokey.py`, KNOWN_GAPS "Shared character pool"; owner: "ONE pool of information shared across the different tabs"): a character's `stats` rows are made ONCE and read by the Stat values stream /
  plain call, `/cubes/prepare`, the cube pricing, Equipment compare and Artifact potentials, whichever comes first (single flight; a second stream follows a running one; `MSI_POOL_ENTRIES=0` = the old per-endpoint behaviour, what the A/B tests compare with).  The pool key is the class + cleaned
  inputs WITHOUT `engine.common.memokey.NON_MODEL_KEYS` (`artifact_stars`, `artifact_lines`, `companion_levels`, `companion_potential_lines_pct`, `mp_pct_potentials`: keys only the Sensitivity / Cubes layers read) + the Max MP % total; the placement search memo uses the same canonical key.
  **A class model must never read a `NON_MODEL_KEYS` key** (`tests/golden/test_pool_memo.py` scans for it); a NEW tab extra that moves a stat row belongs in the pool key, one that does not belongs in `NON_MODEL_KEYS` (and `web/src/lib/poolStore.ts` `TAB_EXTRA_KEYS`).  Cross-instance: the answers carry a signed hint (`pool`,
  HMAC with `MSI_POOL_SECRET`, bound to the character the server computes) that the web returns as `pool_hint`; never trust unsigned client numbers.  The web reads one store (`lib/poolStore.ts`) and Equipment compare / Artifact potentials show the stat-values progress first.  Tests that stub the API's
  producer patch `ClassEntry.sensitivity_iter` (not `sensitivity`).
- **Value-window placement** (2026-12-17, `engine/common/placement.py`, KNOWN_GAPS "Value-window placement"): the timed rotation may DELAY any non-basic, non-buff attack cast to where its impacts are worth the most (stun / knockdown
  windows of the boss AND of the pack / duel opponent, boss on the field, Infinity / Hexagon / Charm / buff windows - read off the model's own `impact_weight`, not named) and a BUFF cast so that its window covers a knockdown / stun window.  A plan is
  scored by `placement.objective` = the time-weighted blend of the boss and normal branches' RELATIVE growth over the plain rotation (like Sensitivity, bug 9: a cast on the boss and in the pack weigh alike with 'Equal'), NOT by Total DPS (the dollar
  blend, which can fall while the objective rises); a plan is kept only when the full model's objective rises (never below the plain rotation; the climbs <= 60 full-model evaluations, memoised, reused by Sensitivity / cubes / equipment).  PvP never waits: its
  cast ORDER (priority of the non-buff attack skills) is searched (<= 40 evaluations).  Skills are castable on demand (auto / manual is the player's choice), there is no auto-cast limit.  The internal input `timeline_hold` = tuple of `(skill id, cast
  number, earliest start ms, reason)` entries plus at most one `("order", ids)`; `result["timeline"]["placement"]` / `["cast_order"]` / `["pack_stun_events"]` carry the notes.  Average mode and Chapter Hunt hold nothing.  A test that compares a Sensitivity /
  artifact row with a plain recomputation or reproduces an OBSERVED run must pin `timeline_hold=()` (the rows are what-ifs on the fixed plan).
  **Per-skill scheduler** (2026-12-17, `engine/common/schedule.py`, KNOWN_GAPS "Per-skill scheduler"; owner: "each skill optimises for itself, basic attacks fill the blanks"): after the climbs `placement._choose` runs `schedule.improve` from the best plan: every placeable
  skill gets a value curve (its own scored rows on the model's `impact_weight` curves, averaged over the one-basic-attack drift of a floor), a cooldown-spaced DP finds its best cast chain, the chains are placed on ONE action timeline (the lower-value cast takes its next free slot; self-buffs and the
  Chapter Breakthrough's stunning skills are fixed blocks), the schedule is realised by `timeline_hold` floors on EVERY scheduled cast (the other skills stay pinned: nothing takes a freed slot) through the unchanged rotation (cooldown, animation lock, MP, the constant potion rule), and the full model judges
  (best of the first round's <= 6 proposals, then first-improvement; <= `placement.SCHED_BUILDS` = 7 evaluations; adopted only when the objective rises).  Rules: a skill it places keeps its value-bearing casts, no proposal ADDS a cast whose first scored hit lands in the last 0.5 s of the fight.  Matrix (448 cases):
  better in 119, equal in 329, lower in 0, +0.22 points on average; FP Mage worst search +31 % (the knobs `SCHED_KEEP` / `SCHED_ROUNDS` / `LATER_KEEP` / `SCHED_BUILDS` trade quality for time).  (The potion is no search any more: the constant rule, below.)
  `placement.SCHEDULER = False` switches it off (measurement); `tests/golden/test_schedule.py` pins the owner setup (Meteor #1 after the first Maelstrom, #2 after the last), never-below-the-climbs, legality, determinism, bounds and the attack-speed / Total MP smoothness of the owner's profile.
- **Placement pipeline** (2026-12-22, `engine/common/pipeline.py`, KNOWN_GAPS "Placement pipeline"; owner: "attacks first, buffs second, then polish"): the production search (`placement.DEFAULT_VARIANT` = "v4"; `placement.VARIANTS` v0 .. v3 / v4n and `with placement.variant("v0"):` / env `MSI_PLACEMENT_VARIANT` switch it for tests and
  measurements; the memoised plans are keyed by the variant) runs the climbs + the scheduler (V0) AND the pipeline from the plain rotation, sends the better plan (both within `DUAL_MARGIN` = 5 %) through the Old Music Box passes and the companion timing, searches the cast ORDER (a duel always; any other timed content when it
  raises the objective by `ORDER_MIN_GAIN` = 0.3 %: the Cast Planner lists it) and closes with the pipeline's local moves.  The pipeline: (S1/S2) every placeable skill's cast chain by the scheduler's dynamic programme on NET values (hits minus the basic attacks the animation replaces) over the windows we do not control with the self-buffs left out of the
  weights, a cast may be skipped for a stronger timing, each cast slides to the MIDDLE of its plateau; (S3) each self-buff's chain by a dynamic programme over the damage already placed (`window_gain`); (S1') the scheduler again on the true curves; (S4) bounded +-1 / +-2 slot moves ranked by a robust estimate, a cascade across a window edge repaired together with the move,
  then margins (a burst cast kept >= 0.5 s from a cliff when that costs < 0.2 %); after the closing polish the ANCHORING SWEEP (2026-12-23, `engine/common/anchors.py`, KNOWN_GAPS "Anchoring sweep"): every placeable attack skill's every cast tried at the start (and in a wide window the middle) of the strongest windows of its OWN value curve, chosen by absolute value, each judged alone by the full model with a cascade repair of the skills it shifts, best promised gain first (`ANCHOR_BUILDS` = 36).  Never below V0 by the objective (matrix of 148 cases).  (The chip search of 2026-12-23, short climbs under the other potion rotations, is gone with the potion search: KNOWN_GAPS "Constant MP potion rule 2026-12-24".)  After the main search the FULL-MODEL SUMMON PASS (`placement._summon_pass`, KNOWN_GAPS "Full-model summon pass"): each distinct candidate summon moment of the companion (6 / 20 / 40 / 60 s, the fight-end one) is judged by a full build through the hold tag `MUSIC_SUMMON` - honoured for ANY companion, not only with the Old Music Box - and a companion that changes the leader's rotation also gets one cast moved to its summon (`support_pass`); skipped in a duel / World Boss / with a pinned summon / for single-branch contents with a companion that keeps the rotation; <= 6 candidate builds, never below the incumbent (`SUMMON_PASS` / `SUMMON_ALIGN` switch it off).  The LAST stage of `choose_hold` is the CLOSING PINNED SWEEP (`placement._pinned`, 2026-12-23, KNOWN_GAPS "Pinned moves, chains, field skills"; owner: "each skill is placed individually - moving Meteor puts a basic attack in its old slot"): the anchoring sweep once more from the final plan, every move as a PINNED move (`_Search.moved`: every other non-basic cast is held at its start by a `timeline.Pin` floor - hold entry = 5-tuple `(skill, n, ms, reason, "pin")`, waited for only by a basic attack that would run past it, never blocking a ready lower-priority skill - so the freed slot takes a basic attack, not the next ready skill; without pins Mist Eruption fell 57 % when only Meteor's floor moved), moves past a skill's cooldown neighbour (the chain: Meteor #1 in the first Blaze stun puts #2 in the last one) and a FIELD SCAN of the casts behind a row only a full build sees (class attribute `FIELD_ROWS`: FP Mage Mist Eruption <- Poison Mist / Flame Haze).  It is the LAST stage on purpose (inside `_choose` it left 4 of 148 matrix cases below main after the chip search / summon pass of that day), is accepted only when it scores higher (never below the plan before it; `PINS` = False is main exactly), and its result is one more candidate of `choose_clear`.  `PIN_ROUNDS` (default 1; 2 / 3 rounds pay more - matrix +0.5 % (owner) / +0.13 % (classes), the owner's Breakthrough profile +2.3 / +3.8 points - but make the plan sharper: a Stat values row can read negative) is an owner decision.  **Breakthrough chapter >= 20 is the one exception to 'never below V0 by the weighted objective'** (owner-level design of the Codex replay branch, docs/combat/breakthrough.md "Rotation selection and limits"): `placement._choose` / `choose_hold` end with `rush_replay.choose_clear`, which takes the plan with the quickest projected full CLEAR (boss dead, no normal escaped) among the polished candidate, the finalists, the natural rotation and the compact opener, else the replay-ranked rule (more normal kills, fewer escapes, more normal HP removed), else the weighted winner; the weighted objective of that plan can be several percent below V0's (the replay is judged by the CLEAR, never by Total DPS).  Tests that pin a Breakthrough plan of chapter >= 20 under the default variant re-derive their pins from that rule; the v0-pinned tests do not see the replay.    **THE OBJECTIVE, NOT TOTAL DPS, DECIDES EVERYTHING IN THE SEARCH - an absolute rule (owner, 2026-12-23: Total DPS, the dollar blend of the two branches, is a meaningless number):** no plan, variant, pipeline stage, potion, summon, order or sweep move is accepted or ranked by `total_dps`, there is no guard on it (`BLENDED_GUARD` was removed), `total_dps` is only an internal result field.  Reports of a search change give boss DPS, normal DPS and the weighted objective per case, never Total DPS as a verdict.  A test that exercises the V0 components pins
  `PLACEMENT_VARIANT = factor_mode.pin_variant("v0")` (`test_schedule.py`, `test_placement_windows.py`, the two Attack Speed reference scripts); a test that pins a number of the production search re-pins it when the search improves (a better plan is not a model change: say so).  `MAX_EVALUATIONS` is the sum of the stages' budgets.
- **Streamed stat values** (2026-12-21, `engine/sensitivity.py::run_iter`, KNOWN_GAPS "Streamed stat values"): the stat tables are produced INCREMENTALLY - `run_iter(class_module, inputs, which)` yields `(part, kind, payload)` events (`plan` with every row's key / label / estimated cost first, `base` once the character is built, `row` per finished row, `part` per complete part, `done`), cheap rows first (the heavy probes - cooldown decrease, skill levels, Max MP - last; Attack Speed is a cheap row since the analytic stack, 2026-12-22), and `run` IS that stream in table order (`assemble`), so the rows are bit-identical in any order (`tests/golden/test_sensitivity_stream.py`).  `POST .../sensitivity?stream=1` (and `.../cubes/prepare`, the cube pricing build) answer NDJSON through the sensitivity pool (inactivity guard `MSI_SENS_TIMEOUT_S` + hard cap 4 x, client abort cancels before the next row, finished streams fill the same result cache); the web `SensitivityLoader` keeps `loaded` (COMPLETE parts) apart from `inFlight` (rows so far) and never discards what arrived.  A NEW row of a table = a `cost` in `_plan` and a function in `run_iter`, nothing else; the progress UI shows counts only (DPS display rule).
- **Performance memos, the profile harness and the warm start through a signed plan hint** (2026-12-24, `docs/performance_2026-12-24.md`, KNOWN_GAPS "Performance 2026-12-24"; owner: "cut it to 20-30 % of the current run times ... steady state performance must improve", preferably without taking from accuracy):
  every memo is BIT-IDENTICAL (the warm start below is the one item that is not accuracy-neutral) - a pure memo keyed by VALUE (never by `id()`), BOUNDED (the bound is stated in its docstring: the API container has 512 MiB), with an equivalence test against the plain computation
  (`tests/golden/test_strip_probe.py`, `test_motion_memo.py`, `test_search_memo.py`); a NEW memo needs both.  What exists: `typed_artifacts.strip` reads the four plan-free effect rows from a probe built WITHOUT the placement search (a NEW non-exempt row with a typed
  counterpart must be listed in `PLAN_FREE_ROWS` only after checking that it does not read the plan or the goal weights, else it keeps the full probe); `placement.choose_hold`'s memo key ignores an empty hold; `wave_memo` (`Motion.target` per motion value + instant, replay rows sorted per wave), `persistent.wall_ticks`, `anchors.candidates` (on the `_Search`), `_Search.gain` / `_Curves.at`.  The WARM START (`engine/common/warm.py`, `engine/common/macro.py`, `engine/plan_hint.py`, `placement._warm`; owner: "the point of the plan is the MACRO structure - Meteor #1 / #2 inside the two
  companion stun windows, cast Ifrit with about 31 s left; moving 0.5 s inside a window means nothing") starts a changed character's placement search from the plan of a NEIGHBOUR character: same structure (everything that is not a plain number, hashed; `level` and `total_mp` are
  structure), numbers within `MAX_CHANGE`, the plan evaluated at the new character has the SAME MACRO SIGNATURE (`macro.signature`: for every non-basic cast the window it lands in - KO / stun events of boss and pack, Horn Flute / Music Box / Charm / Hexagon / Candle / Ring steps, boss on the field,
  a 5 s time-left bucket when no window applies; read from the model's own `probe`, not from skill names; self-buff spans are NOT part of it, `BUFF_COVERAGE = "off"`) and still scores >= `FIT` (0.99) of its old gain; the repair (<= 12 + 12 builds) may only make moves that keep the signature (`macro.Gate`).  Else the full search runs.
  **The neighbour comes from a SIGNED PLAN HINT, never from server memory**: `compute` is a pure function of (inputs, optional hint).  The API (`api/hint.py` `issue_plan` / `verify_plan`, `MSI_POOL_SECRET`, bound to class + content + structure + revision) returns `plan_hint` with every compute, the web
  (`lib/poolStore.ts` `plans`, per profile + content, `api.ts`) sends it back with the next compute AND with every tab request; the API injects a VERIFIED state as the hidden engine input `_plan_hint` (an unsigned / foreign / invalid hint is ignored = the full search); an EXACT hint (same structure and numbers) pins the
  plan (this is how Stat values / cubes / equipment price the plan of the DISPLAYED compute), a non-exact one is the warm start - EXCEPT for the cheap contents (`warm.CHEAP_CONTENTS` = Weapon / EXP / Equipment / Enhancement Dungeon, owner 2026-12-24: cold compute <= 4 s CPU, measured by `tests/perf/content_cost.py`), whose non-exact hints `placement.choose_hold` drops (the plain search, bit-identical).  `_plan_hint` is part of `clean`, so the pool key, the result caches and the engine memos tell two plans of the same inputs apart; the plan hint carries no potion (a state issued before 2026-12-24 has one: accepted, ignored).  NO hint = today's behaviour,
  bit-identical.  The in-process store (`MSI_WARM_START=1` / `warm.ENABLED`, default OFF) is a measurement switch only (`tests/perf/warm_matrix.py`).  A rule change of the signature / FIT needs a new matrix.  Measure with CPU seconds (`time.process_time`; the machine is shared) through `tests/perf/profile_compute.py` / `stages.py`; never time a change by one wall-clock run.
- **Skill Level rows never read negative** (owner, 2026-12-23): a level raises every skill's MP cost, so in an MP-starved rotation it can make the caster cast fewer skills; the Stat values rows of skill levels with a Total MP entered are floored at the no-change value (`_level_average`: gain 0, 100 %, `units_per_1pct` None) and the pricing of skill-level lines the same way (the `skill_lvl_all` smoothed curve is the running maximum of its knots; `equipment_exact` floors a skill-level line's gain at 0) - an MP-starved caster would not take the level.  KNOWN_GAPS "Skill Level rows at a low Total MP read 0".
- **Skill Cooldown Decrease is read off the plan** (2026-12-24, `engine/common/cooldown_chains.py` + `_Base.cooldown_block`, KNOWN_GAPS "Cooldown Decrease read off the plan"; owner: "we just need a smarter model for cooldowns"): the Stat values row, the CDR milestone table and the cube / equipment knots above the typed total (`line_pricing.LineRunner._knot_run`) are NOT a probe of the plan at the changed stat any more: per skill (every other cast pinned where the plan has it) the chains a shorter cooldown opens - one more cast inside the fight frame, a cast started earlier, fewer casts in better windows, a buff recast earlier - are PROPOSED from the placement's own value curves and each proposal is PLAYED by the model (one build) and counts only when it beats the same schedule without it; the closed-form part is read from the baseline schedule replayed at the new cooldown (negative = the model's inconsistency, left out).  Never below 100 by construction, no placement search, the baseline potion; totals below the baseline's own, PvP, Chapter Hunt and Average mode keep `never_worse_block` / the plain probe.  The rule below still serves every other row.
- **Stat rows that can only help** (2026-12-24, `engine/sensitivity.py` `NEVER_WORSE_KEYS` / `_Base.never_worse_block` / `placement.replay_pinned`, KNOWN_GAPS "Stat rows that can only help"; owner: "decreasing cooldown can only benefit us, as we could always delay casting back to the previous value"): the Stat values row of Skill Cooldown Decrease, Buff Duration, Companion Summoning Time, the Max MP probes (and the skill-level probes that read < 100; for a mage priced by `mp_pressure.economy`, 2026-12-25, these two are the analytic MP price instead: no probe, no never-worse candidates) is the BETTER, by the weighted objective, of the probe (the baseline PLAN played at the changed stat: its floors do not hold every cast, so a cast that is ready earlier moves earlier and the rest follows, -1.49 % on the owner's Breakthrough 40-2) and the BASELINE SCHEDULE REPLAYED (every cast and basic attack `timeline.Pin`ned at its baseline start, one more build; a stat a pinned schedule cannot feel - the cooldown - also has the baseline itself as a candidate).  A NEW stat row that can only help belongs in `NEVER_WORSE_KEYS` (and `SCHEDULE_BLIND_KEYS` / `OWN_COMPANION_KEYS` where those apply); a row is never floored with `max(100, x)`, and a test that reproduces a plain probe must call `block_rel`, not the row.  Tests: `tests/golden/test_never_worse_rows.py` (identity of the replay, 25-cell matrix, selection rule), `test_never_worse_owner.py`.
- **MP rows priced by analytic MP pressure** (2026-12-25, `engine/common/mp_pressure.py`, `_Base.block` / `_Base.mp_change`, KNOWN_GAPS "MP rows priced by analytic MP pressure 2026-12-25"; owner: "we don't want to neglect the MP cost, but averaging everything isn't correct here ... only BASIC ATTACKS lose the buff"; SUPERSEDES the
  carried-plan MP rows of "MP-aware rotation" 2026-12-24 for the characters it applies to): for a mage with a Total MP in a TIMED fight (Element Amplification, no Icy Soul Rock, no Bishop pulse, not the workbook semantics: `mp_pressure.economy(base)`, else None and the old pricing stays) the value of a stat that changes the MP economy is the
  DAMAGE it brings (a model run with every cast's cost and MP Eater's recovery frozen at the baseline's skill levels, `_sens["mp_cost_levels"]`; a pool change has no damage side and builds no model) times the MP it costs, priced on the PLAN's own events: the plan's pool trace is rescaled (`pool' = C' - rho (C - pool)`, `rho` = the new net drain per cycle over the old
  from the plan's own casts at the new costs) so Element Amplification's line slides along it, and the damage events of `model.impact_samples` below it lose `fd / (100 + fd)`; MP Eater's dice (sd = amount x sqrt(chance (1 - chance)) x sqrt(attack casts since the potion), ~900 MP at the end of a cycle) make the loss
  a smooth monotone function of Total MP.  **THE RULE (owner, 2026-12-25): 'assume burst skills are placed in the right window by the plan, price procs, DoT and basic attacks'** - the basic attack's hits, the PROCS (rows of no cast: Ignite, Elemental Drain, Meteor proc) and the DoT / summon TICKS (rows the model computes as periodic ticks, `model.periodic_counts`, a burst skill's own DoT row and Ifrit included) pay;
  the BURSTS of a cooldown skill's cast never pay (`mp_pressure.burst_rows(model)`, unverified assumption): its DIRECT HITS and the field / delayed row the class links to it (`model.FIELD_ROWS`, the placement's own link: FP Mage's Mist Eruption <- Poison Mist / Flame Haze, 'the second burst of Poison Mist'; another class's delayed field burst follows by listing its row there), classified from the model's data (the cast table's `basic` flag and cooldown, `timeline.SOURCES`, `periodic_counts`, `FIELD_ROWS`), never by skill name.  One function for everything: `_Base.block` multiplies the damage-side block of a skill-level or Max MP what-if by `Economy.factors` (Stat values rows of the levels
  and Max MP flat / %, cube lines, Equipment compare, Artifact potentials), the Attack Speed stack adds `Economy.speed_eps`.  The opening (before the first potion) keeps the plan's own state.  **STARVED POOL (owner, 2026-12-25: 'only remove BASIC ATTACKS when we're out of MP; no need to think about what happens when we delay skill casting')**: skills are cast exactly as the plan has them; per potion cycle the pool pays `(C + regen + MP Eater's recovery of the skill casts - their cost) / (a basic attack's MP - its own MP Eater recovery)` basic attacks, the unlimited-MP rotation of the plan wants `nref`, the cycle casts `E[min(wanted, affordable)]` (the dice: smooth, exactly `wanted` once 8 sd funded); a change of costs / pool / cast speed changes that count and the DPS moves by the basic attacks gained or lost - the Basic Attack row by `change / the plan's basic casts`, the procs (`proc_rows`) by `change / its attack casts`, nothing else; combined with the line for the basics that are cast (`Economy._starve`, `_basic_counts`).  A funded pool reads exactly the line's price.  Not priced: the burst hits (above), MP Eater's +7 % Attack Speed below the line, skills that wait for MP (the plain rotation delays them), the companion, the plan's own adaptation (an upper bound of the loss of a plan that keeps its cast times).
  Unlimited MP and Average mode are bit-identical (digests of the rows without the two Max MP rows; the Max MP % row at 99,999,999 reads None instead of a 1e-12 residue).  `Economy(..., exclude=())` prices every event (tests / measurements); there is no global switch.
  **Cubes and Equipment compare price SKILL-LEVEL lines as if the MP were unlimited** (owner, 2026-12-25: 'we don't want the user to think he has a bad roll when he just has MP problems to fix'): `LineRunner._run` passes `free_levels=True` (`_Base.block(..., free_levels=True)`: the levels of the what-if carry NO MP price - the baseline's cost economy frozen for every class with a Total MP, `timeline.cost_levels`, also in the Chapter Hunt steady state), the Stat values level rows keep the MP price and carry the damage-only gain as the additive row field `dps_gain_mp_free` (`cubes.sweep_rates` reads it for the level keys); Max MP % lines, Attack Speed lines and every other stat keep their normal prices (whether Attack Speed lines should also ignore MP is an open owner question); the Artifact potentials have no skill-level stat.  Answers carry the additive `skill_level_pricing: "unlimited_mp"` (a Total MP is entered; `LineRunner.skill_level_pricing`) and the web says it under the Cubes / Equipment compare result (`web/src/lib/dpsView.ts` `skillLevelNote`, Help text).
  Everything else keeps the carried-plan probes of 2026-12-24: `timeline.rotate(pin_slack=)` / `sensitivity.PROBE_PIN_SLACK` = 0.25 (a probe of Buff Duration / summon time / any character without the price is also played with a basic attack allowed to run a quarter of its length past a pinned cast; only for a move UP of the stat), the deferral rule `MP_DEFER` was DELETED on 2026-12-25.
  **MONOTONE ENVELOPE OVER THE POOL** (owner, 2026-12-25: 'once a level costs more than it brings it reads 0 and stays 0 at smaller pools'; the value of a level may never RISE as the pool FALLS): the Stat values rows of the skill levels (1st / 2nd / 3rd / 4th / All) AND of Attack Speed (the same artifact; NOT the two Max MP rows) are `min(raw gain(P), raw gain read at every larger pool P' up to the character's funded edge)` per level key, on a pool grid of 1.5 % of Total MP (>= 100 MP) steps with the cheap analytic price (`sensitivity._level_envelope` / `_smoothed_average`, `Economy.pool_grid` / `funded`, `mp_pressure.FUNDED_TOL`, `StatSmoother.growth(.., pool)`; no model build, 5 - 15 ms a row, 0 ms at a funded pool: the grid is EMPTY from the funded edge up, so those numbers are bit-identical, `sensitivity.ENVELOPE = False` = the raw rows).  The cube / Equipment compare Attack Speed lines keep the MP-aware price at the typed pool and the skill-level lines stay priced as if the MP were unlimited.  A pool's own baseline plan still differs from its neighbour's (named plan noise, <= 7.5 % in the tables; the 1st / 2nd / 3rd job rows carry no MP price to flatten).
  Tests: `tests/golden/test_mp_pressure.py`, `tests/golden/test_mp_aware_rotation.py`.
- **Constant MP potion rule** (2026-12-24, `engine/common/timeline.py` `trigger_for` / `potion_rule` / `potion_trigger`, KNOWN_GAPS "Constant MP potion rule 2026-12-24"; owner: "FUCK NO, let's get rid of that [the potion search]. Every class should just have a constant value ... you take your first potion when you go below where you're doing max damage ... everything after that we just take the 12 sec cooldown for the potion, that's it ... Don't give the player an option to try to calculate it"):
  the MP potion is a deterministic function of the character, NEVER searched and never an input (no UI option, no "find best" button).  FIRST potion at the first once-per-second poll with the pool at / below the trigger: Icy Soul Rock equipped (also as an equip what-if: the same function sees `_sens["eq"]`) 70 %; else a class with an MP-related
  gain (`mp_gain_marks`: the mages' `MP_RULES` marks - Element Amplification, MP Eater's Attack Speed mastery, both 35 % with their unlock levels - a data module's `MP_GAINS = ((unlock level, MP %), ...)`, Blaze Wizard's Controlled Burn / Liberated Magic, and - whatever the class - the Bishop COMPANION's 50 % pulse mark while the model builds it, `inputs["_bishop"]` / `timeline.bishop_pulse_active`, owner 2026-12-25) its HIGHEST mark rounded UP to the next 10 % ABOVE it (35 -> 40, 50 -> 60: a mage with a Bishop companion drinks at 60 %, Icy Soul Rock stays 70); else 10 %, or the dearest cast
  of the rotation (the model's own cost at the character's levels) as a share of Total MP rounded up to the next 10 % when that is more than 10 %.  EVERY later potion is drunk as soon as the 12 s cooldown is over and the pool is not full (no MP threshold).  Total MP unlimited (0) = no potion, bit-identical.  The `Timeline` derives its trigger from its own
  character (`potion_threshold` / `potion_reason`; `rotate_with_potion` REQUIRES the threshold the caller hands down - there is no fallback search), so a Sensitivity block with more MP / other levels / an artifact toggle, the Max MP sweet-spot search (each candidate pool its own trigger) and the Chapter Hunt steady state play the rule at THEIR character with nothing carried.
  Removed: `engine/common/potion.py` (the search, its memo, `TimelineOnly`), the chip search, the re-choice after a hold, in the summon / pinned passes, in `smoothing` / `line_pricing` knots, in the Sensitivity blocks (`rechoose`, `local`, `RECHOOSE_KEYS`) and the input / hint carrier `timeline_potion` (an old input or plan hint that carries it is accepted and ignored; `tests/golden/test_potion_rule.py` greps engine / api / web for every name of the search).
  A NEW class with an MP-conditional gain needs its marks in its data module; a model change of the rule = `trigger_for` + `tests/golden/test_potion_rule.py` TABLE.  Tests: `tests/golden/test_potion_rule.py`.
- **Patch 2026-11-26 (Job Balance + Artifacts)**: applied in the ENGINE only (the workbooks are frozen); every changed number is named in `tests/golden/test_patch_2026_11_26.py` and listed in KNOWN_GAPS "Patch
  2026-11-26" (incl. what was NOT modelled and why).  `tests/golden/patch_2026_11_26.py` holds the deliberate engine-vs-workbook differences the static workbook checks tolerate (passive bases, the Final Pact row,
  the extra toggle keys of the new artifacts); the artifacts the game added after the workbooks live in `engine/data/artifacts_extra.py` (merged by the footer that `gen_artifact_data.py` writes; the generated
  part still equals the builder, `WORKBOOK_ARTIFACT_LABELS` / `_RANK` / `_STAR_VALUES` are the workbook subset the builder comparisons use).  A new game-added artifact = rows in that file + the `Pre` / `Effects`
  wiring in `engine/artifacts.py` + a typed row (`typed_artifacts`) or a `NO_TYPED` entry + `EFFECTS` wording in `web/src/lib/artifacts.ts`; never hard-code the artifact count in a test (derive it from `AD.ARTIFACT_LABELS` / the schema).
- **Inputs principle** (owner, 2026-12-17): the app asks only for numbers the user can SEE on the in-game preset page (stats, levels, Total MP ...) plus plain choices (content, chapter / stage, companion); everything else
  the model must know.  Removed that day: Boss walk before stuns (`rush_walk`: 19 s spawn plus rounded approach from stage geometry, with a 1 s fallback),
  Icy Soul Rock MP band (`icy_mp`: always the simulated MP, Chapter Hunt = time-averaged steady-state stacks), Manual summon time (`timeline_summon`), Boss shield lifetime (`timeline_shield`, MISSING_DATA row 1) and the
  `timeline_mode` choice (a HIDDEN schema field, `"hidden": true`).  API requests / saved profiles that still carry the four removed keys are accepted and ignored (`api/validation.py` `REMOVED_KEYS`).  `timeline_summon` /
  `timeline_shield` are internal inputs used for plan replay, shield estimation and tests.  **Total MP is required in the app** (schema min 1, placeholder default `engine/data/mp_defaults.py`, a blank / 0 is replaced with a note in `result["notes"]`;
  the engine still reads 0 as unlimited for Average mode / goldens).  The LEGACY mode of `factors` (workbook goldens) also means "no walk-in" (Breakthrough 19 s + 20 s like the workbooks); production uses the stage approach time.
  The remaining non-preset inputs are listed in `MISSING_DATA.md` ("Inputs and overrides").
- **Blank numeric inputs**: the engine reads a missing/None value as 0 (an empty Excel cell; the goldens pin this) - the one exception is typed by the user: "Max Enemies In Range" blank/0
  uses the geometry estimate when available, otherwise the uncapped fallback (999). "0 enemies hit" was a bug (0 DPS in Chapter Hunt,
  ZeroDivisionError in Ice/Lightning Mage and Bishop). Do NOT put such a rule inside `engine/common/fight.py`: it changes the intermediate normal-branch numbers of boss content and
  breaks the goldens.
- **Equipment slots (cubes)**: `engine/cubes.py` has `WORKBOOK_CUBE_SLOTS` (the 15 of the frozen workbooks' PotentialCubes table) and `CUBE_SLOTS` = those + the engine-only `neck2` (Necklace 2, game update 2026-12-17; Final Damage % special line like the face accessory; always LAST so the first 15 rows keep their order). Workbook comparisons (builder roll table, `tests/golden/cubes_cases.py`, `gen_xlsx_map.py`, the Excel import / `gen_test_xlsx.py`) use the workbook subset (`cubeTables.workbookSlots`); everything else (API meta/validation, web, snapshots) iterates the full list - never hard-code a slot count in a test. A new slot the game adds later = a `SLOT_SPECIAL_BLOCKS` row + `ENGINE_ONLY_CUBE_SLOTS` + `SLOT_LABELS` in `api/features.py`.
- **Lines are priced by removal / replacement on the real model** (2026-12-17, KNOWN_GAPS "Lines priced by removal"): the typed stats contain every worn line; a worn line is worth f(typed) against f(typed - own), a roll f(typed - own + candidate) against f(typed) (`engine/cubes.py`
  lines mode = the default of `pricing_from_sensitivity(sens, inputs)`, `engine/line_pricing.py`; Equipment compare = `line_pricing.equipment_exact`).  Stats priced by `rate x value` are only the proven-linear ones; a NEW roll stat with a threshold / cap / dependent needs a curve (`LINE_MODEL_KEYS`).
  The workbook-derived `cubes_golden.json` still goes through `Pricing.from_dict` (rate / table pricing; the bug-13 crit-cap substitution lives only there).
- **Cubes: smoothed curves, base-state value, track choice, shared work** (2026-12-22, KNOWN_GAPS "Cubes: smoothed curves, base-state value, track choice, shared work (2026-12-22)"): in a fight with a cast / status timeline the stats whose DPS-vs-total curve zig-zags
  (Attack Speed, Skill Cooldown Decrease, Buff Duration, Max MP %, All Skill Level, Companion Summoning Time: `engine/smoothing.py` `SPECS`) are read off ONE smooth monotone curve per character built from a few model runs / placement searches (Attack Speed = the ANALYTIC stack of the AS-dependent rows of the typed plan, `smoothing.ANALYTIC`: per branch `slope = sum share_r x eps_r` from the model's closed-form (`timeline_mode` Average) rows, the Basic Attack row on the timeline's own time budget, `k = slope x (100 + typed)`; 2 closed-form runs, no placement search, a few ms; the search-based estimator survives only as the opt-in test reference `smoothing.STEP_REFERENCE` / `LineRunner.step_reference`, KNOWN_GAPS "Attack Speed: analytic stack of the AS-dependent rows"; the rest = running maximum of knot runs),
  shared by the cube lines, Equipment compare and the Stat values Attack Speed row through `line_pricing.LineRunner` (`smoothing.ENABLED` / `LineRunner(smooth=False)` / `pricing_from_sensitivity(smooth=False)` = one raw model run per total: the tests that compare with plain runs use them).
  A NEW noisy stat = a `Spec` row.  `current_value_pct` (lines mode) = gain over the same gear without the lines in % of THAT base state's DPS (a 5 % Final Damage line = 5.0 %); `row_loss_pct` / `line_loss_pct` = loss of TODAY's Total (4.76 %); EVs and the ranking stay in % of the current Total.
  The Cubes tab calculates the track the user picks (`FormState.cubeTrack`: Potential / Bonus Potential / Both) and keeps the other track's rows of an identical run dimmed.  Roll distributions are enumerated once per (pool, base state) and shared on `Pricing.shared`.
- **Long-term pricing weight band** (owner, 2026-12-24, `engine/common/weight_band.py`, KNOWN_GAPS "Long-term pricing weight band"): the Breakthrough boss / normal weights come from the goal progress and can be anywhere in 2 % .. 98 %, which is right for 'what to improve NOW' (Stat values, the placement, the
  potion, Artifacts' equip rows, Companions, the Cast Planner: all keep the DERIVED weights) but not for the three LONG-TERM tabs: **Cubes (lines mode), Equipment compare and Artifact potentials blend the two branches' growth with the derived normal weight clamped into `LONG_TERM_WEIGHT_BAND` = (0.30, 0.70) where both
  phases count (`0 < w < 1`: Breakthrough, Hero Dungeon, whose dropdown 30 .. 70 % is inside the band by construction); a single-branch content (w = 0 / 1) and everything inside the band are BIT-IDENTICAL to the engine without the band** (`weight_band.long_term_weight` returns the same float; legacy / workbook mode never clamps; `weight_band.ENABLED`
  switches it off for measurements).  Only the BLEND moves, through ONE object: `line_pricing.LineRunner(base, long_term=True).w` (what `_Base.line_runner(long_term=True)` / `equipment_exact` / the cube pricing / the API's `equipment_runner` build; `ExactCurve.w`, `LineRunner.ratio`, the smoothers' blend read it), plus `cubes.sweep_rates(sens, long_term=True)`
  (the linear rates, re-blended from the stat rows' own `boss_ratio` / `normal_ratio`; the API context carries them as `rates_long_term`, also in the signed hint) and `sensitivity.potential_answer` (the time-weighted growth at the band's weights, see the DPS display rule below); `_Base.w`, every model build and every decision inside a block (`weighted_ratio`, `never_worse_block`, `cooldown_block`, the
  smoothers' knot store) keep the derived weight, so a tab can never differ from the Stat values by anything but the blend.  The answers of the three tabs carry the additive `weights_used = {boss, normal, clamped, derived: {boss, normal}, band}` and the web shows `longTermNote` (web/src/lib/dpsView.ts) when `clamped`.  A NEW long-term tab must build its runner with
  `long_term=True`; a NEW place that blends the two branches' growth for a long-term answer reads `runner.w`, never `base.w`.  Tests: `tests/golden/test_long_term_band.py` (+ `long_term_cases.py`, `long_term_band_baseline.json` = the engine with the band switched off, first made at 230f8dc before the band existed; regenerate it only with the band OFF, see the module docstring), `api/tests/test_long_term_band.py`, `web/src/lib/dpsView.test.ts`.
- **Cube pricing speed** (2026-12-24, KNOWN_GAPS "Cube pricing speed", `docs/performance_2026-12-24.md` section 13; owner: "cube pricing still takes very long").  The web's Calculate = ONE `cubes/prepare` stream, then `/cubes` with `only` = 3 rows per request, sequentially (`CubesRunner`); measure it with
  `tests/perf/cubes_flow.py` (CPU seconds, builds, requests per step through the API test client) and `tests/perf/cubes_accuracy.py` (speed / accuracy of the opt-in modes).  Bit-identical, in the engine / API: (1) `ModelBase.dps_triple()` is the `(total, boss, normal)` of `result()` and `_Base.block` reads it (no replay / rows / artifact report per probe);
  (2) the cube pricing builds only the stat rows it READS when nobody has the character's whole Stat values table: `engine.cubes.lines_rate_keys` (6 - 9 of ~30 rows: a stat WITH a model curve - `certain_curve_stats`, mirrors `_lines_pricing` - never reads its rate, the 8 heavy rows are 90 % of the table's cost), `run_iter(stat_keys=)`, `PricingService.light_events` /
  `prices_from` (a running / finished pool flight is FOLLOWED, a seeded hint wins, `MSI_CUBES_LIGHT_STATS=0` = the old whole-table path); a stat priced by a NEW curve in `_lines_pricing` needs no change here (a missing entry in `certain_curve_stats` only costs an extra row), a curve REMOVED from it must leave `certain_curve_stats`
  (`tests/golden/test_cube_pricing_speed.py` poisons the table entries of the listed stats with NaN); (3) every model run of a `LineRunner` is kept in a process memo (`line_pricing._RUNS`, `RUN_MEMO_SIZE` = 4096, keyed by the canonical inputs, the totals and, for MP runs only, the gear's Max MP % lines): a pricing rebuilt for the same character (another Max MP % total, an expired cache, Equipment compare) repeats nothing.
  APPROXIMATIONS, default OFF, never on in production without the owner: `sensitivity.MAX_VERIFY` (Cooldown Decrease chain verification), and the neighbour-reuse PROTOTYPE `tests/perf/cubes_neighbour_reuse.patch` (a record only since 2026-12-24: it reused the knots' potion decisions and no longer applies).
- **Chance artifacts: p75 / p90** (2026-12-20, `engine/rng_variance.py`, KNOWN_GAPS "Chance artifacts: p75 / p90"; owner: a single Silver Pendant run beat the Horn Flute run the page ranked above it): Silver Pendant and Peach Tree Herb Pouch are a dice roll per qualifying attack, so their artifact rows
  also carry `gain_p75` / `gain_p90` (`{pct_gain, dps_gain, effect_ratio}`: the same row in a run with better luck than 75 % / 90 % of the runs, same unit / direction convention) and `rng` (relative sd, quantiles); every other artifact has none of them (the web shows a dash, `EquipRanking` has p75 / p90 columns
  and an "Order by" menu; the ranking itself stays by the mean).  The dice are simulated (1500 runs, fixed seed) on the model's own attack times, weighted by the model's damage per impact (`model.impact_samples`), and the percentile effect is fed back EXACTLY through the hidden engine input
  `artifact_effect_scale={id: multiplier}` (a context variable, `artifacts.effect_scales`, entered by `ModelBase`; rejected by the API like the other hidden inputs; absent / 1.0 = bit-identical) and the same `_toggle_block` / `_compose`.  Boss side only (blended fights keep the normal branch's mean); not Chapter Hunt, not pure normal-monster content.
  Chalice has NO spread and no note (the owner keeps the old model: it is ASSUMED to proc).  A NEW chance artifact = an entry in `rng_variance.CHANCE` + its scale hook in `Effects` / `peach.py` + a test row; tests compare mean rows with `rng_variance.has_spread` patched off.
- **Cubes tab**: recommendations are grouped like the cubing script: regular Potential first, then Bonus Potential, each ranked on its own (`groupByPotentialType`
  in `web/src/lib/cubes.ts`); the two tracks have different pity caps (item 17 below). The boss / normal weights (Breakthrough: derived from the goal progress, see "Breakthrough weights" above; Hero Dungeon: the Boss/Normal Emphasis) scale the value of every
  normal-monster-only stat (Basic Attack Target Increase, Normal Damage, ...) because Sensitivity blends the two branches' growth ratios by that time weight (bug 9).
- Capacity (owner decision 2026-12-24, after the Cloud Run logs showed 1 vCPU serialising a page's heavy requests: stat values 111 s median, compute 29 s median, 8 instances in 99 min): `deploy_api.sh` defaults = 2 vCPU, `WORKERS=2` (container env `WEB_CONCURRENCY`, uvicorn worker PROCESSES), 2 GiB, concurrency 4, `--cpu-boost`, max 2 instances, min 0 (NO always-warm instance: it bills around the clock) and NO session affinity (cross-site cookie; the signed hints replace it); caches / pool / rate limiter are per worker, `MSI_POOL_SECRET` is one value per deployment shared by the workers.  Numbers and the check after a deploy: `deploy/README.md` "Production measurements".
- Deploy: **`deploy/redeploy.sh`** (one command: tests -> API -> smoke test -> web + rules -> live checks, stops at the first failure; `--dry-run` to rehearse); it wraps `deploy/deploy_api.sh` (Cloud Run, Python 3.11 image) and `deploy/deploy_web.sh` (Firebase Hosting); keep `api/Dockerfile`'s COPY list in sync when the API or
  engine gains a new file/data dependency (a missing COPY only shows up in the container, not in the tests).
- **DPS display rule** (owner, 2026-12-23; REPLACES the 2026-11-25 rule "the only absolute DPS figure is the Total DPS"): `total_dps` (the dollar blend `(1-w) boss + w normal` of the two branches: a cast among 15 normal monsters is worth far more dollars than the same cast on the boss) is a MEANINGLESS number for the owner and is shown NOWHERE
  (no "Total DPS" in the UI, help, aria / titles, CSV headers, API messages or user docs; the engine / API keep `total_dps` and the name internally, goldens / tests / pins use it).  The Calculator shows the boss DPS and the normal-monster DPS SEPARATELY: both ("Boss DPS", "Normal monsters DPS") where both phases count
  (Breakthrough, Hero Dungeon: the time weights are strictly between 0 and 1), ONE figure otherwise, labelled by what it is: "Boss DPS" (Chapter Boss, Weapon / Enhancement Dungeon, World Boss), "Normal monsters DPS" (EXP / Equipment Dungeon, Chapter Hunt), "PvP DPS" (the duel opponent).  They are the ONLY absolute DPS
  amounts of the app (live region: "DPS updated").  Everything else is a %: per-skill rows are the share of THEIR OWN BRANCH (`boss_dps` / `normal_dps` over that branch's total, companion included; columns "Boss share" / "Normal share" in blended fights, one "Share" column otherwise); Stat values / Artifacts / Cubes / Equipment compare / Artifact potentials / Companions
  read the time-weighted growth (`weighted_ratio`, the content's time weights; header "% DPS (time-weighted)" + the `WEIGHTED_NOTE` tooltip of `web/src/lib/dpsView.ts`).  **Artifact potentials** (owner, 2026-12-24: 'should not be dollar-value; for MIXED content every single part must go through the weighted computation') are the SAME growth at the Cubes / Equipment compare weights (`weight_band` 30:70): `sensitivity.potential_answer` gives `(1-w') boss_new/boss_base + w' normal_new/normal_base - 1` per line and per artifact (additive `gain_pct` / `total_pct`; `gain` = growth x the character's Total, so `gain / baseline_total` is still the growth) in Breakthrough / Hero Dungeon, and `changed Total - Total` bit for bit in every single-branch content (where the dollar blend IS the branch's growth); KNOWN_GAPS "Artifact potentials: time-weighted growth" + "Dollar blend audit 2026-12-24" (every remaining use of `total_dps` / the dollar blend, with why it is safe); guards `tests/golden/test_potentials_weighted.py`, `api/tests/test_potentials_weighted.py`.  Which figures count comes from the additive optional result field `weights = {boss, normal}` (`ModelBase.result`; older answers: `derived.normal_weight` / `monster_type`), decided in ONE place,
  `web/src/lib/dpsView.ts` (`dpsView`, `weightedGainPct`, `rowShare`, labels).  The Cast Planner tells what following the plan buys: "Compared with casting everything on cooldown: Boss +X%, Normal monsters +Y%" from `timeline.plan_vs_plain = {boss_pct, normal_pct}` (`engine/common/plain_reference.py`: ONE extra memoised plain-rotation evaluation, paid only by the plain
  `compute` through `ModelBase.compute_result`, never by Sensitivity / cube / equipment paths; absent in Average mode, without a plan, or when the plan equals the plain rotation).  Guards: `web/src/dps-display.test.tsx` (figures, no "Total DPS" in rendered text / aria / CSV / source), `web/src/components/Results.branches.test.tsx`, `tests/golden/test_dps_display_fields.py`,
  `api/tests/test_dps_display.py`.
  **Total DPS (the dollar blend) is never a DECISION input either** (owner, 2026-12-23): placement (`placement.objective`), the cubes' Cooldown Decrease interpolation (`cubes._cdr_points`: baseline x `pct_gain_weighted`; `Pricing.from_dict` / a workbook-derived sweep keep the workbook's dollar table so the workbook goldens stay independent)
  and the companion SUMMON-TIME choice (`src/companion_python_model.py`, host key `growth_summon` set by `engine/common/companion.py` `host_common` = `GROWTH_SUMMON and not legacy_clamp_enabled()`: each phase's companion DPS over the PLAYER's own DPS in that phase, `(1-w) comp_boss/player_boss + w comp_normal/player_normal`; only where `0 < w < 1` (Breakthrough, Hero Dungeon): a fight with one branch keeps the old score bit-exactly;
  the workbooks, their verify scripts and `potential_cubes_ev` never set the key, so every workbook-derived golden is untouched) rank by the time-weighted growth.  A NEW search that picks between candidates must score them the same way (`placement.branch_totals` / `branch_weight` / `objective` are the read-only helpers), never by `total_dps`.  Left on `total_dps` on purpose: the Chapter Boss shield
  estimate (`shields.py`, one branch), the World Boss companion replay ranking (`companion_replay.py`, one branch) and diagnostics: KNOWN_GAPS "DPS display rule".
- Web conventions: tests are data-driven (no hard-coded per-class lists); prettier is NOT configured for `web/` (do not run it with defaults — it reflows whole files).

## Ground truth sourcing

- Wiki: `idle.maplestorywiki.net`. Fetch via `curl -sL -A "Mozilla/5.0" --max-time 20 "<url>"` —
  the wiki's own bot-detection blocks bare `curl`/most HTTP clients without a User-Agent, and
  intermittently Cloudflare-rate-limits fast batches of requests (~17-byte "error 1015" bodies) —
  add sleep+retry to any fetch loop.
- **A skill's individual wiki page can render a completely different skill's data under the
  right title** — a confirmed, real wiki content bug (e.g. `/w/Arrow_Platter` once rendered Wind
  Arrow II's own table). Always sanity-check a fetched page's level-1 description against the
  class overview page's description for that same skill before trusting its curve.
- If a page 404s, don't assume the skill has no page at all — try an old/alternate slug first
  (Bowmaster's Arrow Platter's real curve lived at `/w/Quiver_Flow`, an old name, found only by
  following the overview page's own outgoing link). Only fall back to the
  FLAGGED-ASSUMPTION convention (below) once you've confirmed via a genuine 404 (compare byte
  size against a known-good and known-bad control page) *and* there's no outgoing link to follow.
- Nexon's own English patch-note skill names sometimes differ from the wiki's chosen translation
  for the identical skill (confirmed instances: wiki "Concentration" = patch notes "Focused
  Fury"; wiki "Flash Mirage" = patch notes "Speed Mirage"). Match by mechanic/description, not
  name string, when cross-referencing patch notes.
- The wiki is usually **behind** the current patch — most classes' wiki pages showed pre-patch
  numbers well after the patch had shipped. Apply patch deltas manually on top of the wiki's base
  curve/shape; never assume the wiki is current.
- **`maplestoryidle.info`** is a second, independent data source — structured skill data embedded
  directly in that site's own `app.js` (fetch it directly and regex/parse the `jobs` array's
  `skills`/`masteries` objects, plus a separate `AUGUST_13_SKILL_UPDATES` overlay object keyed by
  job id that represents the CURRENT, patched state layered on top of the base `skills` array's
  pre-patch values — check both). For Buccaneer and Corsair specifically, this source is marked
  `"Game capture provided by player"` — a direct screenshot/capture of the live game client, not a
  community-edited wiki page — and should be trusted over `idle.maplestorywiki.net` on any
  disagreement. It has independently caught: two skills with damage/target counts wrong by ~100x
  on the wiki (Bowmaster's Hurricane, Flash Mirage), a **10x magnitude bug** (Corsair's Broadside
  sustained-turret tick, wiki said 3300%/tick, real value is 330%/tick), several wrong/missing
  masteries, and numerous wrong assumed cooldowns across Buccaneer/Corsair (both classes had *no*
  cooldown data on the wiki at all, so this is a straight resolve, not just a cross-check). Caveat
  learned the hard way: this site's own schema NOT listing a field (e.g. no `cooldown:` key) is
  NOT reliable evidence that field doesn't apply to that skill — confirm the real mechanic (e.g. by
  asking the user, who may have direct in-game knowledge) before inferring absence-of-data means
  absence-of-mechanic.

### Game tables (the strongest ground truth — added 2026-10-21)

`maplestoryidle.info` ships its own structured game tables (`job-skill-impact.json`, snapshot in
`data/ref_maplestoryidle_info/site_job_skill_impact_all.json`): per skill, the real `ratioE3`
(= BaseDamage in tenths-of-%), `factorIndex`, `hitCount`/`maxHitCount` (hits / max targets),
`cooldownMs`/`durationMs`/`tickTimeMs`, trigger rules (`OnAttack`, trigger %, cooldown, condition
expression) and `statOps` (stat buffs/debuffs with their own factorIndex). It beat the site's own
rendered description text on every disagreement tested (the text said Poison Breath 160% / Elemental
Drain 8%; tables and the user's in-game numbers say 200% x F12 / 12% x F21). Resolve a skill's
`(baseDamage, factorIndex)` from the table first; the old "burst -> 12, buff -> 22" FLAGGED-ASSUMPTION
guess was wrong for several buffs (Paladin Guardian/Divine Blessing/HP Recovery, Buccaneer Serpent
Scale/Crossbones/Time Leap, Corsair Majestic Presence/Jolly Roger/Ahoy Mateys, FP Meditation, ...).
When the table has no row for a variant (e.g. Greater Sea Serpent I's 430% line) the factorIndex is
still a flagged assumption — say so in the row's Note. Site `reqLevel` is the unlock level.

Patterns introduced by that audit (reuse them, don't reinvent):
- **"When attacking ... X% chance, 1s cooldown" mastery procs** (Meteor/Blizzard/Nautilus Final
  Attack, Majestic Presence) trigger off ANY attack: steady-state rate `(c*R)/(1+ICD*c*R)` with R the
  combined cast rate of the triggering attacks (Basic attack rate + action-costing damage skills;
  summons and DoT ticks excluded, per the user's FP-Mage precedent). They have no Cooldown of their
  own (ICD(s) column, RollsPerCast 1) and a Summary "trigger rate" cell mirrored in every Sensitivity
  block with the BLOCK-LOCAL `C/Q/R` columns (bug #6).
- **Proc chances roll once per ATTACK per ENEMY HIT, never per damage line** (user, 2026-11-04): a basic attack's 5-6 lines are one
  attack; N enemies hit = N rolls; each projectile (3 meteors, Hurricane's 20 arrows) is its own attack. No-ICD procs (Toxic Venom, Bolt
  Surplus) use `Calc!S` = attacks/s x target-count blend (damage-line rate / HitsPerCast; never `O/N`, which carries Boss/Normal Damage%).
  ICD-gated procs use q = 1-(1-c)^N per attack and X/(1+ICD*X), separately for the boss/PvP branch (N=1) and the normal branch - two
  Summary rates, boss-only column vs normal-only column (see KNOWN_GAPS "Proc chances roll per attack per enemy hit").
- **Companions are DATA + one shared engine** (2026-11-13): every companion's kit is rows in `src/companion_kits.py` (transcribed from the user's
  `data/companions/MS_IDLE_COMPS_STATS.xlsx`; `data/companions/KITS_ENCODED.md` is the readable dump).  `src/companion_model.py` generates the Excel cell chain
  (SUMPRODUCT masks over the chosen companion's rows through `INDEX():INDEX()` ranges; never use `MIN()`/`MAX()` on arrays inside SUMPRODUCT - use `minel`/`maxel`),
  `src/companion_python_model.py` is the independent plain-Python port (verify scripts + `potential_cubes_ev.py`).  A new companion/effect = new rows (+ a new row
  kind only if an effect type is missing); a new host class = a `companion_host_main()`/block host like FP-Mage's.  Sensitivity blocks use the 1-candidate chain
  (summon time taken from the main sheet) except the Summoning-Time block.  Excel formulas are capped at 8192 characters (the longest generated cell is ~6000).
- **Status Effect Damage / KO timeline** (2026-11-14, FP-Mage): `src/status_timeline.py` is a second shared engine (plain-Python `solve` + Excel strip generator `cells`
  + `Layout`).  It is the ONLY place the model is time-resolved (1-second bins): the player casts buffs/cooldown skills where they pay most (dynamic programme with the
  cooldown as spacing), KO / stun windows scale damage, Hexagon/Charm are counted per second.  Its outputs are per-row TIMING FACTORS (Calc column W) and cast counts that
  replace the averaged ones while the engine is on; see KNOWN_GAPS "Status Effect Damage, KO phases and the timeline engine".  Rules learned building it: (1) a formula
  that INDEXes a range containing its own cell is a circular reference even if it only picks other cells (the `formulas` package silently drops it) - use ranges that end on
  the previous row; (2) per-cast damage weights must not depend on cast counts (Calc column Y) or the engine feeds itself; (3) every Sensitivity block either re-runs its
  own strip (stats that move timing, `STATUS_REBUILD_KEYS`) or reads the main strip.
- **Companion cast timing** (2026-11-18, user-measured on Blaze Wizard at 55.5% attack speed): a companion starts 0.3 s after the summon, its cooldown
  skills cast in kit order (k-th action skill first at 0.3 + 0.8k s) and the cooldown counts from the END of the cast, period = cd + 0.5 s. Constants and the single
  rule (`schedule(rows)`) live in `src/companion_kits.py`; the CompanionKits sheet carries `cast_of`/`per`/`t0`/`skey` columns. Change the constants there (then rebuild all
  12 workbooks), never inline. Blaze's 3rd stun cast needs +13.667% summoning time.
- **Sensitivity blocks and the companion search** (2026-11-17, found by the Buccaneer port): blocks that re-run the strip read the MAIN sheet's `s_0`/`W_0` for the stun vector;
  the Summoning Time, Hexagon, Horn Flute and Skill Cooldown Decrease blocks (and the 10 CDR milestone blocks) run the FULL 3-candidate summon search
  (`COMPANION_FULL_SEARCH_KEYS`), every other block pins the main sheet's choice (documented limitation if the choice flips). See `data/porting/COMPANION_STATUS_PORT_GUIDE.md`.
- **Rebuilt workbooks have no cached values** (openpyxl writes formulas only): `potential_cubes_ev.py` takes minutes (slow `formulas` path) until the workbook is opened and saved
  in Excel once.
- **Temporary skill-level buffs (Paladin's Combat Orders)** are modeled by time-averaging the
  FactorTable lookup: `(1-u)*F(D) + u*F(D+bonus)`, u = the buff's uptime (a Summary cell).
- **Resource loops (Buccaneer's Serpent Scales/Assault Mode)** use a smoothed steady-state cycle
  (activation interval T = trigger cooldown + half a basic-attack period; uptime u = A/(A+N*T)).
- **A circular dependency can hide inside a SUMPRODUCT range**: excluding a row with a `<>` mask still
  makes that row's cell a precedent. When a quantity feeds back into some rows' cooldowns (Corsair's
  Quickdraw), sum the OTHER rows' cells explicitly instead of ranging over the whole column, and solve
  the fixed point in closed form. The `formulas` package silently drops circular cells (the symptom is
  `KeyError: cell not found in workbook: SUMMARY!B3` in a verify script).
- **Skills-sheet formulas that read Inputs (e.g. a window that depends on Buff Duration Increase)
  are invisible to Sensitivity blocks** — those must re-read the Input through the block's own `ib()`.
- Verify scripts do not model artifacts: run them against a copy with the artifact slots cleared
  (`Inputs` rows "Slot 1-4" → "(none)"), otherwise a saved workbook that has artifacts equipped will
  "mismatch" by exactly the artifact bonus.

## The FLAGGED ASSUMPTION convention

Some classes (Bishop, Paladin, Buccaneer, Corsair) have little or no individual per-skill wiki
data — confirmed via exhaustive 404 checks, not assumed. For those skills:
- Derive `(baseDamage, factorIndex)` from the single known level-1 value using a per-skill-type
  factorIndex convention: burst/DoT → 12, buffs/passives → 22, basic attack → 21.
- Say so explicitly in that row's own `Note` text — never silently present a guess as verified
  data.
- If a real Mastery table exists for the class (it usually does, even when individual skill pages
  don't), layer its real level-gated deltas on top of the assumed base curve — those numbers ARE
  real.
- If even the Mastery table doesn't exist (Corsair is the only such case so far), an
  **ASSUMED MASTERY SHAPE** — borrowing a sibling class's real mastery level-breakpoints/deltas
  by matching skill-slot roles — is the documented last resort. Flag it as an assumed mapping,
  not real Corsair-specific data.
- Update `KNOWN_GAPS.md` whenever you add, close, or change a flagged gap.

## Structural bugs already found once — don't reintroduce them

These were each found by building a second class and cross-checking it against the first. If
you're building a new class, check for all of these *before* your first build, not after:

1. **`HitsPerCast` must be the wiki's own hit/"time(s)" count**, e.g. a basic attack described as
   "290% damage to 6 target(s) in front 5 time(s)" has `HitsPerCast=5` (bumping to 6 at whatever
   level that class's own "Strike" mastery unlocks — check each class's own Mastery table for the
   exact level, it varies: 134 for some classes, 136 for others). Never default to the
   *target*-count formula (`=6+basic_attack_target_increase`) for this field — that's a different
   field (`NormalMonsterTargets`) entirely, and confusing the two silently inflates DPS.
2. **Mastery chains showing per-tier percentages are summed as RAW tier values — every tier is its
   own add-on.** (REVERSED 2026-10-21 on the user's in-game confirmation; this item used to say the
   opposite, "sum as deltas", which silently under-counted the basic-attack chain in 11 classes.) A
   chain that shows 10%/11%/12%/13%/14%/15% across six level tiers is
   `{lvl1: 10, lvl2: 11, lvl3: 12, lvl4: 13, lvl5: 14, lvl6: 15}` → 75% at max (e.g. 33% at Lv117 for
   the 102/106/116 tiers), NOT `{10, 1, 1, 1, 1, 1}` (15%). The summed chain then MULTIPLIES the skill's
   damage — `F = base_curve x (1 + SkillMasteryBonus%/100) + SkillFoldBonus%` (REVISED 2026-11-03 on four
   in-game measurements in FP-Mage: a 363% skill with a "+70%" mastery does 363% x 1.7, not 433%; see
   KNOWN_GAPS "Skill damage masteries MULTIPLY"). Each builder's `apply_mastery_semantics` post-pass applies
   this to the Calc and Sensitivity F formulas. Not-a-mastery additive terms (Final Attack fold-ins) go in the
   `SkillFoldBonus%` column. Buff/debuff rows (`BuffTargetStat` set; "+X percentage points") and the
   `ADVANCED_FINAL_ATTACK_HELPER` rows stay additive. Verify scripts must mirror this
   (`coeff * (1 + mastery/100) + fold`) — hand-written rows that add `level_gated_sum(...)` inline are the
   usual place a port is missed. Only FP-Mage skills were measured in game; other classes assume the same mechanic. The Basic Attack chain (raw tier sum, then one multiplier) was user-confirmed in game 2026-11-07.
3. **Any "helper row"** (used when one skill's effect folds into another's coefficient, e.g. Final
   Attack folding into a basic attack) **must have its `SkillMasteryBonus%` actually wired into
   the Calc-sheet F-column formula** — in *both* the main Calc sheet and the Sensitivity sheet's
   own separate mirror of that formula. An early version of the `HELPER_ROW_KEYS` branch computed
   `F = base_curve_value` with no `+SkillMasteryBonus%` term at all, silently discarding any
   mastery bonus placed on a helper row.
4. **Any `SKILL_ROWS` entry that self-references a Summary-row constant** (e.g. an
   Attack-Speed-scaled cooldown referencing `R_APS`) needs that constant defined *before*
   `SKILL_ROWS` in the file — `SKILL_ROWS` is a module-level list literal evaluated immediately at
   import time, so a constant defined later in the file doesn't exist yet when Python evaluates
   the list.
5. **The Sensitivity sheet has its own separate copy of the Calc sheet's boss/normal
   monster-damage-taken blend formula** — if a class has a live "global damage-taken bonus"
   source (like a debuff proc), make sure that bucket's reference is included in *both* copies.
   One class shipped with it correctly in the main Calc sheet but silently missing from the
   Sensitivity mirror, for weeks, before being caught by comparing two classes' Sensitivity
   sheets against each other.
6. **The Sensitivity sheet's per-stat recompute block has its own local `InvCooldown`/
   `CastsInFight` columns (17/`Q` and 18/`R`), separate from the main Calc sheet's identically-
   positioned columns — any formula inside a block that needs "this row's exact-casts count" or
   "this row's inverse cooldown" must reference the *block's own* `R{row}`/`Q{row}`, never a
   column letter one or more off (`S`/`V` are unrelated columns — `S` is the diagnostic
   `O/N` ratio, `V`+ are typically blank). Three classes shipped with several call sites
   (buff-uptime helpers, the Skill+Buff-Cast-Rate `SUMPRODUCT`, and — in two classes — the block's
   own `InvCooldown`/`CastsInFight` *write* itself) pointing at the wrong column, which silently
   collapsed the Attack% bucket and/or Basic-Attack rate for every marginal-DPS test done in
   fixed-duration mode. It went unnoticed for a long time because fixed-duration mode was rarely
   exercised (steady-state was the default) — **any per-stat recompute block copied from another
   class's file needs every column-letter reference in it individually checked against that same
   class's own main-Calc-sheet equivalent**, not just skimmed for "looks structurally similar."
   Also watch for scratch/helper cells (e.g. a Maple Hero level/factor lookup) placed at a
   block-local row that's still within the normal per-skill column range (1–19ish) — they'll
   silently collide with that row's own real skill data; place them well beyond it (e.g. column
   `Z`), matching wherever the main Calc sheet puts its own equivalent scratch cells.
7. **Main-stat's flat-Attack contribution and STAT_DAMAGE are two independent mechanics, not
   duplicates — don't "fix" one by deleting the other.** Every class's `ib("stat_damage")` key
   (main stat final value * 0.01 + sub stat * 0.0025, feeding the STAT_DAMAGE% bucket) and the
   Sensitivity block's `mainstat_attack_delta` term (same main/sub stat pair, feeding flat Attack
   at ratio 1/0.25 before ATTACK% applies) are both real, separate in-game conversions — the
   character's main/sub stat contributes to damage through *two* independent channels. It's easy
   to mistake this for double-counting when cross-checking Sensitivity numbers by hand, since both
   terms move together whenever the swept stat is Flat main-stat/main-stat %. Before removing
   either term, verify by hand-deriving the *expected* marginal DPS from the in-game mechanic
   description, not just by comparing the Sensitivity block's internal consistency against the
   main Calc sheet — the main Calc sheet deliberately never implements the flat-Attack half at all
   (it assumes the user's own Flat ATTACK entry already includes it), so an internal-consistency
   check alone cannot distinguish "real mechanic implemented only in delta form" from "duplicated
   bug."
8. **A skill's cast *count* and the duration used for its last-cast tick-window truncation must
   always agree.** `rate_or_exact_hits_expr`/`exact_total_hits_expr` take a pre-computed cast-count
   cell reference (`CastsInFight`/`R{row}`) AND a separate duration argument, used internally for
   `remaining_after_last = duration - (casts-1)*cooldown`. If some future change reduces the
   duration used to compute the cast count (e.g. the buff-casting startup delay) without passing
   that *same* reduced duration into the rate formula's own duration argument, single-hit skills
   (ICD=0) will look completely fine — the mismatch is only visible on multi-tick DoT-style rows
   (ICD>0), since only they use `remaining_after_last` for anything. Always verify a
   duration-related change against at least one ICD>0 row per class before trusting a clean
   verify-script diff on ICD=0 rows alone.
9. **Sensitivity's marginal-value metric must weight branches by time, not by dollars — a plain
   `NewBlendedTotal - BaselineBlendedTotal` is NOT the same as a fair per-stat comparison whenever
   two blended branches (e.g. Boss/Normal Monster combat) have different raw DPS magnitudes.**
   Blending two branches' dollar totals `(1-w)*DPS_boss + w*DPS_normal` is correct for the real
   Total DPS (hitting more targets really does more damage), but using that same blended dollar
   delta for Sensitivity lets a stat's reported value be dominated by whichever branch happens to
   have a bigger dollar total (e.g. more targets), regardless of the user's actual time-weight `w`.
   The fix: Sensitivity blends the two branches' *relative growth ratios* (`new/baseline`) by `w`
   instead — a ratio cancels out any per-branch constant (target count, defense) the swept stat
   doesn't touch. Any class-specific code path that independently reads/derives a boss/normal-blended
   value (a mastery bonus, a HitRate-style metric built by dividing one blended column by another,
   a Sensitivity shadow-block mirror recomputing the blend on its own) needs the SAME treatment —
   check every such path individually; a clean pure-boss/pure-normal edge-case test does NOT catch
   an asymmetric bug that's equally wrong on both branches (only a blended, both-nonzero regression
   test does, since edge cases collapse to a single branch where symmetric bugs go unnoticed).
10. **Artifact Star Level is 0-indexed.** `star_lookup_expr` resolves a star tier via
    `CHOOSE(star_ref+1, v0,v1,v2,v3,v4,v5)` — star levels run 0 to 5 (6 tiers), where 5 is the
    MAXIMUM tier, not "5th of 6." When hand-spot-checking an artifact by setting its Star Level
    cell directly via openpyxl, use `ARTIFACT_STAR_VALUES[key][star]` (not `[star-1]`) as the
    expected value, or you'll chase a numeric mismatch that isn't a real bug.
11. **An artifact effect that wraps an existing helper function must be wired at every call site
    of that helper, in both the main Calc sheet and its Sensitivity mirror — not just given a
    reference-only row on the Artifacts sheet.** Soul Contract's Chapter-Hunt-only cooldown
    decrease shipped in several classes' Artifacts sheet as a correctly-computed value that was
    never actually multiplied into any skill's `effective_cooldown_expr(...)` result — the
    artifact looked "modeled" (it had its own row, its own star-value lookup) but had zero actual
    DPS effect. Any new artifact that modifies an existing per-skill quantity (cooldown, cast
    rate, hit count) needs its own grep across every call site of that quantity's helper function,
    not just a single wiring point.
12. **Once artifact equip-toggle bool entries are added to `STAT_SWEEP`, `build_summary_sheet`'s
    "Marginal DPS & Stat Value" mirror loop must iterate `STAT_SWEEP_STAT_ENTRIES`, never raw
    `STAT_SWEEP`** — `SENSITIVITY_ROW_FOR` is keyed only by stat entries, so iterating the full
    list (including the 36 new bool entries) throws a `KeyError` the first time that loop runs.
    Found and fixed in every class's port; check for this specifically before considering a new
    class's Artifacts port "done."
13. **PotentialCubes-EV's "Critical Rate %" cap-check must test the FULL live crit rate total**
    (`Inputs!crit_rate` + any live global crit-rate bonus the class has, e.g. Sharp Eyes/Dark
    Sight Crit + `art_ref("AGG_CRIT_RATE")` from other equipped artifacts) **against the 100% cap
    — not raw `Inputs!crit_rate` alone.** Testing the raw Inputs value lets the cap-check fire
    late, still recommending Crit Rate% potential lines past the point they're actually worth 0%
    DPS gain. Shipped incorrectly in more than one class; always re-derive this check's comparison
    value the same way the real Calc-sheet crit-rate-total formula does. Found missing entirely
    (not just incomplete) in Buccaneer/Corsair/Dark Knight/Marksman — these 4 had no crit-rate-total
    check at all, just raw `Inputs!crit_rate>=100` — even though Dark Knight (Lord of Darkness) and
    Marksman (Sharp Eyes) both have a real, nonzero live crit-rate skill source the check was
    silently ignoring. **Separately, the cap-check's own premise — that Crit Rate past 100% is
    worth substituting with Critical Damage's value — is wrong whenever Ring of Cycles or Book of
    Ancient is equipped**, since both have a dependent mechanic that keeps scaling with raw Crit
    Rate past 100% (Ring of Cycles' Basic Attack Damage bonus scales continuously with Crit Rate
    excess up to 200% total; Book of Ancient's Crit-Damage-from-Crit-Rate conversion has no upper
    bound at all) — in that case the literal `Sensitivity!H` value for Crit Rate already correctly
    reflects real, continuing marginal value (confirmed directly: in one test case it was *larger*
    than the Crit Damage substitute, in another *smaller* — the substitute isn't even a safe
    one-directional approximation once either artifact is in play), so the substitution must be
    skipped (gated on `NOT(ring_of_cycles_equipped)` and `NOT(book_of_ancient_equipped)`) whenever
    either is equipped, same treatment as any other stat.
14. **A big artifacts-feature splice copied verbatim from a template class's file can leave that
    template class's own literal strings behind** — e.g. a new `ArtifactsInput` sheet's title
    still reading "Fire/Poison Arch Mage" after being spliced into a different class. Grep the
    finished file for the template class's own name after any large copy-paste splice.
15. **An equip-toggle artifact's "% Gain" column must divide by the HYPOTHETICAL-UNEQUIPPED
    total in both toggle directions, not whichever total happens to be real right now.** The
    "bool"-kind `artifact_pct_gain_expr` tests on->off when currently equipped and off->on when
    not — its own code comment said this should "reciprocal the % gain so both directions report
    the same...convention," but the actual formula in all 12 classes computed
    `(Summary!TOTAL_DPS + dollar_gain)/Summary!TOTAL_DPS*100` unconditionally, i.e. always divided
    by the CURRENT real total. Since the dollar gain is correctly direction-invariant (confirmed:
    equipping or unequipping the same real pair of states always nets the identical $ delta either
    way) but the real total itself differs between "equipped" and "unequipped," this made the same
    artifact report two different % Gain values depending purely on which state you happened to be
    testing from — found by a user noticing Reindeer's Spear showed 115.98% unequipped vs 113.78%
    equipped for the mathematically identical real state (def_pen manually adjusted to match).
    Fix: `IF(currently_equipped, TOTAL/(TOTAL-dollar_gain)*100, (TOTAL+dollar_gain)/TOTAL*100)` —
    i.e. actually implement the "reciprocal" the comment already promised. The $ `DPS Gain` column
    itself was never wrong; only `% Gain` needed the fix. Ground-truth-tested by directly editing
    `Inputs!def_pen`/the ArtifactsInput equip slot in a scratch copy and comparing
    `Summary!TOTAL_DPS` before/after against the Sensitivity row's own reported numbers — the same
    technique as the Book of Ancient/Reindeer's Spear hand-spot-checks in the Verification
    checklist below, just run in BOTH toggle directions instead of one.
    **Engine addendum (2026-11-25, blended content):** in Breakthrough / Hero Dungeon the dollar delta is NOT direction-invariant
    under bug 9's time-weighted ratio blend (the removal ratios `without/with` are not inverted by `(1-w) r_boss + w r_normal`: up to 3 pp of
    % gain between the two sides).  `engine/sensitivity.py::artifact_row` therefore inverts each branch's removal ratio BEFORE blending for equipped
    rows (`G = (1-w)/r'_boss + w/r'_normal`, hypothetical-unequipped total = the block total); `w` = 0 / 1 is unchanged.  The frozen workbooks keep the
    old asymmetric equipped rows in the Breakthrough cases (KNOWN_GAPS).  Test: `tests/golden/test_equip_blended.py`.
16. **A "carry over the user's real values on rebuild" migration fix must be scoped to ONE
    rebuild, never left as a standing rule, or it silently re-breaks the exact thing it was
    migrating away from, forever.** `build_inputs_sheet`'s own `load_existing_workbook_state`
    carries forward every per-content-type Inputs value by default — but a past one-time cleanup
    for Chapter-Stage (an earlier migration had wrongly duplicated Breakthrough/Chapter Hunt's own
    "28-9" text into the other 6 applicable content types, which need a bare number instead) was
    implemented as an *unconditional* `CHAPTER_STAGE_TRUST_EXISTING_FOR = {"Breakthrough", "Chapter
    Hunt"}` allowlist, rather than something that ran once and was then removed — so it kept
    discarding the user's own correctly-entered values for those 6 content types on *every*
    subsequent rebuild, not just the one rebuild that needed the cleanup. Found by a user noticing
    their real Chapter-Stage values reset to generic defaults after a routine rebuild. If you ever
    add a similar "clean up a known-bad carried-over shape" migration, either (a) make it
    self-expiring (detect the specific bad shape — e.g. dash-formatted text in a bare-number column
    — and only reset THAT case, trusting anything already correctly shaped), or (b) explicitly flag
    it as one-time-only and remove it in a follow-up commit once you've confirmed it ran.
17. **Potential and Bonus Potential are separate roll tracks with genuinely different pity caps —
    don't let them share one `RARITY_UPGRADE_RATES` table.** Both share the same roll VALUE table
    (what stats/values are available per rarity/line, and at what weight — keyed only by
    `(slot, rarity, line)`, no potential-type dimension), but their pity (forced-upgrade) caps
    differ at every tier except Legendary (confirmed by the user: Bonus Potential's real caps are
    42/75/150/417/714 vs regular Potential's 30/60/120/333/714). `data/cube_potential_data.json`'s
    `RARITY_UPGRADE_RATES` is now keyed by potential type first, then rarity;
    `potential_cubes_ev.py`'s `optimal_stopping_trace`/`probability_any_better_roll` both take
    `potential_type` as an explicit parameter and index into the matching sub-table — never
    reintroduce a single shared pity table across both tracks.

18. **Skill Cooldown Decrease applies to every REAL cooldown** (skills, buffs and passives; user decision
    2026-10-21) — not just `CostsActionSlot` rows. Each build script routes every effective-cooldown call
    through `cdr_applies_expr(key)`; rows whose `Cooldown(s)` is a trigger-rate / internal-interval SURROGATE
    (e.g. `1/APS`, a 1s tick) must be listed in that script's `CDR_EXEMPT_ROW_KEYS` or CDR would crush them to
    the 0.1s floor. Buff/debuff UPTIMES must use the row's effective cooldown (`1/Calc!Q{row}` on the main
    sheet, the block-local `1/Q{row}` in a Sensitivity block), never the raw Skills-sheet cell, and are capped
    at 100% (`MIN(1, dur/cd)` steady state, `(casts-1)*MIN(dur, cd) + last` when fixed-duration exact).
19. **A Skills-sheet formula that reads a swept Input (or the main Summary) is invisible to Sensitivity
    blocks.** Level is never swept so `IF(Inputs!level>=...)` is fine, but `6+basic_attack_target_increase`,
    attack-speed-scaled cooldowns (`Summary!APS`), Buff-Duration-dependent windows and any `Summary!...`
    ProcChance% must be re-derived inside the block from its own `ib()` / local cells (see Bowmaster's
    `AS_SCALED_COOLDOWN_EXPR`, Corsair's `crew_window_expr`, Buccaneer's block-local Assault uptime).
    Check with a full-model run: set a swept stat's Input to the Sensitivity row's "New Value" in a stripped
    copy of the workbook and compare Summary!Total DPS with the Sensitivity "New Total DPS" (pure-boss and
    pure-normal content, where the time-weighted and dollar blends coincide).
    **Run that check with Attack%-granting artifacts EQUIPPED** (e.g. Bottle of Emotion + Reindeer's Spear in two
    slots, Star Level 5): the `verify_<class>_workbook.py` scripts ignore artifacts, so a Summary-vs-Sensitivity
    mismatch in how an artifact bucket is combined is invisible to them. Night Lord's `R_AVGBUFF` multiplied the
    artifact Attack% as its own `(1+Art/100)` factor while every Sensitivity block (and the other 11 classes) summed it
    into the same additive bucket as Dark Sight (Attack): every Sensitivity block read ~1.7% below Summary, so every
    "DPS per +1" and every artifact gain came out negative (fixed 2026-11-03).

## Cross-checking a new class against its siblings

Classes ship in sibling groups sharing a stat identity and often several literal skills (Warrior
tree: Hero/Paladin/Dark-Knight/Buccaneer are all STR-main/DEX-sub and share Magic Crash, Rush,
Nimble Feet, and more verbatim). When adding a class to an existing sibling group:
- Reuse the group's proven template file as your starting point, not a blank slate.
- Any skill you believe is shared should resolve to the *exact same* `(baseDamage, factorIndex)`
  tuple as the sibling's own already-verified row — diff the tuples, don't just compare
  descriptions.
- This cross-check is how bugs #1–#5 above were actually found: not by re-reading your own code
  carefully, but by comparing two independently-built classes that were supposed to agree and
  finding they didn't.

## Verification checklist (every class, every change)

1. Build succeeds, zero `formulas`-evaluated error cells, checked incrementally sheet-by-sheet
   for a new class.
2. `verify_<class>_workbook.py` matches the live workbook exactly at default Inputs.
3. Full categorical sweep over the Inputs sheet's `content_type` (all 10 values), not
   `monster_type`/`fight_duration` directly — those two are now computed from `content_type` (plus
   `chapter`/`stage` for the chapter- and dungeon-based types) via the Inputs-sheet formulas at
   `IN["monster_type"]`/`IN["monster_defense"]`/`IN["fight_duration"]` (see `build_hero_workbook.py`'s
   `build_inputs_sheet`, the reference implementation). Include a couple of `chapter`/`stage`
   values spanning the 28→29 and 38→39/39→40 sub-stage-count boundaries for
   Breakthrough/Chapter Hunt. Never trust "the checks pass" from only the default combination.
4. Level-boundary sweep across every mastery/unlock threshold from 1–200, checking specifically
   for unexplained DPS *decreases* as level increases.
5. If shared skills exist with a sibling class, diff their resolved tuples.
6. Additive-vs-multiplicative audit: any two live, fight-state-dependent bonuses of the same type
   (e.g. two Attack%-type buffs) must sum additively in one bucket before a single multiplication
   — never multiply against each other.
7. Row constants derived via `len()`/`enumerate()`, never hand-numbered, for any variable-length
   table (the Skills sheet). The Summary sheet's own "info dump" block is a fixed, always-the-same
   layout across every class, so *that* block's row constants are legitimately hardcoded — don't
   confuse the two.
8. Three mandatory Artifacts hand-spot-checks, since a clean zero-error scan + verify-script pass
   alone does not catch wiring bugs in artifact-toggle math (see item 11 above for a real example
   that slipped through both): (a) **Book of Ancient compounding-order test** — build two
   `openpyxl`-edited copies of the rebuilt workbook, one with Book equipped (remember Star Level
   is 0-indexed — item 10 above) and its direct + dependent bonus manually folded into
   `Inputs!crit_rate`/`crit_damage`, one without; the `formulas`-package Total DPS delta between
   them must exactly match Sensitivity's own "Book of Ancient (Equip)" row's reported DPS Gain
   (found by searching resolved cells for the literal label text, since the visible sorted column
   is an INDEX/MATCH formula). Include any live global crit-rate bonus (Sharp Eyes, Dark Sight
   Crit, etc.) in the folded-in total if the class has one. (b) **Reindeer's Spear
   diminishing-returns test** — unlock star 5 but leave unequipped, sweep `Inputs!def_pen` from 50
   to 99.9, confirm the Sensitivity "Reindeer's Spear (Equip)" row's % Gain *decreases* as
   `def_pen` rises (saturating). (c) **Equip-toggle direction-invariance test** (added after item
   15's bug) — for any bool-kind artifact, build the matched equipped/unequipped pair as in (a)
   (same real state, just toggled, with any "baked into Inputs" dependent value — e.g.
   `def_pen` — manually adjusted to match), and confirm the Sensitivity row's **% Gain**, not just
   its $ `DPS Gain`, is identical to full floating-point precision from EITHER direction — testing
   only the dollar column does not catch item 15's bug, since that column was never wrong.

### Running sweeps without hanging

The categorical and level-boundary sweeps both re-evaluate the live workbook via the `formulas`
package, which takes ~30-40s per full load+calculate. Two hard-won lessons:
- **Never reuse one long-lived `formulas.ExcelModel()` object across many levels in a loop** — it
  degrades and effectively hangs after a few dozen iterations. Run
  `verify_<class>_workbook.py` as a **fresh subprocess** per level/combination instead (set
  `Inputs` via `openpyxl`, then `subprocess.run([sys.executable, "src/verify_<class>_workbook.py"])`
  and parse its printed `TOTAL DPS` line).
- **Before trusting any result, confirm no background sweep process is still running** and
  silently overwriting the workbook's `Inputs` — a background process that outlived its own
  wrapping task once corrupted a workbook entirely (unreadable `.xlsx`, `BadZipFile`). Do a hard
  `rm` + rebuild (no carried-over `Inputs`) before your final verification pass on any class you
  touch, and check the same `Inputs` cell twice, 10-20s apart, to confirm the file has gone quiet.

## Adding a new class

1. Confirm its stat identity (STR/DEX/INT/LUK main+sub) — don't assume from name similarity to
   another class; siblings in the same job tree can have *opposite* stat identities (Buccaneer is
   STR-main/DEX-sub, its own sibling Corsair is DEX-main/STR-sub).
2. Fetch the class's `/w/<Class>/Skills` and `/w/<Class>/Mastery` overview pages first, to scope
   what data actually exists before assuming the standard reverse-engineering path is available.
3. Identify shared skills with any existing sibling class up front — build the richer/more
   wiki-complete sibling first if there's a choice, then derive the other from it.
4. Work incrementally: reverse-engineer script → build script sheet-by-sheet → verify script →
   categorical sweep → level-boundary sweep → additive-vs-multiplicative audit → Artifacts port
   (copy the data model and ~32 `artifact_*_expr()` helpers verbatim from any existing class, then
   adapt the class-specific wiring points — see items 10-14 above and each existing class's
   "Artifacts (\<Class\>)" section in `KNOWN_GAPS.md` for the exact pattern). Don't write 2000
   lines and try to debug it as a whole afterward.
5. Update `KNOWN_GAPS.md` and this class's own workbook README sheet with anything you had to
   assume, approximate, or leave out of scope.
