"""Independent defense examples from the combat audit."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.common.damage import defense_reduction, effective_defense


class DefenseTests(unittest.TestCase):
    def test_bypass_and_minimum(self):
        self.assertEqual(defense_reduction(0, 0), 1)
        self.assertEqual(defense_reduction(-5, 20), 1)
        self.assertEqual(defense_reduction(62100, 0, ignore_defense=True), 1)
        self.assertEqual(defense_reduction(1, 99.9), 5000 / 6001)

    def test_pierce_cap_and_truncation(self):
        self.assertEqual(defense_reduction(4000, 0), .5)
        self.assertEqual(defense_reduction(5000, 20), .5)
        self.assertEqual(effective_defense(5001, 20), 4000)
        self.assertEqual(effective_defense(62100, 100), 62)
        self.assertEqual(effective_defense(62100, 99.9), 62)
        self.assertEqual(effective_defense(5000, -1), 5000)
        self.assertEqual(effective_defense(10000, 100 * (1 - .8 * .7)), 5600)


if __name__ == "__main__":
    unittest.main()
