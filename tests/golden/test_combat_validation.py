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


    def test_visible_casts(self):
        from types import SimpleNamespace as S
        model = S(event_info={"player_events":[(1,20,[22,25]),(1,90,[])]},
                  content=S(timeline=S(actions=[])))
        rows = cv.cast_report(model, {"1":{"windows":[[0,20],[50,60]]},"2":{"count":1}})
        self.assertEqual(rows[0]["predicted"],2)
        self.assertIsNone(rows[0]["difference"])
        self.assertEqual([r["matched_ms"] for r in rows[0]["visible"]],[20,None])
        self.assertEqual(rows[1]["difference"],-1)
        with self.assertRaises(ValueError):
            cv.match_windows([10], [[1,10],[10,20]])


if __name__ == "__main__":
    unittest.main()
