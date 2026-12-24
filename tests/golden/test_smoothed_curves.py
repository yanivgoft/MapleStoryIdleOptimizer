#!/usr/bin/env python3
"""ENGINE-ONLY: the smoothed responses of the noisy model-run stats (2026-12-22; KNOWN_GAPS "Cubes: smoothed curves, base-state value, track choice, shared work" and "Attack Speed: analytic stack of the AS-dependent rows").

Owner report: the earrings read 7 % (they are worth over 10 %); their 7 % Attack Speed line was priced -2.9 % because DPS(attack speed) of a timed fight zig-zags (a failed plan costs the
boss branch 25 - 40 %).  Pinned here: the combination kinds (diminishing returns) are exact inverses, the Attack Speed curve is the ANALYTIC stack of the rows that depend on it (synthetic rows with
hand numbers, the basic-attack time budget, the clamp, the missing rows; on the real model: monotone, deterministic, memoised, ONE function for the Stat values row, the cube lines and Equipment
compare), the opt-in STEP reference (``LineRunner.step_reference``: recovers a known response under failures, edge totals) and a records curve is monotone / lazy / independent of the query
order.  The comparison of the analytic curve with the searched reference and the timeline-off slope on the owner's profiles: ``test_attack_speed_vs_reference_breakthrough.py`` / ``_chapter_boss.py``.

    python3 tests/golden/test_smoothed_curves.py        (also pytest-collectable)
"""
import math
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import cubes, equipment, line_pricing as LP, sensitivity, smoothing as SM  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from engine.common import mp_pressure, placement  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402
import attack_speed_reference as REF  # noqa: E402


def close(a, b, tol=1e-9):
    assert math.isclose(a, b, rel_tol=tol, abs_tol=1e-12), (a, b)


def inputs(content="Breakthrough", **over):
    d = make_inputs(fp_mage, content, "late", over.pop("comp", False), **{"timeline_mode": "Timeline", **over})
    d["typed_includes_artifacts"] = False
    return d


# ---- the combination kinds ------------------------------------------------------------------------------------------------------------------------------------------
def test_combination_kinds_are_exact_inverses_and_pin_the_diminishing_returns():
    close(LP.remove("dr150", 68.0, 7.0), 63.98601398601399)                  # the owner's 7 % line in a typed 68: the model runs at 63.986, not 61
    close(LP.remove("dr100", 54.5, 20.0), (1 - (1 - 54.5 / 100) / (1 - 20 / 100)) * 100)
    close(LP.remove("mult", 150.28, 8.0), ((1 + 150.28 / 100) / 1.08 - 1) * 100)
    for kind in ("add", "dr100", "dr150", "mult"):
        for total in (12.0, 57.2, 68.0, 91.5):
            for pts in (3.0, 7.0, 12.0):
                below = LP.remove(kind, total, pts)
                assert below <= total + 1e-12
                close(LP.compose(kind, below, pts), total)                    # compose (roll on top of a held total) undoes remove
                close(LP.fold(kind, pts, 5.0), LP.fold(kind, 5.0, pts))
    close(LP.compose("dr150", LP.remove("dr150", 68.0, 7.0), 5.0), (1 - (1 - 63.98601398601399 / 150) * (1 - 5 / 150)) * 150)
    assert LP.fold("dr150", 7.0, 5.0) < 7.0 + 5.0                              # two lines combine by diminishing returns, not by the sum
    close(LP.fold("dr150", 7.0, 5.0), (1 - (1 - 7 / 150) * (1 - 5 / 150)) * 150)


# ---- the fit ---------------------------------------------------------------------------------------------------------------------------------------------------------
class FakePlans:
    """A synthetic placement landscape for the STEP reference estimator (no model; opt-in, not production): the true optimum grows as ``(100 + x) ^ k_true`` on both branches, a plan found by the search at speed ``g`` plays it perfectly
    within ``reach`` points of ``g`` and loses 30 % of the boss branch elsewhere (a held cast outside a stun window), the exact replay plays it at ``replay`` of the optimum everywhere (a floor).
    ``dead`` = totals where EVERY plan fails (a search failure no start can fix).  ``counts`` tells how many searches / plays were made."""

    BASE_STUNS = ((("pack_stun_events", "Companion"), 1), (("pack_stun_events", "Player"), 1), (("stun_events", "Companion"), 2), (("stun_events", "Player"), 2))

    def __init__(self, x0, k_true=0.45, reach=3.0, replay=0.97, dead=(), plans=None, lost=(), gained=(), lost_from=None, grid_ends=None):
        self.x0, self.k, self.reach, self.replay, self.dead = x0, k_true, reach, replay, tuple(dead)
        self.table = plans or {}
        self.lost, self.gained, self.lost_from = tuple(lost), tuple(gained), lost_from       # totals at which EVERY plan loses / gains a stun; every total from ``lost_from`` on loses one
        self.counts = {"search": 0, "play": 0, "plain": 0}

    def baseline_stuns(self):
        return self.BASE_STUNS

    def stuns(self, x):
        out = dict(self.BASE_STUNS)
        if any(abs(x - t) < 1e-6 for t in self.lost) or (self.lost_from is not None and x >= self.lost_from - 1e-6):
            out[("stun_events", "Companion")] -= 1                                    # the companion's third Maelstrom is dropped
        if any(abs(x - t) < 1e-6 for t in self.gained):
            out[("stun_events", "Player")] += 1
        return tuple(sorted(out.items()))

    def true(self, x):
        return (100.0 + x) ** self.k

    def baseline_plan(self):
        return (("base", self.x0),)

    def exact_replay(self):
        return (("exact", 0),)

    def search(self, x):
        self.counts["search"] += 1
        return (("srch", round(x, 6)),)

    def climb(self, x, plan):
        return plan

    def play(self, x, plan):
        self.counts["play"] += 1
        kind, g = plan[0]
        if plan in self.table:
            b, n = self.table[plan]
            return (0.0, b * self.true(x), n * self.true(x), self.stuns(x))
        if kind == "exact":
            f = self.replay
        elif any(abs(x - d) < 1e-6 for d in self.dead):
            f = 0.7
        else:
            f = 1.0 if abs(x - g) <= self.reach + 1e-9 else 0.7
        return (0.0, f * self.true(x), self.true(x) * (1.0 if kind != "exact" else self.replay), self.stuns(x))

    def plain(self, x):
        self.counts["plain"] += 1
        return (0.6 * self.true(x), 0.9 * self.true(x))


