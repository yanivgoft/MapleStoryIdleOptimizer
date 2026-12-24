#!/usr/bin/env python3
"""The two additive, optional result fields behind the app's DPS display rule (owner, 2026-12-23: the app shows the boss DPS and the normal-monster DPS SEPARATELY, never
their dollar blend ``total_dps``):

* ``result["weights"] = {"boss", "normal"}``: the time weights of the two branches, i.e. which DPS figures count in this fight (both strictly between 0 and 1 = Breakthrough /
  Hero Dungeon; (1, 0) a boss fight or a PvP duel; (0, 1) a fight against normal monsters only).
* ``result["timeline"]["plan_vs_plain"] = {"boss_pct", "normal_pct"}``: what following the shown cast plan buys over casting everything on cooldown, the relative change of the
  boss-only and normal-only DPS over the plain rotation (``timeline_hold=()``), from ONE extra memoised model evaluation that only the plain ``compute`` pays
  (engine/common/plain_reference.py).

    python3 tests/golden/test_dps_display_fields.py
"""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.common import content as content_mod  # noqa: E402
from engine.common import plain_reference  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

CLASSES = ("fp_mage", "hero", "dawn_warrior")
BLENDED = ("Breakthrough", "Hero Dungeon")
BOSS = ("Chapter Boss", "Weapon Dungeon", "Enhancement Dungeon", "World Boss", "PvP")
PACK = ("EXP Dungeon", "Equipment Dungeon", "Chapter Hunt")
EMPHASIS = {"More Normal": 0.7, "A Little More Normal": 0.6, "Equal": 0.5, "A Little More Boss": 0.4, "More Boss": 0.3}


def module(cid):
    return importlib.import_module(f"engine.classes.{cid}")


def timed(m, content, **over):
    """A timed fight with a companion (the placement search has something to place)."""
    return make_inputs(m, content, "late", True, level=140, timeline_mode="Timeline", total_mp=100000, **over)


# ---------------------------------------------------------------- weights
def test_every_content_type_is_one_of_the_three_kinds():
    assert set(BLENDED + BOSS + PACK) == set(content_mod.CONTENT_TYPES)
    for cid in CLASSES:
        m = module(cid)
        for ct in content_mod.CONTENT_TYPES:
            r = m.compute(make_inputs(m, ct, "late", True, level=140))
            w = r["weights"]
            assert set(w) == {"boss", "normal"}, (cid, ct)
            assert abs(w["boss"] + w["normal"] - 1) < 1e-12 and w["normal"] == r["derived"]["normal_weight"], (cid, ct, w)
            if ct in BLENDED:
                assert 0 < w["normal"] < 1, (cid, ct, w)
            else:
                assert (w["boss"], w["normal"]) == ((0.0, 1.0) if ct in PACK else (1.0, 0.0)), (cid, ct, w)
            # the dollar blend is exactly the weights applied to the two branches: what the app no longer shows
            blend = w["boss"] * r["boss_dps"] + w["normal"] * r["normal_dps"]
            assert abs(blend - r["total_dps"]) <= 1e-9 * max(1.0, abs(r["total_dps"])), (cid, ct, blend, r["total_dps"])
            if ct == "PvP":
                assert r["derived"]["monster_type"] == "pvp"                      # (a duel: the opponent, the web labels it "PvP DPS")


def test_the_emphasis_choice_sets_the_blended_weights():
    """Hero Dungeon keeps the dropdown; Breakthrough derives its weights from the goal progress (engine/common/goals.py, owner 2026-12-23) and ignores it."""
    for cid in CLASSES:
        m = module(cid)
        for ct in BLENDED:
            seen = set()
            for choice, normal in EMPHASIS.items():
                r = m.compute(make_inputs(m, ct, "late", True, level=140, boss_normal_weight_choice=choice))
                if ct == "Hero Dungeon":
                    assert r["weights"] == {"boss": 1 - normal, "normal": normal}, (cid, ct, choice, r["weights"])
                else:
                    seen.add(r["weights"]["normal"])
                    assert 0 < r["weights"]["normal"] < 1 and r["weights"]["boss"] == 1 - r["weights"]["normal"] and "goals" in r, (cid, ct, choice, r["weights"])
            if ct != "Hero Dungeon":
                assert len(seen) == 1, (cid, ct, seen)                           # the emphasis changes nothing in Breakthrough


def test_a_chapter_boss_finale_is_a_boss_fight():
    m = module("hero")
    chapter, stage = next(iter(content_mod.KILL_BOSS_STAGE.items()))
    r = m.compute(make_inputs(m, "Breakthrough", "late", True, level=140, chapter_stage=f"{chapter}-{stage}"))
    assert r["weights"] == {"boss": 1.0, "normal": 0.0}, r["weights"]


