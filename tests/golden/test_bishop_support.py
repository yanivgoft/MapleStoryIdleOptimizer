import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode

FACTOR_MODE = factor_mode.pin("extended")
from engine.common.timeline import ally_rotation
from engine.classes import fp_mage
from engine import sensitivity


class BishopSupportTests(unittest.TestCase):
    def test_support_search_preserves_manual_summon(self):
        from engine.common import placement as p
        inputs = dict(fp_mage.defaults("World Boss"), level=122, timeline_summon=40,
                      companion_choice="Bishop", companion_level=2, total_mp=18000,
                      timeline_potion=80, _no_sweet_spot=True)
        builds = {}
        def run(entries):
            if entries not in builds:
                builds[entries] = fp_mage.model(dict(inputs, timeline_hold=entries))
            return builds[entries]
        entries = ((52030, 0, 5000, "opening"),)
        base = run(entries)
        ref = p.branch_totals(base)
        plans = list(p.support_plans(base, entries))
        self.assertTrue(any(row[-1][0] == 54060 and 38000 < row[-1][2] < 40000
                            and entries[0] in row for row in plans))
        winner = p.support_pass(run, ref, entries, None)
        self.assertGreaterEqual(p.objective(run(winner), ref), 1.)
        self.assertLessEqual(len(builds), 1 + p.SUPPORT_BUILDS)
        self.assertTrue(all(m.companion_result["s"] == 40 for m in builds.values()))

    def test_support_covers_fifth_attack_and_first_pulse(self):
        from engine.classes import marksman
        from engine.common import placement as p
        inputs = dict(marksman.defaults("World Boss"), level=200, attack_speed=57.3,
                      timeline_hold=(), timeline_summon=45, timeline_potion=None,
                      companion_choice="Bishop", companion_level=4)
        plans = list(p.support_plans(marksman.model(inputs), ()))[:p.SUPPORT_BUILDS]
        skills = {plan[-1][0] for plan in plans}
        self.assertGreaterEqual(len(skills), 5)
        self.assertEqual({plan[-1][0] for plan in plans if plan[-1][2] == 47000}, skills)

    def test_fixed_companion_haste(self):
        from engine.common.support import haste
        inputs = dict(fp_mage.defaults("World Boss"), level=122, companion_level=2,
                      timeline_summon=10, timeline_hold=(), timeline_potion=None, total_mp=0)
        plain = fp_mage.model(dict(inputs, companion_choice="None"))
        for name, bonus, end in (("Bow Master", 20, 30100), ("Shadower", 15, 40000),
                                 ("Buccaneer", 15, 25100), ("Corsair", 10, 40000)):
            with self.subTest(companion=name):
                skill, spans = haste(name, 10000, 40000)
                self.assertEqual(spans, ((10100, end, bonus),))
                self.assertEqual(haste(name, 10000, 10099)[1], ())
                m = fp_mage.model(dict(inputs, companion_choice=name))
                t = m.content.timeline
                self.assertEqual(m.companion_result["s"], 10)
                self.assertEqual(t.snapshot(10000), plain.content.timeline.snapshot(10000))
                self.assertTrue(any(k == skill for _, k, _ in t.active(10100)))
                self.assertFalse(any(k == skill for _, k, _ in t.active(end)))
                self.assertGreater(len(t.casts), len(plain.content.timeline.casts))

    def test_night_walker_haste(self):
        from engine.common.support import changes_rotation, night_walker_haste
        from types import SimpleNamespace
        self.assertFalse(changes_rotation("Night Walker", 1))
        self.assertTrue(changes_rotation("Night Walker", 2))
        casts = [SimpleNamespace(start=t, basic=t == 900)
                 for t in (300, 900, 1200, 1500, 1800, 2100, 2400, 4400)]
        skill, windows = night_walker_haste(casts, 6000, 11000)
        self.assertEqual(skill, 813470)
        self.assertEqual(windows[:2], ((6300, 7200, 5), (7200, 7500, 10)))
        self.assertEqual(windows[-2:], ((8400, 10400, 25), (10400, 12400, 5)))
        actual = ally_rotation("Night Walker", 4, 50, 30000)
        self.assertEqual(len(night_walker_haste(actual, 6000, 36000)[1]),
                         sum(not c.basic for c in actual))

    def test_paladin_shield_clock(self):
        from engine.common.companion import ck
        from engine.common.timeline import schedule_rows
        from types import SimpleNamespace
        t = SimpleNamespace(snapshot=lambda at: (0, 0, 1))
        rows = [r for r in ck.rows_with_keys() if r["comp"] == "Paladin" and r["id"] == "p3"]
        for length, expected in ((30, [10, 20]), (31, [10, 20, 30])):
            shield, = schedule_rows(t, rows, "Paladin", 2, 6, length, ck.cast_root)
            self.assertEqual(shield["impacts"], expected)
            self.assertEqual(shield["dur"], 5)
            self.assertEqual(shield["timed_friend"], 802470)

    def test_big_bang_and_speed(self):
        for level, offset in [(2, 500), (3, 417)]:
            casts = ally_rotation("Bishop", level, 0, 6000)
            basic = next(c for c in casts if c.basic)
            self.assertEqual(basic.events, (basic.start + offset,))
            self.assertEqual(casts[0].release - casts[0].start, 600 if level == 2 else 500)

    def test_departure_expires_on_start_but_keeps_cast_buffs(self):
        from engine.common.companion import run
        for summon in (6, 43):
            m = fp_mage.model(dict(fp_mage.defaults("World Boss"), level=122, attack_speed=57.7,
                                   companion_choice="Bishop", companion_level=2, timeline_summon=summon,
                                   companion_summon_time_increase_pct=12, timeline_hold=(), timeline_potion=80,
                                   total_mp=18602, _no_sweet_spot=True))
            h = m.comp_host
            stop = summon + 33.6
            def hit(at):
                def window(a, b):
                    self.assertLessEqual(b, 75.000001)
                    return float(a <= at < b)
                return run(dict(h, damage_window=window, attack_window=None), "Bishop", 2, 12, pin=(summon, 0))
            before, after = hit(stop - .01), hit(stop + .01)
            self.assertEqual(before["own_boss_dps"], after["own_boss_dps"])
            if summon == 6:
                # The last two active casts overlap at departure. Max damage
                # is OnStart, so only 15 + 20 Attack points remain.
                self.assertAlmostEqual(after["upl_b"], 35 / (100 + h["attack_bucket_avg"]))
                self.assertGreater(before["upl_b"], after["upl_b"])
                self.assertEqual(hit(stop + 11)["upl_b"], 0)
            else:
                self.assertEqual(after["upl_b"], 0)

    def test_mp_boost(self):
        from engine.common.timeline import rotate
        boosts, balances = [], []
        rotate([], 9000, 0, capacity=1000, initial=440, bishop=(1000, 7000, 1),
               boosts=boosts, balances=balances)
        self.assertEqual(balances, [(0, 440), (3000, 470), (5000, 500)])
        self.assertEqual(boosts, [5000])

    def test_bishop_mp_threshold_and_end_boundary(self):
        from engine.common.timeline import rotate
        for initial, expected in ((469, []), (470, [3000])):
            boosts = []
            rotate([], 8000, 0, capacity=1000, initial=initial, bishop=(1000, 5000, 2), boosts=boosts)
            self.assertEqual(boosts, expected)

    def test_bishop_refresh_and_level_gate(self):
        for level in (2, 3):
            m = fp_mage.model(dict(fp_mage.defaults("World Boss"), level=122, companion_choice="Bishop",
                                   companion_level=level, timeline_summon=10, timeline_hold=(), timeline_potion=None,
                                   total_mp=0, _no_sweet_spot=True))
            clock = m.content.timeline
            def values(at, skill):
                return [v for _, key, v in clock.active(at) if key == skill]
            self.assertEqual(values(10099, 806480), [])
            self.assertEqual(values(10100, 806480), [20] if level == 3 else [])
            self.assertEqual(values(clock.bishop[1], 806480), [])
            self.assertEqual(values(11999, 806460), [])
            self.assertEqual(values(12000, 806460), [8])
            self.assertEqual(values(14000, 806460), [8])
            self.assertEqual(values(clock.boosts[-1] + 5000, 806460), [])

    def test_angel_cooldown_and_travel(self):
        from types import SimpleNamespace
        from engine.common.ally_impact import world_procs
        from engine.common.movement import Motion
        timeline = SimpleNamespace(motion=Motion(3000, 0, 0, 2000))
        rows = [dict(kind="basic", impacts=[0, 1, 3, 3.9])]
        hits = list(world_procs(timeline, "Bishop", 3, 6, 4, rows, dict(chance=.2, icd=3)))
        self.assertEqual([at for at, _ in hits], [.3, 1.3, 3.3])
        self.assertAlmostEqual(sum(p for _, p in hits), .2 + .16 + .168)

    def test_player_clock(self):
        from engine.common.timeline import rotate
        kit = [dict(id=1, duration=1000, events=[500], cd=0)]
        casts = rotate(kit, 6000, 0, bishop=(900, 2666, 3))
        self.assertEqual([c.start for c in casts[:5]], [0, 1000, 1833, 2666, 3666])
        self.assertEqual(casts[1].events, (1417,))

    def test_night_lord_operations(self):
        from engine.common.ally_impact import scheduled
        from engine.common.movement import Motion
        def apply(key):
            return scheduled(dict(comp="Night Lord", id=key, impacts=[1.]), Motion(3000, 0, 0, 2000), 6)
        self.assertEqual(apply("special_b")["pct"], 2400)
        self.assertEqual(apply("special_n")["pct"], 800)
        self.assertEqual(apply("a2")["impacts"], [1.26])
        self.assertEqual(apply("a2")["atk"], 1)
        self.assertEqual(apply("a3_b")["impacts"], [2.2])

    def test_dawn_warrior_hp(self):
        from engine.common.world_boss import half_hp_clock
        damage = lambda start, stop: (stop - start) * 10000
        self.assertEqual(half_hp_clock(1, damage, 37000)(6, 30, 0), 10.001)
        self.assertEqual(half_hp_clock(1, damage, 37000)(6, 30, 300000), 8.001)
        self.assertEqual(half_hp_clock(20, damage, 75000)(33, 42, 300000), 75)
        from engine.common.companion import run
        d = dict(fp_mage.defaults("World Boss"), level=200, companion_choice="Dawn Warrior",
                 companion_level=10, timeline_hold=(), timeline_potion=None)
        host = fp_mage.model(d).comp_host
        def at(cross):
            return run(dict(host, half_hp=lambda *_: cross), "Dawn Warrior", 10, 40, pin=(33, 0))["comp_boss_dps"]
        self.assertGreater(at(33), at(75))

    def test_burst_boundaries(self):
        from engine.common.world_boss import Golem
        from types import SimpleNamespace
        # 10 DPS uniform plus 90 DPS of impacts, over ten seconds.
        clock = SimpleNamespace(end=10000, landed={1000: 30, 2000: 60})
        damage = Golem.damage_window(clock, 100)
        self.assertEqual(damage(1, 2), 310)
        self.assertEqual(damage(2, 3), 610)
        self.assertEqual(damage(0, 10), 1000)
        points = Golem.damage_window(clock, 100, attack_at=lambda at: 100 if at == 2000 else 0, average=25)
        self.assertAlmostEqual(points(1, 2), 300 / 100 + 10 / 125)
        self.assertAlmostEqual(points(2, 3), 600 / 200 + 10 / 125)
        self.assertAlmostEqual(points(0, 10), 6.8)

    def test_duration_rows_search_again_and_keep_manual_summon(self):
        for manual in (0, 12):
            data = dict(fp_mage.defaults("World Boss"), level=200, companion_choice="Corsair", world_boss_stage=20,
                        companion_level=10, timeline_summon=manual, timeline_hold=(), timeline_potion=None)
            base = sensitivity._Base(data, class_module=fp_mage)
            _, row, _ = sensitivity.summon_time_rows(base)
            before, after = row(0), row(40)
            if manual:
                self.assertEqual(after["summon_time_s"], manual)
            else:
                self.assertNotEqual(before["summon_time_s"], after["summon_time_s"])
            self.assertGreater(after["window_s"], before["window_s"])

    def test_replay_retains_only_non_cast_tags_before_new_floors(self):
        from engine.common.placement import seed_from
        tags = (("music_summon", 0, 12000), ("order", (54040,)))
        data = dict(fp_mage.defaults("World Boss"), level=200, timeline_hold=tags, timeline_potion=None)
        base = sensitivity._Base(data, class_module=fp_mage)
        for entries in (seed_from(base.model), sensitivity._replay_hold(base)):
            self.assertEqual(entries[:2], tags)

    def test_equipped_matches_comparison(self):
        for summon in (0, 28):
            inputs = dict(fp_mage.defaults("World Boss"), level=200, attack_speed=57.3,
                          companion_summon_time_increase_pct=40, companion_choice="Bishop",
                          companion_level=10, companion_levels={}, timeline_summon=summon,
                          timeline_hold=(), timeline_potion=None)
            base = sensitivity._Base(inputs, class_module=fp_mage, naive=False)
            ranking = sensitivity.companion_table(base, 10)
            bishop = next(r for r in ranking["rows"] if r["name"] == "Bishop")
            self.assertAlmostEqual(bishop["companion_dps"] / base.model.companion_dps, 1)
            self.assertEqual(base.model.content.timeline.summon, summon)
            if summon:
                self.assertEqual(base.model.companion_result["s"], summon)

    def test_world_boss_comparison_replays_player(self):
        from importlib import import_module
        from engine import CLASSES
        for job in CLASSES:
            cls = import_module("engine.classes." + job)
            inputs = dict(cls.defaults("World Boss"), level=200, attack_speed=57.3, total_mp=5000,
                          companion_summon_time_increase_pct=40, companion_level=10,
                          companion_levels={}, timeline_hold=(), timeline_potion=None)
            def build(name):
                return sensitivity._Base(dict(inputs, companion_choice=name), class_module=cls, naive=False)
            neutral, bishop = build("None"), build("Bishop")
            rows = sensitivity.companion_table(bishop, 10)["rows"]
            for row, other in zip(rows, sensitivity.companion_table(neutral, 10)["rows"]):
                self.assertAlmostEqual(row["pct_gain"], other["pct_gain"], msg=(job, row["name"]))
                equipped = bishop if row["name"] == "Bishop" else build(row["name"])
                key = (job, row["name"])
                self.assertAlmostEqual(row["pct_gain"], 100 * equipped.total / neutral.total, msg=key)
                # Own damage, support in the companion ledger, and changes
                # already credited to player casts must each appear once.
                cr = equipped.model.companion_result
                direct = cr["own_boss_dps"]
                support = cr["upl_b"] / equipped.model.fight_duration
                player_delta = equipped.model.player_dps - neutral.model.player_dps
                self.assertAlmostEqual(row["dps_gain"] / neutral.total,
                                       (direct + support + player_delta) / neutral.total, msg=key)

    def test_comparison_without_equipped_companion(self):
        inputs = dict(fp_mage.defaults("World Boss"), level=200, companion_choice="None",
                      companion_level=0, timeline_hold=(), timeline_potion=None)
        base = sensitivity._Base(inputs, class_module=fp_mage, naive=False)
        m = base.model
        self.assertIsNotNone(m.content.timeline)
        self.assertEqual(m.comp_host["player_boss"], m.pb_total)


if __name__ == "__main__":
    unittest.main()
