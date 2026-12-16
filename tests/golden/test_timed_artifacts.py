import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.timed_artifacts import Candle
from engine.classes import fp_mage


class TimedArtifactTests(unittest.TestCase):
    def test_timer_boundaries(self):
        from engine.common.timed_artifacts import timer_factor
        pre = SimpleNamespace(hex_v=20, hex_avg=10, charm_val=20, charm_avg=8, a0=10)
        for at, stacks, charm in [(9999, 0, 0), (10000, 0, 20), (15000, 0, 0),
                                  (19999, 0, 0), (20000, 1, 20), (40000, 2, 20),
                                  (60000, 3, 20), (85000, 3, 0)]:
            self.assertAlmostEqual(timer_factor(pre, at, 30), (100 + stacks * 20) / 110 * (140 + charm) / 148)

    def test_icy_recovery_can_fund_a_cast_during_a_wait(self):
        from engine.common.timeline import rotate
        row = dict(id=123, cost=10, cd=5000, duration=100, events=[0])
        balances = []
        casts = rotate([row], 6000, 0, capacity=500, initial=0, icy=True, balances=balances)
        self.assertEqual([c.start for c in casts], [4000])
        self.assertEqual(balances, [(0, 0), (2000, 5), (4000, 10), (4000, 0)])
        self.assertFalse(rotate([row], 6000, 0, capacity=500, initial=0))

    def test_candle_windows(self):
        art = SimpleNamespace(equipped={"candle": 0},
                              rows={"candle_final_damage": 4, "candle_boss_damage": 10})
        c = Candle(SimpleNamespace(art_effects=art))
        self.assertAlmostEqual(c.factor(19999, 210), 108 / 104 * 200 / 210)
        self.assertAlmostEqual(c.factor(20000, 210), 108 / 104 * 230 / 210)
        self.assertAlmostEqual(c.factor(39999, None), 108 / 104)
        self.assertAlmostEqual(c.factor(40000, 210), 100 / 104 * 200 / 210)

    def test_frozen_orb_penalty_is_outside_the_boss_bucket(self):
        from engine.classes import ice_lightning_mage as il
        m = il._Model(dict(il.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                           boss_damage=100, artifacts=[dict(key="candle", star=7)]))
        self.assertAlmostEqual(Candle(m).boss_bucket(m, "FROZEN_ORB"),
                               100 + m.boss_damage + m.monster_dmg_bonus + m.art_boss_damage)

    def test_mastery_and_weakness_overlap(self):
        m = fp_mage._Model(dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                                flat_attack=50000, flat_int=5000, boss_damage=100,
                                artifacts=[dict(key="candle", star=7), dict(key="peach_tree", star=7)]))
        c = Candle(m)
        self.assertAlmostEqual(c.final, 19.2)
        self.assertAlmostEqual(c.boss, 72)
        for key in ("BASIC_ATTACK", "IFRIT", "IGNITE", "MIST_ERUPTION"):
            self.assertAlmostEqual(c.boss_bucket(m, key), 100 + m.boss_damage + m.skills[key]["mastery_boss"])
        self.assertAlmostEqual(m.event_info["peach"]["world"]["remove_defense"], m.player_dps)


if __name__ == "__main__":
    unittest.main()
