#!/usr/bin/env python3
"""The WARM START prototype (engine/common/warm.py + ``placement._warm``, 2026-12-24) - default OFF, an owner decision after the matrix of ``tests/perf/warm_matrix.py``.

Pinned here (fp_mage, Weapon Dungeon with the cast timeline, a short search):

* OFF is the default and leaves everything alone: no plan is remembered, ``choose_hold`` is the plain search;
* the NEIGHBOUR rule: the same structure (content, stage, companion, artifacts, level, Total MP ...) with every number within ``warm.MAX_CHANGE`` of the remembered one; a changed level / Total MP / content is
  another character, a far numeric change is none; the table is bounded;
* ON: the changed character starts from the remembered plan (``placement.STATS["warm"]``), the plan it returns is never below the plan it started from by the placement objective, and the
  repair spends at most ``WARM_REPAIR_BUILDS + WARM_ANCHOR_BUILDS`` + a few full-model builds;
* the TIMING rule: a change that moves the cast schedule (attack speed) is not warm-started: the full search runs and gives exactly the plain search's plan;
* the FIT rule: a remembered plan that no longer reaches ``warm.FIT`` of its old gain over the plain rotation is dropped and the full search runs (``STATS["warm_fallback"]``), giving exactly the plan the
  plain search gives.

    python3 tests/golden/test_warm_start.py
(also pytest-collectable)
"""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import snapshot_common as SC  # noqa: E402
from engine.common import goals, placement, potion, warm  # noqa: E402

MODULE = importlib.import_module("engine.classes.fp_mage")


def character(**over):
    d = SC.make_inputs(MODULE, "Weapon Dungeon", "late", True, **over)
    d["timeline_mode"] = "Timeline"
    d["total_mp"] = 12000
    return d


def reset():
    warm.ENABLED = False
    warm.clear()
    placement._CACHE.clear()
    potion._CACHE.clear()
    goals._CACHE.clear()
    placement.STATS.update(builds=0, chips=0, summons=0, pinned=0, warm=0, warm_fallback=0)


def objective_of(inputs, plan, reference_plan=()):
    """The placement objective of ``plan`` at ``inputs`` against the plain rotation of the same inputs."""
    build = MODULE.model
    seed = potion.choose_potion(build, inputs)
    plain = build(dict(inputs, timeline_hold=(), timeline_potion=seed, _probe=True))
    ref = placement.branch_totals(plain)
    chosen = potion.choose_after_hold(build, dict(inputs, timeline_hold=plan))
    return placement.objective(build(dict(inputs, timeline_hold=plan, timeline_potion=chosen, _probe=True)), ref)


def test_off_by_default_and_remembers_nothing():
    reset()
    assert warm.ENABLED is False
    placement.choose_hold(MODULE.model, character())
    assert warm._PLANS == {} and warm.STATS["remembered"] == 0
    assert placement.STATS["warm"] == placement.STATS["warm_fallback"] == 0


def test_neighbour_rule_and_bounds():
    reset()
    warm.ENABLED = True
    base = character()
    warm.remember(MODULE.model, base, (("x", 0, 5000, "t"),), 40, 1.1)
    near = dict(base, boss_damage=base["boss_damage"] * 1.2)
    assert warm.lookup(MODULE.model, near)["plan"] == (("x", 0, 5000, "t"),)
    assert warm.lookup(MODULE.model, dict(base, boss_damage=base["boss_damage"] * 3)) is None            # far in a number
    assert warm.lookup(MODULE.model, dict(base, level=base["level"] + 1)) is None                          # another level = another character
    assert warm.lookup(MODULE.model, dict(base, total_mp=base["total_mp"] + 1)) is None
    assert warm.lookup(MODULE.model, dict(base, companion_level=3)) is None
    assert warm.lookup(MODULE.model, dict(base, artifacts=[SC.slot("book_of_ancient")])) is None
    keep = warm.MAX_PLANS
    try:
        warm.MAX_PLANS = 2
        for k in range(5):
            warm.remember(MODULE.model, dict(base, level=100 + k), (("x", 0, 5000, "t"),), 40, 1.1)
        assert len(warm._PLANS) == 2
    finally:
        warm.MAX_PLANS = keep
        reset()


def test_warm_plan_is_never_below_the_plan_it_starts_from():
    reset()
    warm.ENABLED = True
    a = character()
    hold_a = placement.choose_hold(MODULE.model, dict(a))
    assert hold_a and warm.STATS["remembered"] == 1
    b = character(boss_damage=a["boss_damage"] * 1.1, final_damage=a["final_damage"] + 5)
    placement.STATS["builds"] = 0
    hold_b = placement.choose_hold(MODULE.model, dict(b))
    assert placement.STATS["warm"] == 1 and placement.STATS["warm_fallback"] == 0
    assert placement.STATS["builds"] <= 3 + placement.WARM_REPAIR_BUILDS + placement.WARM_ANCHOR_BUILDS + 4, placement.STATS
    warm.ENABLED = False
    assert objective_of(b, hold_b) >= objective_of(b, hold_a) * (1 - 1e-12)


def test_the_fit_rule_falls_back_to_exactly_the_plain_search():
    reset()
    warm.ENABLED = True
    a = character()
    placement.choose_hold(MODULE.model, dict(a))
    b = character(boss_damage=a["boss_damage"] * 1.1)
    keep = warm.FIT
    try:
        warm.FIT = 50.0                                                    # no plan keeps 50 times its gain: the neighbour is rejected
        got = placement.choose_hold(MODULE.model, dict(b))
    finally:
        warm.FIT = keep
    assert placement.STATS["warm_fallback"] == 1 and placement.STATS["warm"] == 0
    warm.ENABLED = False
    placement._CACHE.clear()
    potion._CACHE.clear()
    assert got == placement.choose_hold(MODULE.model, dict(b))


def test_a_change_that_moves_the_timing_runs_the_full_search():
    reset()
    warm.ENABLED = True
    a = character()
    placement.choose_hold(MODULE.model, dict(a))
    entry = next(iter(warm._PLANS.values()))
    assert entry["schedule"] and entry["schedule"][0][0] is not None
    b = character(attack_speed=a["attack_speed"] * 1.2)                    # a faster caster casts at other moments: the old floors are another plan
    got = placement.choose_hold(MODULE.model, dict(b))
    assert placement.STATS["warm"] == 0 and placement.STATS["warm_fallback"] == 1, placement.STATS
    warm.ENABLED = False
    placement._CACHE.clear()
    potion._CACHE.clear()
    assert got == placement.choose_hold(MODULE.model, dict(b))


if __name__ == "__main__":
    import time
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_")):
        t = time.time()
        fn()
        print(f"{name}: ok ({time.time() - t:.0f}s)")
    print("ALL OK")
