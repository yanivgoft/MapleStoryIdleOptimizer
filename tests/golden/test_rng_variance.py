#!/usr/bin/env python3
"""ENGINE-ONLY: the per-run spread (p75 / p90) of the chance artifacts, ``engine/rng_variance.py`` + ``engine.sensitivity.artifact_row`` (owner request 2026-12-20).

Silver Pendant (15 % per qualifying attack, 5 s stacks, cap 5) and Peach Tree Herb Pouch (20 %, a refreshing 5 s Weakness) are a dice roll per attack; the artifact table scores
their MEAN.  The rows of those two artifacts now also carry ``gain_p75`` / ``gain_p90`` (the same row at the effect of a run with better luck than 75 % / 90 % of the runs, fed back
through the hidden input ``artifact_effect_scale``) and ``rng`` (the spread facts).  Nothing else changes: every other artifact has no such field, the mean rows are bit-identical.

Covered: the constants against the model's own functions, determinism, the owner's measured Chapter Boss numbers (108 attacks: mean 1.08 stacks, relative sd 23 %, p5-p95 0.69-1.52
stacks, from the stored attack times), quantile order, the convergence with the run count, the exact map to Total DPS (scale 1 == the mean row, both directions agree, DPS grows with
the percentile), content without a spread, the cost, the Average mode fallback, the Chalice fixed-fight diagnostic.

    python3 tests/golden/test_rng_variance.py        (also pytest-collectable)
"""
import json
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import snapshot_common as SC  # noqa: E402
from engine import artifacts as art_mod, rng_variance as R, sensitivity  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from engine.common import peach  # noqa: E402
from engine.data import artifacts as AD  # noqa: E402

OWNER_ATTACKS = tuple(json.loads((HERE / "rng_owner_chapter_boss_attacks.json").read_text())["hits"])
CHANCE_ARTS = tuple(R.CHANCE)
BASE_SLOTS = ({"key": "hexagon_necklace", "star": 5}, {"key": "horn_flute", "star": 1}, {"key": "ring_of_cycles", "star": 1})


def timed(content="Chapter Boss", extra=(), **over):
    d = SC.make_inputs(fp_mage, content, "late", True, artifacts=[*BASE_SLOTS, *extra], timeline_mode="Timeline", typed_includes_artifacts=False,
                       artifact_stars={"silver_pendant": 2, "peach_tree": 1, "chalice": 1},
                       timeline_hold=(), timeline_potion=None, **over)       # (a plan chosen per equipped set would make the equipped and the unequipped base differ: pin it)
    return d


def base_of(content="Chapter Boss", extra=(), **over):
    return sensitivity._Base(timed(content, extra, **over), class_module=fp_mage)


def gains(row):
    return row["pct_gain"] - 100, row["gain_p75"]["pct_gain"] - 100, row["gain_p90"]["pct_gain"] - 100


# ----------------------------------------------------------------------------------------------------------------------------------------------
def test_the_constants_are_the_models_own():
    """capped_mean is the model's own mean stack count / window probability; the chances are the data of PEACH.md."""
    for n in range(0, 40):
        assert math.isclose(R.capped_mean(n, *R.CHANCE["silver_pendant"]), peach.silver_stacks(n), rel_tol=1e-12, abs_tol=1e-15), n
        assert math.isclose(R.capped_mean(n, *R.CHANCE["peach_tree"]), 1 - 0.8 ** n, rel_tol=1e-12, abs_tol=1e-15), n
    assert R.CHANCE["silver_pendant"] == (0.15, 5) and R.CHANCE["peach_tree"] == (0.20, 1) and R.WINDOW_MS == 5000


def test_deterministic_and_memoised():
    a = R.simulate(0.15, 5, OWNER_ATTACKS, OWNER_ATTACKS, tuple(1.0 for _ in OWNER_ATTACKS), 700, 5)
    R.simulate.cache_clear()
    b = R.simulate(0.15, 5, OWNER_ATTACKS, OWNER_ATTACKS, tuple(1.0 for _ in OWNER_ATTACKS), 700, 5)
    assert a == b
    other = R.simulate(0.15, 5, OWNER_ATTACKS, OWNER_ATTACKS, tuple(1.0 for _ in OWNER_ATTACKS), 700, 6)
    assert other != a                                           # (another seed is another sample)
    s1, s2 = R.spread(base_of(), "silver_pendant"), R.spread(base_of(), "silver_pendant")
    assert s1 == s2


def ratios(runs=R.RUNS, seed=R.SEED, hits=OWNER_ATTACKS, chance=0.15, cap=5):
    expected, effects = R.simulate(chance, cap, hits, hits, tuple(1.0 for _ in hits), runs, seed)
    return [e / expected for e in effects]


