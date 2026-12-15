"""Boundary cases from the combat audit, independent of generated snapshots."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.common.fight import Fight, eff_cooldown


class CombatAudit(unittest.TestCase):
    def test_skill_data(self):
        from engine.data import buccaneer, corsair, hero, paladin
        for skill in (paladin.DAMAGE_SKILLS["DIVINE_JUDGMENT"], buccaneer.SEA_SERPENT_BURST,
                      buccaneer.SERPENT_ASSAULT, buccaneer.DAMAGE_SKILLS["RAGING_SERPENT_ASSAULT"]):
            self.assertEqual(skill["fidx"], 21)
        self.assertEqual(corsair.DAMAGE_SKILLS["BROADSIDE_SUSTAINED"]["base"], (118, 33000, 19000))
        self.assertEqual(hero.ENHANCED_RB_COMBO_FD, dict(level=138, per_stack=20, free_stacks=5))

    def test_flat_cdr(self):
        for cd, flat, expected in [(10, 2, 8), (9, 3, 6.5), (7, 1, 6.5),
                                   (5, 5, 4), (4, 3, 4), (3, 3, 3), (6, .003, 5.999)]:
            self.assertEqual(eff_cooldown(cd, "boss", 15, flat), expected)

    def test_ratio_first_and_lockout(self):
        fight = SimpleNamespace(cd_extra_pct=10, cdr=3, monster_type="boss", pvp_len=15)
        self.assertEqual(Fight.eff_cooldown(fight, 10), 6.5)
        self.assertEqual(Fight.eff_cooldown(fight, 5, exempt=True), 5)
        fight.monster_type = "pvp"
        self.assertEqual(Fight.eff_cooldown(fight, 10), 15)


if __name__ == "__main__":
    unittest.main()
