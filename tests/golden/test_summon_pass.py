#!/usr/bin/env python3
"""ENGINE-ONLY: the full-model summon pass (``placement._summon_pass``, owner decision 2026-12-23).  (The chip potion search that ran before it is gone with the potion search, 2026-12-24.)

The companion model scores its three candidate summon moments in closed form and cannot see what runs through the LEADER's rotation (Bishop's buff, the haste companions: ``support_plan``).  The pass
judges each distinct candidate moment by a full build with ``placement.objective`` (never Total DPS), through the hold tag ``MUSIC_SUMMON`` - honoured with or without the Old Music Box - and, for a companion
that changes the leader's rotation, moves one cast to the summon (``support_pass``, what World Boss always did).  On the owner's 40-2 fixture the fifth-kill Chalice clock
changes the rotation. Compare the Bishop plan against both the incumbent and the late summon (since 2026-12-25 the Bishop companion makes the leader's first potion come at 60 %: no alignment pays there; the Bow Master's does).

    python3 tests/golden/test_summon_pass.py        (also pytest-collectable)
"""
import json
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
from engine.common import goals, placement as P  # noqa: E402
from engine.common.timeline import MUSIC_SUMMON  # noqa: E402

# Blaze Wizard Lv4, Total MP 19,349.  The numbers below were traced under boss 0.6 / normal 0.4 ('A Little More Boss' of the profile); the Breakthrough weights are derived from the goal progress since
# 2026-12-24 (0.4747 here), so the weights these plans were traced with are pinned through the engine input ``_goal`` (the summon pass is what is tested, not the weights)
BT = dict(json.loads((HERE / "fp_mage_owner_breakthrough_40_2_inputs.json").read_text()), _goal=goals.Goal(0.4, None, None, None))
CB = json.loads((HERE / "fp_mage_owner_chapter_boss_inputs.json").read_text())                # Wind Archer, wears the Old Music Box
BISHOP = dict(BT, companion_choice="Bishop", companion_level=4)


def plan(inp, **knobs):
    """(the inputs, the plan ``choose_hold`` returns) with the given module knobs (a fresh search each time)."""
    with patch.multiple(P, **{"SUMMON_PASS": P.SUMMON_PASS, **knobs}):
        P._CACHE.clear()
        seed = dict(inp)
        return seed, P.choose_hold(fp_mage.model, seed)


def score(seed, hold):
    """The objective of ``hold`` against the plain rotation."""
    ref = P.branch_totals(fp_mage.model(dict(seed, timeline_hold=())))
    return P.objective(fp_mage.model(dict(seed, timeline_hold=hold)), ref)


def summon_of(seed, hold):
    return fp_mage.model(dict(seed, timeline_hold=hold)).companion_result["s"]


def tags(hold):
    return [e for e in hold if e[0] == MUSIC_SUMMON]


