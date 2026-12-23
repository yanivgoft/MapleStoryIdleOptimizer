#!/usr/bin/env python3
"""Low Total MP must never crash (the basic attack can be completely unfunded in Chapter Hunt), and the Skill Level stat rows with a Total MP entered are averaged over level probes
(a single +1 level jumps with whole casts and the Element Amplification threshold, and could read n/a / negative; owner report 2026-12-17)."""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import engine  # noqa: E402
from engine import sensitivity as S  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def _mod(cid):
    return importlib.import_module(f"engine.classes.{cid}")


def test_very_low_total_mp_never_crashes():
    for cid in engine.published_classes():
        m = _mod(cid)
        for ct in ("Chapter Hunt", "Breakthrough"):
            for mp in (1, 50, 300, 1500):
                r = m.compute(make_inputs(m, ct, "late", False, level=122, skill_lvl_4th=161, skill_lvl_all=63, timeline_mode="Timeline", total_mp=mp))
                assert r["total_dps"] >= 0, (cid, ct, mp)


def test_skill_level_rows_are_never_negative_and_the_smooth_cases_stay_positive():
    """Owner decision 2026-12-23: a level that costs more MP can make an MP-starved rotation cast fewer skills, and that reads as 0 (an MP-starved caster would not take the level) - never a loss.  Every row
    is >= 0 by construction (``units_per_1pct`` None at exactly 0); where MP is not binding (Chapter Hunt, Breakthrough with 19,349 Total MP) the rows stay strictly positive."""
    m = _mod("fp_mage")
    smooth = {("Chapter Hunt", 3000), ("Chapter Hunt", 6000), ("Breakthrough", 19349)}
    for ct, mp in sorted(smooth | {("Breakthrough", 3000), ("Breakthrough", 6000), ("Breakthrough", 12000)}):
        d = make_inputs(m, ct, "late", False, level=122, skill_lvl_4th=161, skill_lvl_all=63, timeline_mode="Timeline", total_mp=mp)
        r = S.run(m, d, which="stats")
        row = {x["key"]: x for x in r["stats"]["rows"]}
        for key in ("skill_lvl_4th", "skill_lvl_all"):
            x = row[key]
            assert x["dps_gain"] >= 0 and x["pct_gain"] >= 100 and x["new_total"] >= r["baseline_total"], (ct, mp, key, x["dps_gain"])
            assert (x["units_per_1pct"] is None) == (x["dps_gain"] == 0), (ct, mp, key)
            if (ct, mp) in smooth:
                assert x["dps_gain"] > 0 and x["units_per_1pct"] > 0, (ct, mp, key, x["dps_gain"])
    # no MP entered: the original single-step row (unchanged)
    d = make_inputs(m, "Breakthrough", "late", False, level=122, skill_lvl_4th=161, skill_lvl_all=63, timeline_mode="Timeline")
    assert {x["key"]: x for x in S.run(m, d, which="stats")["stats"]["rows"]}["skill_lvl_4th"]["dps_gain"] > 0


def _owner_rows(mp):
    import json
    m = _mod("fp_mage")
    fixture = json.loads((HERE / "fp_mage_owner_breakthrough_40_2_inputs.json").read_text())
    entries = {key: (label, kind) for key, label, kind in S.stat_entries(S.sens_specs.get("fp_mage"), True)}
    base = S._Base(dict(fixture, total_mp=mp), class_module=m)
    return base, {key: S.stat_row(base, key, *entries[key]) for key in ("skill_lvl_4th", "skill_lvl_all")}, entries


def test_the_owner_breakthrough_never_reads_negative_and_19349_mp_is_unclamped():
    """The owner's Breakthrough 40-2 (Blaze Wizard Lv4, 'A Little More Boss'): before the clamp the rows read -0.211 % / -0.112 % at 6,000 Total MP; whether the REAL model is negative there depends on the plan the
    search finds (the replay-chosen Breakthrough plans of chapter >= 20 moved it: the all-skills row reads +0.07 %), so the real rows are only required to be >= 0 (exactly 0 reads as 100 %, no units per 1 %); the
    clamp itself is pinned on a forced loss below.  At 19,349 Total MP nothing is clamped: +0.225 % / +0.390 %."""
    for mp in (6000, 19349):
        base, rows, _ = _owner_rows(mp)
        for key, row in rows.items():
            assert row["dps_gain"] >= 0 and row["pct_gain"] >= 100 and (row["units_per_1pct"] is None) == (row["dps_gain"] == 0), (mp, key, row["pct_gain"])
            assert row["new_boss_total"] >= base.boss_only and row["new_normal_total"] >= base.normal_only, (mp, key)
    base, rows, _ = _owner_rows(19349)
    for key, want in zip(("skill_lvl_4th", "skill_lvl_all"), (0.225, 0.390)):
        assert abs(rows[key]["pct_gain"] - 100 - want) < 0.03 and rows[key]["units_per_1pct"] > 0, (key, rows[key]["pct_gain"] - 100)


