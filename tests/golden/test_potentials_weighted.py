#!/usr/bin/env python3
"""ARTIFACT POTENTIALS READ THE TIME-WEIGHTED GROWTH, not the dollar blend (owner, 2026-12-24: "Artifact potentials should not be dollar-value; for MIXED content every single part must go
through the weighted computation"; ``engine/sensitivity.py::potential_answer``, KNOWN_GAPS "Artifact potentials: time-weighted growth").  Plain ``python3`` runnable, also pytest-collectable.

Everything runs in the closed-form model (``timeline_mode`` Average: milliseconds per case).  MIXED content = both phases count (``0 < w < 1``: Breakthrough, Hero Dungeon); the weights the
tab blends with are the long-term band's (``weights_used``), the same as Cubes and Equipment compare.

  (a) mixed content (FP Mage with a companion, Hero, Dawn Warrior; Breakthrough 32-2 / 40-2, Breakthrough forced to weights outside the band, every Hero Dungeon choice): a line's value is
      ``(1-w') boss_new/boss_base + w' normal_new/normal_base - 1`` computed BY HAND from two plain ``compute`` runs (the stat typed +value), NOT from the engine's internals; ``gain`` is that
      growth x ``baseline_total`` and ``total`` is every active line of the artifact together; the old dollar value ``total_new / total_base - 1`` is shown to DIFFER (so a regression would be seen)
  (b) every SINGLE-branch content: bit-identical to the pre-change expression ``changed Total - Total`` (re-implemented here from the model's own blocks), ``gain_pct`` = gain / Total x 100
  (c) the same line prices alike in Cubes (the linear rate x points), Equipment compare (a new item with that one line against an empty slot) and Artifact potentials, mixed or not
  (d) the answer: additive ``gain_pct`` / ``total_pct``, ``weights_used``, ``baseline_total`` = the character's own Total in mixed content, inactive lines read 0

    python3 tests/golden/test_potentials_weighted.py
"""
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import long_term_cases as L  # noqa: E402
from engine import cubes, equipment, potentials, sens_specs, sensitivity  # noqa: E402
from engine import line_pricing as LP  # noqa: E402
from engine.common import content as C  # noqa: E402
from engine.common import weight_band as WB  # noqa: E402

LO, HI = WB.LONG_TERM_WEIGHT_BAND
CLASSES = ("fp_mage", "hero", "dawn_warrior")                  # (FP Mage and Hero blend the weight into their closed-form models, Dawn Warrior does not)
# the stats a potential line and an equipment line share: (potential stat, equipment stat, the typed input of the stat the hand computation changes (additive stats only) or None)
SHARED = (("Damage %", "Damage %", "damage"), ("Boss Monster Damage %", "Boss Monster Damage %", "boss_damage"), ("Normal Monster Damage %", "Normal Monster Damage %", "normal_damage"),
          ("Critical Rate %", "Critical Rate %", None), ("Defense Penetration %", "Defense Penetration %", None), ("Min Damage Multiplier %", "Min Damage %", None),
          ("Max Damage Multiplier %", "Max Damage %", None))
ART = "book_of_ancient"                                        # Legendary: 3 lines, line n counts from star 1 / 3 / 5 (not equipped here: the lines are what-ifs on the typed stats)


def one_line(stat, rarity="Legendary", art=ART, star=5):
    return {art: {"star": star, "lines": [(rarity, stat)]}}


def mixed_cases(cid):
    """{case id: inputs}: Breakthrough 32-2 / 40-2 (derived weights), Breakthrough forced outside the band (0.1 / 0.9) and at its edge, every Hero Dungeon choice; companion on for FP Mage."""
    m, comp = L.class_module(cid), cid == "fp_mage"
    out = {}
    for stage in ("32-2", "40-2"):
        out[f"Breakthrough {stage}"] = L.inputs_for(cid, "Breakthrough", None, comp, chapter_stage=stage)
    for w in (0.1, 0.3, 0.9):
        out[f"Breakthrough 32-2 w{w}"] = L.inputs_for(cid, "Breakthrough", w, comp, chapter_stage="32-2")
    for choice in C.BOSS_NORMAL_WEIGHT_CHOICES:
        out[f"Hero Dungeon {choice}"] = L.inputs_for(cid, "Hero Dungeon", None, comp, boss_normal_weight_choice=choice)
    assert "Hero Dungeon" in m.schema()["content_types"]
    return out


def single_branch_contents(cid):
    return [c for c in L.class_module(cid).schema()["content_types"] if c not in ("Breakthrough", "Hero Dungeon")]


