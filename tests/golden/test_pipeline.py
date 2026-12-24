#!/usr/bin/env python3
"""ENGINE-ONLY: the placement pipeline - ATTACKS FIRST, BUFFS SECOND, then POLISH (engine/common/pipeline.py, owner decision 2026-12-22).

The owner's FP Mage World Boss profile (fp_mage_owner_world_boss_inputs.json: Wind Archer Lv5, Total MP 18,602, KO windows (24, 34) and (59, 69) s worth x3.85, Old Music Box) is the regression:
the old plan (the climbs + the per-skill scheduler, ``placement.variant("v0")``) cast Meditation / Infinity at their natural times (0.4 / 30.4 / 60.8 s) and Meteor x3 at 2.8 / 36.7 / 70.7 s, none of
them inside a knockdown window; the pipeline casts the two buffs twice around the windows and the two Meteors inside them.

    python3 tests/golden/test_pipeline.py        (also pytest-collectable)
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
from engine.classes import fp_mage  # noqa: E402
from engine.common import pipeline as PL, placement as P, schedule as S  # noqa: E402
from engine.common.potion import choose_potion  # noqa: E402

OWNER = json.loads((HERE / "fp_mage_owner_world_boss_inputs.json").read_text())
KO = ((24000, 34000), (59000, 69000))
METEOR, INFINITY, MEDITATION, NIMBLE = 54030, 54050, 52040, 9000

_CASE = {}


def owner_plans():
    """{variant: (model of the plan, plain rotation, objective, builds, hold)} of the owner's World Boss for the old and the production search, searched once per process."""
    if not _CASE:
        d = dict(OWNER, timeline_potion=choose_potion(fp_mage.model, OWNER))
        plain = fp_mage.model(dict(d, timeline_hold=(), _probe=True))
        ref = P.branch_totals(plain)
        for name in ("v0", P.DEFAULT_VARIANT):
            with P.variant(name):
                P.STATS["builds"] = 0
                hold = P._choose(fp_mage.model, d)
                builds = P.STATS["builds"]
            model = fp_mage.model(dict(d, timeline_hold=hold, _probe=True))
            _CASE[name] = (model, plain, P.objective(model, ref), builds, hold)
    return _CASE


def casts_of(model, skill):
    return [c.start for c in model.content.timeline.casts if c.skill == skill and c.start < 75000]


def ko_share(model):
    """Share of the boss branch's damage that lands inside the two knockdown windows."""
    inside = total = 0.0
    for key, (samples, (boss, normal)) in model.impact_samples.items():
        weight = sum(w for _, w in samples) or 1.0
        total += boss
        inside += boss * sum(w for at, w in samples if any(a <= at < b for a, b in KO)) / weight
    return inside / total


class StubSkill:
    """The part of ``schedule.Skill`` the chain programme reads."""

    def __init__(self, values, cd):
        self.owned = [None] * 4
        self.cd = cd
        self._values = values

    def value(self, search, j, G):
        return self._values[min(j, len(self._values) - 1)]

    def expected(self, search, j, G, w):
        return self.value(search, j, G)


