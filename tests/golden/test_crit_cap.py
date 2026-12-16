#!/usr/bin/env python3
"""Crit Rate cap behaviour: the chance to crit is capped at 100 % (so more Crit Rate is worth nothing by itself), Ring of Cycles turns the excess into Basic Attack Damage
(up to 100 points over, i.e. a 200 % total; from 100 % in the averaged model, from 110 % in the timed one), and the stat-value rows (cubes / equipment) price a capped Crit Rate
line as Critical Damage unless Ring of Cycles or Book of Ancient is equipped.

(Enemy Critical Resistance is not an input of this engine - PvP only, owner 2026-12-16 - so there is no resistance case to test.)

    PYTHONHASHSEED=0 python3 tests/golden/test_crit_cap.py        (also pytest-collectable)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")

from engine.common.damage import crit_probability, expected_hit  # noqa: E402
from engine.classes import hero  # noqa: E402
from engine import equipment  # noqa: E402


def dps(crit, mode, content="Chapter Boss", ring=False, **kw):
    p = dict(hero.defaults(content), level=200, timeline_mode=mode, crit_rate=crit, crit_damage=150,
             artifacts=[dict(key="ring_of_cycles", star=5)] if ring else [], **kw)
    return hero.compute(p)["total_dps"]


class CritProbability(unittest.TestCase):
    def test_cap_floor_and_per_mille_truncation(self):
        self.assertEqual(crit_probability(0), 0)
        self.assertEqual(crit_probability(-5), 0)
        self.assertEqual(crit_probability(100), 1)
        self.assertEqual(crit_probability(100.0001), 1)
        self.assertEqual(crit_probability(1e9), 1)
        self.assertEqual(crit_probability(55.55), 0.555)             # compared with a 0-999 roll: per mille, truncated
        self.assertEqual(crit_probability(99.99), 0.999)
        values = [crit_probability(x / 10) for x in range(-20, 1500)]
        self.assertEqual(values, sorted(values))

    def test_expected_hit_stops_growing_at_the_cap(self):
        hits = [expected_hit(1000, 80, 120, c, 150) for c in (0, 25, 50, 75, 99.9, 100, 101, 150, 500)]
        self.assertEqual(hits, sorted(hits))
        self.assertGreater(hits[4], hits[3])
        self.assertAlmostEqual(hits[5], hits[8])                      # 100 % and 500 % are the same hit
        self.assertAlmostEqual(hits[5], 1000 * (80 + 120) / 2 / 100 * 2.5)


class ModelCap(unittest.TestCase):
    def test_total_dps_is_flat_above_100_without_the_ring(self):
        for mode in ("Average", "Timeline"):
            below = [dps(c, mode) for c in (0, 20, 40, 60, 80, 99)]
            self.assertEqual(below, sorted(below), mode)
            self.assertEqual(len(set(below)), len(below), f"{mode}: strictly increasing below the cap")
            at = dps(100, mode)
            self.assertGreater(at, below[-1])
            for c in (100.5, 110, 150, 200, 300):
                self.assertAlmostEqual(dps(c, mode) / at, 1.0, places=12, msg=(mode, c))

    def test_ring_of_cycles_averaged_keeps_growing_to_200_then_stops(self):
        values = [dps(c, "Average", ring=True) for c in (100, 120, 150, 180, 200)]
        self.assertEqual(values, sorted(values))
        self.assertEqual(len(set(values)), len(values))
        self.assertAlmostEqual(dps(250, "Average", ring=True) / dps(200, "Average", ring=True), 1.0, places=12)
        self.assertAlmostEqual(dps(400, "Average", ring=True) / dps(200, "Average", ring=True), 1.0, places=12)
        self.assertGreater(dps(101, "Average", ring=True), dps(100, "Average", ring=True))         # continuous from 100 %

    def test_ring_of_cycles_timed_is_flat_until_110_then_grows_to_200_then_stops(self):
        flat = [dps(c, "Timeline", ring=True) for c in (100, 102, 105, 109.9)]
        for v in flat:
            self.assertAlmostEqual(v / flat[0], 1.0, places=12, msg="timed: nothing between 100 % and 110 % (documented gap against the averaged model)")
        grow = [dps(c, "Timeline", ring=True) for c in (110, 130, 160, 200)]
        self.assertEqual(grow, sorted(grow))
        self.assertEqual(len(set(grow)), len(grow))
        self.assertGreater(grow[0], flat[0])
        self.assertAlmostEqual(dps(300, "Timeline", ring=True) / grow[-1], 1.0, places=12)

    def test_ring_below_100_adds_crit_rate_so_it_helps_and_saturates(self):
        self.assertGreater(dps(90, "Average", ring=True), dps(90, "Average"))
        self.assertGreater(dps(90, "Timeline", ring=True), dps(90, "Timeline"))


class StatValuesAtTheCap(unittest.TestCase):
    RATES = {"crit_rate": 1000.0, "crit_damage": 300.0}

    def value(self, total, **kw):
        return equipment.stat_rates(self.RATES, crit_rate_total=total, **kw)["Critical Rate %"]

    def test_capped_crit_rate_is_priced_as_critical_damage(self):
        self.assertEqual(self.value(99.9), 1000.0)
        self.assertEqual(self.value(100), 300.0)
        self.assertEqual(self.value(250), 300.0)

    def test_ring_and_book_keep_the_literal_value(self):
        for kw in ({"ring_of_cycles_equipped": True}, {"book_of_ancient_equipped": True}, {"ring_of_cycles_equipped": True, "book_of_ancient_equipped": True}):
            self.assertEqual(self.value(250, **kw), 1000.0, kw)


if __name__ == "__main__":
    unittest.main()
