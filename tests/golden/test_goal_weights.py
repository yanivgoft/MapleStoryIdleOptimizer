#!/usr/bin/env python3
"""ENGINE-ONLY: the Chapter Breakthrough boss / normal weights from the GOAL PROGRESS of the character's baseline (owner decision 2026-12-23: 'our math should do it on its own'; engine/common/goals.py).

    python3 tests/golden/test_goal_weights.py        (also pytest-collectable)

* the formula: the owner's example (90 % normal / 75 % boss -> 40 : 60), the 20 % residual (a goal at 100 % keeps weight 20, at >= 120 % weight 0, both met -> equal), the numerical floor;
* the progress is the inverse of the damage multiplier at which the replay just reaches the goal, and does not depend on the weight the baseline was built with (no circularity);
* the weights are computed ONCE per character and read by every consumer (the model, the placement search, Sensitivity blocks, the what-if baselines of the Stat values);
* stages without replay data and Average mode fall back to Equal weights and say so; the dropdown is ignored for Breakthrough, still honoured for Hero Dungeon and in the frozen workbooks' legacy mode;
* the owner's profile at 40-2: the derived weights against the old 'A Little More Boss'.
"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import sensitivity  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from engine.common import factors, goals as G, placement as P, potion  # noqa: E402
from engine.common.rush_replay import report  # noqa: E402
from engine.data.rush_hp import STAGES  # noqa: E402

OWNER = json.loads((HERE / "fp_mage_owner_breakthrough_40_2_inputs.json").read_text())      # profile (4), Breakthrough 40-2, Blaze Wizard Lv4, 'A Little More Boss'
NO_STRIP = dict(OWNER, typed_includes_artifacts=False)       # (one derivation per build: the typed-artifact strip would run a probe build of its own)


def baseline(inputs):
    """The baseline build ``goals`` measures: the plain rotation, the fallback potion rule."""
    return fp_mage.model(dict(inputs, timeline_hold=(), timeline_potion=None, _no_sweet_spot=True, _goal=G.BASELINE))


class Formula(unittest.TestCase):
    def test_the_owners_example_90_and_75_give_40_to_60(self):
        self.assertAlmostEqual(G.raw_weight(0.90, 0.75), 30 / 75)             # distances 120 - 90 = 30 and 120 - 75 = 45
        self.assertAlmostEqual(G.weight_of(0.90, 0.75), 0.40)
        self.assertAlmostEqual(1 - G.weight_of(0.90, 0.75), 0.60)

    def test_a_goal_at_100_keeps_the_residual_20_and_a_goal_at_120_keeps_nothing(self):
        self.assertAlmostEqual(G.raw_weight(1.00, 0.75), 0.20 / (0.20 + 0.45))
        self.assertAlmostEqual(G.raw_weight(0.75, 1.00), 0.45 / (0.45 + 0.20))
        self.assertEqual(G.raw_weight(1.20, 0.75), 0.0)                         # the normal goal is met by 120 %: weight 0
        self.assertEqual(G.raw_weight(0.75, 1.20), 1.0)
        self.assertEqual(G.raw_weight(1.5, 0.75), 0.0)                          # progress beyond 120 % is worth nothing
        self.assertEqual(G.raw_weight(1.2, 1.2), G.EQUAL)                       # both met: nothing matters, equal weights
        self.assertEqual(G.raw_weight(2.0, 1.3), G.EQUAL)

    def test_the_numerical_floor_keeps_both_branches_in_the_model(self):
        self.assertEqual(G.weight_of(1.2, 0.75), G.FLOOR)                       # a branch with weight exactly 0 would read as a single-branch content (status engine, display)
        self.assertEqual(G.weight_of(0.75, 1.2), 1 - G.FLOOR)
        for p_n, p_b in ((0.05, 0.05), (1.2, 1.2), (0.3, 0.9), (0.9, 0.3), (1.0, 1.1)):
            self.assertTrue(0 < G.weight_of(p_n, p_b) < 1)

    def test_the_goal_further_away_gets_the_larger_weight(self):
        self.assertGreater(G.weight_of(0.5, 0.9), G.weight_of(0.7, 0.9))        # the normal goal is further: more weight on the normals
        self.assertLess(G.weight_of(0.9, 0.5), G.weight_of(0.9, 0.7))
        self.assertAlmostEqual(G.weight_of(0.8, 0.8), 0.5)

    def test_the_need_weighted_progress_stops_counting_at_120_percent(self):
        self.assertAlmostEqual(G.need_weighted_progress(0.4, 0.9, 0.75), 0.4 * 0.9 + 0.6 * 0.75)
        self.assertAlmostEqual(G.need_weighted_progress(0.4, 3.0, 0.75), 0.4 * 1.2 + 0.6 * 0.75)


class Progress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = baseline(OWNER)
        cls.p = G.progress(cls.model)

    def test_the_owner_profile_at_40_2_has_its_pack_goal_further_along_than_its_boss_goal(self):
        p_n, p_b = self.p
        # traced 0.866 / 0.527 since the replay rules of 2026-12-24 (survivors first: the boss is hit only once the normals ahead of him are gone or an attack's area covers him; before:
        # 0.757 / 0.710 with the boss claiming a slot first)
        self.assertTrue(0.82 < p_n < 0.91 and 0.48 < p_b < 0.58, self.p)
        self.assertGreater(p_n, p_b)

    def test_progress_is_the_inverse_of_the_damage_multiplier_that_just_reaches_the_goal(self):
        for which, value in zip(("normal", "boss"), self.p):
            self.assertTrue(G._reached(self.model, which, value * 0.98, 57), which)          # a little less than the progress: reached with its damage scaled by 1 / p
            self.assertFalse(G._reached(self.model, which, value * 1.02, 57), which)

    def test_the_replay_with_unit_scale_is_the_plain_replay(self):
        self.assertEqual(report(self.model, outcome_only=True), report(self.model, outcome_only=True, scale=(1., 1.)))

    def test_the_weight_the_baseline_is_built_with_changes_nothing(self):
        for w in (0.3, 0.7):
            other = fp_mage.model(dict(OWNER, timeline_hold=(), timeline_potion=None, _no_sweet_spot=True, _goal=G.Goal(w, None, None, "baseline")))
            self.assertEqual(G.progress(other), self.p)

    def test_a_stronger_character_is_further_along(self):
        stronger = G.progress(baseline(dict(OWNER, flat_attack=OWNER["flat_attack"] * 2)))
        self.assertGreater(stronger[0], self.p[0])
        self.assertGreater(stronger[1], self.p[1])

    def test_both_goals_met_by_120_percent_read_exactly_120(self):
        easy = G.progress(baseline(dict(OWNER, chapter_stage="32-2")))
        self.assertEqual(easy, (G.MARGIN, G.MARGIN))
        self.assertEqual(G.weight_of(*easy), G.EQUAL)


class Wiring(unittest.TestCase):
    def test_the_derived_weight_is_the_one_every_consumer_reads_and_it_is_computed_once(self):
        G._CACHE.clear()
        P._CACHE.clear()
        potion._CACHE.clear()
        G.STATS.update(derived=0, replays=0)
        P.STATS["builds"] = 0
        m = fp_mage.model(NO_STRIP)
        goal = m.raw_inputs["_goal"]
        self.assertIsNone(goal.reason)
        self.assertEqual(m.normal_weight, goal.weight)
        self.assertEqual(m.content.normal_weight, goal.weight)
        self.assertAlmostEqual(goal.weight, G.weight_of(goal.p_normal, goal.p_boss))
        self.assertEqual(G.STATS["derived"], 1, "one derivation per character, whatever number of candidate plans the search builds")
        self.assertGreater(P.STATS["builds"], 30)
        result = m.result()
        self.assertEqual(result["weights"], dict(boss=1 - goal.weight, normal=goal.weight))
        self.assertEqual(result["derived"]["normal_weight"], goal.weight)
        self.assertEqual(result["goals"]["source"], "replay")
        self.assertAlmostEqual(result["goals"]["normal_progress"], 100 * goal.p_normal)
        self.assertAlmostEqual(result["goals"]["boss_progress"], 100 * goal.p_boss)
        self.assertEqual(P.branch_weight(m), goal.weight)                                   # the placement objective reads it
        derived = G.STATS["derived"]
        again = fp_mage.model(NO_STRIP)
        self.assertEqual(G.STATS["derived"], derived)                                       # memoised per character
        self.assertEqual(again.normal_weight, goal.weight)

    def test_the_weights_come_from_the_character_not_from_the_plan_being_searched(self):
        key = lambda inputs: G.inputs_json(G.character_of(inputs))
        plain = dict(NO_STRIP)
        for extra in (dict(timeline_hold=((54030, 0, 5000, "x"),)), dict(timeline_potion=40), dict(_probe=True), dict(_sens={"want_comp_host": True}), dict(_support_probe=True),
                      dict(_goal=G.Goal(0.3, None, None, None))):
            self.assertEqual(key(dict(plain, **extra)), key(plain), extra)
        self.assertNotEqual(key(dict(plain, flat_attack=1)), key(plain))                    # a different character is another key

    def test_sensitivity_blocks_and_what_if_baselines_read_the_same_weights(self):
        G._CACHE.clear()
        base = sensitivity._Base(dict(NO_STRIP), class_module=fp_mage)
        goal = base.inputs["_goal"]
        self.assertEqual(base.w, goal.weight)
        self.assertEqual(base.typed_inputs["_goal"], goal)                                  # the Stat values' re-plans from the typed values (levels, Attack Speed) carry it
        derived = G.STATS["derived"]
        for overrides in ({"damage": NO_STRIP["damage"] + 50.0}, {"skill_lvl_3rd": NO_STRIP["skill_lvl_3rd"] + 5}, {"attack_speed": NO_STRIP["attack_speed"] + 3}):
            block = base.module.model(base._block_inputs(overrides, {}))
            self.assertEqual(block.normal_weight, goal.weight, overrides)                   # a what-if of the character keeps the character's weights
        self.assertEqual(G.STATS["derived"], derived, "no block derives weights of its own")

    def test_a_derived_goal_survives_a_json_round_trip_of_the_inputs(self):
        goal = fp_mage.model(NO_STRIP).raw_inputs["_goal"]
        self.assertEqual(G.coerce(json.loads(json.dumps(goal))), goal)
        self.assertEqual(G.coerce(None), None)


class Fallbacks(unittest.TestCase):
    def test_stages_without_replay_data_use_equal_weights_and_say_so(self):
        have = {chapter for chapter, _ in STAGES}
        self.assertEqual((min(have), max(have)), (20, 50))
        self.assertNotIn((20, 1), STAGES)                                                   # stage 1 of a chapter has no table
        for stage in ("12-3", "19-9", "20-1", "51-2", "55-2"):
            goal = G.resolve(fp_mage.model, dict(NO_STRIP, chapter_stage=stage))
            self.assertEqual((goal.weight, goal.p_normal, goal.p_boss), (0.5, None, None), stage)
            self.assertIn("no data for stage", goal.reason, stage)
            self.assertIn("Equal (50 % / 50 %)", G.note(goal), stage)
        self.assertIsNone(G.resolve(fp_mage.model, dict(NO_STRIP, chapter_stage="40-2")).reason)

    def test_the_result_of_a_fallback_stage_carries_the_note_and_the_goals_block(self):
        m = fp_mage.model(dict(NO_STRIP, chapter_stage="12-3"))
        self.assertEqual(m.normal_weight, 0.5)
        result = m.result()
        self.assertTrue(any("Equal (50 % / 50 %)" in n and "no data for stage 12-3" in n for n in result["notes"]), result.get("notes"))
        self.assertEqual((result["goals"]["source"], result["goals"]["normal_progress"], result["goals"]["boss_progress"]), ("equal", None, None))

    def test_average_mode_has_no_replay_and_uses_equal_weights(self):
        m = fp_mage.model(dict(NO_STRIP, timeline_mode="Average"))
        self.assertEqual(m.normal_weight, 0.5)
        self.assertTrue(any("timeline is off" in n for n in m.result()["notes"]))

    def test_a_stage_with_data_is_derived_without_a_note(self):
        m = fp_mage.model(NO_STRIP)
        self.assertFalse(any("weights" in n for n in m.result().get("notes", ())))


class TheDropdown(unittest.TestCase):
    def test_the_emphasis_is_ignored_for_breakthrough(self):
        for choice in ("More Normal", "Equal", "More Boss"):
            goal = G.resolve(fp_mage.model, dict(NO_STRIP, boss_normal_weight_choice=choice, chapter_stage="12-3"))
            self.assertEqual(goal.weight, 0.5, choice)                                      # (the old 'More Normal' counted 0.7)
        a = fp_mage.model(dict(NO_STRIP, boss_normal_weight_choice="More Normal"))
        b = fp_mage.model(dict(NO_STRIP, boss_normal_weight_choice="More Boss"))
        self.assertEqual(a.normal_weight, b.normal_weight)
        self.assertEqual(a.total_dps, b.total_dps)
        self.assertIsNone(a.raw_inputs["boss_normal_weight_choice"])

    def test_the_emphasis_still_applies_to_hero_dungeon(self):
        base = dict(fp_mage.defaults("Hero Dungeon"), level=122, total_mp=19349, timeline_mode="Timeline")
        for choice, w in (("More Normal", 0.7), ("Equal", 0.5), ("More Boss", 0.3)):
            m = fp_mage.model(dict(base, boss_normal_weight_choice=choice))
            self.assertAlmostEqual(m.normal_weight, w)
            self.assertNotIn("goals", m.result())

    def test_the_schema_offers_the_emphasis_to_hero_dungeon_only(self):
        field = next(f for f in fp_mage.schema()["fields"] if f["key"] == "boss_normal_weight_choice")
        self.assertEqual(field["applicable"], ["Hero Dungeon"])
        self.assertIsNone(fp_mage.defaults("Breakthrough")["boss_normal_weight_choice"])

    def test_the_frozen_workbooks_legacy_mode_keeps_the_dropdown(self):
        with factors.legacy_clamp():
            m = fp_mage.model(dict(OWNER, boss_normal_weight_choice="More Boss", typed_includes_artifacts=False, timeline_mode="Average"))
        self.assertAlmostEqual(m.normal_weight, 0.3)
        self.assertNotIn("goals", m.result())


class OwnerProfile(unittest.TestCase):
    """Breakthrough 40-2, the owner's profile: 'A Little More Boss' (normal 0.4) against the derived weights."""

    def test_the_derived_weights_replace_a_little_more_boss(self):
        G._CACHE.clear()
        m = fp_mage.model(NO_STRIP)
        goal = m.raw_inputs["_goal"]
        self.assertTrue(0.31 < goal.weight < 0.35, goal)                                    # traced 0.331 (distances 0.334 : 0.673): the boss goal is the one that is far (0.4747 before the replay rules of 2026-12-24)
        # the same plan scored under the two weights: the pack counts more now
        plan = m.raw_inputs["timeline_hold"]
        ref = P.branch_totals(fp_mage.model(dict(NO_STRIP, timeline_hold=(), _probe=True)))
        now = fp_mage.model(dict(NO_STRIP, timeline_hold=plan, _probe=True))
        before = fp_mage.model(dict(NO_STRIP, timeline_hold=plan, _probe=True, _goal=G.Goal(0.4, None, None, None)))
        self.assertEqual((now.normal_weight, before.normal_weight), (goal.weight, 0.4))
        self.assertNotEqual(P.objective(now, ref), P.objective(before, ref))


if __name__ == "__main__":
    unittest.main()
