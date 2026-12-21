#!/usr/bin/env python3
"""ENGINE-ONLY: Chalice's 30 s Final Damage window is a buff on the player - Buff Duration Increase lengthens it (user, 2026-12-08).  Peach Tree's and Silver Pendant's windows are DEBUFFS on
the target: Buff Duration Increase does not touch them.

    python3 tests/golden/test_artifact_buff_duration.py        (also pytest-collectable)
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import artifacts as art  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from engine.data import artifacts as AD  # noqa: E402


def rows(ct, bdi):
    inp = dict(fp_mage.defaults(ct), level=150, flat_attack=200000, attack_pct=300, damage=300, buff_duration_increase_pct=bdi, typed_includes_artifacts=False,
               artifacts=[{"key": "chalice", "star": 5}, {"key": "peach_tree", "star": 5}, {"key": "silver_pendant", "star": 5}])
    if ct == "Breakthrough":
        inp["chapter_stage"] = "28-1"  # unmapped, fixed 39 s fallback for the window test
    return fp_mage.model(inp).art_effects.rows


def test_target_debuffs_ignore_buff_duration():
    """Only the action rate (Buff Duration lifts Nimble Feet's uptime) moves them: row / the window function at the model's own action rate is the same with and without Buff Duration."""
    assert math.isclose(art.peach_uptime(1.0), 1 - math.exp(-0.2 * 5), rel_tol=1e-12)
    for ct in ("Chapter Boss", "Breakthrough"):
        ratios = []
        for bdi in (0.0, 50.0):
            inp = dict(fp_mage.defaults(ct), level=150, flat_attack=200000, attack_pct=300, damage=300, buff_duration_increase_pct=bdi, typed_includes_artifacts=False,
                       artifacts=[{"key": "peach_tree", "star": 5}, {"key": "silver_pendant", "star": 5}])
            m = fp_mage.model(inp)
            r = m.art_effects.rows
            ratios.append((r["peach_enemy_dmg_taken"] / art.peach_uptime(m.actions_per_second), r["silver_enemy_dmg_taken"] / art.silver_avg_stacks(m.actions_per_second)))
        assert math.isclose(ratios[0][0], ratios[1][0], rel_tol=1e-9) and math.isclose(ratios[0][1], ratios[1][1], rel_tol=1e-9), ct


def test_chalice_hunt_renewal_uses_the_longer_window():
    star5 = art.sv("chalice_final_damage", 5)
    for bdi in (0.0, 50.0):
        window = 30 * (1 + bdi / 100)
        want = star5 * (1 - (1 - AD.CHALICE_PROC_CHANCE) ** (AD.CHALICE_KILLS_PER_MINUTE * window / 60))
        assert math.isclose(rows("Chapter Hunt", bdi)["chalice_normal"], want, rel_tol=1e-9), bdi


def test_chalice_fixed_fight_window_is_the_end_of_the_fight():
    # Breakthrough (39 s, the boss is present from 20 s = 19 s spawn + 1 s walk-in): a 30 s window covers the last 30 s = the boss phase (19 s) + 11 s of the pack; +50 % = 45 s covers the whole pack phase too
    r0, r1 = rows("Breakthrough", 0.0), rows("Breakthrough", 50.0)
    assert math.isclose(r0["chalice_normal"], 30 * 11 / 20, rel_tol=1e-9) and math.isclose(r1["chalice_normal"], 30.0, rel_tol=1e-9)


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