class Bishop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # the weighted winner is tested (``CLEAR_RULE`` off), like ``Alignment`` below: at chapter 40 nothing clears, and the replay-ranked clear rule picks by the goal progress (engine/common/goals.py), which
        # is not what the summon pass judges
        cls.seed, cls.off = plan(BISHOP, SUMMON_PASS=False, CLEAR_RULE=False)
        _, cls.on = plan(BISHOP, CLEAR_RULE=False)
        _, cls.tag_only = plan(BISHOP, SUMMON_ALIGN=False, CLEAR_RULE=False)

    def test_the_pass_keeps_the_six_second_summon_when_nothing_scores_higher(self):
        """Bishop in the owner's Breakthrough 40-2.  Before e0331e0 (the offline integer boss clock) the pass found +1.8 % here by moving the summon to 20 s; under the new clock the incumbent scored highest; under
        the constant potion rule (2026-12-24, first potion at 40 %) the pass found +5.1 % (1.377 against 1.312) by ALIGNING one cast to the 6 s summon.  Since the Bishop companion's pulse is an MP mark of the
        potion rule (2026-12-25: its 50 % mark, first potion at 60 % - the leader drinks earlier to keep the +8 % Final Damage pulse) no alignment pays any more: the pass-off plan scores 1.248, the pass changes
        nothing (the same plan, no tag, the 6 s summon), and the late summon (20 s, with or without an aligned cast) scores 1.082, far below.  The alignment itself is pinned with the Bow Master below."""
        chosen = score(self.seed, self.on)
        self.assertEqual(self.on, self.off)
        self.assertEqual(self.tag_only, self.off)
        self.assertEqual(tags(self.on), [])
        self.assertAlmostEqual(summon_of(self.seed, self.on), 6.0)
        self.assertAlmostEqual(chosen, 1.2479, places=3)
        late = self.on + ((MUSIC_SUMMON, 0, 20000),)
        self.assertAlmostEqual(summon_of(self.seed, late), 20.0)
        self.assertGreater(chosen, score(self.seed, late) * 1.1)                                                  # the late summon gets Chalice but loses more player damage than it gains

    def test_the_alignment_is_never_below_the_summon_alone_and_never_below_the_incumbent(self):
        self.assertGreaterEqual(score(self.seed, self.on), score(self.seed, self.tag_only) * (1 - 1e-9))
        self.assertGreaterEqual(score(self.seed, self.tag_only), score(self.seed, self.off) * (1 - 1e-9))


class Alignment(unittest.TestCase):
    def test_a_haste_companion_gets_a_cast_moved_to_its_summon_when_that_pays(self):
        """Bow Master in the owner's Breakthrough 40-2: no other summon moment scores higher, but moving one cast to the 6 s summon (the World Boss companion timing, now run for every content with a companion that
        changes the leader's rotation) does: +1.8 % of the objective, no summon tag."""
        inp = dict(BT, companion_choice="Bow Master", companion_level=4)
        # the weighted winner is tested (``CLEAR_RULE`` off): at chapter 40 nothing clears, and since 2026-12-24 ``rush_replay.fastest_clear`` ranks such plans by the need-weighted goal progress
        # (engine/common/goals.py), which prefers the plan WITHOUT the aligned cast here (progress normal 51.0 % / boss 67.1 % against 48.5 % / 67.3 %: 0.6064 against 0.5977 at weight 0.4, objective 1.338
        # against 1.3729) - the replay's decision, not the pass's
        seed, off = plan(inp, SUMMON_PASS=False, CLEAR_RULE=False)
        _, tag_only = plan(inp, SUMMON_ALIGN=False, CLEAR_RULE=False)
        _, on = plan(inp, CLEAR_RULE=False)
        self.assertEqual(tag_only, off)
        self.assertEqual(tags(on), [])
        self.assertTrue(any(len(e) in (4, 5) and e[3] == "align with companion summon" for e in on), on)           # (a 5th element "pin" = the closing pinned sweep kept the cast where the alignment put it)
        self.assertGreater(score(seed, on), score(seed, off) * 1.01)
        self.assertAlmostEqual(summon_of(seed, on), 6.0)


class IncumbentKept(unittest.TestCase):
    def test_a_companion_whose_closed_form_choice_is_right_keeps_it(self):
        """Blaze Wizard in the same Breakthrough: no candidate scores higher, the plan is the pass-off plan (a tie keeps the incumbent) and carries no summon tag."""
        seed, off = plan(BT, SUMMON_PASS=False)
        _, on = plan(BT)
        self.assertEqual(on, off)
        self.assertEqual(tags(on), [])
        self.assertGreaterEqual(score(seed, on), score(seed, off) * (1 - 1e-9))


