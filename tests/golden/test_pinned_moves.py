#!/usr/bin/env python3
"""ENGINE-ONLY: pinned moves, the cooldown chain of the anchoring sweep and the field scan (owner, 2026-12-23).

Owner: 'are we not individually placing each skill?  Moving Meteor could just put a basic attack in that slot and never reach this issue.  The issue is probably how buff casting interacts with Mist Eruption.'
The traced case is the owner's Breakthrough 39-2 (``test_placement_windows.owner_case``: level 200, Blaze Wizard Lv4, 57.3 % attack speed, Equal, Status Effect Damage 100 %):

* the plan of main 07d469b casts Meteor Shower at 1.1 s / 37.6 s (impacts 2.3 s and 38.8 s): objective 1.2618;
* moving ONLY the Meteor floors to 5.8 s / 39.3 s frees a slot that the next READY skill takes (the opening Poison Mist slid from 3.1 s to 2.3 s) and the boss-phase Mist Eruption row collapses
  2.81e5 -> 1.21e5: objective 1.2116 (boss -8.4 %, pack +2.3 %);
* the same move with every other cast PINNED (a basic attack takes the slot): Mist Eruption stays at 2.81e5, objective 1.2415 (boss -4.1 %, pack +1.8 %) - the cost is the Meteor's own;
* the sweep now finds the shape by itself: Meteor #1 at 6.1 s (impacts 7.3 s, inside the Blaze pack stun 7.0 - 11.5 s) pushes #2 to 39.6 s by the cooldown (impacts 40.8 s, inside the last Blaze boss stun
  39.4 - 41.5 s and the second Hexagon stack), the opening re-timed around it: objective 1.2719.

    python3 tests/golden/test_pinned_moves.py        (also pytest-collectable)
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.classes import fp_mage  # noqa: E402
from engine.common import anchors as A, placement as P, schedule as S, timeline as T  # noqa: E402
from engine.common.placement import objective, branch_totals  # noqa: E402

METEOR, MIST, HAZE = 54030, 53020, 54040
STAGE = "39-2"


def owner_case(stage=STAGE):
    return dict(fp_mage.defaults("Breakthrough"), level=200, chapter_stage=stage, companion_choice="Blaze Wizard", companion_level=4, companion_summon_time_increase_pct=12, attack_speed=57.3,
                skill_cooldown_decrease=0, resist_ignore=0, boss_normal_weight_choice="Equal", status_effect_damage=100, timeline_mode="Timeline")


def plan(inp, variant=None, **knobs):
    """The production search's plan under module knobs (a fresh search; the default variant, the Codex clear rule off unless asked).  The knobs are patched INSIDE the variant block (``variant`` writes ANCHORS & co)."""
    with P.variant(variant or P.DEFAULT_VARIANT), patch.multiple(P, **{"CLEAR_RULE": False, **knobs}):
        P._CACHE.clear()
        return P.choose_hold(fp_mage.model, inp)


def model(inp, hold):
    return fp_mage.model(dict(inp, timeline_hold=hold, _probe=True))


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inp = owner_case()
        cls.plain = fp_mage.model(dict(cls.inp, timeline_hold=()))
        cls.ref = branch_totals(cls.plain)
        # the plan of main (sweep, chip search, summon pass: the stages before the closing pinned sweep; the traced production plan of main 07d469b)
        cls.before = plan(cls.inp, PINS=False)
        cls.base = model(cls.inp, cls.before)
        cls.search = P.search_of(cls.base, cls.ref)

    def score(self, hold):
        return objective(model(self.inp, hold), self.ref)


