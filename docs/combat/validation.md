# World Boss recording validation

Run from the repository root with Python 3.11. This offline command accepts trusted internal model inputs. Keep the file local and separate from public API requests.

```sh
python3 -m engine.combat_validation < run.json > result.json
python3 tests/golden/test_combat_validation.py
```

Minimal example for testing the format

```json
{
  "job": "fp_mage",
  "inputs": {
    "content_type": "World Boss", "level": 122, "world_boss_stage": 20,
    "companion_choice": "Bishop", "companion_level": 2,
    "timeline_summon": 42.5, "timeline_hold": [],
    "total_mp": 18602
  },
  "observations": {
    "casts": {"9000": {"count": 2, "windows": [[1800,3500]]}},
    "down_starts": [[23200,24100]], "pulse_mp": [15102, null],
    "meter_unit": 1e15, "meter": [[40,1598],[75,4836]]
  },
  "comparison_level": 2
}
```

## Interpreting the output

- Fill in the full preset before comparing damage. Missing values inherit class defaults. Use elapsed battle time. Meter pairs use seconds and cumulative displayed values in a single unit. For example 4.836 AB is 4836 AA with meter_unit 1e15.
- The meter requires Bishop. During the summon, direct hits can fall anywhere within the full direct damage budget. Each interval has its own bounds. Adding all upper bounds would count that budget repeatedly. Uniform damage rows remain spread over the run. The bounds describe timing uncertainty only.
- All observation windows use inclusive milliseconds in chronological order without overlap per series. Omit hidden observations. Supply count only when the full count is known. Cast starts differ from hits and projectile arrivals.
- down_starts and down_ends score KO separately from stuns keyed by actor. A manually pinned first_down cannot independently validate the first KO. Match subsequent spacing separately.
- potions and music_box accept windows. Set all_potions true only with a complete potion list. offset_ms measures prediction minus midpoint by ordinal. pulse_mp uses post-recovery MP in order with null for missed readings. A qualifying threshold does not establish buff uptime independently.
- shares uses engine damage keys and percentages of total. Player rows include the altered rotation. Direct companion and support damage are separate. Missing observations remain unknown.
- peach windows sum first-dispel probability mass. Record gear and whether attempts were reset for a particular removal. A swap simulation holds preset stats fixed and excludes changes to permanent gear stats.
- comparison_level evaluates all companions at equal level. Rows are sorted by full build DPS. table_rank comes from the app. Default comparisons use the baseline plan. Companion skills always run on auto. With independent true the optimizer can adjust the player's skill holds, summon timing and potion choice for each companion. Compare ranks within a scenario because the no-companion reference can change. own_pct, support_pct and rotation_pct are additive points of gain against that reference.

## December 20 stage 20 check

The reconstructed opening put Bishop first by 0.95% over Wind Archer. Removing opening holds put Wind Archer first. Both fixed plans matched the table across all 16 slots. Replanning the player's actions for each companion put FP Mage first and Bishop third versus fourth on the baseline table. One recording cannot establish the actual ordering.

The 75 s simulation with inferred opening holds produced 7.791 AB. The unoptimized recording reached 4.836 AB. A separate player-reported partial execution reached about 7 AB. The simulation pins initial holds, not every actual cast. These are different executions, so the gap cannot establish formula error or validate an optimum. At 20 s it was low by 0.052 AB and at 40 s high by 0.628 AB before summoning. Inspect the 20–35 and 60–70 s burst windows. Moving the first KO from 24 to 23.3 s still predicted 7.659 AB. Suppressing KO entirely contradicted the recording. Match actual player actions and preset stats before attributing any residual to KO or status damage. The potion sequence ran about two seconds early with correct 12 s spacing. Fourteen of sixteen MP threshold classifications agreed. No empirical per-skill shares or Peach result were available.

## Measuring planner performance

Run the same command in separate Python 3.11 processes on both revisions. Alternate revisions and compare the median of at least three runs with similar machine load.

```sh
PYTHONHASHSEED=0 python3 tests/benchmark_rotation.py tests/golden/fp_mage_owner_breakthrough_inputs.json --job fp_mage
PYTHONHASHSEED=0 python3 tests/benchmark_rotation.py run.json --replan
```

The first command takes an inputs-only preset. The second reads a local validation record and frees the player’s holds and summon time (the MP potion is the constant rule of `timeline.trigger_for`: nothing to free). Omit `--replan` to preserve recorded settings. The timer covers model construction including the planner. Peak memory includes the Python process and result serialization. Neither metric includes the web server or network.

Compare `result_sha256` before interpreting timings. It covers the entire serialized model result, including action times and labels. A difference warrants a field-by-field check because even ordering or display changes can change the digest.

## Comparing feature costs across classes

```sh
PYTHONHASHSEED=0 python3 tests/benchmark_features.py
PYTHONHASHSEED=0 python3 tests/benchmark_features.py bishop
```

The benchmark starts a fresh process per class. Each uses a synthetic level 150 World Boss preset with Bishop at level 2. It times just the stats section, an equipment swap, then both cube tracks on default empty gear in one request. The latter two can reuse character calculations. Times are in seconds. Compare each feature’s result digest and the count of stat builds between revisions. Worn lines, separate web requests and other content can yield different timings.