# ---------------------------------------------------------------- plan vs plain
def test_the_two_ratios_by_hand():
    # a plan with twice the boss DPS and +50 % normal DPS of the plain rotation
    assert plain_reference.plan_vs_plain((2.0, 6.0), (1.0, 4.0)) == {"boss_pct": 100.0, "normal_pct": 50.0}
    # a plan that trades the normal phase for the boss phase: a negative side is told as it is
    got = plain_reference.plan_vs_plain((1.1, 0.9), (1.0, 1.0))
    assert abs(got["boss_pct"] - 10) < 1e-9 and abs(got["normal_pct"] + 10) < 1e-9
    # the plain rotation itself, or one side without DPS
    assert plain_reference.plan_vs_plain((3.0, 4.0), (3.0, 4.0)) is None
    assert plain_reference.plan_vs_plain((2.0, 4.0), (1.0, 0.0)) == {"boss_pct": 100.0, "normal_pct": None}
    assert plain_reference.plan_vs_plain((0.0, 0.0), (0.0, 0.0)) is None


def test_the_plan_over_the_plain_rotation_equals_the_two_branch_ratios():
    """Hand check on real runs: ``plan_vs_plain`` of the shown plan = (boss, normal) of the plan over (boss, normal) of the same character computed with ``timeline_hold=()``."""
    seen = 0
    for cid in CLASSES:
        m = module(cid)
        for ct in ("Breakthrough", "World Boss", "EXP Dungeon"):
            inputs = timed(m, ct)
            shown = m.compute(inputs)
            plan = shown["timeline"].get("plan_vs_plain")
            plain = m.compute(dict(inputs, timeline_hold=()))                       # the plain rotation through the ordinary path (nothing held)
            assert "plan_vs_plain" not in plain["timeline"] and not plain["timeline"].get("placement"), (cid, ct)
            if plan is None:
                assert shown["boss_dps"] == plain["boss_dps"] and shown["normal_dps"] == plain["normal_dps"], (cid, ct)      # nothing held: the same rotation
                continue
            seen += 1
            assert abs(plan["boss_pct"] - (shown["boss_dps"] / plain["boss_dps"] - 1) * 100) < 1e-9, (cid, ct, plan)
            assert abs(plan["normal_pct"] - (shown["normal_dps"] / plain["normal_dps"] - 1) * 100) < 1e-9, (cid, ct, plan)
            assert plan["boss_pct"] != 0 or plan["normal_pct"] != 0
    assert seen >= 4, seen                                                          # (the placement holds casts in most of these fights: the check is not vacuous)


def test_the_plan_can_trade_one_branch_for_the_other():
    """The reason the app tells both numbers: in a blended fight the plan may lose some DPS on one side for more on the other (the placement scores the TIME-WEIGHTED growth,
    which never falls below the plain rotation), so one "Total" change would hide it."""
    trades = 0
    for cid, ct in (("hero", "Breakthrough"), ("fp_mage", "Breakthrough"), ("hero", "Hero Dungeon"), ("fp_mage", "World Boss")):
        m = module(cid)
        r = m.compute(timed(m, ct))
        plan = r["timeline"].get("plan_vs_plain")
        if plan is None:
            continue                                  # (the replay's clear rule can pick the plain rotation: FP Mage Breakthrough 28-9 under the survivors-first rules of 2026-12-24 holds nothing)
        w = r["weights"]
        weighted = w["boss"] * plan["boss_pct"] + w["normal"] * plan["normal_pct"]
        assert weighted > -1e-6, (cid, ct, plan, w)
        trades += plan["boss_pct"] * plan["normal_pct"] < 0
    assert trades >= 1, "no blended case where the plan trades one branch for the other: pick another case"


def test_cdr_rows_carry_the_time_weighted_growth():
    """The Cooldown Decrease table's ``pct_gain`` / ``step_gain`` are the workbook's dollar blend (parity with the Excel golden); the app shows ``pct_gain_weighted`` /
    ``step_gain_weighted_pct``: the same two numbers as the growth of the boss and the normal-monster DPS, blended by the time weights."""
    from engine import sensitivity
    m = module("hero")
    for ct in ("Breakthrough", "World Boss"):
        inputs = make_inputs(m, ct, "late", False, level=140, timeline_mode="Average", total_mp=0)
        out = sensitivity.run(m, inputs, which=["cdr"])["cdr"]
        base = m.compute(inputs)
        w = base["weights"]["normal"]
        rows = out["rows"]
        previous = None
        for r in rows:
            at = m.compute(dict(inputs, skill_cooldown_decrease=r["cdr"]))
            growth = (1 - w) * at["boss_dps"] / base["boss_dps"] + w * (at["normal_dps"] / base["normal_dps"] if base["normal_dps"] else 1.0)
            assert abs(r["pct_gain_weighted"] - (growth - 1) * 100) < 1e-6, (ct, r["cdr"], r["pct_gain_weighted"], growth)
            step = 0.0 if previous is None else (growth - previous) * 100
            assert abs(r["step_gain_weighted_pct"] - step) < 1e-6, (ct, r["cdr"])
            previous = growth
            if w == 0:                                                          # one branch: the dollar blend IS the growth
                assert abs(r["pct_gain_weighted"] - r["pct_gain"]) < 1e-6, (ct, r["cdr"])
        if w > 0:
            assert any(abs(r["pct_gain_weighted"] - r["pct_gain"]) > 1e-3 for r in rows), "blended fight: the two readings differ"