class PinnedMoves(Fixture):
    def casts(self, hold):
        return sorted(((c.skill, c.start) for c in P.search_of(model(self.inp, hold), self.ref).t.casts if not c.basic and c.start < 42200), key=lambda x: x[1])

    def test_a_pinned_move_of_one_skill_leaves_every_other_cast_where_it_was(self):
        """Meteor #1 out of the opening into the Blaze stun: its slot takes a basic attack, no other non-basic cast changes its start (only Meteor's own chain moves)."""
        start = self.search.casts_of[METEOR][0].start
        moved = self.search.moved(self.before, (METEOR, 0, 5900, "test"), "anchors")
        got = self.search.casts_under(moved)
        self.assertGreater([c.start for c in got if c.skill == METEOR][0], start + 4000)
        others_before = sorted((c.skill, c.start) for c in self.base.content.timeline.casts if not c.basic and c.skill != METEOR and c.start < self.search.end)
        others_after = sorted((c.skill, c.start) for c in got if not c.basic and c.skill != METEOR and c.start < self.search.end)
        self.assertEqual(others_after, others_before)
        # ... where the same move alone lets the next ready skill take the slot
        with patch.object(P, "PINS", False):
            alone = sorted((c.skill, c.start) for c in self.search.casts_under(self.search.moved(self.before, (METEOR, 0, 5900, "test"))) if not c.basic and c.skill != METEOR and c.start < self.search.end)
        self.assertNotEqual(alone, others_before)

    def test_a_pinned_move_that_does_not_move_reproduces_the_plan_exactly(self):
        """Every placeable cast of the plan 'moved' to where it is: the pins alone give the same cast sequence (a basic attack that ends exactly at a pin is cast, one that would overrun waits)."""
        current = [(c.skill, c.start) for c in self.base.content.timeline.casts if c.start < self.search.end]
        for skill, casts in self.search.casts_of.items():
            if skill not in self.search.owned or not any(a["id"] == skill and a["cd"] for a in self.search.t.actions):
                continue
            for j, cast in enumerate(casts):
                same = self.search.moved(self.before, (skill, j, cast.start, "test"), "anchors")
                self.assertEqual([(c.skill, c.start) for c in self.search.casts_under(same) if c.start < self.search.end], current, (skill, j))

    def test_the_pins_are_waited_for_only_by_a_basic_attack(self):
        """``timeline.Pin``: unlike ``Strict`` it never blocks a lower-priority skill that is ready now (Infinity at 0.37 s casts although Magic Guard's pin at 0.74 s is higher in the priority order)."""
        moved = self.search.moved(self.before, (METEOR, 0, 5900, "test"), "anchors")
        floors = T.hold_floors(self.search.t.actions, moved)
        pins = [(g, i) for g, row in floors.items() for i, v in enumerate(row) if isinstance(v, T.Pin)]
        self.assertTrue(pins and all(isinstance(floors[g][i], T.Strict) for g, i in pins))
        self.assertTrue(all(len(e) == 5 and e[4] == T.PIN_TAG for e in moved if len(e) > 4))
        starts = {}
        for c in self.search.casts_under(moved):
            if not c.basic:
                starts.setdefault(c.skill, c.start)                                       # the FIRST cast of each skill
        self.assertLess(starts[54050], starts[51030])                                   # Infinity (lower priority) before Magic Guard (its pin is later)

    def test_without_pins_the_move_stays_the_old_merge(self):
        with patch.object(P, "PINS", False):
            plain = self.search.moved(self.before, (METEOR, 0, 5900, "test"))
        self.assertEqual(plain, P.merge(self.before, (METEOR, 0, 5900, "test")))
        self.assertTrue([e for e in self.search.moved(self.before, (METEOR, 0, 5900, "test"), "anchors") if len(e) > 3 and e[3] == T.PIN_REASON])

    def test_the_traced_numbers_of_the_meteor_move(self):
        """Moving only the Meteor floors: 1.2116 without pins (Mist Eruption 1.21e5) against 1.24 with them (2.8e5) - the slot goes to a basic attack."""
        unpinned = P.merge(P.merge(self.before, (METEOR, 0, 5800, "test")), (METEOR, 1, 39300, "test"))
        first = self.search.moved(self.before, (METEOR, 0, 5800, "test"), "anchors")
        pinned = P.search_of(model(self.inp, first), self.ref).moved(first, (METEOR, 1, 39300, "test"), "anchors", keep={(METEOR, 0)})
        a, b = self.score(unpinned), self.score(pinned)
        self.assertGreater(b, a + 0.02)
        self.assertGreater(b, 1.23)

        def eruption(hold):
            return next(s["boss_dps"] for s in fp_mage.compute(dict(self.inp, timeline_hold=hold))["skills"] if s["name"] == "Mist Eruption")
        self.assertLess(eruption(unpinned), 0.6 * eruption(pinned))                    # the knife edge: the unpinned plan loses more than 40 % of it