def _step(x0=68.0, w=0.4, plans=None, spec=None, store=None, **fake):
    plans = plans or FakePlans(x0, **fake)
    spec = spec or SM.STEP_REFERENCE
    anchor = lambda: (1.0, plans.true(x0), plans.true(x0))
    sm = SM.StatSmoother("attack_speed", spec, x0, w, lambda x: (1.0, 1.0, 1.0), anchor, {} if store is None else store, plans=plans)
    return sm, plans


def test_the_step_estimator_recovers_the_growth_of_the_optimum_where_baseline_knot_runs_cannot():
    for k_true in (0.2, 0.45, 0.8):
        sm, plans = _step(k_true=k_true)
        kb, kn = sm._step_k()
        assert abs(kb / k_true - 1) < 0.05 and kb == kn, (k_true, kb)             # a grid of searches (+ the exact replay) always has an aligned plan: the slope is the true one
        assert [r["failed"] for r in sm.info["rows"]] == [False] * len(sm.spec.points)
        assert plans.counts["search"] == len(sm.spec.extra)
    # the old fit played the BASELINE's plan at the other speeds: misaligned there (-30 % boss), a curve through those knots reads a fraction of the true slope
    only_base = SM.Spec(SM.STEP, points=SM.STEP_REFERENCE.points, extra=())
    plans = FakePlans(68.0, replay=0.0)                                              # (no exact replay either: the baseline plan alone)
    sm, _ = _step(spec=only_base, plans=plans)
    assert sm._step_k()[0] < 0.1                                                      # baseline only: lower totals than the anchor's optimum -> clamped to 0, never negative
    close(sm.growth(68.0, 80.0), 1.0)


def test_a_failed_search_is_repaired_by_the_invariant_and_reported():
    sm, plans = _step(k_true=0.45, dead=(68.0 + 12, 68.0 + 24))
    kb, _ = sm._step_k()
    rows = sm.info["rows"]
    failed = [r["total"] for r in rows if r["failed"]]
    assert failed == [80.0, 92.0], failed                                             # the optimum there is below what a lower total reached: not an answer
    assert all(r["optimum"] >= 1.0 for r in rows)
    opt = [r["optimum"] for r in rows]
    assert all(b >= a for a, b in zip(opt, opt[1:]))                                  # records: never decreasing
    assert 0.8 * 0.45 < kb < 1.1 * 0.45


def test_the_winner_is_chosen_by_the_blended_objective_not_per_branch():
    x0, w = 68.0, 0.4
    A, B = (("pa", 0),), (("pb", 0),)                                      # A: boss rich, pack poor; B: the opposite
    plans = FakePlans(x0, plans={A: (1.0, 0.5), B: (0.5, 1.0)})
    sm, _ = _step(x0=x0, w=w, plans=plans)
    best = sm.optimum(x0, [A, B])
    assert best[2] == A and best[0] / plans.true(x0) == 1.0 and best[1] / plans.true(x0) == 0.5   # (0.6 x 1 + 0.4 x 0.5 = 0.8 > 0.7), and the pack stays A's 0.5: no per-branch cherry picking
    sm, plans = _step(x0=x0, w=0.0, plans=FakePlans(x0, plans={A: (1.0, 0.5), B: (0.5, 1.0)}))
    assert sm.optimum(x0, [A, B])[2] == A
    sm, plans = _step(x0=x0, w=1.0, plans=FakePlans(x0, plans={A: (1.0, 0.5), B: (0.5, 1.0)}))
    assert sm.optimum(x0, [A, B])[2] == B                                              # pure pack content: the pack decides


def test_the_step_estimate_is_shared_and_deterministic():
    store = {}
    a, pa = _step(store=store)
    ka = a._step_k()
    counts = dict(pa.counts)
    b, pb = _step(store=store, plans=pa)                                                # a second smoother of the same character: the memo has every search and play
    assert b._step_k() == ka and pa.counts == counts
    assert (a.searches, a.knot_runs) != (0, 0) and (b.searches, b.knot_runs) == (0, 0)
    c, _ = _step()
    assert c._step_k() == ka                                                            # no randomness: a fresh store gives the same number
    d, _ = _step(spec=SM.Spec(SM.STEP, points=SM.STEP_REFERENCE.points, extra=tuple(reversed(SM.STEP_REFERENCE.extra))))
    assert abs(d._step_k()[0] - ka[0]) < 1e-12                                          # the order of the starts does not matter (equal scores: the baseline's plan first)


