#!/usr/bin/env python3
"""ENGINE-ONLY: value-window placement (engine/common/placement.py, owner request 2026-12-17): a cast is delayed to where each impact is worth the most (stun / knockdown windows,
the boss on the field, stacks and buffs that are up by then), accepted only when the model's own Total DPS rises.

    python3 tests/golden/test_placement_windows.py        (also pytest-collectable)
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.classes import bishop, bowmaster, corsair, fp_mage, hero, ice_lightning_mage, night_lord, paladin, shadower  # noqa: E402
from engine.common import placement, timeline as T  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

METEOR = 54030


def case(module, content, comp=True, **over):
    over = {"timeline_mode": "Timeline", **({"chapter_stage": "39-1"} if content == "Breakthrough" else {}), **over}
    return make_inputs(module, content, "late", comp, **over)


# (label, module, inputs): a spread of classes and contents, with and without a companion, with an MP limit
SAMPLES = [
    ("fp_mage Breakthrough + Blaze (the owner's case)", fp_mage, case(fp_mage, "Breakthrough")),
    ("fp_mage World Boss + Blaze", fp_mage, case(fp_mage, "World Boss")),
    ("paladin Breakthrough + Blaze", paladin, case(paladin, "Breakthrough")),
    ("corsair Enhancement Dungeon + Blaze", corsair, case(corsair, "Enhancement Dungeon")),
    ("bowmaster World Boss", bowmaster, case(bowmaster, "World Boss", False)),
    ("ice_lightning_mage EXP Dungeon", ice_lightning_mage, case(ice_lightning_mage, "EXP Dungeon", False)),
    ("hero Hero Dungeon", hero, case(hero, "Hero Dungeon", False)),
    ("shadower Breakthrough", shadower, case(shadower, "Breakthrough", False)),
    ("hero World Boss with an MP limit", hero, case(hero, "World Boss", False, total_mp=6000, mp_regen=30)),
    ("fp_mage Enhancement Dungeon with an MP limit", fp_mage, case(fp_mage, "Enhancement Dungeon", True, total_mp=20000, mp_regen=60)),
]


def impact(model, skill, number):
    cast = [c for c in model.content.timeline.casts if c.skill == skill and c.start < model.event_info["end_ms"]][number]
    return cast.events[0] if cast.events else cast.start


def check_legal(model, plain, entries):
    """A placement never breaks the rotation's own rules: cooldown, animation lock, MP, floors, buffs first."""
    t, p = model.content.timeline, plain.content.timeline
    by_group = {}
    for c in t.casts:
        by_group.setdefault(next(a.get("group", a["id"]) for a in t.actions if a["id"] == c.skill), []).append(c)
    cds = {a.get("group", a["id"]): a["cd"] for a in t.actions}
    for group, casts in by_group.items():
        for before, after in zip(casts, casts[1:]):
            assert after.start - before.start >= cds[group], (group, before.start, after.start, cds[group])          # cooldown
    ordered = sorted(t.casts, key=lambda c: c.start)
    for before, after in zip(ordered, ordered[1:]):
        assert after.start >= before.release, (before, after)                                                         # one animation at a time
    if t.capacity:
        assert all(mp >= 0 for _, mp in t.balances), "MP went negative"
    for skill, number, floor, *_ in entries:
        starts = [c.start for c in t.casts if c.skill == skill]
        assert number >= len(starts) or starts[number] >= floor, (skill, number, floor, starts)                       # the floor
    buffs = {a["id"] for a in t.actions if T.EFFECTS.get(a["id"], {}).keys() - {"Weakness"}}
    first = lambda tl: {s: min(c.start for c in tl.casts if c.skill == s) for s in buffs if any(c.skill == s for c in tl.casts)}
    assert first(t) == first(p), "buffs are always cast first, at the start: a placement never moves them"
    assert plain.total_dps <= model.total_dps * (1 + 1e-12)                                                           # never below the plain rotation


def test_every_sample_is_legal_and_never_below_the_plain_rotation():
    for label, module, inp in SAMPLES:
        held = placement.choose_hold(module.model, inp)
        plain = module.model(dict(inp, timeline_hold=()))
        model = module.model(dict(inp, timeline_hold=held))
        check_legal(model, plain, held)
        assert module.compute(inp)["total_dps"] == model.total_dps, label                      # compute() uses exactly this placement
    assert any(placement.choose_hold(m.model, i) for _, m, i in SAMPLES)                        # (the sample set exercises the search)


def test_the_owner_case_meteor_after_the_maelstrom_is_evaluated_not_assumed():
    """FP Mage + Blaze Wizard, Chapter Breakthrough 39-1.  Meteor Shower (32 s cooldown) is cast at 3.5 s in the pack and again at 36.4 s inside the player's own Poison Breath stun.  The owner's
    idea - cast it after the Maelstrom stun (23.3 s) - is a legal placement; the search must never end below what that placement scores (here the model scores it LOWER: the pack hits are
    worth more than the stun's Status Effect Damage, and the second Meteor falls out of the fight)."""
    label, module, inp = SAMPLES[0]
    plain = module.model(dict(inp, timeline_hold=()))
    maelstrom = next(s for s in plain.event_info["stun_events"] if s[0] == "Companion")
    meteors = [c for c in plain.content.timeline.casts if c.skill == METEOR]
    assert meteors[0].start < 5000 and maelstrom[1] > plain.content.boss_appear * 1000
    lead = meteors[0].events[0] - meteors[0].start
    proposal = module.model(dict(inp, timeline_hold=((METEOR, 0, maelstrom[1] - lead),)))
    assert impact(proposal, METEOR, 0) >= maelstrom[1]                                           # the impacts land inside the stun
    held = placement.choose_hold(module.model, inp)
    searched = module.model(dict(inp, timeline_hold=held))
    assert searched.total_dps >= plain.total_dps and searched.total_dps >= proposal.total_dps


