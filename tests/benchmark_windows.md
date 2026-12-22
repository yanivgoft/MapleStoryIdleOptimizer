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

## Results against a4fcef1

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
