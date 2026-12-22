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


    def test_knockdown_is_not_a_stun(self):
        from types import SimpleNamespace
        model = SimpleNamespace(event_info={"down_windows":[(24,34),(59,69)], "stun_events":[]})
        report = cv.control_report(model, {"down_starts":[[23500,24000]],"stuns":{"Player":[[23000,25000]]}})
        self.assertEqual(report["down_starts"][0]["matched_ms"],24000)
        self.assertIsNone(report["stuns"]["Player"][0]["matched_ms"])
        self.assertEqual(report["down_periods_ms"],[35000])


    def test_mana(self):
        from types import SimpleNamespace as S
        m = S(event_info={"potions":[(3000,120),(15000,400)],"mp_spent":520,
                          "bishop":{"pulses":2,"boosts_ms":[2000]}},
              content=S(timeline=S(bishop=(0,5000,2),capacity=1000,mp_at=lambda at: 490)))
        obs = dict(potions=[[4900,5100],[16900,17100]],pulse_mp=[500,None])
        self.assertIsNone(cv.mana_report(m,obs)["offset_ms"])
        r = cv.mana_report(m,dict(obs,all_potions=True))
        self.assertEqual(r["offset_ms"],[-2000,-2000])
        self.assertEqual(r["spacing_ms"],[12000])
        self.assertTrue(r["pulses"][0]["simulated_gate"])
        self.assertIsNone(r["pulses"][1]["observed_gate"])


    def test_meter(self):
        from engine.classes import fp_mage
        m = fp_mage.model(dict(fp_mage.defaults("World Boss"), level=122, companion_choice="Bishop",
                               companion_level=2, timeline_hold=(), timeline_potion=80,
                               timeline_summon=42.5, total_mp=18602))
        a,b,c = cv.meter_report(m, [(5,0),(60,1),(75,2)],1)
        self.assertEqual(a["low"],a["high"])
        self.assertLess(b["low"],b["high"])
        self.assertEqual(a["interval"]["low"],a["low"])
        self.assertAlmostEqual(c["interval"]["high"],c["high"]-b["low"])
        self.assertEqual(c["interval"]["recorded"],1)
        with self.assertRaises(ValueError):
            cv.meter_report(m, [(-0.5,0)],1)
        self.assertAlmostEqual(c["high"]/(m.total_dps*75),1)
        r = cv.damage_report(m)
        self.assertAlmostEqual(sum(x["predicted_pct"] for x in r.values()),100)
        self.assertIsNone(r["IGNITE"]["recorded_pct"])


    def test_artifact_windows(self):
        record = dict(job="fp_mage", inputs=dict(content_type="World Boss", level=122, world_boss_stage=20,
                      companion_choice="Bishop", companion_level=2, timeline_hold=[], timeline_summon=42.5,
                      timeline_potion=80, total_mp=18602, buff_duration_increase_pct=23.5,
                      artifacts=[dict(key=k,star=0) for k in ("old_music_box","peach_tree")]),
                      observations={"peach":[[0,74999]]})
        import json
        record["inputs"]["timeline_hold"] = [(9000,0,2400)]
        result = cv.validate(json.loads(json.dumps(record)))
        a = json.loads(json.dumps(result, allow_nan=False))["artifacts"]
        self.assertEqual(a["music_box"]["duration_ms"],30875)
        self.assertEqual(a["music_box"]["spread_ms"], 0)
        self.assertEqual(a["music_box"]["nominal_ms"], [9650, 44650])
        self.assertEqual(a["peach"]["targets"],["DefenceUp"])
        self.assertAlmostEqual(a["peach"]["observed"][0]["expected_count"],1)
        self.assertAlmostEqual(a["peach"]["extra_ms"],5000)


if __name__ == "__main__":
    unittest.main()