class ChainAndShape(Fixture):
    def test_the_cooldown_chain_offers_the_first_meteor_the_start_that_puts_the_second_in_its_window(self):
        """Meteor #2 at 39.0 s (the middle of its strongest window) asks for #1 at 6.0 s - inside the first Blaze stun; the plateau of #1's own chain curve starts at 6.8 s and puts #2 off its window."""
        skill = S.Skill(self.search, next(a for a in P.placeable(self.search.t) if a["id"] == METEOR))
        G = self.search.end // P.GRID_MS + 2
        found = A.candidates(self.search, skill, 0, self.search.casts_of[METEOR][0], G, chain=True)
        self.assertIn((6000, "its next cast in the middle of its strongest window", True), [(at, label, chain) for _, at, label, chain in found])
        alone = A.candidates(self.search, skill, 0, self.search.casts_of[METEOR][0], G)                # (the first sweep: the cast between its neighbours, as before)
        self.assertTrue(alone and all(not chain and at <= 4600 for _, at, _, chain in alone), alone)

    def test_the_search_finds_the_owner_shape_at_39_2(self):
        """Meteor #1 impacts inside the Blaze pack stun (7.0 - 11.5 s), #2 inside the last Blaze boss stun (39.4 - 41.5 s); the objective is above main's 1.2618 (and the clear rule keeps it)."""
        for clear in (False, True):
            hold = plan(self.inp, CLEAR_RULE=clear)
            m = model(self.inp, hold)
            impacts = sorted(at for at, _ in m.probe["rows"]["METEOR_SHOWER_BURST"][1])
            packs = [e for e in m.companion_result["pack_stun_events"] if e[0] == "Companion"]
            bosses = [e for e in m.event_info["stun_events"] if e[0] == "Companion"]
            self.assertEqual(len(impacts), 6, impacts)
            self.assertTrue(all(1000 * packs[0][1] < at < 1000 * (packs[0][1] + packs[0][2]) for at in impacts[:3]), (impacts, packs))
            self.assertTrue(all(bosses[-1][1] < at < bosses[-1][1] + bosses[-1][2] for at in impacts[3:]), (impacts, bosses))
            self.assertGreater(objective(m, self.ref), 1.2618 * 1.005)
            self.assertLess(len(hold), 20)                                                # (the Cast Planner lists the entries: the pins that hold nothing are pruned)

    def test_the_owner_shape_literal_is_not_better_than_what_the_search_returns(self):
        """The literal owner plan of test_placement_windows (1.2106 under the integer boss clock) is below the plan of the search: the shape needs the rest of the rotation re-timed around it."""
        literal = ((52030, 0, 1629, "its stun lands on the boss"), (51030, 1, 26316, "Magic Guard covers the companion stun"), (53020, 0, 6700, "its hits land in the companion stun"),
                   (53020, 1, 35000, "higher-value window"), (53030, 0, 2231, "kept where the plan puts it"), (54030, 0, 5870, "kept where the plan puts it"),
                   (54040, 0, 2818, "kept where the plan puts it"), (54060, 0, 3405, "kept where the plan puts it"))
        self.assertGreater(self.score(plan(self.inp)), self.score(literal) * 1.03)


