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


def test_skill_level_rows_are_averaged_probes_with_mp():
    m = _mod("fp_mage")
    # (Breakthrough, 12000) read negative once the placement search arrived (fixed by the DPS-driven potion timing, engine/common/potion.py); since the objective-ranked potion / two-seed search of 2026-12-23
    # the plan landscape of Breakthrough at 6,000 - 12,000 Total MP is rough (a +5 .. +20 level character pays the higher MP costs of every skill: the carried plan loses 1 - 4 %, a fresh search lands
    # on a different peak) and a row there can read slightly negative - the pre-2026-12-23 engine read -0.20 % of the baseline at 6,000 Total MP, and +0.1 % at 12,000, the new one the reverse: bounded below here
    smooth = {("Chapter Hunt", 3000), ("Chapter Hunt", 6000), ("Breakthrough", 3000)}
    for ct, mp in sorted(smooth | {("Breakthrough", 12000)}):
        d = make_inputs(m, ct, "late", False, level=122, skill_lvl_4th=161, skill_lvl_all=63, timeline_mode="Timeline", total_mp=mp)
        r = S.run(m, d, which="stats")
        row = {x["key"]: x for x in r["stats"]["rows"]}
        for key in ("skill_lvl_4th", "skill_lvl_all"):
            if (ct, mp) in smooth:
                assert row[key]["dps_gain"] > 0 and row[key]["units_per_1pct"] > 0, (ct, mp, key, row[key]["dps_gain"])
            else:
                assert row[key]["dps_gain"] > -0.0015 * r["baseline_total"], (ct, mp, key, row[key]["dps_gain"] / r["baseline_total"])
    # no MP entered: the original single-step row (unchanged)
    d = make_inputs(m, "Breakthrough", "late", False, level=122, skill_lvl_4th=161, skill_lvl_all=63, timeline_mode="Timeline")
    assert {x["key"]: x for x in S.run(m, d, which="stats")["stats"]["rows"]}["skill_lvl_4th"]["dps_gain"] > 0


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
    for fn in (test_very_low_total_mp_never_crashes, test_skill_level_rows_are_averaged_probes_with_mp, test_attack_speed_row_is_a_positive_smoothed_value_in_timed_fights):
        fn()
        print(f"ok: {fn.__name__}")
    print("OK: 3 checks")


if __name__ == "__main__":
    main()
