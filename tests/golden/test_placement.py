#!/usr/bin/env python3
"""ENGINE-ONLY: phase-aware placement of long-cooldown skills (Breakthrough / Hero Dungeon) and the steady-state MP funding of continuous content (owner, 2026-12-16).

    python3 tests/golden/test_placement.py        (also pytest-collectable)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.classes import hero, fp_mage, corsair  # noqa: E402
from engine.common import timeline as T  # noqa: E402
from engine.common.placement import choose_hold, objective, branch_totals  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def breakthrough(module, **over):
    return make_inputs(module, "Breakthrough", "late", False, **{"chapter_stage": "38-9", "timeline_mode": "Timeline", **over})


def test_a_hold_delays_a_cast_to_where_it_is_worth_more_and_never_hurts_the_score():
    base = breakthrough(hero, boss_normal_weight_choice="More Boss")
    entries = choose_hold(hero.model, base)
    held = tuple(e for e in entries if e[0] != "order")                       # (the cast-order entry of the production search is not a hold)
    assert held and all(len(e) in (4, 5) and e[2] > 0 for e in held)           # (skill id, cast number, earliest start ms, reason[, "pin": a cast the closing pinned sweep keeps where it is])
    free = hero.model(dict(base, timeline_hold=()))
    forced = hero.model(dict(base, timeline_hold=(12020,)))                    # a forced hold: the first Flash Slash waits for the boss
    boss = round(1000 * forced.content.boss_appear)
    assert boss == 20000
    assert min(c.start for c in forced.content.timeline.casts if c.skill == 12020) >= boss
    assert min(c.start for c in free.content.timeline.casts if c.skill == 12020) < boss
    pinned = hero.model(dict(base, timeline_hold=entries))
    delayed = 0
    for skill, number, floor, *_ in held:
        plain = [c.start for c in free.content.timeline.casts if c.skill == skill][number]
        now = [c.start for c in pinned.content.timeline.casts if c.skill == skill][number]
        assert now >= floor                                                      # a hold only ever delays ...
        delayed += now > plain                                                   # ... (a floor can also keep a cast from moving EARLIER when the others wait: the plan's other holds)
    assert delayed
    assert objective(pinned, branch_totals(free)) > 1 + 1e-4                      # the search keeps a hold only when it raises the plan's objective (time-weighted relative growth of the two branches)
    assert hero.compute(base)["total_dps"] == pinned.total_dps                   # compute() picks the same placement


def test_the_boss_arrival_rule_of_2026_12_16_is_still_reachable():
    """A bare skill id (the old form of ``timeline_hold``) still means 'the first cast waits for the boss'; the new search considers that placement for every skill cast before the boss."""
    base = breakthrough(corsair, boss_normal_weight_choice="A Little More Normal")
    free = corsair.model(dict(base, timeline_hold=()))
    legacy = corsair.model(dict(base, timeline_hold=(124020,)))
    boss = round(1000 * legacy.content.boss_appear)
    assert min(c.start for c in legacy.content.timeline.casts if c.skill == 124020) >= boss
    ref = branch_totals(free)
    assert min(c.start for c in free.content.timeline.casts if c.skill == 124020) < boss and objective(legacy, ref) > 1
    assert objective(corsair.model(dict(base, timeline_hold=choose_hold(corsair.model, base))), ref) >= objective(legacy, ref) * (1 - 1e-9)


def test_average_mode_and_chapter_hunt_hold_nothing_and_pvp_never_waits():
    assert choose_hold(hero.model, breakthrough(hero, timeline_mode="Average")) == ()
    assert choose_hold(hero.model, make_inputs(hero, "Chapter Hunt", "late", False, timeline_mode="Timeline")) == ()
    duel = choose_hold(fp_mage.model, make_inputs(fp_mage, "PvP", "late", False, timeline_mode="Timeline"))
    assert all(e[0] == T.ORDER for e in duel)                                 # PvP never waits: nothing but a cast-order entry (KNOWN_GAPS "Value-window placement")


def test_sensitivity_blocks_reuse_the_placement_of_the_base():
    from engine import sensitivity
    base = sensitivity._Base(breakthrough(hero, boss_normal_weight_choice="More Boss"), class_module=hero)
    held = choose_hold(hero.model, breakthrough(hero, boss_normal_weight_choice="More Boss"))
    assert held and base.inputs["timeline_hold"] == held
    assert base.model.raw_inputs["timeline_hold"] == held


def test_continuous_content_pays_for_its_casts_in_steady_state():
    free = hero.compute(make_inputs(hero, "Chapter Hunt", "late", False, attack_speed=60))["total_dps"]
    poor = hero.compute(make_inputs(hero, "Chapter Hunt", "late", False, attack_speed=60, total_mp=1500, mp_regen=30))["total_dps"]
    rich = hero.compute(make_inputs(hero, "Chapter Hunt", "late", False, attack_speed=60, total_mp=50000, mp_regen=30))["total_dps"]
    assert poor < free and rich == free                                       # a small pool funds fewer casts; a large one changes nothing
    data = T.steady_mp("hero", dict(level=200, total_mp=1500, mp_regen=30, attack_speed=60))
    assert 0 < min(data["funded"].values()) < 1 and data["amped"] == 1.0      # (no Element Amplification for a warrior)
    mage = T.steady_mp("fp_mage", dict(level=200, total_mp=1500, mp_regen=30, attack_speed=60))
    assert 0 <= mage["amped"] <= 1 and mage["amp_fd"] > 0
    assert T.steady_mp("hero", dict(level=200)) is None                       # no Total MP: no limit


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
