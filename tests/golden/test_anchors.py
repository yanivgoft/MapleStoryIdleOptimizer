#!/usr/bin/env python3
"""ENGINE-ONLY: the anchoring sweep (engine/common/anchors.py, owner decision 2026-12-23) and the rule it ships with: Total DPS is never a decision input.

The motivating case is the owner's Breakthrough 40-2 (FP Mage Lv122, Blaze Wizard Lv4, Total MP 19,349, 'A Little More Boss': boss 0.6 / normal 0.4; fp_mage_owner_breakthrough_40_2_inputs.json).  The plan
the search found before the sweep (``ENGINE_PLAN``, potion 40) cast Meteor Shower #2 at 37.8 s: its three impacts land at 38.9 - 39.05 s inside the player's own Poison Breath stun, just before the
companion's 2.1 s stun (39.38 - 41.50 s) and the second Hexagon stack (40.0 s).  One impact is worth ~93 there and ~231 at 40.0 - 41.0 s; cast later, its first impact lands at 40.1 - 40.3 s: +1.1 % of
the boss branch, +0.8 % of the objective, nothing else moves.  No stage of the search ever evaluated it.

    python3 tests/golden/test_anchors.py        (also pytest-collectable)
"""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.classes import fp_mage  # noqa: E402
from engine.common import anchors as A, placement as P, potion, timeline as T  # noqa: E402
from engine.common.potion import choose_potion  # noqa: E402

BT = json.loads((HERE / "fp_mage_owner_breakthrough_40_2_inputs.json").read_text())
WB = json.loads((HERE / "fp_mage_owner_world_boss_inputs.json").read_text())
BT39 = json.loads((HERE / "fp_mage_owner_breakthrough_inputs.json").read_text())             # the owner's Breakthrough 39-16 (attack speed 68)
METEOR, IFRIT = 54030, 54060
# the plan of the production search BEFORE the sweep (potion 40, as it chose it by Total DPS): Meteor Shower #2 held where the plan 'keeps it', 37.75 s
ENGINE_PLAN = ((52030, 0, 1643, "its stun lands on the boss"), (51030, 1, 23141, "Magic Guard covers the companion stun"), (53020, 0, 6700, "its hits land in the companion stun"),
               (53020, 1, 39700, "its hits land in the companion stun"), (53030, 0, 1560, "kept where the plan puts it"), (54030, 0, 2674, "kept where the plan puts it"),
               (54030, 1, 37748, "kept where the plan puts it"), (54040, 0, 3398, "kept where the plan puts it"), (54060, 0, 19005, "kept where the plan puts it"),
               ("order", (54040, 52030, 53020, 53030, 54030, 54060)), (52040, 0, 930, "polish"))
_CACHE = {}


def breakthrough():
    """(inputs, run, plain branch totals, the engine plan's model, its objective, the sweep's result) of the owner's Breakthrough 40-2, once per process."""
    if not _CACHE:
        d = dict(BT, timeline_potion=40)
        memo = {}

        def run(entries):
            if entries not in memo:
                memo[entries] = fp_mage.model(dict(d, timeline_hold=entries, _probe=True))
            return memo[entries]
        ref = P.branch_totals(run(()))
        base = run(ENGINE_PLAN)
        best = P.objective(base, ref)
        P.STATS["builds"] = 0
        out = A.sweep(run, ref, ENGINE_PLAN, base, best)
        _CACHE.update(d=d, run=run, ref=ref, base=base, best=best, out=out, builds=P.STATS["builds"])
    return _CACHE


def meteor_impacts(model):
    """First scored impact of each Meteor Shower cast (ms): the cast's first event + the 1.0 s the meteors take to land."""
    return [c.events[0] + 1000 for c in model.content.timeline.casts if c.skill == METEOR and c.events]


