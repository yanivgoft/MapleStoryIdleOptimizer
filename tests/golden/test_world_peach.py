import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.classes import fp_mage
from engine.common.world_boss import schedules, live_count, defense_factor


def run_profile(gear, **changes):
    p = dict(fp_mage.defaults("World Boss"), level=200, damage=200, attack_speed=57.3,
             flat_attack=50000, flat_int=5000, timeline_mode="Buffs first",
             artifacts=[dict(key=key, star=star) for key, star in gear],
             timeline_hold=())          # value-window placement pinned off: the plain / hexed runs must share one rotation
    return fp_mage.compute(dict(p, **changes))


class WorldPeachTests(unittest.TestCase):
    def test_first_eligible_attempt_and_expiry(self):
        self.assertEqual(list(schedules([7999, 8000, 8000, 8002], 75000, 8000, 8002)),
                         [(8000, 8000, 8000, 0), (8001, 8002, 8002, 0)])
        self.assertEqual(live_count(23000, 8000, 8002, 0), 2)
        self.assertEqual(live_count(23002, 8000, 8002, 0), 0)
        self.assertEqual(list(schedules([23000, 43000, 44000], 75000, 8000, 8000)),
                         [(8000, 8000, 43000, 35000)])
        # production: the first cast is taken at its average, one start per case (owner, 2026-12-22)
        self.assertEqual(list(schedules([], 75000)), [(9450, 9450, None, None)])
        self.assertEqual(list(schedules([9449, 12000, 30000, 44449, 46000], 75000)), [(9450, 9450, 12000, 0)])
        self.assertEqual(list(schedules([9449, 30000, 44449, 46000], 75000)), [(9450, 9450, 46000, 35000)])
        self.assertEqual(list(schedules([9449, 24450], 75000)), [(9450, 9450, None, None)])

    def test_unlinked_factors_at_nominal_cast_edges(self):
        from engine.common.world_boss import Golem, FIRST_CAST, COOLDOWN, DURATION
        from types import SimpleNamespace
        model = SimpleNamespace(peach=None, weights={}, factor=.75, lava=None, count=1)
        for start in (FIRST_CAST, FIRST_CAST + COOLDOWN):
            for at, expected in ((start - 1, 1.), (start, .75),
                                 (start + DURATION - 1, .75), (start + DURATION, 1.)):
                self.assertEqual(Golem.factors(model, at), (expected,) * 4)

    def test_without_peach_score_matches_per_hit_defense_with_lava(self):
        from collections import defaultdict
        from types import SimpleNamespace
        from engine.common.world_boss import Golem, FIRST_CAST, COOLDOWN, DURATION
        for lava in (None, SimpleNamespace(buff=.2)):
            model = SimpleNamespace(peach=None, weights={}, factor=.75, lava=lava,
                                    count=1, end=75000, before_golem=defaultdict(float),
                                    landed=defaultdict(float))
            times = [start + offset for start in (FIRST_CAST, FIRST_CAST + COOLDOWN)
                     for offset in (-1, 0, DURATION - 1, DURATION)]
            samples = [(at, 1.) for at in times]
            expected = {at: Golem.factors(model, at)[2] for at in times}
            self.assertEqual(Golem.score(model, len(samples), samples), sum(expected.values()))
            self.assertEqual(model.landed, expected)
            self.assertEqual(model.before_golem, dict.fromkeys(times, 75.))

    def test_cases_match_exhaustive_clock(self):
        for hits in ([8100, 23900, 43100, 46100], [23000, 23000, 23200, 60000], [0, 8500, 8800, 12400]):
            expected = {}
            for start in range(8000, 10901):
                expected[start] = next((t for t in hits if any(start + off <= t < start + off + 15000
                                                               for off in (0, 35000))), None)
            cases = list(schedules(hits, 75000, 8000, 10900))         # (a wider range partitions the same way: the production range is the single nominal start)
            self.assertEqual(sum(hi - lo + 1 for lo, hi, _, _ in cases), len(expected))
            self.assertEqual({i: t for lo, hi, t, _ in cases for i in range(lo, hi + 1)}, expected)

    def test_hex_overlap_and_timing(self):
        gear = [("peach_tree", 7)]
        plain = run_profile(gear)["timeline"]["peach"]["world"]
        hexed = run_profile(gear + [("hexagon_necklace", 5)])["timeline"]["peach"]["world"]
        self.assertAlmostEqual(hexed["hex_step"], 20)
        self.assertAlmostEqual(hexed["overlap_ms"][0], 5000)
        self.assertEqual(hexed["overlap_ms"][1:], [0, 0, 0])
        self.assertEqual(len(hexed["window_gains"]), 71)
        self.assertAlmostEqual(hexed["weakness_gain"], hexed["remove_attack"] - hexed["regular_only"])
        self.assertAlmostEqual(hexed["defense_gain"], hexed["remove_defense"] - hexed["remove_attack"])
        for t in (0, 20, 40, 60):
            self.assertAlmostEqual(hexed["window_gains"][t] / plain["window_gains"][t],
                                   1 + .2 * (t // 20), places=5)
        short = run_profile(gear, world_boss_stage=1)["timeline"]["peach"]["world"]
        self.assertEqual(len(short["window_gains"]), 33)

    def test_persistent_hits(self):
        from engine.common.persistent import periodic_hits
        self.assertEqual(list(periodic_hits(1000, 4000, 40000, 14000, delay=1000)), [6000, 10000])
        self.assertEqual(list(periodic_hits(0, 4000, 40000, 75000, delay=1000))[-1], 41000)
        self.assertEqual(len(list(periodic_hits(0, 400, 20000, 75000))), 50)
        m = fp_mage._Model(dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Buffs first"))
        self.assertEqual(set(m.periodic_counts), {"IFRIT", "FLAME_HAZE_DOT", "FLAME_HAZE_FOG",
                                                  "POISON_MIST_DOT", "CREEPING_TOXIN"})

    def test_recurring_procs_stay_probability_weighted(self):
        from engine.common.peach import silver_stacks, equipped_silver
        from types import SimpleNamespace
        self.assertEqual(silver_stacks(0), 0)
        self.assertAlmostEqual(silver_stacks(5), .75)
        self.assertAlmostEqual(silver_stacks(6), .9 - .15 ** 6)
        self.assertTrue(4 < silver_stacks(50) < 5)
        m = fp_mage._Model(dict(fp_mage.defaults("World Boss"), level=200,
                                artifacts=[dict(key="silver_pendant", star=7)]))
        roll = equipped_silver(m, SimpleNamespace(hits=[5000, 5100]), 5000, 15000)
        self.assertEqual(roll(5000), 0)
        self.assertAlmostEqual(roll(5100), .15 * 24)
        self.assertAlmostEqual(roll(5101), .30 * 24)
        self.assertAlmostEqual(roll(10000), .15 * 24)
        self.assertAlmostEqual(roll(10100), 0)
        both = run_profile([("peach_tree", 7), ("silver_pendant", 7)])
        self.assertEqual(both["player_dps"], both["timeline"]["peach"]["world"]["remove_defense"])

    def test_persistent_target_replacement(self):
        from engine.common.persistent import persistent_hits
        from types import SimpleNamespace
        keys = ["FLAME_HAZE_DOT", "IFRIT", "POISON_MIST_DOT", "FLAME_HAZE_FOG"]
        model = SimpleNamespace(periodic_counts=keys, unlocked=lambda key: True,
                                skills={k: dict(icd=4 if k == "IFRIT" else .5, window=20) for k in keys})
        actions = {key: dict(id=i) for i, key in enumerate(keys)}
        hits = persistent_hits(model, actions, {0:[0], 1:[0], 2:[0, 8000], 3:[2000]}, 4500, 12000)
        self.assertEqual(hits["FLAME_HAZE_DOT"][-1], 4000)
        self.assertEqual(hits["IFRIT"], [9000])
        self.assertIn(4500, hits["POISON_MIST_DOT"])
        self.assertNotIn(8000, hits["POISON_MIST_DOT"])
        self.assertIn(8000, hits["FLAME_HAZE_FOG"])

    def test_damage_outcomes(self):
        gear = [("peach_tree", 7)]
        result = run_profile(gear)
        trace = result["timeline"]["peach"]
        w = trace["world"]
        self.assertAlmostEqual(w["remove_defense"], result["player_dps"])
        self.assertAlmostEqual(w["expected"], (w["remove_attack"] + w["remove_defense"]) / 2)
        self.assertGreater(w["remove_attack"], w["regular_only"])
        self.assertGreater(w["remove_defense"], w["remove_attack"])
        self.assertTrue(0 < trace["defense_saved_ms"] <= 15000)
        self.assertAlmostEqual(trace["extra_ms"], 5000)
        self.assertTrue(all(9450 <= t < 24450 for t, _ in trace["dispels"]))
        self.assertEqual([p for _, p in trace["dispels"]], [1.0])                 # one nominal first cast: the dispel time is certain
        self.assertEqual(defense_factor(0, 90), 1)
        self.assertLess(defense_factor(62100, 0), defense_factor(62100, 99))
        self.assertNotIn("peach", run_profile([])["timeline"])
        self.assertNotIn("timeline", run_profile(gear, timeline_mode="Average"))


if __name__ == "__main__":
    unittest.main()
