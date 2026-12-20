import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.timeline import ally_rotation
from engine.classes import fp_mage
from engine import sensitivity


class BishopSupportTests(unittest.TestCase):
    def test_big_bang_and_speed(self):
        for level, offset in [(2, 500), (3, 417)]:
            casts = ally_rotation("Bishop", level, 0, 6000)
            basic = next(c for c in casts if c.basic)
            self.assertEqual(basic.events, (basic.start + offset,))
            self.assertEqual(casts[0].release - casts[0].start, 600 if level == 2 else 500)

    def test_comparison_without_equipped_companion(self):
        inputs = dict(fp_mage.defaults("World Boss"), level=200, companion_choice="None",
                      companion_level=0, timeline_hold=(), timeline_potion=None)
        base = sensitivity._Base(inputs, class_module=fp_mage, naive=False)
        m = base.model
        self.assertIsNotNone(m.content.timeline)
        self.assertEqual(m.comp_host["player_boss"], m.pb_total)


if __name__ == "__main__":
    unittest.main()
