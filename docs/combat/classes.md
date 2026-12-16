# Class models and skill growth

The [class directory](../../engine/classes/) contains the job-specific calculations. Match the filename to [engine data](../../engine/data/) and the class ID in the API. For example, compare [FP Mage](../../engine/classes/fp_mage.py) with its [data](../../engine/data/fp_mage.py). Check the numeric skill ID as well as the display name. A child operation may share a label with its parent.

## Change one skill

1. Start at the shared [model](../../engine/common/model.py) and follow the class input through its unlock, learned level and any level bonuses. Check both sides of the unlock level.
2. Use [factors.py](../../engine/common/factors.py) to inspect the operation and its factor column. For extended curves check [extended_factors.py](../../engine/data/extended_factors.py). Compare levels 1, 300 and 301. The workbook compatibility switch clamps at 300. Production can extrapolate supported curves.
3. Trace the coefficient into the class damage row. Determine whether its value represents one hit, a whole cast or a rate. Multiplying an already aggregated row by the hit count again inflates every comparison.
4. For timing changes, match the row to [player casts](../../web/src/lib/playerCasts.json) and inspect [projection](../../engine/common/event_damage.py). MP has its own level rule described in [Rotations](rotation.md).
5. Check the calculator and a stat change through [sensitivity.py](../../engine/sensitivity.py). A correct baseline can still hide a stale cached coefficient after a level change.

Run `.venv/bin/python tests/run_all.py --class fp_mage` from the repository root, substituting the affected ID. For a shared factor change run the full suite. Keep workbook compatibility differences documented separately from game evidence.