def test_a_total_that_loses_a_stun_is_not_a_sample_and_is_left_out():
    """Owner (2026-12-22): at some totals the faster speed drops the companion's third Maelstrom (the fight ends 2115 ms earlier, boss -26 %): a knife-edge of its action grid, not what more speed does.
    Such a total is flagged ``edge`` and left out of the regression AND of the running maximum (it is not a failure to repair); the grid grows upwards, each new total with a search of its own, until
    ``min_valid`` totals are valid or ``cap`` is reached."""
    x0 = 68.0
    # (a) one lost total in the middle: excluded, the other four are enough, the grid stays; its depressed value would have bent a repaired fit
    sm, plans = _step(x0=x0, k_true=0.45, lost=(x0 + 12,), dead=(x0 + 12,))
    kb, kn = sm._step_k()
    info = sm.info
    assert info["edge_totals"] == [x0 + 12] and info["valid"] == 4 and not info["fallback"] and info["reached"] == 30.0
    rows = {r["total"] - x0: r for r in info["rows"]}
    assert rows[12.0]["edge"] and rows[12.0]["lost"] == [("stun_events", "Companion")] and rows[12.0]["optimum"] is None and not rows[12.0]["failed"]
    assert all(not rows[o]["edge"] and rows[o]["optimum"] >= 1.0 for o in (6.0, 18.0, 24.0, 30.0))
    assert abs(kb / 0.45 - 1) < 0.05 and kb == kn
    assert plans.counts["search"] == len(sm.spec.extra)                              # no extension: no extra search
    # (b) two lost totals: three valid, below min_valid -> the grid grows to +36 (one more search, at +36) and stops there
    sm, plans = _step(x0=x0, k_true=0.45, lost=(x0 + 12, x0 + 18))
    kb, _ = sm._step_k()
    info = sm.info
    assert info["edge_totals"] == [x0 + 12, x0 + 18] and info["reached"] == 36.0 and info["valid"] == 4 and not info["fallback"]
    assert [r["total"] - x0 for r in info["rows"]] == [6.0, 12.0, 18.0, 24.0, 30.0, 36.0]
    assert plans.counts["search"] == len(sm.spec.extra) + 1 and abs(kb / 0.45 - 1) < 0.05
    # (c) too few valid totals even at the cap: every total counts as before (the running maximum repairs), and info says so
    sm, plans = _step(x0=x0, k_true=0.45, lost_from=x0 + 12)
    sm._step_k()
    info = sm.info
    assert info["fallback"] and info["reached"] == sm.spec.cap == 48.0 and info["valid"] == 1                    # only +6 keeps its stun
    assert [r["total"] - x0 for r in info["rows"]] == [6.0, 12.0, 18.0, 24.0, 30.0, 36.0, 42.0, 48.0]
    assert all(r["optimum"] is not None and r["optimum"] >= 1.0 for r in info["rows"]) and sm._step_k()[0] > 0
    # (d) a total that GAINS a stun is not excluded by this rule: it is reported
    sm, plans = _step(x0=x0, k_true=0.45, gained=(x0 + 24,))
    sm._step_k()
    info = sm.info
    assert info["gained_totals"] == [x0 + 24] and info["edge_totals"] == [] and info["valid"] == 5 and info["reached"] == 30.0
    # (e) the typed total itself always counts, whatever its own stuns say
    assert info["anchor_stuns"] == ([], [])


def _smoother(values, typed, spec, w=0.0):
    """A StatSmoother over a synthetic response ``values(x) -> (boss, normal)``; ``calls`` collects the knot totals that were run."""
    calls = []

    def run(x):
        calls.append(round(x, 6))
        b, n = values(x)
        return ((1 - w) * b + w * n, b, n)
    anchor = (lambda: (((1 - w) * values(typed)[0] + w * values(typed)[1]), values(typed)[0], values(typed)[1]))
    return SM.StatSmoother("k", spec, typed, w, run, anchor, {}), calls


def test_a_records_curve_is_monotone_lazy_and_independent_of_the_query_order():
    spec = SM.Spec(SM.RECORDS, below=6, above=12, step=2)
    zig = lambda x: (100.0 * (1 + 0.02 * x) * (0.7 if int(x) % 6 in (1, 2) else 1.0), 100.0 * (1 + 0.01 * x))      # failed plans at some totals
    sm_a, calls_a = _smoother(zig, 10.0, spec, 0.3)
    sm_b, calls_b = _smoother(zig, 10.0, spec, 0.3)
    xs = [4.0 + 0.5 * i for i in range(0, 33)]
    up = [sm_a.growth(10.0, x) for x in xs]
    down = [sm_b.growth(10.0, x) for x in reversed(xs)][::-1]
    assert up == down                                                          # same numbers whatever was asked first
    assert all(b >= a - 1e-12 for a, b in zip(up, up[1:])), "records curve must not decrease"
    assert min(up) > 0 and up[xs.index(10.0)] == 1.0
    low, calls_low = _smoother(zig, 10.0, spec, 0.3)
    low.growth(10.0, 8.0)
    assert max(calls_low) <= 10.0 + 1e-9                                       # a query below the typed total never runs a knot above it
    sm_c, calls_c = _smoother(zig, 10.0, spec, 0.3)
    for x in xs:
        sm_c.growth(10.0, x)
    assert len(calls_c) == len(set(calls_c))                                   # every knot once
    close(sm_a.growth(10.0, 40.0), sm_a.growth(10.0, 22.0))                    # flat past the last knot (22 = typed + above)


def test_a_falling_trend_is_worth_zero_for_every_stat_skill_levels_included():
    """Owner decision 2026-12-23: a level that costs more MP can make an MP-starved rotation cast fewer skills, and that is worth 0 (the caster would not take the level), never a loss: the curve of
    every stat, ``skill_lvl_all`` included, is the running maximum of its knots (before: ``negative_ok`` kept the raw falling curve of the skill levels)."""
    falling = lambda x: (100.0 - 0.5 * x, 100.0 - 0.5 * x)
    for spec in (SM.Spec(SM.RECORDS, 12, 36, 12), SM.SPECS["skill_lvl_all"]):
        clamp, _ = _smoother(falling, 20.0, spec)
        assert clamp.growth(20.0, 44.0) >= 1.0                                 # more of the stat: never a loss
        assert clamp.growth(8.0, 20.0) >= 1.0                                  # removing a worn line: never a gain (a line worth < 0 is worth 0)
        assert abs(clamp.growth(20.0, 44.0) - 1.0) < 1e-12 and abs(clamp.growth(8.0, 20.0) - 1.0) < 1e-12
    assert not hasattr(SM.SPECS["skill_lvl_all"], "negative_ok")


