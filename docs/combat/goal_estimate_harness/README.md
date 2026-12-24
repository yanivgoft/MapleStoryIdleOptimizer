# Goal-weight estimate: research harness (2026-12-24)

Scratch scripts behind `docs/combat/goal_weight_estimate.md` (kept for reproducibility, not part of any test run and not imported by the engine).  Run with Python 3.11 and
`PYTHONHASHSEED=0` from the repo root; every runner writes JSON lines (`/tmp/estimate_*.jsonl` in the report) that the `an*.py` scripts read.

* `est_lib.py` - `features(model-builder, inputs)`: the TRUE goal progress through the production bisection (`goals.progress`, capped like production and uncapped), the cheap features (plain-rotation
  timeline build and Average-mode build: boss / normal DPS, HP, phase lengths) and timings.
* `run_matrix.py` (16 classes x stages x companion x damage ladder + boss / normal +50), `run_pert.py` (28 stat perturbations around a mid-range base), `run_level.py` (every level 80 - 200),
  `run_curve.py` (all 418 stages), `run_comp.py` (17 companion choices).
* `an3.py` (heuristic schemes), `an_pert2.py` (frozen weight vs calibrated rescale), `an_level.py` (milestone step tables), `an_curve.py` (efficiency over the stages).

The runners are CPU heavy (a full matrix is minutes with 3 processes); the character is scaled with `final_damage` so that the boss progress sits near 0.75 (a pure multiplier: the replay is scale
invariant except for the HP it is compared with).

## FP Mage truth-table pilot (section 11 of the report)

* `fp_pilot.py` - the reference character, the 5850-entry table (`table`), the stage factors (`stages`), random held-out characters (`heldout ... A|B|A0`), axis probes (`axis`), the no-companion table on the
  real breakpoints (`tablereal`).  `fp_breakpoints.py` - breakpoint sweeps (cast-count signature) and fine true grids; `fp_robust.py` / `fp_robust_an.py` - jitter of the true weight against the table's;
  `fp_attack.py` - the attack-speed shift of the weight over 12 classes; `fp_eval3.py` - step-lookup evaluation (identity, flag, snapshot + windows decompositions); `fp_real.py` - real breakpoints against fixed brackets
  in weight points.
* First pass (16-companion table with linear interpolation, before the owner's step-lookup refinement; needs the first-pass rows, kept outside the repo): `fp_eval.py`, `fp_eval2.py`, `fp_companion.py`,
  `fp_ablation.py`, `fp_axes.py`.
* The shipped data: `python3 data/porting/goal_efficiency.py` (rebuild, ~20 minutes with 3 processes) -> `engine/data/goal_efficiency.py`; `--check` recomputes six entries (the test does the same).
