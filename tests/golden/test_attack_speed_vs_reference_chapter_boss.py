#!/usr/bin/env python3
"""ENGINE-ONLY: the analytic Attack Speed curve against the opt-in search-based reference on the owner's Chapter Boss profile (boss-only content) (2026-12-22; KNOWN_GAPS "Attack Speed: analytic stack of the AS-dependent rows").

    python3 tests/golden/test_attack_speed_vs_reference_chapter_boss.py        (also pytest-collectable; ~30 s: the reference runs six placement searches)
"""
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
PLACEMENT_VARIANT = factor_mode.pin_variant("v0")       # the opt-in search-based REFERENCE of the Attack Speed curve is read on the V0 plans (the production search of 2026-12-22 moves its six searches around: KNOWN_GAPS "Placement pipeline")
from engine import line_pricing as LP, smoothing as SM  # noqa: E402
import attack_speed_reference as REF  # noqa: E402


def test_the_analytic_slope_agrees_with_the_searched_estimate_and_the_timeline_off_model_on_the_owner_chapter_boss_profile():
    """Owner profile, boss-only content (Chapter Boss 39, Attack Speed 57.2): analytic 5.69, searched 6.61, timeline-off 5.73 units."""
    an, ref, off, info = REF.crosscheck(REF.CB_PROFILE)
    assert 0.75 < an / ref < 1.25 and 0.75 < an / off < 1.25, (an, ref, off)
    assert sum(sh for _k, sh in info["branches"]["boss"]["missing"]) < 0.05


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        t = time.time()
        fn()
        print(f"ok: {fn.__name__} ({time.time() - t:.1f}s)", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