class PureTests(unittest.TestCase):
    def test_shared_grid_matches_independent_weights(self):
        for arts in ([], [dict(key="candle", star=1)]):
            model = fp_mage.model(dict(OWNER, artifacts=arts, timeline_hold=(), _probe=True))
            curves = P._Curves(model, P.branch_totals(model))
            for key in curves.unit:
                grid = curves.curve(key)
                self.assertEqual(grid, [curves.value(i * P.GRID_MS, key) for i in range(len(grid))])
            if not arts:
                self.assertLess(len(curves.weights), len(curves.unit))

    def test_chain_slides_to_the_middle_of_a_plateau(self):
        """Ifrit-like value: a flat top of 11 cells (a window with slack); without ``center`` the earliest moment wins, with it the middle."""
        V = [0.0] * 50
        for g in range(10, 21):
            V[g] = 5.0
        free = [True] * 50
        skill = StubSkill([V], cd=30 * S.P.GRID_MS)             # (a cooldown longer than the plateau: one cast)
        self.assertEqual(S.chain(skill, None, 50, free)[1], [10])
        self.assertEqual(S.chain(skill, None, 50, free, center=0.01)[1], [15])
        # two plateaus, casts at least 25 cells apart: each slides as far to its middle as the other cast's cooldown allows (the later one first frees room for the earlier)
        V2 = list(V)
        for g in range(36, 46):
            V2[g] = 4.0
        skill = StubSkill([V2, V2], cd=25 * S.P.GRID_MS)
        self.assertEqual(S.chain(skill, None, 50, free)[1], [10, 36])
        self.assertEqual(S.chain(skill, None, 50, free, center=0.01)[1], [12, 40])
        # a busy moment is never chosen
        busy = [g not in range(13, 18) for g in range(50)]
        chosen = S.chain(skill, None, 50, busy, center=0.01)[1]
        self.assertTrue(chosen and all(busy[g] for g in chosen), chosen)
        # a plateau value that drops by more than the tolerance is not part of the plateau
        V3 = [0.0] * 50
        V3[10:16] = [5.0] * 6
        V3[16:21] = [4.0] * 5
        skill = StubSkill([V3], cd=30 * S.P.GRID_MS)
        self.assertEqual(S.chain(skill, None, 50, free, center=0.01)[1], [12])
        self.assertEqual(S.chain(skill, None, 50, free, center=0.25)[1], [15])

    def test_best_chain_of_the_buffs(self):
        """Node values with a cooldown of 5 nodes: two casts, each in the middle of its plateau (the right one slides first); nodes that are not free or worth nothing are never used; a cast whose window
        pays nothing is dropped."""
        values = [5, 5, 5, 0, 0, 0, 4, 4, 4, 0]
        free = [True] * len(values)
        self.assertEqual(PL.best_chain(values, free, 5, None), [0, 6])
        self.assertEqual(PL.best_chain(values, free, 5, 0.01), [1, 7])
        self.assertEqual(PL.best_chain([0, -1, 0, 0], [True] * 4, 2, 0.01), [])
        blocked = [True, False, False, True, True, True, False, True, True, True]
        chosen = PL.best_chain(values, blocked, 5, 0.01)
        self.assertTrue(chosen and all(blocked[i] for i in chosen), chosen)
        # one cast of 10 beats two of 4 inside the cooldown; the cooldown decides how many casts fit
        self.assertEqual(PL.best_chain([10, 0, 4, 0, 4], [True] * 5, 4, 0.0), [0, 4])
        self.assertEqual(PL.best_chain([10, 0, 4, 0, 4], [True] * 5, 5, 0.0), [0])


class OwnerWorldBoss(unittest.TestCase):
    def test_beats_the_old_plan_by_eight_percent(self):
        old, new = owner_plans()["v0"], owner_plans()[P.DEFAULT_VARIANT]
        boss = lambda m: P.branch_totals(m)[0]
        self.assertGreaterEqual(boss(new[0]) / boss(old[0]), 1.08)                    # (World Boss is a boss-only fight: the boss branch is the objective)
        self.assertGreaterEqual(new[2], old[2])                                       # (never below by the objective)

    def test_buffs_twice_around_the_windows_meteor_inside_them(self):
        old, new = owner_plans()["v0"][0], owner_plans()[P.DEFAULT_VARIANT][0]
        self.assertEqual(len(casts_of(old, INFINITY)), 3)                             # the old plan: natural times
        for skill in (INFINITY, MEDITATION):
            starts = casts_of(new, skill)
            self.assertEqual(len(starts), 2, skill)
            for start, (lo, hi) in zip(starts, KO):
                self.assertTrue(start < hi and start + 20000 > lo, (skill, start))    # the 15 - 24 s window covers a knockdown window
        impacts = sorted(at for at, _ in new.impact_samples["METEOR_SHOWER_BURST"][0])
        self.assertTrue(impacts)
        self.assertTrue(all(any(a <= at < b for a, b in KO) for at in impacts), impacts)
        self.assertEqual(len(casts_of(new, METEOR)), 2)                               # a cast skipped for a stronger timing
        self.assertGreater(ko_share(new), ko_share(owner_plans()["v0"][0]))

    def test_nimble_feet_is_never_dropped(self):
        new = owner_plans()[P.DEFAULT_VARIANT]
        self.assertGreaterEqual(len(casts_of(new[0], NIMBLE)), 1)
        self.assertFalse(any(e[0] == NIMBLE and e[3] == PL.SKIP_REASON for e in new[4] if len(e) > 3))

    def test_search_cost_is_bounded(self):
        new = owner_plans()[P.DEFAULT_VARIANT]
        self.assertLessEqual(new[3], P.MAX_EVALUATIONS)

    def test_search_is_deterministic(self):
        d = dict(OWNER, timeline_potion=choose_potion(fp_mage.model, OWNER))
        with P.variant(P.DEFAULT_VARIANT):
            self.assertEqual(P._choose(fp_mage.model, d), owner_plans()[P.DEFAULT_VARIANT][4])

    def test_pipeline_never_returns_below_its_start(self):
        model, plain, objective, _, hold = owner_plans()[P.DEFAULT_VARIANT]
        ref = P.branch_totals(plain)
        d = dict(OWNER, timeline_potion=choose_potion(fp_mage.model, OWNER))
        run = lambda e: fp_mage.model(dict(d, timeline_hold=e, _probe=True))
        for entries in (tuple(hold), ()):
            base = run(entries)
            state = (entries, base, P.objective(base, ref), set(), {})
            out = PL.improve(run, ref, state)
            self.assertGreaterEqual(out[2], state[2])
        # the state itself comes back when nothing beats it
        start = ((), run(()), 1.0, set(), {})
        self.assertGreaterEqual(PL.improve(run, ref, start)[2], 1.0)

    def test_neutral_curves_leave_the_model_untouched(self):
        d = dict(OWNER, timeline_potion=choose_potion(fp_mage.model, OWNER))
        plain = fp_mage.model(dict(d, timeline_hold=(), _probe=True))
        search = P.search_of(plain, P.branch_totals(plain))
        before = {k: list(v) for k, v in plain.content.timeline.effects.items()}
        neutral = PL.neutral(search)
        self.assertEqual({k: list(v) for k, v in plain.content.timeline.effects.items()}, before)
        # with the self-buffs left out no weight carries their Attack / Final Damage: the curves differ from the true ones only where a buff is up
        row = next(k for k in search.curves.probe["rows"] if k != "BASIC_ATTACK")
        true, left_out = search.curves.curve(row), neutral.curves.curve(row)
        self.assertTrue(all(n <= t * (1 + 1e-12) for n, t in zip(left_out, true)))           # (a buff only ever raises a weight)
        self.assertTrue(any(n < t * 0.9 for n, t in zip(left_out, true)))
        # the net value of a cast is its hits minus the basic attacks of its animation
        G = search.end // P.GRID_MS + 2
        opp = PL.opportunity(neutral, G)
        gross = S.scheduled_skills(neutral)
        net = S.scheduled_skills(neutral, opp)
        self.assertEqual([s.id for s in gross], [s.id for s in net])
        for g_skill, n_skill in zip(gross, net):
            share = n_skill.dur / opp[1]
            for g in (0, 50, 250, 400):
                self.assertAlmostEqual(g_skill.value(neutral, 0, G)[g] - n_skill.value(neutral, 0, G)[g], share * opp[0][g], delta=1e-12)


