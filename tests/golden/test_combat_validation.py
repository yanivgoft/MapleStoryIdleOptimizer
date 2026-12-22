import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import factor_mode
FACTOR_MODE = factor_mode.pin("extended")
from engine import combat_validation as cv


class Validation(unittest.TestCase):
    def test_rank(self):
        rows = cv.world_ranking("fp_mage", dict(content_type="World Boss", level=122,
                               companion_choice="Bishop", timeline_hold=(), timeline_summon=42.5,
                               timeline_potion=80, total_mp=18602), 2)
        self.assertEqual(len(rows), 16)
        self.assertEqual(sorted(r["table_rank"] for r in rows), list(range(1,17)))
        for r in rows:
            self.assertAlmostEqual(r["summon_s"],42.5)
            self.assertAlmostEqual(r["gain_pct"],r["own_pct"]+r["support_pct"]+r["rotation_pct"])


if __name__ == "__main__":
    unittest.main()
