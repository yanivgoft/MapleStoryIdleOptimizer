#!/usr/bin/env python3
"""ENGINE-ONLY: the per-skill scheduler (engine/common/schedule.py, owner idea of 2026-12-17: "each skill should try to optimise for itself, then the basic attacks fill the blanks").

The scheduler is one more start of the placement search: it gives every placeable skill its own value curve, finds each skill's best cooldown-spaced chain of casts, places the chains on ONE action
timeline (the lower-value cast takes its next best free slot), pins every cast at its place with ``timeline_hold`` floors and lets the rotation realise it.  A plan is adopted only when the full
model's weighted objective rises, so the search is never below the climbs alone, and the climbs alone are never below the plain rotation.

    python3 tests/golden/test_schedule.py        (also pytest-collectable)
"""
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
PLACEMENT_VARIANT = factor_mode.pin_variant("v0")       # this script tests the per-skill scheduler as a component of the V0 search (the climbs + the scheduler); the pipeline has its own: test_pipeline.py
from engine.classes import fp_mage  # noqa: E402
from engine.common import placement, schedule, timeline as T  # noqa: E402
from engine.common.potion import choose_potion  # noqa: E402
from engine.common.placement import objective, branch_totals  # noqa: E402
from test_placement_windows import SAMPLES, case, check_legal, owner_setup, BREATH  # noqa: E402

METEOR = 54030

# the owner's saved profile of 2026-12-17 (FP Mage level 122, 18,456 / 19,349 Total MP; typed stats contain the equipped artifacts): only the fields that differ from the class defaults
OWNER_CHAPTER_BOSS = {
    "artifacts": [{"key": "hexagon_necklace", "star": 5}, {"key": "horn_flute", "star": 1}, {"key": "book_of_ancient", "star": 1}, {"key": "ring_of_cycles", "star": 1}, {"key": "old_music_box", "star": 1}],
    "attack_pct": 35416.6, "attack_speed": 57.2, "basic_attack_damage": 38, "basic_attack_target_increase": 6, "boss_damage": 499.4, "buff_duration_increase_pct": 22.8, "chapter_stage": "39",
    "companion_choice": "Wind Archer", "companion_level": 5, "companion_summon_time_increase_pct": 12, "crit_damage": 383.3, "crit_rate": 204.2, "damage": 1053.1, "damage_amp": 108.4, "def_pen": 49.8,
    "defense": 54763, "final_damage": 150.2, "flat_attack": 1406213, "flat_int": 80928, "int_pct": 326.7, "level": 122, "luk": 992, "max_damage": 370.6, "min_damage": 278.1, "mp_pct_equips": 38.4,
    "mp_regen": 5, "normal_damage": 134.4, "skill_damage": 118.4, "skill_lvl_2nd": 28, "skill_lvl_3rd": 47, "skill_lvl_4th": 130, "skill_lvl_all": 67, "total_mp": 18456, "typed_includes_artifacts": True}
OWNER_BREAKTHROUGH = {
    "artifacts": [{"key": "book_of_ancient", "star": 1}, {"key": "hexagon_necklace", "star": 5}, {"key": "sealed_bottle", "star": 1}, {"key": "ring_of_cycles", "star": 1}, {"key": "chalice", "star": 1}],
    "attack_pct": 35416.6, "attack_speed": 68, "basic_attack_damage": 38, "basic_attack_target_increase": 6, "boss_damage": 265.8, "boss_normal_weight_choice": "A Little More Boss",
    "buff_duration_increase_pct": 23.7, "chapter_stage": "39-16", "companion_choice": "Blaze Wizard", "companion_level": 4, "companion_summon_time_increase_pct": 12, "crit_damage": 352.3,
    "crit_rate": 203.9, "damage": 975.5, "damage_amp": 108.4, "def_pen": 54.5, "defense": 54763, "final_damage": 168.3, "flat_attack": 1446815, "flat_int": 81823, "int_pct": 317.5, "level": 122,
    "luk": 992, "max_damage": 332.6, "min_damage": 317.6, "mp_pct_equips": 38.4, "mp_regen": 5, "normal_damage": 295, "skill_damage": 125.8, "skill_lvl_2nd": 52, "skill_lvl_3rd": 63,
    "skill_lvl_4th": 161, "skill_lvl_all": 67, "status_effect_damage": 96.9, "total_mp": 19349, "typed_includes_artifacts": True}


def owner_profile(content, **over):
    base = dict(fp_mage.defaults(content))
    base.update(OWNER_CHAPTER_BOSS if content == "Chapter Boss" else OWNER_BREAKTHROUGH)
    base.update(over)
    return base