class Variants(unittest.TestCase):
    def test_variants_switch_per_block_and_the_plans_are_memoised_per_variant(self):
        names = set(P.VARIANTS)
        self.assertEqual(names, {"v0", "v1", "v2", "v3", "v4", "v4n", "v4x"})
        self.assertIn(P.DEFAULT_VARIANT, names)
        before = P.VARIANT
        with P.variant("v0"):
            self.assertEqual((P.VARIANT, P.CLIMBS, P.PIPELINE, P.WALK, P.FINAL_POLISH, P.ORDER_SEARCH), ("v0", True, False, False, False, False))
            with P.variant("v3"):
                self.assertEqual((P.VARIANT, P.CLIMBS, P.PIPELINE, P.WALK), ("v3", False, True, True))
            self.assertEqual(P.VARIANT, "v0")
        self.assertEqual(P.VARIANT, before)
        d = dict(fp_mage.defaults("Weapon Dungeon"), level=200, timeline_potion=None)
        P._CACHE.clear()
        with P.variant("v0"):
            old = P.choose_hold(fp_mage.model, d)
        with P.variant("v4"):
            new = P.choose_hold(fp_mage.model, d)
        self.assertEqual(len(P._CACHE), 2)                                                # (one memo entry per variant: a plan of the old search is never served to the new one)
        self.assertTrue(old and new)

    def test_the_order_search_needs_a_gain_outside_a_duel(self):
        d = dict(OWNER, timeline_potion=choose_potion(fp_mage.model, OWNER))
        plain = fp_mage.model(dict(d, timeline_hold=(), _probe=True))
        ref = P.branch_totals(plain)
        run = lambda e: fp_mage.model(dict(d, timeline_hold=e, _probe=True))
        base = run(())
        kept = P._search_order(run, (), base, ref, P.objective(base, ref), 6, min_gain=10.0)
        self.assertEqual(kept[0], ())                                                      # (no order can raise the objective tenfold: the table order stays)
        self.assertEqual(P.ORDER_MIN_GAIN > P.MIN_GAIN, True)


