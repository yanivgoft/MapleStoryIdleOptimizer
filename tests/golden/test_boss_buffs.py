import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine import artifacts

data = json.loads((ROOT / 'web/src/lib/bossBuffs.json').read_text())


def profile(mode, stage):
    return data['profiles'][data['encounters'][mode][str(stage)]]


class BossBuffTests(unittest.TestCase):
    def test_roster(self):
        for mode, count, positive in [('Chapter Boss', 50, 23), ('Breakthrough', 604, 23),
                                      ('Weapon Dungeon', 160, 160), ('Enhancement Dungeon', 160, 0),
                                      ('Hero Dungeon', 160, 0), ('World Boss', 20, 20)]:
            keys = data['encounters'][mode]
            self.assertEqual(len(keys), count)
            self.assertEqual(sum(bool(profile(mode, k)['buffs']) for k in keys), positive)
        with (ROOT / 'data/boss-buffs.csv').open() as f:
            rows = list(csv.DictReader(f))
        self.assertTrue(all(None not in row and None not in row.values() for row in rows))
        self.assertEqual(len({r['content'] for r in rows}), 15)

    def test_peach_ranks(self):
        self.assertEqual(data['ranks'], [artifacts.sv('peach_tree_enemy_dmg_taken', i) for i in range(8)])

    def test_target_and_state_flags(self):
        self.assertFalse(profile('Breakthrough', '39-2')['buffs'])
        self.assertFalse(profile('Breakthrough', '31-2')['buffs'])
        self.assertEqual(profile('Breakthrough', '31-15')['buffs'][0]['state'], 'Shield')
        self.assertIn('ShieldNotBuff', profile('Chapter Boss', 44)['other'])
        self.assertIn('BossAttackPowerUp', profile('Chapter Boss', 39)['other'])
        self.assertEqual([b['state'] for b in profile('Chapter Boss', 44)['buffs']], ['AttackUp'])
        for stage in range(1, 21):
            buffs = profile('World Boss', stage)['buffs']
            self.assertEqual({b['state'] for b in buffs}, {'AttackUp', 'DefenceUp'})
            self.assertTrue(all(b['skill'] == 9100840 and b['duration'] == 15000 for b in buffs))


if __name__ == '__main__':
    unittest.main()