# ---- the ANALYTIC Attack Speed curve: synthetic rows ---------------------------------------------------------------------------------------------------------------
class FakeAnalytic:
    """The two operations of ``line_pricing._AnalyticOps`` on synthetic rows (no model): ``timeline()`` = the typed plan's fight (rows per branch with their DPS, the time budget) and
    ``closed_form(x)`` = the closed-form rows at a total.  A closed-form row ``base (1 + m (x - 68) / 168)`` has the relative growth ``m / 168`` per effective point = ``m`` in k units
    (``S(x) / S(typed) = ((100 + x) / (100 + typed)) ^ k``, slope = k / (100 + typed)); the actions per second grow with ``100 + x`` like the model's (``2 (100 + x) / 168``)."""

    X0 = 68.0

    def __init__(self, boss_m=None, normal_m=None, n_basic=40, fight_s=40.0, aps0=2.0, normal=None):
        # (the timeline's rows per branch: {key: DPS}; the closed-form rows: {key: (base DPS, m)}, a key that is missing there has no closed-form counterpart)
        self.boss = {"basic": 200.0, "a": 500.0, "buff": 100.0, "companion": 100.0, "proc": 100.0}
        self.normal = normal if normal is not None else {"basic": 400.0, "a": 200.0, "companion": 200.0}
        self.closed = {"boss": {"basic": (400.0, 1.0), "a": (300.0, 1.0), "buff": (80.0, 0.0), "companion": (90.0, 0.5)} if boss_m is None else boss_m,
                       "normal": {"basic": (900.0, 1.0), "a": (150.0, 1.0), "companion": (120.0, 0.5)} if normal_m is None else normal_m}
        self.n_basic, self.fight_s, self.aps0 = n_basic, fight_s, aps0
        self.calls = []

    def timeline(self):
        self.calls.append("timeline")
        basic_s = self.n_basic / self.aps0
        names = {"basic": "Basic Attack", "a": "Skill A", "buff": "Buff", "companion": "Companion", "proc": "Proc"}
        return dict(branches={"boss": (sum(self.boss.values()), dict(self.boss)), "normal": (sum(self.normal.values()), dict(self.normal))}, basic_key="basic", fight_s=self.fight_s,
                    basic_s=basic_s, n_basic=self.n_basic, names=names)

    def closed_form(self, x):
        self.calls.append(("closed", round(x, 6)))
        grow = lambda m: 1.0 + m * (x - self.X0) / 168.0
        rows = {br: {k: base * grow(m) for k, (base, m) in rows.items()} for br, rows in self.closed.items()}
        return dict(rows=rows, aps=self.aps0 * (100.0 + x) / 168.0)


def _analytic(ops=None, w=0.0, store=None):
    ops = ops or FakeAnalytic()
    sm = SM.StatSmoother("attack_speed", SM.SPECS["attack_speed"], 68.0, w, lambda x: (1.0, 1.0, 1.0), lambda: (1.0, 1.0, 1.0), {} if store is None else store, plans=ops)
    return sm, ops


def test_the_analytic_slope_is_the_stack_of_the_rows_with_the_basic_attack_on_its_time_budget():
    sm, ops = _analytic()
    kb, kn = sm._analytic_k()
    # boss: shares 0.2 basic / 0.5 A / 0.1 buff / 0.1 companion / 0.1 proc.  The basic row's time budget: T_fight / T_basic = 40 s / 20 s = 2 and rho - 1 = 8 / 168  ->  m = 2 (NOT the closed form's 1);
    # A grows with the rate (m 1), the buff does not (0), the companion's block 0.5, the proc has no closed-form counterpart (0, listed)
    close(kb, 0.2 * 2 + 0.5 * 1 + 0.1 * 0 + 0.1 * 0.5 + 0.1 * 0)
    close(kb, 0.95)
    close(kn, 0.5 * 2 + 0.25 * 1 + 0.25 * 0.5)                                       # the normal branch has its own shares: 1.375
    info = sm.info
    close(info["rho"], 176 / 168)
    close(info["eps_basic"], 2 / 168)
    assert info["n_basic"] == 40 and info["fight_s"] == 40.0 and info["basic_s"] == 20.0 and info["probe"] == 8.0
    boss = info["branches"]["boss"]
    assert [m[0] for m in boss["missing"]] == ["proc"]                                 # a row without a closed-form counterpart: eps 0, listed with its share
    close(boss["missing"][0][1], 0.1)
    assert info["branches"]["normal"]["missing"] == []
    assert [c[0] for c in boss["carriers"]][:2] == ["a", "basic"]                       # biggest contribution first (share x eps)
    close(sum(c[3] for c in boss["carriers"]), boss["slope"])
    close(boss["slope"] * (100 + 68), kb)                                             # slope per effective point = k / (100 + typed)
    assert ops.calls == ["timeline", ("closed", 68.0), ("closed", 76.0)]              # the typed plan's fight once, the two closed-form probes: no search, no play
    rb, rn = sm.ratios(80.0)
    close(rb, (180 / 168) ** kb)
    close(rn, (180 / 168) ** kn)
    assert sm.ratios(68.0) == (1.0, 1.0)
    assert sm.ratios(60.0)[0] < 1.0 < sm.ratios(80.0)[0]


def test_the_analytic_curve_blends_the_two_branches_by_the_time_weight_and_is_monotone():
    for w in (0.0, 0.3, 1.0):
        sm, _ = _analytic(w=w)
        kb, kn = sm._analytic_k()
        close(sm.growth(68.0, 80.0), (1 - w) * (180 / 168) ** kb + w * (180 / 168) ** kn)
        xs = [max(0.0, 30.0 + 1.25 * i) for i in range(0, 70)]
        g = [sm.growth(68.0, x) for x in xs]
        assert all(b >= a - 1e-12 for a, b in zip(g, g[1:])) and min(g) > 0
        close(sm.growth(68.0, 68.0), 1.0)