def by_hand(m, inputs, key, points, w):
    """(time-weighted growth, dollar growth) of adding ``points`` to the typed ``key``: two plain ``compute`` runs, the branch DPS of each, nothing of the engine's potential code."""
    r0, r1 = m.compute(dict(inputs)), m.compute(dict(inputs, **{key: float(inputs[key]) + points}))
    weighted = (1 - w) * (r1["boss_dps"] / r0["boss_dps"]) + w * (r1["normal_dps"] / r0["normal_dps"]) - 1.0
    dollar = r1["total_dps"] / r0["total_dps"] - 1.0
    return weighted, dollar, r0


def close(a, b, rtol=1e-9, atol=1e-12):
    return abs(a - b) <= rtol * max(abs(a), abs(b)) + atol


# ---- (a) mixed content: the weighted growth of the two branches ----------------------------------------------------------------------------------------------------------
def test_mixed_content_lines_are_the_time_weighted_growth_of_the_two_branches():
    checked = differs = 0
    shown = set()
    for cid in CLASSES:
        m = L.class_module(cid)
        for case, inputs in mixed_cases(cid).items():
            base = sensitivity._Base(dict(inputs), class_module=m)
            w = base.w
            assert 0.0 < w < 1.0, (cid, case, w)
            wl = min(HI, max(LO, w))
            used = sensitivity.potential_answer(m, dict(inputs), one_line("Damage %"), [])["weights_used"]
            assert used["normal"] == wl and used["derived"]["normal"] == w and used["clamped"] == (wl != w), (cid, case, used)
            for stat, _eq, key in SHARED:
                if key is None:
                    continue
                answer = sensitivity.potential_answer(m, dict(inputs), one_line(stat), [])
                row = next(r for r in answer["rows"] if r["key"] == ART)
                line, value = row["lines"][0], potentials.VALUES[stat]["Legendary"]
                weighted, dollar, r0 = by_hand(m, inputs, key, value, wl)
                assert close(line["gain_pct"], weighted * 100), (cid, case, stat, line["gain_pct"], weighted * 100)
                assert close(line["gain"], answer["baseline_total"] * weighted), (cid, case, stat)
                assert answer["baseline_total"] == base.total and close(base.total, r0["total_dps"])                # (the unit: the model's own Total, shown nowhere)
                assert close(row["total_pct"], line["gain_pct"]) and close(row["total"], line["gain"])             # one active line: the artifact's total is that line
                # the weights the tab says it used are the ones the numbers carry: the derived-weight blend is another number when the band bites
                at_derived, _d, _r = by_hand(m, inputs, key, value, w)
                if wl != w and stat != "Damage %":                       # (Damage % grows both branches alike: the blend does not matter)
                    assert not close(line["gain_pct"], at_derived * 100, 1e-6), (cid, case, stat)
                # the OLD (dollar) value is another number wherever the dollar blend weighs the two branches differently from the time weights (the effective normal weight of the dollars =
                # w n0 / ((1-w) b0 + w n0)) and the stat is on one side only: a regression to the dollar blend would be seen
                eff = w * r0["normal_dps"] / ((1 - w) * r0["boss_dps"] + w * r0["normal_dps"])
                if stat != "Damage %" and abs(eff - wl) > 0.1:
                    assert abs(dollar - weighted) > 0.05 * abs(weighted), (cid, case, stat, dollar, weighted)
                    assert not close(line["gain_pct"], dollar * 100, 1e-3), (cid, case, stat, "regressed to the dollar blend")
                    differs += 1
                    shown.add((cid, case))
                checked += 1
    assert checked >= 90 and differs >= 30, (checked, differs)
    assert {("fp_mage", "Breakthrough 32-2"), ("fp_mage", "Breakthrough 40-2")} <= shown, shown        # the owner's FP Mage + companion, both stages: the dollar blend was measurably off


def test_the_artifact_total_multiplies_the_lines_through_the_model_and_every_line_is_weighted():
    """Two lines of different stats (Boss Monster Damage % + Damage %): each line alone and the total are weighted growths; the total is the model's combination, not the sum."""
    for cid in CLASSES:
        m = L.class_module(cid)
        for case, inputs in mixed_cases(cid).items():
            if not ("32-2" in case or "Equal" in case or "w0.1" in case):
                continue
            base = sensitivity._Base(dict(inputs), class_module=m)
            wl = min(HI, max(LO, base.w))
            state = {ART: {"star": 5, "lines": [("Legendary", "Boss Monster Damage %"), ("Epic", "Damage %")]}}
            row = next(r for r in sensitivity.potential_answer(m, dict(inputs), state, [])["rows"] if r["key"] == ART)
            r0 = m.compute(dict(inputs))
            both = m.compute(dict(inputs, boss_damage=inputs["boss_damage"] + 14.0, damage=inputs["damage"] + 6.0))
            want = ((1 - wl) * both["boss_dps"] / r0["boss_dps"] + wl * both["normal_dps"] / r0["normal_dps"] - 1.0) * 100
            assert close(row["total_pct"], want), (cid, case, row["total_pct"], want)
            for line, key, v in zip(row["lines"], ("boss_damage", "damage"), (14.0, 6.0)):
                weighted, _dollar, _r = by_hand(m, inputs, key, v, wl)
                assert close(line["gain_pct"], weighted * 100), (cid, case, key)
            assert row["lines"][2]["gain_pct"] == 0.0 and row["lines"][2]["gain"] == 0.0                              # the empty third line


