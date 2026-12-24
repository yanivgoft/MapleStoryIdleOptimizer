#!/usr/bin/env python3
"""The LONG-TERM PRICING WEIGHT BAND (owner, 2026-12-24; ``engine/common/weight_band.py``, KNOWN_GAPS "Long-term pricing weight band").  Plain ``python3`` runnable, also pytest-collectable.

Cubes, Equipment compare and Artifact potentials blend the two branches' growth with the derived boss / normal weight clamped into (0.30, 0.70) of the NORMAL weight, where both phases count.
Everything is evaluated in the closed-form model (``timeline_mode`` Average: milliseconds per case) with the Breakthrough / Hero Dungeon weights FORCED through the engine's ``_goal`` input; the
cases and the numbers of the engine BEFORE the band (commit 230f8dc) are ``long_term_cases.py`` / ``long_term_band_baseline.json``.

  (a) the clamp function: inside the band the SAME float, single-branch contents (w = 0 / 1) and the legacy workbook mode untouched, the edges outside, the Hero Dungeon dropdown inside by
      construction, ``report`` / ``weights_used`` shape
  (b) BIT-IDENTICAL to the engine without the band: every case of the baseline whose weight is inside the band or in a single-branch content (cubes rows, pricing rates, Equipment compare,
      Artifact potentials; 3 classes x every content type, Breakthrough at 0.3 .. 0.7, Hero Dungeon at its five choices, a companion case).  (2026-12-24: the Artifact potentials of a MIXED
      content moved from the dollar blend to the time-weighted growth - the baseline's ``potentials`` of those cases were refreshed with the band off, ``test_potentials_weighted.py`` checks
      them by hand; the single-branch ones are still the 230f8dc bytes.)
  (c) outside the band the three tabs read the band EDGE: every percentage field equals the baseline case forced to that edge (a closed-form character without a companion does not depend on
      the weight except through the blend), a normal-only stat is worth MORE than before at a low normal weight and a boss-only stat LESS (and the reverse at a high one)
  (d) what must NOT move: the Stat values rows / rates / runner, the model builds (``base.w`` of the pricing is the derived weight), ``sweep_rates`` without ``long_term``
  (e) every class: the runner of the long-term tabs clamps, the pricing / equipment / potentials report ``weights_used``; the switches (``ENABLED``, legacy mode) restore the derived weights

    python3 tests/golden/test_long_term_band.py
"""
import json
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import long_term_cases as L  # noqa: E402
import registry  # noqa: E402
from engine import cubes, equipment, sens_specs, sensitivity  # noqa: E402
from engine import line_pricing as LP  # noqa: E402
from engine.common import content as C  # noqa: E402
from engine.common import factors, goals  # noqa: E402
from engine.common import weight_band as WB  # noqa: E402

LO, HI = WB.LONG_TERM_WEIGHT_BAND
_BASELINE = {}
_RUNS = {}


def baseline():
    if not _BASELINE:
        _BASELINE.update(json.loads(L.BASELINE_PATH.read_text()))
    return _BASELINE


def runs():
    """{"<class>/<case>": price(...) of the CURRENT engine}: made once (the cases of the baseline file)."""
    if not _RUNS:
        for cid in baseline()["meta"]["classes"]:
            for case_id, inputs in L.all_cases(cid).items():
                _RUNS[f"{cid}/{case_id}"] = L.price(cid, inputs)
    return _RUNS


def edge_of(w):
    return min(HI, max(LO, w))


def untouched(w):
    """A weight the band leaves alone: one phase only (0 / 1) or inside the band."""
    return w <= 0.0 or w >= 1.0 or LO <= w <= HI


