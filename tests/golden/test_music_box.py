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
    def test_chapter_32_takes_every_ready_contact(self):
        from engine.classes import hero
        from engine.common.boss_schedule import plan
        inputs = dict(hero.defaults("Chapter Boss"), chapter_stage="32", level=200,
                      artifacts=[dict(key="old_music_box", star=0)])
        best = hero.model(inputs)
        # the owner's rule (2026-12-22): never skip a voluntary hit to proc the box, so no plan holds an avoidance tag
        self.assertFalse(any(e[0] == "music_avoid" for e in best.raw_inputs["timeline_hold"]))
        self.assertEqual(best.boss_plan.triggers, (7500, 29600, 51200))
        self.assertEqual(best.boss_plan, plan("Chapter 32", round(best.fight_duration * 1000), True))

    def test_greedy_triggers_hand_example(self):
        from engine.common.boss_schedule import Contact, choose
        # cooldown 20 s: 0 (mandatory) triggers; 20000 is the first contact at or after 0 + cooldown, so it is taken
        # (voluntary, never skipped for a later one); 25000 falls inside its cooldown; 49000 is the first one past 40000
        events = tuple(Contact(at, 1, at != 0, True, ("Stun",)) for at in (0, 20000, 25000, 49000))
        plan = choose(events, 70000)
        self.assertEqual(plan.triggers, (0, 20000, 49000))
        self.assertEqual([c["action"] for c in plan.report()], ["expected", "take", "avoid", "take"])
        self.assertEqual([c["proc"] for c in plan.report()], [True, True, False, True])
        # one contact short of the cooldown does not trigger, the first one after it does
        events = tuple(Contact(at, 1, True, True, ("Stun",)) for at in (5000, 24999, 25000, 45000))
        self.assertEqual(choose(events, 80000).triggers, (5000, 25000, 45000))
        # a mandatory contact at the same time as a voluntary one is the one that triggers
        events = (Contact(3000, 1, True, True, ("Stun",)), Contact(3000, 2, False, False, ("Weakness",)))
        plan = choose(events, 30000)
        self.assertEqual((plan.triggers, plan.take), ((3000,), frozenset()))
        # a contact whose queued buff would start at or after the fight's end cannot trigger
        events = (Contact(1000, 1, True, True, ("Stun",)), Contact(29800, 1, True, True, ("Stun",)))
        self.assertEqual(choose(events, 30000).triggers, (1000,))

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
            self.assertFalse(any("Shield" in state for c in plan(f"Chapter {ch}", 70000, True).contacts
                                 for state in c.states))
        self.assertEqual(plan("Enhancement", 25000, True).triggers, ())

    def test_duration_never_reduces_coverage(self):
        from engine.common.boss_schedule import PATTERNS, plan
        from engine.common.content import compute_fight_duration
        for key in PATTERNS:
            if key.startswith("Chapter "):
                end = 1000 * compute_fight_duration("Chapter Boss", int(key.split()[1]))
            else:
                end = {"World Boss": 75000, "Weapon": 22000, "Enhancement": 25000}[key]
            selected = plan(key, end, True)        # the greedy triggers do not depend on the duration
            previous = 0
            for bdi in (0, 10, 20, 40, 60, 100, 200):
                box = MusicBox(Applications(tuple((t, 1) for t in selected.triggers)), end, 25, bdi)
                self.assertGreaterEqual(box.mean + 1e-9, previous, (key, bdi))
                self.assertLessEqual(box.mean, 25)
                previous = box.mean
        clipped = MusicBox(Applications(((25500, 1), (45500, 1), (68900, 1))), 70000, 25, 40)
        self.assertAlmostEqual(clipped.mean / 25, 44300 / 70000)

    def test_greedy_uptime_equals_the_best_schedule(self):
        """The old uptime-maximising dynamic programme (REMOVED 2026-12-22 for the greedy rule) reached the same mean
        uptime as the greedy triggers in all 583 (encounter, buff duration) cases measured; a brute force over every
        trigger subset pins that on a few encounters."""
        from itertools import combinations
        from engine.common.boss_schedule import plan, COOLDOWN
        for key, end in (("Chapter 32", 70000), ("Chapter 17", 70000), ("World Boss", 75000), ("Weapon", 22000)):
            greedy = plan(key, end, True)
            times = sorted({c.at for c in greedy.contacts if c.states and c.at + 200 < end})
            for bdi in (0, 40, 100):
                def uptime(triggers):
                    return MusicBox(Applications(tuple((t, 1) for t in triggers)), end, 25, bdi).mean
                best = max(uptime(sub) for n in range(len(times) + 1) for sub in combinations(times, n)
                           if all(b - a >= COOLDOWN for a, b in zip(sub, sub[1:])))
                self.assertAlmostEqual(uptime(greedy.triggers), best, msg=(key, bdi))

    def test_nominal_window_is_a_sharp_step(self):
        """A contact at ``at`` makes the bonus a step: nothing before at + 200 ms, the full bonus for 25 s x (1 + Buff Duration), nothing after;
        a refresh extends the one window."""
        for bdi in (0, 40, 70):
            for end in (37000, 75000):
                events = tuple((at, 1) for at in (9450, 44450) if at < end)
                box = MusicBox(Applications(events), end, 25, bdi)
                duration = round(25000 * (1 + bdi / 100))
                self.assertEqual(box.duration, duration)
                merged = []
                for at, _ in events:
                    a, b = at + 200, min(end, at + 200 + duration)
                    if merged and merged[-1][1] >= a:
                        merged[-1] = (merged[-1][0], b)
                    else:
                        merged.append((a, b))
                self.assertEqual(box.starts, [a for a, _ in merged])
                self.assertAlmostEqual(box.mean, 25 * sum(b - a for a, b in merged) / end)
                for t in (0, 9449, 9649, 9650, 9651, 9650 + duration - 1, 9650 + duration, 44649, 44650, 44651, end - 1):
                    if t < end:
                        expected = 25 if any(a <= t < b for a, b in merged) else 0
                        self.assertAlmostEqual(box.mean + box.delta(t), expected, msg=(bdi, end, t))

    def test_world_defense_and_box_share_the_same_nominal_start(self):
        """The Golem's first cast is taken at its average (9.45 s, owner 2026-12-22): the box trigger, both buff windows and
        the Peach dispel are keyed to that one time, so every step sits on it."""
        from engine.common.boss_schedule import plan
        from engine.common.world_boss import Golem, FIRST_CAST, DURATION, COOLDOWN
        self.assertEqual(FIRST_CAST, 9450)
        self.assertEqual(plan("World Boss", 75000, True).triggers[0], FIRST_CAST)
        m = fp_mage.model(dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Timeline",
                               artifacts=[dict(key="old_music_box", star=0)]))
        self.assertEqual(m.art_pre.music_box.starts[0], FIRST_CAST + 200)
        g = Golem(m, None, 75000)
        self.assertEqual(g.cases, [(FIRST_CAST, FIRST_CAST, None, None)])
        windows = [(FIRST_CAST + k * COOLDOWN, FIRST_CAST + k * COOLDOWN + DURATION) for k in (0, 1)]
        for at in (0, 9449, 9450, 9451, 20000, 24449, 24450, 40000, 44449, 44450, 59449, 59450, 74999):
            up = any(a <= at < b for a, b in windows)
            self.assertAlmostEqual(g.factors(at)[0], 1 + (g.factor - 1) * up, msg=at)

    def test_explicit_impact_targets(self):
        from engine.common.music_placement import targets, attack_plans
        from engine.common import placement as P
        # one target per rising window: the contact plus the 200 ms queue (nominal times, owner 2026-12-22)
        for mode, expected in (("World Boss", [9650, 44650]), ("Weapon Dungeon", [7100])):
            m = fp_mage.model(dict(fp_mage.defaults(mode), level=200, timeline_hold=(), _probe=True,
                                   artifacts=[dict(key="old_music_box", star=0)]))
            search = P.search_of(m, P.branch_totals(m))
            self.assertEqual(list(targets(m.art_pre.music_box, search.end)), expected)
            for at in expected[:1]:             # (the first window: the first cast of the skill is the one moved there)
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
        # A global overlap ranking used to skip Peach at level 200.
        for level in (200, 110):
            with self.subTest(level=level):
                d = dict(hero.defaults("World Boss"), level=level, damage=300, timeline_potion=None,
                         artifacts=[dict(key=k, star=0) for k in ("old_music_box", "peach_tree", "hexagon_necklace")])
                trace = []
                picked = P._choose(hero.model, d, trace)
                with patch.object(P, "MUSIC_BUILDS", 0):
                    original = P._choose(hero.model, d)
                self.assertGreaterEqual(hero.model(dict(d, timeline_hold=picked)).total_dps,
                                        hero.model(dict(d, timeline_hold=original)).total_dps)
                labels = [str(row[0]) for row in trace if "Music Box" in str(row[0])]
                for reason in ("knockdown", "Hexagon Necklace", "opening burst"):
                    self.assertTrue(any(reason in label for label in labels), reason)
                self.assertTrue(any("Peach Weakness" in label for label in labels))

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

    def test_support_can_start_before_knockdown(self):
        from engine.classes import night_lord
        from engine.common import placement as p
        from engine.common.timeline import MUSIC_SUMMON
        d = dict(night_lord.defaults("World Boss"), level=200, damage=300, attack_speed=57.3,
                 companion_choice="Bishop", companion_level=4, timeline_potion=None,
                 artifacts=[dict(key=k, star=s) for k, s in
                            (("old_music_box", 1), ("peach_tree", 1), ("hexagon_necklace", 5))])
        trace = []
        from unittest.mock import patch
        from engine.common import music_placement
        # Production may finish both the climb and pipeline candidates.
        refine = music_placement.refine_summon
        def checked(*args, **kwargs):
            start = len(trace)
            winner = refine(*args, **kwargs)
            probes = [row for row in trace[start:] if row[0][0] == "support summon"]
            self.assertLessEqual(len(probes), p.SUMMON_RECHECKS)
            return winner

        with patch.object(music_placement, "refine_summon", checked):
            plan = p._choose(night_lord.model, d, trace)
        closing = [row[0][1] for row in trace if row[0][0] == "closing summon"]
        if p.FINAL_POLISH:
            self.assertIn(57000, closing)
            self.assertLessEqual(len(closing), p.CLOSING_SUMMON_BUILDS)
        self.assertEqual(sum(e[0] == MUSIC_SUMMON for e in plan), 1)
        chosen = night_lord.model(dict(d, timeline_hold=plan))
        attacks = tuple(e for e in plan if e[0] != MUSIC_SUMMON)
        at_down = night_lord.model(dict(d, timeline_hold=attacks, timeline_summon=24))
        self.assertLess(chosen.companion_result["s"], 24)
        self.assertGreater(chosen.total_dps, at_down.total_dps)

    def test_no_avoidance_or_spread_remnants(self):
        """Owner 2026-12-22: contacts are nominal and a voluntary hit is never skipped; nothing of the removed machinery is left."""
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        banned = ("music_avoid", "MUSIC_SPREAD_MS", "MUSIC_CONTACT_BUILDS", "live_shifts", "CAST_CENTER")
        for folder in ("engine", "api"):
            for path in (root / folder).rglob("*.py"):
                if "tests" in path.parts:
                    continue
                text = path.read_text()
                for word in banned:
                    self.assertNotIn(word, text, f"{path.relative_to(root)}: {word}")
        from engine.common import music_placement
        from engine.common.music_box import Applications, MusicBox
        self.assertFalse(hasattr(music_placement, "contacts"))
        self.assertFalse(hasattr(MusicBox(Applications(((1000, 1),)), 40000, 25), "spread"))
        self.assertEqual([f for f in Applications.__dataclass_fields__], ["events"])

    def test_world_chain(self):
        from engine.common.boss_schedule import plan
        p = plan("World Boss", 75000, True)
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
            # (the plan of the estimated contacts stays: a separate search under the recorded trace may land in another local optimum, and "an earlier trigger is never worth less" is a statement about one plan)
            run = fp_mage.model(dict(inputs, _music_box_trace=Applications(((6000, 1),)), timeline_hold=baseline.raw_inputs["timeline_hold"]))
            pre = run.art_pre
            self.assertAlmostEqual(pre.omb, 25 * 15800 / 22000)
            self.assertGreater(run.result()["total_dps"], baseline.result()["total_dps"])
            self.assertAlmostEqual(timer_factor(pre, 6200, 100) / timer_factor(pre, 6199, 100), 225 / 200)


if __name__ == "__main__":
    unittest.main()
