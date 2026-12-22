"""Breakthrough lane replay checks. Run with Python 3.11."""
import sys
import unittest
from pathlib import Path
from importlib import import_module

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine import CLASSES
from engine.common.rush_replay import Attack, simulate, population, END, SPAWN
from engine.common.movement import estimate
from engine.data.rush_hp import STAGES
from types import SimpleNamespace


class RushReplay(unittest.TestCase):
    def test_late_basics_use_damage_areas(self):
        from engine.data.rush_hp import AREAS
        from engine.common.timeline import PLAYERS
        for job, kit in PLAYERS.items():
            self.assertIn([a["id"] for a in kit if a["basic"]][-1], AREAS, job)
        self.assertEqual(AREAS[134010], (5200, 100))
        self.assertEqual(AREAS[44010], (5000, 1000))

    def test_waves(self):
        self.assertEqual(len(STAGES), 418)
        for ch, part in STAGES:
            content = SimpleNamespace(content_type="Breakthrough", chapter=ch, stage=part)
            motion = estimate(content, [dict(id=54010, basic=True)], END, [], [])
            self.assertTrue(motion.bounds)
            hp = population(motion, (ch, part))
            self.assertEqual(len(hp), 57)
            self.assertEqual(len(set(hp)), 3)
            self.assertTrue(all(h > 0 for h in hp))
            self.assertEqual([s.born for s in motion.slots], [i//3*1000 for i in range(57)])

    def test_priority_overtaking_overkill_and_wall(self):
        tracks = {0: [(2, 0), (3, 1)], 100: [(0, 1), (1, 0)], SPAWN: [(-5, 0)], END: []}
        hits = [Attack(0, "a", 2, 1, None), Attack(100, "a", 20, 1, None)]
        result = simulate([8, 10], tracks, -5, hits, "a")
        self.assertEqual(result["deaths_ms"], [None, 100])
        self.assertEqual(result["escaped"], 1)
        self.assertEqual(result["rows"]["a"], [2, 2, 12, 22])

    def test_area_moves_inside_and_keeps_first(self):
        tracks = {0: [(0, 0), (4, 1), (8, 2), (10, 3)], SPAWN: [], END: []}
        attacks = [Attack(0, "basic", 10, 2, (4, 4))]
        def run(extra):
            return simulate([1]*4, tracks, -10, attacks, "basic", extra)
        self.assertEqual(run(0)["deaths_ms"], [0, 0, None, None])
        self.assertEqual(run(1)["deaths_ms"], [0, 0, 0, None])
        self.assertEqual(run(9)["killed"], 3)

    def test_companion_uses_selected_summon_once(self):
        from engine.classes import fp_mage
        from engine.common.companion import COMPANIONS_ORDER
        for choice in COMPANIONS_ORDER:
            m = fp_mage.model(dict(fp_mage.defaults("Breakthrough"), chapter_stage="39-2",
                                   level=150, timeline_hold=(), timeline_summon=6,
                                   companion_choice=choice, companion_level=4, _no_sweet_spot=True))
            self.assertTrue(m.pack_ally, choice)
            self.assertTrue(all(6000 <= at < END for at, _, _ in m.pack_ally))
            damage = sum(v * n for _, v, n in m.pack_ally)
            self.assertLessEqual(damage, m.companion_result["dmg_n"] * 1.000001)
            self.assertNotIn("pack_ally", m.comp_host)

    def test_all_classes(self):
        for job in CLASSES:
            module = import_module("engine.classes." + job)
            model = module.model(dict(module.defaults("Breakthrough"), chapter_stage="20-2",
                                      level=150, timeline_hold=(), _no_sweet_spot=True))
            score = model.total_dps
            replay = model.result()["timeline"]["rush_replay"]
            self.assertEqual(model.total_dps, score)
            self.assertEqual(replay["spawned"], 57)
            self.assertGreater(replay["basic_hits"], 0, job)
            self.assertLessEqual(replay["killed"] + replay["escaped"], 57)
            self.assertAlmostEqual(sum(r["hp_fraction"] for r in replay["rows"]), replay["removed_fraction"])


if __name__ == "__main__":
    unittest.main()
