import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.classes import fp_mage
from engine.common.world_boss import schedules, live_count, defense_factor


def run_profile(gear, **changes):
    p = dict(fp_mage.defaults("World Boss"), level=200, damage=200, attack_speed=57.3,
             flat_attack=50000, flat_int=5000, timeline_mode="Buffs first",
             artifacts=[dict(key=key, star=star) for key, star in gear])
    return fp_mage.compute(dict(p, **changes))


class WorldPeachTests(unittest.TestCase):
    def test_first_eligible_attempt_and_expiry(self):
        self.assertEqual(list(schedules([7999, 8000, 8000, 8002], 75000, 8000, 8002)),
                         [(8000, 8000, 8000, 0), (8001, 8002, 8002, 0)])
        self.assertEqual(live_count(23000, 8000, 8002, 0), 2)
        self.assertEqual(live_count(23002, 8000, 8002, 0), 0)
        self.assertEqual(list(schedules([23000, 43000, 44000], 75000, 8000, 8000)),
                         [(8000, 8000, 43000, 35000)])
        self.assertEqual(list(schedules([], 75000)), [(8000, 10900, None, None)])

    def test_cases_match_exhaustive_clock(self):
        for hits in ([8100, 23900, 43100, 46100], [23000, 23000, 23200, 60000], [0, 8500, 8800, 12400]):
            expected = {}
            for start in range(8000, 10901):
                expected[start] = next((t for t in hits if any(start + off <= t < start + off + 15000
                                                               for off in (0, 35000))), None)
            cases = list(schedules(hits, 75000))
            self.assertEqual(sum(hi - lo + 1 for lo, hi, _, _ in cases), len(expected))
            self.assertEqual({i: t for lo, hi, t, _ in cases for i in range(lo, hi + 1)}, expected)

    def test_damage_outcomes(self):
        gear = [("peach_tree", 7)]
        result = run_profile(gear)
        trace = result["timeline"]["peach"]
        w = trace["world"]
        self.assertAlmostEqual(w["expected"], result["player_dps"])
        self.assertAlmostEqual(w["expected"], (w["remove_attack"] + w["remove_defense"]) / 2)
        self.assertGreater(w["remove_attack"], w["regular_only"])
        self.assertGreater(w["remove_defense"], w["remove_attack"])
        self.assertTrue(0 < trace["defense_saved_ms"] <= 15000)
        self.assertAlmostEqual(trace["extra_ms"], 5000)
        self.assertTrue(all(8000 <= t < 15000 for t, _ in trace["dispels"]))
        self.assertEqual(defense_factor(0, 90), 1)
        self.assertLess(defense_factor(62100, 0), defense_factor(62100, 99))
        self.assertNotIn("peach", run_profile([])["timeline"])
        self.assertNotIn("timeline", run_profile(gear, timeline_mode="Average"))


if __name__ == "__main__":
    unittest.main()
