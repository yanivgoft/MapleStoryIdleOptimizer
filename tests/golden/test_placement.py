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
from engine.classes import hero, fp_mage  # noqa: E402
from engine.common import timeline as T  # noqa: E402
from engine.common.placement import choose_hold  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def breakthrough(module, **over):
    return make_inputs(module, "Breakthrough", "late", False, **{"chapter_stage": "38-9", "timeline_mode": "Timeline", **over})


def test_a_hold_delays_the_first_cast_to_the_boss_and_never_hurts_the_score():
    base = breakthrough(hero, boss_normal_weight_choice="More Boss")
    held = choose_hold(hero.model, base)
    # With the boss at 20 s (19 s spawn + 1 s walk-in, 2026-12-17) no hold of Hero's Flash Slash pays any more (at 19 s it did, +0.1 .. 0.3 %): the search keeps a hold ONLY when it raises Total DPS
    assert held in ((), (12020,))
    free = hero.model(dict(base, timeline_hold=()))
    forced = hero.model(dict(base, timeline_hold=(12020,)))                    # a forced hold: the first Flash Slash waits for the boss
    boss = round(1000 * forced.content.boss_appear)
    assert boss == 20000
    assert min(c.start for c in forced.content.timeline.casts if c.skill == 12020) >= boss
    assert min(c.start for c in free.content.timeline.casts if c.skill == 12020) < boss
    pinned = hero.model(dict(base, timeline_hold=held))
    assert pinned.total_dps >= free.total_dps                                 # the search keeps a hold only when it raises Total DPS
    assert hero.compute(base)["total_dps"] == pinned.total_dps               # compute() picks the same placement


def test_content_without_a_boss_phase_or_timeline_holds_nothing():
    assert choose_hold(hero.model, make_inputs(hero, "World Boss", "late", False, timeline_mode="Timeline")) == ()
    assert choose_hold(hero.model, breakthrough(hero, timeline_mode="Average")) == ()


def test_sensitivity_blocks_reuse_the_placement_of_the_base():
    from engine import sensitivity
    inputs = breakthrough(hero, boss_normal_weight_choice="More Boss")
    base = sensitivity._Base(inputs, class_module=hero)
    held = choose_hold(hero.model, inputs)
    assert base.inputs["timeline_hold"] == held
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
