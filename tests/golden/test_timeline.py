import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.timeline import Timeline, PLAYERS


class TimelineTests(unittest.TestCase):
    def test_ignite_excludes_meteor_dot(self):
        from unittest.mock import patch
        from engine.classes import fp_mage
        profile = dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Average")
        original = fp_mage._Model.q_roll
        with patch.object(fp_mage._Model, "q_roll", autospec=True, side_effect=original) as roll:
            fp_mage.compute(profile)
            self.assertIn("METEOR_PROC", [c.args[2] for c in roll.call_args_list])
            roll.reset_mock()
            fp_mage.compute(dict(profile, timeline_mode="Buffs first"))
            sources = {c.args[2] for c in roll.call_args_list if c.args[1] == .5}
            self.assertNotIn("METEOR_PROC", sources)
            self.assertTrue({"METEOR_SHOWER_BURST", "IFRIT"} <= sources)

    def test_majestic_presence(self):
        from engine.classes import corsair
        from engine.common.passive import final_attack
        profile = dict(corsair.defaults("World Boss"), timeline_mode="Buffs first")
        key = "MAJESTIC_PRESENCE"
        self.assertNotIn(key, corsair.compute(dict(profile, level=119))["timeline"]["expected_procs"])
        model = corsair._Model(dict(profile, level=120))
        self.assertEqual(set(model.timed_passives), {key, "NAUTILUS_FINAL_ATTACK"})
        spec = model.timed_passives[key]
        self.assertEqual(set(spec["sources"]), {"EIGHT_LEGS_EASTON", "BRAIN_SCRAMBLER", "RAPID_FIRE"})
        actions = {"BRAIN_SCRAMBLER": {"id": 124020}, "RAPID_FIRE": {"id": 124040}}
        # Two lines make one roll at 500 ms. The next event is 500 ms later.
        _, _, hits = final_attack(actions, {124020: [0], 124040: [1000]}, 0, 1500, 1500, lambda _: 1, **spec)
        self.assertAlmostEqual(hits["boss"], .5)
        _, _, hits = final_attack(actions, {124020: [0], 124040: []}, 0, 500, 500, lambda _: 1, **spec)
        self.assertEqual(hits["boss"], 0)
        self.assertGreater(model.event_info["expected_procs"][key]["boss"], 0)

    def test_synced_queues(self):
        from engine.common.timeline import synced_impact, ally_rotation
        self.assertEqual(synced_impact(14030, 100, lambda _: 50), 767)
        self.assertEqual(synced_impact(14030, 100, lambda t: 100 if t < 400 else 0, [400]), 800)
        t = Timeline("dawn_warrior", dict(level=200, attack_speed=50), 48)
        launch = next(c.events[0] for c in t.casts if c.skill == 163040)
        hit = t.queue_time(163040, launch)
        self.assertGreater(hit, launch)
        self.assertEqual(t.effects[("Weakness", 163040)][0][0], hit)
        casts = ally_rotation("Blaze Wizard", 4, 0, 30000)
        first = next(c for c in casts if c.skill == 815420)
        self.assertEqual(first.events[0] - first.start, 800)
        clipped = ally_rotation("Blaze Wizard", 4, 0, first.events[0])
        self.assertFalse(next(c for c in clipped if c.skill == 815420).events)

    def test_octopunch(self):
        from engine.classes import buccaneer
        from engine.common.impact import boss_followup
        from engine.common.passive import final_attack
        self.assertIsNone(boss_followup(114020, 999, 1000, 2000))
        self.assertIsNone(boss_followup(114020, 1800, 1000, 2000))
        self.assertEqual(boss_followup(114020, 1000, 1000, 2000), 1200)
        self.assertIsNone(boss_followup(114030, 1000, 1000, 2000))
        for content in ("Breakthrough", "World Boss", "EXP Dungeon"):
            model = buccaneer._Model(dict(buccaneer.defaults(content), level=200, timeline_mode="Buffs first"))
            t = model.event_info
            follow = [(at, hit) for key, at, hit in t["delayed_hits"] if key == "OCTOPUNCH"]
            self.assertEqual(bool(follow), content != "EXP Dungeon")
            self.assertTrue(all(at >= t["boss_ms"] and hit == at + 200 for at, hit in follow))
            spec = model.timed_passives["NAUTILUS_FINAL_ATTACK"]
            _, _, hits = final_attack({"OCTOPUNCH": {"id": 114020}}, {114020: [0]},
                                      0, 1000, 1000, lambda _: 1, **spec)
            self.assertAlmostEqual(hits["normal"], spec["probability"]("OCTOPUNCH", "normal"))
            if follow:
                self.assertAlmostEqual(hits["boss"], .3 + .7 * .3)

    def test_nautilus(self):
        from engine.classes import buccaneer, corsair
        from engine.common.impact import impact_time
        key = "NAUTILUS_FINAL_ATTACK"
        for cls, skill in ((buccaneer, 114031), (corsair, 124031)):
            self.assertEqual(impact_time(key, skill, 123), 623)
            self.check_final_attack(cls, key)
        t = corsair.compute(dict(corsair.defaults("World Boss"), timeline_mode="Timeline", level=200))["timeline"]
        self.assertNotIn("BLACKBOOT_BILL", t["expected_rows"])
        self.assertGreater(t["casts"][123020], 0)

    def test_blizzard(self):
        from engine.classes import ice_lightning_mage
        from engine.common.impact import impact_time
        key = "BLIZZARD_FINAL_ATTACK"
        self.assertEqual(impact_time(key, 44031, 123), 923)
        self.check_final_attack(ice_lightning_mage, key)

    def check_final_attack(self, cls, key):
        profile = dict(cls.defaults("World Boss"), timeline_mode="Buffs first")
        def trace(level):
            return cls.compute(dict(profile, level=level))["timeline"]
        self.assertNotIn(key, trace(112).get("expected_procs", {}))
        t = trace(113)
        self.assertNotIn(key, t["expected_rows"])
        self.assertGreater(t["expected_procs"][key]["boss"], 0)
        self.assertLessEqual(t["expected_procs"][key]["boss"], t["end_ms"] / 1000 + 1)

    def test_ignite_wall_clock_against_all_rolls(self):
        from engine.common.persistent import wall_ticks
        from itertools import product
        from collections import defaultdict
        times = [0, 100, 2500, 5000, 7500, 8000, 10500]
        expected = defaultdict(float)
        for rolls in product((False, True), repeat=len(times)):
            fires = []
            for at, success in zip(times, rolls):
                if success and (not fires or fires[-1] + 2500 <= at):
                    fires.append(at)
            for i, start in enumerate(fires):
                stop = min(start + 20001, fires[i+3] if i+3 < len(fires) else 26000)
                for tick in range(start + 1000, stop, 1000):
                    expected[tick] += .5 ** len(times)
        self.assertEqual(wall_ticks([(at, .5) for at in times], 26000), expected)
        self.assertEqual(wall_ticks([(0, 1)], 1000), {})

    def test_ignite_uses_funded_attacks(self):
        from engine.classes import fp_mage
        m = fp_mage._Model(dict(fp_mage.defaults("Breakthrough"), chapter_stage="39-2",
                                timeline_mode="Buffs first", level=200))
        self.assertNotIn("IGNITE", m.event_info["expected_rows"])
        for branch in ("normal", "boss"):
            self.assertGreater(m.event_info["expected_procs"]["IGNITE"][branch], 0)
        self.assertGreater(m.event_rows["IGNITE"][0], 0)

    def test_meteor(self):
        from engine.common.passive import activations
        from engine.classes import fp_mage
        rolls = list(activations([(t, .3) for t in (0, 100, 200, 1000)], 1000))
        for (_, actual), expected in zip(rolls, (.3, .21, .147, .1929), strict=True):
            self.assertAlmostEqual(actual, expected)
        profile = dict(fp_mage.defaults("World Boss"), timeline_mode="Buffs first")
        def trace(level):
            return fp_mage.compute(dict(profile, level=level))["timeline"]
        self.assertNotIn("METEOR_PROC", trace(112)["expected_procs"])
        self.assertGreater(trace(113)["expected_procs"]["METEOR_PROC"]["boss"], 0)

    def test_separate_burst_clock(self):
        from engine.classes import fp_mage
        from engine.common.impact import impact_time
        for speed in (0, 57.3, 150):
            p = dict(fp_mage.defaults("World Boss"), timeline_mode="Buffs first", attack_speed=speed)
            trace = fp_mage.compute(p)["timeline"]
            self.assertEqual({key for key, _, _ in trace["delayed_hits"]}, {"FLAME_HAZE_BURST", "METEOR_SHOWER_BURST"})
            for key, at, hit in trace["delayed_hits"]:
                self.assertEqual(hit - at, 1900 if key == "FLAME_HAZE_BURST" else 1000)
                self.assertLess(hit, trace["end_ms"])
                self.assertEqual(impact_time("FLAME_HAZE_DOT", 54040, at), at)
                self.assertEqual(impact_time("POISON_BREATH", 52030, at), at)

    def test_dead_target_queue(self):
        from engine.common.impact import landed_time
        for key, skill, delay in [("GUNGNIRS_DESCENT", 34020, 600),
                                  ("PINPOINT_PIERCE_ARROW2", 143020, 600),
                                  ("BLIZZARD_FINAL_ATTACK", 44031, 800),
                                  ("NAUTILUS_FINAL_ATTACK", 114031, 500)]:
            self.assertIsNone(landed_time(key, skill, 1000 - delay, 1000, 3000))
            self.assertEqual(landed_time(key, skill, 999 - delay, 1000, 3000), 999)
            self.assertEqual(landed_time(key, skill, 1000, 1000, 3000), 1000 + delay)
        self.assertEqual(landed_time("METEOR_SHOWER_BURST", 54030, 100, 1000, 3000), 1100)

    def test_queue_boundaries(self):
        from types import SimpleNamespace
        from engine.common.passive import meteor
        from engine.common.impact import impact_time
        self.assertEqual(impact_time("DIVINE_MARK_MAIN", 24020, 1), 1)
        self.assertEqual(impact_time("DIVINE_MARK_DETONATION", 24020, 1), 701)
        data = SimpleNamespace(TRIGGERS_METEOR=[], METEOR_PROC_CHANCE=30, METEOR_PROC_ICD=1)
        model = SimpleNamespace(DATA=data, q_roll=lambda *_: 1,
                                meteor_proc_rate={"boss": 1, "normal": 1})
        _, _, counts = meteor(model, {"BASIC_ATTACK": {"id": 7}},
                              {7: [900, 1000, 1900, 3000]}, 1000, 4000, 4000, lambda _: 1)
        # 900 blocks 1000 across spawn, 1900 lands, 3000 hits at the exclusive end.
        self.assertEqual(counts, {"boss": 1, "normal": 0})

    def test_snapshot(self):
        t = Timeline("fp_mage", dict(level=200, attack_speed=57.3), 48)
        # Magic Guard 12 x 1.24 and Meditation 20 x 1.36. Infinity starts at 2205 ms (the casts run 7 % faster: MP Eater's mastery, +7 % Attack Speed on top of the typed value
        # while MP is at / above 35 %; unlimited MP here), then has three complete 1 s ticks at the 6 s summon.
        self.assertEqual(t.snapshot(6000), (70.4634, 42.08, 1.396))
        for ms, value in [(2204, 1), (2205, 1.33), (3204, 1.33), (3205, 1.352),
                          (12205, 1.55), (17204, 1.55), (17205, 1)]:
            self.assertAlmostEqual(t.snapshot(ms)[2], value)
        self.assertAlmostEqual(t.snapshot(20000)[1], 27.2)
        self.assertAlmostEqual(t.snapshot(20500)[0], 61.626)                      # 57.3 typed + 7 % MP Eater
        self.assertEqual(t.snapshot(20500)[1:], (0, 1))
        self.assertEqual([c.events[0] for c in t.casts if c.skill == 52030], [1409, 19523, 37534])

    def test_breakthrough(self):
        from engine.classes import fp_mage
        profile = dict(fp_mage.defaults("Breakthrough"), timeline_mode="Buffs first", timeline_summon=6,
                       chapter_stage="39-2", companion_choice="Blaze Wizard", companion_level=4,
                       attack_speed=57.3, companion_summon_time_increase_pct=40)      # (the scored plan: with the boss at 20 s it holds Poison Breath until the boss is there, which restores the observed 5.64 s of stun extension that the plain rotation loses (2.82 s))
        result = fp_mage.compute(profile)["companion"]
        self.assertAlmostEqual(result["details"]["E"], 5.64)
        self.assertAlmostEqual(result["window_s"], 36.14)
        # the pre-2026-12-16 names are aliases of the one timed mode (there is no table-order rotation any more: buffs are always cast first)
        for mode in ("Timeline", "Table order"):
            profile["timeline_mode"] = mode
            self.assertAlmostEqual(fp_mage.compute(profile)["companion"]["details"]["E"], 5.64)

    def test_dps_and_equipment(self):
        import json
        from engine.classes import fp_mage
        from engine import equipment, sensitivity
        cases = json.loads(Path(__file__).with_name("fp_mage_golden.json").read_text())
        p = dict(next(iter(cases.values()))["inputs"], timeline_mode="Buffs first",
                 attack_speed=57.3, companion_choice="None", companion_level=0, timeline_hold=())      # (placement pinned off: fixed-plan rows vs plain recomputations)
        result = fp_mage.compute(p)
        self.assertGreater(result["player_dps"], 0)
        self.assertAlmostEqual(sum(r["share"] for r in result["skills"]), 1)
        empty = fp_mage.compute(dict(p, total_mp=1))
        self.assertEqual(empty["player_dps"], 0)
        restored = fp_mage.compute(dict(p, total_mp=5000, mp_regen=5000))
        self.assertAlmostEqual(restored["player_dps"] / result["player_dps"], 1)
        out = equipment.compare({}, dict(lines=[("Attack Speed %", 10)]), {}, result["total_dps"])
        sensitivity.timeline_equipment(fp_mage, p, out, equipment.STAT_TO_SWEEP_KEY)
        expected = fp_mage.compute(dict(p, attack_speed=57.3 + (150 - 57.3) * 10 / 150))
        self.assertAlmostEqual(out["delta_pct"], 100 * (expected["total_dps"] / result["total_dps"] - 1))

    def test_all_classes(self):
        from importlib import import_module
        for job in PLAYERS:
            module = import_module("engine.classes." + job)
            for content in ("Breakthrough", "World Boss", "Enhancement Dungeon", "Chapter Boss"):
                p = dict(module.defaults(content), level=200, timeline_mode="Buffs first", attack_speed=57.3,
                         companion_choice="Blaze Wizard", companion_level=4, timeline_summon=6)
                result = module.compute(p)
                self.assertGreater(result["timeline"]["end_ms"], 0)
                if content == "World Boss":
                    self.assertEqual(result["timeline"]["down_windows"][0], (24, 34))
                self.assertAlmostEqual((result["companion"]["dps"] + result["player_dps"]) /
                                       max(1, result["total_dps"]), result["total_dps"] / max(1, result["total_dps"]))

    def test_manual_summon(self):
        from engine.classes import fp_mage
        from engine.common.timeline import ALLIES, ally_rotation
        for name in ALLIES:
            profile = dict(fp_mage.defaults("World Boss"), timeline_mode="Buffs first", timeline_summon=28,
                           companion_choice=name, companion_level=4, attack_speed=57.3)
            result = fp_mage.compute(profile)["companion"]
            self.assertEqual(result["summon_time_s"], 28)
            self.assertEqual(result["details"]["E"], 0)
            casts = ally_rotation(name, 4, 57.3, 30000)
            self.assertEqual(casts[0].start, 300)
            self.assertTrue(all(a.release <= b.start for a, b in zip(casts, casts[1:])))
            self.assertTrue(all(t < 30000 for c in casts for t in c.events))

    def test_potion_clock(self):
        from engine.common.timeline import rotate
        action = dict(id=1, cost=250, duration=2000, events=[0], cd=0)
        uses = []
        casts = rotate([action], 25000, 0, capacity=250, potion=250, uses=uses)
        self.assertEqual(uses, [(1000, 250), (13000, 250)])
        self.assertEqual([c.start for c in casts], [0, 2000, 13000])
        # A recovery tick on the same boundary can avoid consuming the potion.
        uses.clear()
        rotate([action], 2000, 0, capacity=250, potion=250, recovery=250, uses=uses)
        self.assertEqual(uses, [])

    def test_potion_threshold_search(self):
        from engine.common.timeline import rotate, rotate_with_potion, potion_floor
        self.assertEqual((potion_floor("hero"), potion_floor("fp_mage"), potion_floor("ice_lightning_mage"), potion_floor("bishop")), (10, 40, 40, 40))
        actions = [dict(id=1, cost=30, duration=1000, events=[0], cd=0), dict(id=2, cost=180, duration=1500, events=[0], cd=5000)]
        end, capacity = 60000, 1000
        for job in ("hero", "fp_mage"):
            casts, uses, _, threshold = rotate_with_potion(job, actions, end, 0, capacity, 20, 0, False)
            spent = sum(c.cost for c in casts)
            self.assertGreaterEqual(threshold, potion_floor(job))
            for other in range(potion_floor(job), 101, 10):                        # the chosen threshold funds at least as much as any other
                alternative = rotate(actions, end, 0, capacity=capacity, potion=capacity, threshold=other, recovery=20, interval=1000)
                self.assertGreaterEqual(spent, sum(c.cost for c in alternative))
            self.assertTrue(all(b[0] - a[0] >= 12000 for a, b in zip(uses, uses[1:])))
        self.assertEqual(rotate_with_potion("hero", actions, end, 0, 0, 0, 0, False)[3], 0)       # unlimited MP: no potion

    def test_resource_clock(self):
        for job in PLAYERS:
            t = Timeline(job, dict(level=200, total_mp=1000, mp_regen=100), 40)
            spent = 0
            for cast in t.casts:
                spent += cast.cost
                # pool + recovery + every potion drunk so far (a full-restore potion each 12 s at most)
                drunk = sum(restored for at, restored in t.potions if at <= cast.start)
                self.assertLessEqual(spent, 1000 + cast.start // 1000 * 100 + drunk)
            self.assertTrue(t.casts)
            self.assertTrue(all(a.release <= b.start for a,b in zip(t.casts, t.casts[1:])))


if __name__ == "__main__":
    unittest.main()
