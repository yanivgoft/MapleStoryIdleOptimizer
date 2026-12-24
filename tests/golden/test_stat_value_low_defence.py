#!/usr/bin/env python3
"""Def Pen / Crit Rate stat values at low enemy defence: what the Sensitivity numbers are TODAY (the owner decided NOT to change the Def Pen quantisation).

* The engine truncates the enemy's effective Defense to whole points (``engine/common/damage.py::effective_defense``), and the Def Pen row of the stat table probes
  "+1 % of the remaining room" (pen -> pen + (100 - pen) / 100 percentage points).  When that probe removes less than one whole defence point the row reads exactly 0
  (Chapter 1-2 defence 1 / 20 at any pen; defence 5160 at pen 99.5; ...), otherwise it is worth whole points: a staircase, not a smooth curve.
* Both values are never negative.  The Def Pen value falls as the penetration rises up to that one-point quantum (it is NOT strictly monotone: a larger pen can read one
  point MORE, e.g. Lv200 hero Breakthrough 10-1: pen 95 -> 0, pen 98 -> +1 point); the Crit Rate value never rises with the enemy's defence.

    PYTHONHASHSEED=0 python3 tests/golden/test_stat_value_low_defence.py        (also pytest-collectable)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")

from engine import sensitivity  # noqa: E402
from engine.classes import fp_mage, hero  # noqa: E402
from engine.common import goals  # noqa: E402
from engine.common.damage import effective_defense  # noqa: E402

STAGES = ("1-1", "2-1", "3-1", "5-1", "10-1", "20-1", "30-1", "39-2")           # enemy defence 1, 20, 200, 560, 1460, 3260, 5160, 7700
PENS = (0, 25, 50, 75, 90, 95, 98, 99, 99.5)


def inputs(cls, content, stage, pen, **extra):
    return dict(cls.defaults(content), level=200, timeline_mode="Average", typed_includes_artifacts=False, chapter_stage=stage, def_pen=pen, **extra)


def rows(cls, content, stage, pen, **extra):
    p = inputs(cls, content, stage, pen, **extra)
    out = sensitivity.run(cls, p, which="stats")["stats"]["rows"]
    by = {r["key"]: r for r in out}
    return cls._Model(p).monster_defense, by["def_pen"], by["crit_rate"]


def real_pen(cls, content, stage, pen):
    """The penetration the damage formula sees: the typed value combined with the class's live Def Pen skills (Hero: +8 %)."""
    m = cls._Model(inputs(cls, content, stage, pen))
    return m.def_pen_eff if hasattr(m, "def_pen_eff") else m.def_pen


def point_pct(defense_now):
    """% of Total DPS one more whole defence point is worth when the enemy has ``defense_now`` left (damage x 5000 / (6000 + defence))."""
    return 100 * ((6000 + defense_now) / (6000 + defense_now - 1) - 1)


class NeverNegative(unittest.TestCase):
    def test_grid(self):
        bad = []
        for cls in (hero, fp_mage):
            for content in ("Breakthrough", "Chapter Hunt"):
                for stage in STAGES:
                    for pen in PENS:
                        _, dp, cr = rows(cls, content, stage, pen)
                        for name, row in (("def_pen", dp), ("crit_rate", cr)):
                            if row["dps_per_1"] < -1e-12 * row["baseline_total"] or row["pct_gain"] < 100 - 1e-9:
                                bad.append((cls.CLASS_ID, content, stage, pen, name, row["dps_per_1"], row["pct_gain"]))
        self.assertEqual(bad, [])


