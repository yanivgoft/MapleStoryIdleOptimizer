#!/usr/bin/env python3
"""The WARM START (engine/common/warm.py + ``placement._warm``, 2026-12-24) and its PLAN STATE hint (``_plan_hint``, the engine side of the API's signed ``plan_hint``).

Pinned here (fp_mage, Weapon Dungeon with the cast timeline, a short search):

* the in-process store is OFF by default and remembers nothing; without a state in the inputs ``choose_hold`` is the plain search (bit-identical);
* a plan STATE (``engine/plan_hint.py`` ``state_of``) is JSON data (round trip), well formed, and belongs to ONE structure: the neighbour rule (same structure, numbers within ``MAX_CHANGE``) gives the plan back as the
  engine's tuples;
* ``choose_hold`` with a state in the inputs is a PURE function of (inputs, state): the same answer from a cold process memo, whatever the in-process store holds; a state of EXACTLY this character pins its plan
  (no search: this is how the other tabs price the plan the compute displayed); a state whose macro signature the plan no longer has, or whose gain the plan no longer keeps, runs the full search and gives
  exactly the plain search's plan;
* the repaired plan is never below the plan it started from by the placement objective, spends at most ``WARM_REPAIR_BUILDS + WARM_ANCHOR_BUILDS`` + a few builds, and keeps the macro signature
  (the gate: ``warm.LAST["rejected"]`` counts the moves it refused);
* the memo key of ``choose_hold`` contains the state: the same inputs with another state, or none, are separate entries.

    python3 tests/golden/test_warm_start.py
(also pytest-collectable)
"""
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import snapshot_common as SC  # noqa: E402
from engine import plan_hint  # noqa: E402
from engine.common import goals, macro, placement, warm  # noqa: E402

MODULE = importlib.import_module("engine.classes.fp_mage")


FIT_DEFAULT = warm.FIT                                              # (the production value: ``reset`` restores it after a test that moved it)
CHEAP_DEFAULT = warm.CHEAP_CONTENTS                                 # (the production gate: ``reset`` EMPTIES it - the warm machinery is tested on the cheap Weapon Dungeon, which the gate would keep cold - and
                                                                    # ``test_a_cheap_content_never_starts_warm...`` switches it back on)


def character(**over):
    d = SC.make_inputs(MODULE, "Weapon Dungeon", "late", True, **over)
    d["timeline_mode"] = "Timeline"
    d["total_mp"] = 12000
    return d


def reset():
    warm.ENABLED = False
    warm.MACRO_RULE, warm.GATE, warm.FIT = True, True, FIT_DEFAULT
    warm.CHEAP_CONTENTS = ()
    warm.clear()
    placement._CACHE.clear()
    placement._CLIMBS.clear()
    goals._CACHE.clear()
    placement.STATS.update(builds=0, summons=0, pinned=0, warm=0, warm_fallback=0, hint_pinned=0, warm_cheap=0)


def hold_of(inputs):
    return placement.choose_hold(MODULE.model, dict(inputs))


def state_of(inputs):
    return plan_hint.state_of(MODULE, dict(inputs))


def objective_of(inputs, plan):
    """The placement objective of ``plan`` at ``inputs`` against the plain rotation of the same inputs."""
    build = MODULE.model
    plain = build(dict(inputs, timeline_hold=(), _probe=True))
    ref = placement.branch_totals(plain)
    return placement.objective(build(dict(inputs, timeline_hold=plan, _probe=True)), ref)


def test_off_by_default_and_remembers_nothing():
    reset()
    assert warm.ENABLED is False
    hold_of(character())
    assert warm._PLANS == {} and warm.STATS["remembered"] == 0
    assert placement.STATS["warm"] == placement.STATS["warm_fallback"] == placement.STATS["hint_pinned"] == 0