class ClosingStage(Fixture):
    def test_the_closing_pinned_sweep_only_adds_to_the_plan_of_main(self):
        """``PINS`` False is the plan of main (no pin); the production plan scores higher with the potion chosen again for it and carries pins; the stages before it are the same ones."""
        self.assertFalse([e for e in self.before if len(e) > 4 and e[4] == T.PIN_TAG])
        self.assertFalse([e for e in self.before if len(e) > 3 and e[3] == T.FIELD_REASON])
        after = plan(self.inp)
        self.assertNotEqual(after, self.before)
        self.assertGreater(self.score(after), self.score(self.before) * 1.002)            # traced: the owner shape (Meteors at 6.1 s / 39.6 s) and the Mist scan
        self.assertTrue([e for e in after if len(e) > 4 and e[4] == T.PIN_TAG])
        self.assertLessEqual(len(after), 20)

    def test_a_second_round_is_never_below_the_first(self):
        """``PIN_ROUNDS`` = 2 (a polish between two pinned sweeps; the owner's decision, default 1) only adds to the first round's plan."""
        one = plan(self.inp, PIN_ROUNDS=1)
        two = plan(self.inp, PIN_ROUNDS=2)
        self.assertGreaterEqual(self.score(two), self.score(one) * (1 - 1e-9))

    def test_skipped_where_the_sweep_is_skipped(self):
        for knobs in (dict(variant="v4x"), dict(variant="v0")):
            got = plan(self.inp, **knobs)
            self.assertFalse([e for e in got if len(e) > 4 and e[4] == T.PIN_TAG], knobs)
        for extra in (dict(_sens=True), dict(timeline_mode="Average")):
            inp = dict(self.inp, **extra)
            self.assertEqual(P._pinned(fp_mage.model, dict(inp, timeline_potion=0), self.before), self.before, extra)


class FieldScan(Fixture):
    def test_the_rows_only_a_full_build_sees_name_their_skills(self):
        found = A.field_skills(self.base)
        self.assertEqual(found, {"MIST_ERUPTION": (MIST, HAZE)})

    def test_the_scan_is_bounded_never_below_and_moves_only_the_field_skills(self):
        memo, built = {}, []

        def run(entries):
            if entries not in memo:
                built.append(entries)
                memo[entries] = model(self.inp, entries)
            return memo[entries]
        best = objective(self.base, self.ref)
        trace = []
        entries, got, score = A.field_scan(run, self.ref, (self.before, self.base, best), trace)
        self.assertLessEqual(len(built), P.FIELD_BUILDS)
        self.assertGreaterEqual(score, best)
        self.assertGreater(score, best * 1.003)                                          # traced: Poison Mist #1 +0.6 s +0.60 % (pinned), Flame Haze #1 -1.2 s +0.75 % (alone)
        moved = [e for e in entries if e not in self.before and len(e) > 3 and e[3] == T.FIELD_REASON]
        self.assertEqual(len(moved), 1)
        self.assertIn(moved[0][0], (MIST, HAZE))
        self.assertTrue(all(row[0][0].startswith("field scan") for row in trace))
        # a class without the row (or a model that has none): the plan comes back untouched
        with patch.object(A, "field_skills", lambda m: {}):
            self.assertEqual(A.field_scan(run, self.ref, (self.before, self.base, best), None)[0], self.before)
        with patch.object(P, "FIELD_BUILDS", 0):
            self.assertEqual(A.field_scan(run, self.ref, (self.before, self.base, best), None)[0], self.before)


class NoTotalDps(unittest.TestCase):
    def test_the_new_code_reads_no_total_dps(self):
        root = HERE.parents[1] / "engine" / "common"
        for name in ("placement", "pipeline", "anchors", "timeline"):
            text = (root / f"{name}.py").read_text()
            if name == "timeline":
                continue
            self.assertNotIn("total_dps", text.replace("``total_dps``", ""), name)
            self.assertNotIn("BLENDED_GUARD", text, name)


if __name__ == "__main__":
    unittest.main()
