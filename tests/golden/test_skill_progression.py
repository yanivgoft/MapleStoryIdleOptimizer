import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode

FACTOR_MODE = factor_mode.pin("extended")
from engine.common import factors, timeline
from engine.data import bishop


class Progression(unittest.TestCase):
    def test_production_fourth_job_transition(self):
        # Production defaults at ead6337, Dawn Warrior at 1b96951. The slower paired level sweep is
        # check_production_levels.py. Workbook fixtures use legacy mechanics.
        from importlib import import_module
        from engine import CLASSES
        # the pinned Total DPS of the production search; re-pinned 2026-12-22 for the placement pipeline (all 16 classes equal or higher, +0 .. +2.3 %: a better plan, not a model change); re-pinned 2026-12-23 for the anchoring sweep and the objective-ranked potion / two-seed search (4 classes moved: FP Mage +0.003 %, Night Lord +0.03 %, Shadower +0.59 %, Dawn Warrior +0.10 %; a different plan, not a model change; Total DPS pins the engine here, it decides nothing); re-pinned 2026-12-23 for the closing pinned sweep (1 class moved: Shadower +0.315 %, a different plan, not a model change)
        totals = {
            "fp_mage": 254375.42090486284,
            "hero": 194707.18731000263,  # Rush and Flash Slash placement.
            "ice_lightning_mage": 219980.9578182764,  # Thunder Sphere contacts replace cast-time scoring.
            "blaze_wizard": 223754.2534934694,  # Final Orbital Flame contacts.
            "paladin": 227463.4649920456,  # Close Combat contacts.
            "bowmaster": 209798.4847140487,
            "bishop": 231961.8258832955,
            "dark_knight": 329034.0395277478,
            "marksman": 201533.0770385093,
            "buccaneer": 150671.5773327418,  # Hook Bomber and Serpent Assault during Assault Mode.
            "corsair": 151809.65450976038,  # Siege Bomber deployment.
            "night_lord": 212499.86716056563,  # Shadow Partner is a delayed proc.
            "shadower": 248689.2685856639,  # Shadow Partner and delayed Cruel Stab contacts.
            "dawn_warrior": 184291.1878714186,  # Sol Rush variants and Cosmic Shower.
            "night_walker": 188263.63318489317,  # Quintuple Star contacts.
            "wind_archer": 130418.29757411686,  # Fairy Spiral and Trifling Wind timing.
        }
        self.assertEqual(set(totals), set(CLASSES))
        for name, expected in totals.items():
            with self.subTest(job=name):
                job = import_module("engine.classes." + name)
                data = dict(job.defaults("Chapter Boss"), timeline_mode="Timeline", level=100)
                self.assertAlmostEqual(job.model(data).total_dps / expected, 1, places=7)

    def test_cast_table(self):
        with (ROOT / "data/skill-unlocks.csv").open() as f:
            rows = list(csv.DictReader(f))
        skills = {(r["creature"], r["skill"]): r for r in rows if r["source"] == "HeroSkill"}
        nodes = {(r["creature"], r["mastery"]): r for r in rows if r["source"] == "HeroSkillMastery"}
        self.assertEqual((len(skills), len(nodes)), (496, 928))
        for (job, _), node in nodes.items():
            if node["prerequisite"]:
                self.assertIn((job, node["prerequisite"]), nodes)
        for casts in timeline.PLAYERS.values():
            for cast in casts:
                key = str(cast["id"] // 10000), str(cast["id"])
                if key in skills and skills[key]["level"]:
                    self.assertEqual(cast["unlock"], int(skills[key]["level"]), key)

    def test_blaze_wizard(self):
        from engine.classes import blaze_wizard as job
        for skill, key, level in [(151020, "FLAME_ELEMENTAL", 15), (152020, "FLAME_VORTEX", 35),
                                  (152030, "FLASHFIRE", 50), (153040, "FIRES_OF_CREATION", 60),
                                  (153020, "FLAME_TEMPEST", 63), (153030, "CINDER_MAELSTROM", 69)]:
            for n in (level-1, level):
                inputs = dict(job.defaults("Chapter Boss"), level=n, timeline_mode="Average")
                self.assertEqual(job.model(inputs).unlocked(key), n == level)
                if skill != 153040:  # manual spirit selection, not a rotation action
                    actions = timeline.player_actions("blaze_wizard", inputs)
                    self.assertEqual(any(a["id"] == skill for a in actions), n == level)

    def test_luna_divide_follows_cycle(self):
        from engine.classes import dawn_warrior
        for mode in ("Timeline", "Average"):
            for level in (44, 45, 59, 60, 72, 99, 100, 110):
                m = dawn_warrior.model(dict(dawn_warrior.defaults("World Boss"), level=level,
                                            timeline_mode=mode, timeline_hold=()))
                self.assertEqual(m.luna_dps > 0, level >= 45, (mode, level))

    def test_early_basic_attacks(self):
        from engine import CLASSES
        from importlib import import_module
        with factors.legacy_clamp(False):
            for job in CLASSES:
                module = import_module("engine.classes." + job)
                for level, hits in [(1, 2), (29, 2), (30, 3), (55, 3), (56, 4), (59, 4), (60, 5), (95, 5), (96, 6), (99, 6)]:
                    for mode in ("Average", "Timeline"):
                        model = module.model(dict(module.defaults("Chapter Boss"), level=level, timeline_mode=mode))
                        self.assertEqual(model.early_basic.hits, hits, (job, level))
                        row = model.result()["skills"][0]
                        self.assertGreater(row["dps"], 0, (job, level, mode))
                        self.assertEqual(row["name"], model.early_basic.name)

    def test_every_class_scores_each_early_mastery_type(self):
        from dataclasses import replace
        from importlib import import_module
        from unittest.mock import patch
        from engine.common.early import resolve
        for job in timeline.PLAYERS:
            module = import_module("engine.classes." + job)
            for level, field in [(26, "damage"), (47, "boss_damage"), (56, "hits"), (22, "targets")]:
                ct = "Chapter Hunt" if field == "targets" else "Chapter Boss"
                p = dict(module.defaults(ct), timeline_mode="Average", level=level, max_enemies_hit=999)
                full = module.compute(p)["skills"][0]["dps"]

                def reduced(*args):
                    basic = resolve(*args)
                    return replace(basic, **{field: getattr(basic, field) - 1})

                with patch("engine.common.early.resolve", reduced):
                    self.assertLess(module.compute(p)["skills"][0]["dps"], full, (job, field))

    def test_early_mastery_boundaries(self):
        from engine.common.early import resolve
        expected = {1: (0, 0, 3), 12: (15, 0, 3), 15: (15, 0, 4), 22: (35, 0, 5),
                    26: (55, 0, 5), 30: (0, 0, 5), 37: (15, 0, 6), 47: (35, 15, 6),
                    52: (55, 15, 6), 60: (0, 0, 6), 71: (21, 10, 6), 84: (46, 20, 6),
                    99: (75, 20, 6)}
        for job in timeline.PLAYERS:
            for level, want in expected.items():
                b = resolve(job, level, factors.SkillLevels(level, 0, 0, 0, 0, 0))
                self.assertEqual((b.damage, b.boss_damage, b.targets), want, (job, level))
            self.assertIsNone(resolve(job, 100, None))

    def test_divine_protection(self):
        from types import SimpleNamespace
        from engine.sens_specs.bishop import SPEC
        from engine.sensitivity import _stat_sens
        with factors.legacy_clamp(False):
            # Third-job 120→121: both produce 340 raw. 121→122 adds one.
            for bonus, expected in [(0, 0), (1, .1)]:
                base = SimpleNamespace(inputs=dict(level=200, skill_lvl_3rd=bonus), spec=SPEC, eq={}, stars={})
                changes = _stat_sens(base, "skill_lvl_3rd", bonus, bonus + 1)
                self.assertAlmostEqual(changes.get("defense_pct_delta", 0), expected)
        row = bishop.PASSIVES["DIVINE_PROTECTION"]
        for level, expected in [(1, 250), (2, 251), (100, 325), (300, 475)]:
            self.assertEqual(factors.operation_value(row["base"], level, row["fidx"]), expected)


if __name__ == "__main__":
    unittest.main()