# ---- (b) single-branch contents: bit-identical to the plain difference of Totals -------------------------------------------------------------------------------------------
def pre_change_rows(m, inputs, state):
    """The expression of the engine BEFORE this change, from the model's own blocks: gain = changed Total - Total (no band in a single-branch content)."""
    base = sensitivity._Base(dict(inputs), class_module=m)
    out = {}
    for art in potentials.AD.ARTIFACT_LABELS:
        s = state.get(art) or {}
        star = s["star"] if "star" in s else potentials.default_star(art)
        n = potentials.num_lines(art)
        lines = [tuple(x) for x in (s.get("lines") or [])][:n]
        while len(lines) < n:
            lines.append((potentials.DEFAULT_RARITY, potentials.NONE_STAT))
        unlock = potentials.line_min_star(art)
        gains = []
        for i in range(n):
            gain = 0.0
            if potentials.resolve_star(star) >= unlock[i]:
                one = sensitivity.line_steps(base, art, {"star": star, "lines": [lines[i] if j == i else (potentials.DEFAULT_RARITY, potentials.NONE_STAT) for j in range(n)]})
                if one:
                    gain = sensitivity._steps_block(base, one)[0] - base.total
            gains.append(gain)
        steps = sensitivity.line_steps(base, art, {"star": star, "lines": lines})
        out[art] = (gains, (sensitivity._steps_block(base, steps)[0] - base.total) if steps else 0.0)
    return base, out


def test_single_branch_contents_are_bit_identical_to_the_plain_difference_of_totals():
    state = {"book_of_ancient": {"star": 5, "lines": [("Legendary", "Damage %"), ("Epic", "Critical Rate %"), ("Rare", "Boss Monster Damage %")]},
             "pigs_ribbon": {"star": 5, "lines": [("Unique", "Defense Penetration %"), ("Rare", "Normal Monster Damage %")]}, **one_line("Boss Monster Damage %")}
    n_rows = 0
    for cid in CLASSES:
        m = L.class_module(cid)
        for content in single_branch_contents(cid):
            inputs = L.inputs_for(cid, content, None, cid == "fp_mage")
            base, want = pre_change_rows(m, inputs, state)
            assert base.w in (0.0, 1.0), (cid, content, base.w)
            answer = sensitivity.potential_answer(m, dict(inputs), state, [])
            assert answer["baseline_total"] == base.total and answer["weights_used"]["clamped"] is False
            for row in answer["rows"]:
                gains, total = want[row["key"]]
                assert [l["gain"] for l in row["lines"]] == gains and row["total"] == total, (cid, content, row["key"])           # BIT-IDENTICAL (==)
                assert [l["gain_pct"] for l in row["lines"]] == [g / base.total * 100 for g in gains] and row["total_pct"] == total / base.total * 100
                n_rows += 1
    assert n_rows >= 3 * 8 * 30


