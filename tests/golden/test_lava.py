import sys
import unittest
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.lava import Lava
from engine.common.peach import Peach, encounter
from engine.classes import fp_mage


def lava(chapter, hits=None, shield=3000, cycles=()):
    timeline = SimpleNamespace(shield_ms=shield, casts=[], shield_durations=cycles)
    content = SimpleNamespace(content_type="Chapter Boss", chapter=chapter, timeline=timeline)
    model = SimpleNamespace(DATA=SimpleNamespace(__name__="test"), level=200, content=content, content_type=content.content_type,
                            art_effects=SimpleNamespace(rows={"flaming_lava": 8}, equipped={}))
    peach = Peach(encounter(content), 0, hits, 0, 70000, 0) if hits else None
    return Lava(model, peach, 0, 70000, None, None, [], defaultdict(list))


class LavaTests(unittest.TestCase):
    def test_independent_checks_and_single_removal(self):
        self.assertAlmostEqual(lava(39).factor(100, 0, False), 1 / 1.08)
        self.assertAlmostEqual(lava(39).factor(100, 12, True), 1)
        self.assertAlmostEqual(lava(6).factor(11000, 12, True), 1.04 * .85)
        self.assertAlmostEqual(lava(6, [11000]).factor(11000, 15, False), 1)
        self.assertAlmostEqual(lava(26, [20000]).factor(20000, 15, False), 1.04)
        self.assertAlmostEqual(lava(26).factor(16000, 12, True), 1 + (1.04 * .85 - 1) * 1001 / 5001)

    def test_shields_and_recasts(self):
        self.assertAlmostEqual(lava(31).factor(26000, 12, True), 1.6)
        self.assertAlmostEqual(lava(31).factor(29000, 12, True), 1)
        self.assertAlmostEqual(lava(31, shield=0).factor(26000, 12, True), 1)
        removed = lava(31, [26200])
        self.assertAlmostEqual(removed.factor(26200, 15, False), 1)
        self.assertAlmostEqual(removed.factor(51000, 12, True), 1.6)
        self.assertAlmostEqual(lava(44, [17000]).factor(29300, 12, True), 1.6)
        self.assertAlmostEqual(lava(44).factor(29300, 12, True), 1.6 * 1.04)

    def test_damage_breaks_each_pool_separately(self):
        from engine.common.shields import Pool, ShieldTrace
        pool = Pool(100)
        self.assertEqual(pool.absorb(60), (60, 0))
        self.assertEqual(pool.absorb(70), (40, 30))
        self.assertEqual(pool.absorb(1), (0, 1))
        trace = ShieldTrace(31, 1000, ((25999, 500), (26000, 60), (26200, 70), (51999, 100)))
        cycles = trace.durations(70000)
        self.assertEqual(cycles, (201, 1000))
        replay = lava(31, [26300, 51200], cycles=cycles)
        self.assertEqual(replay.peach.trace["dispels"][0][0], 51200)
        self.assertTrue(replay.shield_active(26200, None))
        self.assertFalse(replay.shield_active(26201, None))
        self.assertFalse(replay.shield_active(51201, 51200))
        fixed = ShieldTrace(44, 1000, ((29300, 100), (29400, 150)))
        replay = lava(44, cycles=fixed.durations(70000))
        self.assertTrue(replay.shield_active(29400, 29301))
        self.assertFalse(replay.shield_active(29401, None))

    def test_venom_is_not_refreshed_by_later_hits(self):
        from engine.classes import night_lord
        m = night_lord._Model(dict(night_lord.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                                   artifacts=[dict(key="flaming_lava", star=0)]))
        l = Lava(m, None, 0, 75000, None, None, [], defaultdict(list))
        self.assertAlmostEqual(l.venom[0][1], .6)
        self.assertAlmostEqual(l.venom[1][1], .24)
        self.assertAlmostEqual(l.no_debuff(l.hits[0], False), 1)
        self.assertAlmostEqual(l.no_debuff(l.hits[0] + 1, False), .4)

    def test_golem_keeps_attack_buff(self):
        from engine.common.world_boss import Golem
        m = fp_mage._Model(dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                                flat_attack=50000, flat_int=5000,
                                artifacts=[dict(key="flaming_lava", star=0), dict(key="peach_tree", star=0)]))
        peach = Peach(encounter(m.content), 0, [11000], 0, 75000, 0)
        g = Golem(m, peach, 75000)
        g.lava = Lava(m, peach, 0, 75000, None, None, [], defaultdict(list))
        regular, attack, defense, _ = g.factors(11000, True)
        self.assertAlmostEqual(regular, g.factor * 1.04)
        self.assertAlmostEqual(defense / attack, 1 / g.factor)
        self.assertAlmostEqual(defense, 1.04 * 1.15)
        self.assertEqual(m.player_dps, m.event_info["peach"]["world"]["remove_defense"])


if __name__ == "__main__":
    unittest.main()