def plan_of(inp, scheduler):
    """(the model under the plan the app computes, the plain rotation under the same potion): with the scheduler switched on / off (a fresh search each time)."""
    # (the main search alone: the chip search and the summon pass that follow it in ``choose_hold`` judge their plans with the potion chosen again, so two searches that agree on the main search can end at
    # different potions and differ by ~0.1 % of the objective - the scheduler's own claim is the main search's; since e0331e0 (the integer boss clock) the full ``choose_hold`` of the owner setup differs that way)
    with patch.object(placement, "SCHEDULER", scheduler), patch.object(placement, "CHIP", False), patch.object(placement, "SUMMON_PASS", False):
        placement._CACHE.clear()
        model = fp_mage.model(dict(inp, _probe=True))
    plain = fp_mage.model(dict(inp, timeline_hold=(), timeline_potion=model.raw_inputs.get("timeline_potion")))
    return model, plain


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- the owner's setup
def test_owner_meteor_schedule_with_moving_packs():
    """Equal weights compare relative phase gains. Check the old double-Maelstrom alternative directly."""
    inp = owner_setup()
    climbs, plain = plan_of(inp, False)
    sched, _ = plan_of(inp, True)
    ref = branch_totals(plain)
    # (before the pipeline of 2026-12-22 and the anchoring sweep of 2026-12-23 the scheduler alone was +0.41 % over the climbs here; both now reach the same plan with the scheduler switched off - 1.0944 either way,
    # above the 1.0913 of the scheduler search of main 5e4dc71 - so the scheduler is only required never to be below the climbs)
    assert objective(sched, ref) >= objective(climbs, ref) * (1 - 1e-9)
    assert abs(sched.companion_result["E"] - 5.64) < 1e-9
    assert [e[0] for e in sched.event_info["stun_events"]] == ["Player", "Companion"] * 2
    first = sched.companion_result["pack_stun_events"]
    pack = next(e for e in first if e[0] == "Companion")
    breath = sched.event_info["stun_events"][-2]
    hits = [at for at, _ in sched.probe["rows"]["METEOR_SHOWER_BURST"][1]]
    assert len(hits) == 6 and hits[2] < 1000 * pack[1]
    assert all(breath[1] < at < breath[1] + breath[2] for at in hits[3:])
    holds = tuple(e for e in sched.raw_inputs["timeline_hold"] if e[0] != METEOR)
    delayed = fp_mage.model(dict(inp, _probe=True, timeline_potion=sched.raw_inputs.get("timeline_potion"),
                                 timeline_hold=holds + ((METEOR, 0, 6100), (METEOR, 1, 38500))))
    pair = [at for at, _ in delayed.probe["rows"]["METEOR_SHOWER_BURST"][1]]
    pack = next(e for e in delayed.companion_result["pack_stun_events"] if e[0] == "Companion")
    last = delayed.event_info["stun_events"][-1]
    assert last[0] == "Companion"
    assert len(pair) == 6
    assert all(1000 * pack[1] < at < 1000 * (pack[1] + pack[2]) for at in pair[:3])
    assert all(last[1] < at < last[1] + last[2] for at in pair[3:])
    assert objective(sched, ref) > objective(delayed, ref)
    check_legal(sched, plain, sched.raw_inputs["timeline_hold"])


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- guarantees
def test_the_scheduler_is_never_below_the_climbs_and_every_plan_is_legal():
    """On a spread of classes and contents: objective with the scheduler >= the climbs alone >= the plain rotation; cooldown, animation lock, MP, floors and 'buffs first' hold; the plan is the one
    ``compute`` uses."""
    gained = 0
    for label, module, inp in SAMPLES:
        placement._CACHE.clear()
        with patch.object(placement, "SCHEDULER", False):
            climbs = placement.choose_hold(module.model, inp)
        placement._CACHE.clear()
        held = placement.choose_hold(module.model, inp)
        plain = module.model(dict(inp, timeline_hold=()))
        ref = branch_totals(plain)
        a = objective(module.model(dict(inp, timeline_hold=climbs)), ref)
        model = module.model(dict(inp, timeline_hold=held))
        b = objective(model, ref)
        assert b >= a * (1 - 1e-9) >= 1 - 1e-9, (label, a, b)
        gained += b > a * (1 + 1e-6)
        check_legal(model, plain, held)
    assert gained, "the scheduler improved none of the samples"