def test_state_is_json_data_of_one_structure_and_the_neighbour_rule_returns_the_plan():
    reset()
    a = character()
    plan = hold_of(a)
    state = state_of(a)
    assert plan and state and warm.well_formed(state)
    assert json.loads(json.dumps(state)) == state
    assert set(state) == {"v", "plan", "gain", "macro", "structure", "numbers"} and state["gain"] > 0 and state["macro"]          # (no potion: the MP potion is the constant rule, 2026-12-24)
    old = dict(state, potion=40)                                                                  # a state issued before the rule carries its searched potion: accepted, ignored
    assert warm.well_formed(old) and warm.neighbour_of(old, dict(a))["plan"] == tuple(plan) and "potion" not in warm.neighbour_of(old, dict(a))
    assert warm.well_formed(dict(state, potion=None)) and not warm.well_formed(dict(state, potion="x"))
    near = warm.neighbour_of(state, dict(a, boss_damage=a["boss_damage"] * 1.2))
    assert near["plan"] == tuple(plan) and not near["exact"] and 0 < near["distance"] < 0.3
    assert warm.neighbour_of(state, dict(a))["exact"] is True
    assert warm.neighbour_of(state, dict(a, boss_damage=a["boss_damage"] * 30)) is None              # a number far away
    assert warm.neighbour_of(state, dict(a, level=a["level"] + 1)) is None                          # another level = another structure
    assert warm.neighbour_of(state, dict(a, companion_choice="Wind Archer")) is None                  # another companion = another structure
    assert warm.neighbour_of(state, dict(a, companion_level=3)) is not None                         # (a level is a number: the macro rule judges what it does to the windows)
    assert warm.neighbour_of(state, dict(a, artifacts=[SC.slot("book_of_ancient")])) is None
    for bad in (None, {}, "x", dict(state, v=9), dict(state, plan="x"), dict(state, gain=0), dict(state, numbers={"a": "b"}), {k: v for k, v in state.items() if k != "macro"}):
        assert warm.neighbour_of(bad, a) is None


def test_a_plan_with_a_cast_order_entry_is_a_well_formed_state():
    """The plan of a content that searched the cast ORDER carries ``("order", ids)``: it is JSON ``["order", [ids]]`` (two items, not four) and must round-trip as a state (Bishop World Boss found it)."""
    from engine.common.timeline import ORDER
    state = dict(v=warm.VERSION, plan=[[61030, 0, 1201, "x"], [ORDER, [64060, 64020]]], potion=40, gain=1.1, macro=[], structure="s", numbers={"boss_damage": 40.0})
    assert warm.well_formed(json.loads(json.dumps(state)))
    assert warm.tuplify_plan(state["plan"]) == ((61030, 0, 1201, "x"), (ORDER, (64060, 64020)))
    for bad in ([[ORDER]], [[ORDER, 3]], [[ORDER, [1], 5]], [[]], [["x", 1]]):
        assert not warm.well_formed(dict(state, plan=bad))


def test_a_stat_at_zero_may_grow_by_a_few_points_and_stay_a_neighbour():
    """``MIN_SCALE``: the distance of 0 -> 10 points of a percent stat (Cooldown Decrease, Summoning Time) is 0.4, not 1.0; 0 -> 40 is far; a big number is judged by its own size."""
    assert warm.distance({"x": 0.0}, {"x": 10.0}) == 10.0 / warm.MIN_SCALE < warm.MAX_CHANGE
    assert warm.distance({"x": 0.0}, {"x": 40.0}) == 1.0 > warm.MAX_CHANGE
    assert abs(warm.distance({"x": 1.0e6}, {"x": 1.1e6}) - 1.0 / 11) < 1e-12
    assert warm.distance({"x": 5.0}, {}) == 5.0 / warm.MIN_SCALE


def test_the_in_process_store_is_bounded():
    reset()
    warm.ENABLED = True
    a = character()
    state = dict(v=warm.VERSION, plan=[["x", 0, 5000, "t"]], potion=40, gain=1.1, macro=[], structure="s", numbers={})
    keep = warm.MAX_PLANS
    try:
        warm.MAX_PLANS = 2
        for k in range(5):
            warm.remember(MODULE.model, dict(a, level=100 + k), state)
        assert len(warm._PLANS) == 2
    finally:
        warm.MAX_PLANS = keep
        reset()


def test_a_state_in_the_inputs_makes_the_plan_a_pure_function_of_inputs_and_state():
    reset()
    a = character()
    plan_a = hold_of(a)
    state = state_of(a)
    b = character(boss_damage=a["boss_damage"] * 1.1)
    plain_b = hold_of(b)                                              # no state: the plain search (and the reference of "unchanged")
    reset()
    first = hold_of(dict(b, _plan_hint=state))
    assert placement.STATS["warm"] == 1 and placement.STATS["hint_pinned"] == 0
    reset()
    warm.ENABLED = True                                               # the in-process store holds another state: the hint still wins, the answer is the same
    warm.remember(MODULE.model, b, dict(state, plan=[["x", 0, 5000, "junk"]]))
    again = hold_of(dict(b, _plan_hint=state))
    assert again == first
    reset()
    assert hold_of(b) == plain_b and placement.STATS["warm"] == 0 == placement.STATS["hint_pinned"]       # without a state the very same plain search, from a cold memo too
    assert plan_a


def test_the_state_of_exactly_this_character_pins_its_plan():
    reset()
    a = character()
    plan = hold_of(a)
    state = state_of(a)
    reset()
    got = hold_of(dict(a, _plan_hint=state))
    assert got == tuple(plan) and placement.STATS["hint_pinned"] == 1 and placement.STATS["builds"] == 0


