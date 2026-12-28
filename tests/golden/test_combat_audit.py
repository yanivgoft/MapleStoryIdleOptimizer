"""Boundary cases from the combat audit, independent of generated snapshots."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.common.fight import Fight, eff_cooldown


class CombatAudit(unittest.TestCase):
    def test_uniform_counter_lock(self):
        from math import exp
        from engine.common.passive import counter_rate
        m = SimpleNamespace(content=SimpleNamespace(timeline=None), incoming_hit_rate=1, fight_duration=10)
        self.assertAlmostEqual(counter_rate(m, .2, 12), (1 - exp(-2)) / 10)
        m.fight_duration = 0
        self.assertAlmostEqual(counter_rate(m, .2, 12), .2 / 3.4)
        m.fight_duration = 30
        m.incoming_hit_rate = 100
        self.assertAlmostEqual(counter_rate(m, .2, 12), 3 / 30)

    def test_scheduled_bursts_survive_empty_strip(self):
        from engine.classes import night_lord, paladin
        for mod, key, skill in ((night_lord, "TRIPLE_THROW", 93020), (paladin, "CLOSE_COMBAT", 22020)):
            model = mod.model(dict(mod.defaults("World Boss"), level=150, timeline_mode="Timeline",
                                   timeline_hold=(), _no_sweet_spot=True))
            count = model.event_info["casts"][skill]
            self.assertGreater(count, 0)
            self.assertEqual(len(model.impact_samples[key][0]), count)
            self.assertGreater(model.event_rows[key][0], 0)

    def test_angel_ray_mastery_follows_each_boss_release(self):
        from engine.classes import bishop
        key = "ANGEL_RAY_BOSS_PROC"
        def build(content, level):
            return bishop.model(dict(bishop.defaults(content), level=level, timeline_mode="Timeline",
                                     timeline_hold=(), _no_sweet_spot=True))
        self.assertEqual(build("World Boss", 121).skill_dps[key], 0)
        boss = build("World Boss", 122)
        self.assertEqual(boss.skills[key]["hits"], 3)
        primary = boss.impact_samples["ANGEL_RAY"][0]
        self.assertGreaterEqual(len(primary), 3)
        self.assertEqual([t for t, _ in boss.impact_samples[key][0]],
                         [t + 200 for t, _ in primary if t + 200 < boss.event_info["end_ms"]])
        self.assertEqual(build("PvP", 122).event_rows[key][0], 0)

    def test_basic_release_to_impact(self):
        from engine.classes import ice_lightning_mage, shadower
        for job, level, skill, key, delay in (
                (ice_lightning_mage, 85, 43010, "CHAIN_LIGHTNING", 300),
                (shadower, 150, 104010, "CRUEL_STAB", 200)):
            model = job.model(dict(job.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                   timeline_hold=(), _no_sweet_spot=True))
            released = [at for c in model.content.timeline.casts if c.skill == skill for at in c.events]
            self.assertTrue(released)
            from engine.common.impact import impact_time
            self.assertEqual(impact_time("basic", skill, released[0]), released[0] + delay)
            self.assertEqual([at for at, _ in model.impact_samples[key][0]],
                             [at + delay for at in released if at + delay < model.event_info["end_ms"]])

    def test_impaling_rays_needs_stun_immunity_and_time(self):
        from engine.classes import dawn_warrior as dw
        from engine.common.impact import landed_time
        key = "IMPALING_RAYS_PIERCE"
        def build(mode):
            return dw.model(dict(dw.defaults(mode), level=150, timeline_mode="Timeline",
                                 timeline_hold=(), _no_sweet_spot=True))
        boss = build("World Boss")
        self.assertGreater(boss.weaken_boss, 0)
        self.assertEqual([t for t, _ in boss.impact_samples[key][0]],
                         [t + 5000 for t, _ in boss.impact_samples["IMPALING_RAYS"][0]
                          if t + 5000 < boss.event_info["end_ms"]])
        for mode in ("PvP", "Breakthrough"):
            model = build(mode)
            self.assertEqual(model.weaken_boss, 0)
            self.assertEqual(model.skill_dps[key], 0)
        self.assertIsNone(landed_time(key, 164040, 999, 1000, 7000))
        self.assertIsNone(landed_time(key, 164040, 1000, 1000, 6000))

    def test_mage_projectile_masteries(self):
        from engine.classes import ice_lightning_mage as mage
        for level in (103, 104, 125, 126, 129, 130, 138):
            m = mage.model(dict(mage.defaults("World Boss"), level=level, timeline_hold=()))
            self.assertEqual(m.normal_targets["THUNDER_SPHERE"], 8)
            self.assertEqual(m.normal_targets["ELQUINES"], 6 if level >= 138 else 3)
            self.assertEqual(m.skills["THUNDER_SPHERE"]["icd"], 1.4 if level >= 104 else 2)
            self.assertEqual(m.skills["FROZEN_ORB"]["icd"], .3 if level >= 126 else .5)
            self.assertEqual(m.skills["ELQUINES"]["icd"], 2.4 if level >= 130 else 4)

    def test_ice_projectiles_tick_after_cast(self):
        from engine.classes import ice_lightning_mage as mage
        model = mage.model(dict(mage.defaults("World Boss"), level=150, timeline_mode="Timeline",
                                timeline_hold=(), _no_sweet_spot=True))
        for key, sid, interval, delay in (("THUNDER_SPHERE", 43030, 1400, 100),
                                          ("FREEZING_BREATH", 44020, 500, 0),
                                          ("FROZEN_ORB", 44040, 300, 0),
                                          ("ELQUINES", 44060, 2400, 1000)):
            release = next(c.events[0] for c in model.content.timeline.casts if c.skill == sid)
            times = [t for t, _ in model.impact_samples[key][0]]
            self.assertEqual(times[:2], [release + i*interval + delay for i in (1, 2)], key)
            self.assertLess(times[-1], model.event_info["end_ms"])

    def test_blizzard_final_attack_uses_contacts_not_field_creation(self):
        from engine.classes import ice_lightning_mage as mage
        m = mage.model(dict(mage.defaults("World Boss"), level=150, timeline_mode="Timeline",
                            timeline_hold=(), _no_sweet_spot=True))
        proc = {t for t, _ in m.impact_samples["BLIZZARD_FINAL_ATTACK"][0]}
        for key in ("THUNDER_SPHERE", "FREEZING_BREATH", "FROZEN_ORB", "ELQUINES"):
            self.assertIn(m.impact_samples[key][0][0][0] + 800, proc, key)

    def test_assassinate_chain_clock_and_blood(self):
        from engine.classes import shadower
        from engine.common.timeline import rotate
        for level in (107, 108, 134):
            m = shadower.model(dict(shadower.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                    timeline_hold=(), _no_sweet_spot=True))
            casts = [c for c in m.content.timeline.casts if c.skill == 104020]
            self.assertEqual([len(c.events) for c in casts[:3]], [1, 2, 1])
            primary, follow = casts[1].events
            w = m.release_weights["ASSASSINATE"]
            ratio = w[follow] / w[primary]
            if level == 107:
                self.assertAlmostEqual(ratio, 30000/28000)
            else:
                self.assertGreater(ratio, 30000/28000)
                self.assertLessEqual(ratio, 60000/28000)
            action = next(a for a in m.content.timeline.actions if a["id"] == 104020)
            short = rotate([dict(action, cd=13000)], 14100, 0)
            self.assertEqual(short[1].events, (13400,))
            full = rotate([dict(action, cd=13000)], 15000, 0)
            self.assertEqual(full[1].events, (13400, 14100))
            self.assertEqual(full[1].release, 14400)
            self.assertEqual(full[1].cost, full[0].cost)

    def test_assassinate_mastery_and_finisher_line_count(self):
        from engine.classes import shadower
        for level in (107, 108, 133, 134):
            m = shadower.model(dict(shadower.defaults("World Boss"), level=level,
                                    timeline_mode="Average", timeline_hold=(), _no_sweet_spot=True))
            primary = m.coeff_pct(14000, 12, True, 4)
            finisher = m.coeff_pct(30000, 12, True, 4)
            expected = (2 * primary + .5 * finisher * (2 if level >= 108 else 1))
            self.assertAlmostEqual(2 * m.skills["ASSASSINATE"]["pct"], expected * (1.5 if level >= 134 else 1))

    def test_snipe_marks_and_delayed_damage(self):
        from engine.classes import marksman
        m = marksman.model(dict(marksman.defaults("World Boss"), level=150, timeline_mode="Timeline",
                                timeline_hold=(), _no_sweet_spot=True, _probe=True))
        hits = m.impact_samples["SNIPE"][0]
        self.assertGreaterEqual(len(hits), 6)
        for i in (0, 3):
            first, second, extra = hits[i:i+3]
            self.assertGreater(second[0] - first[0], 600)
            self.assertEqual(extra[0], second[0] + 600)
            for (at, value), share in zip((first, second, extra), (4/7, 4/7, 6/7)):
                self.assertAlmostEqual(value / m.probe["weight"](at, "SNIPE"), share)

    def test_snipe_target_identity_and_cutoffs(self):
        from engine.classes.marksman import snipe_followup
        motion = SimpleNamespace(tracks_pack=lambda at: True, closest=lambda at: at % 2,
                                 live=lambda target, at: at < 6000)
        marks = set()
        for at in (0, 1001):
            self.assertIsNone(snipe_followup(marks, motion, at, at, 0, 9000))
        self.assertEqual(snipe_followup(marks, motion, 2000, 2000, 0, 9000), 2600)
        self.assertEqual(marks, {1})
        self.assertIsNone(snipe_followup(marks, motion, 5501, 5501, 0, 9000))
        marks = set()
        for at in (0, 1500, 2000, 3400):
            self.assertIsNone(snipe_followup(marks, None, at, at, 2000, 4000))

    def test_snipe_followup_mastery(self):
        from engine.classes import marksman
        for level in (107, 108, 133, 134, 150):
            m = marksman.model(dict(marksman.defaults("World Boss"), level=level,
                                    timeline_hold=(), _no_sweet_spot=True))
            skill = m.skills["SNIPE"]
            self.assertEqual(skill["mastery"], 50 if level >= 108 else 0)
            extra = m.coeff_pct(57000, 12, True, 4) * 1.5 if level >= 134 else 0
            self.assertAlmostEqual(skill["fold"], extra)

    def test_ifrit_rolls_meteor_on_contact_with_shared_cooldown(self):
        from engine.common.passive import meteor
        from engine.data import fp_mage
        m = SimpleNamespace(DATA=fp_mage, q_roll=lambda chance, key, branch: chance,
                            meteor_proc_rate=dict(boss=1, normal=1))
        actions = {"IFRIT": dict(id=54060), "BASIC_ATTACK": dict(id=54010)}
        arrivals = {}
        meteor(m, actions, {54060: [0], 54010: [5000]}, 0, 11000, 11000, lambda at: 1.,
               ticks={"IFRIT": [5000, 9000], "POISON_MIST_DOT": [3000]}, arrivals=arrivals)
        self.assertEqual([t for t, _ in arrivals["boss"]], [6000, 6000, 10000])
        self.assertAlmostEqual(sum(p for _, p in arrivals["boss"]), .51 + .30)

    def test_meteor_proc_mastery(self):
        from engine.classes import fp_mage
        for level, bonus in ((133, 0), (134, 50)):
            m = fp_mage.model(dict(fp_mage.defaults("World Boss"), level=level,
                                   timeline_hold=(), _no_sweet_spot=True))
            pct = m.coeff_pct(9500, 21, True, 4)
            hit = m.hit_damage(pct, False, m.maple_mult("METEOR_PROC"), dict(mastery=bonus))
            self.assertGreater(m.meteor_proc_rate["boss"], 0)
            self.assertAlmostEqual(m.ledger.pairs["METEOR_PROC"][0] /
                                   (hit * m.meteor_proc_rate["boss"] * m.ledger.pairs["METEOR_PROC"][3]), 1)

    def test_nautilus_final_attack_has_its_own_mastery(self):
        from unittest.mock import patch
        from engine.classes import buccaneer, corsair
        key = "NAUTILUS_FINAL_ATTACK"
        for job, skill in ((buccaneer, buccaneer.D.NAUTILUS_FINAL_ATTACK),
                           (corsair, corsair.D.NAUTILUS_FA)):
            for level, ratio in ((125, 1), (126, 1.5)):
                inputs = dict(job.defaults("World Boss"), level=level, timeline_hold=(), _no_sweet_spot=True)
                actual = job.model(inputs).skill_dps[key]
                with patch.dict(skill, mastery={}):
                    baseline = job.model(inputs).skill_dps[key]
                self.assertGreater(baseline, 0)
                self.assertAlmostEqual(actual / baseline, ratio)

    def test_all_aboard_queue_distance_and_cutoff(self):
        from engine.common.persistent import persistent_hits
        from engine.data import corsair
        key = "ALL_ABOARD"
        motion = SimpleNamespace(distance=lambda at: {2800: 2019, 4800: 0}[at])
        m = SimpleNamespace(DATA=corsair, periodic_counts={key: 2},
                            content=SimpleNamespace(timeline=SimpleNamespace(motion=motion)),
                            skills={key: dict(icd=2, window=4)})
        def hits(split, end):
            return persistent_hits(m, {key: dict(id=122030)}, {122030: [0]}, split, end).get(key, [])
        self.assertEqual(hits(0, 5401), [3500, 5400])
        self.assertEqual(hits(0, 3500), [])
        self.assertEqual(hits(3450, 5401), [5400])

    def test_corsair_crew_and_siege_contacts(self):
        from engine.classes import corsair
        for level in (68, 69, 93, 94, 103, 104, 150):
            m = corsair.model(dict(corsair.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                   buff_duration_increase_pct=25, timeline_hold=(), _no_sweet_spot=True))
            def starts(sid):
                return [c.events[0] for c in m.content.timeline.casts if c.skill == sid and c.events]
            crew = starts(122030)[0]
            self.assertEqual(m.skills["SCURVY_SUMMONS"]["window"], 25 if level >= 104 else 20)
            self.assertEqual(m.impact_samples["SCURVY_SUMMONS"][0][0][0],
                             crew + 700 + (1050 if level >= 94 else 1500) + 500)
            if level >= 69:
                fire = crew + 800 + (1400 if level >= 94 else 2000)
                motion = m.content.timeline.motion
                extra = int(motion.distance(fire) / 20) if motion else 0
                self.assertEqual(m.impact_samples["ALL_ABOARD"][0][0][0], fire + 600 + extra)
            else:
                self.assertNotIn("ALL_ABOARD", m.periodic_counts)
            turrets = starts(123030)
            hits = [t for t, _ in m.impact_samples["SIEGE_BOMBER"][0]]
            self.assertEqual(hits[0], turrets[0] + 2700)
            self.assertIn(turrets[1] + 2700, hits)
            self.assertIn(turrets[0] + 1200 + 10 * 1500, hits)
            if level == 150:
                proc = [t for t, _ in m.impact_samples["NAUTILUS_FINAL_ATTACK"][0]]
                self.assertIn(hits[0] + 500, proc)

    def test_cosmic_shower_delayed_ticks_reset_on_boss_and_recast(self):
        from engine.classes.dawn_warrior import shower_samples
        clock = SimpleNamespace(casts=[SimpleNamespace(skill=163020, events=(0, 1400))])
        row = dict(icd=.2, window=15, decay_b=1, decay_n=1)
        _, (boss, normal) = shower_samples(clock, 600, 2000, row, 1, 2)["COSMIC_SHOWER"]
        self.assertEqual(normal, [(200, 1), (400, .9)])
        self.assertEqual([at for at, _ in boss], [600, 800, 1000, 1200, 1600, 1800])
        for (_, weight), expected in zip(boss, (1, .8, .6, .4, 1, .8)):
            self.assertAlmostEqual(weight, expected)

    def test_cosmic_shower_mastery_interval(self):
        from engine.classes import dawn_warrior as dw
        for level, step in ((103, 300), (104, 200)):
            m = dw.model(dict(dw.defaults("World Boss"), level=level, timeline_mode="Timeline",
                              timeline_hold=(), _no_sweet_spot=True))
            release = next(c.events[0] for c in m.content.timeline.casts if c.skill == 163020)
            hits = [t for t, _ in m.impact_samples["COSMIC_SHOWER"][0] if t <= release + 15000]
            self.assertEqual(hits, list(range(release + step, release + 15001, step)))

    def test_broadside_ship_and_turret_arrivals(self):
        from engine.classes import corsair
        for level in (117, 118, 137, 138):
            m = corsair.model(dict(corsair.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                   skill_cooldown_decrease=0, timeline_hold=(), _no_sweet_spot=True))
            first = next(c.events[0] for c in m.content.timeline.casts if c.skill == 124050)
            self.assertEqual(m.impact_samples["BROADSIDE_BURST"][0][0][0], first + 4300)
            hits = [at for at, _ in m.impact_samples["BROADSIDE_SUSTAINED"][0]]
            self.assertEqual(hits[0], first + (6200 if level < 118 else 6800))
            if level >= 138:
                self.assertIn(first + 14800, hits)
            procs = [at for at, _ in m.impact_samples["NAUTILUS_FINAL_ATTACK"][0]]
            self.assertIn(first + 4800, procs)
            self.assertIn(hits[0] + 500, procs)

    def test_quickdraw_weights_every_third_easton(self):
        from engine.classes import corsair
        for level in (124, 125):
            m = corsair.model(dict(corsair.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                   timeline_hold=(), _no_sweet_spot=True, _probe=True))
            key = "EIGHT_LEGS_EASTON"
            samples = m.impact_samples[key][0]
            self.assertGreater(len(samples), 6)
            for n, (at, value) in enumerate(samples, 1):
                expected = (2 if n % 3 == 0 else 1) / (4 / 3) if level >= 125 else 1
                self.assertAlmostEqual(value / m.probe["weight"](at, key), expected)

    def test_quickdraw_fallback_and_clipping(self):
        from engine.common.timeline import apply_cooldown_draw
        ready = {1: 6000, 2: 1400}
        apply_cooldown_draw(ready, 1000, (1, 2), 1500)
        self.assertEqual(ready, {1: 5250, 2: 1200})
        apply_cooldown_draw(ready, 1200, (1, 2), 1500)
        self.assertEqual(ready, {1: 3750, 2: 1200})
        apply_cooldown_draw(ready, 3000, (1, 2), 1500)
        self.assertEqual(ready, {1: 3000, 2: 1200})
        apply_cooldown_draw(ready, 4000, (1, 2), 1500)
        self.assertEqual(ready, {1: 3000, 2: 1200})

    def test_quickdraw_every_third_basic(self):
        from engine.classes import corsair
        from engine.common.timeline import rotate
        for level, expected in ((124, 18000), (125, 13000)):
            m = corsair.model(dict(corsair.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                   skill_cooldown_decrease=0, timeline_hold=(), _no_sweet_spot=True))
            actions = [a for a in m.content.timeline.actions if a["id"] in (124020, 124010)]
            casts = rotate(actions, 20000, 0)
            starts = [c.start for c in casts if c.skill == 124020]
            self.assertEqual(starts[1], expected)

    def test_first_broadside_cooldown(self):
        from engine.classes import corsair
        for level in (137, 138, 150):
            m = corsair.model(dict(corsair.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                   skill_cooldown_decrease=0, timeline_hold=(), _no_sweet_spot=True))
            starts = [c.start for c in m.content.timeline.casts if c.skill == 124050]
            self.assertGreaterEqual(len(starts), 3)
            gap = starts[1] - starts[0]
            if level >= 138:
                self.assertTrue(5000 <= gap < 20000)
            else:
                self.assertGreaterEqual(gap, 20000)
            self.assertTrue(all(y - x >= 20000 for x, y in zip(starts[1:], starts[2:])))

    def test_first_siege_bomber_cooldown(self):
        from engine.classes import corsair
        for level in (67, 68, 150):
            m = corsair.model(dict(corsair.defaults("World Boss"), level=level, timeline_mode="Timeline",
                                   skill_cooldown_decrease=0, timeline_hold=(), _no_sweet_spot=True))
            starts = [c.start for c in m.content.timeline.casts if c.skill == 123030]
            self.assertGreaterEqual(len(starts), 3)
            gap = starts[1] - starts[0]
            if level >= 68:
                self.assertTrue(7000 <= gap < 22000)
            else:
                self.assertGreaterEqual(gap, 22000)
            self.assertTrue(all(y - x >= 22000 for x, y in zip(starts[1:], starts[2:])))

    def test_blizzard_waves_and_lines(self):
        from engine.classes import ice_lightning_mage as mage
        from engine.data import ice_lightning_mage as data
        for level in (105, 133, 134, 150):
            model = mage.model(dict(mage.defaults("World Boss"), level=level,
                                    timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
            row = model.skills["BLIZZARD"]
            self.assertEqual((row["base"], row["fidx"], row["hits"]), (6000, 12, 9))
            self.assertEqual(data.BLIZZARD_PROC_TRIGGERS["BLIZZARD"], 3)
            releases = [t for c in model.content.timeline.casts if c.skill == 44030 for t in c.events]
            self.assertGreaterEqual(len(releases), 3)
            self.assertEqual([at for at, _ in model.impact_samples["BLIZZARD"][0]],
                             [t + 1000 for t in releases if t + 1000 < model.event_info["end_ms"]])

    def test_proc_intervals_in_actual_models(self):
        from engine.classes import buccaneer, dark_knight
        for seconds in (0, 3, 5):
            profile = dict(level=200, content_type="Chapter Boss", chapter_stage="28",
                           skill_cooldown_decrease=seconds)
            dk = dark_knight.model({**dark_knight.defaults(), **profile})
            key = "REVENGE_OF_THE_EVIL_EYE"
            hit = dk.skill_hit(key, dk.skills[key]) * dk.branch_multipliers(0, 0, 1)[0] * dk.timing_factors(key)[0]
            # 14 eligible procs in 70 seconds, two hits each.
            self.assertAlmostEqual(dk.skill_dps[key] * dk.fight_duration / hit, 28)
            bu = buccaneer.model({**buccaneer.defaults(), **profile})
            self.assertAlmostEqual(bu.serpent_T - 0.5 / bu.hook_bomber_per_second_avg, 3)

    def test_mage_stack_fields_and_mist(self):
        from engine.common.damage import mage_stack_bonus
        from engine.classes import fp_mage
        for level, expected in [(65, 0), (66, 15), (97, 15), (98, 25), (124, 25), (125, 53.75)]:
            self.assertAlmostEqual(mage_stack_bonus(level, 5, 4.6), expected)
        for level, cooldown in [(89, 35), (90, 24.5)]:
            m = fp_mage.model(dict(fp_mage.defaults(), level=level))
            for key in ("POISON_MIST_BURST", "POISON_MIST_DOT", "MIST_ERUPTION"):
                self.assertEqual(m.skills[key]["cooldown"], cooldown)

    def test_warrior_triggers(self):
        from engine.classes import hero, paladin
        self.assertEqual(paladin.judgment_cycle(1, 10), (0, 0))
        self.assertEqual(paladin.judgment_cycle(1, 23), (2/23, 8/23))
        self.assertEqual(paladin.judgment_cycle(3, 0), (.3, 1))
        self.assertEqual(hero.model(dict(hero.defaults(), level=44)).flash_combo_share, 0)
        m = hero.model(hero.defaults())
        self.assertTrue(0 < m.flash_combo_share < 1)
        self.assertTrue(0 < paladin.model(paladin.defaults()).judgment_uptime <= 1)

    def test_skill_data(self):
        from engine.data import buccaneer, corsair, hero, paladin
        for skill in (paladin.DAMAGE_SKILLS["DIVINE_JUDGMENT"], buccaneer.SEA_SERPENT_BURST,
                      buccaneer.SERPENT_ASSAULT, buccaneer.DAMAGE_SKILLS["RAGING_SERPENT_ASSAULT"]):
            self.assertEqual(skill["fidx"], 21)
        self.assertEqual(corsair.DAMAGE_SKILLS["BROADSIDE_SUSTAINED"]["base"], (118, 33000, 19000))
        self.assertEqual(hero.ENHANCED_RB_COMBO_FD, dict(level=138, per_stack=20, free_stacks=5))

    def test_world_boss_stages(self):
        from engine.classes import hero
        for stage, defense, duration in [(1, 1500, 37), (2, 3000, 37), (3, 4500, 75),
                                         (9, 82500, 75), (10, 62100, 75), (20, 62100, 75)]:
            m = hero.model(dict(hero.defaults("World Boss"), world_boss_stage=stage))
            self.assertEqual((m.monster_defense, m.fight_duration), (defense, duration))

    def test_boss_down(self):
        from engine.common.content import ko_windows, down_multiplier
        from engine.classes import hero
        self.assertEqual(ko_windows(37)["World Boss"], [(24, 34)])
        self.assertEqual(ko_windows(25, 20.6)["Enhancement Dungeon"], [(20.6, 24.6)])
        self.assertAlmostEqual(down_multiplier("World Boss"), 1.955)
        self.assertAlmostEqual(down_multiplier("World Boss", 50, 30), 2.2)
        m = hero.model(dict(hero.defaults("World Boss"), first_down=10, status_effect_damage=0))
        self.assertAlmostEqual(m.e_engine["mult"][10], 1.955)
        self.assertEqual(m.e_engine["mult"][20], 1)

    def test_resistance_gap(self):
        from engine.common.content import boss_stun_factor
        from engine.common.companion import player_stun_vector
        for ignore, seconds in [(0, 2.115), (20, 2.97), (40, 4.5), (70, 4.5)]:
            self.assertAlmostEqual(4.5 * boss_stun_factor("Breakthrough", ignore), seconds)
        self.assertEqual(boss_stun_factor("World Boss", 100), 0)
        vec = player_stun_vector([dict(cd=30, p=1, dur=4.5)], "Breakthrough", 10, 20)
        self.assertAlmostEqual(sum(vec), 2.97)
        self.assertEqual(vec[0], 1)

    def test_buccaneer_companion_unlock(self):
        from engine.common.companion import ck
        rows = {r["id"]: r for r in ck.rows_with_keys() if r["comp"] == "Buccaneer"}
        self.assertEqual([rows[k]["unlock"] for k in ("a1_p", "a1_c", "a2")], [2, 2, 3])
        self.assertEqual(rows["p2"]["boost_src"], "-")
        self.assertEqual(rows["p4"]["boost_src"], "a1_c")

    def test_critical_chance_truncates_to_per_mille(self):
        from engine.common.damage import crit_probability
        self.assertEqual(crit_probability(50.05), .5)
        self.assertEqual(crit_probability(99.99), .999)
        self.assertEqual(crit_probability(120), 1)
        self.assertEqual(crit_probability(-3), 0)

    def test_icy_stacks_and_candle(self):
        from engine.classes import hero
        from engine import artifacts as art_mod
        # the Icy Soul Rock band always follows the simulated MP (owner, 2026-12-17: no manual band): Chapter Hunt averages the stacks of the 600 s steady state
        def model(mp):
            profile = dict(hero.defaults("Chapter Hunt"), total_mp=mp, typed_includes_artifacts=False,
                           artifacts=[dict(key="icy_soul_rock", star=0), dict(key="candle", star=0)])
            return hero.model(profile)
        rich = model(10 ** 7)
        self.assertEqual(rich.art_ctx.icy_stacks, 2)                                   # a huge pool never drops under 75 %
        self.assertEqual(rich.art_effects.rows["icy_soul_rock"], 40)
        poor = model(2000)
        self.assertTrue(0 <= poor.art_ctx.icy_stacks < 2)
        self.assertAlmostEqual(poor.art_effects.rows["icy_soul_rock"], 20 * poor.art_ctx.icy_stacks)
        self.assertIsNone(model(0).art_ctx.icy_stacks)                                 # unlimited MP (engine only): the averaged 1.5 estimate
        self.assertEqual(model(0).art_effects.rows["icy_soul_rock"], 30)
        wb = hero.model(dict(hero.defaults("World Boss"), typed_includes_artifacts=False, artifacts=[dict(key="candle", star=0)]))
        self.assertAlmostEqual(wb.art_effects.rows["candle_final_damage"], 8 * 40 / 75)

    def test_early_campaign_defense(self):
        from engine.common.content import Content
        for stage, rush, hunt in [("1-2", 1, 5), ("1-3", 1, 10), ("2-2", 40, 40),
                                  ("3-2", 220, 220), ("27-9", 4680, 4680), ("28-2", 4720, 4720)]:
            self.assertEqual(Content("Breakthrough", stage, 0, "Equal").monster_defense, rush)
            self.assertEqual(Content("Chapter Hunt", stage, 0, "Equal").monster_defense, hunt)

    def test_encounter_overrides(self):
        from engine.classes import hero
        # Breakthrough: the boss spawns at 19 s and walks in for 1 s (engine/data/encounters.py), the fight length is the chapter's (no input any more)
        m = hero.model(dict(hero.defaults("Breakthrough"), chapter_stage="39-2", rush_walk=16.8))      # a stale rush_walk is ignored
        self.assertEqual((m.content.boss_appear, m.fight_duration), (20, 36.5))
        for bonuses, duration in [(None, 42), ("Estimated", 42), ("0", 22), ("1", 26), ("5", 42)]:
            m = hero.model(dict(hero.defaults("EXP Dungeon"), exp_extensions=bonuses))
            self.assertEqual(m.fight_duration, duration)

    def test_stage_geometry(self):
        from engine.classes import hero, marksman
        from engine.data.stage_geometry import RUSHES
        self.assertEqual(len(RUSHES), 554)
        for stage, end in (("3-2", 33.249), ("38-2", 38.599), ("39-2", 36.5)):
            p = dict(hero.defaults("Breakthrough"), chapter_stage=stage)
            short = hero.model(p)
            long = marksman.model(dict(marksman.defaults("Breakthrough"), chapter_stage=stage))
            self.assertEqual(short.fight_duration, end)
            self.assertLess(long.content.boss_appear, short.content.boss_appear)
            self.assertEqual(long.content.boss_appear, 19)
        for mode in ("EXP Dungeon", "Equipment Dungeon", "Hero Dungeon", "Chapter Hunt"):
            p = hero.defaults(mode)
            self.assertTrue(1 <= hero.model(p).fight.max_enemies_hit < 999)
            self.assertIsNone(p["max_enemies_hit"])
            for cap in (3, 999):
                self.assertEqual(hero.model(dict(p, max_enemies_hit=cap)).fight.max_enemies_hit, cap)

    def test_direct_hit_trace(self):
        from engine.hit_trace import trace
        def result(**kwargs):
            return trace(1000, 1000, **kwargs)[-1]["damage"]
        self.assertAlmostEqual(result(avoidance=40), 597)
        self.assertEqual(result(avoidance=40, hit_roll=402, crit_mode="forced"), 0)
        self.assertEqual(result(avoidance=40, hit_roll=403, crit_mode="forced", crit_damage=50), 1500)
        self.assertEqual(result(crit_mode="blocked", crit_rate=100, crit_damage=50), 1000)
        self.assertEqual(result(target="arena", boss_power=80, normal_final=20, boss_final=30), 1000)
        self.assertAlmostEqual(result(weakness=15, defense_power=-70), 1955)
        self.assertAlmostEqual(result(damage_fields=[25, 23], final=[20, 10]), 2029.5)
        self.assertAlmostEqual(result(ignore_weakness=True, weakness=90, source_weakness=10,
                                      supporter=True, supporter_weakness=20), 1320)

    def test_chapter_39_blaze_window(self):
        from engine.classes import fp_mage
        profile = dict(fp_mage.defaults("Breakthrough"), level=200, chapter_stage="39-2",
                       companion_choice="Blaze Wizard", companion_level=4,
                       companion_summon_time_increase_pct=20, attack_speed=55.5,
                       skill_cooldown_decrease=0, resist_ignore=0)      # the observed 39-2 run: with the boss at 20 s the plain rotation loses half of the stun extension (2.82 s); the scored plan holds Poison Breath for the boss and restores 5.64 s
        result = fp_mage.compute(profile)["companion"]
        self.assertAlmostEqual(result["details"]["E"], 5.64)
        self.assertAlmostEqual(result["summon_time_s"], 6)
        self.assertAlmostEqual(result["window_s"], 36)

        # Observed 39-2 run. Opening Maelstrom is before spawn. Two Breaths
        # and one Maelstrom extend 36.5 to 40.025, admitting the 39.540 hit.
        profile.update(attack_speed=57.3, companion_summon_time_increase_pct=40)
        model = fp_mage.model(profile)
        events = model.comp_host["maelstrom_events"]
        self.assertEqual(events(4, 42, 6), (1.020, 17.460, 33.540))
        self.assertEqual(events(4, 42, 20), (1.063, 17.217, 33.626))
        result = fp_mage.compute(profile)["companion"]
        self.assertAlmostEqual(result["summon_time_s"], 6)
        self.assertAlmostEqual(result["details"]["E"], (2 * 1.5 + 2 * 4.5) * .47)
        self.assertAlmostEqual(result["window_s"], 36.14)
        self.assertAlmostEqual(model.stf_b, 5.64 / 16.5)      # boss phase = 36.5 - 20 (19 s spawn + 1 s walk-in)
        profile.update(companion_summon_time_increase_pct=0)
        self.assertAlmostEqual(fp_mage.compute(profile)["companion"]["details"]["E"], 3.525)

    def test_encounters(self):
        from engine.common.content import Content
        for chapter, duration in enumerate([30, 25, 40, 55, 70], 1):
            c = Content("Chapter Boss", str(chapter), 0, "Equal")
            self.assertEqual(c.fight_duration, duration)
            self.assertEqual(c.monster_defense, [1000, 1000, 1000, 2000, 2050][chapter - 1])
        for stage, duration in zip([1, 5, 6, 10, 11, 15, 16, 20, 21], [30, 30, 32, 32, 34, 34, 37, 37, 40]):
            self.assertEqual(Content("Equipment Dungeon", str(stage), 0, "Equal").fight_duration, duration)

    def test_low_defense_breakpoints(self):
        from engine.common.damage import effective_defense
        for defense in (1, 20, 180, 5000):
            actual = [effective_defense(defense, step / 10) for step in range(1000)]
            expected = [max(1, defense * (1000 - step) // 1000) for step in range(1000)]
            self.assertEqual(actual, expected)

    def test_content_boundaries(self):
        from engine.common.content import Content, boss_stun_factor, ko_windows
        ct = Content("Breakthrough", "39-2", 0, "Equal", resist_ignore=75)
        self.assertEqual(boss_stun_factor(ct.content_type, ct.resist_ignore), 1)
        for stage in (1, 2):
            duration = Content("World Boss", str(stage), 0, "Equal").fight_duration
            self.assertEqual(ko_windows(duration, 32)["World Boss"], [(32, 37)])
            self.assertEqual(ko_windows(duration, 37)["World Boss"], [])

    def test_flat_cdr(self):
        for cd, flat, expected in [(10, 2, 8), (9, 3, 6.5), (7, 1, 6.5),
                                   (5, 5, 4), (4, 3, 4), (3, 3, 3), (6, .003, 5.999)]:
            self.assertEqual(eff_cooldown(cd, "boss", 15, flat), expected)

    def test_ratio_first_and_lockout(self):
        fight = SimpleNamespace(cd_extra_pct=10, cdr=3, monster_type="boss", pvp_len=15)
        self.assertEqual(Fight.eff_cooldown(fight, 10), 6.5)
        self.assertEqual(Fight.eff_cooldown(fight, 5, exempt=True), 5)
        fight.monster_type = "pvp"
        self.assertEqual(Fight.eff_cooldown(fight, 10), 15)


if __name__ == "__main__":
    unittest.main()
