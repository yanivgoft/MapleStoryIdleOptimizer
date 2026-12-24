#!/usr/bin/env python3
"""ENGINE-ONLY (prototype): the cheap estimate of the Chapter Breakthrough goal progress / weights (engine/common/goal_estimate.py, docs/combat/goal_weight_estimate.md).

    python3 tests/golden/test_goal_estimate.py        (also pytest-collectable)

The prototype is NOT wired into the engine; this file pins what the research measured so that a later change of the prototype, the replay tables or the replay itself shows up:

* the boss HP is the same multiple (0.1305483...) of the pack's cumulative HP in all 418 stages, so the needed DPS of the two branches follow from the HP tables alone;
* the owner's hypothesis taken literally (efficiency 1: every ledger dollar lands) is far off, the class table is an order of magnitude, one TRUE calibration followed by a ratio rescale is accurate
  for multiplicative stat changes and not for rotation changes: the error bounds below are the ones MEASURED on ``goal_estimate_cases.json`` (144 true replay readings of 6 classes x 2 stages x
  with / without companion x 6 stat variants, made with the production ``goals.progress`` bisection), not tolerances;
* two live cases against the production derivation (``goals.progress`` of the plain-rotation baseline).
"""
import json
import sys
import time
import unittest
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import snapshot_common as SC  # noqa: E402
from engine.common import goal_estimate as E, goals as G  # noqa: E402
from engine.common.placement import branch_totals  # noqa: E402
from engine.data.rush_hp import STAGES  # noqa: E402

CASES = json.loads((HERE / "goal_estimate_cases.json").read_text())
MULTIPLICATIVE = ("boss_damage+10", "normal_damage+50", "final_damage x1.5")
ROTATION = ("skill_damage+50", "attack_speed+10")


def features(case, kind="tl"):
    chapter, stage = case["stage"].split("-")
    return E.Features(case[kind + "_boss"], case[kind + "_normal"], (float(chapter), float(stage)), case["T_norm"], case["T_boss"])


def groups():
    out = defaultdict(dict)
    for c in CASES:
        out[(c["cid"], c["comp"], c["stage"])][c["pert"]] = c
    return out


def errors(fn, perts):
    """|weight error| in points of every (calibration base, variant) pair whose base is inside the open goal interval (what a user in the interesting regime looks like)."""
    out = []
    for d in groups().values():
        base = d["base"]
        if not (0.05 < base["p_n"] < 1.2 and 0.05 < base["p_b"] < 1.2):
            continue
        out.extend(abs(fn(base, d[p]) - d[p]["w"]) * 100 for p in perts)
    return out


def calibrated(kind):
    return lambda base, c: E.rescale(E.calibrate(features(base, kind), base["p_n_u"], base["p_b_u"]), features(c, kind)).weight


class NeededDamage(unittest.TestCase):
    def test_the_boss_hp_is_the_same_multiple_of_the_packs_cumulative_hp_in_every_stage(self):
        self.assertEqual(len(STAGES), 418)
        self.assertLess(max(abs(E.hp_ratio(s) / E.HP_RATIO - 1) for s in STAGES), 1e-9)       # measured spread 1.6e-11
        self.assertAlmostEqual(1 / E.HP_RATIO, 7.6603, 3)

    def test_needed_dps_follow_from_the_hp_tables_and_the_phase_lengths(self):
        boss, pack = E.stage_hp((40, 2))
        x, y = E.needed_dps((40, 2), 20.0, 16.5)
        self.assertEqual((x, y), (pack / 20.0, boss / 16.5))
        self.assertAlmostEqual(x / y, E.needed_ratio(20.0, 16.5), 9)           # (the constant HP_RATIO is rounded to 1e-11)
        self.assertAlmostEqual(E.needed_ratio(20.0, 16.5), 6.3195, 4)           # the ratio of the owner's hypothesis: 7.66 x T_boss / T_normal
        self.assertAlmostEqual(E.needed_ratio(19.0, 16.753), 6.7541, 4)

    def test_the_hypothesis_taken_literally_overstates_the_pack_by_far(self):
        errs = errors(lambda base, c: E.estimate(features(c)).weight, ("base",))
        self.assertEqual(len(errs), 23)
        self.assertGreater(sum(errs) / len(errs), 30.0)                          # measured 30.85 points of weight on average, 1 of 23 cases within 5 points
        self.assertLessEqual(sum(e < 5 for e in errs), 1)


