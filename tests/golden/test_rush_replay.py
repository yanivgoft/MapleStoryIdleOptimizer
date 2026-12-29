"""Breakthrough lane replay checks. Run with Python 3.11."""
import sys
import unittest
from pathlib import Path
from importlib import import_module

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine import CLASSES
from engine.common.rush_replay import Attack, simulate, population, END, SPAWN
from engine.common.movement import estimate
from engine.data.rush_hp import STAGES
from types import SimpleNamespace


class RushReplay(unittest.TestCase):
    def test_weakness_stays_with_contacted_slots(self):
        tracks = {at: [(1, 0), (2, 1)] for at in (0, 100, 200, 300, END)}
        hits = [Attack(0, "mark", 10, 1, None), Attack(100, "mark", 11, 1, None),
                Attack(200, "burst", 12, 2, None), Attack(300, "late", 10, 2, None)]
        pricing = ({"mark": (10, 200, 2)}, {("mark", 100): (100, 110), ("burst", 200): (100, 120)})
        r = simulate([100, 100], tracks, -5, hits, "basic", weakness=pricing)
        self.assertAlmostEqual(r["rows"]["mark"][3], 21)
        self.assertAlmostEqual(r["rows"]["burst"][3], 22)
        self.assertAlmostEqual(r["rows"]["late"][3], 20)

    def test_both_magic_crash_sources_register_contact_rules(self):
        for job in ("hero", "dark_knight"):
            module = import_module("engine.classes." + job)
            model = module._Model(dict(module.defaults("Breakthrough"), level=150,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
            self.assertEqual(model.pack_weakness[0]["MAGIC_CRASH"], (10, 15000, 1))

    def test_rush_wall_clock(self):
        from engine.common.movement import Motion, pauses
        def lane(*events):
            stops = tuple(pauses(events, 19000))
            return Motion(500, 20000, 0, 1000, 1000, stops=stops, bounds=(-1000, 2000))
        self.assertEqual(lane().rush_exit_ms(), 21000)
        field = lane(("p", 20000, 600, 1), ("c", 20300, 700, 1),
                     ("p", 22000, 1000, 1), ("c", 23000, 500, 1))
        self.assertEqual(field.rush_exit_ms(), 22000)
        self.assertGreater(field.target(21999), -1000)
        self.assertEqual(field.target(22000), -1000)
        self.assertEqual(lane(("p", 20500, 3000, .5)).rush_exit_ms(), 21500)

    def test_lane_poison_is_local(self):
        from engine.common.poison import LanePoison
        lane = LanePoison(SimpleNamespace(relative=(1, 2, 3, 4, 5, 6), factor=lambda at: 2))
        lane.apply(0)
        self.assertEqual(lane.ratio(0, 1), .75)
        self.assertEqual(lane.ratio(1, 1), .5)
        lane.apply(0, seed=True)
        self.assertEqual(lane.stacks[0], (0, .5, 0, .5, 0, 0))
        for _ in range(30):
            lane.apply(0)
        self.assertAlmostEqual(sum(lane.stacks[0]), 1)
        self.assertGreater(lane.stacks[0][5], .99)

    def test_fog_does_not_follow_the_player(self):
        motion = SimpleNamespace(moves=(), bounds=(-6000, 6000), slots=[])
        frames = {0: [(0, 0)], 5000: [(-4000, 0), (0, 1)], 6000: []}
        hit = Attack(5000, "fog", 10, 2, (2700, 2700), field_start=0)
        result = simulate([10, 10], frames, -6000, [hit], "basic", motion=motion,
                          mist_spec=(122, [0], lambda at, boss: 0))
        self.assertEqual(result["deaths_ms"], [None, 5000])

    def test_same_tick_passive_attempts_keep_their_own_victims(self):
        from engine.common.passive import contact_reader
        for travel in (0, 100):
            observed = {}
            frames = {t: [(0, 0), (1000, 1)] for t in (0, 100, END)}
            hit = Attack(100, "source", 10, 2, (2000, 0),
                         release=0 if travel else None, per_metre=travel)
            simulate([10, 20], frames, -1, [hit, hit, hit], "basic", observed=observed)
            for _ in range(2):
                read = contact_reader(observed)
                self.assertEqual([read(100, "source", 99) for _ in range(3)], [2, 1, 0])
                self.assertEqual(read(200, "other", 3), 3)

    def test_tick_walk_lock_ends_before_next_reservation(self):
        from engine.common.rush_replay import movement_windows
        cast = SimpleNamespace(skill=51040, start=500, release=800)
        timeline = SimpleNamespace(job="fp_mage", effects={}, casts=(cast,), tick_clock=True)
        model = SimpleNamespace(content=SimpleNamespace(timeline=timeline), level=1)
        self.assertIn((500, 700, -1), movement_windows(model))
        timeline.tick_clock = False
        self.assertIn((500, 800, -1), movement_windows(model))

    def test_offline_boss_clock(self):
        from engine.common.rush_clock import RushClock
        stops = ((20117, 20822, 1), (23341, 25456, 1), (38276, 38981, 1), (39380, 41495, 1))
        clock = RushClock(675, stops)
        self.assertEqual(clock.distance(19100), 0)
        self.assertEqual(clock.distance(19125), 16)
        self.assertEqual(clock.distance(39380), 10736)
        for probe, expected in ((0, [36900, 37600, 39700, 40400, 42500]),
                                (200, [36600, 37300, 39400, 40100, 42200])):
            self.assertEqual([RushClock(675, stops[:i]).exit_ms(11348, probe)
                              for i in range(5)], expected)
        self.assertEqual(RushClock(675, ((36900, 39000, 1),)).exit_ms(11348), 36900)

    def test_fourth_stun_boundary_at_fixed_impacts(self):
        # Diagnostic only. No extra startup delay is assumed in production.
        from engine.common.movement import Motion, pauses
        from engine.data.movement import CENTERS
        from engine.data.stage_geometry import RUSHES
        from engine.data.lanes import INDEX, LAYOUTS
        for stage in ((39, 19), (40, 2)):
            bounds = LAYOUTS[INDEX[(*stage, 1)]][0]
            for delay, lands in ((0, False), (43, False), (44, True)):
                events = [("startup", 19000, delay, 1), ("p", 20117, 705, 1),
                          ("c", 23341, 2115, 1), ("p", 38276, 705, 1)]
                def lane(rows):
                    return Motion(500, 20000, 0, CENTERS[stage], RUSHES[stage][2],
                                  stops=tuple(pauses(rows, 19000)), bounds=bounds)
                before = lane(events)
                self.assertEqual(before.target(39380) > bounds[0], lands)
                after = lane(events + [("c", 39380, 2115, 1)])
                self.assertAlmostEqual(after.rush_exit_ms() - before.rush_exit_ms(),
                                       2115 if lands else 0)

    def test_compact_breakthrough_opener(self):
        import json
        from engine.classes import fp_mage
        from engine.common.rush_replay import compact_opener
        profile = json.loads(Path(__file__).with_name("fp_mage_owner_breakthrough_40_2_inputs.json").read_text())
        def run(plan):
            return fp_mage.model(dict(profile, timeline_hold=plan, _probe=True))
        plan = compact_opener(run)
        from engine.common.rush_replay import opener_with_holds
        mixed = opener_with_holds(run, plan, ((52030, 0, 3000), (53030, 1, 37807), (54060, 0, 11500)))
        self.assertIn((53030, 1, 37807), mixed)
        self.assertIn((54060, 0, 11500), mixed)
        self.assertNotIn((52030, 0, 3000), mixed)
        model = fp_mage.model(dict(profile, timeline_hold=plan))
        timeline = model.content.timeline
        self.assertEqual(tuple(c.skill for c in timeline.casts[:6]), model.RUSH_OPENER)
        player = [at for source, at, *_ in model.event_info["stun_events"] if source == "Player"]
        self.assertEqual(len(player), 2)
        self.assertTrue(all(timeline.motion.split <= at < timeline.motion.rush_exit_ms() for at in player))

    def test_late_basics_use_damage_areas(self):
        from engine.data.rush_hp import AREAS
        from engine.common.timeline import PLAYERS
        for job, kit in PLAYERS.items():
            self.assertIn([a["id"] for a in kit if a["basic"]][-1], AREAS, job)
        self.assertEqual(AREAS[134010], (5200, 100))
        self.assertEqual(AREAS[44010], (5000, 1000))

    def test_health_inputs(self):
        from engine.data.rush_hp import BOSS_HP
        self.assertEqual(STAGES.keys(), BOSS_HP.keys())
        self.assertEqual(STAGES[20, 2][2], 20 * 2214903909470 / 1000)
        self.assertEqual(BOSS_HP[20, 2], 20 * 16611779321025 / 1000)
        for stage, hp in BOSS_HP.items():
            self.assertGreater(hp, max(STAGES[stage][1:]))

    def test_waves(self):
        self.assertEqual(len(STAGES), 418)
        for ch, part in STAGES:
            content = SimpleNamespace(content_type="Breakthrough", chapter=ch, stage=part)
            motion = estimate(content, [dict(id=54010, basic=True)], END, [], [])
            self.assertTrue(motion.bounds)
            hp = population(motion, (ch, part))
            self.assertEqual(len(hp), 57)
            self.assertEqual(len(set(hp)), 3)
            self.assertTrue(all(h > 0 for h in hp))
            self.assertEqual([s.born for s in motion.slots], [i//3*1000 for i in range(57)])

    def test_assassin_mark_range_random_cap_and_consumption(self):
        # Two candidates for one mark. Neither repeated hits nor a third
        # monster outside the radius should receive more damage.
        frames = {at: [(0, 0), (4000, 1), (4001, 2)] for at in (2000, 2100, 2200, 4000, END)}
        hits = [Attack(t, "basic", 1, 3, None) for t in (2100, 2200)]
        spec = (("basic",), 0., 10000, 0., 5000, lambda row, at: 10, (2000, 1, 4000))
        result = simulate([7, 7, 7], frames, -5, hits, "basic", venom=spec)
        self.assertEqual(result["deaths_ms"], [2200, 2200, None])
        self.assertEqual(result["rows"]["MARK_OF_ASSASSIN"][3], 10)

    def test_venom_weakness_depends_on_victim_and_expiry(self):
        from engine.common.venom import LaneVenom
        lane = LaneVenom(("basic",), .6, 10000, .2, END, lambda *_: 1,
                         weakness={None: 15/115, "bonus": 15/150})
        self.assertAlmostEqual(lane.multiplier("basic", 0, 0), 100/115)
        list(lane.contacts(0, {"basic": [(0,)]}, lambda _: None))
        self.assertAlmostEqual(lane.multiplier("basic", 100, 0), 109/115)
        self.assertAlmostEqual(lane.multiplier("bonus", 100, 0), 144/150)
        self.assertAlmostEqual(lane.multiplier("basic", 100, 1), 100/115)
        self.assertEqual(lane.multiplier("TOXIC_VENOM", 100, 0), 1)
        self.assertAlmostEqual(lane.multiplier("basic", 10000, 0), 100/115)

    def test_meso_keeps_selected_identity_until_fire(self):
        key = "MESO_EXPLOSION"
        spec = (1., 1, {(key, 1000): (-1, 400)})
        frames = {t: [(0, 0), (5, 1)] for t in (0, 400, 600)}
        frames[1000] = frames[END] = [(5, 1), (9000, 0)]
        hits = [Attack(0, "CRUEL_STAB", 1, 1, (10, 10)),
                Attack(1000, key, 100, 10, (4000, 4000))]
        def replay(extra):
            return simulate([50, 500], frames, -5, hits + extra, "CRUEL_STAB", pocket=spec)
        # Selected leader moved out of range. No new range check at impact.
        self.assertEqual(replay([])["rows"][key][2], 49.)
        # If it dies instead, the other enemy cannot inherit its share.
        self.assertEqual(replay([Attack(600, "OTHER", 60, 1, (10, 10))])["rows"][key][3], 0.)

    def test_meso_cannot_pick_up_a_boss_spawned_during_windup(self):
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000), split=SPAWN, target=lambda at: 0)
        key = "MESO_EXPLOSION"
        for start, expected in ((SPAWN-100, 0.), (SPAWN, .5)):
            fire = start + 600
            frames = {t: [(100, 0)] for t in (SPAWN-500, start, SPAWN, fire)}
            hits = [Attack(SPAWN-500, "CRUEL_STAB", 1, 1, (500, 500)),
                    Attack(fire, key, 10, 10, (4000, 4000), 50)]
            spec = (1., 1, {(key, fire): (-1, start)})
            result = simulate([100], frames, -5000, hits, "CRUEL_STAB",
                              motion=motion, boss_hp=100, pocket=spec)["outcome"]
            self.assertEqual(result["boss_fraction"], expected)
            self.assertEqual(result["boss_hits"]["attack"], int(bool(expected)))

    def test_pocket_victim_shares_and_spend_boundary(self):
        from engine.rotations.shadower import LanePocket
        spends = {("MESO_EXPLOSION", 1000): (-1, 400), ("BLOOD_MONEY", 1200): (-1, 400),
                  ("MESO_EXPLOSION", 12000): (1000, 11400)}
        pocket = LanePocket((.5, 2, spends))
        pocket.contact(0, 2)  # .75
        pocket.contact(200, 1)  # .5
        pocket.contact(500, 1)  # after spend, even though damage is not yet visible
        self.assertEqual(pocket.shares("MESO_EXPLOSION", 1000)[:2], (.875, .375))
        self.assertEqual(pocket.shares("BLOOD_MONEY", 1200)[:4], (.53125, .53125, .203125, .203125))
        self.assertEqual(pocket.shares("MESO_EXPLOSION", 12000)[:2], (0., 0.))

    def test_finisher_uses_only_spent_bloody_charges(self):
        from engine.rotations.shadower import LanePocket
        spends = {("MESO_EXPLOSION", 1000): (-1, 400), ("MESO_EXPLOSION", 2100): (1000, 1500)}
        pocket = LanePocket((.5, 1, spends, {2000: 1.5}))
        pocket.contact(0, 1)
        pocket.contact(1000, 1)
        pocket.contact(1750, 3)
        # Two chances of .5 Meso times .5 Bloody. No spend for the last attack.
        self.assertAlmostEqual(pocket.finisher_ratio(2000), (2 - .75**2) / 1.5)

    def test_extra_basic_target_changes_meso_roll(self):
        spec = (.5, 1, {("MESO_EXPLOSION", 1000): (-1, 400)})
        frames = {t: [(0, 0), (5, 1)] for t in (0, 400, 1000, END)}
        hits = [Attack(0, "CRUEL_STAB", 1, 1, (10, 10)), Attack(1000, "MESO_EXPLOSION", 100, 10, (4000, 4000))]
        def damage(extra):
            return simulate([500, 500], frames, -5, hits, "CRUEL_STAB", extra, pocket=spec)["rows"]["MESO_EXPLOSION"][3]
        self.assertEqual(damage(0), 50.)
        self.assertEqual(damage(1), 75.)

    def test_survivor_venom_does_not_transfer_to_boss(self):
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000), split=SPAWN, target=lambda at: 0)
        frames = {at: [(-50, 0)] for at in (SPAWN-500, SPAWN, SPAWN+500, SPAWN+600, SPAWN+1000, SPAWN+1600, SPAWN+2000)}
        # First hit poisons the survivor. The next hit reaches it again,
        # then its tick kills it. The boss is first hit at +600.
        hits = [Attack(t, "basic", 10, 1, (500, 500), 20) for t in (SPAWN-500, SPAWN, SPAWN+600)]
        spec = (("basic",), .5, 1000, .2, SPAWN+2000, lambda *_: 10, None, None,
                lambda *_: 30, {None: .1})
        r = simulate([25], frames, -5000, hits, "basic", motion=motion, boss_hp=100, venom=spec)
        self.assertEqual(r["deaths_ms"], [SPAWN+500])
        self.assertEqual(r["outcome"]["boss_first_ms"], SPAWN+600)
        # 18 on the fresh boss and half of one 30-damage tick.
        self.assertAlmostEqual(r["outcome"]["boss_fraction"], .33)

    def test_mark_timer_shares_cap_with_boss(self):
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000), split=SPAWN, target=lambda at: 0)
        frames = {at: [(-50, 0)] for at in (SPAWN, SPAWN+100, SPAWN+500)}
        hits = [Attack(SPAWN+100, "basic", 1, 2, (500, 500), 10)]
        spec = (("basic",), 0., 1000, 0., SPAWN+500, lambda *_: 10, (SPAWN, 1, 4000),
                None, lambda *_: 40)
        r = simulate([100], frames, -5000, hits, "basic", motion=motion, boss_hp=100, venom=spec)
        self.assertAlmostEqual(r["outcome"]["boss_fraction"], .30)
        self.assertAlmostEqual(r["outcome"]["normal_fraction"], .06)

    def test_lane_venom_tracks_actual_contacts(self):
        from engine.common.venom import LaneVenom
        lane = LaneVenom(("basic",), .5, 2000, .2, 4000, lambda row, at: 10)
        def step(at, *victims):
            events = lane.contacts(at, {"basic": [victims]}, lambda _: None)
            return {key: dict(targets) for key, _, targets in events}
        self.assertEqual(step(0, 0), {})
        self.assertEqual(step(500, 1), {})
        self.assertEqual(step(1000, 0), {"VENOM": {0: .5}, "TOXIC_VENOM": {0: .1}})
        self.assertEqual(step(1500), {"VENOM": {1: .5}})
        # The first application expires, but the reattempt at 1000 has mass .25.
        self.assertEqual(step(2000, 0), {"VENOM": {0: .75}, "TOXIC_VENOM": {0: .05}})
        self.assertEqual(step(4000, 0), {})

    def test_dead_monster_venom_never_moves_to_next_leader(self):
        frames = {t: [(1, 0), (2, 1)] for t in (0, 500, 1000, 1500, END)}
        hits = [Attack(0, "basic", 10, 1, None), Attack(500, "basic", 10, 1, None)]
        spec = (("basic",), 1., 1000, 1., END, lambda row, at: 10)
        result = simulate([10, 20], frames, -5, hits, "basic", venom=spec)
        self.assertEqual(result["deaths_ms"], [0, 1500])
        self.assertNotIn("TOXIC_VENOM", result["rows"])

    def test_marks_follow_real_victims(self):
        # Slot one overtakes zero, then dies. Returning to zero must
        # consume its existing mark, with the extra hit landing at 2600.
        tracks = {t: [(1, 1), (2, 0)] if t == 1000 else [(1, 0), (2, 1)]
                  for t in (0, 1000, 2000, 2600, END)}
        shots = [Attack(t, "shot", 10, 1, None, mark=(600, 1.5)) for t in (0, 1000, 2000)]
        result = simulate([35, 10], tracks, -5, shots, "basic")
        self.assertEqual(result["deaths_ms"], [2600, 1000])

    def test_delayed_mark_cannot_transfer_after_kill(self):
        tracks = {t: [(1, 0), (2, 1)] for t in (0, 1000, 1600, END)}
        shots = [Attack(t, "shot", 10, 1, None, reserved=((0, 1.),), mark=(600, 1.5))
                 for t in (0, 1000)]
        result = simulate([20, 10], tracks, -5, shots, "basic")
        self.assertEqual(result["deaths_ms"], [1000, None])

    def test_priority_overtaking_overkill_and_wall(self):
        tracks = {0: [(2, 0), (3, 1)], 100: [(0, 1), (1, 0)], SPAWN: [(-5, 0)], END: []}
        hits = [Attack(0, "a", 2, 1, None), Attack(100, "a", 20, 1, None)]
        result = simulate([8, 10], tracks, -5, hits, "a")
        self.assertEqual(result["deaths_ms"], [None, 100])
        self.assertEqual(result["escaped"], 1)
        self.assertEqual(result["rows"]["a"], [2, 2, 12, 22])

    def test_area_moves_inside_and_keeps_first(self):
        tracks = {0: [(0, 0), (4, 1), (8, 2), (10, 3)], SPAWN: [], END: []}
        attacks = [Attack(0, "basic", 10, 2, (4, 4))]
        def run(extra):
            return simulate([1]*4, tracks, -10, attacks, "basic", extra)
        self.assertEqual(run(0)["deaths_ms"], [0, 0, None, None])
        self.assertEqual(run(1)["deaths_ms"], [0, 0, 0, None])
        self.assertEqual(run(9)["killed"], 3)

    def test_companion_uses_selected_summon_once(self):
        from engine.classes import fp_mage
        from engine.common.companion import COMPANIONS_ORDER
        for choice in COMPANIONS_ORDER:
            m = fp_mage.model(dict(fp_mage.defaults("Breakthrough"), chapter_stage="39-2",
                                   level=150, timeline_hold=(), timeline_summon=6,
                                   companion_choice=choice, companion_level=4, _no_sweet_spot=True))
            self.assertTrue(m.pack_ally, choice)
            self.assertTrue(all(6000 <= at < END for at, _, _, _ in m.pack_ally))
            damage = sum(v * n for _, v, n, _ in m.pack_ally)
            self.assertLessEqual(damage, m.companion_result["dmg_n"] * 1.000001)
            self.assertNotIn("pack_ally", m.comp_host)

    def test_same_frame_and_boss_handoff(self):
        # The second impact in the same frame must retarget after a kill.
        # Without a motion model the replay only places the player before the spawn (with one he keeps aiming at the leader afterwards: the survivors stay the target).
        tracks = {1000: [(0, 0), (1, 1), (2, 2)], SPAWN: [(-2, 2)], END: [(-3, 2)]}
        hit = Attack(1000, "basic", 1, 1, (2, 0))
        result = simulate([1, 1, 1], tracks, -10, [hit, hit, Attack(SPAWN, "basic", 1, 1, (2, 0))], "basic")
        self.assertEqual(result["deaths_ms"], [1000, 1000, None])
        self.assertEqual(result["killed_at_spawn"], 2)
        self.assertEqual(result["rows"]["basic"][1], 2)

    def test_extra_target_can_save_a_monster_from_reaching_exit(self):
        tracks = {0: [(0, 0), (1, 1)], SPAWN: [(-1, 1)], END: []}
        hits = [Attack(0, "basic", 2, 1, (1, 0))]
        cases = [simulate([1, 1], tracks, -1, hits, "basic", i) for i in range(3)]
        self.assertEqual([r["escaped"] for r in cases], [1, 0, 0])
        self.assertEqual([r["removed_fraction"] for r in cases], [.5, 1, 1])

    def test_run_budget(self):
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000))
        def run(haste):
            return simulate([1], {1000: [(2300, 0)]}, -5000,
                            [Attack(1000, "a", 1, 1, (100, 0))], "a", motion=motion, haste=haste)
        self.assertEqual(run(())["killed"], 0)
        self.assertEqual(run([(0, 1000, .1)])["killed"], 1)

    def test_movement_sources(self):
        from engine.data.rush_hp import RUN_BUFFS, RUN_PASSIVES, WALK_LOCKS
        from engine.common.rush_replay import movement_windows, walk
        self.assertEqual(len(RUN_BUFFS), 2)
        self.assertEqual(set(RUN_PASSIVES), set(CLASSES))
        t = SimpleNamespace(job="hero", casts=[SimpleNamespace(skill=WALK_LOCKS[0], start=0, release=500)],
                            effects={("AttackSpeed", next(iter(RUN_BUFFS))): [(0, 1000, 15)]}, moves=())
        model = SimpleNamespace(content=SimpleNamespace(timeline=t), level=24,
                                sl=SimpleNamespace(input_level=lambda step: 1))
        self.assertAlmostEqual(walk(0, 9000, 0, 1000, t, movement_windows(model)), 1250)

    def test_delayed_trigger_keeps_original_victims(self):
        tracks = {0: [(0, 0), (10, 1)], 1000: [(0, 0), (10, 1), (20, 2)]}
        hits = [Attack(0, "source", 1, 2, None)]
        rolls = [(0, "source", .5, 1000, Attack(1000, "proc", 40, 1, None))]
        result = simulate([1, 11, 1], tracks, -1, hits, "source", triggers=rolls, bound={"proc"})
        # The first roll was on a target killed by the source. The second
        # has .5 * .5 probability. A new arrival cannot inherit either.
        self.assertEqual(result["deaths_ms"], [0, 1000, None])
        self.assertAlmostEqual(result["rows"]["proc"][2], 10)

    def test_reserved_projectile_does_not_hit_replacements(self):
        tracks = {0: [(0, 0), (10, 1)], 50: [(0, 0), (10, 1)],
                  100: [(0, 0), (1, 2), (10, 1)]}
        hits = [Attack(100, "basic", 10, 1, None, release=0), Attack(50, "other", 10, 1, None)]
        for extra, deaths in [(0, [50, None, None]), (1, [50, 100, None])]:
            result = simulate([10]*3, tracks, -100, hits, "basic", extra)
            self.assertEqual(result["deaths_ms"], deaths)
            self.assertEqual(result["rows"]["basic"][1], extra)

    def test_individual_arrivals_and_proc_clock(self):
        motion = SimpleNamespace(moves=(), slots=[], bounds=(-5000, 5000))
        tracks = {0: [(0, 0), (1234, 1)], 999: []}
        hit = Attack(200, "basic", 1, 2, (2000, 0), release=0, per_metre=100, fixed=10)
        rolls = [(200, "basic", 1, 100, Attack(250, "proc", 9, 1, None))]
        result = simulate([10, 10], tracks, -5000, [hit], "basic", motion=motion,
                          triggers=rolls, bound={"proc"})
        self.assertEqual(result["deaths_ms"], [60, 183])
        self.assertEqual(result["rows"]["basic"][:2], [1, 2])

    def test_live_rolls_and_cooldown(self):
        hits = [Attack(t, "a", 1, 1, None) for t in [0, 100]]
        rolls = [(h.at, "a", .5, 200, Attack(h.at, "proc", 10, 1, None)) for h in hits]
        def damage(extra):
            return simulate([100, 100], {h.at: [(0, 0), (1, 1)] for h in hits}, -5,
                            hits, "a", extra, triggers=rolls)["rows"]["proc"][3]
        self.assertEqual(damage(0), 7.5)
        self.assertEqual(damage(1), 9.375)

    def test_survivors_are_hit_first_and_the_boss_only_through_the_area(self):
        """Owner, 2026-12-24: after the spawn the player keeps hitting the line; the boss is one more unit of it (ordered by position) and is hit by an ordinary attack only when its area covers him and
        his place in the line is within the target cap.  (Before: 'the boss has first claim on a target slot'.)"""
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000), split=SPAWN, target=lambda at: 0)
        def run(cap, x, area=(500, 500), jumpers=frozenset()):
            hit = Attack(SPAWN, "a", 10, cap, area, 100)
            return simulate([10], {SPAWN: [(x, 0)]}, -5000, [hit], "a", motion=motion, boss_hp=100, jumpers=jumpers)["outcome"]
        self.assertIsNone(run(1, -100)["boss_death_ms"])                         # the survivor ahead of him takes the only slot
        self.assertEqual((run(1, -100)["killed"], run(1, -100)["cleared"]), (1, False))
        self.assertEqual(run(2, -100)["clear_ms"], SPAWN)                        # two slots: both, he is hit as a splash
        self.assertEqual(run(2, -100)["boss_first_ms"], SPAWN)
        self.assertIsNone(run(2, -501)["boss_death_ms"])                         # the area follows the leader: he is out of it
        self.assertTrue(run(2, -499, (500, 0))["cleared"])                       # a one-sided area faces the leader: he is in it
        self.assertIsNone(run(2, -1001)["boss_death_ms"])
        self.assertEqual(run(2, -5000)["boss_death_ms"], SPAWN)                  # nobody alive ahead of him (the pack reached the exit): the attack is aimed at the boss
        self.assertFalse(run(2, -5000)["cleared"])                               # ... and one escape fails the run
        self.assertEqual((run(1, 100)["boss_death_ms"], run(1, 100)["killed"]), (SPAWN, 0))     # a survivor BEHIND him: he is first in the line
        self.assertEqual(run(2, 100)["clear_ms"], SPAWN)
        # an area that is not known: the line only - he is hit when no normal is ahead of him
        self.assertEqual((run(1, -100, None)["boss_death_ms"], run(1, -100, None)["killed"]), (None, 1))
        self.assertEqual((run(1, 100, None)["boss_death_ms"], run(1, 100, None)["killed"]), (SPAWN, 0))

    def test_a_stun_skill_jumps_to_the_boss_and_comes_back_at_once(self):
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000), split=SPAWN, target=lambda at: 0)
        hits = [Attack(SPAWN, "stun", 10, 2, (500, 500), 100), Attack(SPAWN + 100, "a", 10, 1, (500, 500), 0)]
        tracks = {SPAWN: [(-1800, 0), (-100, 1), (50, 2)], SPAWN + 100: [(-1800, 0), (-100, 1), (50, 2)]}
        plain = simulate([10, 10, 10], tracks, -5000, hits, "a", motion=motion, boss_hp=100)
        jump = simulate([10, 10, 10], tracks, -5000, hits, "a", motion=motion, boss_hp=100, jumpers=frozenset({"stun"}))
        self.assertIsNone(plain["outcome"]["boss_death_ms"])                    # aimed at the leader 1800 mm away: the boss and the normals near him are out of its area
        self.assertEqual(plain["deaths_ms"], [SPAWN, None, None])
        self.assertEqual(jump["outcome"]["boss_death_ms"], SPAWN)               # the jump: the boss and the nearest normal around him, whatever the line
        self.assertEqual(jump["outcome"]["boss_hits"]["stun"], 1)
        self.assertEqual(jump["deaths_ms"], [SPAWN + 100, None, SPAWN])         # the nearest normal to him (+50, not -100) died with the jump; the next ordinary attack still goes to the leader
        self.assertEqual(jump["rows"]["a"][1], 1)
        # an area that is not known: the boss alone
        unknown = simulate([10], {SPAWN: [(-100, 0)]}, -5000, [Attack(SPAWN, "stun", 10, 3, None, 100)], "a", motion=motion, boss_hp=100, jumpers=frozenset({"stun"}))
        self.assertEqual((unknown["outcome"]["boss_death_ms"], unknown["deaths_ms"]), (SPAWN, [None]))

    def test_the_first_boss_contact_is_an_outcome_of_how_fast_the_normals_ahead_die(self):
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000), split=SPAWN, target=lambda at: 0)
        def first(n):
            xs = [-1800, -1700, -1600][:n]
            times = [SPAWN + 100 * k for k in range(14)]
            tracks = {at: [(x, i) for i, x in enumerate(xs)] for at in times + [END]}
            hits = [Attack(at, "a", 10, 1, (500, 500), 40) for at in times]
            return simulate([10] * n, tracks, -5000, hits, "a", motion=motion, boss_hp=1000)["outcome"]
        three, two, one = first(3), first(2), first(1)
        self.assertEqual((three["boss_first_ms"], two["boss_first_ms"], one["boss_first_ms"]), (19800, 19700, 19700))     # fewer normals ahead: he is reached sooner (the walk to him takes time)
        self.assertGreater(three["boss_first_ms"], SPAWN + 300)                 # not a fixed estimate: nothing hit him while three normals stood between
        self.assertEqual(three["boss_hits"], dict(attack=6, stun=0, ally=0, field=0))

    def test_the_companion_hits_the_line_and_the_boss_only_when_no_normal_is_ahead(self):
        motion = SimpleNamespace(moves=(), bounds=(-5000, 5000), split=SPAWN, target=lambda at: 0)
        def run(xs, cap=3):
            tracks = {SPAWN: [(x, i) for i, x in enumerate(xs)], END: [(x, i) for i, x in enumerate(xs)]}
            return simulate([100] * len(xs), tracks, -5000, [Attack(SPAWN, "COMPANION", 10, cap, None, 100)], "a", motion=motion, boss_hp=1000)
        ahead, first, middle = run([-300, -200]), run([200, 300]), run([-300, 300, 400])
        self.assertEqual([r["outcome"]["boss_hits"]["ally"] for r in (ahead, first, middle)], [0, 1, 0])
        self.assertEqual(ahead["rows"]["COMPANION"][1], 2)                       # the line first: both normals ahead of him are hit
        self.assertEqual(first["rows"]["COMPANION"][1], 2)                       # he is first: him and the normals behind him (cap 3)
        self.assertEqual(middle["rows"]["COMPANION"][1], 3)                      # a normal is ahead of him: he is skipped and the cap goes on down the line (the normals behind him)

    def test_clear_preference(self):
        from engine.common.rush_replay import fastest_clear
        times = {"weighted": None, "plain": 24000, "held": 23000, "tie": 23000}
        def evaluate(plan):
            return dict(cleared=times[plan] is not None, clear_ms=times[plan])
        self.assertEqual(fastest_clear(list(times), evaluate), "held")
        self.assertEqual(fastest_clear(["weighted", "plain"], lambda p: None), "weighted")

    def test_clears_within_the_tie_margin_are_decided_by_the_weighted_objective(self):
        """Owner 2026-12-24 (250 ms): clears within CLEAR_TIE_MS of the earliest one are tied and the weighted objective decides; a clearly faster clear still wins."""
        from engine.common.rush_replay import fastest_clear, CLEAR_TIE_MS
        self.assertEqual(CLEAR_TIE_MS, 250)
        evaluated = []
        def case(ms, objective=None, cleared=True):
            out = dict(cleared=cleared, clear_ms=ms if cleared else None, boss_death_ms=None)
            if objective is not None:
                out["objective"] = lambda: evaluated.append(objective) or objective
            return out
        # the owner's 32-2 numbers: both plans clear, the replay's plan 6 ms earlier but 2.7 % lower by the weighted objective: the weighted winner is kept, in either list order
        plans = {"weighted": case(19476, 1.1773), "replay": case(19470, 1.1453)}
        self.assertEqual(fastest_clear(["weighted", "replay"], plans.__getitem__), "weighted")
        self.assertEqual(fastest_clear(["replay", "weighted"], plans.__getitem__), "weighted")
        # a clearly faster clear (more than 250 ms) still wins, whatever the objective says
        plans = {"slow": case(19800, 1.30), "fast": case(19470, 1.10)}
        self.assertEqual(fastest_clear(["slow", "fast"], plans.__getitem__), "fast")
        # exactly at the margin is a tie, one millisecond past it is not
        plans = {"a": case(19470, 1.10), "b": case(19470 + CLEAR_TIE_MS, 1.30)}
        self.assertEqual(fastest_clear(["a", "b"], plans.__getitem__), "b")
        plans = {"a": case(19470, 1.10), "b": case(19470 + CLEAR_TIE_MS + 1, 1.30)}
        self.assertEqual(fastest_clear(["a", "b"], plans.__getitem__), "a")
        # three plans in the tie: the highest objective; an equal objective keeps the earlier candidate; a plan that does not clear never joins
        plans = {"p": case(20000, 1.20), "q": case(20100, 1.25), "r": case(20200, 1.25), "no": case(None, 9.0, cleared=False)}
        self.assertEqual(fastest_clear(["p", "q", "r", "no"], plans.__getitem__), "q")
        self.assertEqual(fastest_clear(["no", "r", "q", "p"], plans.__getitem__), "r")
        # the objective is only evaluated for the tied plans (lazy) and the answer is deterministic
        evaluated.clear()
        plans = {"x": case(19000, 1.0), "y": case(19100, 1.1), "z": case(25000, 5.0)}
        first = fastest_clear(["x", "y", "z"], plans.__getitem__)
        self.assertEqual((first, sorted(evaluated)), ("y", [1.0, 1.1]))
        self.assertEqual(fastest_clear(["x", "y", "z"], plans.__getitem__), first)
        # results without an objective keep the plain earliest clear
        plans = {"slow": dict(cleared=True, clear_ms=19470 + 100), "fast": dict(cleared=True, clear_ms=19470)}
        self.assertEqual(fastest_clear(["slow", "fast"], plans.__getitem__), "fast")

    def test_improve_remaining_objective(self):
        from engine.common.rush_replay import fastest_clear
        def outcome(boss, normals):
            return dict(cleared=False, boss_death_ms=25000 if boss == 1 else None,
                        killed=normals, escaped=57-normals, normal_fraction=normals/57, boss_fraction=boss)
        cases = [outcome(1, 52), outcome(1, 55), outcome(.95, 57), outcome(.80, 57)]
        self.assertEqual(fastest_clear([0, 1, 2], cases.__getitem__), 1)
        self.assertEqual(fastest_clear([3, 1, 2], cases.__getitem__), 2)
        cases = [outcome(.72, 40), outcome(.71, 47), outcome(.75, 45)]
        self.assertEqual(fastest_clear([0, 1], cases.__getitem__), 0)
        self.assertEqual(fastest_clear([0, 1, 2], cases.__getitem__), 2)

    def test_conditional_procs_without_contacts(self):
        from engine.common.passive import revised_hits
        for job in ("bishop", "night_walker", "wind_archer"):
            module = import_module("engine.classes." + job)
            model = module.model(dict(module.defaults("Breakthrough"), chapter_stage="20-2",
                                      level=150, timeline_hold=(), _no_sweet_spot=True))
            observed = {(at, key): 0 for key, (_, hits) in model.pack_samples.items() for at, _ in hits}
            self.assertTrue(model.pack_conditional)
            for key, revised in revised_hits(model, observed):
                self.assertLess(sum(w for _, w in revised), sum(w for _, w in model.pack_samples[key][1]))
                # Omen still grants bats independently of attack rolls.
                self.assertEqual(bool(revised), job == "night_walker")

    def test_distance_skill_without_lane(self):
        from engine.classes import marksman
        for stage in (None, "1-2"):
            model = marksman.model(dict(marksman.defaults("Breakthrough"), chapter_stage=stage,
                                        level=150, timeline_hold=(), _no_sweet_spot=True))
            self.assertNotIn("rush_replay", model.result()["timeline"])

    def test_mist_shared_clock_and_separate_expiry(self):
        from engine.common.mist import Mist
        for level, limit, cooldown in [(103, 2, 4000), (108, 3, 3000), (122, 3, 3000)]:
            mist = Mist(level, (), None)
            due = set()
            mist.place(0, 0, due.add)
            mist.deaths(1, [2701], due.add)
            self.assertEqual(due, {19800})
            for j in range(limit + 1):
                at = 10 + j * cooldown
                mist.deaths(at, [2700, 0], due.add)
                mist.deaths(at+1, [0], due.add)
                self.assertNotIn(at+101, due)
                hits = list(mist.fire(at+100, [(0, 1)], None))
                self.assertEqual(hits, [(at+600, [1])] if j < limit else [])
            self.assertEqual(list(mist.fire(19800, [], 0)), [(20300, [-1])])

    def test_mist_field_replacement_and_overlap(self):
        from engine.common.mist import Mist
        for level, count in [(117, 1), (118, 2)]:
            m = Mist(level, (), None)
            due = set()
            m.place(0, 0, due.add)
            m.place(100, 6000, due.add)
            m.deaths(200, [6000], due.add)
            hits = list(m.fire(300, [(0, 1), (6000, 2)], None))
            self.assertEqual(hits, [(800, [1]), (800, [2])][-count:])
            self.assertEqual(len(list(m.fire(19800, [(0, 1)], None))), count-1)

    def test_mist_empty_fire_spends_cooldown_but_preserves_charge(self):
        from engine.common.mist import Mist
        mist = Mist(108, (), None)
        due = set()
        mist.place(0, 0, due.add)
        mist.deaths(1, [0], due.add)
        self.assertFalse(list(mist.fire(101, [], None)))
        mist.deaths(500, [0], due.add)
        self.assertNotIn(600, due)
        for i in range(1, 4):
            at = 1 + i * 3000
            mist.deaths(at, [0], due.add)
            targets = list(mist.fire(at + 100, [(0, j) for j in range(12)], 100))
            self.assertEqual(targets, [(at + 600, [-1, *range(9)])])

    def test_mist_reserves_living_victims_and_hits_boss_once(self):
        motion = SimpleNamespace(moves=(), slots=[], bounds=(-5000, 5000),
                                 split=SPAWN, target=lambda at: 0)
        tracks = {0: [(0, 0)], 100: [(0, 1), (100, 2)], 200: [(0, 1), (100, 2)],
                  600: [(0, 1), (100, 2), (110, 3)], SPAWN: [], 19800: [], 20300: [], 21000: []}
        attacks = [Attack(0, "a", 1, 1, None), Attack(200, "a", 1, 1, None)]
        result = simulate([1, 1, 10, 10], tracks, -5000, attacks, "a", motion=motion,
                          boss_hp=100, mist_spec=(122, [0], lambda at, boss: 40 if boss else 10))
        self.assertEqual(result["deaths_ms"], [0, 200, 600, None])
        self.assertEqual(result["rows"]["MIST_ERUPTION"], [1, 1, 10, 10])
        self.assertAlmostEqual(result["outcome"]["boss_fraction"], .4)

    def test_mist_owner_replay_and_unlock(self):
        import json
        from engine.classes import fp_mage
        from engine.common.rush_replay import report
        preset = json.loads(Path(__file__).with_name("fp_mage_owner_breakthrough_inputs.json").read_text())
        preset.update(timeline_hold=(), _no_sweet_spot=True)
        model = fp_mage.model(preset)
        result = report(model)
        self.assertNotIn("Mist Eruption", result["omitted"])
        row = next(r for r in result["rows"] if r["key"] == "MIST_ERUPTION")
        self.assertTrue(row["area_known"])
        self.assertGreater(row["useful_damage"], 0)
        self.assertEqual(result, report(model))
        early = fp_mage.model(dict(preset, level=102))
        self.assertFalse(hasattr(early, "pack_mist"))
        self.assertNotIn("MIST_ERUPTION", [r["key"] for r in report(early)["rows"]])

    def test_chalice_fifth_kill_and_refresh(self):
        from engine.common.chalice import Clock
        clock = Clock(20)
        clock.kills.extend([1, 2, 3, 4])
        self.assertEqual(clock.chance(6000), 0)
        clock.kills.extend([6000, 7000, 8000])
        self.assertEqual(clock.chance(6000), 0)
        self.assertEqual(clock.chance(6001), 1)
        self.assertEqual(clock.chance(41999), 1)
        self.assertAlmostEqual(clock.chance(42000), 1-.98**2)
        self.assertAlmostEqual(clock.chance(43000), .02)
        self.assertEqual(clock.chance(44000), 0)
        self.assertAlmostEqual(clock.mean(0, 12000), .5)

    def test_chalice_snapshot_and_artifact_pricing(self):
        import json
        from engine.classes import fp_mage
        preset = json.loads(Path(__file__).with_name("fp_mage_owner_breakthrough_inputs.json").read_text())
        without = [a for a in preset["artifacts"] if a["key"] != "chalice"]
        for stage, expected in (("32-2", 1), ("39-19", 0), ("50-2", 0)):
            x = dict(preset, chapter_stage=stage, timeline_hold=(),
                     timeline_summon=6, _no_sweet_spot=True)
            model = fp_mage.model(x)
            plain = fp_mage.model(dict(x, artifacts=without))
            clock = model.event_info["chalice"]
            self.assertEqual(clock["snapshot"], expected)
            self.assertEqual(clock["duration_ms"], 37110)
            for k in ("dmg_n", "dmg_b"):
                self.assertAlmostEqual(model.companion_result[k] / plain.companion_result[k],
                                       1 + .18 * expected)
            block = fp_mage.model(dict(x, _sens={"want_comp_host": True}))
            self.assertAlmostEqual(block.total_dps/model.total_dps, 1)
            if stage == "50-2":
                self.assertIsNone(clock["first_ms"])
                self.assertAlmostEqual(model.total_dps/plain.total_dps, 1)
            else:
                self.assertGreater(model.total_dps, plain.total_dps)
                self.assertEqual(clock["first_ms"] < 6000, bool(expected))

    def test_all_classes(self):
        for job in CLASSES:
            module = import_module("engine.classes." + job)
            model = module.model(dict(module.defaults("Breakthrough"), chapter_stage="20-2",
                                      level=150, timeline_hold=(), _no_sweet_spot=True))
            score = model.total_dps
            replay = model.result()["timeline"]["rush_replay"]
            self.assertGreater(replay["outcome"]["boss_fraction"], 0, job)
            self.assertEqual(model.total_dps, score)
            self.assertEqual(replay["spawned"], 57)
            self.assertGreater(replay["basic_hits"], 0, job)
            self.assertLessEqual(replay["killed"] + replay["escaped"], 57)
            self.assertAlmostEqual(sum(r["hp_fraction"] for r in replay["rows"]), replay["removed_fraction"])


