import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode

FACTOR_MODE = factor_mode.pin("extended")
from engine.common.music_box import (Applications, MusicBox, debuff_chance,
                                     debuff_duration_factor, weapon_contacts, world_contacts)
from engine.common.timed_artifacts import timer_factor
from engine.classes import fp_mage


class MusicBoxTests(unittest.TestCase):
    def test_chapter_32_skip_for_damage(self):
        from engine.classes import hero
        inputs = dict(hero.defaults("Chapter Boss"), chapter_stage="32", level=200,
                      artifacts=[dict(key="old_music_box", star=0)])
        best = hero.model(inputs)
        holds = tuple(e for e in best.raw_inputs["timeline_hold"] if e[0] != "music_avoid")
        original = hero.model(dict(inputs, timeline_hold=holds))
        self.assertGreater(best.total_dps, original.total_dps)
        self.assertEqual(original.boss_plan.triggers, (7500, 29600, 51200))
        self.assertEqual(best.boss_plan.triggers, (7500, 33300, 57500))

    def test_avoid_replans_optional_only(self):
        from engine.common.boss_schedule import Contact, choose
        events = tuple(Contact(at, 1, at != 35000, True, ("Stun",))
                       for at in (1000, 12000, 35000))
        plan = choose(events, 60000, 25000, (1000, 35000))
        self.assertEqual(plan.triggers, (12000, 35000))
        self.assertEqual([c["action"] for c in plan.report()], ["avoid", "take", "expected"])

    def test_reserved_stun_follows_damage(self):
        from engine.data.boss_cadence import PATTERNS
        pattern = next(p for actions in PATTERNS.values() for skill, *_, p in actions if skill == 9106820)
        for damage, state in ((True, ""), (False, "Stun")):
            self.assertEqual([at for at, _, _, d, s in pattern if (d, s) == (damage, state)],
                             [1600, 2300, 3300])

    def test_player_buff_duration_all_classes(self):
        from importlib import import_module
        from engine import CLASSES
        trace = Applications(((0, 1), (19999, 1), (20000, 1)))
        for job in CLASSES:
            module = import_module("engine.classes." + job)
            for mode in ("Average", "Timeline"):
                p = dict(module.defaults("World Boss"), world_boss_stage=20, timeline_mode=mode,
                         buff_duration_increase_pct=40, _music_box_trace=trace,
                         artifacts=[dict(key="old_music_box", star=0)])
                box = module.model(p).art_pre.music_box
                self.assertEqual(box.duration, 35000, job)
                self.assertAlmostEqual(box.mean, 25 * 55 / 75)
                self.assertAlmostEqual(box.mean + box.delta(55199), 25)
                self.assertAlmostEqual(box.mean + box.delta(55200), 0)

    def test_successful_applications(self):
        box = MusicBox(Applications(((9000, 1), (12000, 1), (44000, 1))), 75000, 25)
        self.assertAlmostEqual(box.mean, 25 * 50 / 75)
        for t, bonus in [(9199, 0), (9200, 25), (34199, 25), (34200, 0), (44200, 25), (75000, 0)]:
            self.assertAlmostEqual(box.mean + box.delta(t), bonus)
        overlap = MusicBox(Applications(((0, 1), (19999, 1), (20000, 1))), 60000, 20)
        self.assertAlmostEqual(overlap.mean, 15)

    def test_branching_and_clipping(self):
        box = MusicBox(Applications(((0, .5), (1000, .5), (36900, 1))), 37000, 25)
        self.assertAlmostEqual(box.mean, 25 * .75 * 25 / 37)
        self.assertAlmostEqual(box.mean + box.delta(500), 12.5)
        self.assertAlmostEqual(box.mean + box.delta(1200), 18.75)
        self.assertAlmostEqual(box.mean + box.delta(25200), 6.25)
        self.assertEqual(debuff_chance(15, 5), .9)
        self.assertAlmostEqual(debuff_chance(40, 0), .597)
        self.assertAlmostEqual(debuff_duration_factor(40, 0), .47)
        self.assertEqual(debuff_duration_factor(40, 50), 1)

    def test_contacts_are_not_guaranteed(self):
        self.assertEqual(list(weapon_contacts(4600, 22000)), [6000, 15000])
        self.assertEqual([t for t, _ in world_contacts(7000, 75000)],
                         [9000, 12000, 13200, 18500, 22000, 44000, 47000, 48200, 53500, 57000])

    def test_dodge_and_deliberate_contact(self):
        from engine.common.boss_schedule import plan
        from engine.classes import night_lord
        for mode in ("Average", "Timeline"):
            p = dict(night_lord.defaults("Weapon Dungeon"), timeline_mode=mode, level=200)
            off = night_lord.model(p)
            on = night_lord.model(dict(p, artifacts=[dict(key="old_music_box", star=0)]))
            self.assertEqual(off.incoming_hit_rate, 13 / 22)
            self.assertEqual(on.incoming_hit_rate, 14 / 22)
            self.assertEqual(on.boss_plan.triggers, (6900,))
            self.assertEqual([c["action"] for c in on.boss_plan.report() if c["states"]], ["take", "avoid"])
        for ch in (31, 44):
            self.assertFalse(any("Shield" in state for c in plan(f"Chapter {ch}", 70000, 0).contacts
                                 for state in c.states))
        self.assertEqual(plan("Enhancement", 25000, 0).triggers, ())

    def test_skip_early_contact_and_preserve_mandatory_refresh(self):
        from engine.common.boss_schedule import Contact, choose
        # A refresh at 20 s wastes overlap and leaves a gap before 49 s.
        events = tuple(Contact(at, 1, at != 0, True, ("Stun",))
                       for at in (0, 20000, 25000, 49000))
        self.assertEqual(choose(events, 70000, 25000).triggers, (0, 25000, 49000))
        self.assertEqual(choose(events, 70000, 45000).triggers, (0, 25000))
        self.assertEqual(choose(events, 20000, 45000).triggers, (0,))

    def test_duration_never_reduces_coverage(self):
        from engine.common.boss_schedule import PATTERNS, plan
        from engine.common.content import compute_fight_duration
        for key in PATTERNS:
            if key.startswith("Chapter "):
                end = 1000 * compute_fight_duration("Chapter Boss", int(key.split()[1]))
            else:
                end = {"World Boss": 75000, "Weapon": 22000, "Enhancement": 25000}[key]
            previous = 0
            for bdi in (0, 10, 20, 40, 60, 100, 200):
                selected = plan(key, end, bdi)
                box = MusicBox(Applications(tuple((t, 1) for t in selected.triggers)), end, 25, bdi)
                self.assertGreaterEqual(box.mean + 1e-9, previous, (key, bdi))
                self.assertLessEqual(box.mean, 25)
                previous = box.mean
        clipped = MusicBox(Applications(((25500, 1), (45500, 1), (68900, 1))), 70000, 25, 40)
        self.assertAlmostEqual(clipped.mean / 25, 44300 / 70000)

    def test_variable_start_matches_individual_runs(self):
        for bdi in (0, 40, 70):
            for end in (37000, 75000):
                events = tuple((at, 1) for at in (9450, 44450) if at < end)
                box = MusicBox(Applications(events, 1450), end, 25, bdi)
                runs = [MusicBox(Applications(tuple((at + j, 1) for at, _ in events)), end, 25, bdi)
                        for j in range(-1450, 1451)]
                self.assertAlmostEqual(box.mean, sum(r.mean for r in runs) / len(runs))
                for at in (8200, 9450, 11100, 34000, 36999, 44500, 74999):
                    if at < end:
                        self.assertAlmostEqual(box.delta(at), sum(r.delta(at) for r in runs) / len(runs))

    def test_world_defense_and_box_share_the_same_start(self):
        from engine.common.world_boss import Golem
        m = fp_mage.model(dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Timeline",
                               artifacts=[dict(key="old_music_box", star=0)]))
        g = Golem(m, None, 75000)
        at = 9400
        attack = 100 + m.art_pre.a0 - g.box.mean + sum(v for k, _, v in g.timing.active(at) if k == "Attack")
        weights = [(attack + (25 if start + 200 <= at else 0), g.factor if start <= at else 1)
                   for start in range(8000, 10901)]
        expected = sum(w * f for w, f in weights) / sum(w for w, f in weights)
        self.assertAlmostEqual(g.factors(at)[0], expected)

    def test_explicit_impact_targets(self):
        from engine.common.music_placement import targets, attack_plans
        from engine.common import placement as P
        for mode, expected in (("World Boss", [8200, 9650, 11100, 43200, 44650, 46100]),
                               ("Weapon Dungeon", [5600, 7100, 8600])):
            m = fp_mage.model(dict(fp_mage.defaults(mode), level=200, timeline_hold=(), _probe=True,
                                   artifacts=[dict(key="old_music_box", star=0)]))
            search = P.search_of(m, P.branch_totals(m))
            self.assertEqual(list(targets(m.art_pre.music_box, search.end)), expected)
            for at in expected[:3]:
                rows = [p[-1] for p in attack_plans(search, (), at, "test")]
                meteor = next(row for row in rows if row[0] == 54030)
                self.assertEqual(meteor[2] + search.lead(54030, 0, search.casts_of[54030][0]), at)

    def test_group_holds_across_classes(self):
        from engine import CLASSES
        from importlib import import_module
        from engine.common import placement as P
        from engine.common.music_placement import burst
        for job in CLASSES:
            module = import_module("engine.classes." + job)
            p = dict(module.defaults("World Boss"), level=200, _probe=True, timeline_hold=(),
                     artifacts=[dict(key="old_music_box", star=0)])
            plain = module.model(p)
            search = P.search_of(plain, P.branch_totals(plain))
            for at in (8200, 9650, 11100):
                holds = burst(search, at, "test")
                self.assertGreater(len(holds), 1, job)
                moved = search.casts_under(holds)
                self.assertTrue(all(c.start >= at for c in moved if c.skill in {e[0] for e in holds}), job)
                self.assertTrue(any(c.basic and c.start < at for c in moved), job)

    def test_combined_windows_compare_full_rotations(self):
        from engine.classes import hero
        from engine.common import placement as P
        from unittest.mock import patch
        d = dict(hero.defaults("World Boss"), level=200, damage=300, timeline_potion=None,
                 artifacts=[dict(key=k, star=0) for k in ("old_music_box", "peach_tree", "hexagon_necklace")])
        trace = []
        picked = P._choose(hero.model, d, trace)
        with patch.object(P, "MUSIC_BUILDS", 0):
            original = P._choose(hero.model, d)
        self.assertGreaterEqual(hero.model(dict(d, timeline_hold=picked)).total_dps,
                                hero.model(dict(d, timeline_hold=original)).total_dps)
        for reason in ("knockdown", "Peach Weakness", "Hexagon Necklace", "opening burst"):
            self.assertTrue(any(reason in str(row[0]) and "Music Box" in str(row[0]) for row in trace), reason)

    def test_snapshot_search_and_manual_pin(self):
        from engine.classes import hero
        from engine.common.timeline import MUSIC_SUMMON
        d = dict(hero.defaults("World Boss"), level=200, companion_choice="Blaze Wizard", companion_level=4,
                 artifacts=[dict(key="old_music_box", star=0)], timeline_potion=None)
        chosen = hero.model(d)
        holds = chosen.raw_inputs["timeline_hold"]
        attacks = tuple(e for e in holds if e[0] != MUSIC_SUMMON)
        # At 11.1 the box is full but Enrage has expired. The next
        # 14051 timer overlaps the box and beats the old placement.
        edge = hero.model(dict(d, timeline_hold=attacks, timeline_summon=12.3))
        self.assertGreater(chosen.total_dps, edge.total_dps)
        previous = hero.model(dict(d, timeline_hold=attacks, timeline_summon=11.1))
        self.assertGreater(chosen.total_dps, previous.total_dps)
        report = chosen.result()["timeline"]
        self.assertTrue(report["music_box"]["summon_selected"])
        self.assertEqual(report["music_box"]["snapshot_bonus"], 25)
        self.assertTrue(any("Old Music Box" in r["note"] for r in report["placement"]))
        self.assertGreater(chosen.total_dps, hero.model(dict(d, timeline_hold=attacks)).total_dps)
        manual = hero.model(dict(d, timeline_summon=28))
        self.assertEqual(manual.companion_result["s"], 28)
        self.assertFalse(any(e[0] == MUSIC_SUMMON for e in manual.raw_inputs["timeline_hold"]))

    def test_world_chain(self):
        from engine.common.boss_schedule import plan
        p = plan("World Boss", 75000, 0)
        self.assertEqual(p.triggers, (9450, 44450))
        self.assertEqual([c.at for c in p.contacts if c.skill == 9100821], [18950, 53950])
        self.assertFalse(any(23750 <= c.at < 33750 or 58750 <= c.at < 68750 for c in p.contacts))
        self.assertFalse(any(c.skill == 9100840 and c.damage for c in p.contacts))

    def test_shadow_shifter_rate(self):
        from types import SimpleNamespace
        from engine.common.music_box import incoming_rate
        c = SimpleNamespace(content_type="Weapon Dungeon", chapter=80, notes=[], fight_duration=22)
        self.assertEqual(incoming_rate(c, None), 13 / 22)
        self.assertEqual(incoming_rate(c, 0), 0)
        self.assertEqual(incoming_rate(c, 1), 1)
        c.content_type = "PvP"
        self.assertEqual(incoming_rate(c, None), 1)

    def test_music_search_keeps_ordinary_plan_as_floor(self):
        from check_music_box_plans import compare
        self.assertGreaterEqual(compare("hero", "World Boss", 20, []), -1e-8)

    def test_automatic_rate_stat_comparison(self):
        from engine.classes import night_lord, shadower
        from engine.sensitivity import _Base, stat_table
        for job in (night_lord, shadower):
            p = dict(job.defaults("Weapon Dungeon"), timeline_mode="Average", total_mp=0)
            base = _Base(p, class_module=job)
            row = next(r for r in stat_table(base)["rows"] if r["key"] == "incoming_hit_rate")
            self.assertAlmostEqual(row["current"], 13 / 22)
            self.assertAlmostEqual(row["new"], 1 + 13 / 22)
            self.assertIsNone(p["incoming_hit_rate"])

    def test_estimated_and_explicit_contacts(self):
        for mode in ("Timeline", "Average"):
            inputs = dict(fp_mage.defaults("Weapon Dungeon"), timeline_mode=mode, level=200,
                          artifacts=[dict(key="old_music_box", star=0)])
            baseline = fp_mage.model(inputs)
            self.assertAlmostEqual(baseline.art_pre.omb, 25 * 14900 / 22000)
            self.assertEqual(fp_mage.model(dict(inputs, _music_box_trace=Applications(()))).art_pre.omb, 0)
            run = fp_mage.model(dict(inputs, _music_box_trace=Applications(((6000, 1),))))
            pre = run.art_pre
            self.assertAlmostEqual(pre.omb, 25 * 15800 / 22000)
            self.assertGreater(run.result()["total_dps"], baseline.result()["total_dps"])
            self.assertAlmostEqual(timer_factor(pre, 6200, 100) / timer_factor(pre, 6199, 100), 225 / 200)


if __name__ == "__main__":
    unittest.main()
