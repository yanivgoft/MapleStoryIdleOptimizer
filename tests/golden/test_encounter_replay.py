import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.encounter_replay import reach_delay_ms, replay
from engine.common.factors import legacy_clamp


class ReplayTest(unittest.TestCase):
    def test_stationary_and_moving(self):
        self.assertEqual(reach_delay_ms(2000, 1000, 675), 1482)
        self.assertEqual(reach_delay_ms(1000, 1500, 0), 0)
        self.assertIsNone(reach_delay_ms(1000, 500, 0))

    def test_no_default_trace_leaks(self):
        case = dict(job="fp_mage", inputs=dict(content_type="Weapon Dungeon", level=200, timeline_mode="Timeline",
                                               artifacts=[dict(key="old_music_box", star=0)]))
        measured = replay(dict(case, applications=[[6000, 1], [15000, 1]]))
        self.assertGreater(measured["difference"], 0)
        self.assertEqual(replay(case)["difference"], 0)

    def test_finale_depletion(self):
        with legacy_clamp(False):
            case = dict(job="fp_mage", inputs=dict(content_type="Breakthrough", chapter_stage="31-15", level=200,
                                                   timeline_mode="Timeline", artifacts=[dict(key="flaming_lava", star=0)]))
            report = replay(dict(case, shield=dict(maximum_hp=1000, lines=[[26000, 60], [26200, 70], [51999, 100]])))
            self.assertEqual(report["natural_shield_durations_ms"], (201, 1000))
            self.assertGreater(report["difference"], 0)


if __name__ == "__main__":
    unittest.main()
