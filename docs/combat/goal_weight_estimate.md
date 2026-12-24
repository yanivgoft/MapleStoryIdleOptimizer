# Chapter Breakthrough goal weights: can a cheap formula replace the replay? (research, 2026-12-24)

Question (owner, 2026-12-24): small stat tweaks barely move the Breakthrough boss / normal weights, so (a) compute the weights once per content (a "Recalculate weights" button) and
(b) find a cheap formula from the stats to the weight ratio, starting from "the ratio of the needed normal DPS to the boss DPS is about the ratio of the boss HP to the cumulative HP of the normals;
if it is not constant, calculate the curve", then per-class milestone levels with a distribution factor.

Everything below was measured on branch `claude/goal-estimate` (from `claude/goal-weights` e423be4) with the production derivation (`goals.progress`: bisection on `rush_replay.simulate(scale=...)`)
as the truth.  HP, movement and boss tables are given inputs; only code and logic were reviewed.  The harness is in `docs/combat/goal_estimate_harness/`, the prototype is
`engine/common/goal_estimate.py` (not imported by production), its pins `tests/golden/test_goal_estimate.py` + `goal_estimate_cases.json`.

## Verdict in six lines

1. **The needed-DPS half of the hypothesis is exactly right and trivial**: the boss HP is the same multiple of the cumulative normal HP in all 418 stages (`HP_RATIO` = 0.130548303, spread 1.6e-11),
   so the needed ratio is `7.66 x T_boss / T_normal` = 5.7 - 7.1 everywhere.  There is no curve over the stages to calculate.
2. **The achieved half is not the DPS ratio.**  Progress = `e x DPS x T / HP` per branch with an efficiency `e` the replay decides: boss `e` = 1.00 without a companion (10 of 16 classes; 0.88 - 0.97 for the others) and 0.69 - 0.87
   with one; pack `e` = 0.3 - 1.0 by class, level, skill mix, stage layout and companion.  With `e` = 1 (the hypothesis as stated) the weight is wrong by 31 points on average (1 case in 23 within 5 points).
3. **A class table without any replay is an order of magnitude, not enough**: mean 3.5 points, 84 % of cases within 5 points (leave-one-stage-out), but 55 - 65 % when the character's level / stats differ from the
   table's (mean 9 - 12 points).  The pack efficiency moves 25 - 35 % with level milestones, 10 - 25 % with the skill mix, +-15 % with the companion identity, +-20 % with the stage layout in some classes.
4. **One true calibration plus a cheap ratio rescale is accurate where it should be**: +10 % damage-type stats 0.4 points mean (99 % within 5), +50 % 1.5 points (93 %), owner profile <= 0.3 points for damage / boss / normal / crit / defence penetration / final damage; it is
   not for stats that change the rotation (attack speed, cooldown, buff duration, target count, skill mix, level, companion, stage): 4.6 - 6.7 points mean, 64 - 70 % within 5.  Those need a new calibration.
5. **The true derivation is cheap**: 0.03 - 0.24 s per character for the 16 sample classes (median 0.10 s), 0.5 - 0.7 s for the owner profile, i.e. about 1 s of the ~31 s of a `compute` (two derivations: the
   typed-artifact strip builds a second character).  The 5 - 15 s are the placement / potion search, which a frozen weight does not shorten (a stat change is a new character for the search memo anyway).
6. **The weight function has a cliff, and that is the dominant error of every scheme**: progress is read only up to 120 %, so a goal at >= 120 % gives its branch 2 % and both goals give 50 %: a damage change of any size
   that carries the last open goal across 120 % flips the weight by up to 48 points (2 % <-> 50 %, 98 % <-> 50 %).  Inside the open interval the weight is flat (realistic characters sit at w = 0.52, p10 - p90 0.38 - 0.62).

**Recommendation: (B)** - the "Recalculate weights" button runs the true derivation once, returns the UNCAPPED progress of both goals, and the app rescales by the Average-mode DPS ratio (2 ms) for
multiplicative stat changes; any rotation key (list below) or a different stage / companion / level triggers a new derivation (0.03 - 0.7 s, so it can simply be automatic).  Not (A), not (C): see the last section.