def test_every_scheduled_skill_keeps_its_casts_and_none_is_squeezed_into_the_last_half_second():
    """The proposals never drop a cast of a skill they place (its first scored hit before the end of the fight) and never add one whose first scored hit lands in the last half second."""
    for label, module, inp in SAMPLES:
        pot = module.model(inp).raw_inputs.get("timeline_potion")
        base = module.model(dict(inp, timeline_hold=(), timeline_potion=pot, _probe=True))
        search = placement._Search(base, branch_totals(base))
        skills = {s.id: s for s in schedule.scheduled_skills(search)}
        for name, entries, estimate, casts, intended in schedule.proposals(search, ()):
            moved = {int(name.split()[1])} if name.startswith("skill") else set(skills)
            for skill in moved & set(skills):
                s = skills[skill]
                n = sum(1 for c in casts if c.skill == skill and c.start + s.lead < search.end)
                edge = sum(1 for c in casts if c.skill == skill and search.end - schedule.END_MARGIN_MS <= c.start + s.lead < search.end)
                base_edge = sum(1 for c in search.t.casts if c.skill == skill and search.end - schedule.END_MARGIN_MS <= c.start + s.lead < search.end)
                assert n >= s.n_min and edge <= base_edge, (label, name, skill, n, s.n_min, edge, base_edge)


def test_the_chain_programme_respects_cooldown_free_moments_minimum_casts_and_prefers_the_earlier_moment():
    class Flat:
        """A skill whose cast is worth the same everywhere (a plateau): the earliest moment wins; ``owned`` has one profile per cast."""
        cd = 10000
        owned = [None, None, None]

        def value(self, search, j, G):
            return [1.0] * G

        expected = lambda self, search, j, G, w: [1.0] * G
    G = 400                                                                                     # 40 s on the 100 ms grid
    free = [True] * G
    value, cells = schedule.chain(Flat(), None, G, free, 0, 0)
    assert cells == [0, 100, 200, 300]                                                          # 10 s apart, from the start: more casts always add value and the earliest moments win
    assert all(b - a >= 100 for a, b in zip(cells, cells[1:]))
    free[0:30] = [False] * 30                                                                   # the first 3 s are taken by another cast
    value, cells = schedule.chain(Flat(), None, G, free, 0, 0)
    assert cells[0] == 30 and all(b - a >= 100 for a, b in zip(cells, cells[1:]))
    value, cells = schedule.chain(Flat(), None, G, free, 600, 0)                                 # a filler of 0.6 s: casts at least cd + half of it apart
    assert all(b - a >= 103 for a, b in zip(cells, cells[1:]))

    class Rising(Flat):
        owned = [None, None, None]

        def value(self, search, j, G):
            return [0.001 * g for g in range(G)]            # later is worth more, but a cast needs its cooldown behind it

    value, cells = schedule.chain(Rising(), None, G, [True] * G, 0, 0)
    assert cells == [99, 199, 299, 399]                                                          # (the latest moments the cooldown allows, the four casts the profile list allows)


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- determinism / bounds / scope
def test_the_scheduler_is_deterministic_and_bounded():
    inp = owner_setup()
    count = {}
    for scheduler in (False, True):
        builds = []
        started = time.time()
        with patch.object(placement, "SCHEDULER", scheduler):
            plan = placement._choose(lambda i: (builds.append(1), fp_mage.model(i))[1], inp)
        count[scheduler] = len(builds)
        assert len(builds) <= placement.MAX_EVALUATIONS and time.time() - started < 60, (scheduler, len(builds))
        if scheduler:
            first = plan
    assert count[True] - count[False] <= placement.SCHED_BUILDS, count                           # the scheduler adds at most its own evaluations to the climbs
    assert placement._choose(fp_mage.model, inp) == first
    code = ("import sys, json; sys.path.insert(0, %r); sys.path.insert(0, %r); from test_schedule import *; "
            "print(json.dumps(placement._choose(fp_mage.model, owner_setup())))") % (str(HERE.parents[1]), str(HERE))
    for seed in ("1", "777"):
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=seed), check=True).stdout
        import json
        assert [tuple(e) for e in json.loads(out.strip().splitlines()[-1])] == list(first), seed


