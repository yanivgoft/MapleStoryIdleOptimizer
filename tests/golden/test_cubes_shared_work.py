#!/usr/bin/env python3
"""ENGINE-ONLY: the work of a cube request is shared (2026-12-22, owner request: "most of the data is shared: every slot rolls the same lines except ONE special line").

Counters, never wall time:
  * the model runs of the noisy stats come from smoothed curves built once per character (``engine/smoothing.py``): a full sheet needs a few dozen runs, not one per distinct total;
  * every distinct (stat, total) is one run for the whole request (``LineRunner`` memo) and a second request / the other track reuses all of them;
  * a roll distribution is memoised per (roll pool, base state of the stats in it) on the PRICING, so rows of one rarity whose slots roll the same lines over equal base states share one
    enumeration, and a later ``CubeModel`` (the web's next 3-row chunk) shares them too;
  * stats that are exactly linear / analytic (Final Damage, Min / Max Damage, Damage %, ...) never run the model;
  * the shared enumeration equals a brute-force triple loop of ``lines_factor`` (1e-12).

    python3 tests/golden/test_cubes_shared_work.py        (also pytest-collectable)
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
from engine import cubes  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from test_line_removal_pricing import inputs, lines_model, sheet  # noqa: E402


def close(a, b, tol=1e-9):
    assert math.isclose(a, b, rel_tol=tol, abs_tol=1e-12), (a, b)


def _random_sheet(seed=5):
    rnd = random.Random(seed)
    values = cubes.roll_values()
    rows = []
    for slot_id in cubes.CUBE_SLOTS:
        for ptype in cubes.POTENTIAL_TYPES:
            rarity = rnd.choice(("epic", "unique", "legendary"))
            lines = []
            for ln in (1, 2, 3):
                pool = {}
                for key in (("ALL", rarity, ln), (slot_id, rarity, ln)):
                    for st, vs in values.get(key, {}).items():
                        pool.setdefault(st, set()).update(vs)
                st = rnd.choice(sorted(pool))
                lines.append((st, float(rnd.choice(sorted(pool[st])))))
            rows.append((slot_id, ptype, rarity, lines))
    return sheet(*rows)


def _pricing(content="Breakthrough", **over):
    from engine import smoothing
    smoothing.clear_store()
    inp = inputs(fp_mage, content, comp=content == "Breakthrough", **over)
    from engine import sensitivity
    sens = sensitivity.run(fp_mage, dict(inp), which=["stats"])
    return cubes.pricing_from_sensitivity(sens, dict(inp), fp_mage)


def test_a_full_sheet_needs_a_few_dozen_model_runs_and_the_second_request_none():
    gear = _random_sheet()
    pricing = _pricing("Breakthrough", chapter_stage="39-2", total_mp=9000, mp_regen=20)
    out1 = cubes.recommend(gear, pricing, max_cubes=100, milestones=[50, 100], sort=False)
    runs = pricing.model_evaluations()
    assert runs < 110, runs                                   # (the raw one-run-per-total pricing needed ~150 for the same sheet, ~600 bound before the smoothing)
    out2 = cubes.recommend(gear, pricing, max_cubes=100, milestones=[50, 100], sort=False)
    assert pricing.model_evaluations() == runs               # every total of the second request is memoised
    assert [r["milestone_ev"] for r in out1] == [r["milestone_ev"] for r in out2]
    # the other track alone after one track: only its own states are new
    pricing2 = _pricing("Breakthrough", chapter_stage="39-2", total_mp=9000, mp_regen=20)
    first = {i for i, g in enumerate(gear) if g["potential_type"] == "Potential"}
    cubes.recommend(gear, pricing2, only=first, max_cubes=100, milestones=[50], sort=False)
    after_one = pricing2.model_evaluations()
    cubes.recommend(gear, pricing2, only={i for i in range(len(gear))} - first, max_cubes=100, milestones=[50], sort=False)
    assert pricing2.model_evaluations() - after_one <= 0.35 * after_one + 6, (after_one, pricing2.model_evaluations())          # the curves are the same: the second track adds a few totals only


def test_distributions_are_shared_between_rows_and_between_models_of_one_pricing():
    pricing = _pricing("World Boss")
    gear = sheet(("face", "Bonus Potential", "unique", [("Final Damage %", 5.0)]), ("neck2", "Bonus Potential", "unique", [("Final Damage %", 5.0)]))
    only = {i for i, g in enumerate(gear) if any(v for _s, v in g["lines"])}
    m1 = cubes.CubeModel(pricing)
    a = cubes.recommend(gear, pricing, only=only, model=m1, sort=False, max_cubes=60, milestones=[60])
    assert m1.stats["core_hits"] == m1.stats["core_misses"] == 3, m1.stats                  # face and neck2 roll the same Final Damage lines over equal base states: one enumeration per tier
    misses = m1.stats["core_misses"]
    m2 = cubes.CubeModel(pricing)                                # the next request's model on the same pricing
    b = cubes.recommend(gear, pricing, only=only, model=m2, sort=False, max_cubes=60, milestones=[60])
    assert m2.stats["core_misses"] == misses                     # nothing is enumerated again
    assert [r["milestone_ev"] for r in a] == [r["milestone_ev"] for r in b]
    assert [r["trace"] if "trace" in r else None for r in a] == [r["trace"] if "trace" in r else None for r in b]


def test_the_shared_enumeration_equals_a_brute_force_triple_loop():
    pricing = _pricing("World Boss", skill_lvl_all=12, crit_rate=90)
    model = cubes.CubeModel(pricing)
    gear = sheet(("earrings", "Potential", "epic", [("Skill Damage %", 8.0), ("Attack Speed %", 3.0)]))
    rows = [cubes._normalise_row(r) for r in gear]
    row = next(r for r in rows if r["slot"] == "earrings" and r["potential_type"] == "Potential")
    bases = model.row_bases(row, rows)
    values, cdf = model._lines_distribution("epic", "earrings", bases)
    pools = model._line_pools("epic", "earrings")
    special = cubes.SLOT_SPECIAL_BLOCKS["earrings"][0]
    combos = {}
    for s1, v1, p1 in pools[0]:
        for s2, v2, p2 in pools[1]:
            for s3, v3, p3 in pools[2]:
                f = model.lines_factor([(s1, v1), (s2, v2), (s3, v3)], bases, special)
                v = bases["_scale"] * (f - 1.0)
                combos[v] = combos.get(v, 0.0) + p1 * p2 * p3
    ref_values = sorted(combos)
    import bisect
    # the production path multiplies precomputed single-line factors (the last bit of a product differs from lines_factor of the triple): compare the distributions, not the supports
    acc, checked = 0.0, 0
    for k, v in enumerate(ref_values):
        acc += combos[v]
        if k + 1 < len(ref_values) and ref_values[k + 1] <= v + 2e-9 * max(abs(v), 1.0):
            continue                                              # (values that differ in the last bits are one cluster: compare at its end)
        i = bisect.bisect_right(values, v + 1e-9 * max(abs(v), 1.0)) - 1
        close(cdf[i], acc, 1e-9) if i >= 0 else close(0.0, acc, 1e-9)
        checked += 1
    assert checked > 300
    close(sum(a * b for a, b in zip(values, [cdf[0]] + [cdf[i] - cdf[i - 1] for i in range(1, len(cdf))])), sum(v * p for v, p in combos.items()), 1e-9)
    assert cdf[-1] == 1.0 and all(b >= a for a, b in zip(cdf, cdf[1:]))


def test_analytic_stats_never_run_the_model():
    pricing = _pricing("World Boss")
    runner = pricing.runner
    n = runner.evaluations
    model = cubes.CubeModel(pricing)
    rows = [cubes._normalise_row(r) for r in sheet(("cape", "Potential", "legendary", [("Final Damage %", 8.0), ("Min Damage Multiplier %", 15.0), ("Max Damage Multiplier %", 10.0)]))]
    row = next(r for r in rows if r["slot"] == "cape" and r["potential_type"] == "Potential")
    bases = model.row_bases(row, rows)
    for stat, value in (("Final Damage %", 12.0), ("Min Damage Multiplier %", 8.0), ("Max Damage Multiplier %", 25.0), ("Damage %", 35.0), ("Skill Damage %", 21.0), ("Critical Damage %", 50.0)):
        model.lines_factor([(stat, value)], bases)
    assert runner.evaluations == n, (n, runner.evaluations)


def test_results_are_deterministic_across_fresh_pricings():
    gear = _random_sheet(9)
    a = cubes.recommend(gear, _pricing("Breakthrough", chapter_stage="39-2", total_mp=9000, mp_regen=20), max_cubes=60, milestones=[60], sort=False)
    b = cubes.recommend(gear, _pricing("Breakthrough", chapter_stage="39-2", total_mp=9000, mp_regen=20), max_cubes=60, milestones=[60], sort=False)
    assert [(r["current_value"], r["milestone_ev"], r["line_loss"], r["smallest_n"]) for r in a] == [(r["current_value"], r["milestone_ev"], r["line_loss"], r["smallest_n"]) for r in b]


def test_duplicate_decisions_reuse_both_chains_without_sharing_output_lists():
    from unittest.mock import patch
    pricing = _pricing()
    m = cubes.CubeModel(pricing)
    first, bonus = cubes.default_gear()[:2]
    gear = [first, dict(first), dict(first, pity=1), bonus]
    kwargs = dict(max_cubes=10, milestones=[10], sort=False, include_trace=True)
    with patch.object(m, "optimal_stopping_trace", wraps=m.optimal_stopping_trace) as opt, \
         patch.object(m, "probability_any_better_roll", wraps=m.probability_any_better_roll) as prob:
        rows = cubes.recommend(gear, pricing, model=m, **kwargs)
        assert opt.call_count == prob.call_count == 3
    for i, row in enumerate(rows):
        assert row == cubes.recommend(gear, pricing, only={i}, **kwargs)[0]
    assert rows[0]["trace"] is not rows[1]["trace"]
    assert rows[0]["prob_any"] is not rows[1]["prob_any"]


def test_short_cube_horizons_match_long_trace_at_pity_edges():
    m = cubes.CubeModel(_pricing(), backend="python")
    for track in cubes.POTENTIAL_TYPES:
        for tier in ("normal", "legendary", "mystic"):
            n = max(1, m.rates[track][tier]["max"])
            for pity in (0, n // 2, n - 1):
                args = (tier, pity, "head", 0., track)
                full = m.optimal_stopping_trace(*args, max_cubes=n + 3)
                for count in (1, 2, max(1, n - pity - 1), n - pity, n + 1):
                    assert m.optimal_stopping_trace(*args, max_cubes=count) == full[:count + 1]


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        t = time.time()
        fn()
        print(f"ok: {fn.__name__} ({time.time() - t:.1f}s)", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