class Algebra(unittest.TestCase):
    F = E.Features(2.0e17, 1.3e18, (40.0, 2.0), 20.0, 16.5)

    def test_calibration_reproduces_its_own_measurement(self):
        cal = E.calibrate(self.F, 0.80, 0.70)
        got = E.rescale(cal, self.F)
        self.assertAlmostEqual(got.p_normal, 0.80, 12)
        self.assertAlmostEqual(got.p_boss, 0.70, 12)
        self.assertAlmostEqual(got.weight, G.weight_of(0.80, 0.70), 12)

    def test_progress_follows_the_dps_ratio_per_branch(self):
        cal = E.calibrate(self.F, 0.80, 0.70)
        more_boss = self.F._replace(boss_dps=self.F.boss_dps * 1.1)
        got = E.rescale(cal, more_boss)
        self.assertAlmostEqual(got.p_boss, 0.77, 12)
        self.assertAlmostEqual(got.p_normal, 0.80, 12)
        both = E.rescale(cal, self.F._replace(boss_dps=self.F.boss_dps * 1.25, normal_dps=self.F.normal_dps * 1.25))
        self.assertAlmostEqual(both.p_normal / 0.80, both.p_boss / 0.70, 12)

    def test_a_capped_measurement_cannot_calibrate(self):
        with self.assertRaises(ValueError):
            E.calibrate(self.F, G.P_MIN, 0.7)                                   # read at the floor: the ratio is unknown
        E.calibrate(self.F, 1.5, 0.7)                                           # an UNCAPPED 150 % is fine (the weight itself still clips at 120 %)
        self.assertEqual(E.estimate(self.F, E.Efficiency(10.0, 10.0)).weight, G.weight_of(G.MARGIN, G.MARGIN))

    def test_recalibration_is_asked_for_rotation_stats_only(self):
        before = dict(boss_damage=40, normal_damage=25, attack_speed=20, level=140, companion_choice="Blaze Wizard", chapter_stage="40-2")
        self.assertFalse(E.needs_recalibration(before, dict(before, boss_damage=90, normal_damage=75, final_damage=30)))
        for key, value in (("attack_speed", 21), ("level", 141), ("companion_choice", "None"), ("chapter_stage", "40-3"), ("skill_cooldown_decrease", 3)):
            self.assertTrue(E.needs_recalibration(before, dict(before, **{key: value})), key)

    def test_the_weight_slope_is_the_derivative_and_the_tolerance_shrinks_towards_the_cliff(self):
        p_n, p_b = 0.757, 0.710
        fd = (G.weight_of(p_n * 1.01, p_b) - G.weight_of(p_n, p_b)) * 100
        self.assertAlmostEqual(E.weight_slope(p_n, p_b), fd, 1)
        self.assertEqual(E.weight_slope(1.3, 0.7), 0.0)                         # beyond the cap the weight is flat
        tol = [E.tolerated_rho_error(p) for p in (0.5, 0.75, 0.9, 1.0, 1.1, 1.15)]
        self.assertEqual([round(t, 3) for t in tol], [0.28, 0.12, 0.067, 0.04, 0.018, 0.009])      # relative error of p_normal / p_boss that costs 5 points of weight (rho = 1)
        self.assertEqual(sorted(tol, reverse=True), tol)


