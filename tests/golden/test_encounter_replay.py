import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode

FACTOR_MODE = factor_mode.pin("extended")
from engine.encounter_replay import reach_delay_ms, replay
from engine.common.factors import legacy_clamp


class ReplayTest(unittest.TestCase):
    def test_bishop_recipient_hp(self):
        from engine.common.timeline import bishop_haste
        self.assertEqual(bishop_haste((1000, 2000, 3, ((0, 100), (1150, 72), (1750, 29)))),
                         [(1100, 1300, 20), (1300, 1900, 14), (1900, 2000, 4)])
        with legacy_clamp(False):
            case = dict(job="fp_mage", inputs=dict(content_type="World Boss", level=150,
                        companion_choice="Bishop", companion_level=3, timeline_summon=30, timeline_hold=()))
            self.assertAlmostEqual(replay(dict(case, player_hp_pct=[[0, 100]]))["difference"], 0, delta=1)
            self.assertLess(replay(dict(case, player_hp_pct=[[0, 29]]))["difference"], 0)
            case["inputs"]["companion_level"] = 2
            self.assertLess(replay(dict(case, player_hp_pct=[[0, 29]]))["difference"], 0)
            self.assertEqual(replay(dict(case, player_hp_pct=[[0, 30]]))["difference"], 0)
            with self.assertRaises(ValueError):
                replay(dict(case, player_hp_pct=[[0, 30], [0, 20]]))

    def test_stationary_and_moving(self):
        self.assertEqual(reach_delay_ms(2000, 1000, 675), 1482)
        self.assertEqual(reach_delay_ms(1000, 1500, 0), 0)
        self.assertIsNone(reach_delay_ms(1000, 500, 0))

    def test_no_default_trace_leaks(self):
        case = dict(job="fp_mage", inputs=dict(content_type="Weapon Dungeon", level=200, timeline_mode="Timeline",
                                               artifacts=[dict(key="old_music_box", star=0)]))
        measured = replay(dict(case, applications=[[6000, 1], [15000, 1]]))
        # The optimizer may beat this particular trace. Compare a measured
        # application with measured absence, then verify the default is intact.
        absent = replay(dict(case, applications=[]))
        self.assertGreater(measured["replay_dps"], absent["replay_dps"])
        self.assertEqual(measured["baseline_dps"], absent["baseline_dps"])
        self.assertEqual(replay(case)["difference"], 0)

    def test_finale_depletion(self):
        with legacy_clamp(False):
            case = dict(job="fp_mage", inputs=dict(content_type="Breakthrough", chapter_stage="31-15", level=200,
                                                   timeline_mode="Timeline", artifacts=[dict(key="flaming_lava", star=0)]))
            report = replay(dict(case, shield=dict(maximum_hp=1000, lines=[[26000, 60], [26200, 70], [51999, 100]])))
            self.assertEqual(report["natural_shield_durations_ms"], (201, 1000))
            # A tiny measured pool breaks sooner than the estimated chapter pool.
            self.assertLess(report["difference"], 0)

    def test_estimated_shields(self):
        from engine.classes import hero
        from unittest.mock import patch
        for chapter, full in ((31, (25000, 19000)), (44, (24000, 16700))):
            inputs = dict(hero.defaults("Chapter Boss"), chapter_stage=str(chapter), level=200,
                          timeline_mode="Timeline", artifacts=[dict(key="flaming_lava", star=0)])
            model = hero.model(inputs)
            self.assertEqual(model.content.timeline.shield_durations, full)
            self.assertEqual(model.result()["timeline"]["lava"]["shield_durations_ms"], list(full))
            with patch.dict("engine.common.shields.ESTIMATED_HP", {chapter: 1}):
                durations = hero.model(inputs).content.timeline.shield_durations
                self.assertTrue(all(0 < d < limit for d, limit in zip(durations, full)))


if __name__ == "__main__":
    unittest.main()