def test_pvp_average_and_chapter_hunt_are_not_scheduled():
    """PvP keeps its cast-order search and never waits; Average mode and Chapter Hunt (no timeline) hold nothing: the scheduler is not even asked."""
    with patch.object(schedule, "improve", side_effect=AssertionError("scheduled")):
        pvp = case(fp_mage, "PvP", True, pvp_fight_length=15)
        got = placement.choose_hold(fp_mage.model, pvp)
        assert got and all(e[0] == T.ORDER for e in got)
        assert placement.choose_hold(fp_mage.model, dict(case(fp_mage, "World Boss"), timeline_mode="Average")) == ()
        assert placement.choose_hold(fp_mage.model, case(fp_mage, "Chapter Hunt", True)) == ()
    pvp = case(fp_mage, "PvP", True, pvp_fight_length=15)
    placement._CACHE.clear()
    with_it = placement.choose_hold(fp_mage.model, pvp)
    placement._CACHE.clear()
    with patch.object(placement, "SCHEDULER", False):
        assert placement.choose_hold(fp_mage.model, pvp) == with_it


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- smoothness (coordinator, 2026-12-17)
def test_the_owner_chapter_boss_has_a_plan_at_every_attack_speed_where_neighbours_have_one():
    """The owner's saved Chapter Boss profile (FP Mage Lv 122, Wind Archer 5, 18,456 MP).  Before the scheduler the climbs found NO plan at attack speed 49, 56, 57, 63, 64, 66, 67 while the
    neighbours gained +3 .. +8 %, so the plan-less probe read as noise in the Stat values table.  Now every attack speed gets a plan worth at least +1.5 % of the weighted objective, and the DPS of
    two attack speeds in a row (the plan, not the plain rotation: its cast alignment is chaotic) never falls by more than 3.0 % (measured over 46 .. 72: worst step -2.6 %, before -4.9 %; plans +1.7 .. +8.1 %, mean +5.3 % against +3.7 %)."""
    totals, gains = {}, {}
    for a in (56, 57, 63, 64, 66, 67):
        inp = owner_profile("Chapter Boss", attack_speed=a)
        with patch.object(placement, "SCHEDULER", True):
            placement._CACHE.clear()
            model = fp_mage.model(dict(inp, _probe=True))
        plain = fp_mage.model(dict(inp, timeline_hold=(), timeline_potion=model.raw_inputs.get("timeline_potion")))
        gains[a] = objective(model, branch_totals(plain))
        totals[a] = model.total_dps
        assert gains[a] > 1.015, (a, gains[a])
    for a in (56, 63, 66):
        assert totals[a + 1] >= totals[a] * 0.97, (a, totals[a], totals[a + 1])


def test_the_owner_chapter_boss_has_a_plan_across_the_total_mp_range():
    """Total MP 16,000 .. 30,000: the climbs alone found no plan at all from 16,000 up (+6.5 % at 15,000); the scheduler finds +1.8 .. +3.9 % everywhere."""
    for mp in (16000, 20000, 30000):
        inp = owner_profile("Chapter Boss", total_mp=mp)
        with patch.object(placement, "SCHEDULER", True):
            placement._CACHE.clear()
            model = fp_mage.model(dict(inp, _probe=True))
        plain = fp_mage.model(dict(inp, timeline_hold=(), timeline_potion=model.raw_inputs.get("timeline_potion")))
        assert objective(model, branch_totals(plain)) > 1.015, mp


def test_the_owner_breakthrough_scheduler_never_lowers_the_climbs():
    """The owner's Breakthrough 39-16 profile at four attack speeds: the scheduler's plan scores at least the climbs' (the objective is a weighted gain, the Total DPS of a plan swings by the discrete
    third Maelstrom: KNOWN_GAPS).  Both searches run under the SAME first potion (the one the plain rotation chooses): the potion is chosen again after the hold (by the objective since 2026-12-23), which is
    a second, path-dependent step that is not part of the scheduler's guarantee (at attack speed 62 the two routes end at different potions, 50 and 80)."""
    for a in (53, 54, 62, 66):
        inp = owner_profile("Breakthrough", attack_speed=a)
        seed = dict(inp, timeline_potion=choose_potion(fp_mage.model, inp))
        holds = {}
        for scheduler in (False, True):
            # (the main search alone: the chip search and the summon pass that follow it in ``choose_hold`` judge their plans with the potion chosen again, not at the seed potion this test compares at)
            with patch.object(placement, "SCHEDULER", scheduler), patch.object(placement, "CHIP", False), patch.object(placement, "SUMMON_PASS", False):
                placement._CACHE.clear()
                holds[scheduler] = placement.choose_hold(fp_mage.model, seed)
        ref = branch_totals(fp_mage.model(dict(seed, timeline_hold=())))
        climbs, sched = (objective(fp_mage.model(dict(seed, timeline_hold=holds[s])), ref) for s in (False, True))
        assert sched >= climbs * (1 - 1e-9) >= 1 - 1e-9, (a, climbs, sched)


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