def test_a_changed_macro_structure_or_gain_runs_the_full_search():
    reset()
    a = character()
    hold_of(a)
    state = state_of(a)
    b = character(boss_damage=a["boss_damage"] * 1.1)
    plain_b = hold_of(b)
    reset()
    broken = dict(state, macro=state["macro"][:-1])                    # a plan with another macro structure than the state says
    got = hold_of(dict(b, _plan_hint=broken))
    assert placement.STATS["warm_fallback"] == 1 and placement.STATS["warm"] == 0 and got == plain_b
    reset()
    warm.FIT = 50.0                                                    # no plan keeps 50 times its gain
    got = hold_of(dict(b, _plan_hint=state))
    assert placement.STATS["warm_fallback"] == 1 and got == plain_b


def test_the_repaired_plan_is_never_below_its_start_spends_a_bounded_number_of_builds_and_keeps_the_macro():
    reset()
    a = character()
    plan_a = hold_of(a)
    state = state_of(a)
    b = character(boss_damage=a["boss_damage"] * 1.1, final_damage=a["final_damage"] + 5)
    reset()
    plan_b = hold_of(dict(b, _plan_hint=state))
    assert placement.STATS["warm"] == 1 and placement.STATS["warm_fallback"] == 0
    assert placement.STATS["builds"] <= 4 + placement.WARM_REPAIR_BUILDS + placement.WARM_ANCHOR_BUILDS, placement.STATS
    assert warm.LAST.get("macro_ok") is True and warm.LAST.get("fit_ratio", 0) >= warm.FIT
    assert objective_of(b, plan_b) >= objective_of(b, plan_a) * (1 - 1e-12)
    model = MODULE.model(dict(b, timeline_hold=plan_b, _probe=True))
    assert macro.same(macro.signature(model), state["macro"])         # the gated repair left the macro structure alone


def test_the_memo_key_contains_the_state():
    reset()
    a = character()
    hold_of(a)
    state = state_of(a)
    b = character(boss_damage=a["boss_damage"] * 1.1)
    reset()
    hold_of(b)
    n = len(placement._CACHE)
    hold_of(dict(b, _plan_hint=state))
    assert len(placement._CACHE) == n + 1                              # same inputs, another plan source: a separate entry


def test_a_cheap_content_never_starts_warm_an_exact_hint_still_pins():
    """Owner decision 2026-12-24 (``warm.CHEAP_CONTENTS``): the four dungeons whose whole search is a few seconds are not warm-started - a hint that is not exactly this character's is DROPPED (the answer and the memo
    entry are the plain search's, bit for bit), the in-process store neither remembers nor serves them, an exact hint still pins its plan.  Every other content keeps the warm start."""
    assert CHEAP_DEFAULT == ("Weapon Dungeon", "EXP Dungeon", "Equipment Dungeon", "Enhancement Dungeon")
    for kept in ("Hero Dungeon", "Chapter Boss", "World Boss", "Breakthrough"):
        assert not warm.cheap({"content_type": kept}), kept
    reset()
    a = character()
    plan_a = hold_of(a)
    state = state_of(a)
    b = character(boss_damage=a["boss_damage"] * 1.1)
    reset()
    warm.CHEAP_CONTENTS = CHEAP_DEFAULT
    assert warm.cheap(b)
    plain_b = hold_of(b)
    searched, entries = placement.STATS["builds"], len(placement._CACHE)
    got = hold_of(dict(b, _plan_hint=state))
    assert got == plain_b and placement.STATS["warm"] == placement.STATS["warm_fallback"] == placement.STATS["hint_pinned"] == 0
    assert placement.STATS["warm_cheap"] == 1
    assert placement.STATS["builds"] == searched and len(placement._CACHE) == entries            # the dropped hint hits the plain memo entry: nothing is searched twice
    reset()
    warm.CHEAP_CONTENTS = CHEAP_DEFAULT
    assert hold_of(dict(a, _plan_hint=state)) == tuple(plan_a) and placement.STATS["hint_pinned"] == 1 and placement.STATS["builds"] == 0       # the EXACT hint pins
    reset()
    warm.CHEAP_CONTENTS = CHEAP_DEFAULT
    warm.ENABLED = True                                                                          # the measurement store: nothing is remembered, nothing is served
    hold_of(a)
    assert warm._PLANS == {} and warm.STATS["remembered"] == 0
    hold_of(b)
    assert placement.STATS["warm"] == placement.STATS["warm_fallback"] == 0
    reset()


if __name__ == "__main__":
    import time
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_")):
        t = time.time()
        fn()
        print(f"{name}: ok ({time.time() - t:.0f}s)")
    print("ALL OK")