class WaveMemo(unittest.TestCase):
    """``engine/common/wave_memo.py``: the monster tracks of the replay are remembered across replays without changing a number."""

    @staticmethod
    def lane(pack_stuns=()):
        stage = SimpleNamespace(content_type="Breakthrough", chapter=39, stage=2)
        return estimate(stage, [dict(basic=True, id=134010)], 20000, [("player", 20000, 2000, 1)], list(pack_stuns))

    @staticmethod
    def original(motion, times):
        """The rows ``rush_replay.positions`` built before the memo: one ``Motion.position`` per slot."""
        tracks = {}
        for at in sorted(set(times) | {SPAWN, END}):
            tracks[at] = sorted((motion.position(t, at), t.slot) for t in motion.slots if t.born <= at)
        return tracks

    def setUp(self):
        from engine.common import wave_memo
        self.memo = wave_memo
        self.saved = wave_memo.MAX_STORES, wave_memo.MAX_ROWS
        wave_memo.clear()

    def tearDown(self):
        self.memo.MAX_STORES, self.memo.MAX_ROWS = self.saved
        self.memo.clear()

    def test_rows_are_bit_identical_to_motion_position_cold_and_warm(self):
        from engine.common.rush_replay import positions
        times = list(range(0, 21000, 125)) + [19000, 20000, 20001, 12345]
        for stuns in ((), (("companion", 7004, 4500, 1),), (("companion", 7004, 4500, .5), ("player", 3008, 1500, 1))):
            motion = self.lane(stuns)
            self.assertTrue(motion.slots)
            expected = self.original(motion, times)
            for _ in range(2):                                                            # cold, then from the memo
                got = positions(motion, times)
                self.assertEqual(got, expected)
                for at, row in expected.items():
                    self.assertEqual([type(x) for x, _ in got[at]], [type(x) for x, _ in row])
        self.assertGreater(self.memo.rows(), 0)

    def test_geometry_is_shared_between_motions_with_the_same_waves_and_pack_stops_only(self):
        from engine.common.rush_replay import positions
        a, b, c = self.lane(), self.lane(), self.lane((("companion", 7004, 4500, 1),))
        self.assertIsNot(a, b)
        positions(a, [1000, 2000])
        rows = self.memo.rows()
        positions(b, [1000, 2000])                                                         # the same geometry: nothing new is remembered
        self.assertEqual(self.memo.rows(), rows)
        positions(c, [1000, 2000])                                                         # another pack stop: another geometry
        self.assertGreater(self.memo.rows(), rows)
        self.assertEqual(len(self.memo._STORES), 2)
        self.assertEqual(positions(c, [1000, 2000]), self.original(c, [1000, 2000]))

    def test_memory_is_bounded_and_results_stay_exact_after_eviction(self):
        from engine.common.rush_replay import positions
        self.memo.MAX_STORES, self.memo.MAX_ROWS = 3, 300
        times = list(range(0, 20000, 100))
        motions = [self.lane((("companion", 3000 + 100 * i, 4500, 1),)) for i in range(8)]
        for motion in motions * 2:
            self.assertEqual(positions(motion, times), self.original(motion, times))
            self.assertLessEqual(len(self.memo._STORES), 3)
            self.assertLessEqual(self.memo.rows(), 300 + len(times) + 2)                    # (the store being filled may overshoot by its own rows; it is evicted by the next lookup)

    def test_concurrent_replays_agree(self):
        from concurrent.futures import ThreadPoolExecutor
        from engine.common.rush_replay import positions
        motion = self.lane((("companion", 7004, 4500, 1),))
        times = list(range(0, 21000, 50))
        expected = self.original(motion, times)
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: positions(motion, times), range(16)))
        self.assertTrue(all(r == expected for r in results))


if __name__ == "__main__":
    unittest.main()