def flat(x, path=""):
    if isinstance(x, dict):
        for k in sorted(x):
            yield from flat(x[k], f"{path}/{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from flat(v, f"{path}[{i}]")
    elif isinstance(x, (int, float)):
        yield path, x


def close(a, b, tol=1e-9):
    return math.isclose(a, b, rel_tol=tol, abs_tol=1e-9)


PCT_FIELDS = ("current_value_pct", "smallest_n", "n_for_50pct", "n_for_75pct", "milestone_ev_pct", "row_loss_pct", "line_loss_pct")


def pct_view(case):
    """The numbers of a priced case that do not scale with the derived dollar total: cube rows in % of the current DPS, Equipment compare in %, the potentials in % (the time-weighted growth at the
    band's weights, like the other two tabs; since 2026-12-24 - before, the dollars at the band's weights)."""
    cube_rows = [{k: r[k] for k in PCT_FIELDS} for r in case["cubes"]]
    eq = {s: case["equipment"][s]["pct"] for s in ("current", "new")}
    eq["delta_pct"] = case["equipment"]["delta_pct"]
    pots = [dict(key=p["key"], total_pct=p["total_pct"], lines_pct=p["lines_pct"]) for p in case["potentials"]]
    return dict(cubes=cube_rows, equipment=eq, potentials=pots)


# ---- (a) the function ------------------------------------------------------------------------------------------------------------------
def test_the_band_function():
    assert (LO, HI) == (0.30, 0.70)
    for w in (0.3, 0.31, 0.4, 0.5, 0.6, 0.69, 0.7, 0.123456789 + 0.2, 0.5 + 2.0 ** -40):
        assert LO <= w <= HI and WB.long_term_weight(w) is w and WB.long_term_weight(w) == w               # inside the band: the same float
    for w, edge in ((0.02, LO), (0.1, LO), (0.2999999, LO), (0.7000001, HI), (0.9, HI), (0.98, HI)):
        assert WB.long_term_weight(w) == edge, w
    for w in (0.0, 1.0, None):                                                                              # one phase only (a single-branch content) / nothing derived
        assert WB.long_term_weight(w) is w
    assert not WB.long_term_weight(0.0) and WB.long_term_weight(1.0) == 1.0
    # the Hero Dungeon dropdown is inside the band by construction (and so is the frozen workbooks' Breakthrough dropdown): the band bites on the Breakthrough goal weights
    for choice in C.BOSS_NORMAL_WEIGHT_CHOICES:
        w = C.compute_breakthrough_normal_weight_pct(choice) / 100
        assert LO <= w <= HI, (choice, w)
    # the legacy (workbook) mode and the switch give the derived weights back
    with factors.legacy_clamp(True):
        assert WB.long_term_weight(0.02) == 0.02 and not WB.report(0.02)["clamped"]
    WB.ENABLED = False
    try:
        assert WB.long_term_weight(0.98) == 0.98 and not WB.report(0.98)["clamped"]
    finally:
        WB.ENABLED = True
    assert WB.long_term_weight(0.98) == HI


def test_the_report_block():
    r = WB.report(0.08)
    assert r["clamped"] is True and r["normal"] == LO and r["boss"] == 1 - LO and r["derived"] == dict(boss=1 - 0.08, normal=0.08) and r["band"] == [LO, HI]
    r = WB.report(0.55)
    assert r["clamped"] is False and r["normal"] == 0.55 and r["boss"] == 1 - 0.55 and r["derived"] == dict(boss=1 - 0.55, normal=0.55)
    for w in (0.0, 1.0):
        r = WB.report(w)
        assert r["clamped"] is False and r["normal"] == w and r["boss"] == 1 - w
    assert WB.report(0.9, applied=False)["clamped"] is False and WB.report(0.9, applied=False)["normal"] == 0.9         # a pricing that did not use the band says so
    assert abs(WB.report(0.9)["boss"] + WB.report(0.9)["normal"] - 1) < 1e-15


# ---- (b) bit-identical where the band does not bite ------------------------------------------------------------------------------------
def test_inside_the_band_and_single_branch_is_bit_identical_to_the_engine_without_the_band():
    base, got = baseline()["cases"], runs()
    checked = untouched_blended = 0
    for key, want in base.items():
        w = want["weight"]
        if not untouched(w):
            continue
        assert got[key] == want, (f"{key}: {[p for (p, a), (_, b) in zip(flat(got[key]), flat(want)) if a != b][:5]} - inside the band / single-branch the engine must equal the engine without the band; if an "
                                  "unrelated on-purpose model change moved these closed-form numbers, regenerate the baseline (see long_term_cases.py)")
        checked += 1
        untouched_blended += 0.0 < w < 1.0
    assert checked >= 50 and untouched_blended >= 25, (checked, untouched_blended)            # (data-driven: 3 classes x the contents + Breakthrough 0.3 .. 0.7 + Hero Dungeon x 5)
    contents = {k.split("/")[1] for k in base}
    assert {"World Boss", "Chapter Hunt", "PvP", "Hero Dungeon", "Breakthrough"} <= contents


def test_the_switch_off_is_the_engine_without_the_band():
    """``ENABLED`` False = the derived weights: even the extreme cases equal the baseline (the same code path as before)."""
    cid = baseline()["meta"]["classes"][0]
    WB.ENABLED = False
    try:
        for w in (0.02, 0.98):
            key = f"Breakthrough/w{w}"
            assert L.price(cid, L.all_cases(cid)[key]) == baseline()["cases"][f"{cid}/{key}"]
    finally:
        WB.ENABLED = True


# ---- (c) outside the band the three tabs read the band edge ------------------------------------------------------------------------------
def weight_independent(cid):
    """True when the class's closed-form boss / normal DPS of a Breakthrough character do not depend on the weight (the baseline cases at every forced weight have the same two numbers): a
    character FORCED to the band edge is then the same character as the one the band reads at the edge (the FP Mage / Hero models blend phase-dependent buff uptimes by the weight)."""
    cases = baseline()["cases"]
    first = cases[f"{cid}/Breakthrough/w{L.WEIGHTS[0]}"]
    return all((cases[f"{cid}/Breakthrough/w{w}"]["boss"], cases[f"{cid}/Breakthrough/w{w}"]["normal"]) == (first["boss"], first["normal"]) for w in L.WEIGHTS)


def test_outside_the_band_every_percentage_equals_the_band_edge_case():
    base, got = baseline()["cases"], runs()
    moved = 0
    for key, want in base.items():
        w = want["weight"]
        if untouched(w) or "/comp" in key:
            continue
        cid, case = key.split("/", 1)
        assert got[key] != want                                                                        # (the engine without the band read something else there)
        if not weight_independent(cid):
            continue
        edge = base[f"{cid}/Breakthrough/w{edge_of(w)}"]
        a, b = pct_view(got[key]), pct_view(edge)
        for (pa, va), (pb, vb) in zip(flat(a), flat(b)):
            assert pa == pb and close(va, vb), (key, pa, va, vb)
        moved += 1
    assert moved >= 6, moved                                                                         # (the closed-form classes: (0.02, 0.1, 0.23, 0.77, 0.9, 0.98) each)


def test_the_blend_is_the_band_edge_on_the_very_same_model_runs():
    """For every class, however its model reads the weight: the long-term Equipment compare / cube curves are the SAME model runs as the derived-weight ones, blended with the edge weight."""
    for cid in baseline()["meta"]["classes"]:
        m, spec = L.class_module(cid), sens_specs.get(cid)
        maps = spec.stat_to_key or {}
        mapping = maps.get("equipment") or equipment.STAT_TO_SWEEP_KEY
        for w in (0.02, 0.1, 0.9, 0.98):
            inputs = L.inputs_for(cid, "Breakthrough", w)
            edge = edge_of(w)
            runner = LP.LineRunner(sensitivity._Base(dict(inputs), class_module=m))
            runner.w = edge                                                                          # a derived-weight runner told to blend with the edge
            ref = LP.equipment_exact(m, dict(inputs), L.EQUIP["current"], L.EQUIP["new"], mapping, runner=runner)
            got = LP.equipment_exact(m, dict(inputs), L.EQUIP["current"], L.EQUIP["new"], mapping)
            assert got["weights_used"]["clamped"] and got["weights_used"]["normal"] == edge and got["weights_used"]["derived"]["normal"] == w
            assert {k: v for k, v in got.items() if k != "weights_used"} == {k: v for k, v in ref.items() if k != "weights_used"}, (cid, w)
            # the cube curves: factor = (1 - edge) boss growth + edge normal growth of the runs the curve itself made
            sens = L.make_sens(sensitivity._Base(dict(inputs), class_module=m), spec)
            pricing = cubes.pricing_from_sensitivity(sens, dict(inputs), m, stat_to_key=maps.get("cubes"), sub_stat_pct_lines=maps.get("cubes_sub_stat_pct"))
            n_curves = 0
            for stat, (curve, _comp, _per) in pricing.line_curves.items():
                if not isinstance(curve, cubes.ExactCurve) or curve.cid in ("final_damage", "min_max_damage") or isinstance(curve, cubes.SmoothCurve):
                    continue
                x0 = curve.typed
                x1 = LP.compose(curve.kind, x0, 2.0)
                (_t0, b0, n0), (_t1, b1, n1) = curve.at(x0), curve.at(x1)
                assert curve.w == edge and curve.factor(2.0, x0) == (1 - edge) * (b1 / b0 if b0 != 0 else 1.0) + edge * (n1 / n0 if n0 != 0 else 1.0), (cid, w, stat)
                n_curves += 1
            assert n_curves >= 5, (cid, n_curves)


def test_a_normal_only_stat_is_worth_more_and_a_boss_only_stat_less_when_the_pack_is_the_strong_side():
    """Low normal weight (the pack is cleared with room to spare): the band raises the normal side to 30 %; a high one lowers it to 70 %.  Equipment compare: the CURRENT item's boss line / the NEW
    item's normal line (the stat lines: ``Boss Monster Damage %`` x3 slots, ``Normal Monster Damage %``); the cube rows: the Basic Attack Target Increase line (normal monsters only)."""
    base, got = baseline()["cases"], runs()
    checked = 0
    for key, old in base.items():
        w = old["weight"]
        if untouched(w) or "/comp" in key:
            continue
        new = got[key]
        boss_line_old, boss_line_new = old["equipment"]["current"]["gains"][2], new["equipment"]["current"]["gains"][2]       # (item 1: attack, Damage %, Boss Monster Damage %, Critical Rate %)
        normal_line_old, normal_line_new = old["equipment"]["new"]["gains"][1], new["equipment"]["new"]["gains"][1]           # (item 2: attack, Normal Monster Damage %, Basic Attack Damage %, Final Damage %)
        bati_old, bati_new = old["cubes"][0]["line_loss_pct"][1], new["cubes"][0]["line_loss_pct"][1]                           # (head: Damage %, Basic Attack Target Increase, Critical Rate %)
        if w < LO:                                                                                    # the normal side is the weak weight: the band gives it more
            assert normal_line_new > normal_line_old and bati_new > bati_old and boss_line_new < boss_line_old, (key, normal_line_old, normal_line_new, bati_old, bati_new, boss_line_old, boss_line_new)
        else:                                                                                         # the boss side is the weak weight
            assert normal_line_new < normal_line_old and bati_new < bati_old and boss_line_new > boss_line_old, (key, normal_line_old, normal_line_new, bati_old, bati_new, boss_line_old, boss_line_new)
        checked += 1
    assert checked >= 18


# ---- (d) what must not move ------------------------------------------------------------------------------------------------------------
def test_the_stat_values_the_plan_and_the_model_builds_keep_the_derived_weights():
    cid = baseline()["meta"]["classes"][0]
    spec = sens_specs.get(cid)
    m = L.class_module(cid)
    for w in (0.02, 0.5, 0.98):
        inputs = L.inputs_for(cid, "Breakthrough", w)
        base = sensitivity._Base(dict(inputs), class_module=m)
        assert base.w == w and base.model.normal_weight == w
        sens = L.make_sens(base, spec)
        assert sens["normal_weight"] == w
        plain = cubes.sweep_rates(sens)
        for r in sens["stats"]["rows"]:
            assert plain[r["key"]] == r["dps_gain"]                                                     # (the Stat values' rate: the derived blend)
            assert close(r["dps_gain"], base.total * ((1 - w) * r["boss_ratio"] + w * r["normal_ratio"] - 1), 1e-12)
        long = cubes.sweep_rates(sens, long_term=True)
        if untouched(w):
            assert long == plain
        else:
            edge = edge_of(w)
            for r in sens["stats"]["rows"]:
                assert long[r["key"]] == base.total * ((1 - edge) * r["boss_ratio"] + edge * r["normal_ratio"] - 1)
            assert any(long[k] != plain[k] for k in plain)
        # the Stat values' own runner blends with the derived weight; the long-term runner with the band; the model of the character is the same object
        assert base.line_runner().w == w and not base.line_runner().long_term
        lt = base.line_runner(long_term=True)
        assert lt.long_term and lt.w == edge_of(w) and base.line_runner(long_term=True) is lt and base.line_runner() is not lt
        assert LP.LineRunner(base).w == w                                                                # (the default is the derived weight: every existing caller)
        assert not base.line_runner().weights_used()["clamped"]
        assert lt.weights_used()["clamped"] == (not untouched(w))
        # the pricing of the cube tab: its model is built on the DERIVED weights, only its blend is the band's
        pricing = cubes.pricing_from_sensitivity(sens, dict(inputs), m)
        assert pricing.runner.base.w == w and pricing.runner.w == edge_of(w) and pricing.weights_used == pricing.runner.weights_used()
        assert all(c.w == edge_of(w) for c, _comp, _per in pricing.line_curves.values() if isinstance(c, cubes.ExactCurve) and c.cid not in ("final_damage", "min_max_damage"))


def test_the_other_pricing_modes_keep_the_derived_weights():
    """Only the lines mode (the app's cube pricing) is a long-term pricing: the workbook-style table / the 2026-11-25 legacy mode (tests, workbook-derived goldens) blend as before."""
    cid = baseline()["meta"]["classes"][0]
    m, spec = L.class_module(cid), sens_specs.get(cid)
    inputs = L.inputs_for(cid, "Breakthrough", 0.02)
    sens = L.make_sens(sensitivity._Base(dict(inputs), class_module=m), spec)
    plain = cubes.sweep_rates(sens)
    maps = spec.stat_to_key or {}
    for mode in (None, "legacy"):
        p = cubes.pricing_from_sensitivity(sens, dict(inputs), m, exact_stats=mode, stat_to_key=maps.get("cubes"))
        assert p.weights_used is None
        assert p.dps_per_unit["Damage %"] == plain["damage"]
    assert cubes.pricing_from_sensitivity(sens, dict(inputs), m, stat_to_key=maps.get("cubes")).dps_per_unit["Damage %"] != plain["damage"]
    # a result without the two branch ratios (workbook-derived) keeps its rates
    stripped = dict(sens, stats=dict(sens["stats"], rows=[{k: v for k, v in r.items() if k not in ("boss_ratio", "normal_ratio")} for r in sens["stats"]["rows"]]))
    assert cubes.sweep_rates(stripped, long_term=True) == plain


# ---- (e) every class --------------------------------------------------------------------------------------------------------------------
def test_every_class_prices_the_long_term_tabs_with_the_band_and_reports_it():
    seen = 0
    for cid in registry.ALL:
        m, spec = L.class_module(cid), sens_specs.get(cid)
        assert spec is not None, cid
        for w, clamped in ((0.05, True), (0.5, False)):
            inputs = L.inputs_for(cid, "Breakthrough", w)
            base = sensitivity._Base(dict(inputs), class_module=m)
            assert base.w == w
            runner = base.line_runner(long_term=True)
            assert runner.w == (LO if clamped else w)
            want = dict(boss=1 - runner.w, normal=runner.w, clamped=clamped, derived=dict(boss=1 - w, normal=w), band=[LO, HI])
            assert runner.weights_used() == want
            maps = spec.stat_to_key or {}
            sens = L.make_sens(base, spec)
            pricing = cubes.pricing_from_sensitivity(sens, dict(inputs), m, stat_to_key=maps.get("cubes"), sub_stat_pct_lines=maps.get("cubes_sub_stat_pct"))
            assert pricing.weights_used == want
            eq = LP.equipment_exact(m, dict(inputs), L.EQUIP["current"], L.EQUIP["new"], maps.get("equipment") or equipment.STAT_TO_SWEEP_KEY)
            assert eq["weights_used"] == want
            pots = sensitivity.potential_answer(m, dict(inputs), L.POTENTIALS, [])
            assert pots["weights_used"] == want and len(pots["rows"]) > 30
            assert pots["baseline_total"] == base.total                                                  # (the unit of the gains: the character's own Total, in a mixed content the growth is time-weighted)
            row = next(r for r in pots["rows"] if r["key"] == "book_of_ancient")
            assert "total_pct" in row and all("gain_pct" in l for l in row["lines"])
        seen += 1
    # single-branch contents report their derived weights untouched
    for cid in list(registry.ALL)[:3]:
        for content in ("World Boss", "Chapter Hunt"):
            inputs = L.inputs_for(cid, content)
            base = sensitivity._Base(dict(inputs), class_module=L.class_module(cid))
            used = base.line_runner(long_term=True).weights_used()
            assert used["clamped"] is False and used["normal"] == base.w == (1.0 if content == "Chapter Hunt" else 0.0) and used["boss"] == 1 - base.w
    assert seen >= 15, seen


def test_potentials_inside_the_band_use_the_models_own_total():
    cid = baseline()["meta"]["classes"][0]
    m = L.class_module(cid)
    inputs = L.inputs_for(cid, "Breakthrough", 0.5)
    base = sensitivity._Base(dict(inputs), class_module=m)
    answer = sensitivity.potential_answer(m, dict(inputs), L.POTENTIALS, [])
    assert answer["baseline_total"] == base.total and answer["weights_used"]["clamped"] is False
    assert sensitivity.potential_rows(m, dict(inputs), L.POTENTIALS, []) == answer["rows"]


if __name__ == "__main__":
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        t0 = time.time()
        fn()
        print(f"ok {name} ({time.time() - t0:.1f}s)")
    print("OK: long-term weight band: clamp function, bit-identical inside the band / single-branch, band-edge equality outside, Stat values / plan untouched, every class")