class WindowTests(unittest.TestCase):
    def test_windows_are_chosen_by_absolute_value_and_stay_apart(self):
        V = [0.0] * 100
        for g in range(10, 16):
            V[g] = 5.0                                  # a wide plateau
        for g in range(40, 43):
            V[g] = 9.0                                  # a narrow, taller one
        V[43], V[44] = 8.95, 8.9                        # within the tolerance of the tall peak, contiguous with it: the same window
        for g in range(70, 90):
            V[g] = 2.0
        found = A.windows(V, 0, 99)
        self.assertEqual([round(w[0]) for w in found], [9, 5, 2])
        self.assertEqual(found[0][1:], (40, 44))
        self.assertEqual(found[1][1:], (10, 15))
        only = A.windows(V, 50, 99)                     # between the limits only
        self.assertEqual([(w[1], w[2]) for w in only], [(70, 89)])
        self.assertLessEqual(len(A.windows([1.0, 0.0] * 50, 0, 99)), A.TOP_WINDOWS)

    def test_a_potion_candidate_is_ranked_by_the_weighted_objective(self):
        """Candidates share the reference of the first one; (1 - w) boss / boss0 + w normal / normal0 decides, Total DPS (the dollar blend) does not."""
        def model(boss, normal):
            return SimpleNamespace(pb_total=boss, pn_total=normal, companion_result=None, monster_type="boss", normal_weight=0.4)
        score = potion._Score()
        a, b, c = score(model(100.0, 1000.0)), score(model(150.0, 600.0)), score(model(100.0, 1100.0))
        self.assertEqual(a, 1.0)
        self.assertAlmostEqual(b, 0.6 * 1.5 + 0.4 * 0.6)                       # the boss gains 50 %, the pack loses 40 %: above the first although the dollar blend is lower
        self.assertAlmostEqual(c, 0.6 + 0.4 * 1.1)
        self.assertGreater(b, c)
        self.assertLess(150.0 + 600.0, 100.0 + 1000.0)


class BreakthroughMeteor(unittest.TestCase):
    def test_the_second_meteor_lands_its_first_impact_inside_the_companions_stun(self):
        c = breakthrough()
        before = meteor_impacts(c["base"])
        after = meteor_impacts(c["out"][1])
        self.assertTrue(38900 <= before[1] < 39050)                              # the engine plan: inside the player's own stun, before the companion's
        self.assertTrue(39380 <= after[1] <= 41500, after)                       # the sweep: inside the companion's 2.1 s stun (39.38 - 41.50 s)
        self.assertGreater(after[1], 40000)                                      # ... and past the second Hexagon stack

    def test_the_objective_rises_by_half_a_percent_and_the_boss_gains(self):
        c = breakthrough()
        entries, model, score = c["out"]
        self.assertGreaterEqual(score / c["best"], 1.005)
        self.assertAlmostEqual(P.objective(model, c["ref"]), score, places=12)
        boss0, normal0 = P.branch_totals(c["base"])
        boss1, normal1 = P.branch_totals(model)
        self.assertGreater(boss1 / boss0, 1.008)                                 # (the first move alone is +1.1 % of the boss branch)
        self.assertGreater(normal1 / normal0, 0.99)

    def test_the_sweep_is_bounded_deterministic_and_never_below_its_start(self):
        c = breakthrough()
        self.assertLessEqual(c["builds"], P.ANCHOR_BUILDS)
        again = A.sweep(c["run"], c["ref"], ENGINE_PLAN, c["base"], c["best"])
        self.assertEqual(again[0], c["out"][0])
        # a plan that is already the sweep's own is not worsened, and a zero budget changes nothing
        self.assertGreaterEqual(A.sweep(c["run"], c["ref"], c["out"][0], c["out"][1], c["out"][2])[2], c["out"][2])
        self.assertEqual(A.sweep(c["run"], c["ref"], ENGINE_PLAN, c["base"], c["best"], builds=0)[0], ENGINE_PLAN)

    def test_the_hold_is_a_floor_the_rotation_respects(self):
        c = breakthrough()
        entries, model, _ = c["out"]
        casts = [x.start for x in model.content.timeline.casts if x.skill == METEOR]
        for entry in entries:
            if entry[0] == METEOR and entry[1] < len(casts):
                self.assertGreaterEqual(casts[entry[1]], entry[2] - 1)