def test_a_negative_stack_is_clamped_to_a_flat_curve_never_to_a_faster_cast_that_costs():
    # every AS-dependent row of the closed form falls with the rate (a pathological fight) and the basic budget is off: the stacked slope is negative -> k = 0, S = 1 everywhere
    ops = FakeAnalytic(boss_m={"basic": (400.0, -3.0), "a": (300.0, -4.0), "buff": (80.0, 0.0), "companion": (90.0, -1.0)}, n_basic=0)
    sm, _ = _analytic(ops)
    kb, kn = sm._analytic_k()
    assert sm.info["eps_basic"] is None and sm.info["branches"]["boss"]["slope"] < 0
    assert kb == 0.0 and sm.ratios(90.0)[0] == 1.0 and sm.ratios(50.0)[0] == 1.0       # (the boss's rows only: the normal branch keeps its positive stack)
    assert kn > 0


def test_without_a_basic_cast_the_basic_row_falls_back_to_its_closed_form_and_a_dead_branch_costs_nothing():
    sm, _ = _analytic(FakeAnalytic(n_basic=0))
    kb, _ = sm._analytic_k()
    assert sm.info["eps_basic"] is None
    close(kb, 0.2 * 1 + 0.5 * 1 + 0.1 * 0.5)                                         # the basic row's own closed-form growth (m 1)
    ops = FakeAnalytic()
    ops.normal = {}                                                                    # a content without a normal branch (boss only)
    ops.closed["normal"] = {}
    sm, _ = _analytic(ops)
    kb2, kn2 = sm._analytic_k()
    assert kn2 == 0.0 and kb2 > 0
    close(sm.growth(68.0, 80.0), (180 / 168) ** kb2)


def test_the_analytic_estimate_is_shared_deterministic_and_makes_no_search():
    store = {}
    a, opa = _analytic(store=store)
    ka = a._analytic_k()
    assert a.knot_runs == 2 and a.searches == 0 and len(opa.calls) == 3
    b, opb = _analytic(store=store)                                                    # a second smoother of the same character: the memo has the timeline and both closed-form runs
    assert b._analytic_k() == ka and opb.calls == [] and (b.knot_runs, b.searches) == (0, 0)
    assert b.ratios(80.0) == a.ratios(80.0)
    c, _ = _analytic()
    assert c._analytic_k() == ka                                                       # no randomness: a fresh store gives the same bits


# ---- the real model ---------------------------------------------------------------------------------------------------------------------------------------------------
def _base(content="Breakthrough", **over):
    SM.clear_store()
    inp = inputs(content, **over)
    return inp, sensitivity._Base(dict(inp), class_module=fp_mage)


def test_the_attack_speed_curve_is_monotone_deterministic_and_never_prices_a_faster_cast_negative():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    runner = base.line_runner()
    sm = runner.smoother("attack_speed")
    assert sm is not None and sm.spec.method == SM.ANALYTIC
    typed = sm.typed
    grid = [max(0.0, typed - 30 + 1.25 * i) for i in range(0, 70)]
    g = [sm.growth(typed, x) for x in grid]
    assert all(b >= a - 1e-12 for a, b in zip(g, g[1:])), "S must be non-decreasing"
    close(sm.growth(typed, typed), 1.0)
    # the owner's line: 7 points inside a typed 68 -> the model's base is 63.986 (diminishing returns), worth >= 0
    lo = LP.remove("dr150", typed, 7.0)
    assert sm.growth(lo, typed) >= 1.0
    # two lines of one row: the value of the pair goes through the DR fold of their totals, not the sum of the singles
    pair = LP.fold("dr150", 7.0, 5.0)
    assert pair < 12.0
    assert sm.growth(lo, LP.compose("dr150", lo, pair)) <= sm.growth(lo, LP.compose("dr150", lo, 12.0)) + 1e-12
    first = list(sm._store.items())
    SM.clear_store()
    again = sensitivity._Base(dict(inp), class_module=fp_mage).line_runner().smoother("attack_speed")
    assert [again.growth(typed, x) for x in grid] == g                          # deterministic: a second build from scratch gives the same bits
    assert first and again.knot_runs == 2 and again.searches == 0      # a cleared store asks again: the two closed-form probes (typed, typed + 8), no placement search, no play
    info = again.info
    assert info["method"] == SM.ANALYTIC and info["k"][0] > 0 and info["k"][1] > 0 and info["probe"] == 8.0


def test_stat_values_cube_lines_and_equipment_compare_read_the_same_attack_speed_curve():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    cur = base.inputs["attack_speed"]
    # (1) the Stat values row
    row = sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")
    sm = base.line_runner().smoother("attack_speed")
    knots = sm.knot_runs
    assert knots > 0
    step = sensitivity._new_value("dr150", cur) - cur
    expect = 1 + sum((sm.growth(cur, cur + a * step) - 1) / a for a in sensitivity.ATTACK_SPEED_PROBES) / len(sensitivity.ATTACK_SPEED_PROBES)
    close(row["pct_gain"], expect * 100)
    # (2) the cube lines of ANOTHER _Base of the same character: the knots come from the shared memo (no new model run), and a line is worth S(typed) / S(typed - line)
    sens = sensitivity.run(fp_mage, dict(inp), which=["stats"])
    pricing = cubes.pricing_from_sensitivity(sens, dict(inp), fp_mage)
    gear = cubes.default_gear()
    for g in gear:
        if g["slot"] == "earrings" and g["potential_type"] == "Potential":
            g.update(rarity="mystic", lines=[("Skill Damage %", 30.0), ("Attack Speed %", 7.0), ("Int %", 12.0)])
    model = cubes.CubeModel(pricing)
    rows = [cubes._normalise_row(r) for r in gear]
    earrings = next(r for r in rows if r["slot"] == "earrings" and r["potential_type"] == "Potential")
    bases = model.row_bases(earrings, rows)
    g_as = model.lines_factor([("Attack Speed %", 7.0)], bases)
    sm2 = pricing.runner.smoother("attack_speed")
    close(g_as, sm2.growth(LP.remove("dr150", cur, 7.0), cur))
    assert g_as >= 1.0
    close(sm.growth(0.0, 50.0), sm2.growth(0.0, 50.0))                          # one function, whoever built it
    assert (sm2.searches, sm2.knot_runs) == (0, 0)                              # ... built ONCE: the cube pricing's base found every search and play in the shared memo
    # (3) Equipment compare: an item whose only line is the 7 points of Attack Speed against the empty slot
    out = LP.equipment_exact(fp_mage, inp, {"attack": 0, "lines": [("Attack Speed %", 7.0)]}, {}, equipment.STAT_TO_SWEEP_KEY, runner=LP.LineRunner(base))
    close(out["current"]["pct"], 100 * (1 - sm.growth(cur, LP.remove("dr150", cur, 7.0))), 1e-9)     # what removing the item takes off (the empty slot's growth over today, branches blended)
    assert out["current"]["pct"] >= 0


