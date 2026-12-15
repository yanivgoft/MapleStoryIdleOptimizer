import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.timeline import Timeline, PLAYERS


class TimelineTests(unittest.TestCase):
    def test_snapshot(self):
        t = Timeline("fp_mage", dict(level=200, attack_speed=57.3), 48)
        self.assertEqual(t.snapshot(6000), (66.57, 32, 1.15))
        self.assertEqual(t.snapshot(20000), (57.3, 0, 1))
        self.assertEqual([c.events[0] for c in t.casts if c.skill == 52030], [1441, 20014, 38519])

    def test_resource_clock(self):
        for job in PLAYERS:
            t = Timeline(job, dict(level=200, timeline_mp=1000, timeline_recovery=100), 40)
            spent = 0
            for cast in t.casts:
                spent += cast.cost
                self.assertLessEqual(spent, 1000 + cast.start // 1000 * 100)
            self.assertTrue(t.casts)
            self.assertTrue(all(a.release <= b.start for a,b in zip(t.casts, t.casts[1:])))


if __name__ == "__main__":
    unittest.main()
