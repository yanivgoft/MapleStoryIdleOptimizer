import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.companion import linked_attack


class CompanionAudit(unittest.TestCase):
    def test_linked_attack(self):
        self.assertEqual(linked_attack(50, 1), .3)
        self.assertEqual(linked_attack(99, 2), .633)
        self.assertEqual(linked_attack(100, 10), .9)
        self.assertEqual(linked_attack(200, 10), .9)


if __name__ == "__main__":
    unittest.main()
