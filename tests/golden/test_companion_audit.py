import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode

FACTOR_MODE = factor_mode.pin("extended")
from engine.common.companion import linked_attack


class CompanionAudit(unittest.TestCase):
    def test_static_kits_survive_active_schedule_changes(self):
        from engine.classes import corsair
        from engine.common.companion import cpm

        def score(name, level):
            model = corsair._Model(dict(corsair.defaults("World Boss"), level=150,
                companion_choice=name, companion_level=level, timeline_summon=12,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
            return model.companion_dps

        before = score("Shadower", 4)
        self.assertGreater(before, 0)
        score("Shadower", 1)
        score("Bishop", 4)
        self.assertEqual(score("Shadower", 4), before)
        for name, rows in cpm._KITS.items():
            self.assertEqual(rows, [r for r in cpm.ck.rows_with_keys() if r["comp"] == name])

    def test_buccaneer_snapshot_replaces_average_once(self):
        from engine.classes import buccaneer
        from engine.common.timeline import snapshot_multiplier
        model = buccaneer._Model(dict(buccaneer.defaults("World Boss"), level=150,
            companion_choice="Blaze Wizard", companion_level=4, timeline_summon=12,
            timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
        host = model.comp_host
        t = host["timeline"]
        first = next(c.events[0] for c in t.casts if c.skill == 113030)
        for at, base in ((0, 100), (first + 12000, 250), (first + 15000, 0)):
            raw = snapshot_multiplier(t, at, host["avgbuff_snap"], 0, 0, host.get("linked_buffs"))
            adjusted = snapshot_multiplier(t, at, host["avgbuff_snap"], 0, 0,
                                           host.get("linked_buffs"), host["snapshot_state_factor"])
            self.assertAlmostEqual(adjusted / raw, (100 + model.coeff_pct(base, 21, True, 3)) /
                                   (100 + model.serpent_scale_avg))

    def test_world_boss_conditional_scoring_uses_one_summon_plan(self):
        from engine.classes import fp_mage
        from engine.common.finisher_score import score_companion, _build
        args = dict(fp_mage.defaults("World Boss"), level=150, attack_speed=57.3,
                    companion_choice="Shadower", companion_level=4, timeline_summon=6,
                    timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
        expected, rows = score_companion(fp_mage, args)
        self.assertGreater(len(rows), 1)
        self.assertAlmostEqual(sum(r.probability for r in rows), 1.)
        direct = 0.
        for row in rows:
            scored = _build(fp_mage, args, ally_ids=row.ally_children)
            self.assertEqual(scored.companion_result["s"], 6)
            self.assertEqual(scored.total_dps, row.dps)
            direct += row.probability * scored.total_dps
        self.assertAlmostEqual(expected, direct)
        self.assertGreater(max(r.dps for r in rows), min(r.dps for r in rows))

    def test_cosmic_queue_matches_the_automatic_rotation_clock(self):
        from types import SimpleNamespace
        from engine.common.ally_impact import world_procs
        from engine.common.timeline import ally_rotation
        for tick_clock, delay in ((True, 100), (False, 127)):
            t = SimpleNamespace(tick_clock=tick_clock, snapshot=lambda at: (57.3, 0, 1))
            casts = ally_rotation("Dawn Warrior", 4, 57.3, 12000, tick_clock=tick_clock)
            expected = [(c.start + delay) / 1000 for c in casts if c.basic and c.start + delay < 12000]
            hits = list(world_procs(t, "Dawn Warrior", 4, 6, 12, [], dict(chance=1, icd=0)))
            self.assertTrue(expected)
            self.assertEqual([t for t, p in hits if p], expected)

    def test_queued_attacks_roll_only_on_contact(self):
        from types import SimpleNamespace
        from engine.common.linked_passives import attacks
        t = SimpleNamespace(actions=[dict(id=14030, attack=True)], duration=1500,
                            casts=[SimpleNamespace(skill=14030, events=(0, 500))],
                            queue_time=lambda skill, at: at + 1000)
        self.assertEqual(attacks(t), [1000])

    def test_attack_is_read_on_each_dot_tick(self):
        from engine.classes import fp_mage
        inputs = dict(fp_mage.defaults("World Boss"), timeline_hold=(), _probe=True)
        probe = fp_mage.model(inputs).probe
        key = "FLAME_HAZE_DOT"
        (first, x), (second, y) = probe["rows"][key][1][:2]
        weight = probe["weight"]
        self.assertAlmostEqual(weight(first, key), x)
        probe["effects"][("Attack", -1)] = [(first, first + 1, 100)]
        self.assertGreater(weight(first, key), x)
        self.assertAlmostEqual(weight(second, key), y)

    def test_operation_rolls(self):
        from engine.common.ally_impact import world_procs
        rows = [dict(kind="basic", impacts=[0., 1.]), dict(kind="dot", impacts=[.2]),
                dict(kind="hit", atk=4, impacts=[.4]), dict(kind="hit", atk=1, impacts=[.6], g_br="nonboss")]
        def count(trigger):
            proc = dict(trig=trigger, chance=1, icd=0)
            return list(world_procs(None, "Blaze Wizard", 4, 6, 2, rows, proc))
        self.assertEqual(len(count("basic")), 2)
        self.assertEqual(len(count("any")), 3)

    def kit(self, name, duration=12):
        from engine.common.companion import ck
        from engine.common.timeline import schedule_rows
        from types import SimpleNamespace
        rows = [r for r in ck.rows_with_keys() if r["comp"] == name and r["maxlvl"] > 10]
        clock = SimpleNamespace(snapshot=lambda _: (0, 0, 1))
        return {r["id"]: r for r in schedule_rows(clock, rows, name, 10, 6, duration, ck.cast_root)}

    def test_warriors_and_mages(self):
        from engine.common.timeline import ally_rotation
        for name, skill, delay in [("Hero", 801440, 1000), ("Paladin", 802430, 700)]:
            cast = next(c for c in ally_rotation(name, 10, 0, 12000) if c.skill == skill)
            self.assertEqual(cast.events[0] - cast.start, delay)
        self.assertEqual(len(self.kit("FP Mage")["a2"]["impacts"]), 3)
        self.assertGreater(self.kit("IL Mage")["a3_taken"]["impacts"][0], 0)
        self.assertTrue(self.kit("Dark Knight")["a3"]["impacts"])

    def test_bishop_friend_delay(self):
        from engine.classes import fp_mage
        from engine.common.companion import run
        inputs = dict(fp_mage.defaults("World Boss"), companion_choice="Bishop", companion_level=2,
                      timeline_summon=10, timeline_hold=(), _no_sweet_spot=True)
        host = fp_mage.model(inputs).comp_host
        def uplift(at):
            h = dict(host, damage_window=lambda a, b: 1e15 if a <= at < b else 0.)
            return run(h, "Bishop", 2, 0, pin=(10, 0))["upl_b"]
        self.assertEqual(uplift(10.099), 0.)
        self.assertGreater(uplift(10.1), 0.)
        self.assertEqual(self.kit("Corsair")["p1"]["friend_delay"], .1)

    def test_projectile_overtaking(self):
        from types import SimpleNamespace
        from engine.common.ally_impact import scheduled
        from engine.common.companion import cpm
        motion = SimpleNamespace(distance=lambda at: 10000 if at == 6000 else 0)
        for name, key in (("Night Lord", "a2"), ("Wind Archer", "song")):
            row = scheduled(dict(comp=name, id=key, impacts=[0., .2], dur=1), motion, 6.)
            # The second launch is the only hit before despawn. Consumers
            # take the first N arrivals when computing phase and uptime.
            self.assertEqual(cpm._casts(row, .5), 1)
            self.assertEqual(row["impacts"][0], .2)
            self.assertAlmostEqual(cpm._uptime(row, 1, .5), .6)

    def test_mage_stack_pipelines_are_personal(self):
        from engine.classes import fp_mage, ice_lightning_mage
        from engine.common import factors
        for job in (fp_mage, ice_lightning_mage):
            for level in (65, 66, 98, 122, 125):
                with self.subTest(job=job.__name__, level=level), factors.legacy_clamp(False):
                    q = dict(job.defaults("World Boss"), level=level, companion_choice="Bishop",
                             companion_level=2, timeline_hold=(),
                             timeline_summon=40, _no_sweet_spot=True)
                    m = job.model(q)
                    args = (100., True, 1., dict(mastery=0))
                    player = m.hit_damage(*args)
                    ally = m.comp_host["unit"] * 100
                    if job is fp_mage:
                        m.burning_magic_mult = 1.
                        m.fervent_drain_pct = 0.
                    else:
                        m.damage_bonus = 0.
                    self.assertAlmostEqual(ally / m.hit_damage(*args), 1.)
                    if level == 65:
                        self.assertAlmostEqual(player / ally, 1.)
                    elif job is fp_mage and level < 125:
                        self.assertAlmostEqual(player / ally, 1.15 if level < 98 else 1.25)
                    else:
                        self.assertGreater(player, ally)
                    if job is fp_mage:
                        m.elemental_decrease_mult *= 1.1
                        self.assertAlmostEqual(m.hit_damage(*args, companion=True) / ally, 1.1)

    def test_mage_amp_snapshot(self):
        from engine.classes import bishop, fp_mage, ice_lightning_mage
        from engine.common.timeline import snapshot_multiplier
        for job in (bishop, fp_mage, ice_lightning_mage):
            with self.subTest(job=job.__name__):
                inputs = dict(job.defaults("World Boss"), companion_choice="Night Lord", companion_level=2,
                              timeline_summon=10, timeline_hold=(), total_mp=10000,
                              _no_sweet_spot=True)
                model = job.model(inputs)
                timeline = model.comp_host["timeline"]
                timeline.balances = [(0, 3499), (10001, 10000)]
                def factor():
                    return snapshot_multiplier(timeline, 10000, lambda *_: 1., 0., 0.)
                low = factor()
                timeline.balances = [(0, 3500), (10001, 0)]
                self.assertAlmostEqual(factor() / low, 1 + model.element_amp_pct / 100)
                timeline.capacity = 0
                self.assertAlmostEqual(factor() / low, 1 + model.element_amp_pct / 100)

    def test_archer_events(self):
        bow = self.kit("Bow Master")
        self.assertEqual(len(bow["a1"]["impacts"]), 3)
        self.assertEqual(len(bow["a3"]["impacts"]), 20)
        self.assertEqual(len(self.kit("Marksman")["a1"]["impacts"]), 3)
        wind = self.kit("Wind Archer")
        self.assertEqual(len(wind["song"]["impacts"]), 13)
        self.assertEqual(wind["pinpoint_second"]["impacts"], wind["pinpoint_debuff"]["impacts"])
        self.assertAlmostEqual(wind["pinpoint_second"]["impacts"][0] - wind["pinpoint"]["impacts"][0], .6)

    def test_shadower_finisher(self):
        full = self.kit("Shadower")
        self.assertEqual(full["a3"]["impacts"][0], 1.9)
        self.assertEqual(full["a3"]["stun"], 0)
        self.assertEqual(full["a3_fin"]["impacts"][0], 2.6)
        self.assertEqual(full["a3_fin"]["stun_p"], .3)
        self.assertEqual(full["basic"]["impacts"][0], 3.6)
        self.assertEqual(self.kit("Shadower", 2.5)["a3_fin"]["impacts"], [])

    def test_shadower_defense_and_expiry(self):
        from engine.common.world_boss import Golem, shadower_rolls
        from types import SimpleNamespace
        obj = SimpleNamespace(before_golem={8999: 20., 9000: 100., 23000: 80., 23001: 1000.},
                              factor=.8, lava=None)
        def total(cases, at, attacks):
            values = []
            gain = Golem.dispel_gain(obj)
            shadower_rolls(cases, at, attacks, lambda *a: values.append(a[-1] * gain(*a[:-1])))
            return sum(values)
        cases = [(8000, 8001, None, None)]
        # The 23000 hit overlaps one of the two possible natural expiries.
        self.assertAlmostEqual(total(cases, 9000, []), 140 * .2)
        self.assertAlmostEqual(total(cases, 6000, [9000]), 140 * .2 * .5 * .2)
        self.assertEqual(total([(8000, 8001, 8500, 0)], 9000, []), 0.)
        obj.lava = SimpleNamespace(buff=.1)
        self.assertAlmostEqual(total(cases, 9000, []), 140 * (1 - .8 * 1.1))

    def test_dispel_rolls(self):
        from engine.common.world_boss import shadower_rolls
        cases = [(8000, 8000, None, None)]
        self.assertEqual(shadower_rolls(cases, 9000, [10000]), [])
        hits = dict(shadower_rolls(cases, 6000, [8000, 9000, 12000, 23000]))
        self.assertAlmostEqual(hits[9000], .16)
        self.assertAlmostEqual(hits[12000], .2)
        self.assertNotIn(23000, hits)
        self.assertAlmostEqual(dict(shadower_rolls([(8000, 8000, 8000, 0)], 6000, [8000, 12000]))[12000], .16)

    def test_pirate_and_thief_clocks(self):
        b = self.kit("Buccaneer")
        self.assertEqual(b["octopunch_follow"]["lines"], 2)
        self.assertAlmostEqual(b["octopunch_follow"]["impacts"][0] - b["a2_b"]["impacts"][0], .2)
        c = self.kit("Corsair")
        self.assertAlmostEqual(c["a3_dot"]["impacts"][0] - c["a3"]["impacts"][0], .7)
        n = self.kit("Night Walker")
        self.assertAlmostEqual(n["a1_2"]["impacts"][0] - n["a1_1"]["impacts"][0], .4)

    def test_infinite_stage_does_not_cross_by_score(self):
        from engine.common.world_boss import half_hp_clock
        damage = lambda a, b: (b-a) * 1e18
        self.assertEqual(half_hp_clock(20, damage, 75000)(6, 30, 1e18), 75)
        self.assertLess(half_hp_clock(19, damage, 75000)(6, 30, 1e18), 1)

    def test_linked_source_buckets_follow_casts(self):
        from engine.classes import night_walker, dawn_warrior, blaze_wizard
        from engine.common.companion import run
        for job, skill, duration in ((night_walker, 133020, 19500), (dawn_warrior, 162020, 19500),
                                     (blaze_wizard, 151020, 18000)):
            with self.subTest(job=job.CLASS_ID):
                m = job.model(dict(job.defaults("World Boss"), level=200, timeline_hold=(),
                                   companion_choice="Bishop", companion_level=2, timeline_summon=8, _no_sweet_spot=True))
                host = m.comp_host
                buff = host["linked_buffs"][skill]
                self.assertGreater(buff.basic, 0)
                self.assertEqual(buff.skill_damage, 15 if skill == 151020 else 0)
                end = buff.starts[0] + duration
                self.assertTrue(buff.active(end - 1))
                self.assertFalse(buff.active(end))
                self.assertTrue(buff.active(buff.starts[1]))
                for at in (8, 25):
                    def own(h):
                        return run(h, "Bishop", 2, 0, pin=(at, 0))["own_boss_dps"]
                    avg = own(dict(host, linked_buffs={}))
                    self.assertGreater(avg, 0)
                    self.assertEqual(own(host) > avg, at == 8)

    def test_linked_attack_and_final_replace_different_baselines(self):
        from types import SimpleNamespace
        from engine.common.companion import LinkedBuff
        from engine.common.timeline import snapshot_multiplier
        clock = SimpleNamespace(actions=[{"id": 151020}], amp=None, active=lambda at: ())
        buffs = {151020: LinkedBuff((500,), 1000, .5, 0, 0, 24, 10)}
        def snap(t):
            return snapshot_multiplier(clock, t, lambda c, e: 1.24 + e / 100, 0, 0, buffs)
        self.assertAlmostEqual(snap(499), 1 / 1.05)
        self.assertAlmostEqual(snap(500), 1.24 * 1.1 / 1.05)
        self.assertAlmostEqual(snap(1500), 1 / 1.05)

    def test_attack_transfer_once_across_the_roster(self):
        from importlib import import_module
        from engine import CLASSES
        from engine.common.companion import COMPANIONS_ORDER, run
        for job in CLASSES:
            cls = import_module("engine.classes." + job)
            model = cls.model(dict(cls.defaults("World Boss"), level=100, timeline_hold=(),
                                   companion_choice="Bishop", companion_level=2, timeline_summon=8, _no_sweet_spot=True))
            host = model.comp_host
            self.assertEqual(host["leader_level"], 100)
            # Change only graph 12's level input, keeping every stat and cast fixed.
            for name in COMPANIONS_ORDER:
                with self.subTest(job=job, companion=name):
                    def own(level):
                        return run(dict(host, leader_level=level), name, 2, 0, pin=(8, 0))["own_boss_dps"]
                    full = own(100)
                    self.assertGreater(full, 0)
                    self.assertAlmostEqual(own(50) / full, .5)

    def test_linked_crit_windows(self):
        from dataclasses import replace
        from importlib import import_module
        from engine.common.companion import run
        from engine.common.damage import crit_probability
        # Nimble Feet gives 15% speed here. Both elementals queue for ceil(300/1.15) ms.
        for job, skill, delay in (("dawn_warrior", 161020, 261), ("blaze_wizard", 151020, 261),
                                  ("bowmaster", 74030, 700), ("marksman", 84030, 700),
                                  ("wind_archer", 144030, 700), ("night_lord", 91030, 100),
                                  ("shadower", 101030, 100)):
            with self.subTest(job=job):
                cls = import_module("engine.classes." + job)
                m = cls.model(dict(cls.defaults("World Boss"), level=200, timeline_hold=(),
                                   companion_choice="Bishop", companion_level=2, timeline_summon=8,
                                   crit_rate=95, crit_damage=120, _no_sweet_spot=True))
                h = m.comp_host
                buffs = h["linked_buffs"]
                b = buffs[skill]
                first = next(c.events[0] for c in h["timeline"].casts if c.skill == skill)
                self.assertEqual(b.starts[0], first + delay)
                self.assertGreater(b.crit_rate + b.crit_damage, 0)
                baseline = {**buffs, skill: replace(b, crit_rate=0., crit_damage=0.)}
                # Mastered Hurricane can push Sharp Eyes past the 8 s summon.
                # Check the original summon, a guaranteed active point and expiry.
                for at in (8, max(8, b.starts[0] / 1000), (b.starts[0] + b.duration) / 1000):
                    delta = int(b.starts[0] <= round(at * 1000) < b.starts[0] + b.duration) - b.uptime
                    def own(rows):
                        return run(dict(h, linked_buffs=rows, sharp_power=lambda _: 0., concentration=lambda _: 0.), "Bishop", 2, 0, pin=(at, 0))["own_boss_dps"]
                    other = sum(x.crit_damage * (x.active(round(at * 1000)) - x.uptime)
                                for k, x in buffs.items() if k != skill)
                    def expected(d):
                        return 1 + crit_probability(h["cr_total"] + d * b.crit_rate) * (h["cd_total"] + other + d * b.crit_damage) / 100
                    self.assertAlmostEqual(own(buffs) / own(baseline), expected(delta) / expected(0))

    def test_sharp_eyes_pre_flat_power(self):
        from engine.common.companion import LinkedBuff
        from engine.common.linked_passives import sharp_eyes
        h = dict(cd_total=220, linked_buffs={74030: LinkedBuff((1700, 21700), 17900, .5, 0, 0, 0, 0, 0, 40)})
        sharp_eyes(h, 74030)
        self.assertEqual([h["sharp_power"](t) for t in (1599, 1600, 1700, 19600, 21600)], [0, 40, 40, 0, 40])

    def test_enrage_timer(self):
        from engine.classes import hero
        for level in (114, 115):
            m = hero.model(dict(hero.defaults("World Boss"), level=level, companion_choice="Bishop",
                               companion_level=2, timeline_summon=8, timeline_hold=(),
                               buff_duration_increase_pct=0, _no_sweet_spot=True))
            b = m.comp_host.get("linked_buffs", {}).get(14050)
            if level < 115:
                self.assertIsNone(b)
            else:
                self.assertGreater(min(b.final, b.crit_damage), 0)
                self.assertEqual([b.active(t) for t in (299, 300, 7299, 7300, 12299, 12300)],
                                 [False, True, True, False, False, True])

    def test_lord_of_darkness_refresh(self):
        from engine.common.linked_passives import proc_window
        p = proc_window([0, 1000, 3000, 4000], .3, 3000, 8000)
        self.assertAlmostEqual(p(0), .3)
        self.assertAlmostEqual(p(1000), .51)
        self.assertAlmostEqual(p(4000), 1 - .7 ** 4)
        self.assertAlmostEqual(p(8000), 1 - .7 ** 4 - .3 * .7 ** 2)
        self.assertAlmostEqual(p(9000), p(8000) - .7 * .3 * .7)
        self.assertAlmostEqual(p(12000), 0)

    def test_concentration_counts_active_casts(self):
        from types import SimpleNamespace
        from engine.common.linked_passives import concentration
        casts = [SimpleNamespace(start=i * 100, basic=i == 1) for i in range(13)]
        h = dict(timeline=SimpleNamespace(casts=casts))
        concentration(h, dict(stacks=10, duration=6), 3, 12)
        self.assertEqual([h["concentration"](t) for t in (0, 100, 200, 1200, 7199, 7200)],
                         [-9, -9, -6, 18, 18, -12])

    def test_smokescreen_field_and_self_expire_separately(self):
        from engine.classes import shadower
        for level in (112, 113):
            m = shadower.model(dict(shadower.defaults("World Boss"), level=level, companion_choice="Bishop",
                                   companion_level=2, timeline_summon=8, timeline_hold=(),
                                   buff_duration_increase_pct=50, _no_sweet_spot=True))
            buffs = m.comp_host["linked_buffs"]
            first = next(c.events[0] for c in m.content.timeline.casts if c.skill == 104040) + 1600
            self.assertFalse(buffs[104040].active(first - 1))
            self.assertTrue(buffs[104040].active(first + 20000))
            self.assertEqual(104042 in buffs, level == 113)
            if level == 113:
                self.assertEqual(buffs[104042].crit_damage, 40)
                self.assertTrue(buffs[104042].active(first))
                self.assertFalse(buffs[104042].active(first + 20000))

    def test_linked_pierce_replaces_average_once(self):
        from engine.common.companion import LinkedBuff
        from engine.common.linked_passives import elemental_penetration
        from engine.common.damage import defense_reduction
        h = dict(timeline=True, defense=10000, def_pen=30,
                 linked_buffs={1: LinkedBuff((500,), 1000, 0., 0., 0., 0., 0.)})
        elemental_penetration(h, 1, 20, 25, 10)
        ratio = h["linked_defense"]
        base = defense_reduction(10000, 30)
        self.assertAlmostEqual(ratio(500, "n", 0, 0), defense_reduction(10000, 40) / base)
        self.assertAlmostEqual(ratio(500, "b", 50, 20), defense_reduction(8000, 73) / base)
        self.assertAlmostEqual(ratio(1500, "n", 0, 0), defense_reduction(10000, 20) / base)

    def test_combo_cap_refresh_and_expiry(self):
        from engine.common.linked_passives import combo_distribution
        def dist(t):
            return combo_distribution([0, 5000, 8000], t, 10000, 2, .5)
        self.assertEqual(dist(0), [.5, .5, 0])
        self.assertEqual(dist(8000), [.125, .375, .5])
        self.assertEqual(dist(10000), [.25, .25, .5])
        self.assertEqual(dist(18000), [1., 0., 0.])

    def test_linked_attack(self):
        graph = (600, 640, 680, 720, 750, 780, 810, 840, 870, 900)
        for level, ratio in enumerate(graph, 1):
            for leader in (1, 50, 99, 100, 200):
                self.assertEqual(linked_attack(leader, level), (ratio * min(leader, 100) // 100) / 1000)
        self.assertEqual(linked_attack(50, 1), .3)
        self.assertEqual(linked_attack(99, 2), .633)
        self.assertEqual(linked_attack(100, 10), .9)
        self.assertEqual(linked_attack(200, 10), .9)


if __name__ == "__main__":
    unittest.main()