class BoxEquipped(unittest.TestCase):
    def test_the_old_music_box_passes_decide_and_the_summon_pass_changes_nothing_with_them(self):
        """With the Old Music Box (the owner's Chapter Boss profile) its own passes decide the summon and the general pass leaves the plan bit-identical, with or without the pass (the box's behaviour is
        unchanged: the tag was always honoured with it).  Under the constant MP potion rule (2026-12-24) the box passes set no tag for Bishop any more (it was at 20 s) and both companions summoned at 36.4 s;
        with the Bishop companion's pulse as an MP mark of the rule (2026-12-25: first potion at 60 %) the box's passes put the Bishop's summon back at 20 s (the tag), the FP Mage companion stays at 36.4 s."""
        for companion, expected, summon in (("Bishop", [20000], 20.0), ("FP Mage", [], 36.4)):
            inp = dict(CB, companion_choice=companion, companion_level=4)
            seed, off = plan(inp, SUMMON_PASS=False)
            _, on = plan(inp)
            self.assertEqual(on, off, companion)
            self.assertEqual([e[2] for e in tags(on)], expected, companion)
            self.assertAlmostEqual(summon_of(seed, on), summon, places=1, msg=companion)


class Skips(unittest.TestCase):
    def count(self, inp, **knobs):
        with patch.multiple(P, **{"SUMMON_PASS": P.SUMMON_PASS, **knobs}):
            P.STATS["builds"] = 0
            built = []
            real = fp_mage.model

            def counting(d):
                built.append(d)
                return real(d)
            seed = dict(inp)
            entries = P._choose(real, seed)
            before = len(built)
            out = P._summon_pass(counting, seed, entries)
            return entries, out, len(built) - before

    def test_skipped_cases_build_nothing_and_change_nothing(self):
        # a pinned summon, a duel, World Boss (its own pass), no companion
        for label, inp in (("manual summon", dict(BISHOP, timeline_summon=12)), ("PvP", dict(BISHOP, content_type="PvP")), ("World Boss", dict(BISHOP, content_type="World Boss")),
                           ("no companion", dict(BT, companion_choice="None", companion_level=0))):
            seed = dict(inp)
            seen = []

            def counting(d, seen=seen):
                seen.append(d)
                return fp_mage.model(d)
            self.assertEqual(P._summon_pass(counting, seed, ()), (), label)
            self.assertEqual(seen, [], label)

    def test_a_single_branch_content_with_a_companion_that_keeps_the_rotation_is_skipped(self):
        """Chapter Boss is boss only (weight 0) and the FP Mage companion does not change the leader's rotation: the closed-form choice is the objective there - one build (the incumbent), no candidates."""
        inp = dict(CB, companion_choice="FP Mage", companion_level=4)
        entries, out, built = self.count(inp)
        self.assertEqual(out, entries)
        self.assertEqual(tags(out), [])
        self.assertLessEqual(built, 1)


class TagWithoutBox(unittest.TestCase):
    def test_the_tag_pins_the_summon_with_or_without_the_old_music_box(self):
        """The hold tag ``MUSIC_SUMMON`` set the companion's summon only when the Old Music Box was equipped; since 2026-12-23 it does for everyone (the box's own behaviour is unchanged)."""
        for artifacts in ([], [dict(key="old_music_box", star=1)]):
            inp = dict(BT, artifacts=artifacts)
            for at in (12000, 20000):
                model = fp_mage.model(dict(inp, timeline_hold=((MUSIC_SUMMON, 0, at),)))
                self.assertAlmostEqual(model.companion_result["s"], at / 1000, msg=(artifacts, at))
            self.assertEqual(fp_mage.model(dict(inp, timeline_hold=((MUSIC_SUMMON, 0, 12000),), timeline_summon=15)).companion_result["s"], 15.0)      # a manual summon wins
        free = fp_mage.model(dict(BT, artifacts=[], timeline_hold=()))
        self.assertEqual(free.content.timeline.summon, 0)                                                      # no tag, no pin: the closed-form choice

    def test_a_plan_with_a_tag_is_left_alone_by_the_pass(self):
        seed = dict(BISHOP)
        tagged = ((MUSIC_SUMMON, 0, 12000),)
        self.assertEqual(P._summon_pass(fp_mage.model, seed, tagged), tagged)


if __name__ == "__main__":
    unittest.main()
