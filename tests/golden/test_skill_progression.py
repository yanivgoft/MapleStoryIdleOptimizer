import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine.common import factors, timeline
from engine.data import bishop


class Progression(unittest.TestCase):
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

    def test_early_basic_attacks(self):
        from engine import CLASSES
        from importlib import import_module
        with factors.legacy_clamp(False):
            for job in CLASSES:
                module = import_module("engine.classes." + job)
                for level, hits in [(1, 2), (29, 2), (30, 3), (59, 3), (60, 5), (99, 5)]:
                    for mode in ("Average", "Timeline"):
                        model = module.model(dict(module.defaults("Chapter Boss"), level=level, timeline_mode=mode))
                        self.assertEqual(model.early_basic.hits, hits, (job, level))
                        row = model.result()["skills"][0]
                        self.assertGreater(row["dps"], 0, (job, level, mode))
                        self.assertEqual(row["name"], model.early_basic.name)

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