def test_a_forced_loss_of_a_skill_level_probe_reads_exactly_zero():
    """The clamp of ``_level_average`` on a probe that loses damage (an MP-starved rotation casting fewer skills), independent of the plan the search finds: every probe (+5 / +10 / +20 levels, carried and
    replanned) is forced to -3 % -> the row is the no-change value (gain 0, 100 %, no units per 1 %, the baseline's branch totals); forced +1 % probes are averaged as before (positive, not clamped)."""
    from unittest.mock import patch
    base, _rows, entries = _owner_rows(6000)
    for key in ("skill_lvl_4th", "skill_lvl_all"):
        for factor, expect in ((0.97, "zero"), (1.01, "positive")):
            scaled = lambda *a, **k: (base.total * factor, base.boss_only * factor, base.normal_only * factor)
            with patch.object(base, "block_rel", scaled), patch.object(base, "block", scaled), patch.object(S, "baseline_plan", lambda module, raw: (None, ())):
                row = S.stat_row(base, key, *entries[key])
            if expect == "zero":
                assert row["dps_gain"] == 0 and row["pct_gain"] == 100 and row["units_per_1pct"] is None, (key, row["pct_gain"])
                assert row["new_total"] == base.total and row["new_boss_total"] == base.boss_only and row["new_normal_total"] == base.normal_only, key
                assert row["boss_ratio"] == row["normal_ratio"] == 1.0, key
            else:
                assert row["dps_gain"] > 0 and row["pct_gain"] > 100 and row["units_per_1pct"] > 0, (key, row["pct_gain"])


def test_an_equipment_skill_level_line_is_never_worth_less_than_nothing():
    """Equipment compare prices the lines on the real model: in the owner's Breakthrough 40-2 at 8,000 Total MP a 4th-job level line (+6 / +12) can cost the MP-starved rotation DPS (-0.95 % / -1.37 % of the
    DPS before the owner's decision of 2026-12-23: an MP-starved caster would not take the level).  Whatever the plan the search finds, the priced lines and the side that wears them are never below 0, the floor
    only RAISES a negative price to exactly 0 (compared with the unfloored run, ``LEVEL_KEYS`` emptied) and leaves every non-negative price exactly as it was."""
    import json
    from unittest.mock import patch
    from engine import equipment, line_pricing as LP
    m = _mod("fp_mage")
    fixture = json.loads((HERE / "fp_mage_owner_breakthrough_40_2_inputs.json").read_text())
    stat = "Skill Level Bonus \u2014 4th Job"
    for mp in (8000, 19349):
        args = (m, dict(fixture, total_mp=mp), {"attack": 0, "lines": [(stat, 6)]}, {"attack": 0, "lines": [(stat, 12)]}, equipment.STAT_TO_SWEEP_KEY)
        floored = LP.equipment_exact(*args)
        with patch.object(S, "LEVEL_KEYS", ()):
            raw = LP.equipment_exact(*args)
        for side in ("current", "new"):
            f, r = floored[side], raw[side]
            assert f["rows"][1]["gain"] >= 0 and f["rows"][1]["group"] >= 0 and f["pct"] >= 0, (mp, side)
            for name, a, b in (("gain", f["rows"][1]["gain"], r["rows"][1]["gain"]), ("pct", f["pct"], r["pct"])):
                assert (a == 0) if b < 0 else (a == b), (mp, side, name, a, b)


def test_attack_speed_row_is_a_positive_smoothed_value_in_timed_fights():
    """Owner report 2026-12-17: Attack Speed read 60.7 units per 1 % in Chapter Boss because the baseline had no plan and the +1 probe was cast-alignment noise.  The row is now the
    gain per point averaged over re-planned probes (the better of a fresh plan and the replayed baseline schedule): positive and of the order of the Average model's slope."""
    m = _mod("fp_mage")
    for ct, mp in (("Chapter Boss", 19349), ("Breakthrough", 19349)):
        d = make_inputs(m, ct, "late", True, level=122, timeline_mode="Timeline", total_mp=mp, attack_speed=57.4, skill_lvl_4th=161, skill_lvl_all=63,
                        companion_choice="Blaze Wizard", companion_level=4, chapter_stage="39-16" if ct == "Breakthrough" else "39")
        r = S.run(m, d, which="stats")
        row = {x["key"]: x for x in r["stats"]["rows"]}["attack_speed"]
        per_point = row["dps_gain"] / r["baseline_total"] * 100
        assert 0.01 < per_point < 1.0, (ct, per_point)                   # %% Total DPS per attack speed point
        d["timeline_mode"] = "Average"
        avg = {x["key"]: x for x in S.run(m, d, which="stats")["stats"]["rows"]}["attack_speed"]
        avg_pp = avg["dps_gain"] / S.run(m, d, which="stats")["baseline_total"] * 100
        assert 0.1 < per_point / avg_pp < 5, (ct, per_point, avg_pp)


def main():
    fns = (test_very_low_total_mp_never_crashes, test_skill_level_rows_are_never_negative_and_the_smooth_cases_stay_positive, test_the_owner_breakthrough_never_reads_negative_and_19349_mp_is_unclamped, test_a_forced_loss_of_a_skill_level_probe_reads_exactly_zero,
           test_an_equipment_skill_level_line_is_never_worth_less_than_nothing, test_attack_speed_row_is_a_positive_smoothed_value_in_timed_fights)
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}")
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
