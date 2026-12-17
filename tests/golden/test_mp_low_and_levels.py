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
    for ct, mp in (("Chapter Hunt", 3000), ("Chapter Hunt", 6000), ("Breakthrough", 3000), ("Breakthrough", 12000)):      # (the Breakthrough 12000 case read negative once the placement search arrived: fixed by the DPS-driven potion timing, engine/common/potion.py)
        d = make_inputs(m, ct, "late", False, level=122, skill_lvl_4th=161, skill_lvl_all=63, timeline_mode="Timeline", total_mp=mp)
        r = S.run(m, d, which="stats")
        row = {x["key"]: x for x in r["stats"]["rows"]}
        for key in ("skill_lvl_4th", "skill_lvl_all"):
            assert row[key]["dps_gain"] > 0 and row[key]["units_per_1pct"] > 0, (ct, mp, key, row[key]["dps_gain"])
    # no MP entered: the original single-step row (unchanged)
    d = make_inputs(m, "Breakthrough", "late", False, level=122, skill_lvl_4th=161, skill_lvl_all=63, timeline_mode="Timeline")
    assert {x["key"]: x for x in S.run(m, d, which="stats")["stats"]["rows"]}["skill_lvl_4th"]["dps_gain"] > 0


def main():
    for fn in (test_very_low_total_mp_never_crashes, test_skill_level_rows_are_averaged_probes_with_mp):
        fn()
        print(f"ok: {fn.__name__}")
    print("OK: 2 checks")


if __name__ == "__main__":
    main()
