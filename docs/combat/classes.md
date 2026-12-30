# Class models and skill growth

The [class directory](../../engine/classes/) contains the job-specific calculations. Match the filename to [engine data](../../engine/data/) and the class ID in the API. For example, compare [FP Mage](../../engine/classes/fp_mage.py) with its [data](../../engine/data/fp_mage.py). Check the numeric skill ID as well as the display name. A child operation may share a label with its parent.

## Change one skill

1. Start at the shared [model](../../engine/common/model.py) and follow the class input through its unlock, learned level and any level bonuses. Check both sides of the unlock level.
2. Use [factors.py](../../engine/common/factors.py) to inspect the operation and its factor column. For extended curves check [extended_factors.py](../../engine/data/extended_factors.py). Compare levels 1, 300 and 301. The workbook compatibility switch clamps at 300. Production can extrapolate supported curves.
3. Trace the coefficient into the class damage row. Determine whether its value represents one hit, a whole cast or a rate. Multiplying an already aggregated row by the hit count again inflates every comparison.
4. For timing changes, match the row to [player casts](../../web/src/lib/playerCasts.json) and inspect [projection](../../engine/common/event_damage.py). MP has its own level rule described in [Rotations](rotation.md).
5. Check the calculator and a stat change through [sensitivity.py](../../engine/sensitivity.py). A correct baseline can still hide a stale cached coefficient after a level change.

Run `.venv/bin/python tests/run_all.py --class fp_mage` from the repository root, substituting the affected ID. For a shared factor change run the full suite. Keep workbook compatibility differences documented separately from game evidence.

## Shadow Partner (Night Lord and Shadower)

The parent passives 93030 and 103050 enable 93031 and 103051 on a 500 ms
timer. The child rows specify OnAttack, TriggerTarget, ratio 250/1000,
GetDamageR with values 840, Dot, 1, factor 21, and DelayMs 500.
The damage coefficient starts at 84%. Masteries 90135 and 100135 add
100% at level 68. Maple Hero 94100 and 104100 apply FinalDamage 500
with factor 23 to operation 1 of the corresponding child. The level
of the child follows the third-job parent. The Maple Hero bonus uses
the fourth-job level.

Only workbook compatibility mode applies the legacy average multiplier.
The production ledger prices a single skill hit, with the mastery and
Maple Hero attached to that hit. The companion's own attack unit excludes
the proc. Support damage attributed to a companion can still change
because it depends on the player's output.

The timeline uses expected hits, not sampled RNG. Each eligible contact
on each enemy gets one roll, irrespective of its line count. The class data
lists the modeled sources in PARTNER_SOURCES. Direct rows use contact times,
while Assassin's Mark and pocket rows use their expected target counts.
The child cannot trigger itself. Poison and other periodic DoT damage
are excluded. Exact cross-passive eligibility, including Shadow Shifter
counterattacks (currently excluded), has not been validated in a live
trace. The 500 ms initial timer assumes activation at the first timer tick.
Average mode uses branch attack rates without simulating start or end clips.

The timeline rejects hits at or beyond the cutoff and does not transfer
a normal monster's pending hit to the boss. Breakthrough HP replay reserves
the victims actually struck and discards hits on dead or escaped enemies.
The existing replay approximations for parent targeting still apply.

Run `python tests/golden/test_shadow_partner.py` in extended mode and
`python tests/run_all.py --class night_lord` and
`python tests/run_all.py --class shadower` for workbook and API coverage.
The standalone workbook builder checks already differ on main for
Sudden Raid, Toxic Venom and the Smokescreen mastery note. This change
does not update the spreadsheet formulas.
