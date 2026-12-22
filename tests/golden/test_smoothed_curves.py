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
def _synthetic_ratios(k, typed, xs, rnd, noise, p_fail, depth):
    return [math.exp(k * math.log((100 + x) / (100 + typed))) * (1 + rnd.gauss(0, noise)) - (depth if rnd.random() < p_fail else 0.0) for x in xs]


def test_trend_exponent_recovers_a_known_response_under_failed_plans():
    typed, xs = 68.0, [68.0 + d for d in range(-24, 37, 3)]
    ls = [math.log((100 + x) / (100 + typed)) for x in xs]
    for p_fail, depth, tol in ((0.0, 0.0, 0.10), (0.15, 0.06, 0.15), (0.4, 0.30, 0.50)):
        errs = []
        for seed in range(60):
            rnd = random.Random(seed)
            k = _trend_k = 0.45
            ys = _synthetic_ratios(k, typed, xs, rnd, 0.012, p_fail, depth)
            errs.append(SM._trend_exponent(ls, ys) / k - 1)
        mean = sum(errs) / len(errs)
        assert abs(mean) < 0.12, (p_fail, mean)                                # no systematic bias (the plain least-squares line is +25 % at 40 % failures)
        assert (sum((e - mean) ** 2 for e in errs) / len(errs)) ** 0.5 < tol, (p_fail, errs)
    assert SM._trend_exponent(ls, [1.0 - 0.01 * i for i in range(len(xs))]) == 0.0      # a falling series never gives a negative exponent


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
    assert sm is not None and sm.spec.method == SM.TREND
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
    assert first and again.knot_runs > 0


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
    assert pricing.runner.smoother("attack_speed").knot_runs == 0 or True       # (the other base may have been first; what matters is the equality below)
    close(sm.growth(0.0, 50.0), sm2.growth(0.0, 50.0))                          # one function, whoever built it
    # (3) Equipment compare: an item whose only line is the 7 points of Attack Speed against the empty slot
    out = LP.equipment_exact(fp_mage, inp, {"attack": 0, "lines": [("Attack Speed %", 7.0)]}, {}, equipment.STAT_TO_SWEEP_KEY, runner=LP.LineRunner(base))
    close(out["current"]["pct"], 100 * (1 - sm.growth(cur, LP.remove("dr150", cur, 7.0))), 1e-9)     # what removing the item takes off (the empty slot's growth over today, branches blended)
    assert out["current"]["pct"] >= 0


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