def test_a_replayed_cast_time_is_waited_for_instead_of_filled_with_a_basic_attack():
    """Breakthrough, attack speed 71: the opening skill released 5 ms before its replay floor, a 549 ms basic attack took the gap and every later cast - the boss's first stun with them - moved half a second
    (-39 % of the boss branch).  A strict floor (``timeline.Strict``, the reason ``replay exact``) idles up to a basic attack's length instead; a plain floor keeps the old behaviour."""
    from engine.common import timeline as T
    basic = dict(id=1, cd=0, duration=550, events=[0], attack=True, basic=True)
    skill = dict(id=2, cd=10000, duration=300, events=[0], attack=True, basic=False)
    plain = T.rotate([skill, basic], 5000, 0, holds={2: (1000,)})
    strict = T.rotate([skill, basic], 5000, 0, holds={2: (T.Strict(1000),)})
    start = lambda casts: next(c.start for c in casts if c.skill == 2)
    assert start(plain) == 1100 and start(strict) == 1000                          # (basic attacks 0-550, 550-1100 / 0-550, idle to 1000)
    assert [c.start for c in strict if c.skill == 1][:1] == [0]                    # a gap longer than one basic attack is still filled
    floors = T.hold_floors([skill, basic], [(2, 0, 1000, T.STRICT_REASON), (2, 1, 3000, "boss arrival")])
    assert isinstance(floors[2][0], T.Strict) and not isinstance(floors[2][1], T.Strict)
    assert T.hold_floors([skill, basic], [(2, 0, 1000, "replay")])[2] == (1000,) and not isinstance(T.hold_floors([skill, basic], [(2, 0, 1000, "replay")])[2][0], T.Strict)


def test_the_exact_replay_of_the_baseline_does_not_lose_the_opening_the_start_replay_loses():
    with placement.variant("v0"):                       # (the opt-in search-based REFERENCE of the Attack Speed curve, read on the V0 plan: the production plan of 2026-12-22 sits closer to window edges, KNOWN_GAPS "Placement pipeline")
        _exact_replay_of_the_baseline()


def _exact_replay_of_the_baseline():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    from engine.common.placement import replay_exact
    hold = base.baseline_plan()
    runner = base.line_runner()
    exact, by_start = replay_exact(base.model), sensitivity._replay_hold(base)
    assert all(e[3] == "replay exact" for e in exact if isinstance(e[0], int)) and len(exact) >= len(hold)
    # the speeds just above the typed one, where a faster caster is a few ms early at a floor: the start replay loses 2 - 5 % of the boss branch on this character (39 % on the owner's Breakthrough
    # profile at 71), the exact replay never loses
    ratios = []
    for x in (69.0, 70.0, 71.0, 72.0):
        overrides, sens = runner._apply([("attack_speed", x)])
        _t, bs, _n = base.block(dict(overrides, timeline_hold=by_start), sens)
        _t, be, ne = base.block(dict(overrides, timeline_hold=exact), sens)
        ratios.append((bs / base.boss_only, be / base.boss_only, ne / base.normal_only))
    assert min(r[0] for r in ratios) < 0.97, ratios
    # The exact replay's own loss was 0.8 % boss / 1.7 % pack at +1 point (0.9922 / 0.9829) before e0331e0.  Since the offline integer boss clock (16 mm steps on the 100 ms AI
    # gate, docs/combat/breakthrough.md "Offline movement timing") a faster caster's Poison Breath stuns land at another phase of the boss's walk and its later impacts a step off, so the same replay reads
    # 0.9804 / 0.9748 at +1 and 0.9891 at +2 (V0 plan, chapter 38-2): the floor is 0.975 (boss) instead of 0.99, the pack's 0.97 holds.  The claim the test defends is relative and still holds with margin:
    # the exact replay stays at least 3 points above the start replay at every speed.
    assert all(r[1] > 0.975 and r[2] > 0.97 for r in ratios), ratios
    assert all(r[1] - r[0] > 0.03 for r in ratios), ratios


def test_a_warm_start_is_never_below_the_plan_it_starts_from_and_a_light_search_returns_a_plan():
    """``placement.climb_from``: a plan found for another speed, evaluated at this one and climbed from - never below it by the placement objective.  ``search_plan(light=True)`` (no Old Music Box refinement)
    is the plan of the normal search without that step."""
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    runner = base.line_runner()
    overrides, sens = runner._apply([("attack_speed", 74.0)])
    own = base.search_plan(overrides, sens, light=True)
    assert own and isinstance(own[0], tuple), own
    climbed = base.climb_plan(base.baseline_plan(), overrides, sens)                    # the typed speed's plan, started from at 74
    pb, pn = base.plain_branches(overrides, sens)
    w = base.w

    def score(plan):
        _t, b, n = base.play_plan(plan, overrides, sens)
        return (1 - w) * b / pb + w * n / pn
    assert score(climbed) >= score(base.baseline_plan()) - 1e-12
    assert score(own) > 0 and base.climb_plan(base.baseline_plan(), overrides, sens) == climbed      # deterministic (memoised)