class Measured(unittest.TestCase):
    """The bounds are the measured ones (144 readings, 2026-12-24); a better prototype re-pins them, a worse one fails."""

    def test_the_fixture_is_what_was_measured(self):
        self.assertEqual(len(CASES), 144)
        self.assertEqual(len(groups()), 24)
        self.assertTrue(all(len(d) == 6 for d in groups().values()))

    def test_class_table_without_any_replay_is_an_order_of_magnitude(self):
        errs = errors(lambda base, c: E.class_estimate(features(c), c["cid"], c["comp"]).weight, ("base",))
        self.assertEqual(len(errs), 23)
        self.assertLessEqual(sum(errs) / len(errs), 3.63)                        # measured 3.629 (late-game level 140 characters at chapters 20 / 40, the table's own regime)
        self.assertGreaterEqual(sum(e < 5 for e in errs), 18)                    # 18 of 23 within 5 points; the worst is 23.2 points
        self.assertLessEqual(max(errs), 23.17)
        generic = errors(lambda base, c: E.estimate(features(c), E.GENERIC_EFFICIENCY[c["comp"]]).weight, ("base",))
        self.assertLessEqual(sum(generic) / len(generic), 9.79)                  # measured 9.781: without the class the efficiency is a guess
        self.assertGreater(sum(generic) / len(generic), 3.63)

    def test_one_calibration_follows_multiplicative_stat_changes(self):
        for kind, mean, p90, worst in (("tl", 0.88, 3.03, 7.51), ("avg", 0.87, 2.69, 7.51)):
            errs = errors(calibrated(kind), MULTIPLICATIVE)
            self.assertEqual(len(errs), 69)
            self.assertLessEqual(sum(errs) / len(errs), mean, kind)             # measured 0.873 / 0.866 points of weight
            self.assertLessEqual(sorted(errs)[int(0.9 * len(errs))], p90, kind)
            self.assertLessEqual(max(errs), worst, kind)
            self.assertGreaterEqual(sum(e < 5 for e in errs), 66, kind)         # 66 of 69 within 5 points
        frozen = errors(lambda base, c: base["w"], MULTIPLICATIVE)               # what 'compute once and keep' costs after +10 % boss / +50 % normal / x1.5 damage
        self.assertGreaterEqual(sum(frozen) / len(frozen), 15.3)                 # measured 15.37: the frozen weight is only good for small steps
        self.assertLessEqual(sum(e < 5 for e in frozen), 28)

    def test_one_calibration_does_not_follow_rotation_changes(self):
        errs = errors(calibrated("tl"), ROTATION)
        self.assertEqual(len(errs), 46)
        self.assertLessEqual(sum(errs) / len(errs), 5.92)                        # measured 5.912: skill damage +50 and attack speed +10 move the efficiency itself
        self.assertLessEqual(max(errs), 27.10)
        self.assertLessEqual(sum(e < 5 for e in errs), 23)                       # only 23 of 46 within 5 points: these stats need a new calibration

    def test_the_estimate_costs_microseconds(self):
        f = features(CASES[0])
        t0 = time.perf_counter()
        for _ in range(2000):
            E.estimate(f, E.GENERIC_EFFICIENCY[False])
        self.assertLess((time.perf_counter() - t0) / 2000, 0.0005)              # < 0.5 ms per call (measured ~10 us); the true derivation is 100 - 700 ms


class Live(unittest.TestCase):
    """Against the production derivation: ``goals.progress`` of the plain-rotation baseline."""

    def build(self, cid, stage, comp, final_damage, **over):
        m = SC.class_module(cid)
        inp = SC.make_inputs(m, "Breakthrough", "late", comp, chapter_stage=stage)
        inp["timeline_mode"] = m.defaults("Breakthrough").get("timeline_mode", "Timeline")
        inp["final_damage"] = final_damage
        inp.update(over)
        return m.model(dict(G.character_of(inp), timeline_hold=(), timeline_potion=None, _no_sweet_spot=True, _goal=G.BASELINE)), inp

    def check(self, cid, stage, comp, final_damage, bounds):
        base, inp = self.build(cid, stage, comp, final_damage)
        p_n, p_b = G.progress(base)
        self.assertTrue(0.05 < p_n < 1.2 and 0.05 < p_b < 1.2)
        f0 = E.features_of(base)
        self.assertEqual((f0.boss_dps, f0.normal_dps), branch_totals(base))
        self.assertEqual(f0.stage, (float(stage.split("-")[0]), float(stage.split("-")[1])))
        cal = E.calibrate(f0, p_n, p_b)
        for name, over, bound in bounds:
            if name == "boss_damage+10":
                over = dict(boss_damage=inp["boss_damage"] + 10)
            elif name == "normal_damage+50":
                over = dict(normal_damage=inp["normal_damage"] + 50)
            other, _ = self.build(cid, stage, comp, over.pop("final_damage", final_damage), **over)
            true = G.weight_of(*G.progress(other))
            got = E.rescale(cal, E.features_of(other)).weight
            self.assertLessEqual(abs(got - true) * 100, bound, (cid, stage, name))

    def test_hero_without_companion_at_40_2_is_followed_to_a_fraction_of_a_point(self):
        # measured 0.15 / 0.11 / 0.00 points
        self.check("hero", "40-2", False, 1680808341.00814, [("boss_damage+10", None, 0.16), ("normal_damage+50", None, 0.12), ("final x1.5", dict(final_damage=round(1680808341.00814 * 1.5 + 50, 6)), 0.001)])

    def test_fp_mage_with_companion_at_20_2_shows_the_limit_of_a_ratio_rescale(self):
        # measured 0.01 / 3.45 / 3.93 points: a weak pack branch (p 0.39) is not linear in the damage (kills feed the field skills), still inside 5 points
        self.check("fp_mage", "20-2", True, -53.282039, [("boss_damage+10", None, 0.02), ("normal_damage+50", None, 3.46), ("final x1.5", dict(final_damage=round(-53.282039 * 1.5 + 50, 6)), 3.94)])


if __name__ == "__main__":
    unittest.main()
