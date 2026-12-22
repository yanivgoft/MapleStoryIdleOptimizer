#!/usr/bin/env python3
"""ENGINE-ONLY: the numbers a cube row shows (2026-12-22, owner report: "2 equips with 5 % Final Damage show current value 4.76 %").

A worn line has two honest values and the row carries both:
  * ``current_value_pct`` ("worth now", lines mode) = what the worn lines ADD to the same gear without them, in % of that base state's DPS: a 5 % Final Damage line reads 5.0 %, two of
    them 10.25 %;  ``current_value`` (DPS) is unchanged (the base state's DPS x (G - 1)).
  * ``row_loss_pct`` / ``line_loss_pct`` ("loss if removed") = what taking them out removes of TODAY's Total DPS: 4.76 % for that 5 % line (1 - 1/1.05).
The EVs (``milestone_ev_pct``, ``ev_pct_by_cubes``) and the row order stay in % of the CURRENT Total DPS.  The workbook-derived pricing (``Pricing.from_dict``) keeps the old convention.

    python3 tests/golden/test_cubes_base_state_value.py        (also pytest-collectable)
"""
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import cubes  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from test_line_removal_pricing import inputs, lines_model, sheet  # noqa: E402


def close(a, b, tol=1e-9):
    assert math.isclose(a, b, rel_tol=tol, abs_tol=1e-12), (a, b)


def _rows(gear, **kw):
    inp = inputs(fp_mage, "World Boss")
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    out = cubes.recommend(gear, pricing, only={i for i, g in enumerate(gear) if any(v for _s, v in g["lines"])}, model=model, sort=False, max_cubes=60, milestones=[10, 60], **kw)
    return pricing, {(r["slot"], r["potential_type"]): r for r in out}


def test_a_five_percent_final_damage_line_reads_five_percent_and_loses_4_76_of_today():
    gear = sheet(("face", "Bonus Potential", "unique", [("Final Damage %", 5.0)]), ("neck2", "Bonus Potential", "unique", [("Final Damage %", 5.0)]))
    pricing, rows = _rows(gear)
    for slot in ("face", "neck2"):
        r = rows[(slot, "Bonus Potential")]
        close(r["current_value_pct"], 5.0)                                                    # what the line adds to the gear without it
        close(r["row_loss_pct"], 100 * (1 - 1 / 1.05))                                       # what taking it out of today's character loses
        close(r["line_loss_pct"][0], r["row_loss_pct"])
        close(r["current_value"] / pricing.baseline_dps, 1 - 1 / 1.05)                          # (the DPS number is unchanged: the base state's DPS x (G - 1))
        assert r["row_loss_pct"] < r["current_value_pct"]


def test_two_final_damage_lines_of_one_row_read_10_25_percent():
    gear = sheet(("cape", "Potential", "legendary", [("Final Damage %", 5.0), ("Final Damage %", 5.0)]))
    _pricing, rows = _rows(gear)
    r = rows[("cape", "Potential")]
    close(r["current_value_pct"], 100 * (1.05 * 1.05 - 1))
    close(r["row_loss_pct"], 100 * (1 - 1 / (1.05 * 1.05)))


def test_the_evs_and_the_row_order_stay_in_percent_of_the_current_total():
    gear = sheet(("face", "Bonus Potential", "unique", [("Final Damage %", 5.0)]), ("cape", "Potential", "legendary", [("Final Damage %", 8.0), ("Damage %", 12.0)]))
    pricing, model, _ = lines_model(fp_mage, inputs(fp_mage, "World Boss"), gear)
    for r in cubes.recommend(gear, pricing, only={i for i, g in enumerate(gear) if any(v for _s, v in g["lines"])}, model=model, sort=False, max_cubes=60, milestones=[10, 60]):
        for n, ev in r["milestone_ev"].items():
            close(r["milestone_ev_pct"][n], ev / pricing.baseline_dps * 100)
        close(r["current_value"], pricing.baseline_dps * r["row_loss_pct"] / 100)              # the DPS number is the row loss; only the displayed % changed
    sorted_rows = cubes.recommend(gear, pricing, only={i for i, g in enumerate(gear) if any(v for _s, v in g["lines"])}, max_cubes=60, milestones=[10, 60])
    order = [(r["potential_type"], r["smallest_n"] if r["smallest_n"] is not None else float("inf")) for r in sorted_rows]
    assert order == sorted(order, key=lambda t: ({"Potential": 0, "Bonus Potential": 1}[t[0]], t[1]))          # ranked by the cube counts, never by the displayed worth


def test_the_workbook_pricing_keeps_its_convention():
    """``Pricing.from_dict`` (the frozen workbooks' table pricing, cubes_golden.json): ``current_value_pct`` is still % of the Total DPS."""
    pricing = cubes.Pricing(1000.0, {"Damage %": 10.0, "Final Damage %": 50.0})
    gear = sheet(("cape", "Potential", "legendary", [("Damage %", 12.0)]))
    r = cubes.recommend(gear, pricing, only={i for i, g in enumerate(gear) if any(v for _s, v in g["lines"])}, max_cubes=20, milestones=[10], sort=False)[0]
    close(r["current_value_pct"], r["current_value"] / 1000.0 * 100)
    close(r["current_value"], 12.0 * 10.0)


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        t = time.time()
        fn()
        print(f"ok: {fn.__name__} ({time.time() - t:.1f}s)", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
