import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.music_box import (Applications, MusicBox, debuff_chance,
                                     debuff_duration_factor, weapon_contacts, world_contacts)
from engine.common.timed_artifacts import timer_factor
from engine.classes import fp_mage


class MusicBoxTests(unittest.TestCase):
    def test_successful_applications(self):
        box = MusicBox(Applications(((9000, 1), (12000, 1), (44000, 1))), 75000, 25)
        self.assertAlmostEqual(box.mean, 25 * 50 / 75)
        for t, bonus in [(9199, 0), (9200, 25), (34199, 25), (34200, 0), (44200, 25), (75000, 0)]:
            self.assertAlmostEqual(box.mean + box.delta(t), bonus)
        overlap = MusicBox(Applications(((0, 1), (19999, 1), (20000, 1))), 60000, 20)
        self.assertAlmostEqual(overlap.mean, 15)

    def test_branching_and_clipping(self):
        box = MusicBox(Applications(((0, .5), (1000, .5), (36900, 1))), 37000, 25)
        self.assertAlmostEqual(box.mean, 25 * .75 * 25 / 37)
        self.assertAlmostEqual(box.mean + box.delta(500), 12.5)
        self.assertAlmostEqual(box.mean + box.delta(1200), 18.75)
        self.assertAlmostEqual(box.mean + box.delta(25200), 6.25)
        self.assertEqual(debuff_chance(15, 5), .9)
        self.assertAlmostEqual(debuff_chance(40, 0), .597)
        self.assertAlmostEqual(debuff_duration_factor(40, 0), .47)
        self.assertEqual(debuff_duration_factor(40, 50), 1)

    def test_contacts_are_not_guaranteed(self):
        self.assertEqual(list(weapon_contacts(4600, 22000)), [6000, 15000])
        self.assertEqual([t for t, _ in world_contacts(7000, 75000)],
                         [9000, 12000, 13200, 16500, 22000, 44000, 47000, 48200, 51500, 57000])

    def test_scored_only_on_evidence(self):
        for mode in ("Timeline", "Average"):
            inputs = dict(fp_mage.defaults("Weapon Dungeon"), timeline_mode=mode, level=200,
                          artifacts=[dict(key="old_music_box", star=0)])
            baseline = fp_mage.model(inputs)
            self.assertEqual(baseline.art_pre.omb, 0)
            run = fp_mage.model(dict(inputs, _music_box_trace=Applications(((6000, 1),))))
            pre = run.art_pre
            self.assertAlmostEqual(pre.omb, 25 * 15800 / 22000)
            self.assertGreater(run.result()["total_dps"], baseline.result()["total_dps"])
            self.assertAlmostEqual(timer_factor(pre, 6200, 100) / timer_factor(pre, 6199, 100), 225 / 200)


if __name__ == "__main__":
    unittest.main()
