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
        from engine.common.peach import Peach, toughness
        def fight(chapter, hits):
            return Peach(profile('Chapter Boss', chapter), 7, hits, 0, 40000, 0)

        self.assertEqual(fight(6, [15900]).dispels, [])
        self.assertEqual(fight(6, [15900, 25900]).dispels, [(25900, 1)])
        early = fight(11, [7700, 16000])
        self.assertEqual(early.trace['targets'], ['AttackUp'])
        self.assertEqual(toughness(early.cases[0][-1], 16000), .15)
        late = fight(11, [16000])
        self.assertEqual(late.trace['targets'], ['Toughness'])
        self.assertEqual(toughness(late.cases[0][-1], 16000), 0)
        self.assertEqual(fight(17, [9700]).dispels, [(9700, 1)])
        switched = fight(33, [12200, 30800])
        self.assertEqual(switched.trace['targets'], ['AttackUp'])
        self.assertAlmostEqual(toughness(switched.cases[0][-1], 30800), .15)

    def test_leviathan_retry_preserves_clock_and_regular_rng(self):
        from engine.common.peach import Peach, toughness, battle_cases
        boss = profile('Breakthrough', '26-10')
        peach = Peach(boss, 7, [16000, 20000], 0, 41000, 0)
        self.assertEqual(peach.trace['targets'], ['Toughness'])
        self.assertAlmostEqual(peach.dispels[0][1], 1001 / 5001)
        self.assertAlmostEqual(peach.regular(20000), .2 * 36)
        self.assertAlmostEqual(peach.value(20000), 1.2 * 36)
        for _, _, _, intervals in peach.cases:
            self.assertEqual(toughness(intervals, 20000), 0)
            self.assertAlmostEqual(toughness(intervals, 40000), .15)
        intervals = next(battle_cases(boss, [], 0, 41000))[-1]
        self.assertAlmostEqual(toughness(intervals, 16000), .15 * 1001 / 5001)
        self.assertAlmostEqual(toughness(intervals, 40000), .15)

    def test_scored_content(self):
        from engine.classes import fp_mage
        for mode, stage, has_dispel in [('Chapter Boss','31',True), ('Chapter Boss','39',False),
                                        ('World Boss','20',True), ('Breakthrough','39-2',False),
                                        ('Enhancement Dungeon','80',False), ('Weapon Dungeon','80',True)]:
            p = dict(fp_mage.defaults(mode), level=200, chapter_stage=stage, timeline_mode='Average',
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
