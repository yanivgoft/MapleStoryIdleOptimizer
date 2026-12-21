import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode

FACTOR_MODE = factor_mode.pin("extended")
from engine.common import content, factors
from engine.classes import fp_mage


class EncounterClocks(unittest.TestCase):
    def test_separate_clocks(self):
        with factors.legacy_clamp(False):
            self.assertIsNone(content.scheduled_spawn("Breakthrough", 2))
            for ch, end in [(3, 39), (38, 39), (39, 36.5)]:
                self.assertEqual(content.scheduled_spawn("Breakthrough", ch), 19)
                self.assertEqual(content.boss_appear_time("Breakthrough", ch), 20)
                self.assertEqual(content.compute_fight_duration("Breakthrough", ch), end)

    def test_single_boss_clear(self):
        with factors.legacy_clamp(False):
            for ch in (3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19):
                p = dict(fp_mage.defaults("Breakthrough"), chapter_stage=f"{ch}-10", timeline_mode="Average")
                m = fp_mage.model(p)
                self.assertEqual((m.normal_weight, m.content.boss_appear), (0, 0))
                self.assertEqual(m.fight_duration, {3: 40, 4: 55}.get(ch, 70))

    def test_final_stage(self):
        with factors.legacy_clamp(False):
            for stage in ("31-15", "44-20"):
                for mode in ("Timeline", "Average"):
                    inputs = dict(fp_mage.defaults("Breakthrough"), chapter_stage=stage, level=200, timeline_mode=mode)
                    model = fp_mage.model(inputs)
                    self.assertEqual((model.fight_duration, model.content.boss_appear), (70, 0))
                    self.assertEqual(model.normal_weight, 0)
                    self.assertEqual(inputs["content_type"], "Breakthrough")
                    self.assertEqual(model.result()["total_dps"],
                                     fp_mage.compute(dict(inputs, content_type="Chapter Boss"))["total_dps"])
            for stage in ("31-14", "44-19", "3-9", "31", "bad"):
                self.assertFalse(content.trial_finale(dict(content_type="Breakthrough", chapter_stage=stage)))


if __name__ == "__main__":
    unittest.main()