# ---- (c) the same line prices alike in the three tabs --------------------------------------------------------------------------------------------------------------------
def test_a_potential_line_prices_like_the_same_equipment_line_and_the_cube_rate():
    n_eq = n_rate = 0
    worst_rate = 0.0
    for cid in CLASSES:
        m, spec = L.class_module(cid), sens_specs.get(cid)
        maps = spec.stat_to_key or {}
        mapping = maps.get("equipment") or equipment.STAT_TO_SWEEP_KEY
        cases = dict(mixed_cases(cid))
        cases["World Boss"] = L.inputs_for(cid, "World Boss", None, cid == "fp_mage")
        cases["Chapter Hunt"] = L.inputs_for(cid, "Chapter Hunt", None, cid == "fp_mage")
        for case, inputs in cases.items():
            base = sensitivity._Base(dict(inputs), class_module=m)
            sens = L.make_sens(base, spec)
            rates = cubes.sweep_rates(sens, long_term=True)             # the Cubes tab's linear rates (the band's blend)
            for stat, eq_stat, _key in SHARED:
                s2k = (spec.stat_to_key or {}).get("potentials")
                key = potentials.stat_key(stat, s2k)
                if key is None or mapping.get(eq_stat) != key:
                    continue                                            # (a class whose map sends the two labels to different keys is not a shared line)
                value = potentials.VALUES[stat]["Legendary"]
                answer = sensitivity.potential_answer(m, dict(inputs), one_line(stat), [])
                line = next(r for r in answer["rows"] if r["key"] == ART)["lines"][0]
                eq = LP.equipment_exact(m, dict(inputs), {"attack": 0.0, "lines": []}, {"attack": 0.0, "lines": [(eq_stat, value)]}, mapping)
                assert eq["weights_used"] == answer["weights_used"], (cid, case, stat)
                assert close(line["gain_pct"], eq["new"]["pct"], 1e-9, 1e-9), (cid, case, stat, line["gain_pct"], eq["new"]["pct"])
                n_eq += 1
                if key in ("damage", "boss_damage", "normal_damage"):    # the proven-linear stats the cube tab prices by rate x points
                    rate_pct = rates[key] * value / base.total * 100
                    worst_rate = max(worst_rate, abs(rate_pct - line["gain_pct"]) / max(abs(rate_pct), 1e-12))
                    assert close(line["gain_pct"], rate_pct, 2e-3, 1e-9), (cid, case, stat, line["gain_pct"], rate_pct)   # (a +1 probe x points: the bucket is not exactly linear in every model)
                    n_rate += 1
    assert n_eq >= 3 * 7 * 5 and n_rate >= 3 * 3 * 5, (n_eq, n_rate)
    print(f"   (worst cube-rate deviation {worst_rate:.2e})")


# ---- (d) the answer ------------------------------------------------------------------------------------------------------------------------------------------------------------
def test_the_answer_is_additive_and_inactive_lines_read_zero():
    cid = "fp_mage"
    m = L.class_module(cid)
    inputs = L.inputs_for(cid, "Breakthrough", 0.1, True, chapter_stage="32-2")
    # star 2: line 1 (from star 1) is active, line 2 (from star 3) and 3 (from star 5) are locked
    state = {ART: {"star": 2, "lines": [("Legendary", "Boss Monster Damage %"), ("Legendary", "Damage %"), ("Legendary", "Normal Monster Damage %")]}}
    answer = sensitivity.potential_answer(m, dict(inputs), state, [])
    assert set(answer) == {"rows", "baseline_total", "weights_used"} and answer["weights_used"]["clamped"] is True
    row = next(r for r in answer["rows"] if r["key"] == ART)
    assert set(row) >= {"key", "label", "rank", "equipped", "star", "lines", "total", "total_pct"}
    assert [l["active"] for l in row["lines"]] == [True, False, False]
    assert row["lines"][0]["gain_pct"] > 0 and all(l["gain"] == 0.0 and l["gain_pct"] == 0.0 for l in row["lines"][1:])
    assert all(set(l) == {"rarity", "stat", "active", "gain", "gain_pct"} for l in row["lines"])
    rows = sensitivity.potential_rows(m, dict(inputs), state, [])
    assert rows == answer["rows"]
    quiet = next(r for r in answer["rows"] if r["key"] != ART)                                  # an artifact without lines: nothing
    assert quiet["total"] == 0.0 and quiet["total_pct"] == 0.0


def test_the_band_off_uses_the_derived_weights():
    """``weight_band.ENABLED`` False = the engine without the band: the same weighted growth at the DERIVED weights (no clamp)."""
    cid = "hero"
    m = L.class_module(cid)
    inputs = L.inputs_for(cid, "Breakthrough", 0.1, False, chapter_stage="32-2")
    line = lambda: next(r for r in sensitivity.potential_answer(m, dict(inputs), one_line("Boss Monster Damage %"), [])["rows"] if r["key"] == ART)["lines"][0]["gain_pct"]  # noqa: E731
    banded = line()
    WB.ENABLED = False
    try:
        derived = line()
    finally:
        WB.ENABLED = True
    weighted_derived, _d, _r = by_hand(m, inputs, "boss_damage", potentials.VALUES["Boss Monster Damage %"]["Legendary"], 0.1)
    weighted_band, _d, _r = by_hand(m, inputs, "boss_damage", potentials.VALUES["Boss Monster Damage %"]["Legendary"], LO)
    assert close(derived, weighted_derived * 100) and close(banded, weighted_band * 100)
    assert banded < derived                                                                      # (a boss-only stat: the band gives the boss 70 % instead of the derived 90 %)


if __name__ == "__main__":
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        t0 = time.time()
        fn()
        print(f"ok {name} ({time.time() - t0:.1f}s)")
    print("OK: Artifact potentials = time-weighted growth in mixed content (by hand from the two branch runs), bit-identical in single-branch contents, the same price as Equipment compare / the cube rate")
