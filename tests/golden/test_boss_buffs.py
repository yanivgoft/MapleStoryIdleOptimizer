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
            self.assertEqual({b["effect"] for b in buffs},
                             {"AttackR +15% at one stack", "DefenceR +15% at one stack"})
            self.assertTrue(all(b['skill'] == 9100840 and b['duration'] == 15000 for b in buffs))


class PeachTimelineTests(unittest.TestCase):
    def test_refresh_overlap_and_wave(self):
        from engine.common.peach import Peach
        p = Peach(profile('World Boss', 1), 7, [10800, 10900, 11200], 0, 11500, 24)
        self.assertAlmostEqual(sum(v for _, v in p.dispels), 1)
        self.assertAlmostEqual(p.value(10900), 36 * 1.2)
        self.assertAlmostEqual(p.value(11200), 36 * 1.36)
        self.assertAlmostEqual(p.value(16200), 0)
        self.assertLess(p.trace['extra_ms'], 701)
        q = Peach(profile('Breakthrough', '39-2'), 0, [19000, 20000], 19000, 30000, 11)
        self.assertEqual(q.value(18999), 11)
        self.assertEqual(q.value(19000), 0)
        self.assertAlmostEqual(q.value(20000), 3)
        self.assertEqual(q.dispels, [])

    def test_once_and_expiry(self):
        from engine.common.peach import dispel_times
        windows = [(100, 100, 200), (100, 100, 200)]
        self.assertEqual(dispel_times([99, 100, 101, 250], windows), [(100, 1)])
        self.assertEqual(dispel_times([300], windows), [])
        self.assertEqual(dispel_times([101, 102], [(100, 103, 200)]), [(101, .5), (102, .25)])

    def test_scored_content(self):
        from engine.classes import fp_mage
        for mode, stage, has_dispel in [('Chapter Boss','31',True), ('Chapter Boss','39',False),
                                        ('World Boss','20',True), ('Breakthrough','39-2',False),
                                        ('Enhancement Dungeon','80',False), ('Weapon Dungeon','80',True)]:
            p = dict(fp_mage.defaults(mode), level=200, chapter_stage=stage,
                     artifacts=[dict(key='peach_tree', star=7)])
            self.assertNotIn('timeline', fp_mage.compute(p))
            p.update(timeline_mode='Buffs first')
            trace = fp_mage.compute(p)['timeline']['peach']
            self.assertEqual(bool(trace['dispels']), has_dispel, mode)
            self.assertEqual(trace['amount'], 36)
            self.assertLessEqual(trace['extra_ms'], 5000.00001)
            p.update(artifacts=[])
            self.assertNotIn('peach', fp_mage.compute(p)['timeline'])


if __name__ == '__main__':
    unittest.main()
