"""Production stateful combat clocks."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode
FACTOR_MODE = factor_mode.pin("extended")

from engine.common.timeline import player_actions, rotate


def run(job, level, duration=75000, **kwargs):
    actions = tuple(player_actions(job, dict(level=level)))
    return rotate(actions, duration, 0, **kwargs)


class Clocks(unittest.TestCase):
    def test_speed_probes_keep_the_scored_summon(self):
        from engine.line_pricing import _AnalyticOps
        from types import SimpleNamespace as NS
        seen = []
        def model(args):
            seen.append(args["_sens"].get("comp_pin"))
            return NS(result=lambda: dict(skills=[], derived={"actions_per_second": 1}))
        scored = NS(companion_result={"s": 6., "E": 5.64}, content=NS(boss_appear=20), normal_weight=.4)
        base = NS(model=scored, module=NS(model=model), _block_inputs=lambda *_: {"_sens": {}})
        runner = NS(base=base, evaluations=0, _apply=lambda _: ({}, {}))
        probe = _AnalyticOps(runner, "attack_speed")
        probe.closed_form(57.3)
        probe.closed_form(65.3)
        scored.normal_weight = 0
        probe.closed_form(57.3)
        self.assertEqual(seen, [(6., 5.64), (6., 5.64), None])
        self.assertEqual(runner.evaluations, 3)


    def test_periodic_rates_without_a_fixed_fight(self):
        import math
        from engine.classes import fp_mage, corsair, ice_lightning_mage
        for job in (fp_mage, corsair, ice_lightning_mage):
            for content in ("Chapter Hunt", "PvP"):
                for level in (50, 200):
                    with self.subTest(job=job.__name__, content=content, level=level):
                        m = job._Model(dict(job.defaults(content), level=level, timeline_mode="Average"))
                        self.assertTrue(math.isfinite(m.total_dps) and m.total_dps > 0)


    def test_orbital_uptime_uses_delayed_buff_windows(self):
        from engine.classes import blaze_wizard as job
        for bonus, expected in ((0, 15 + 8.8), (40, 21 + 8.8), (120, 38.8)):
            model = job._Model(dict(job.defaults("Equipment Dungeon"), level=200,
                                    timeline_mode="Average", buff_duration_increase_pct=bonus))
            self.assertAlmostEqual(model.oe_uptime * 40, expected)


    def test_meteor_counts_ifrit_attacks_after_unlock(self):
        from engine.classes import fp_mage as job
        for level in (114, 115, 138):
            model = job._Model(dict(job.defaults("Chapter Boss"), timeline_mode="Average", level=level))
            direct = sum(job.D.METEOR_PROC_TRIGGERS_PER_CAST.get(k, 1) * model.cast_rate_py(k)
                         for k in job.D.TRIGGERS_METEOR if level >= job.D.UNLOCK_LEVEL.get(k, 0))
            ticks = model.periodic_counts.get("IFRIT", 0)
            self.assertEqual(ticks > 0, level >= 115)
            self.assertAlmostEqual(model.meteor_x["boss"], .3 * (
                model.basic_attacks_per_second + direct + ticks / model.fight_duration))


    def test_blizzard_rolls_per_periodic_attack(self):
        from engine.classes import ice_lightning_mage as job
        model = job._Model(dict(job.defaults("Chapter Boss"), level=200, timeline_mode="Average"))
        self.assertEqual(set(model.periodic_counts), {"THUNDER_SPHERE", "FREEZING_BREATH", "FROZEN_ORB", "ELQUINES"})
        direct = model.cast_rate_py("THUNDER_BOLT") + model.cast_rate_py("GLACIER_WALL") + 3 * model.cast_rate_py("BLIZZARD")
        attacks = model.chain_lightning_per_second + direct + sum(model.periodic_counts.values()) / model.fight_duration
        self.assertAlmostEqual(model.blizzard_fa_trigger["boss_attempts_per_s"], .3 * attacks)


    def test_nautilus_includes_deployment_attacks(self):
        from engine.classes import corsair
        from unittest.mock import patch
        original = corsair._Model.proc_branch_dps
        seen = []
        def capture(model, key, chance, icd, sources, *args):
            if key == "NAUTILUS_FINAL_ATTACK":
                seen.extend(sources)
            return original(model, key, chance, icd, sources, *args)
        with patch.object(corsair._Model, "proc_branch_dps", capture):
            model = corsair._Model(dict(corsair.defaults("Chapter Boss"), level=200, timeline_mode="Average"))
        self.assertEqual(len(seen), 1 + len(corsair.D.NAUTILUS_FA_TRIGGERS) + len(corsair.D.DEPLOYMENTS) + 1)
        for count, (rate, _) in zip(model.periodic_counts.values(), seen[-5:-1]):
            self.assertAlmostEqual(rate * model.fight_duration, count)
            self.assertGreater(count, 0)


    def test_fox_damage_waits_for_parent_and_child_travel(self):
        from engine.classes import blaze_wizard as job
        from engine.common.finisher_score import _build
        args = dict(job.defaults("Enhancement Dungeon"), level=150, attack_speed=57.3,
                    timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
        for model in (job._Model(args), _build(job, args)):
            clock = model.content.timeline
            first = next(c for c in clock.casts if c.skill == 154075)
            release = clock.queue_time(first.skill, first.events[0])
            self.assertEqual(clock.motion.distance(release), 4500)
            main = release + 750
            key = "TOWERING_INFERNO_FOX"
            self.assertEqual([at for at, _ in model.impact_samples[key][0]], [main])
            self.assertEqual([at for at, _ in model.impact_samples[key + "_STRIKES"][0]],
                             [main + 950, main + 1050, main + 1150])

    def test_player_finisher_conditioning_preserves_unspent_stacks(self):
        from types import SimpleNamespace
        from engine.rotations.shadower import _charge_probability
        # A windup gain survives only when the first spend did not trigger.
        state = SimpleNamespace(spends=[(1000,), (4000,)], contacts=[(0, 1.), (1500, 1.)])
        self.assertEqual(_charge_probability(state, 3000, []), .5)
        self.assertEqual(_charge_probability(state, 5000, [(3000, False)]), .5)
        self.assertEqual(_charge_probability(state, 5000, [(3000, True)]), 0.)

    def test_player_finisher_paths_are_level_gated(self):
        from engine.rotations.shadower import player_paths
        def paths(level):
            return list(player_paths(player_actions("shadower", dict(level=level)), 60000, 57.3))
        lower = paths(107)
        self.assertEqual(len(lower), 1)
        self.assertEqual(set(lower[0][1]), {104021})
        rows = paths(150)
        self.assertAlmostEqual(sum(p for p, _, _ in rows), 1.)
        self.assertEqual(len(rows), 4)
        for p, ids, casts in rows:
            self.assertGreater(p, 0)
            hits = [c.events[1] for c in casts if c.skill == 104020 and len(c.events) == 2]
            self.assertEqual(hits[1], 42700 if ids[0] == ids[1] else 42800)

    def test_companion_paths_preserve_correlated_stun_and_cutoff(self):
        from engine.rotations.shadower import companion_paths
        def chances(end):
            hit = stun = total = 0.
            for p, ids, casts in companion_paths(4, 57.3, end):
                total += p
                second = [c for c in casts if c.skill == 810440][1]
                if len(second.events) == 2:
                    hit += p
                    if ids[1] == 810442:
                        stun += p
            self.assertAlmostEqual(total, 1.)
            return hit, stun
        hit, stun = chances(14850)
        self.assertAlmostEqual(hit, .7**2 + .3**2)
        self.assertAlmostEqual(stun, .3**2)
        hit, stun = chances(14901)
        self.assertAlmostEqual(hit, 1.)
        self.assertAlmostEqual(stun, .3)

    def test_weighted_finisher_damage_and_stun_are_distinct(self):
        from engine.rotations.shadower import companion_paths, player_paths, finisher_impacts
        ally = finisher_impacts(companion_paths(4, 57.3, 15000), companion=True)
        self.assertAlmostEqual(ally[14800][0], .58)
        self.assertAlmostEqual(ally[14800][1], .58)
        self.assertAlmostEqual(ally[14800][2], .09)
        self.assertAlmostEqual(ally[14900][2], .21)
        player = finisher_impacts(player_paths(player_actions("shadower", dict(level=150)), 60000, 57.3))
        self.assertAlmostEqual(sum(hit for hit, _, _ in player.values()), 2.)
        for hit, damage, stun in player.values():
            self.assertLessEqual(hit, damage)
            self.assertLessEqual(damage, 2 * hit)
            self.assertEqual(stun, 0.)

    def test_weighted_player_score_replays_funded_plan(self):
        from engine.classes import shadower
        from engine.common.finisher_score import score_player, _build
        inputs = dict(shadower.defaults("World Boss"), level=150, attack_speed=57.3,
                      companion_choice="None", timeline_hold=(), timeline_mode="Timeline",
                      total_mp=1500, mp_regen=100, _no_sweet_spot=True)
        expected, rows = score_player(inputs)
        self.assertGreater(len(rows), 1)
        self.assertAlmostEqual(sum(r.probability for r in rows), 1)
        self.assertLess(min(r.dps for r in rows), expected)
        self.assertLessEqual(expected, max(r.dps for r in rows))
        for row in rows:
            model = _build(shadower, inputs, row.children)
            weights = model.release_weights["ASSASSINATE"]
            pairs = [c.events for c in model.content.timeline.casts if c.skill == 104020 and len(c.events) == 2]
            for (a, b), child in zip(pairs, row.children):
                self.assertAlmostEqual(weights[b] / weights[a], (60000 if child == 104022 else 30000) / 28000)
        self.assertFalse(shadower.model(inputs).content.timeline.tick_clock)

    def test_crew_commandership_follows_activation_and_snapshot(self):
        from engine.classes import corsair
        from engine.common.finisher_score import _build
        args = dict(corsair.defaults("World Boss"), level=122, timeline_hold=(), timeline_mode="Timeline",
                    companion_choice="Shadower", companion_level=4, timeline_summon=6,
                    buff_duration_increase_pct=25, _no_sweet_spot=True)
        m = _build(corsair, args)
        buff = m.comp_host["linked_buffs"][122030]
        start = next(c.start for c in m.content.timeline.casts if c.skill == 122030) + 100
        self.assertEqual(buff.starts[0], start)
        self.assertEqual(buff.duration, 25000)
        self.assertAlmostEqual(m.timed_factor(start) / m.timed_factor(start-1), 1.2)
        self.assertEqual(m.timed_factor(start+25000), m.timed_factor(start-1))
        self.assertFalse(hasattr(_build(corsair, dict(args, level=121)), "timed_factor"))

    def test_tick_clock_carry_and_hit_cutoff(self):
        row = dict(id=1, events=[600], duration=1000, cd=0, move_offset=600)
        casts = rotate([row], 2600, 57.3, tick_clock=True)
        self.assertEqual([c.start for c in casts], [0, 700, 1300, 2000])
        self.assertEqual([c.events for c in casts], [(300,), (1000,), (1600,), (2200,)])
        self.assertEqual([c.move_at for c in casts], [c.events[0] for c in casts])
        self.assertFalse(rotate([row], 300, 57.3, tick_clock=True)[0].events)

    def test_tick_clock_haste_and_pinned_preview(self):
        from engine.common.timeline import Pin
        basic = dict(id=1, duration=550, cd=0, events=[500])
        spell = dict(id=2, duration=100, cd=1050, events=[0])
        casts = rotate([spell, basic], 1800, 0, holds={2: (Pin(1050),)}, tick_clock=True)
        self.assertEqual([(c.skill, c.start) for c in casts[:3]], [(1, 0), (1, 600), (2, 1100)])
        self.assertEqual(casts[1].events, (1000,))
        fast = rotate([basic], 800, 0, haste=((200, 500, 100),), tick_clock=True)
        self.assertEqual((fast[0].events, fast[0].release), ((300,), 400))
        self.assertEqual([c.start for c in rotate([spell], 2300, 0, tick_clock=True)], [0, 1100, 2200])

    def test_tick_clock_active_queue_before_and_after_haste(self):
        from engine.common.timeline import Timeline, ally_rotation, queued_time
        self.assertEqual(queued_time(500, 300, lambda t: 100 if t >= 500 else 0,
                                    tick_clock=True), 600)
        t = Timeline("dawn_warrior", dict(level=200, attack_speed=50), 48, tick_clock=True)
        launch = next(c.events[0] for c in t.casts if c.skill == 163040)
        self.assertEqual(t.queue_time(163040, launch), launch + 100)
        self.assertEqual(t.effects[("Weakness", 163040)][0][0], launch + 100)
        first = next(c for c in ally_rotation("Blaze Wizard", 4, 0, 30000, tick_clock=True)
                     if c.skill == 815420)
        self.assertEqual(first.events, (first.start + 600,))

    def test_tick_clock_all_companions_and_chained_finisher(self):
        from engine.common.timeline import ALLIES, ally_rotation
        for name in ALLIES:
            casts = ally_rotation(name, 4, 57.3, 30000, tick_clock=True)
            self.assertEqual(casts[0].start, 300)
            self.assertTrue(all(c.start % 100 == 0 and c.release % 100 == 0 for c in casts))
            self.assertTrue(all(t < 30000 for c in casts for t in c.events))
        def first(ticked):
            casts = ally_rotation("Shadower", 4, 57.3, 30000, tick_clock=ticked)
            c = next(c for c in casts if c.skill == 810440)
            return tuple(t - c.start for t in c.events), c.release - c.start
        self.assertEqual(first(True), ((200, 700), 1000))
        self.assertNotEqual(first(False), first(True))

    def test_tick_clock_infinity_and_potion_replay(self):
        from engine.common.timeline import Timeline
        inputs = dict(level=200, attack_speed=57.3)
        clock = Timeline("fp_mage", inputs, 48, tick_clock=True)
        self.assertEqual(clock.snapshot(2299)[2], 1.)
        self.assertAlmostEqual(clock.snapshot(2300)[2], 1.33)
        self.assertEqual([c.events[0] for c in clock.casts if c.skill == 52030],
                         [1600, 20000, 38300])
        limited = Timeline("fp_mage", dict(inputs, total_mp=1000, mp_regen=100), 48, tick_clock=True)
        self.assertTrue(limited.potions)
        self.assertTrue(all(0 <= mp <= 1000 for _, mp in limited.balances))
        self.assertTrue(all(c.start % 100 == 0 for c in limited.casts))

    def test_placement_replays_same_clock_and_mp_for_each_kit(self):
        from engine.common.placement import rotation_under
        from engine.common.timeline import PLAYERS, Timeline
        for job in PLAYERS:
            inputs = dict(level=150, attack_speed=57.3, total_mp=1500, mp_regen=100)
            for tick_clock in (False, True):
                t = Timeline(job, inputs, 48, tick_clock=tick_clock)
                self.assertEqual(rotation_under(t, ()), t.casts, job)

    def test_same_tick_animation_thresholds_are_distinct_proc_attempts(self):
        from collections import Counter
        from types import SimpleNamespace
        from engine.common.timeline import Timeline
        from engine.common.linked_passives import attacks
        from engine.common.passive import activations
        for job, skill in (("ice_lightning_mage", 44030), ("fp_mage", 54030),
                           ("bowmaster", 72020), ("marksman", 82020), ("corsair", 124040)):
            t = Timeline(job, dict(level=150, attack_speed=57.3), 48, tick_clock=True)
            cast = next(c for c in t.casts if c.skill == skill and len(set(c.events)) < len(c.events))
            events = attacks(SimpleNamespace(actions=t.actions, duration=t.duration, casts=[cast]))
            self.assertEqual(len(events), len(cast.events), job)
            at, n = Counter(events).most_common(1)[0]
            self.assertGreater(n, 1, job)
            attempts = [(at, .5)] * n
            self.assertEqual(sum(p for _, p in activations(attempts, 0)), n * .5)
            self.assertEqual(sum(p for _, p in activations(attempts, 100)), 1 - .5**n)

    def test_tick_clock_all_player_kits(self):
        from engine.common.timeline import PLAYERS
        for job in PLAYERS:
            actions = tuple(player_actions(job, dict(level=150)))
            casts = rotate(actions, 48000, 57.3, tick_clock=True)
            self.assertTrue(casts, job)
            for c in casts:
                self.assertEqual(c.start % 100, 0)
                self.assertTrue(all(c.start <= t < min(c.release, 48000) for t in c.events), job)

    def test_blood_money_queue_and_clear_on_tick_replay(self):
        from engine.rotations.shadower import BloodClock, LanePocket
        clock = BloodClock((1000, 4000), (), True)
        clock.contact(0, 1.)
        clock.contact(1750, 1.)
        clock.advance(4700)
        self.assertEqual(clock.hits[1700][:3], [.5, .5, 0.])
        self.assertEqual(clock.hits[4700][1], .25)
        lane = LanePocket((1., 1, {("BLOOD_MONEY", 1700): (-1, 1000)}, {}, True))
        lane.contact(0, 1)
        self.assertEqual(lane.shares("BLOOD_MONEY", 1700)[0], .5)

    def test_delayed_bloody_clear(self):
        from engine.rotations.shadower import BloodClock
        clock = BloodClock((1000, 4000), (3000, 6000))
        for t in (0, 1500, 1850):
            clock.contact(t, 1.)
        clock.advance(6000)
        self.assertEqual(clock.hits[1800][:3], [.5, .25, .25])
        self.assertEqual(clock.hits[4800][:3], [.625, .25, .125])
        self.assertEqual(clock.charges, {3000: .5, 6000: .375})

    def test_bloody_trigger_and_lock_boundaries(self):
        from engine.rotations.shadower import BloodClock
        for times, first, second in (((1500,), 0., .5), ((1000,), 0., .5),
                                     ((0, 1850), .5, .25), ((0, 1950), .5, .5),
                                     ((0, 1850, 1949), .5, .25)):
            with self.subTest(times=times):
                clock = BloodClock((1000, 4000), ())
                for t in times:
                    clock.contact(t, 1.)
                clock.advance(4800)
                self.assertEqual(sum(clock.hits[1800][1:]), first)
                self.assertEqual(sum(clock.hits[4800][1:]), second)


    def test_pre_stone_haste(self):
        from engine.rotations.buccaneer import replay
        from types import SimpleNamespace
        clock = SimpleNamespace(actions=(), casts=())
        self.assertLess(replay(clock, 50, 20).cd, replay(clock, 50).cd)

    def test_buff_reuse(self):
        for job, skill, gate, base in (("hero", 12040, 44, 45000),
                                       ("night_walker", 133030, 78, 36000),
                                       ("wind_archer", 143030, 78, 38000)):
            for level, expected in ((gate - 1, base), (gate, base * 7 // 10)):
                row = next(a for a in player_actions(job, dict(level=level))
                           if a["id"] == skill)
                self.assertEqual(row["cd"], expected, (job, level))

    def test_flower_launch_windows(self):
        from engine.classes import wind_archer as job
        from engine.common.finisher_score import _build
        args = dict(job.defaults("Equipment Dungeon"), level=150, attack_speed=57.3,
                    buff_duration_increase_pct=20, timeline_mode="Timeline", timeline_hold=(),
                    _no_sweet_spot=True)
        for m in (job._Model(args), _build(job, args)):
            clock = m.content.timeline
            launches = [clock.queue_time(c.skill, c.events[0]) for c in clock.casts
                        if c.skill == 143030]
            self.assertEqual(len(launches), 2)
            remaining = 40000 - launches[1]
            self.assertAlmostEqual(m.ef_up, (20000 + remaining) / 40000)
            self.assertAlmostEqual(m.ed_up, (24000 + remaining) / 40000)

    def test_rage_camp_reservation_precedes_mode_expiry(self):
        from engine.classes import buccaneer as job
        from engine.common.finisher_score import _build
        from engine.common.passive import rage_hits
        from engine.rotations.buccaneer import replay
        args = dict(job.defaults("Enhancement Dungeon"), level=150, attack_speed=57.3,
                    timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
        m = _build(job, args)
        clock = m.content.timeline
        expiry = replay(clock, 150).windows[0][1]
        self.assertEqual(rage_hits(clock, 150, 0, 25000)[1][1], expiry - 100)
        self.assertEqual(rage_hits(clock, 150, 0, 25000, target_updates_later=False)[1][1], expiry)
        self.assertEqual(len(m.impact_samples["RAGING_SERPENT_ASSAULT"][0]), 10)
        self.assertFalse(job._Model(args).content.timeline.target_updates_later)
        self.assertFalse(_build(job, dict(args, content_type="World Boss")).content.timeline.target_updates_later)

    def test_assault_expiry_releases_stone_generation(self):
        from engine.classes import buccaneer as job
        from engine.common.finisher_score import _build
        from engine.rotations.buccaneer import replay
        args = dict(job.defaults("Enhancement Dungeon"), level=150, attack_speed=57.3,
                    timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
        live = replay(job._Model(args).content.timeline, 150)
        tick = replay(_build(job, args).content.timeline, 150)
        self.assertEqual(len(live.windows), 1)
        self.assertGreater(live.stack_times[2][0], live.windows[0][1])
        self.assertEqual(tick.stack_times[2], (tick.windows[0][1], 2))
        self.assertEqual(len(tick.windows), 2)

    def test_mode_boundaries(self):
        from engine.rotations.buccaneer import Serpent
        from types import SimpleNamespace
        s = Serpent(118, 0)
        for at in (0, 500, 15000, 15500):
            s.observe(SimpleNamespace(skill=113030 if not at else 114020,
                                      events=(at,), basic=bool(at)))
        self.assertEqual(s.assaults, [1000])
        self.assertEqual(s.bursts, [15400])
        self.assertEqual(s.stones, 2)

    def test_combo(self):
        from engine.data.timeline_rules import SOURCES
        casts = run("hero", 118)
        first = next(i for i,c in enumerate(casts) if c.skill == 14020)
        self.assertGreaterEqual(sum(len(c.events) for c in casts[:first]
                                    if c.basic or c.skill in SOURCES), 10)
        self.assertFalse(any(c.skill == 14020 for c in run("hero", 106)))

    def test_eye(self):
        from engine.rotations.dark_knight import Eye
        for level, shock in ((109, 32030), (110, 34061)):
            eye = Eye(level)
            casts = run("dark_knight", level)
            self.assertIn(shock, [c.skill for c in casts])
            for c in casts:
                if c.skill in (32030, 34061):
                    self.assertEqual(c.skill, shock)
                    self.assertTrue(eye.live(c.start))
                eye.observe(c)
            self.assertGreater(len(eye.revenge), 2)
            self.assertTrue(all(b-a >= 5000 for a,b in zip(eye.revenge, eye.revenge[1:])))

    def test_blood_money_average_masteries_expand_targets_only(self):
        from engine.classes import shadower
        for level in (120, 122, 138, 200):
            model = shadower.model(dict(shadower.defaults("Chapter Boss"), level=level, timeline_mode="Average"))
            self.assertEqual(model.skills["BLOOD_MONEY"]["hits"], 1)

    def test_blood_money(self):
        from engine.classes import shadower
        model = shadower.model(dict(shadower.defaults("Chapter Boss"), level=120, timeline_mode="Timeline"))
        self.assertEqual(model.skills["BLOOD_MONEY"]["hits"], 1)
        clock = model.content.timeline
        _, (hits, _) = model.trigger_samples(clock, 0, clock.duration)["BLOOD_MONEY"]
        self.assertEqual([at for at,_ in hits], [c.start+800 for c in clock.casts if c.skill == 103030 and c.events])
        self.assertTrue(0 < hits[0][1] < 1)

    def test_pocket_uses_damage_times_and_each_attack_cap(self):
        from engine.rotations.shadower import Pocket
        from engine.common.timeline import Cast
        state = Pocket(104, 0, 10000, 12, 1)
        for skill, at, n in ((103020, 600, 9), (104020, 1100, 1), (104030, 2200, 8),
                             (104010, 3700, 7)):
            event = at - 200 if skill == 104010 else at
            state.observe(Cast(skill, event - 400, at + 100, (event,), 0, skill == 104010))
            state.advance(at - 1)
            self.assertFalse(state.pending[0][0] < at)
            state.advance(at)
            self.assertAlmostEqual(state.rolls[-1], 1 - .25**n)
        state.observe(Cast(103040, 4000, 5000, (4600,), 0, False))
        state.advance(6099)
        self.assertEqual(len(state.rolls), 4)
        state.advance(6100)
        self.assertEqual(state.rolls[-1], 1 - .25**8)
        state.advance(10600)
        self.assertEqual(state.rolls[-1], .75)

    def test_pocket_success_lock_and_bloody_thinning(self):
        from engine.rotations.shadower import stack_distribution
        attempts = [(0, .5), (50, .5), (100, .5)]
        self.assertEqual(stack_distribution(attempts)[:3], [.125, .625, .25])
        self.assertEqual(stack_distribution(attempts, blood=True)[:3], [.5, .4375, .0625])
        # A successful four-target roll is still one Meso and one Bloody draw.
        self.assertEqual(stack_distribution([(0, 15/16)], blood=True)[1], 15/32)
        self.assertEqual(stack_distribution([(50, 1.)], [(100, .75)])[1], .25)
        self.assertEqual(stack_distribution([(100, 1.)], [(100, .75)])[1], 1.)
        self.assertEqual(stack_distribution([(i*100, 1.) for i in range(12)])[10], 1.)

    def test_pocket_distribution_against_individual_enemy_rolls(self):
        from collections import Counter
        from engine.rotations.shadower import stack_distribution
        # Enumerate each enemy separately. On success the next check is
        # unavailable for 100 ms, regardless of whether Bloody Pocket won.
        groups = [(0, 3), (50, 1), (100, 2), (170, 1), (300, 4)]
        for chance in (.5, .75):
            states = Counter({(0, 0, 0): 1.})
            for at, count in groups:
                for _ in range(count):
                    next_states = Counter()
                    for (ready, n, b), mass in states.items():
                        if ready > at:
                            next_states[ready, n, b] += mass
                        else:
                            next_states[ready, n, b] += mass * (1 - chance)
                            for extra in (0, 1):
                                next_states[at + 100, n + 1, b + extra] += mass * chance / 2
                    states = next_states
            attempts = [(at, 1 - (1 - chance)**n) for at, n in groups]
            for blood in (False, True):
                probs = stack_distribution(attempts, blood=blood)
                self.assertAlmostEqual(sum(probs), 1.)
                for n, actual in enumerate(probs):
                    expected = sum(mass for state, mass in states.items() if state[2 if blood else 1] == n)
                    self.assertAlmostEqual(actual, expected)

    def test_meso_windup_consumes_stacks_but_keeps_lock(self):
        from engine.rotations.shadower import Pocket, stack_distribution
        from engine.common.timeline import Cast
        state = Pocket(110, 0, 0, 1)
        state.pending = [(0, 1), (1000, 1), (1350, 1), (1400, 1)]
        state.observe(Cast(103030, 1000, 1700, (1400,), 0, False))
        self.assertEqual(state.spends[0][2], [(0, .75)])
        state.advance(1400)
        self.assertEqual(len(state.contacts), 4)
        self.assertEqual(state.attempts, [(1400, .75)])
        self.assertEqual(state.rolls, [.1875])
        self.assertEqual(stack_distribution(state.attempts, state.initial_locks)[1], .1875)

    def test_flare_ties_follow_skill_selection_and_meso_clear(self):
        from engine.rotations.shadower import LanePocket, Pocket
        from engine.common.timeline import Cast
        # Flare ticks at 2100 and 3600. Move the 400 ms windup so
        # the second tick coincides with either activation or clear.
        for start, carry in ((3600, False), (3200, True)):
            with self.subTest(start=start):
                state = Pocket(110, 0, 0, 1)
                state.observe(Cast(103040, 0, 1000, (600,), 0, False))
                self.assertFalse(state.allows(None, start))
                fire = start + 400
                state.observe(Cast(103030, start, start + 667, (fire,), 0, False))
                state.advance(fire)
                self.assertEqual(state.spends[0][2], [(2100, .75)])
                self.assertEqual(state.rolls, [.75] if carry else [])
                key = "MESO_EXPLOSION"
                lane = LanePocket((.75, 1, {(key, fire): (-1, start),
                                           (key, 16000): (fire, 15600)}))
                lane.contact(2100, 1)
                lane.contact(3600, 1)
                self.assertEqual(lane.shares(key, fire)[:2], (.75, 0.))
                self.assertEqual(lane.shares(key, 16000)[0], .75 if carry else 0.)

    def test_pocket(self):
        from engine.rotations.shadower import Pocket
        state = Pocket(110, 0, 0, 1)
        for c in run("shadower", 110):
            if c.skill == 103030:
                self.assertTrue(state.allows(None, c.start))
            state.observe(c)
            if c.skill == 103030:
                self.assertFalse(state.allows(None, c.start))
        self.assertGreater(len(state.spends), 1)

    def test_crash_weakness_requires_mastery_and_lands_with_hit(self):
        from engine.common.timeline import Timeline
        for job, skill in (("hero", 14040), ("dark_knight", 34040)):
            for tick, delay in ((False, 900), (True, 800)):
                def clock(level):
                    return Timeline(job, dict(level=level, attack_speed=50), 48, tick_clock=tick)
                self.assertNotIn(("Weakness", skill), clock(125).effects)
                t = clock(126)
                event = next(c.events[0] for c in t.casts if c.skill == skill)
                self.assertEqual(t.effects["Weakness", skill][0], (event + delay, event + delay + 15000, 10))

    def test_self_reservations_get_first_credit_only_on_tick_clock(self):
        from engine.common.timeline import Timeline
        for tick in (False, True):
            t = Timeline("fp_mage", dict(level=150, attack_speed=50), 48, tick_clock=tick)
            for skill, stat, delay in ((54050, "FinalDamage", 1500), (51030, "Attack", 200)):
                event = next(c.events[0] for c in t.casts if c.skill == skill)
                self.assertEqual(t.effects[stat, skill][0][0], event + delay - 100 * tick)

    def test_weakness_masteries_and_parent_hits(self):
        from engine.common.timeline import Timeline
        for job, skill, level, delay in (
            ("paladin", 22020, 44, 0), ("paladin", 24020, 138, 700),
            ("corsair", 122020, 54, 0), ("wind_archer", 143020, 94, 600),
            ("blaze_wizard", 153030, 98, 0), ("dawn_warrior", 164040, 138, 5000)):
            def clock(lv, content="World Boss"):
                return Timeline(job, dict(level=lv, attack_speed=50, content_type=content), 75)
            key = ("Weakness", skill)
            self.assertNotIn(key, clock(level - 1).effects)
            t = clock(level)
            event = next(c.events[0] for c in t.casts if c.skill == skill)
            self.assertEqual(t.effects[key][0][0], event + delay)
        self.assertNotIn(("Weakness", 164040), clock(150, "Breakthrough").effects)

    def test_mastered_buff_duration_and_level(self):
        from engine.common.timeline import Timeline, EFFECTS
        from engine.common.factors import SkillLevels
        for job, skill, level, duration, step in (
            ("dark_knight", 34030, 130, 28000, 4), ("night_walker", 134030, 126, 22500, 4),
            ("wind_archer", 141030, 21, 18000, 1), ("blaze_wizard", 151020, 21, 18000, 1),
            ("dawn_warrior", 161020, 21, 18000, 1), ("dawn_warrior", 162020, 54, 19500, 2)):
            (stat, (amount, base)), = EFFECTS[skill].items()
            for lv, length in ((level - 1, base), (level, duration)):
                t = Timeline(job, dict(level=lv, attack_speed=50, skill_lvl_all=10,
                                       buff_duration_increase_pct=20), 75)
                a, b, value = t.effects[stat, skill][0]
                self.assertEqual(b - a, round(length * 1.2))
                self.assertEqual(value, SkillLevels(lv, 0, 0, 0, 0, 10).coeff_pct(amount*10, 21, True, step))

    def test_buff_queues_match_companion_snapshot(self):
        from engine.common.timeline import Timeline
        from engine.common.companion import linked_buff
        for job, skill in (("wind_archer", 141030), ("blaze_wizard", 151020),
                           ("dawn_warrior", 161020), ("dawn_warrior", 162020)):
            for tick in (False, True):
                t = Timeline(job, dict(level=150, attack_speed=150), 75, tick_clock=tick)
                event = next(c.events[0] for c in t.casts if c.skill == skill)
                start, end, value = t.effects["Attack", skill][0]
                delay = (300 if not tick else 200) if skill == 141030 else (120 if not tick else 100)
                self.assertEqual(start, event + delay)
                host = dict(timeline=t)
                linked_buff(host, skill, (end-start)/1000, .5, attack=value)
                linked = host["linked_buffs"][skill]
                self.assertFalse(linked.active(start - 1))
                self.assertTrue(linked.active(start))
                self.assertFalse(linked.active(end))

    def test_true_sight_uses_third_job_graph(self):
        from engine.common.timeline import Timeline
        from engine.common.factors import SkillLevels
        t = Timeline("dawn_warrior", dict(level=150, skill_lvl_3rd=20), 60)
        value = SkillLevels(150, 0, 0, 20, 0, 0).coeff_pct(100, 21, True, 3)
        self.assertGreater(value, 10)
        self.assertEqual(t.effects["Weakness", 163040][0][2], value)
        self.assertEqual(t.full_values[163040], value)

    def test_mark_cap(self):
        from engine.rotations.night_walker import ticks
        self.assertEqual(list(ticks([(0, .5), (100, .5), (5100, .5)], 1)),
                         [(0, .5), (100, .25), (5100, .5)])

    def test_spirit(self):
        actions = tuple(player_actions("blaze_wizard", dict(level=120), 20000))
        for lion, fox, cd in ((154020,154025,32000),(154070,154075,21000)):
            casts = [c for c in rotate(actions, 80000, 0) if c.skill in (lion, fox)]
            self.assertEqual(casts[0].skill, lion)
            self.assertEqual(casts[1].skill, fox)
            self.assertGreaterEqual(casts[1].start - casts[0].start, cd)

    def test_stones(self):
        for lv in (66, 68, 104, 118):
            casts = run("buccaneer", lv)
            modes = [c for c in casts if c.skill == 113030]
            self.assertTrue(modes)
            self.assertFalse(modes[0].basic)
            self.assertGreater(modes[0].cost, 0)
            self.assertEqual(modes[0].start < 10000, lv >= 68)
        self.assertFalse(run("buccaneer", 118, capacity=1))


if __name__ == "__main__":
    unittest.main()
