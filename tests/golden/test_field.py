import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import factor_mode
FACTOR_MODE = factor_mode.pin("extended")
from engine.common.movement import Motion, estimate


def cast(skill, at):
    return SimpleNamespace(skill=skill, events=(at,))


class Field(unittest.TestCase):
    def test_facing_and_limits(self):
        f = Motion(5000, 0, 0, -1000, bounds=(-2000, 3000))
        g = f.with_casts([cast(163030, 100), cast(13030, 500)])
        self.assertEqual([g.player(t) for t in (0, 250, 400, 800)], [0, -1000, -2000, 1600])
        self.assertEqual(g.distance(250), 0)
        self.assertEqual(f.player(800), 0)
        self.assertFalse(f.with_casts([cast(51040, 10)]).moves)

    def test_map_wall(self):
        stage = SimpleNamespace(content_type="Breakthrough", chapter=20, stage=2)
        f = estimate(stage, [dict(id=134010, basic=True)], 20000, [], [])
        self.assertEqual(f.bounds, (-6799, 17549))
        self.assertEqual(f.with_casts([cast(72020, 0)]).player(500), -1000)


if __name__ == "__main__":
    unittest.main()