## 1. What decides the goal progress

`goals.progress` finds, per goal, the smallest multiplier `m*` of the baseline's damage on that branch at which the replay still clears the goal; `p = 1 / m*`.

* Boss.  The replay credits `boss_dps x T_boss` of damage in total (`rush_replay.report`: `unit = boss x duration / sum(w)`), spread over the boss's impact times, and counts only what lands before
  the boss reaches the wall or the clock ends.  So `p_boss = e_boss x boss_dps x T_boss / boss HP` is closed-form; `e_boss` is the landed share: 1.00 for 10 of 16 classes without a companion
  (corsair 0.96, dark knight 0.97, night lord 0.91, shadower 0.89, marksman 0.88, wind archer 0.88), 0.69 - 0.87 with a companion (the companion's hits are scheduled at fixed instants, some after the wall).
* Pack.  The replay re-derives every row's per-target damage from the ledger (`unit = normal x split / (priced targets x weight)`), then asks how many of the 57 monsters stand inside each skill's area when it
  lands, drops overkill, and lets one escape fail the run.  `p_normal = e_normal x normal_dps x T_normal / pack HP` with `e_normal` = hits that find a living target in range / hits the ledger priced.
* `T_normal` = `motion.split` (19 or 20 s), `T_boss` = fight length - split (14.8 - 19.6 s over the stages and classes, 16.5 s at 40-2 for most).

The owner's needed-DPS quantities, from the engine's own tables (`goal_estimate.needed_dps`): `X = pack HP / T_normal`, `Y = boss HP / T_boss`, and

| quantity | value |
|---|---|
| boss HP / cumulative normal HP, all 418 stages | 0.130548303 (max relative spread 1.6e-11) |
| needed ratio X / Y | 6.32 (T 20 / 16.5 s), 6.75 (19 / 16.75 s), 5.65 - 7.06 over the classes' own phase lengths |
| achieved ratio normal DPS / boss DPS, plain rotation, 16 classes, with / without companion, 40-2 | 6.2 - 16.8 (median 8.4) |
| true `rho = p_normal / p_boss` | 0.59 - 1.62 (median 0.95): the stages are built so that both goals are about equally hard |
| true `rho` / hypothesis `rho` (the efficiency ratio e_normal / e_boss) | 0.41 - 1.07, median 0.76 |

## 2. What was run

All scaled with `final_damage` (a pure multiplier; the boss progress of the base character is steered to ~0.75), production factor mode, timeline mode (plain rotation, fallback potion, as `goals._derive`).

| set | content | true readings |
|---|---|---|
| main matrix | 16 classes x chapters 20-2, 29-8, 32-2, 39-2, 40-2, 45-7, 50-18 x with / without Blaze Wizard Lv10 x 7 damage steps (x0.35 .. x2.2) + boss +50 + normal +50 | 2016 |
| other stat sets | the same classes at level 80 ("weak") and level 200 ("default" set), 20-2 / 32-2 / 40-2 / 50-18 | 2304 |
| perturbations | 28 stat changes (+10 / +50 damage, boss, normal, crit damage, skill damage, status, defence pen, final x1.1 / x1.5, attack speed, cooldown, targets, skill levels, buff duration, level +-10) around a mid-range base, 7 stages x 16 classes x companion | 6496 (6160 pairs) |
| level sweep | every level 80 - 200 at 40-2, 16 classes x companion | 3872 |
| stage curve | all 418 stages, fp_mage / hero / bowmaster / night_lord x companion | 3344 |
| companion identity | 17 companion choices (Lv10) x 4 classes x 32-2 / 40-2 | 136 |
| owner profile | FP Mage, Breakthrough 40-2 (p 0.757 / 0.710, w 0.4747), 28 perturbations, weight sweep 0.2 - 0.8 with Stat values and plan search | 28 + 7 runs |

Cost of the truth, measured: `goals.progress` median 0.10 s, p90 0.35 s, max 0.31 s unloaded (1.2 s on a loaded machine); timeline build 4 - 15 ms; Average-mode build 1 - 2 ms.  Owner profile 40-2: build
0.15 s + 0.53 s bisection.  A full owner `compute` (cProfile) spends 1.8 s of 84.8 s profiled (~0.9 s of ~31 s) in `goals._derive`, which runs twice (the typed-artifact strip builds a second character).

## 3. The hypothesis, scheme by scheme

Efficiency per branch from the replay (median over the damage ladder; it is flat along the ladder, +-1 %, so it is a property of the character).  Class table (level 140, chapters >= 39, plain-rotation
timeline features; `CLASS_EFFICIENCY` in the prototype):

| class | e_normal no comp / comp | e_boss no comp / comp | class | e_normal | e_boss |
|---|---|---|---|---|---|
| bishop | 0.90 / 0.74 | 1.00 / 0.83 | marksman | 0.58 / 0.42 | 0.88 / 0.84 |
| blaze_wizard | 0.59 / 0.46 | 1.00 / 0.87 | night_lord | 0.97 / 0.73 | 0.91 / 0.69 |
| bowmaster | 0.87 / 0.70 | 1.00 / 0.81 | night_walker | 0.80 / 0.55 | 1.00 / 0.82 |
| buccaneer | 0.51 / 0.33 | 1.00 / 0.80 | paladin | 0.87 / 0.66 | 1.00 / 0.85 |
| corsair | 0.48 / 0.44 | 0.96 / 0.77 | shadower | 0.77 / 0.57 | 0.89 / 0.74 |
| dark_knight | 0.87 / 0.68 | 0.97 / 0.87 | wind_archer | 0.39 / 0.58 | 0.88 / 0.83 |
| dawn_warrior | 0.76 / 0.51 | 1.00 / 0.81 | fp_mage | 0.76 / 0.52 | 1.00 / 0.80 |
| hero | 0.95 / 0.66 | 1.00 / 0.84 | ice_lightning_mage | 0.46 / 0.53 | 1.00 / 0.82 |

Weight error against the true weight, all 2016 main-matrix readings (including the cliff states), `w_hat = weight_of(e_n x dps_n x T_n / HP_n, e_b x dps_b x T_b / HP_b)`:

| scheme | features | mean | p90 | max | within 5 pts | rank corr |
|---|---|---|---|---|---|---|
| e = 1 (the hypothesis as stated) | timeline | 21.4 | 52.5 | 96 | 38 % | 0.37 |
| e = 1 | Average | 18.0 | 48.0 | 96 | 43 % | 0.35 |
| one e per companion flag, class free | timeline | 11.6 | 42.2 | 96 | 55 % | 0.53 |
| class x companion table, leave-one-stage-out | timeline | 3.5 | 8.4 | 90 | 84 % | 0.88 |
| class x companion table, all stages (in-sample) | timeline | 2.6 | 5.9 | 90 | 89 % | 0.92 |
| class x companion x stage (in-sample) | timeline | 0.7 | 2.2 | 28 | 97 % | 0.99 |
| (constant w = 0.5, for reference) | - | 7.7 | 13.5 | 42 | 40 % | - |

Class table without a stat-set match: calibrated on the level-140 set and applied to the level-80 set: 11.9 points mean, 55 % within 5; level-200 set: 9.2 points, 65 %.  Per class the worst are
dawn_warrior (13.9 mean) and bowmaster (13.5), whose pack efficiency changes with the stage layout (dawn_warrior 0.29 early / 0.51 late with a companion); the best are blaze_wizard, buccaneer, corsair,
hero, night_walker (< 1 point).  Companion or not makes no difference to the error (3.5 both).  Average-mode features calibrate worse as a table (mean 4.3) but are as good as the timeline
features once calibrated per character (section 5).

**Where it breaks.**  (a) Any character within a few percent of 120 % on a goal (the cliff).  (b) A different companion: with the same class, the pack efficiency over the 16 companions spans
0.56 - 0.90 (bowmaster 32-2), 0.48 - 0.75 (fp_mage) and the boss efficiency 0.60 - 0.93; the companion's implied efficiency also depends on the host (Blaze Wizard Lv10: 0.08 for bowmaster, 0.10 buccaneer, 0.36 blaze, 0.7 - 1.0 wind_archer),
because its stun / buff uplift scales with the host's damage.  (c) Level milestones (section 6).  (d) Stage layouts in some classes.  (e) Mist Eruption classes: FP Mage's Mist Eruption share of the pack
DPS grows 0 -> 13 % (level 103) -> 18 % (118) -> 30 % (122) while the pack efficiency FALLS 0.90 -> 0.84 -> 0.76 -> 0.66 (the ledger prices its many targets, the replay lands fewer): a formula that treats
Mist Eruption as "favours the normals" overstates the pack.

## 4. How the weight reacts (and the tolerance an estimator needs)

`w = (1.2 - p_n) / ((1.2 - p_n) + (1.2 - p_b))`, floored 2 % / 98 %, both >= 120 %: 50 %.

* Realistic characters (base progress ~0.75): w median 0.52, p10 0.38, p90 0.62 (min 0.02 for a pack goal already met).  Level 80 - 200 at 40-2: w median 0.51, p10 0.44, p90 0.59.  Constant 0.5 is within 5 points
  of the truth in 40 - 57 % of cases.
* Tolerance (`goal_estimate.tolerated_rho_error`): the relative error of `rho = p_n / p_b` (= of e_n / e_b) that moves w by 5 points, at rho = 1:

| p_boss | 0.5 | 0.75 | 0.9 | 1.0 | 1.1 | 1.15 |
|---|---|---|---|---|---|---|
| tolerated rho error for 5 points | 28 % | 12 % | 6.7 % | 4.0 % | 1.8 % | 0.9 % |
| points of weight per 1 % of p_normal error | 0.18 | 0.42 | 0.75 | 1.25 | 2.75 | 5.75 |

  An estimator with +-10 % efficiency error is invisible at p = 0.75 and visible above p ~ 0.9; no estimator is good beyond 1.1 because the cliff amplifies every error.

## 5. Small stat tweaks: freeze, or calibrate once and rescale

6160 (base, changed) pairs; the base has both goals open (220 of 224 groups); `w` error in points against the true weight of the changed character.

| change | frozen weight (a) mean / p90 / within 5 | calibrate once + rescale, timeline / Average features: mean / p90 / within 5 |
|---|---|---|
| +10 % damage, boss, normal, crit, status, def pen, final, all skills +10 | 1.8 / 3.5 / 94 % | 0.4 / 0.8 / 99 %  and  0.4 / 0.7 / 99 % |
| +50 % of the same | 13.4 / 34.7 / 36 % | 1.5 / 4.0 / 93 %  and  1.5 / 3.8 / 92 % |
| skill damage, attack speed +10 / +30, cooldown +3 / +8, targets +1 / +3, buff duration +10 / +30 | 6.8 / 15.6 / 56 % | 4.6 / 10.9 / 70 %  and  6.7 / 16.3 / 64 % |
| level -10 / +10 | 3.1 / 6.9 / 85 % | 1.3 / 3.4 / 95 %  and  1.5 / 3.9 / 93 % |

Rank correlation of the estimated weights with the true ones: 0.993 (multiplicative), 0.882 (rotation); frozen 0.833 / 0.711.

Owner profile (FP Mage + Blaze Wizard, 40-2, w = 0.4747): +10 % anything moves a frozen weight <= 1.3 points; boss +50 % 5.5, normal +50 % 7.3 (a stronger normal side pulls the weight to the boss), final damage x1.5
45.5 (both goals cross 120 %: the cliff); the rescale follows damage, boss / normal damage, crit damage, defence penetration and final damage within 0.3 points (status effect damage 1.1, skill damage +50 2.1, all skill levels +10 3.1).  Rotation changes: cooldown +3 moves the pack progress
0.81 -> 0.54 (the weight 17 points), buff duration +10 7.0, attack speed +10 4.5; the rescale misses them (15.4 / 6.6 / 5.2 points).  The efficiency does not scale with the size of such a change (attack speed
+10: 11 %, +30: 11 %; cooldown +3: 18 %, +8: 13 %): the rotation lands somewhere else, so ANY change of the rotation keys is a new calibration.  `ROTATION_KEYS` in the prototype lists them:
attack speed, cooldown decrease, buff duration, basic-attack targets, skill damage, basic attack damage, the skill levels, level, companion and its level and summon time, chapter-stage, content, max
enemies, total MP.

Calibration needs the UNCAPPED progress: `goals.progress` stops at 1.2, so a goal that is met has no usable ratio.  An uncapped bisection (cap 8, floor 0.002) costs 3 - 4 more replays (+0.05 - 0.6 s).

## 6. Milestones (levels), stage layout, companions

Level sweep, every level 80 - 200 at 40-2 (late stat set), pack efficiency `e_normal` per (class, companion):

| class (no comp) | e_n min / median / max | segments at 10 % (5 %) | class (comp) | e_n min / median / max | segments |
|---|---|---|---|---|---|
| bishop | 0.44 / 0.90 / 1.02 | 8 (9) | bishop | 0.29 / 0.74 / 0.77 | 6 (8) |
| buccaneer | 0.31 / 0.51 / 0.57 | 10 (17) | buccaneer | 0.27 / 0.33 / 0.71 | 10 (17) |
| hero | 0.45 / 0.94 / 0.98 | 6 (11) | hero | 0.31 / 0.66 / 0.70 | 5 (6) |
| fp_mage | 0.66 / 0.71 / 0.91 | 4 (16) | fp_mage | 0.46 / 0.51 / 0.73 | 4 (9) |
| ice_lightning_mage | 0.39 / 0.47 / 0.68 | 9 (19) | ice_lightning_mage | 0.49 / 0.53 / 0.75 | 5 (11) |
| shadower | 0.68 / 0.76 / 0.91 | 3 (6) | shadower | 0.42 / 0.58 / 0.68 | 10 (13) |
| night_lord | 0.83 / 0.97 / 0.98 | 3 (4) | night_lord | 0.55 / 0.72 / 0.73 | 4 (5) |
| (all 32 groups) | | 2 - 12 (4 - 19) | | | median 5 |

* A level-segment step table (new segment whenever `e` leaves +-10 % of the segment's first value) reproduces the swept weights: 0.7 points mean, 99 % within 5 (5 % segments: 0.4 points, 100 %);
  one constant per class and companion: 2.4 points, 84 %.  The table is ~5 rows per class / companion (median 5, range 2 - 12; from level 100: median 4, 1 - 8); the true runs to fill it are one per level checked, 121 here, offline.
* Weight steps at milestones are rare and small: of 3840 consecutive-level pairs 74 (1.9 %) move w by >= 5 points, 22 by >= 10 (max 39.7); per (class, companion) w ranges over levels 80 - 200 by a median
  10.7 points (p90 27, max 41) because the progress itself moves, not the efficiency alone.  FP Mage nocomp: w 0.37 - 0.46 over 100 levels although e_n moves 0.91 -> 0.66.
* **The table is not stable under other stats.**  The level-matched sweep value applied to the level-80 and level-200 SET (different skill levels, attack speed, crit ...) gives 5.8 / 7.7 points mean (75 % / 66 %
  within 5) against the set's own in-sample tables 0.8 / 0.9 (4 stages): the stat mix moves the pack efficiency 10 - 35 %.  Per-row efficiencies (non-negative least squares of the row DPS) did not beat one efficiency
  per class (2.2 vs 2.7 points, blocked cross-validation), so the mix cannot be absorbed in a row table either.
* Stage curve (418 stages, 4 classes): efficiencies are piecewise constant over the stages with a few plateau changes per class (hero nocomp alternates 0.85 / 0.95 by chapter; bowmaster with companion
  0.43 - 0.76 in three plateaus; night_lord constant 0.98 / 0.73 in all 418 stages); boss efficiency is stage-independent (night_lord with companion deviates in 26 stages).  A class constant over all 418 stages: 1.0 point mean, 90 % within 5; a per-chapter value: 0.4 points, 96 %.  Within a chapter the efficiency is the
  same in 50 % of cases (median spread 0), 17 % spread at p90.  So the "curve over the stages" is a handful of plateaus per class, small next to the level / stat-mix / companion effects.
* Companion identity: pack efficiency over 17 companion choices (Lv10), same class and stage: bowmaster 0.68 - 0.92, fp_mage 0.52 - 0.79, hero 0.66 - 0.92, night_lord 0.71 - 0.97 (none: 0.87 / 0.76 / 0.95 /
  0.98); boss efficiency 0.60 - 0.93.  A (class, comp flag) table averages +-15 %.

## 7. How much does a weight error matter downstream?

Owner profile 40-2, true w = 0.4747, Stat values (`sensitivity.run(which=["stats"])`, 40 - 88 s each) at forced weights 0.2 - 0.8 (`_goal` carrying the weight):

| row (pct gain per unit) | at 0.4747 | change per 5 points of w | note |
|---|---|---|---|
| normal damage | 0.1114 | +0.0118 (+10.6 %) | linear in w |
| boss damage | 0.1169 | -0.0111 (-9.5 %) | linear in w |
| basic attack target increase | 1.509 | +0.139 (+9.2 %) | |
| companion summon time | 0.152 | -0.026 (-16.9 %) | |
| skill level 4th / all / 2nd | 0.225 / 0.393 / 0.075 | +3.8 % / +2.0 % / -1.9 % | |
| attack speed, crit rate, skill damage, status effect damage, basic attack damage | | <= 1 % | |
| 12 other rows (damage, damage amp, final damage, crit damage, def pen, min / max damage, flat / % stats, skill level 1st) | | <= 0.2 % | independent of w |
| cooldown decrease, mp %, mp flat, buff duration, skill level 3rd | -1.49 / 0.033 / 0.0003 / 0.52 / 0.0035 | noise sd 40 - 360 % of the value | search chaos: the placement plan flips with any change, not driven by w |

So 5 points of weight move the boss / normal specific rows ~10 % of their value (0.011 - 0.012 percentage points of DPS per stat point) and nothing else that is not already search noise; the row ranking
(Spearman against the true-weight ranking, chaotic rows left out) stays 0.98 - 0.995 for w within +-0.18 of the truth and 0.93 - 0.94 at 0.2 / 0.8 (with the chaotic rows 0.68 - 0.99).  The plan: evaluated at the true weight, the plans found at w = 0.2 .. 0.8 reach
objectives 1.273 / 1.291 / 1.289 / **1.307** / 1.306 / 1.334 / 1.326 (boss DPS 2.14 - 2.21e17, pack 1.26 - 1.41e18): within +-0.1 of the truth +-1.4 %, farther out up to -2.6 %, and the plans from 0.65 and 0.8
score ABOVE the plan found at the true weight (+2.1 % / +1.5 %): the placement search itself is a +-2 % heuristic, larger than the weight effect.  The "visible" threshold (5 points, or 0.3 % on a row) is therefore
5 points for the boss / normal specific rows and nothing the user can see for the rest.

## 8. Prototype and speed

`engine/common/goal_estimate.py`: `stage_hp`, `hp_ratio`, `needed_dps`, `needed_ratio`, `features_of(model)`, `raw_progress`, `estimate(features, efficiency)`, `class_estimate`, `calibrate` / `rescale`,
`needs_recalibration`, `weight_slope`, `tolerated_rho_error`; pure functions on numbers (imports only the replay's data tables and `goals.weight_of`).  Pinned by `tests/golden/test_goal_estimate.py`
against 144 stored true readings (6 classes x 20-2 / 40-2 x companion x 6 variants) with the measured bounds:

| pinned | measured |
|---|---|
| e = 1 | 30.85 points mean, 1 / 23 within 5 |
| class table (23 interior bases) | 3.63 mean, 18 / 23 within 5, max 23.2 |
| class-free efficiency per companion flag | 9.78 mean |
| calibrate + rescale, +10 boss / +50 normal / x1.5 final (69 pairs) | timeline 0.87 mean / 3.03 p90 / 7.5 max, 66 / 69 within 5; Average 0.87 / 2.68 |
| frozen weight, same 69 pairs | 15.4 mean, 28 / 69 within 5 |
| calibrate + rescale, skill damage +50 / attack speed +10 (46 pairs) | 5.9 mean, 27.1 max, 23 / 46 within 5 |
| live: hero nocomp 40-2 vs `goals.progress` (boss +10, normal +50, final x1.5) | 0.15 / 0.11 / 0.00 points |
| live: fp_mage comp 20-2 | 0.01 / 3.45 / 3.93 points (a weak pack branch is not linear in the damage) |

Speed (16 classes, 40-2 and 29-8 with companion, 3 cold characters each): Average-mode build 1 - 2 ms (the cheap feature, a `compute` result's `boss_dps` / `normal_dps` of a timeline_mode "Average" build),
plain-rotation timeline build 4 - 15 ms, `estimate` / `rescale` 2 us, the true derivation (`goals.resolve`: build + bisection) 34 - 244 ms (median 98 ms), owner profile 0.7 s.
Estimate vs truth: 17 - 120x (Average features) or 7 - 40x (timeline features) faster per character, i.e. 30 - 240 ms saved against 31 s of search.

## 9. Recommendation

| option | accuracy ("never visibly different": |dw| < 5 points) | verdict |
|---|---|---|
| (A) heuristic only (class-free or class table) | 55 % - 84 % of cases within 5, mean 3.5 - 12 points, cliff errors 90 | **no**: not accurate, and the table breaks with level / skill mix / companion |
| (B) one true calibration per content + rescale | multiplicative +10 %: 99 %; +50 %: 93 %; owner profile <= 0.3 points; rotation stats: 64 - 70 % -> recalibrate | **yes**, with the recalibration rule |
| (C) per-class precomputed milestone table + formula | at its own stats: level steps 99 % within 5; other stat mix 66 - 75 %; stage / companion identity not covered; ~5 rows per class x 17 companions x 2 - 3 stage plateaus | **no**: too many dimensions, not stable |
| frozen weights without any rescale (the owner's (a) literally) | +10 %: 94 %; +50 %: 36 %; rotation: 56 % | fine for +-10 % damage tweaks, wrong for rotation stats and big steps |

What to build, in order:

1. **`goals.progress` returns the uncapped progress** (cap 8, floor 0.002; `weight_of` keeps clipping at 1.2 / 0.05): required for calibration, +0.05 - 0.6 s.
2. "Recalculate weights" stores `(p_n, p_b, features at calibration, the rotation key values)`; between recalculations the app rescales with the Average-mode branch DPS ratio
   (`goal_estimate.rescale`), and re-derives (it costs 0.03 - 0.7 s, so it can be automatic) when `needs_recalibration` fires, the stage / content changes, or the estimate lands within 10 % of the 120 % line
   (tolerance 4 % at p = 1 - the cliff amplifies the error).
3. **Fix the cliff before freezing anything**: the weight is discontinuous where a goal crosses 120 % (2 % / 98 % / 50 % flips), which makes the "true" weight itself jump by up to 48 points when a damage change of any size carries a goal across it and is why frozen weights fail the +50 % tests.  A soft read of the progress beyond the margin (for example the distance `max(0.05, 1.2 - p)` instead of `(1.2 - p)+`) would make the weight continuous, so that neither a frozen weight nor an estimate is amplified by the cliff.  This is a model decision for the owner; the effect was not measured here.
4. A frozen weight does not speed `compute`: the memo key of the placement / potion search is the character, so a changed stat re-runs the 25 - 35 s search whatever the weight does.

## 10. Limits

* Truth = production bisection with its own 1 % tolerance; the ratio rescale inherits a ~1 % noise (0.5 - 1.5 % in p).
* Characters are the engine's generic late-game sample (level 140 unless stated) scaled by `final_damage`, plus the owner's FP Mage profile; other real profiles (artifacts, potions, real stat mixes) were not available.
  The efficiency table is therefore a class-level illustration (level 140, chapters >= 39), not data to ship.
* Companions: Blaze Wizard Lv10 in the matrices, 17 identities at Lv10 for four classes; companion levels not varied.
* Only the plain-rotation baseline is measured (as `goals.py` does); the weights of a placed plan are not derived (they are never needed: the baseline is the definition).
* The level sweep fixes the stat set; level and skill mix were separated only through the level-80 / level-200 sets (confounded with attack speed, crit, skill levels).
* The plan comparison (section 7) is one profile and one seed of a heuristic search.