def test_the_curve_is_linear_in_effective_attack_speed_and_a_line_moves_it_by_diminishing_returns():
    """Owner convention: a line of ``a`` points ADDED at ``t`` moves the effective total by ``a (1 - t / 150)`` (a 7 line at 68: +3.83), REMOVING a worn one by ``t - remove(t, a)`` (68 -> 63.99: -4.01)."""
    close(LP.compose("dr150", 68.0, 7.0), 68.0 + 7.0 * (1 - 68.0 / 150))
    close(LP.compose("dr150", 68.0, 7.0) - 68.0, 3.8266666666666667, 1e-12)
    close(68.0 - LP.remove("dr150", 68.0, 7.0), 4.013986013986014, 1e-12)
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    sm = base.line_runner().smoother("attack_speed")
    kb, kn = sm._analytic_k()
    typed, w = sm.typed, sm.w

    def blend(x0, x1):                                                           # the two branches' power laws, blended by the time weight (bug 9)
        return (1 - w) * ((100 + x1) / (100 + x0)) ** kb + w * ((100 + x1) / (100 + x0)) ** kn
    up, down = typed + 3.8266666666666667, typed - 4.013986013986014
    close(sm.growth(typed, LP.compose("dr150", typed, 7.0)), blend(typed, up), 1e-12)
    close(sm.growth(LP.remove("dr150", typed, 7.0), typed), blend(down, typed), 1e-12)
    # the Stat values unit: "+1 line point combined by DR per +1 % DPS" = 1 / (the % DPS of one line point's effective step)
    row = sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")
    eff = 1 * (1 - typed / 150)
    assert row["units_per_1pct"] > 0 and abs(row["units_per_1pct"] * (row["pct_gain"] - 100) - 1) < 1e-9
    pct_per_eff = blend(typed, typed + 8 * eff) - 1
    assert 0.5 * pct_per_eff / 8 < (row["pct_gain"] - 100) / 100 < 2 * pct_per_eff / 8 + 1e-9


def test_the_basic_attack_budget_is_the_typed_plans_own_count_over_its_actions_per_second():
    """On the real model: ``n_basic`` = the casts of the timeline actions flagged ``basic`` in the typed plan's result, ``T_basic = n_basic / actions_per_second``, ``T_fight`` = the timeline's end,
    and the basic row's eps = ``(rho - 1) (T_fight / T_basic) / probe`` (rho = the closed form's actions per second at typed + 8 over typed)."""
    raw, base = REF.owner(REF.BT_PROFILE)
    runner = base.line_runner()
    sm = runner.smoother("attack_speed")
    sm._analytic_k()
    res = base.model.result()
    basic_ids = {a["id"] for a in base.model.content.timeline.actions if a.get("basic")}
    n_basic = sum(c for skill, c in res["timeline"]["casts"].items() if skill in basic_ids)
    aps = res["derived"]["actions_per_second"]
    tl = LP._AnalyticOps(runner, "attack_speed").timeline()
    assert n_basic > 20 and tl["n_basic"] == n_basic and tl["basic_key"] == res["skills"][0]["key"]
    close(tl["basic_s"], n_basic / aps)
    close(tl["fight_s"], res["timeline"]["end_ms"] / 1000.0)
    info = sm.info
    assert info["n_basic"] == n_basic and 0 < info["basic_s"] < info["fight_s"]
    close(info["eps_basic"], (info["rho"] - 1.0) * (info["fight_s"] / info["basic_s"]) / info["probe"], 1e-12)
    assert info["rho"] > 1.0 and info["eps_basic"] > (info["rho"] - 1.0) / info["probe"]            # more speed buys more basic casts than the rate alone: the other skills' casts leave the time to them
    for br in ("boss", "normal"):                                                                     # the shares of a branch are its rows' DPS over the branch's total: they add up to 1 (companion = one row)
        close(sum(c[1] for c in info["branches"][br]["carriers"]), 1.0, 1e-9)


def test_a_second_base_of_the_same_character_reads_the_same_curve_without_a_single_model_run():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    first = base.line_runner().smoother("attack_speed")
    ratios = first.ratios(80.0)
    assert first.knot_runs == 2
    again = sensitivity._Base(dict(inp), class_module=fp_mage)
    runner = again.line_runner()
    second = runner.smoother("attack_speed")
    assert second is not first and second.ratios(80.0) == ratios and (second.knot_runs, second.searches, runner.evaluations) == (0, 0, 0)


def test_the_production_path_never_searches_plays_or_replays_a_plan_for_attack_speed():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    sens = sensitivity.run(fp_mage, dict(inp), which=["stats"])                       # (built before the guard: the base itself places the casts)
    calls = []
    saved = {n: getattr(sensitivity._Base, n) for n in ("search_plan", "climb_plan", "play_plan", "plain_branches", "baseline_stuns")}

    def guard(name):
        def stop(self, *a, **k):
            calls.append(name)
            raise AssertionError(name)
        return stop
    for n in saved:
        setattr(sensitivity._Base, n, guard(n))
    try:
        SM.clear_store()
        row = sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")
        pricing = cubes.pricing_from_sensitivity(sens, dict(inp), fp_mage)
        model = cubes.CubeModel(pricing)
        rows = [cubes._normalise_row(r) for r in cubes.default_gear()]
        earrings = next(r for r in rows if r["slot"] == "earrings" and r["potential_type"] == "Potential")
        g = model.lines_factor([("Attack Speed %", 7.0)], model.row_bases(earrings, rows))
        out = LP.equipment_exact(fp_mage, inp, {"attack": 0, "lines": [("Attack Speed %", 7.0)]}, {}, equipment.STAT_TO_SWEEP_KEY, runner=LP.LineRunner(base))
    finally:
        for n, f in saved.items():
            setattr(sensitivity._Base, n, f)
    assert calls == [] and row["units_per_1pct"] > 0 and g >= 1.0 and out["current"]["pct"] >= 0


