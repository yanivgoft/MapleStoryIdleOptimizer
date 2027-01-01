import sys
import unittest
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode

FACTOR_MODE = factor_mode.pin("extended")
from engine.common.movement import estimate, pauses, CENTERS, RUSH, RUSHES, REACH
from engine.common.timeline import PLAYERS


class TravelTests(unittest.TestCase):
    def test_shared_landings_keep_separate_rolls_and_miss_cooldown(self):
        from engine.common.passive import final_attack
        # The target of the first projectile dies. Its roll still blocks
        # the launch 100 ms later, with different odds on the two branches.
        motion = SimpleNamespace(tracks_pack=lambda _: True, closest=lambda t: t,
                                 live=lambda target, hit: target != 0)
        arrivals, weighted = {}, []
        final_attack({"source": {"id": 1}}, {1: [0, 100, 1100]}, 0, 2000, 2000,
                     lambda t: weighted.append(t) or 1, ["source"],
                     lambda _, branch: .5 if branch == "boss" else 1.,
                     {"boss": 1, "normal": 1}, 1000, "NAUTILUS_FINAL_ATTACK", 124031,
                     arrivals=arrivals, motion=motion)
        self.assertEqual(arrivals["boss"], [(600, .25), (1600, .5)])
        self.assertEqual(arrivals["normal"], [(600, 0.), (1600, 1.)])
        self.assertEqual(weighted, [600, 1600])

    def test_fire_listeners_share_meteor_tick_credit(self):
        from engine.common.persistent import fire_hits
        from engine.common.impact import tick_landed_time
        args = ({"METEOR_SHOWER_BURST": {"id": 54030}}, {54030: [100, 200]},
                {"IFRIT": [1050], "FLAME_HAZE_DOT": [900]}, 0, 1100)
        self.assertEqual(fire_hits(*args), [(1050, "IFRIT")])
        self.assertEqual(fire_hits(*args, direct_hit=tick_landed_time),
                         [(1000, "METEOR_SHOWER_BURST"), (1050, "IFRIT")])


    def test_octopunch_boss_reservation_order(self):
        from engine.common.peach import opportunities
        from engine.common.passive import final_attack
        from engine.common.finisher_score import _build
        from engine.classes import buccaneer
        for content, delay in (("Enhancement Dungeon", 100), ("World Boss", 200)):
            m = _build(buccaneer, dict(buccaneer.defaults(content), level=200, timeline_mode="Timeline",
                                      timeline_hold=(), _no_sweet_spot=True))
            pairs = [(at, hit) for key, at, hit in m.event_info["delayed_hits"] if key == "OCTOPUNCH"]
            self.assertTrue(pairs)
            self.assertEqual({hit - at for at, hit in pairs}, {delay})
            later = m.content.timeline.target_updates_later
            t = SimpleNamespace(tick_clock=True, target_updates_later=later,
                                casts=[SimpleNamespace(skill=114020, basic=False, events=[0])])
            self.assertEqual(list(opportunities(t, 0, 200)), [0, 100] if later else [0])
            # The passive takes 500 ms to land. Only the earlier second hit fits.
            _, _, counts = final_attack({"OCTOPUNCH": {"id": 114020}}, {114020: [0]},
                                        0, 700, 700, lambda _: 1, target_updates_later=later,
                                        **m.timed_passives["NAUTILUS_FINAL_ATTACK"])
            self.assertAlmostEqual(counts["boss"], .51 if later else .3)


    def test_item_opportunities_follow_direct_hit_clock(self):
        from engine.common.peach import opportunities
        clock = SimpleNamespace(casts=[SimpleNamespace(skill=114030, basic=False, events=[100]),
                                       SimpleNamespace(skill=104010, basic=True, events=[2000])])
        self.assertEqual(list(opportunities(clock, 0, 2300)), [2100, 2200])
        clock.tick_clock = True
        self.assertEqual(list(opportunities(clock, 0, 2300)), [2000, 2200])
        clock.target_updates_later = True
        self.assertEqual(list(opportunities(clock, 0, 2200)), [2000, 2100])


    def test_gungnir_keeps_original_target_through_queue(self):
        from engine.common.impact import landed_time, tick_landed_time
        from engine.common.movement import Motion, Target
        for sid in (34020, 34021):
            for resolve, at in ((landed_time, 600), (tick_landed_time, 500)):
                for removal in (at - 1, at, at + 1):
                    # A closer enemy enters after release. Only the first victim matters.
                    field = Motion(3800, 2000, 0, 0, slots=(
                        Target(0, 0, 2000, removed=removal), Target(1, 200, 1000)))
                    self.assertEqual(field.closest(at).slot, 1)
                    self.assertEqual(resolve("GUNGNIRS_DESCENT", sid, 0, 2000, 3000, field),
                                     at if removal > at else None)


    def test_starting_stones_follow_serpent_scale_level(self):
        from engine.classes import buccaneer
        for extra in (0, 20):
            model = buccaneer._Model(dict(buccaneer.defaults("World Boss"), level=150,
                timeline_mode="Timeline", timeline_hold=(), skill_lvl_3rd=extra))
            self.assertAlmostEqual(model.timed_factor(0) * (100 + model.serpent_scale_avg),
                                   100 + 5 * model.coeff_pct(20, 21, True, 3))

    def test_mode_uses_one_class_factor_even_with_buff_duration(self):
        from engine.classes import buccaneer
        for level, duration in ((93, 10000), (94, 15000)):
            model = buccaneer._Model(dict(buccaneer.defaults("World Boss"), level=level,
                timeline_mode="Timeline", timeline_hold=(), buff_duration_increase_pct=60))
            clock = model.content.timeline
            first = next(c.events[0] for c in clock.casts if c.skill == 113030)
            self.assertNotIn(("FinalDamage", 113030), clock.effects)
            self.assertGreater(model.timed_factor(first + duration - 1), model.timed_factor(first + duration))

    def test_pinpoint_weakness_waits_for_arrow_two(self):
        from engine.classes import wind_archer
        for content in ("World Boss", "Equipment Dungeon"):
            model = wind_archer._Model(dict(wind_archer.defaults(content), level=150,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
            t = model.content.timeline
            event = next(c.events[0] for c in t.casts if c.skill == 143020)
            expected = event + 600 + int(t.motion.distance(event) * 70 / 1000)
            self.assertEqual(t.effects["Weakness", 143020][0], (expected, expected+12000, 10))

    def test_swift_fire_refreshes_each_contact_and_clears_on_split(self):
        from engine.classes import corsair
        from engine.common.event_damage import stacked_weakness
        self.assertEqual(stacked_weakness([100, 900], 0, 8000, 3, 3),
                         [(100, 900, 3), (900, 8900, 6)])
        self.assertEqual(stacked_weakness([100, 500, 900], 800, 8000, 3, 3),
                         [(100, 500, 3), (500, 800, 6), (900, 8900, 3)])
        model = corsair._Model(dict(corsair.defaults("World Boss"), level=150,
            timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
        t = model.content.timeline
        cast = next(c for c in t.casts if c.skill == 122020)
        hits = [e + int(t.motion.distance(e) * 80 / 1000) for e in cast.events]
        self.assertEqual(t.effects["Weakness", 122020][:3],
                         [(hits[0], hits[1], 3), (hits[1], hits[2], 6), (hits[2], hits[2]+8000, 9)])

    def test_parent_damage_precedes_weakness(self):
        from engine.classes import corsair
        from engine.common.event_damage import before_weakness
        m = corsair._Model(dict(corsair.defaults("World Boss"), level=150, timeline_mode="Timeline",
                                timeline_hold=(), _probe=True, _no_sweet_spot=True))
        t = m.content.timeline
        self.assertNotEqual(m.probe["weight_groups"]["SWIFT_FIRE"], m.probe["weight_groups"]["RAPID_FIRE"])
        for at, _, pct in t.effects["Weakness", 122020][:3]:
            prior = sum(v for stat, v in before_weakness(t, at, 122020, 0) if stat == "Weakness")
            self.assertEqual(prior, pct - 3)
            weight = m.probe["weight"]
            self.assertAlmostEqual(weight(at, "SWIFT_FIRE") / weight(at, "RAPID_FIRE"),
                                   (100 + prior) / (100 + pct))

    def test_boss_does_not_inherit_pack_weakness(self):
        from engine.classes import dawn_warrior, hero, corsair
        for module in (dawn_warrior, hero, corsair):
            model = module._Model(dict(module.defaults("Breakthrough"), level=150,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
            split = model.event_info["boss_ms"]
            windows = [span for (stat, _), spans in model.content.timeline.effects.items()
                       if stat == "Weakness" for span in spans]
            self.assertTrue(any(a < split for a, _, _ in windows))
            self.assertFalse(any(a < split < b for a, b, _ in windows))

    def test_direct_queue_credit_before_cutoff(self):
        from engine.common.impact import landed_time, tick_landed_time
        for sid in (114030, 124030):
            args = ("NAUTILUS_STRIKE", sid, 38000, 0, 40000)
            self.assertIsNone(landed_time(*args))
            self.assertEqual(tick_landed_time(*args), 39900)
            self.assertIsNone(tick_landed_time("NAUTILUS_STRIKE", sid, 38100, 0, 40000))
        for key, sid, delay in (("PINPOINT_PIERCE_ARROW2", 143020, 500),
                                ("DIVINE_MARK_DETONATION", 24020, 600)):
            self.assertEqual(tick_landed_time(key, sid, 0, 0, 1000), delay)
        self.assertEqual(tick_landed_time("PINPOINT_PIERCE_ARROW1", 143020, 0, 0, 1000), 0)
        self.assertEqual(tick_landed_time("NAUTILUS_FINAL_ATTACK", 114031, 100, 0, 1000), 600)
        self.assertIsNone(tick_landed_time("GUNGNIRS_DESCENT", 34020, 100, 200, 1000))

    def test_serpent_mark_is_a_target_debuff(self):
        from engine.common.passive import serpent_windows
        from engine.classes import buccaneer
        clock = SimpleNamespace(casts=[SimpleNamespace(skill=114020, start=s) for s in (0, 2000, 6000)])
        self.assertEqual(serpent_windows(clock, 117, 6000, 12000, 5000, .47),
                         ((900, 6000), (6900, 9250)))
        for bonus in (0, 60):
            m = buccaneer.model(dict(buccaneer.defaults("World Boss"), level=200,
                                     buff_duration_increase_pct=bonus, timeline_hold=(), _probe=True))
            spans, amount, mean = m.timed_taken
            stop = round(m.fight_duration * 1000)
            starts = [c.events[0] for c in m.content.timeline.casts if c.skill == 113030 and c.events]
            self.assertTrue(starts)
            self.assertAlmostEqual(m.uptime, sum(min(stop-a, 15000) for a in starts) / stop)
            rage = [at for at,_ in m.impact_samples["SEA_SERPENTS_RAGE"][0]]
            ticks = [at+d for at in rage if any(a <= at < a+15000 for a in starts)
                     for d in range(1500, 5501, 1000) if at+d < stop]
            self.assertTrue(ticks)
            self.assertEqual([at for at,_ in m.impact_samples["RAGING_SERPENT_ASSAULT"][0]], ticks)
            self.assertNotAlmostEqual(mean / amount, m.uptime)
            start, end = spans[0]
            self.assertEqual(end - start, 5000)
            self.assertEqual(start, m.impact_samples["SEA_SERPENTS_RAGE"][0][0][0])
            weight = m.probe["weight"]
            bucket = 100 + m.boss_damage + m.art_boss_damage + m.monster_dmg_bonus - mean
            self.assertAlmostEqual(weight(start + 1, "HOOK_BOMBER") / weight(start, "HOOK_BOMBER"),
                                   1 + amount / bucket)
            self.assertAlmostEqual(weight(end - 1, "HOOK_BOMBER") / weight(end, "HOOK_BOMBER"),
                                   1 + amount / bucket)

    def test_rage_uses_activation_once_and_drops_reserved_hits_on_phase_change(self):
        from engine.common.passive import rage_hits
        from engine.classes import buccaneer
        clock = SimpleNamespace(casts=[SimpleNamespace(skill=114020, start=0),
                                       SimpleNamespace(skill=114030, start=200)])
        self.assertEqual(rage_hits(clock, 117, 400, 901)[1], (900,))
        self.assertFalse(rage_hits(clock, 117, 500, 1000)[1])
        self.assertFalse(rage_hits(clock, 117, 0, 900)[1])
        for level, mp in ((116, 0), (117, 0), (200, 1), (200, 0)):
            m = buccaneer.model(dict(buccaneer.defaults("World Boss"), level=level, attack_speed=90,
                                     timeline_hold=(), total_mp=mp, mp_regen=0))
            t = m.content.timeline
            hits = [c.start + 900 for c in t.casts if c.skill == 114020 and c.start + 900 < t.duration]
            samples = m.impact_samples.get("SEA_SERPENTS_RAGE", ([],))[0]
            self.assertEqual([at for at, _ in samples], hits if level >= 117 else [])
            self.assertEqual(bool(samples), level >= 117 and not mp)

    def test_rush_locks_variant_before_the_hit(self):
        from engine.common.timeline import player_actions, rotate, timed_stuns
        from engine.classes import dawn_warrior
        inputs = dict(dawn_warrior.defaults("World Boss"), level=200, skill_cooldown_decrease=0)
        actions = [a for a in player_actions("dawn_warrior", inputs) if a["id"] in (162020, 163030)]
        # Cycle begins at 400 + 300 and expires at 700 + 19500.
        # The impact is 100 ms after the activation, past expiry in both cases.
        for start, duration in ((20199, 1.5), (20200, 1.0)):
            casts = rotate(actions, 21000, 0, holds={163030: (start,)})
            clock = SimpleNamespace(actions=actions, casts=casts, stuns={"SOLRUSH": "SOL_RUSH"})
            stun, = timed_stuns(clock, [dict(id="SOLRUSH", typ="cast", dur=1.25)])
            self.assertEqual(stun["t0"], (start + 100) / 1000)
            self.assertEqual(stun["dur"], duration)

    def test_rush_stun_uses_the_hit_variant_before_resistance(self):
        from engine.classes import dawn_warrior
        # Old presets may contain an override. No player source exists.
        self.assertNotIn("resist_ignore", dawn_warrior.defaults("Breakthrough"))
        for bonus, ignore, duration in ((0, 0, 470), (60, 0, 705), (0, 40, 470), (60, 40, 705)):
            m = dawn_warrior.model(dict(dawn_warrior.defaults("Breakthrough"), level=200,
                                        companion_choice="None", timeline_hold=(),
                                        buff_duration_increase_pct=bonus, resist_ignore=ignore))
            info = m.event_info
            first, second = [c.events[0] for c in m.content.timeline.casts if c.variant][:2]
            self.assertIn(["Player", first, 1500, 1.0], info["pack_stun_events"])
            self.assertIn(("Player", second, duration, 1.0), info["stun_events"])
        immune = dawn_warrior.model(dict(dawn_warrior.defaults("World Boss"), level=200, timeline_hold=()))
        self.assertFalse(immune.event_info["stun_events"])

    def test_rush_replacement_is_one_cast_and_one_damage_row(self):
        from engine.classes import dawn_warrior
        from engine.common.equinox import project
        for level, cooldown in ((63, 26000), (89, 26000), (90, 18200), (200, 18200)):
            for bonus in (0, 100):
                m = dawn_warrior.model(dict(dawn_warrior.defaults("World Boss"), level=level,
                                            buff_duration_increase_pct=bonus, timeline_hold=(), total_mp=1000000))
                t = m.content.timeline
                windows, _ = project(t, level, 0, t.duration)
                casts = [c for c in t.casts if c.skill in (163030, 163031)]
                self.assertTrue(casts)
                self.assertEqual([a["cd"] for a in t.actions if a["id"] in (163030, 163031)], [cooldown])
                expected = {key: [] for key in dawn_warrior.D.RUSH_ROWS}
                for c in casts:
                    enhanced = any(a <= c.start < b for a, b in windows)
                    key = dawn_warrior.D.RUSH_ROWS[enhanced]
                    self.assertEqual(c.variant, key)
                    expected[key].extend(c.events)
                for key, hits in expected.items():
                    samples = m.impact_samples.get(key, ([],))[0]
                    self.assertEqual([at for at, _ in samples], hits)
                    self.assertEqual(m.event_rows[key][0] > 0, bool(hits))

    def test_slash_requires_cycle_and_spends_a_cast(self):
        from engine.classes import dawn_warrior
        from engine.common.equinox import project
        for level in (102, 103, 125, 126):
            for bonus in (0, 60):
                m = dawn_warrior.model(dict(dawn_warrior.defaults("World Boss"), level=level,
                                            buff_duration_increase_pct=bonus, timeline_hold=(), total_mp=1000000,
                                            companion_choice="Bishop", companion_level=10))
                t = m.content.timeline
                windows, _ = project(t, level, 0, t.duration)
                casts = [c for c in t.casts if c.skill == 164030]
                self.assertEqual(bool(casts), level >= 103)
                self.assertEqual(m.event_rows["EQUINOX_SLASH"][0] > 0, bool(casts))
                if casts:
                    action = next(a for a in t.actions if a["id"] == 164030)
                    self.assertEqual(action["cd"], 7700 if level >= 126 else 11000)
                    self.assertGreater(action["cost"], 0)
                    for c in casts:
                        self.assertTrue(any(a <= c.start < b for a, b in windows))
                        self.assertEqual(c.cost, action["cost"])
                    for a, b in zip(casts, casts[1:]):
                        self.assertGreaterEqual(b.start - a.start, action["cd"])
                    for a, b in zip(t.casts, t.casts[1:]):
                        self.assertGreaterEqual(b.start, a.release)

    def test_faster_replay_waits_for_slash_inside_cycle(self):
        from engine.classes import dawn_warrior as dw
        from engine.common.equinox import project
        from engine.common.placement import replay_exact
        inputs = dict(dw.defaults("World Boss"), level=126, timeline_hold=(), total_mp=1000000, attack_speed=40)
        base = dw.model(inputs)
        fast = dw.model(dict(inputs, attack_speed=48, timeline_hold=replay_exact(base)))
        t = fast.content.timeline
        windows, _ = project(t, 126, 0, t.duration)
        expected = [c.start for c in base.content.timeline.casts if c.skill == 164030]
        self.assertTrue(expected)
        self.assertEqual([c.start for c in t.casts if c.skill == 164030], expected)
        for at in expected:
            self.assertTrue(any(a <= at < b for a, b in windows))

    def test_luna_uses_funded_arrivals(self):
        from engine.classes import dawn_warrior
        from engine.common.equinox import project
        for content in ("World Boss", "Breakthrough"):
            for mp in (1, 0):
                m = dawn_warrior.model(dict(dawn_warrior.defaults(content), level=110,
                                            total_mp=mp, mp_regen=0, timeline_hold=()))
                t = m.content.timeline
                split = round(m.content.boss_appear * 1000)
                _, hits = project(t, 110, split, m.event_info["end_ms"])
                self.assertEqual(bool(hits), not mp)
                self.assertEqual(m.event_info["expected_procs"]["LUNA_DIVIDE"]["boss"],
                                 sum(hit >= split for hit in hits))
                self.assertEqual(sum(m.event_rows["LUNA_DIVIDE"]) > 0, bool(hits))

    def test_basic_queue_runs_after_animation_in_same_tick(self):
        from engine.common.impact import landed_time, tick_landed_time
        args = ("CHAIN_LIGHTNING", 43010, 100, 0, 400)
        self.assertIsNone(landed_time(*args))
        self.assertEqual(tick_landed_time(*args), 300)
        self.assertIsNone(tick_landed_time("CHAIN_LIGHTNING", 43010, 100, 0, 300))

    def test_cruel_stab_reservation_matches_meso_contact(self):
        from engine.classes import shadower
        from engine.common.finisher_score import _build
        from engine.rotations import state_for
        for content, delay in (("Enhancement Dungeon", 100), ("World Boss", 200)):
            args = dict(shadower.defaults(content), level=150, attack_speed=57.3,
                        timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
            m = _build(shadower, args)
            clock = m.content.timeline
            casts = [c for c in clock.casts if c.skill == 104010 and c.events]
            state = state_for(clock.actions)
            state.observe(casts[0])
            self.assertEqual(state.pending[0][0], casts[0].events[0] + delay)
            from engine.common.impact import tick_landed_time
            from engine.common.venom import venom_hits
            from functools import partial
            direct = partial(tick_landed_time, target_updates_later=clock.target_updates_later)
            source = SimpleNamespace(casts=casts[:1], motion=clock.motion)
            stop = casts[0].events[0] + delay + 1000  # first poison tick
            for end, expected in ((stop, False), (stop + 1, True)):
                boss, _ = venom_hits(m, source, {"DARK_FLARE": ()}, 0, end, direct)
                self.assertEqual(bool(boss["VENOM"]), expected)
            self.assertEqual([at for at, _ in m.impact_samples["CRUEL_STAB"][0]],
                             [c.events[0] + delay for c in casts
                              if c.events[0] + delay < m.event_info["end_ms"]])

    def test_active_passives_keep_enemy_delay_separate(self):
        from engine.common.passive import judgments, rage_hits
        clock = SimpleNamespace(tick_clock=True, motion=None, snapshot=lambda t: (0,),
                                casts=[SimpleNamespace(skill=114020, start=0)])
        self.assertEqual(rage_hits(clock, 117, 0, 801)[1], (800,))
        self.assertEqual(rage_hits(clock, 117, 0, 701, target_updates_later=True)[1], (700,))
        self.assertFalse(rage_hits(clock, 117, 0, 701)[1])
        self.assertFalse(rage_hits(clock, 117, 600, 701, target_updates_later=True)[1])
        clock.casts = [SimpleNamespace(basic=True, start=1000*i) for i in range(10)]
        self.assertEqual(judgments(clock, 11000), ([9400], [10600]))

    def test_equinox_tick_queue_preserves_projectile_distance(self):
        from engine.common.equinox import project
        cycle = SimpleNamespace(skill=162020, basic=False, events=(400,))
        basics = [SimpleNamespace(skill=162010, basic=True, start=t) for t in (500, 700)]
        clock = SimpleNamespace(casts=[cycle, *basics], bdi=0, speed_changes=[], tick_clock=True,
                                snapshot=lambda t: (0,), motion=SimpleNamespace(distance=lambda t: 2000))
        # 300 ms queue credits 400, 500 and 600. Basic at 700 queues
        # on 700 and 800, then travels 240 ms independently of animation.
        self.assertEqual(project(clock, 45, 0, 30000), (((600, 15600),), (1040,)))
        self.assertEqual(project(clock, 45, 900, 30000)[1], ())

    def test_equinox_queue_and_distance(self):
        from engine.common.equinox import project
        cycle = SimpleNamespace(skill=162020, basic=False, events=(400,))
        basics = [SimpleNamespace(skill=162010, basic=True, start=t) for t in (699, 700, 15700)]
        clock = SimpleNamespace(casts=[cycle, *basics], bdi=0, speed_changes=[],
                                snapshot=lambda t: (0,), motion=SimpleNamespace(distance=lambda t: 2000))
        self.assertEqual(project(clock, 44, 0, 30000), ((), ()))
        self.assertEqual(project(clock, 45, 0, 30000), (((700, 15700),), (1140,)))
        self.assertEqual(project(clock, 45, 1000, 30000)[1], ())
        self.assertEqual(project(clock, 72, 0, 30000)[1], (1100, 16100))
        self.assertEqual(project(clock, 110, 0, 1060)[1], ())
        clock.speed_changes = [500]
        clock.snapshot = lambda t: (100 if t >= 500 else 0,)
        self.assertEqual(project(clock, 110, 0, 1500), (((600, 1500),), (959, 960)))

    def test_assassin_mark_before_venom(self):
        from engine.classes import night_lord
        m = night_lord.model(dict(night_lord.defaults("World Boss"), level=45, timeline_hold=()))
        self.assertGreater(m.event_info["expected_procs"]["MARK_OF_ASSASSIN"]["boss"], 0)
        self.assertNotIn("VENOM", m.event_info["expected_procs"])

    def test_judgment_counts_only_basic_starts(self):
        from engine.common.passive import judgments
        t = SimpleNamespace(casts=[SimpleNamespace(start=1000 * i, basic=i > 0) for i in range(21)],
                            snapshot=lambda at: (0,), motion=None)
        self.assertEqual(judgments(t, 21700), ([10500, 20500], [11700]))

    def test_judgment_keeps_grant_when_reserved_target_dies(self):
        from engine.common.movement import Motion
        from engine.common.passive import judgments
        field = Motion(4000, 0, 0, 0, farming=True).populate([(0, 500, 1, 0), (10600, 100, 1, 0)])
        clock = SimpleNamespace(casts=[SimpleNamespace(start=1000*i, basic=True) for i in range(10)],
                                snapshot=lambda at: (0,), motion=field)
        self.assertEqual(judgments(clock, 11000), ([9500], [10700]))
        clock.motion = field.remove(0, 10600)
        self.assertEqual(judgments(clock, 11000), ([9500], []))

    def test_marks_are_consumed_once_and_do_not_transfer(self):
        from engine.common.venom import marked_contacts
        attacks = [(1900, 3), (2000, 1), (2100, 1), (2200, 3), (4200, 4)]
        self.assertEqual(list(marked_contacts(attacks, 2000, 3, 0)), [(2000, 1), (2200, 2), (4200, 3)])
        self.assertEqual(list(marked_contacts(attacks, 2000, 1, 2050)), [(4200, 1)])

    def test_venom_per_target_expiry_and_toxic_gate(self):
        from engine.common.venom import target_hits
        result = target_hits([(0, 1), (500, 2), (10000, 1)], 1., 10000, 11000, .2)
        self.assertEqual(result["TOXIC_VENOM"], [(0, 0), (500, .2), (10000, 0)])
        self.assertEqual(sum(p for _, p in result["VENOM"]), 20)
        self.assertEqual(result["VENOM"][0], (1000, 1.))

    def test_thief_summon_and_dot_start_after_interval(self):
        from engine.classes import night_lord, shadower
        for job, flare, raid in ((night_lord, 93040, 94030), (shadower, 103040, 104030)):
            m = job.model(dict(job.defaults("World Boss"), level=150, timeline_hold=(), _probe=True))
            for skill, key, gap in ((flare, "DARK_FLARE", 1500), (raid, "SUDDEN_RAID_DOT", 1000)):
                first = next(c for c in m.content.timeline.casts if c.skill == skill)
                self.assertEqual(m.probe["rows"][key][1][0][0], first.events[0] + gap)

    def test_shifter_requires_incoming_contacts_and_cooldown(self):
        from engine.classes import night_lord, shadower
        from engine.common.factors import legacy_clamp
        with legacy_clamp(False):
            for job in (night_lord, shadower):
                d = dict(job.defaults("Weapon Dungeon"), level=150, timeline_hold=())
                m = job.model(d)
                count = m.event_info["expected_procs"]["SHADOW_SHIFTER"]["boss"]
                self.assertGreater(count, 0)
                self.assertLess(count, m.boss_plan.hits() * .2)
                manual = job.model(dict(d, incoming_hit_rate=1))
                self.assertIn("SHADOW_SHIFTER", manual.event_info["expected_rows"])

    def test_song_arrows_follow_funded_channel_ticks(self):
        from engine.classes import wind_archer
        from engine.common.impact import landed_time
        m = wind_archer.model(dict(wind_archer.defaults("World Boss"), level=150, timeline_hold=()))
        t = m.content.timeline
        count = sum(landed_time("SONG_SPIRIT_ARROWS", 142052, at, 0, t.duration, t.motion) is not None
                    for c in t.casts if c.skill == 144020 for at in c.events)
        self.assertGreater(count, 0)
        self.assertEqual(m.event_info["expected_procs"]["SONG_SPIRIT_ARROWS"]["boss"], count)

    def test_quiver_resamples_speed(self):
        from engine.common.archer import quiver
        t = SimpleNamespace(snapshot=lambda at: (150 if at >= 1000 else 0,), motion=None)
        self.assertEqual(list(quiver(t, 2200)), [(1000, 1000), (1600, 1600)])

    def test_phoenix_first_hit_and_turret_ticks(self):
        from engine.classes import bowmaster
        m = bowmaster.model(dict(bowmaster.defaults("World Boss"), level=150, timeline_hold=(), _probe=True))
        casts = m.content.timeline.casts
        first = next(c for c in casts if c.skill == 73030)
        self.assertEqual(m.probe["rows"]["PHOENIX"][1][0][0], first.events[0] + 2100 + 500)
        self.assertGreater(len(m.probe["rows"]["ARROW_PLATTER"][1]), 100)

    def test_hurricane_mastery_replaces_channel(self):
        from engine.common.timeline import player_actions
        for level, length, hits in ((133, 5000, 20), (134, 8000, 35)):
            rows = [a for a in player_actions("bowmaster", dict(level=level)) if a["group"] == 74020]
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]["duration"], len(rows[0]["events"])), (length, hits))

    def test_shadow_bat_reservation_and_omen(self):
        from engine.common.passive import bat_contacts
        from engine.common.movement import Motion
        m = SimpleNamespace(bat_roll=(1., 1, 1000), omen_clock=(700, 0),
                            fight=SimpleNamespace(cap_targets=lambda n: n))
        t = SimpleNamespace(motion=Motion(6500, 0, 0, 6000), casts=[
            SimpleNamespace(basic=True, skill=131010, events=[0, 999, 1000]),
            SimpleNamespace(basic=False, skill=134020, events=[0])])
        self.assertEqual(bat_contacts(m, t, 0, 2500)["boss"], [(1200, 1.), (1500, 1.), (1900, 1.)])

    def test_orbital_timer_uses_contact_and_duration(self):
        from engine.common.passive import orbital_window
        self.assertEqual([orbital_window(t, 15000) for t in (1199, 1200, 16199, 16200, 31199, 31200)],
                         [False, True, True, False, False, True])
        self.assertTrue(orbital_window(18000, 21000))

    def test_covering_fire_excludes_dash(self):
        from engine.common.timeline import player_actions
        for job, skill in (("marksman", 82020), ("bowmaster", 72020)):
            row = next(a for a in player_actions(job, dict(level=150)) if a["id"] == skill)
            self.assertEqual(row["events"], [600, 700, 800])

    def test_bolt_surplus_cooldown_and_queue(self):
        from engine.common.passive import final_attack, targeted_passive
        spec = targeted_passive("BOLT_SURPLUS", 84050, {"SNIPE": 1}, 1, .15, .1, 1, 1)
        samples = []
        final_attack({"SNIPE": {"id": 84020}}, {84020: [0, 50, 100, 200]}, 0, 300, 300,
                     lambda at: 1, boss_samples=samples, **spec)
        self.assertEqual([at for at, _ in samples], [100, 150, 200])
        self.assertAlmostEqual(samples[1][1], .15 * .85)
        self.assertAlmostEqual(samples[2][1], .15 * (1 - .15 * .85))

    def test_feather_refresh_gap(self):
        from engine.common.feather import rolls
        attacks = [(0, 1), (18000, 1), (18100, 2), (18300, 3), (18400, 3)]
        self.assertEqual(sorted(rolls(attacks, (1, 1, 18000, 17800, False), 0)),
                         [(18000, 1, False), (18100, 1, False), (18400, 1, False)])

    def test_feather_grant_and_per_target_lock(self):
        from engine.common.feather import rolls
        attacks = [(0, 1), (399, 1), (400, 1), (500, 3), (1399, 1), (1400, 1), (10400, 1)]
        self.assertEqual(list(rolls(attacks, (1, 1, 18000, 10000, True), 0)),
                         [(400, 1, True), (400, 1, False), (1400, 1, False), (500, 2, False)])
        self.assertEqual(list(rolls([(0, 1), (400, 1), (500, 1)], (.5, .5, 18000, 10000, False), 500)),
                         [(400, .25, False), (500, .25, False)])

    def test_feather_masteries(self):
        from engine.classes import bishop
        from engine.common.factors import legacy_clamp
        with legacy_clamp(False):
            for level in (63, 77, 78, 93, 94, 104):
                m = bishop.model(dict(bishop.defaults("World Boss"), level=level, timeline_hold=()))
                first, second, _, _, volley = m.feather_rules
                self.assertEqual((first, second, volley), (.15, .45 if level >= 78 else .35, level >= 94))
                self.assertEqual(m.triumph_feather["hits"], 3 if level >= 104 else 2)

    def test_bishop_child_contacts(self):
        from engine.classes import bishop
        m = bishop.model(dict(bishop.defaults("World Boss"), level=150, timeline_hold=(), _probe=True))
        rows = m.probe["rows"]
        t = m.content.timeline
        self.assertEqual(next(a["events"] for a in t.actions if a["id"] == 64010), [500])
        first = {c.skill: c.events[0] for c in reversed(t.casts) if c.events}
        self.assertEqual(rows["BAHAMUT"][1][0][0], first[64060] + 5500)
        self.assertEqual(rows["GENESIS"][1][0][0], t.queue_time(64030, first[64030]))
        self.assertEqual(rows["ANGEL_RAY_BOSS_PROC"][1][0][0], rows["ANGEL_RAY"][1][0][0] + 200)

    def test_storm_icd_is_conditional_on_activation(self):
        from engine.common.passive import storm_hits
        rules = dict(duration=15, trigger_chance=.5, icd=.5)
        hits = list(storm_hits([0, 1000], [(0, 1), (499, 1), (500, 1), (15000, 1)], rules, 25000))
        self.assertEqual(hits, [(0, .5), (500, .5), (15000, .25)])

    def test_trifling_self_queue_then_target_reservation(self):
        from engine.common.movement import Motion
        from engine.common.passive import trifling_hits
        t = SimpleNamespace(motion=Motion(4000, 2600, 1000, 2000),
                            casts=[SimpleNamespace(start=s, basic=s == 4000)
                                   for s in (0, 1999, 2000, 4000, 4100)])
        self.assertEqual(list(trifling_hits(t, 2600, 5000, 2000)), [650, 4900])
        t.tick_clock = True
        self.assertEqual(list(trifling_hits(t, 2600, 5000, 2000)), [550, 2550, 4800])
        t.tick_clock = False
        t.motion = Motion(4000, 2500, 1000, 2000)
        self.assertEqual(list(trifling_hits(t, 2500, 4900, 2000)), [650, 2800])

    def test_homing_selection_and_retarget(self):
        from engine.common.movement import Motion
        from engine.common.impact import cosmic_contact
        waves = ((0, 3000, 1000), (50, 100, 0))
        self.assertEqual(cosmic_contact(Motion(4500, 500, 0, 4500, waves=waves), 0), 231)
        self.assertEqual(cosmic_contact(Motion(4500, 100, 600, 4500), 0), 50)
        self.assertEqual(cosmic_contact(Motion(4500, 100, 1200, 3600), 0), 300)

    def test_pinpoint_reserves_at_release(self):
        from engine.common.ally_impact import scheduled
        from engine.common.movement import Motion
        motion = Motion(4000, 20000, 2000, 1000)
        for key in ("pinpoint_second", "pinpoint_debuff"):
            row = dict(comp="Wind Archer", id=key, impacts=[0, .26, .5, 1])
            result = scheduled(row, motion, 19)
            self.assertEqual(result["impacts"], [.74, 1.67])
            self.assertEqual(result["activation_times"], row["impacts"])
            self.assertEqual(scheduled(row, None, 19)["impacts"][0], .6)

    def test_coverage(self):
        self.assertEqual(CENTERS.keys(), RUSHES.keys())
        self.assertTrue(RUSHES.keys() <= RUSH.keys())
        for kit in PLAYERS.values():
            for action in kit:
                if action["basic"]:
                    self.assertIn(action["id"], REACH)

    def test_reservation(self):
        from engine.common.impact import landed_time
        from engine.common.movement import Motion
        motion = Motion(5000, 0, 0, 2049)
        def land(key, skill, split=0, end=5000):
            return landed_time(key, skill, 1000, split, end, motion)
        self.assertEqual(land("PINPOINT_PIERCE_ARROW1", 143020), 1143)
        self.assertEqual(land("PINPOINT_PIERCE_ARROW2", 143020), 1743)
        self.assertEqual(land("SHADOW_SPARK_EXPLOSION", 132020), 1400)
        self.assertEqual(land("BASIC_ATTACK", 134010), 1081)
        self.assertIsNone(land("BASIC_ATTACK", 134010, split=1050))
        self.assertIsNone(land("BASIC_ATTACK", 134010, end=1081))
        self.assertEqual(land("BASIC_ATTACK", 14010), 1000)

    def test_projectiles(self):
        from engine.common.impact import haze_contact, landed_time
        from engine.common.movement import Motion
        m = Motion(4000, 0, 0, 3000)
        self.assertEqual(haze_contact(m, 500, 5000), 1600)
        self.assertIsNone(haze_contact(m, 500, 1600))
        self.assertEqual(landed_time("FLAME_HAZE_BURST", 54040, 500, 0, 5000, m), 2400)
        self.assertEqual(landed_time("COSMIC_MATTER", 162030, 500, 0, 5000, m), 750)
        moving = Motion(4000, 19000, 0, 3000, 1000)
        self.assertEqual(landed_time("COSMIC_MATTER", 162030, 19000, 19000, 22000, moving), 19231)

    def test_rush(self):
        stage = SimpleNamespace(content_type="Breakthrough", chapter=39, stage=2)
        motion = estimate(stage, [dict(basic=True, id=134010)], 20000,
                          [("player", 20000, 2000, 1), ("companion", 21000, 2000, 1)], [])
        self.assertEqual(motion.distance(1000), 3500)
        # Since e0331e0 (offline integer walking steps, docs/combat/breakthrough.md "Offline movement timing") the boss walks 576 mm in its first second
        # (16 mm steps on the 100 ms AI gate), not the continuous 675 mm: the boss is that much farther from the player.  3874 / 3874 / 3199 were the continuous clock's.
        self.assertTrue(motion.rush_ticks)
        self.assertEqual(motion.distance(20000), 3973)
        self.assertEqual(motion.distance(23000), 3973)
        self.assertEqual(motion.distance(24000), 3333)
        self.assertEqual(motion.boss_clock.distance(20000), 576)
        continuous = replace(motion, rush_ticks=False)
        self.assertEqual([continuous.distance(t) for t in (20000, 23000, 24000)], [3874, 3874, 3199])
        self.assertGreater(motion.distance(31000), motion.distance(30000))
        self.assertEqual(list(pauses([("a", 0, 10, .5), ("b", 0, 10, .5)], 0)), [(0, 10, .75)])


if __name__ == "__main__":
    unittest.main()