def test_the_owners_measured_chapter_boss_run():
    """108 qualifying attacks over 68 s, equal weights (the owner's own measure): mean 1.08 stacks per attack, relative sd 23 %, p5-p95 0.69-1.52 stacks, p90 / mean ~ 1.3."""
    hits = OWNER_ATTACKS
    assert len(hits) == 108
    n = [sum(1 for h in hits if t - 5000 < h < t) for t in hits]
    mean_stacks = sum(peach.silver_stacks(x) for x in n) / len(hits)
    assert math.isclose(mean_stacks, 1.08, abs_tol=0.005), mean_stacks
    r = ratios(4000, seed=1)
    mean = sum(r) / len(r)
    sd = math.sqrt(sum((x - mean) ** 2 for x in r) / len(r))
    assert 0.215 < sd / mean < 0.255, sd / mean
    rs = sorted(r)
    lo, hi = R.quantile(rs, 0.05) * mean_stacks, R.quantile(rs, 0.95) * mean_stacks
    assert math.isclose(lo, 0.69, abs_tol=0.04) and math.isclose(hi, 1.52, abs_tol=0.05), (lo, hi)
    assert 1.27 < R.quantile(rs, 0.90) < 1.36
    assert math.isclose(mean, 1.0, abs_tol=0.015)


def test_quantiles_are_ordered_and_p50_is_the_mean():
    for chance, cap, tol in ((0.15, 5, 0.05), (0.20, 1, 0.07)):
        rs = sorted(ratios(chance=chance, cap=cap))
        qs = [R.quantile(rs, p) for p in (0.05, 0.25, 0.50, 0.75, 0.90, 0.95)]
        assert qs == sorted(qs) and qs[3] < qs[4] < qs[5], qs
        assert abs(qs[2] - 1.0) < tol, (chance, qs[2])              # the median is within a few % of the mean (the Peach window is capped at 'always up': a mild skew)
        assert qs[3] > 1.0 > qs[1]


def test_more_runs_converge():
    """The p90 estimate of different seeds spreads less with more runs; the mean ratio stays within 4 sigma / sqrt(runs)."""
    def spread_of(runs):
        vals = [R.quantile(sorted(ratios(runs, seed)), 0.90) for seed in range(1, 9)]
        mu = sum(vals) / len(vals)
        return math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals)), mu
    (s_small, m_small), (s_big, m_big) = spread_of(200), spread_of(3000)
    assert s_big < s_small / 2, (s_small, s_big)
    assert abs(m_big - m_small) < 0.1
    for runs in (200, 800, 3200):
        r = ratios(runs, 3)
        assert abs(sum(r) / len(r) - 1.0) < 4 * 0.24 / math.sqrt(runs), runs


def test_calibrate_only_clamps_where_a_window_would_exceed_always_up():
    assert R.calibrate([1, 1], [0.5, 0.5], 1.2) == 1.2                                 # nothing reaches 'always up'
    s = R.calibrate([1, 1], [0.9, 0.3], 1.3)                                           # the busy impact saturates: the quiet one has to take more
    assert s > 1.3
    got = sum(m * min(1.0, s * v) for m, v in zip([1, 1], [0.9, 0.3]))
    assert math.isclose(got, 1.3 * (0.9 + 0.3), rel_tol=1e-9)
    s = R.calibrate([1], [0.8], 5.0)                                                   # unreachable ratio: saturates at the largest reachable effect (always up)
    assert min(1.0, s * 0.8) == 1.0


def test_rows_have_the_fields_exactly_where_there_is_a_dice_roll():
    base = base_of()
    table = sensitivity.artifact_table(base)
    for r in table["rows"]:
        if r["key"] in CHANCE_ARTS:
            assert {"gain_p75", "gain_p90", "rng"} <= set(r), r["key"]
            assert r["rng"]["kind"] == r["key"] and r["rng"]["weights"] == "impacts"
        else:
            assert not ({"gain_p75", "gain_p90"} & set(r)), r["key"]
    by = {r["key"]: r for r in table["rows"]}
    for key in CHANCE_ARTS:
        mean, p75, p90 = gains(by[key])
        assert 0 < mean < p75 < p90, (key, mean, p75, p90)
        assert by[key]["gain_p75"]["effect_ratio"] < by[key]["gain_p90"]["effect_ratio"]
    # Silver varies much more than Peach (a window that is up 80 % of the time against a 5-stack counter), and on the owner's profile its p90 is ~ +30 % above its mean
    s, p = by["silver_pendant"], by["peach_tree"]
    assert s["rng"]["relative_sd"] > p["rng"]["relative_sd"] > 0.05
    assert 1.2 < s["gain_p90"]["effect_ratio"] < 1.5, s["gain_p90"]["effect_ratio"]


