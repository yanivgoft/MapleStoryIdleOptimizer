#!/usr/bin/env python3
"""ENGINE-ONLY: the first MP-potion moment is chosen by the model's own Total DPS (2026-12-17, owner report: the Skill Level stat rows read n/a / negative).

The potion threshold (MP %, 10 % steps from the class floor) used to be picked by "MP worth of casts funded", a proxy that flipped on tiny cost changes (FP Mage Chapter Boss, skill
level 161 .. 181: 19.06 / 19.03 / 19.09 / 19.28 / 19.22 / 18.95 / 19.18 e9).  ``engine/common/potion.py`` now evaluates every distinct candidate rotation with the full model and keeps the
best (a tie: the lowest threshold).  Pinned here: the reproduction is monotone, the choice never loses to any candidate, it is deterministic and memoised, Sensitivity probes that do not
change the rotation reuse the baseline's choice, the MP / Skill Level rows read sensibly, Chapter Hunt (steady state) follows the same rule.

    python3 tests/golden/test_potion_choice.py        (also pytest-collectable)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import sensitivity  # noqa: E402
from engine.classes import fp_mage, hero, bishop  # noqa: E402
from engine.common import potion, timeline as T  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

REPRO = dict(level=122, skill_lvl_all=63, total_mp=19349, attack_speed=57.4)        # the owner's FP Mage character (skill_lvl_4th varies)


def inputs(module, content="Chapter Boss", **over):
    return make_inputs(module, content, "late", False, **{"timeline_mode": "Timeline", **over})


def test_the_reported_skill_level_series_is_monotone():
    totals = [fp_mage.compute(inputs(fp_mage, skill_lvl_4th=level, **REPRO))["total_dps"] for level in (161, 162, 163, 164, 166, 171, 181)]
    # before: 19.064 19.034 19.086 19.283 19.221 18.953 19.178 (e9) - every extra level adds ~0.28 % damage, yet 171 read LOWER than 161
    assert all(b >= a * 0.998 for a, b in zip(totals, totals[1:])), totals
    assert totals[-1] > totals[0] * 1.01


def test_the_chosen_threshold_never_loses_to_another_candidate_and_ties_go_to_the_lowest():
    cases = [(fp_mage, "Chapter Boss", dict(REPRO, skill_lvl_4th=171)), (fp_mage, "World Boss", dict(REPRO, total_mp=9000)), (hero, "Chapter Boss", dict(total_mp=6000, mp_regen=20)),
             (bishop, "Breakthrough", dict(total_mp=9000)), (hero, "World Boss", dict(total_mp=12000, attack_speed=30))]
    for module, content, over in cases:
        base = inputs(module, content, **over)
        model = module.model(base)                                                                            # what compute() builds: the choice (and the hold) are made inside
        chosen, hold = model.content.timeline.potion_threshold, model.raw_inputs["timeline_hold"]
        assert chosen >= T.potion_floor(module.CLASS_ID), (module.CLASS_ID, content)
        fixed = dict(base, timeline_hold=hold)
        totals = {th: module.model(dict(fixed, timeline_potion=th)).total_dps for th in T.potion_candidates(module.CLASS_ID)}
        best = max(totals.values())
        assert totals[chosen] >= best * (1 - 1e-9), (module.CLASS_ID, content, chosen, totals)
        assert all(totals[th] < best * (1 - 1e-9) for th in totals if th < chosen), "a tie must keep the lowest threshold"
        assert model.total_dps == totals[chosen] and module.compute(base)["total_dps"] == totals[chosen]       # compute() uses the choice


def test_thresholds_with_the_same_rotation_key_give_the_same_total_dps():
    # the dedupe of the choice is exact: candidates that differ only in MP amounts / potion moments away from the thresholds the model reads are one build
    for module, content, mp in ((fp_mage, "Chapter Boss", 40000), (hero, "World Boss", 20000), (bishop, "Chapter Boss", 40000)):
        base = dict(inputs(module, content, **dict(REPRO, total_mp=mp)), timeline_hold=())
        groups = {}
        for th, key in potion._build(module.model, base, light=True).potion_variants().items():
            groups.setdefault(key, []).append(th)
        merged = [ths for ths in groups.values() if len(ths) > 1]
        assert merged, (module.CLASS_ID, mp)                                                              # (ample MP: several thresholds are one rotation)
        for ths in merged:
            totals = [module.model(dict(base, timeline_potion=th)).total_dps for th in ths]
            assert max(totals) - min(totals) <= 1e-12 * max(totals), (module.CLASS_ID, ths, totals)


def test_the_choice_is_deterministic_and_memoised():
    base = inputs(hero, total_mp=6000, mp_regen=20)
    first = potion.choose_potion(hero.model, base)
    builds = potion.BUILDS
    assert potion.choose_potion(hero.model, dict(base)) == first and potion.BUILDS == builds           # memoised per (class, inputs)
    potion._CACHE.clear()
    assert potion.choose_potion(hero.model, base) == first and potion.BUILDS > builds                  # recomputed from scratch: the same answer
    assert potion.choose_potion(hero.model, dict(base, timeline_mode="Average")) is None                # nothing to choose without a timeline
    assert potion.choose_potion(hero.model, dict(base, total_mp=0)) is None                             # nor with unlimited MP
    assert len(potion._CACHE) <= potion._CACHE_SIZE


def test_identical_rotations_are_built_once():
    base = inputs(hero, total_mp=300000)                                                                  # the pool never runs low: thresholds 10 .. 90 are one rotation (100 % drinks at once)
    potion._CACHE.clear()
    builds = potion.BUILDS
    assert potion.choose_potion(hero.model, base) == T.potion_floor("hero")
    assert potion.BUILDS - builds <= 2                                                                    # the probe + the other distinct rotation, not one build per candidate (10)


def test_the_local_search_never_ends_below_its_start_and_the_signature_ignores_damage():
    base = dict(inputs(hero, total_mp=6000, mp_regen=20), timeline_hold=())
    full = potion.choose_potion(hero.model, base)
    for near in (10, 50, 100):
        chosen = potion.choose_potion(hero.model, base, near=near)
        start = max((th for th in T.potion_candidates("hero") if th <= near), default=10)
        totals = {th: hero.model(dict(base, timeline_potion=th)).total_dps for th in T.potion_candidates("hero")}
        assert totals[chosen] >= totals[start] * (1 - 1e-9), (near, chosen, start)            # a climb only moves to a better rotation
    assert potion.choose_potion(hero.model, base, near=full) == full                          # starting at the optimum it stays (a local optimum of the full optimum)
    sig = potion.signature(hero.model, base)
    assert sig is not None and sig == potion.signature(hero.model, dict(base, crit_rate=50.0, damage=80.0))      # a damage-only stat leaves the candidate rotations alone
    assert sig != potion.signature(hero.model, dict(base, skill_lvl_4th=60, total_mp=2500))                      # a smaller pool changes them
    assert potion.signature(hero.model, dict(base, total_mp=0)) is None


def test_sensitivity_blocks_reuse_the_baseline_choice_unless_the_rotation_changes():
    base_inputs = inputs(hero, total_mp=6000, mp_regen=20)
    base = sensitivity._Base(base_inputs, class_module=hero)
    chosen = base.inputs["timeline_potion"]
    assert chosen == potion.choose_potion(hero.model, dict(base_inputs, timeline_hold=base.inputs["timeline_hold"]))
    builds = potion.BUILDS
    base.block({"crit_rate": 50.0}, {})                                                                   # a damage-only stat: the same rotation, the baseline's potion
    base.block({"damage": 50.0}, {})
    assert potion.BUILDS == builds
    base.block({"skill_lvl_4th": 40}, {})                                                                 # a skill level changes the MP cost: the potion is chosen again
    assert potion.BUILDS > builds
    builds = potion.BUILDS
    base.block({}, {"mp_extra": 500})
    assert potion.BUILDS > builds


def test_the_rotation_artifacts_choose_again_and_the_others_do_not():
    base = sensitivity._Base(inputs(hero, total_mp=6000, mp_regen=20), class_module=hero)
    for art, again in (("icy_soul_rock", True), ("star_rock", False), ("candle", False)):
        builds = potion.BUILDS
        sensitivity.artifact_row(base, art)
        assert (potion.BUILDS > builds) == again, art


def test_skill_level_and_mp_rows_read_positive_with_enough_mp():
    # the owner's report: with Total MP entered the Skill Level rows showed n/a / negative numbers
    base = inputs(fp_mage, skill_lvl_4th=171, **REPRO)
    rows = {r["key"]: r for r in sensitivity.run(fp_mage, base, which=["stats"])["stats"]["rows"]}
    for key in sensitivity.LEVEL_KEYS:
        assert rows[key]["pct_gain"] > 100, key
    for key in ("mp_flat", "mp_pct_equips"):
        assert rows[key]["pct_gain"] >= 100, key


def test_chapter_hunt_steady_state_follows_the_same_rule():
    base = inputs(hero, "Chapter Hunt", total_mp=2500, mp_regen=20, attack_speed=60)
    chosen = potion.choose_potion(hero.model, base)
    assert chosen is not None
    totals = {th: hero.model(dict(base, timeline_hold=(), timeline_potion=th)).total_dps for th in T.potion_candidates("hero")}
    assert totals[chosen] >= max(totals.values()) * (1 - 1e-9)
    assert hero.compute(base)["total_dps"] == totals[chosen]
    mps = [hero.compute(dict(base, total_mp=mp))["total_dps"] for mp in range(1500, 6001, 500)]
    assert all(b >= a * 0.995 for a, b in zip(mps, mps[1:])), mps


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
