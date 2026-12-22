# Rotation search checks

Run `python3 tests/benchmark_windows.py` from the repo root with Python 3.11.
The tab-separated output covers 16 classes and 10 content types. Compare
rows by class and content. Use the same inputs and Python version on both
branches. For a change in percent, calculate 100 × (new score / old score − 1).

The fixture uses level 200, 57.3% attack speed, 300% damage, level 4 Bishop,
Old Music Box and Peach Tree at one star, Hexagon Necklace at five stars,
and the class and content defaults for everything else. Potion search is
disabled. This isolates placement decisions. The score is relative to the
unheld plan, with the engine's usual phase weighting in mixed content.
Search seconds measure the placement call alone. Four processes run
concurrently, so timings depend on machine load.

## World Boss summon audit

Run `python3 tests/benchmark_windows.py --summons`. For each class the
audit keeps the chosen player holds, removes the summon tag and replays
each whole-second summon from 6 through 74 seconds on the default stage.
The companion runs on auto. The comparison includes the chosen fractional
time. A positive remaining gain flags a missed timing. A zero gap does
not rule out better subsecond timings, a different combination of holds,
or a different result with other companions or presets.

## Historical results before the pipeline rebase against a4fcef1

With the search at 276984b, 151 scores stayed unchanged, nine improved
and none decreased. All gains were on World Boss. No whole-second summon
improved on the final plan for any of the 16 classes.

| Class | Score gain | Summon seconds elapsed, before → after |
| --- | ---: | ---: |
| FP Mage | 0.633% | 44.65 → 40 |
| Hero | 0.255% | 45 → 45 |
| Blaze Wizard | 0.156% | 45 → 45 |
| Paladin | 0.765% | 44.65 → 43 |
| Bishop | 0.106% | 44.65 → 44 |
| Dark Knight | 0.142% | 45 → 42 |
| Corsair | 0.170% | 44.65 → 22 |
| Night Lord | 0.678% | 24 → 23 |
| Night Walker | 0.501% | 24 → 39 |

Music Box keeps its 24 rotation evaluations. World Boss support alignment
can evaluate 15 player plans instead of 12. With a reachable Music Box
and an automatic summon, the final pass can evaluate eight more timings
after the player holds change. Manual summon pins bypass that final pass.

## Pipeline rebase onto 7f4203f

Compare fc27de7 to 3e8cdad to isolate the performance changes. All 160
scores and selected summon times matched exactly. Summed search time
was 181.46 s before and 171.33 s after in one four-process run. These
are sums of individual timings, not elapsed wall time or a service SLA.

The separate FP Mage owner fixture in tests/golden uses Wind Archer.
With tests/benchmark_rotation.py and --replan, the complete serialized
result hash matched before and after the performance changes. One baseline
took 10.34 s at 157.6 MiB peak. Two subsequent runs took 9.71 and 9.68 s
at 161.0 and 161.3 MiB. These numbers precede the final summon comparison.
The toxin cache keeps at most three recent schedules per thread. Stack
and toxin checkpoints require matching tolerance and identical event
prefixes, and stack checkpoints also require matching fight cutoffs.

The new pipeline can alter player holds after summon selection. The
closing comparison added in 9f5fbd5 recovered three missed whole-second
timings in the Bishop fixture. No whole-second replay scored higher after
that change. Times here are seconds elapsed since the start.

| Class | Earlier search | Closing comparison | Gain |
| --- | ---: | ---: | ---: |
| FP Mage | 44.65 | 57 | 1.459% |
| Ice/Lightning Mage | 58 | 56 | 0.128% |
| Night Lord | 23 | 22 | 0.010% |