def test_switched_off_the_attack_speed_pricing_is_one_exact_model_run_per_total():
    inp, base = _base("World Boss", attack_speed=60)
    typed = base.line_runner().typed("attack_speed")
    old = SM.ENABLED
    SM.ENABLED = False
    try:
        runner = LP.LineRunner(base)
        assert runner.smoother("attack_speed") is None
        assert runner.run({"attack_speed": typed + 9.0}) == LP.LineRunner(base, smooth=False).run({"attack_speed": typed + 9.0})
    finally:
        SM.ENABLED = old
    assert LP.LineRunner(base).smoother("attack_speed").spec.method == SM.ANALYTIC


def test_the_analytic_stack_reads_every_class_through_its_own_basic_row_and_companion():
    """Data-driven (every class of ``engine.CLASSES``, Breakthrough with a companion): the basic attack row is the class's first row, the timeline has exactly one basic action and the plan casts it, every row of the
    timeline result has a closed-form counterpart (nothing is silently AS independent), both exponents are finite and non-negative and the Stat values unit is positive."""
    import importlib
    import engine
    for cid in engine.CLASSES:
        module = importlib.import_module(f"engine.classes.{cid}")
        SM.clear_store()
        d = make_inputs(module, "Breakthrough", "late", True, **{"timeline_mode": "Timeline"})
        d["typed_includes_artifacts"] = False
        base = sensitivity._Base(dict(d), class_module=module)
        row = sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")
        sm = base.line_runner().smoother("attack_speed")
        assert sm is not None and sm.spec.method == SM.ANALYTIC, cid
        info = sm.info
        res = base.model.result()
        basic_ids = [a["id"] for a in base.model.content.timeline.actions if a.get("basic")]
        assert len(basic_ids) == 1 and info["n_basic"] > 0 and info["basic_s"] > 0, (cid, basic_ids)
        assert info["rho"] > 1.0 and info["eps_basic"] > 0, cid
        assert all(math.isfinite(k) and k >= 0 for k in info["k"]) and max(info["k"]) > 0, (cid, info["k"])
        assert info["branches"]["boss"]["carriers"][0][0] in {s["key"] for s in res["skills"]} | {"companion"}
        assert any(c[0] == "companion" for c in info["branches"]["boss"]["carriers"]) == bool(res.get("companion")), cid
        for br in ("boss", "normal"):
            assert sum(sh for _k, sh in info["branches"][br]["missing"]) < 0.05, (cid, br, info["branches"][br]["missing"])
        assert row["units_per_1pct"] > 0 and math.isfinite(row["units_per_1pct"]), cid


def test_every_noisy_stat_curve_is_non_decreasing_where_it_must_be():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68, skill_cooldown_decrease=0, buff_duration_increase_pct=20, total_mp=9000, mp_regen=20,
                      mp_pct_equips=30, companion_summon_time_increase_pct=12)
    runner = base.line_runner()
    for key in ("attack_speed", "skill_cooldown_decrease", "buff_duration_increase_pct", "mp_pct_equips", "companion_summon_time_increase_pct", "skill_lvl_all"):
        sm = runner.smoother(key)
        if key == "mp_pct_equips" and mp_pressure.economy(base) is not None:
            # a mage with the analytic MP price (2026-12-25, engine/common/mp_pressure.py) has no knots for Max MP %: the pool is priced directly, monotone by construction
            assert sm is None
            typed, reference = runner.typed(key), runner.run({})
            g = [runner.ratio(runner.run({key: max(0.0, typed + i)}), reference) for i in range(-30, 61, 3)]
            assert all(b >= a - 1e-12 for a, b in zip(g, g[1:])) and min(g) > 0, g
            continue
        assert sm is not None, key
        typed = sm.typed
        xs = [max(0.0, typed - sm.spec.below - 5 + 0.5 * i * sm.spec.step / 2) for i in range(0, int((sm.spec.below + sm.spec.above + 12) / (sm.spec.step / 2)) + 2)]
        g = [sm.growth(typed, x) for x in xs]
        assert all(b >= a - 1e-12 for a, b in zip(g, g[1:])), (key, g)
        assert min(g) > 0


def test_runner_totals_of_smoothed_stats_scale_the_branches_and_leave_the_rest_to_the_model():
    inp, base = _base("World Boss", attack_speed=60)
    runner = base.line_runner()
    typed = runner.typed("attack_speed")
    a = runner.run({"attack_speed": typed + 9.0})
    sm = runner.smoother("attack_speed")
    rb, rn = sm.ratios(typed + 9.0)
    t0, b0, n0 = runner.run({"attack_speed": typed})
    close(a[1], b0 * rb)
    close(a[2], n0 * rn)
    raw = LP.LineRunner(base, smooth=False).run({"attack_speed": typed + 9.0})
    assert raw[0] != a[0] or rb == 1.0                                          # the raw run is a different number (noise) unless the curve is flat
    both = runner.run({"attack_speed": typed + 9.0, "damage": base.inputs["damage"] + 10.0})
    dmg = runner.run({"damage": base.inputs["damage"] + 10.0})
    close(both[1], dmg[1] * rb)                                                  # independent factors: Damage % from the model, Attack Speed from the curve


def test_a_closed_form_fight_is_not_smoothed_and_keeps_one_exact_run_per_total():
    SM.clear_store()
    inp = inputs("Chapter Hunt")
    base = sensitivity._Base(dict(inp), class_module=fp_mage)
    assert not base.model.content.timeline
    runner = base.line_runner()
    for key in SM.SPECS:
        assert runner.smoother(key) is None, key
    typed = runner.typed("attack_speed")
    assert runner.run({"attack_speed": typed + 6.0}) == LP.LineRunner(base, smooth=False).run({"attack_speed": typed + 6.0})


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        t = time.time()
        fn()
        print(f"ok: {fn.__name__} ({time.time() - t:.1f}s)", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