def test_the_cubes_cdr_table_is_the_time_weighted_growth_and_workbook_tables_are_untouched():
    """``cubes.cdr_total_dps`` interpolates the milestone table; built from a Sensitivity run it is baseline x the time-weighted growth (``pct_gain_weighted``), not the dollar totals.  A table
    handed over as such (``Pricing.from_dict``: the workbook-derived goldens) and a sweep without the weighted field (a workbook-derived Sensitivity result) keep the dollar numbers."""
    from engine import cubes, sensitivity
    m = module("hero")
    inputs = make_inputs(m, "Breakthrough", "late", False, level=140, timeline_mode="Average", total_mp=0)
    sens = sensitivity.run(m, inputs, which=["stats", "cdr"])
    baseline = sens["baseline_total"]
    rows = sens["cdr"]["rows"]
    pricing = cubes.pricing_from_sensitivity(sens, dict(inputs), m, exact_stats=None)
    points = dict(pricing.cdr_points)
    for r in rows:
        assert abs(points[float(r["cdr"])] - baseline * (1 + r["pct_gain_weighted"] / 100)) <= 1e-9 * baseline, r["cdr"]
    assert any(abs(points[float(r["cdr"])] - r["total_dps"]) > 1e-4 * baseline for r in rows), "blended fight: the weighted table differs from the dollar totals"
    old = {"cdr": dict(sens["cdr"], rows=[{k: v for k, v in r.items() if k not in ("pct_gain_weighted", "step_gain_weighted_pct")} for r in rows])}
    workbook_style = cubes.pricing_from_sensitivity(dict(sens, cdr=old["cdr"]), dict(inputs), m, exact_stats=None)
    for r in rows:
        assert dict(workbook_style.cdr_points)[float(r["cdr"])] == r["total_dps"], r["cdr"]
    table = [[0.5, 100.0], [1.0, 110.0]]
    assert cubes.Pricing.from_dict(dict(baseline_dps=100.0, dps_per_unit={}, cdr_current=0.5, cdr_table=table)).cdr_points == [(0.5, 100.0), (1.0, 110.0)]


def test_hidden_without_a_plan():
    m = module("hero")
    # Average mode: no timeline at all
    assert "timeline" not in m.compute(make_inputs(m, "Breakthrough", "late", True, level=140, timeline_mode="Average"))
    # continuous content has no timeline either
    assert "timeline" not in m.compute(timed(m, "Chapter Hunt")) or "plan_vs_plain" not in m.compute(timed(m, "Chapter Hunt"))["timeline"]
    # an empty plan
    inputs = timed(m, "World Boss")
    assert "plan_vs_plain" not in m.compute(dict(inputs, timeline_hold=()))["timeline"]
    # a plan that is the plain rotation (the same two totals): nothing to tell
    real = plain_reference.plain_branches
    shown = m.compute(inputs)
    try:
        plain_reference.plain_branches = lambda build, ins: (shown["boss_dps"], shown["normal_dps"])
        assert "plan_vs_plain" not in m.compute(inputs)["timeline"]
    finally:
        plain_reference.plain_branches = real
    assert "plan_vs_plain" in m.compute(inputs)["timeline"]


def test_a_pvp_duel_with_only_a_cast_order_still_compares():
    m = module("fp_mage")
    r = m.compute(timed(m, "PvP"))
    t = r["timeline"]
    if t.get("cast_order") and not t.get("placement"):
        assert "plan_vs_plain" in t


def test_one_plain_evaluation_memoised_and_only_the_plain_compute_pays_it():
    m = module("hero")
    inputs = timed(m, "World Boss")
    plain_reference._CACHE.clear()
    m.compute(inputs)
    size = len(plain_reference._CACHE)
    assert size >= 1                                                                # (the plain rotation of the plan; any other reader of the plain totals shares the memo)
    first = m.compute(inputs)
    assert len(plain_reference._CACHE) == size                                      # the same character: no further evaluation
    assert m.compute(inputs)["timeline"]["plan_vs_plain"] == first["timeline"]["plan_vs_plain"]
    # the model's own result() (what Sensitivity / Cubes / Equipment compare / Artifact potentials read) never carries the field
    assert "plan_vs_plain" not in m.model(inputs).result()["timeline"]
    # ... and no module of those paths even imports it
    root = HERE.parents[1] / "engine"
    for name in ("sensitivity.py", "cubes.py", "equipment.py", "line_pricing.py", "potentials.py"):
        assert "plain_reference" not in (root / name).read_text(), name


def main():
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        fn()
        print("ok:", name)
    print(f"OK: {len(tests)} checks")


if __name__ == "__main__":
    main()
