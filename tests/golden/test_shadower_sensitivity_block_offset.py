#!/usr/bin/env python3
"""ENGINE-ONLY regression: a Sensitivity block that is not exactly the main model must not bury small steps (user report 2026-12-03, a shared Shadower profile).

Real profile (Breakthrough, Blaze Wizard companion lv 3, Horn Flute + Hexagon + Athena's Gloves + Bottle equipped): every block pins the companion's summon time to the main
model's choice, and the Horn Flute window then read the PINNED timing while the main model reads the natural candidate-0 timing, so a block with NOTHING changed came out 1.3 %
above the baseline and every stat's gain carried that 1.3 %: "+1 Flat ATTACK" (1 of 1.1 million) showed +1.3 % DPS and all "units per +1% DPS" were under 1.
``engine.sensitivity._Base.block_rel`` now scales each block by main / (the same block unchanged).

    python3 tests/golden/test_shadower_sensitivity_block_offset.py        (also pytest-collectable)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import sensitivity  # noqa: E402
from engine.classes import shadower  # noqa: E402

STATS = {"flat_attack": 1112784, "attack_pct": 29568.2, "defense": 43038, "crit_rate": 109.2, "crit_damage": 312.6, "attack_speed": 80.1, "flat_luk": 46761, "luk_pct": 321.3,
         "dex": 636, "damage": 906, "damage_amp": 99.4, "basic_attack_damage": 58.2, "skill_damage": 105.6, "def_pen": 30.3, "boss_damage": 291.2, "normal_damage": 254.9,
         "status_effect_damage": 38.4, "min_damage": 290.1, "max_damage": 315.8, "final_damage": 12.1, "skill_lvl_1st": 18, "skill_lvl_2nd": 21, "skill_lvl_3rd": 35,
         "skill_lvl_4th": 58, "skill_lvl_all": 30, "skill_cooldown_decrease": 0, "basic_attack_target_increase": 1, "buff_duration_increase_pct": 0,
         "companion_summon_time_increase_pct": 12, "companion_choice": "Blaze Wizard", "companion_level": 3, "level": 116, "chapter_stage": "35-13",
         "boss_normal_weight_choice": "A Little More Boss", "max_enemies_hit": 999}
ARTS = [{"key": "bottle_of_emotion", "star": 1}, {"key": "athena_gloves", "star": 3}, {"key": "horn_flute", "star": 1}, {"key": "hexagon_necklace", "star": 4}]


def inputs(artifacts):
    return dict(shadower.defaults("Breakthrough"), content_type="Breakthrough", artifacts=artifacts, typed_includes_artifacts=True, **STATS)


def test_unchanged_block_equals_the_main_model():
    base = sensitivity._Base(inputs(ARTS), class_module=shadower)
    raw = base.block({}, {}, rebuild=False, full_search=False)[0] / base.total - 1
    assert abs(raw) > 1e-3, "the scenario no longer reproduces the pinned-block offset: pick another profile"        # (the raw block IS off; block_rel removes it)
    assert abs(base.block_rel({}, {}, rebuild=False, full_search=False)[0] / base.total - 1) < 1e-12


def test_small_steps_give_small_gains():
    rows = {r["key"]: r for r in sensitivity.run(shadower, inputs(ARTS), which=["stats"])["stats"]["rows"]}
    for key in ("flat_attack", "attack_pct", "flat_luk", "dex", "crit_rate", "damage"):
        gain = rows[key]["pct_gain"] - 100
        assert 0 <= gain < 0.2, (key, gain)               # +1 of a number in the hundreds / thousands / millions: far below the 1.3 % the offset added to every row
    assert rows["flat_attack"]["units_per_1pct"] > 1000


def test_without_the_horn_flute_nothing_changes():
    a = {r["key"]: r["dps_gain"] / r["baseline_total"] for r in sensitivity.run(shadower, inputs([x for x in ARTS if x["key"] != "horn_flute"]), which=["stats"])["stats"]["rows"]}
    assert 0 <= a["flat_attack"] < 1e-5


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
