import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.timeline import Timeline, PLAYERS


class TimelineTests(unittest.TestCase):
    def test_snapshot(self):
        t = Timeline("fp_mage", dict(level=200, attack_speed=57.3), 48)
        self.assertEqual(t.snapshot(6000), (66.57, 32, 1.15))
        self.assertEqual(t.snapshot(20000), (57.3, 0, 1))
        self.assertEqual([c.events[0] for c in t.casts if c.skill == 52030], [1441, 20014, 38519])

    def test_breakthrough(self):
        from engine.classes import fp_mage
        profile = dict(fp_mage.defaults("Breakthrough"), timeline_mode="Buffs first", timeline_summon=6,
                       chapter_stage="39-2", companion_choice="Blaze Wizard", companion_level=4,
                       attack_speed=57.3, companion_summon_time_increase_pct=40)
        result = fp_mage.compute(profile)["companion"]
        self.assertAlmostEqual(result["details"]["E"], 5.64)
        self.assertAlmostEqual(result["window_s"], 36.14)
        profile["timeline_mode"] = "Table order"
        self.assertLess(fp_mage.compute(profile)["companion"]["details"]["E"], 5.64)

    def test_manual_summon(self):
        from engine.classes import fp_mage
        from engine.common.timeline import ALLIES, ally_rotation
        for name in ALLIES:
            profile = dict(fp_mage.defaults("World Boss"), timeline_mode="Buffs first", timeline_summon=28,
                           companion_choice=name, companion_level=4, attack_speed=57.3)
            result = fp_mage.compute(profile)["companion"]
            self.assertEqual(result["summon_time_s"], 28)
            self.assertEqual(result["details"]["E"], 0)
            casts = ally_rotation(name, 4, 57.3, 30000)
            self.assertEqual(casts[0].start, 300)
            self.assertTrue(all(a.release <= b.start for a, b in zip(casts, casts[1:])))
            self.assertTrue(all(t < 30000 for c in casts for t in c.events))

    def test_resource_clock(self):
        for job in PLAYERS:
            t = Timeline(job, dict(level=200, timeline_mp=1000, timeline_recovery=100), 40)
            spent = 0
            for cast in t.casts:
                spent += cast.cost
                self.assertLessEqual(spent, 1000 + cast.start // 1000 * 100)
            self.assertTrue(t.casts)
            self.assertTrue(all(a.release <= b.start for a,b in zip(t.casts, t.casts[1:])))


if __name__ == "__main__":
    unittest.main()