def test_a_stun_window_can_be_the_reason_for_a_delay():
    found = []
    for module in (paladin, night_lord, shadower, bishop):
        inp = case(module, "Breakthrough")
        held = placement.choose_hold(module.model, inp)
        model = module.model(dict(inp, timeline_hold=held))
        stuns = model.event_info["stun_events"]
        for note in model.event_info.get("placement", ()):
            if "stun" in note["reason"] and any(s <= note["impact_ms"] < s + length for _, s, length, _ in stuns):
                found.append((module.CLASS_ID, note["note"]))
    assert found, "no class placed a cast into a stun window"


def test_a_knockdown_window_attracts_the_burst_skills():
    label, module, inp = SAMPLES[3]                                                                  # Enhancement Dungeon: the boss is down 21-25 s, damage x2.x
    held = placement.choose_hold(module.model, inp)
    model = module.model(dict(inp, timeline_hold=held))
    plain = module.model(dict(inp, timeline_hold=()))
    lo, hi = model.event_info["down_windows"][0]
    inside = [n for n in model.event_info["placement"] if 1000 * lo <= n["impact_ms"] < 1000 * hi]
    assert inside and all("knockdown window" in n["reason"] for n in inside)
    assert model.total_dps > plain.total_dps * 1.05


def test_the_placement_notes_name_the_skill_the_time_and_the_reason_without_a_dps_figure():
    label, module, inp = SAMPLES[1]
    result = module.compute(inp)
    notes = result["timeline"]["placement"]
    assert notes and all(set(n) >= {"skill", "name", "cast", "natural_ms", "start_ms", "impact_ms", "reason", "note"} for n in notes)
    for n in notes:
        assert n["start_ms"] > n["natural_ms"] and n["note"].startswith(f"{n['name']} (cast {n['cast']}) is held until ")
        assert "DPS" not in n["note"] and "%" not in n["note"]
    json.dumps(result)                                                                               # (plain data: the API serialises it)
    assert "placement" not in module.compute(dict(inp, timeline_hold=()))["timeline"]


def test_the_search_is_bounded_and_reuses_the_plan():
    builds = []
    for label, module, inp in SAMPLES[:3]:
        builds.clear()
        started = time.time()
        placement._choose(lambda i, module=module: (builds.append(1), module.model(i))[1], inp)
        assert len(builds) <= placement.MAX_BUILDS + 1, (label, len(builds))                         # the base build + at most MAX_BUILDS candidates
        assert time.time() - started < 30, label                                                    # (a gross-regression guard, not a benchmark)
    # memoised per (class, inputs): the second choose_hold of the same inputs runs no search
    from unittest.mock import patch
    inp = SAMPLES[2][2]
    first = placement.choose_hold(paladin.model, inp)
    with patch.object(placement, "_choose", side_effect=AssertionError("searched again")):
        assert placement.choose_hold(paladin.model, inp) == first


def test_the_search_is_deterministic():
    inp = SAMPLES[1][2]
    first = placement.choose_hold(fp_mage.model, inp)
    placement._CACHE.clear()
    assert placement.choose_hold(fp_mage.model, inp) == first
    code = ("import sys, json; sys.path.insert(0, %r); sys.path.insert(0, %r); from test_placement_windows import *; "
            "print(json.dumps(placement.choose_hold(fp_mage.model, SAMPLES[1][2])))") % (str(HERE.parents[1]), str(HERE))
    for seed in ("1", "12345"):
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=seed), check=True).stdout
        assert [tuple(e) for e in json.loads(out.strip().splitlines()[-1])] == list(first), seed


def test_sensitivity_and_cube_pricing_use_the_same_plan():
    from engine import cubes, sensitivity
    label, module, inp = SAMPLES[1]
    held = placement.choose_hold(module.model, inp)
    assert held
    base = sensitivity._Base(inp, class_module=module)
    assert base.inputs["timeline_hold"] == held and base.total == module.compute(inp)["total_dps"]
    sens = sensitivity.run(module, inp, which=["stats", "cdr"])
    assert sens["baseline_total"] == base.total
    pricing = cubes.pricing_from_sensitivity(sens, inp, module)
    assert pricing.baseline_dps == base.total


def test_the_old_bare_skill_id_form_still_means_the_first_cast_waits_for_the_boss():
    label, module, inp = SAMPLES[7]
    free = module.model(dict(inp, timeline_hold=()))
    boss = round(1000 * free.content.boss_appear)
    first = {c.skill: c.start for c in reversed(free.content.timeline.casts)}
    skill = next(s for s, at in first.items() if at < boss and any(a["id"] == s and a["attack"] and not a["basic"] for a in free.content.timeline.actions))
    held = module.model(dict(inp, timeline_hold=(skill,)))
    assert min(c.start for c in held.content.timeline.casts if c.skill == skill) >= boss


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