class OwnerWorldBoss(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = dict(WB, timeline_potion=choose_potion(fp_mage.model, WB))
        cls.hold = P._choose(fp_mage.model, d)
        cls.model = fp_mage.model(dict(d, timeline_hold=cls.hold, _probe=True))

    def test_the_boss_branch_stays_at_the_1_42e17_of_the_pipeline(self):
        self.assertGreaterEqual(P.branch_totals(self.model)[0], 1.42e17)

    def test_ifrits_three_window_hits_are_inside_the_second_window(self):
        """Three hits, 4 s apart, in the 10 s window with 2 s of slack: all three inside.  The model keeps the last one 0.3 - 0.6 s before the window's end because centring costs 0.5 - 0.8 % of the objective
        (the other four hits move onto weaker moments): the recentering move is judged by the full model and refused (KNOWN_GAPS "Placement pipeline")."""
        hits = sorted(at for at, _ in self.model.impact_samples["IFRIT"][0])
        inside = [at for at in hits if 59000 <= at < 69000]
        self.assertEqual(len(inside), 3, hits)
        self.assertGreaterEqual(69000 - inside[-1], 250)
        self.assertGreaterEqual(inside[0] - 59000, 250)

    def test_the_meteors_land_inside_the_windows_with_margin(self):
        impacts = sorted(at for at, _ in self.model.impact_samples["METEOR_SHOWER_BURST"][0])
        self.assertEqual(len(impacts), 6)
        for at in impacts:
            window = next(((a, b) for a, b in ((24000, 34000), (59000, 69000)) if a <= at < b), None)
            self.assertIsNotNone(window, impacts)
            self.assertGreaterEqual(window[1] - at, 500, impacts)                # (the V4 plan's first Meteor sat 0.1 - 0.2 s inside the first window's end)


class TwoSeeds(unittest.TestCase):
    """The first MP-potion moment the caller hands over is only the SEED of a placement search (``placement._seeded``): chosen on the plain rotation by the objective, it can strand the search (the owner's
    Breakthrough 39-16 at 62 % attack speed: potion 80 ends 3.1 % below the 2026-12-22 plan, the lowest seed ends above it).  The search therefore also runs from the lowest threshold and keeps the
    plan that scores higher with the potion chosen again for it."""

    @staticmethod
    def final(inp, seeds):
        with patch.object(P, "SEEDS", seeds):
            P._CACHE.clear()
            seed = dict(inp, timeline_potion=choose_potion(fp_mage.model, inp))
            hold = P.choose_hold(fp_mage.model, seed)
        pot = potion.choose_after_hold(fp_mage.model, dict(seed, timeline_hold=hold)) if hold else seed["timeline_potion"]
        ref = P.branch_totals(fp_mage.model(dict(seed, timeline_hold=())))                     # one reference for both: the plain rotation at the caller's seed
        return P.objective(fp_mage.model(dict(seed, timeline_hold=hold, timeline_potion=pot)), ref)

    def test_the_second_seed_never_scores_below_the_first_and_rescues_a_stranded_search(self):
        for speed, rescue in ((62, 1.03), (54, 1.005)):                                          # (measured: one seed 1.0755, two 1.1135 at 62; 1.1182 / 1.1270 at 54; the 2026-12-22 search 1.1102 / 1.0957)
            inp = dict(BT39, attack_speed=speed)
            one, two = self.final(inp, 1), self.final(inp, 2)
            self.assertGreaterEqual(two, one * (1 - 1e-9), speed)
            self.assertGreater(two, one * rescue - 1e-12, (speed, one, two))

    def test_one_seed_is_the_callers_search_and_a_pinned_lowest_seed_is_searched_once(self):
        inp = dict(BT39, attack_speed=62)
        low = potion.lowest(fp_mage.model, inp)
        self.assertEqual(low, T.potion_candidates("fp_mage")[0])
        d = dict(inp, timeline_potion=low)
        with patch.object(P, "SEEDS", 2):
            P._CACHE.clear()
            P.STATS["builds"] = 0
            P.choose_hold(fp_mage.model, d)
            builds_two = P.STATS["builds"]
        with patch.object(P, "SEEDS", 1):
            P._CACHE.clear()
            P.STATS["builds"] = 0
            P.choose_hold(fp_mage.model, d)
        self.assertEqual(builds_two, P.STATS["builds"])                                           # the seed IS the lowest: no second search, no comparison builds


if __name__ == "__main__":
    unittest.main()
