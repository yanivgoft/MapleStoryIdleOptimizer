#!/usr/bin/env python3
"""Paladin's Divine Judgment (every 10th basic activation: +30 % Basic Attack Damage for 5 s) in a timed fight is a WHOLE NUMBER of procs (``paladin.judgment_cycle``: the
available basic attacks are spaced evenly, a trigger exactly at the cutoff cannot land): a step function of the basic-attack rate and of the fight length, while the continuous
content (Chapter Hunt, ``duration <= 0``) uses the smooth steady-state rate.  This pins today's behaviour; the steps make the stat values of Attack Speed / Skill Cooldown
Decrease jump (owner review item "Judgment is a whole-number count per fight": decision pending, no change here).

    PYTHONHASHSEED=0 python3 tests/golden/test_paladin_judgment_steps.py        (also pytest-collectable)
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")

from engine.classes import paladin  # noqa: E402
from engine.classes.paladin import judgment_cycle  # noqa: E402
from engine.data import paladin as D  # noqa: E402

N = D.JUDGMENT_RATE_ATTACKS         # 10 basic activations per Judgment
RATES = [round(0.05 * i, 2) for i in range(1, 61)]
DURATIONS = [15, 22, 25, 30, 32, 37, 39, 40, 50, 60, 70, 75]


def count(rate, duration):
    return round(judgment_cycle(rate, duration)[0] * duration)


class WholeNumberPerFight(unittest.TestCase):
    def test_count_is_an_integer_and_the_floor_of_the_even_spacing(self):
        for r in RATES:
            for d in DURATIONS:
                per_s, _ = judgment_cycle(r, d)
                self.assertAlmostEqual(per_s * d, round(per_s * d), places=9, msg=(r, d))
                self.assertEqual(round(per_s * d), math.floor((d - 1e-9) / (N / r)), (r, d))

    def test_never_above_the_steady_state_and_short_by_less_than_one_proc(self):
        for r in RATES:
            for d in DURATIONS:
                steady = r / N
                got = judgment_cycle(r, d)[0]
                self.assertLessEqual(got, steady + 1e-12, (r, d))
                self.assertGreaterEqual(got * d, steady * d - 1 - 1e-9, (r, d))      # exactly one proc short when the last trigger sits at the cutoff

    def test_a_trigger_exactly_at_the_cutoff_does_not_land(self):
        self.assertEqual(count(0.5, 60), 2)              # period 20 s: the 3rd trigger is exactly at 60 s
        self.assertEqual(count(0.5001, 60), 3)
        self.assertEqual(count(0.5, 60.001), 3)
        self.assertEqual(count(0.5, 40), 1)
        self.assertEqual(count(0.5, 20), 0)

    def test_pinned_cases(self):
        for rate, d, procs, steady in [(0.5, 70, 3, 3.5), (0.5, 40, 1, 2.0), (0.5, 15, 0, 0.75), (0.496, 70, 3, 3.472), (0.607, 75, 4, 4.5525)]:
            self.assertEqual(count(rate, d), procs, (rate, d))
            self.assertAlmostEqual(rate / N * d, steady, places=3)

    def test_more_attacks_and_longer_fights_never_give_fewer_procs(self):
        for d in DURATIONS:
            counts = [count(r, d) for r in RATES]
            self.assertEqual(counts, sorted(counts), d)
        for r in RATES:
            counts = [count(r, d) for d in sorted(DURATIONS)]
            self.assertEqual(counts, sorted(counts), r)

    def test_buff_coverage_is_bounded_by_the_fight(self):
        for r in RATES:
            for d in DURATIONS:
                _, cover = judgment_cycle(r, d)
                self.assertGreaterEqual(cover, 0)
                self.assertLessEqual(cover, 1 + 1e-12)

    def test_no_basic_attacks_no_judgment(self):
        self.assertEqual(judgment_cycle(0, 70), (0.0, 0.0))
        self.assertEqual(judgment_cycle(-1, 70), (0.0, 0.0))


class SteadyStateIsSmooth(unittest.TestCase):
    def test_continuous_content_uses_the_plain_rate(self):
        for r in RATES:
            rate, cover = judgment_cycle(r, 0)
            self.assertAlmostEqual(rate, r / N)
            self.assertAlmostEqual(cover, min(1, 5 * r / N))


class InTheModel(unittest.TestCase):
    def model(self, content, **kw):
        return paladin._Model(dict(paladin.defaults(content), level=200, timeline_mode="Average", **kw))

    def test_model_uses_the_pure_function(self):
        for content in ("Chapter Boss", "Breakthrough", "Weapon Dungeon", "World Boss", "Chapter Hunt", "PvP"):
            m = self.model(content)
            duration = m.pvp_len if m.monster_type == "pvp" else m.fight_duration
            self.assertAlmostEqual(m.judgment_uptime, judgment_cycle(m.blast_per_second, duration)[1], places=12, msg=content)

    def test_default_fights_proc_a_whole_number_of_times(self):
        procs = {}
        for content in ("Chapter Boss", "Breakthrough", "EXP Dungeon", "Weapon Dungeon", "Enhancement Dungeon", "Hero Dungeon", "World Boss"):
            m = self.model(content)
            n = judgment_cycle(m.blast_per_second, m.fight_duration)[0] * m.fight_duration
            self.assertAlmostEqual(n, round(n), places=9, msg=content)
            procs[content] = round(n)
        self.assertEqual(procs["Chapter Boss"], 3)          # 70 s fight, one trigger per ~20 s: 3 procs against the steady 3.5 (documented -14 %)
        self.assertEqual(procs["Breakthrough"], 1)

    def test_pvp_default_has_no_judgment(self):
        self.assertEqual(self.model("PvP").judgment_uptime, 0)

    def test_attack_speed_moves_the_count_in_whole_steps(self):
        counts = []
        for i in range(0, 151, 3):
            m = self.model("Chapter Boss", attack_speed=float(i))
            counts.append(round(judgment_cycle(m.blast_per_second, m.fight_duration)[0] * m.fight_duration))
        self.assertEqual(counts, sorted(counts))
        self.assertGreater(len(set(counts)), 1)
        self.assertTrue(all(isinstance(c, int) for c in counts))


if __name__ == "__main__":
    unittest.main()
