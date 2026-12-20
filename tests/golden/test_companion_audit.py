import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.companion import linked_attack


class CompanionAudit(unittest.TestCase):
    def test_operation_rolls(self):
        from engine.common.ally_impact import world_procs
        rows = [dict(kind="basic", impacts=[0., 1.]), dict(kind="dot", impacts=[.2]),
                dict(kind="hit", atk=4, impacts=[.4]), dict(kind="hit", atk=1, impacts=[.6], g_br="nonboss")]
        def count(trigger):
            proc = dict(trig=trigger, chance=1, icd=0)
            return list(world_procs(None, "Blaze Wizard", 4, 6, 2, rows, proc))
        self.assertEqual(len(count("basic")), 2)
        self.assertEqual(len(count("any")), 3)

    def test_linked_attack(self):
        self.assertEqual(linked_attack(50, 1), .3)
        self.assertEqual(linked_attack(99, 2), .633)
        self.assertEqual(linked_attack(100, 10), .9)
        self.assertEqual(linked_attack(200, 10), .9)


if __name__ == "__main__":
    unittest.main()