class ObjectiveNotTotalDps(unittest.TestCase):
    def test_no_guard_and_no_total_dps_in_the_search(self):
        """Owner, 2026-12-23: Total DPS (the dollar blend of the two branches) is never a decision input.  The pipeline has no guard on it and the search code reads no ``total_dps``."""
        import inspect
        self.assertNotIn("guard", inspect.signature(PL.improve).parameters)
        self.assertFalse(hasattr(P, "BLENDED_GUARD"))
        root = HERE.parents[1] / "engine" / "common"
        for name in ("placement", "pipeline", "anchors", "schedule", "music_placement", "potion"):
            text = (root / f"{name}.py").read_text()
            self.assertNotIn("total_dps", text.replace("``total_dps``", ""), name)
            self.assertNotIn("BLENDED_GUARD", text, name)

    def breakthrough_scores(self, stage):
        raw = dict(json.loads((HERE / "fp_mage_owner_breakthrough_inputs.json").read_text()), chapter_stage=stage)
        d = dict(raw, timeline_potion=choose_potion(fp_mage.model, raw))
        plain = fp_mage.model(dict(d, timeline_hold=(), _probe=True))
        ref = P.branch_totals(plain)
        holds, scores = {}, {}
        for name in ("v0", P.DEFAULT_VARIANT):
            with P.variant(name):
                holds[name] = P._choose(fp_mage.model, d)
            scores[name] = P.objective(fp_mage.model(dict(d, timeline_hold=holds[name], _probe=True)), ref)
        return d, holds, scores

    def test_breakthrough_below_chapter_20_is_judged_by_the_weighted_objective(self):
        """Breakthrough weighs the boss 0.6 and the pack 0.4 ('A Little More Boss'): below chapter 20 there is no replay (``rush_replay.STAGES``), the production plan's weighted objective is above the plain
        rotation's and above the climbs' alone, whatever the dollar blend does."""
        _d, _holds, scores = self.breakthrough_scores("19-16")
        self.assertGreaterEqual(scores[P.DEFAULT_VARIANT], scores["v0"])
        self.assertGreaterEqual(scores["v0"], 1.0)

    def test_breakthrough_from_chapter_20_follows_the_documented_clear_rule(self):
        """Owner-level design of the Codex branch (docs/combat/breakthrough.md "Rotation selection and limits"): for chapter >= 20 the production plan is the one ``rush_replay.fastest_clear`` picks among the
        polished candidate, the finalists, the natural rotation and the compact opener - the quickest projected full clear, else (every plan kills the boss, none clears) more normal kills, fewer escapes, more normal
        HP removed - so 'production >= v0 by the weighted objective' is NOT an invariant there any more.  Pinned on the owner's 39-16 fixture, where no plan clears (3 normals escape in every one): the
        production plan beats the v0 plan (54 kills / 3 escaped against 52 / 5) and the natural rotation (no boss kill) in the documented ranking, and still scores above the plain rotation by the weighted objective (measured 1.239 against v0's 1.317: the
        replay picks the plan with 0.16 % more normal HP removed, the boss dying 1.7 s later)."""
        from engine.common import rush_replay as RR
        from engine.common.potion import choose_after_hold
        d, holds, scores = self.breakthrough_scores("39-16")
        production, v0 = holds[P.DEFAULT_VARIANT], holds["v0"]

        def outcome(plan):
            params = dict(d, timeline_hold=plan, _no_sweet_spot=True)
            params.pop("_probe", None)
            if plan:
                params["timeline_potion"] = choose_after_hold(fp_mage.model, params)
            return RR.report(fp_mage.model(params), outcome_only=True)
        results = [outcome(plan) for plan in (production, v0, ())]
        # Under the survivors-first replay (2026-12-24) the production and the v0 plan CLEAR this stage (40,453 / 40,775 ms: nothing escapes, the boss dies last) and the natural rotation does not (18 escape):
        # the quickest clear wins, and 322 ms is more than the 250 ms tie margin, so the weighted objective is not asked.  (Before: no plan cleared, 3 normals escaped in every one, and the ranking
        # by boss kills / normal kills / HP removed picked the production plan at 54 kills / 3 escaped against 52 / 5.)
        self.assertTrue(results[0]["cleared"] and results[1]["cleared"] and not results[2]["cleared"], results)
        self.assertLess(results[0]["clear_ms"] + RR.CLEAR_TIE_MS, results[1]["clear_ms"])
        self.assertEqual(RR.fastest_clear([production, v0, ()], outcome), production)
        self.assertEqual(RR.fastest_clear([v0, production, ()], outcome), production)          # (whatever the order of the candidates)
        self.assertGreater(scores[P.DEFAULT_VARIANT], 1.0)
        self.assertGreaterEqual(results[0]["killed"], results[1]["killed"])
        self.assertLessEqual(results[0]["escaped"], results[1]["escaped"])
        self.assertTrue(results[0]["boss_first_ms"] < results[1]["boss_first_ms"])               # the production plan clears the pack sooner, so the boss is reached sooner (20,121 against 20,689 ms)


if __name__ == "__main__":
    unittest.main()
