#!/usr/bin/env python3
"""ENGINE-ONLY: the smoothed responses of the noisy model-run stats (2026-12-22; KNOWN_GAPS "Cubes: smoothed curves, base-state value, track choice, shared work").

Owner report: the earrings read 7 % (they are worth over 10 %); their 7 % Attack Speed line was priced -2.9 % because DPS(attack speed) of a timed fight zig-zags (a failed plan costs the
boss branch 25 - 40 %).  Pinned here: the combination kinds (diminishing returns) are exact inverses, the fit recovers a known response under failures, a records curve is monotone / lazy /
independent of the query order, and on the real model the Attack Speed curve is monotone, deterministic and ONE function for the Stat values row, the cube lines and Equipment compare.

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
from snapshot_common import make_inputs  # noqa: E402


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
    """A synthetic placement landscape for the STEP estimator (no model): the true optimum grows as ``(100 + x) ^ k_true`` on both branches, a plan found by the search at speed ``g`` plays it perfectly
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
        return (("base", self.x0),), 40

    def exact_replay(self):
        return (("exact", 0),), 40

    def search(self, x):
        self.counts["search"] += 1
        return (("srch", round(x, 6)),), 40

    def climb(self, x, plan):
        return plan

    def play(self, x, plan):
        self.counts["play"] += 1
        kind, g = plan[0][0]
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
    spec = spec or SM.SPECS["attack_speed"]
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
    only_base = SM.Spec(SM.STEP, points=SM.SPECS["attack_speed"].points, extra=())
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
    A, B = ((("pa", 0),), 40), ((("pb", 0),), 40)                                      # A: boss rich, pack poor; B: the opposite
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
    d, _ = _step(spec=SM.Spec(SM.STEP, points=SM.SPECS["attack_speed"].points, extra=tuple(reversed(SM.SPECS["attack_speed"].extra))))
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


def test_negative_trend_is_kept_only_where_the_stat_allows_it():
    falling = lambda x: (100.0 - 0.5 * x, 100.0 - 0.5 * x)
    keep, _ = _smoother(falling, 20.0, SM.Spec(SM.RECORDS, 12, 36, 12, negative_ok=True))
    assert keep.growth(20.0, 44.0) < 1.0                                       # an MP-starved rotation: more levels really lose
    clamp, _ = _smoother(falling, 20.0, SM.Spec(SM.RECORDS, 12, 36, 12))
    assert clamp.growth(20.0, 44.0) >= 1.0                                    # any other stat: a player never plays worse with more


# ---- the real model ---------------------------------------------------------------------------------------------------------------------------------------------------
def _base(content="Breakthrough", **over):
    SM.clear_store()
    inp = inputs(content, **over)
    return inp, sensitivity._Base(dict(inp), class_module=fp_mage)


def test_the_attack_speed_curve_is_monotone_deterministic_and_never_prices_a_faster_cast_negative():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    runner = base.line_runner()
    sm = runner.smoother("attack_speed")
    assert sm is not None and sm.spec.method == SM.STEP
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
    assert first and again.knot_runs > 0 and again.searches == len(again.spec.extra)      # (a cleared store asks again; the placement searches themselves are memoised in the process)
    info = again.info
    assert all(r["optimum"] >= 1.0 for r in info["rows"]) and info["k"] > 0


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
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    from engine.common.placement import replay_exact
    hold, pot = base.baseline_plan()
    runner = base.line_runner()
    exact, by_start = replay_exact(base.model), sensitivity._replay_hold(base)
    assert all(e[3] == "replay exact" for e in exact if isinstance(e[0], int)) and len(exact) >= len(hold)
    # the speeds just above the typed one, where a faster caster is a few ms early at a floor: the start replay loses 2 - 5 % of the boss branch on this character (39 % on the owner's Breakthrough
    # profile at 71), the exact replay never loses
    ratios = []
    for x in (69.0, 70.0, 71.0, 72.0):
        overrides, sens = runner._apply([("attack_speed", x)])
        _t, bs, _n = base.block(dict(overrides, timeline_hold=by_start, timeline_potion=pot), sens, rechoose=False)
        _t, be, ne = base.block(dict(overrides, timeline_hold=exact, timeline_potion=pot), sens, rechoose=False)
        ratios.append((bs / base.boss_only, be / base.boss_only, ne / base.normal_only))
    assert min(r[0] for r in ratios) < 0.97, ratios
    assert all(r[1] > 0.99 and r[2] > 0.97 for r in ratios), ratios


