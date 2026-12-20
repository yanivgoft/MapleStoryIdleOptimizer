import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.movement import estimate, pauses, CENTERS, RUSH, RUSHES, REACH
from engine.common.timeline import PLAYERS


class TravelTests(unittest.TestCase):
    def test_coverage(self):
        self.assertEqual(CENTERS.keys(), RUSHES.keys())
        self.assertTrue(RUSHES.keys() <= RUSH.keys())
        for kit in PLAYERS.values():
            for action in kit:
                if action["basic"]:
                    self.assertIn(action["id"], REACH)

    def test_reservation(self):
        from engine.common.impact import landed_time
        from engine.common.movement import Motion
        motion = Motion(5000, 0, 0, 2049)
        def land(key, skill, split=0, end=5000):
            return landed_time(key, skill, 1000, split, end, motion)
        self.assertEqual(land("PINPOINT_PIERCE_ARROW1", 143020), 1143)
        self.assertEqual(land("PINPOINT_PIERCE_ARROW2", 143020), 1743)
        self.assertEqual(land("SHADOW_SPARK_EXPLOSION", 132020), 1000)
        self.assertEqual(land("BASIC_ATTACK", 134010), 1081)
        self.assertIsNone(land("BASIC_ATTACK", 134010, split=1050))
        self.assertIsNone(land("BASIC_ATTACK", 134010, end=1081))
        self.assertEqual(land("BASIC_ATTACK", 14010), 1000)

    def test_rush(self):
        stage = SimpleNamespace(content_type="Breakthrough", chapter=39, stage=2)
        motion = estimate(stage, [dict(basic=True, id=134010)], 20000,
                          [("player", 20000, 2000, 1), ("companion", 21000, 2000, 1)], [])
        self.assertEqual(motion.distance(1000), 3500)
        self.assertEqual(motion.distance(20000), 3874)
        self.assertEqual(motion.distance(23000), 3874)
        self.assertEqual(motion.distance(24000), 3199)
        self.assertGreater(motion.distance(31000), motion.distance(30000))
        self.assertEqual(list(pauses([("a", 0, 10, .5), ("b", 0, 10, .5)], 0)), [(0, 10, .75)])


if __name__ == "__main__":
    unittest.main()