class DefPenIsAStaircase(unittest.TestCase):
    def test_zero_exactly_when_the_probe_removes_no_whole_defence_point(self):
        """Chapter Hunt = one enemy defence, so the probe's effect is exactly the removed points."""
        mismatches, zeros, nonzeros = [], 0, 0
        for stage in STAGES:
            for pen in PENS:
                defense, dp, _ = rows(hero, "Chapter Hunt", stage, pen)
                step = dp["new"] - pen                                             # the probe actually used
                removed = (effective_defense(defense, real_pen(hero, "Chapter Hunt", stage, pen))
                           - effective_defense(defense, real_pen(hero, "Chapter Hunt", stage, dp["new"])))
                if (removed == 0) != (dp["dps_per_1"] == 0):
                    mismatches.append((stage, pen, round(step, 4), removed, dp["dps_per_1"]))
                zeros += removed == 0
                nonzeros += removed > 0
        self.assertEqual(mismatches, [])
        self.assertGreater(zeros, 10)
        self.assertGreater(nonzeros, 10)                                           # both regimes are on the grid

    def test_probe_step_is_one_percent_of_the_remaining_room(self):
        for pen in PENS:
            _, dp, _ = rows(hero, "Chapter Hunt", "30-1", pen)
            self.assertAlmostEqual(dp["new"] - dp["current"], (100 - pen) / 100, places=9, msg=pen)

    def test_chapter_one_and_two_defence_prices_zero(self):
        for stage in ("1-1", "2-1"):
            for pen in PENS:
                for content in ("Breakthrough", "Chapter Hunt"):
                    self.assertEqual(rows(hero, content, stage, pen)[1]["dps_per_1"], 0.0, (stage, pen, content))

    def test_value_does_not_rise_with_the_penetration_beyond_one_defence_point(self):
        bad = []
        for cls in (hero, fp_mage):
            for stage in STAGES[2:]:
                values = []
                for pen in PENS:
                    defense, dp, _ = rows(cls, "Chapter Hunt", stage, pen)
                    values.append((pen, dp["pct_gain"] - 100, effective_defense(defense, real_pen(cls, "Chapter Hunt", stage, pen))))
                for (p1, v1, d1), (p2, v2, d2) in zip(values, values[1:]):
                    if v2 > v1 + point_pct(d2) * 1.02:                              # more than one whole defence point of noise
                        bad.append((cls.CLASS_ID, stage, p1, p2, v1, v2))
        self.assertEqual(bad, [])

    def test_known_non_monotone_pair_is_a_one_point_artefact(self):
        """pen 95 -> 98 at defence 1460 (Breakthrough 10-1 of the Lv200 hero): the value goes UP by exactly the quantum, not by a modelling effect."""
        # measured under the weights of the old default emphasis 'A Little More Normal' (normal 0.6): the pair is a property of the staircase AND of the blend, and the Breakthrough weights are derived now
        # (Equal at chapter 10: no replay data), under which the same Lv200 hero reads 95 -> +0.01648 %, 98 -> +0.01659 % (the quantum shows at 98 -> 99 instead); the weights are pinned through the engine input ``_goal``
        old = dict(_goal=goals.Goal(0.6, None, None, None))
        _, a, _ = rows(hero, "Breakthrough", "10-1", 95, **old)
        _, b, _ = rows(hero, "Breakthrough", "10-1", 98, **old)
        self.assertEqual(a["dps_per_1"], 0.0)
        self.assertGreater(b["dps_per_1"], 0.0)
        quantum = point_pct(effective_defense(1460, real_pen(hero, "Breakthrough", "10-1", 98)))
        self.assertAlmostEqual(b["pct_gain"] - 100, quantum, delta=quantum * 0.05)


class CritRateIsSmooth(unittest.TestCase):
    def test_crit_rate_value_never_rises_with_enemy_defence(self):
        for pen in (0, 50, 90, 99):
            values = [rows(hero, "Breakthrough", stage, pen)[2]["pct_gain"] - 100 for stage in STAGES]
            for a, b in zip(values, values[1:]):
                self.assertLessEqual(b, a + 1e-9, (pen, values))

    def test_crit_rate_value_does_not_depend_on_the_penetration_at_one_enemy(self):
        """No quantisation in the Crit Rate row: with one enemy defence the value is the same at every Def Pen (the penetration only scales the hit)."""
        for stage in ("3-1", "10-1", "39-2"):
            values = [rows(hero, "Chapter Hunt", stage, pen)[2]["pct_gain"] for pen in PENS]
            for v in values:
                self.assertAlmostEqual(v, values[0], places=9, msg=stage)


if __name__ == "__main__":
    unittest.main()