def test_a_warm_start_is_never_below_the_plan_it_starts_from_and_a_light_search_returns_a_plan():
    """``placement.climb_from``: a plan found for another speed, evaluated at this one and climbed from - never below it by the placement objective.  ``search_plan(light=True)`` (no Old Music Box refinement)
    is the plan of the normal search without that step."""
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    runner = base.line_runner()
    overrides, sens = runner._apply([("attack_speed", 74.0)])
    own = base.search_plan(overrides, sens, light=True)
    assert isinstance(own[0], tuple) and own[0], own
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
    k = sm._step_k()[0]
    typed = sm.typed
    close(sm.growth(typed, LP.compose("dr150", typed, 7.0)), ((100 + typed + 3.8266666666666667) / (100 + typed)) ** k, 1e-12)
    close(sm.growth(LP.remove("dr150", typed, 7.0), typed), ((100 + typed) / (100 + typed - 4.013986013986014)) ** k, 1e-12)
    # the Stat values unit: "+1 line point combined by DR per +1 % DPS" = 1 / (the % DPS of one line point's effective step)
    row = sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")
    eff = 1 * (1 - typed / 150)
    assert row["units_per_1pct"] > 0 and abs(row["units_per_1pct"] * (row["pct_gain"] - 100) - 1) < 1e-9
    pct_per_eff = ((100 + typed + 8 * eff) / (100 + typed)) ** k - 1
    assert 0.5 * pct_per_eff / 8 < (row["pct_gain"] - 100) / 100 < 2 * pct_per_eff / 8 + 1e-9


def test_the_timed_estimate_agrees_with_the_timeline_off_model_within_thirty_percent():
    """The timeline-off (Average) model has no placement to chaos: its closed-form slope is the sanity check of the timed estimate (never its source).  Owner profile: Breakthrough 7.5 / 7.08."""
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68)
    row = sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")
    avg = sensitivity._Base(dict(inp, timeline_mode="Average"), class_module=fp_mage)
    avg_row = sensitivity.stat_row(avg, "attack_speed", "Attack Speed", "dr150")
    assert 0.7 < row["units_per_1pct"] / avg_row["units_per_1pct"] < 1.3, (row["units_per_1pct"], avg_row["units_per_1pct"])


def test_the_owner_breakthrough_profile_loses_the_companions_stun_at_77_and_80_and_keeps_it_at_71_74_86():
    """Owner profile (fp_mage_owner_breakthrough_inputs.json, typed Attack Speed 68, Blaze Wizard): the baseline's rotation replayed exactly at 77 and 80 drops the companion's third Maelstrom
    (39380 ms at 68), at 71, 74 and 86 it lands again.  The estimator flags the same totals ``edge``: 80 and 98 of its grid, with the grid grown to +36 to reach four valid totals."""
    import json
    from engine.common.placement import replay_exact
    SM.clear_store()
    raw = json.loads((HERE / "fp_mage_owner_breakthrough_inputs.json").read_text())
    base = sensitivity._Base(dict(raw), class_module=fp_mage)
    runner = base.line_runner()
    hold, pot = base.baseline_plan()
    exact = (tuple(replay_exact(base.model)), pot)
    ops = LP._PlanOps(runner, "attack_speed")
    reference = dict(ops.baseline_stuns())
    assert reference[("stun_events", "Companion")] == 2 and reference[("stun_events", "Player")] == 2
    lost = {}
    for x in (71.0, 74.0, 77.0, 80.0, 86.0):
        sig = dict(ops.play(x, exact)[3])
        lost[x] = [k for k, v in reference.items() if sig.get(k, 0) < v]
    assert lost[71.0] == [] and lost[74.0] == [] and lost[86.0] == [], lost
    assert lost[77.0] == [("stun_events", "Companion")] and lost[80.0] == [("stun_events", "Companion")], lost
    sm = runner.smoother("attack_speed")
    sm._step_k()
    info = sm.info
    flagged = [r["total"] for r in info["rows"] if r["edge"]]
    assert 80.0 in flagged and 74.0 not in flagged and 86.0 not in flagged and all(r["lost"] == [("stun_events", "Companion")] for r in info["rows"] if r["edge"]), flagged
    assert info["valid"] >= sm.spec.min_valid and not info["fallback"] and info["reached"] >= 36.0
    assert 6.0 < sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")["units_per_1pct"] < 10.0      # (timeline-off: 7.08)


def test_every_noisy_stat_curve_is_non_decreasing_where_it_must_be():
    inp, base = _base("Breakthrough", comp=True, chapter_stage="38-2", attack_speed=68, skill_cooldown_decrease=0, buff_duration_increase_pct=20, total_mp=9000, mp_regen=20,
                      mp_pct_equips=30, companion_summon_time_increase_pct=12)
    runner = base.line_runner()
    for key in ("attack_speed", "skill_cooldown_decrease", "buff_duration_increase_pct", "mp_pct_equips", "companion_summon_time_increase_pct", "skill_lvl_all"):
        sm = runner.smoother(key)
        assert sm is not None, key
        typed = sm.typed
        xs = [max(0.0, typed - sm.spec.below - 5 + 0.5 * i * sm.spec.step / 2) for i in range(0, int((sm.spec.below + sm.spec.above + 12) / (sm.spec.step / 2)) + 2)]
        g = [sm.growth(typed, x) for x in xs]
        if key == "skill_lvl_all" and sm._negative_trend():
            continue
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