def test_the_mean_row_is_untouched_and_scale_one_is_the_mean():
    """The new code only ADDS fields: the mean numbers are bit-identical with it switched off; ``artifact_effect_scale`` 1.0 / absent reproduce the same model bit for bit."""
    base = base_of()
    with_spread = {r["key"]: r for r in sensitivity.artifact_table(base)["rows"]}
    real = R.has_spread
    R.has_spread = lambda a: False
    try:
        without = {r["key"]: r for r in sensitivity.artifact_table(base)["rows"]}
    finally:
        R.has_spread = real
    for key, r in without.items():
        for field in ("dps_gain", "pct_gain", "new_total", "ratio"):
            assert r[field] == with_spread[key][field], (key, field)
    for art in CHANCE_ARTS:
        star = base.stars[art]
        assert sensitivity._toggle_block(base, art, False, star, (), 1.0) == sensitivity._toggle_block(base, art, False, star)
    d = timed(extra=({"key": "silver_pendant", "star": 2},))
    m0 = fp_mage.model(d)
    m1 = fp_mage.model(dict(d, artifact_effect_scale={"silver_pendant": 1.0}))
    assert m0.total_dps == m1.total_dps and m0.art_effects.rows == m1.art_effects.rows


def test_scale_moves_the_whole_model_monotonically_and_is_capped_at_always_up():
    for content in ("Chapter Boss", "Breakthrough"):
        totals = []
        for scale in (0.8, 1.0, 1.2):
            d = timed(content, extra=({"key": "silver_pendant", "star": 2}, {"key": "peach_tree", "star": 1}))
            totals.append(fp_mage.model(dict(d, artifact_effect_scale={"silver_pendant": scale})).total_dps)
        assert totals[0] < totals[1] < totals[2], (content, totals)
        d = timed(content, extra=({"key": "peach_tree", "star": 1},))
        t = [fp_mage.model(dict(d, artifact_effect_scale={"peach_tree": s})).total_dps for s in (0.9, 1.0, 1.1)]
        assert t[0] < t[1] < t[2]
    # a scale of 3 on a window that is up ~80 % of the time cannot exceed 'always up' (the row is clamped)
    d = timed(extra=({"key": "peach_tree", "star": 1},))
    m = fp_mage.model(dict(d, artifact_effect_scale={"peach_tree": 3.0}))
    assert m.art_effects.rows["peach_enemy_dmg_taken"] <= art_mod.sv("peach_tree_enemy_dmg_taken", 1) + 1e-12
    assert m.art_effects.mean_rows["peach_enemy_dmg_taken"] < m.art_effects.rows["peach_enemy_dmg_taken"]


def test_a_blended_fight_varies_the_boss_side_only():
    """Breakthrough: the normal-monster branch keeps the mean row's numbers, so the percentile gain is the boss side's run diluted by the boss time weight."""
    base = base_of("Breakthrough")
    assert 0 < base.w < 1
    row = sensitivity.artifact_row(base, "silver_pendant")
    scale = R.spread(base, "silver_pendant")["scale"]["p90"]
    total, boss, normal = sensitivity._toggle_block(base, "silver_pendant", False, base.stars["silver_pendant"], (), scale)
    mean_total, mean_boss, mean_normal = sensitivity._toggle_block(base, "silver_pendant", False, base.stars["silver_pendant"])
    want = ((1 - base.w) * boss / base.boss_only + base.w * mean_normal / base.normal_only) * 100
    assert math.isclose(row["gain_p90"]["pct_gain"], want, rel_tol=1e-9), (row["gain_p90"]["pct_gain"], want)
    full = ((1 - base.w) * boss / base.boss_only + base.w * normal / base.normal_only) * 100       # (what the plain re-run would say)
    assert full > want or math.isclose(full, want, rel_tol=1e-3)


def test_both_directions_agree():
    """An equipped chance artifact (its removal) and the same one unequipped (its equip) are the same real pair: the mean rows are identical, the percentile rows agree to a few
    hundredths of a point (the percentile is drawn from the baseline each side sees: ~0.03 pp)."""
    for content in ("Chapter Boss", "Breakthrough"):
        for art, star in (("silver_pendant", 2), ("peach_tree", 1)):
            off = sensitivity.artifact_row(base_of(content), art)
            on = sensitivity.artifact_row(base_of(content, extra=({"key": art, "star": star},)), art)
            assert on["equipped"] and not off["equipped"]
            assert math.isclose(on["pct_gain"], off["pct_gain"], rel_tol=1e-9), (content, art, on["pct_gain"], off["pct_gain"])
            for a, b in zip(gains(off), gains(on)):
                assert abs(a - b) < 0.12, (content, art, a, b)


