"""Independent defense examples from the combat audit."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine.common.damage import defense_reduction, effective_defense


class DefenseTests(unittest.TestCase):
    def test_spear_extra_doses(self):
        from types import SimpleNamespace
        from engine.artifacts import Effects
        art = SimpleNamespace(spear_def_pen=10, cod_crit=0, agg_fd_boss_only=0, agg_fd_normal_only=0)
        for pvp, remaining in [(False, 3240), (True, 3600)]:
            ctx = SimpleNamespace(pvp=pvp)
            # 5001 × 80% remaining × 90% once in PvP or twice on bosses.
            boss, normal = Effects.extras(art, ctx, 5001, 20, 0, 0)
            self.assertAlmostEqual(boss, 10000 / (6000 + remaining))
            self.assertEqual(normal, 1)
            self.assertEqual(Effects.extras(art, ctx, 62100, 99.9, 0, 0), (1, 1))
            self.assertEqual(Effects.extras(art, ctx, 0, 20, 0, 0), (1, 1))

    def test_companion_defense_ratio(self):
        from engine.common.companion import defense_ratio
        # 5001 × .8 × .7 × .9 = 2520.504 before final truncation.
        self.assertAlmostEqual(defense_ratio(5001, 20, 30, 10), 10000 / 8520)
        self.assertEqual(defense_ratio(0, 20, 30, 10), 1)
        self.assertEqual(defense_ratio(62100, 99.9, 50, 0), 1)
        self.assertAlmostEqual(defense_ratio(4000, 0, 0, 100), 10000 / 6200)

    def test_zero_to_one_defense_across_classes(self):
        import importlib
        import registry

        for cid in registry.ALL:
            with self.subTest(cid=cid):
                module = importlib.import_module("engine.classes." + cid)
                profile = dict(module.defaults(), content_type="PvP", companion="None", def_pen=0, defense=0, timeline_hold=())      # (a fixed rotation: the cast-order search would re-plan between the two runs)
                zero = module.compute(profile)["total_dps"]
                # Keep personal defense fixed for classes whose offensive stats depend on it.
                if cid in ("bishop", "dark_knight"):
                    profile["_sens"] = {"monster_defense": 1}
                else:
                    profile["defense"] = 1
                one = module.compute(profile)["total_dps"]
                self.assertAlmostEqual(zero / one, 6001 / 5000)

    def test_bypass_and_minimum(self):
        self.assertEqual(defense_reduction(0, 0), 1)
        self.assertEqual(defense_reduction(-5, 20), 1)
        self.assertEqual(defense_reduction(62100, 0, ignore_defense=True), 1)
        self.assertEqual(defense_reduction(1, 99.9), 5000 / 6001)

    def test_pierce_cap_and_truncation(self):
        self.assertEqual(defense_reduction(4000, 0), .5)
        self.assertEqual(defense_reduction(5000, 20), .5)
        self.assertEqual(effective_defense(5001, 20), 4000)
        self.assertEqual(effective_defense(62100, 100), 62)
        self.assertEqual(effective_defense(62100, 99.9), 62)
        self.assertEqual(effective_defense(5000, -1), 5000)
        self.assertEqual(effective_defense(10000, 100 * (1 - .8 * .7)), 5600)


if __name__ == "__main__":
    unittest.main()
