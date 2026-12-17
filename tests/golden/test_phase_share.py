#!/usr/bin/env python3
"""The shares shown in the app are each phase's own share of its DPS weighted by the phase's time share (``phase_share``), not the dollar share of Total DPS (which the
many-target pack phase dominates: owner report 2026-12-17, Ifrit 1 % in Breakthrough)."""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import engine  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def test_phase_shares_add_up_and_lift_single_target_rows():
    for cid in engine.published_classes():
        m = importlib.import_module(f"engine.classes.{cid}")
        for ct in ("Breakthrough", "World Boss", "Chapter Hunt", "PvP"):
            for comp in (False, True):
                r = m.compute(make_inputs(m, ct, "late", comp, level=122, timeline_mode="Average" if ct == "Chapter Hunt" else "Timeline"))
                parts = [s["phase_share"] for s in r["skills"]] + ([r["companion"]["phase_share"]] if r.get("companion") else [])
                total = sum(parts)
                assert 0.999 < total < 1.001 or (r.get("companion") is None and 0.9 < total < 1.001), (cid, ct, comp, total)
                assert all(0 <= p <= 1 for p in parts), (cid, ct, comp)
    r = importlib.import_module("engine.classes.fp_mage").compute(make_inputs(importlib.import_module("engine.classes.fp_mage"), "Breakthrough", "late", True,
                                                                              level=122, timeline_mode="Timeline", chapter_stage="30-5"))
    ifrit = next(s for s in r["skills"] if s["key"] == "IFRIT")
    assert ifrit["phase_share"] > 2 * ifrit["share"]          # the boss phase counts as much as its time share says, not as its (small) dollars


def main():
    test_phase_shares_add_up_and_lift_single_target_rows()
    print("ok: test_phase_shares_add_up_and_lift_single_target_rows\nOK: 1 checks")


if __name__ == "__main__":
    main()