def test_no_spread_where_the_model_has_no_effect():
    # Chapter Hunt: both artifacts are exactly 0 (and the content is continuous)
    base = sensitivity._Base(timed("Chapter Hunt"), class_module=fp_mage)
    rows = {r["key"]: r for r in sensitivity.artifact_table(base)["rows"]}
    for key in CHANCE_ARTS:
        assert "gain_p75" not in rows[key] and "gain_p90" not in rows[key] and rows[key]["pct_gain"] == 100.0
    assert R.spread(base, "silver_pendant") is None and R.spread(base, "horn_flute") is None
    # pure normal-monster content: the rolls are per enemy hit and a pack averages its stacks / windows out, so there is no per-run spread to show
    pack = sensitivity._Base(timed("EXP Dungeon"), class_module=fp_mage)
    assert pack.model.monster_type == "normal" and R.spread(pack, "silver_pendant") is None
    for r in sensitivity.artifact_table(pack)["rows"]:
        assert "gain_p75" not in r and "gain_p90" not in r, r["key"]
    assert not R.has_spread("chalice") and not R.has_spread("old_music_box")


def test_average_mode_falls_back_to_the_steady_attack_rate():
    d = timed()
    d["timeline_mode"] = "Average"
    base = sensitivity._Base(d, class_module=fp_mage)
    sp = R.spread(base, "silver_pendant")
    assert sp is not None and sp["weights"] == "attacks" and sp["attacks"] > 20
    row = sensitivity.artifact_row(base, "silver_pendant")
    mean, p75, p90 = gains(row)
    assert 0 < mean < p75 < p90


def test_cost_is_bounded():
    """One spread() call is ~10-100 ms; the whole artifact table grows by far less than a second (4 extra model evaluations + the simulation)."""
    base = base_of()
    sensitivity.artifact_table(base)                    # warm every cache
    off, on = [], []
    real = R.has_spread
    for _ in range(2):
        R.has_spread = lambda a: False
        t = time.perf_counter()
        sensitivity.artifact_table(base)
        off.append(time.perf_counter() - t)
        R.has_spread = real
        R.simulate.cache_clear()
        t = time.perf_counter()
        sensitivity.artifact_table(base)
        on.append(time.perf_counter() - t)
    assert min(on) - min(off) < 1.0, (min(on), min(off))
    R.simulate.cache_clear()
    t = time.perf_counter()
    R.spread(base, "silver_pendant")
    assert time.perf_counter() - t < 0.5


def test_chalice_fixed_fight_diagnostic():
    """The model's Chalice is the best case (a window over the whole last 30 s); the real process needs a 2 % proc per kill.  Breakthrough: a long window (Buff Duration) covers the
    boss phase iff ANY proc happens in the normal phase."""
    base = base_of("Breakthrough")
    ctx = base.model.art_ctx
    info = R.chalice_fixed_fight(ctx)
    assert info["model_boss"] == 1.0
    kills = int((ctx.boss_appear) / (60 / AD.CHALICE_KILLS_PER_MINUTE))
    want = 1 - (1 - AD.CHALICE_PROC_CHANCE) ** kills
    if 30 * (1 + ctx.bdi / 100) >= ctx.fight_duration:
        assert math.isclose(info["p_full_boss"], want, abs_tol=0.04), (info["p_full_boss"], want)
    assert info["mean_boss"] < info["model_boss"] and info["mean_normal"] < info["model_normal"] + 1e-9
    assert R.chalice_fixed_fight(base_of("Chapter Boss").model.art_ctx) is None             # boss-only content: no Chalice
    assert R.chalice_fixed_fight(sensitivity._Base(timed("Chapter Hunt"), class_module=fp_mage).model.art_ctx) is None      # continuous
    row = {r["key"]: r for r in sensitivity.artifact_table(base_of("Breakthrough", extra=({"key": "chalice", "star": 1},)))["rows"]}["chalice"]
    assert row["rng"]["kind"] == "chalice_best_case" and "gain_p75" not in row


def test_old_music_box_and_the_deterministic_artifacts_have_no_spread():
    base = base_of(extra=({"key": "old_music_box", "star": 1},))
    rows = {r["key"]: r for r in sensitivity.artifact_table(base)["rows"]}
    for key in AD.ARTIFACT_LABELS:
        if key in CHANCE_ARTS:
            continue
        assert "gain_p75" not in rows[key] and "gain_p90" not in rows[key], key
    assert set(R.CHANCE) == {"silver_pendant", "peach_tree"}


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
