#!/usr/bin/env python3
"""ENGINE-ONLY regression: an artifact's potential lines multiply with its effect in the equip row (user report 2026-12-14, a shared FP-Mage Breakthrough profile).

A Bottle of Emotion with a Legendary Status Effect Damage line read 22.0 % equipped and 20.1 % unequipped (21.7 % after the line's 14 points were typed in) while a full model run of the
same character with / without it gives 20.9 %.  The lines were added as a flat DPS amount to an effect that multiplies everything (and divided by a different base in each direction); they
now enter scaled by the artifact's effect ratio (``engine.sensitivity.artifact_row``), so both directions agree with each other and with the full runs.

    python3 tests/golden/test_equip_row_potential_lines.py        (also pytest-collectable)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import artifacts as art  # noqa: E402
from engine import sensitivity  # noqa: E402
from engine.classes import fp_mage  # noqa: E402

STATS = {"chapter_stage": "39-9", "flat_attack": 1358517, "attack_pct": 35321.7, "defense": 54763, "crit_rate": 201.6, "crit_damage": 379.6, "attack_speed": 78, "flat_int": 76789,
         "int_pct": 316, "luk": 992, "damage": 938.5, "damage_amp": 103, "basic_attack_damage": 38, "skill_damage": 125.8, "def_pen": 56.4, "boss_damage": 331, "normal_damage": 249,
         "status_effect_damage": 69.6, "min_damage": 328.3, "max_damage": 337.4, "final_damage": 129.9, "skill_lvl_2nd": 24, "skill_lvl_3rd": 16, "skill_lvl_4th": 158, "skill_lvl_all": 63,
         "basic_attack_target_increase": 6, "buff_duration_increase_pct": 22.7, "companion_summon_time_increase_pct": 40, "boss_normal_weight_choice": "More Boss",
         "max_enemies_hit": 999, "companion_choice": "Blaze Wizard", "companion_level": 4, "level": 121}
OTHERS = [("hexagon_necklace", 5), ("arwens_glass_shoes", 5), ("sealed_bottle", 1), ("ring_of_cycles", 1)]
LINES = {"bottle_of_emotion": {"star": 1, "lines": [{"rarity": "Legendary", "stat": "Status Effect Damage %"}, {"rarity": "Rare", "stat": "(none)"}, {"rarity": "Rare", "stat": "(none)"}]}}


def inputs(equipped, **over):
    arts = [{"key": k, "star": s} for k, s in OTHERS] + ([{"key": "bottle_of_emotion", "star": 1}] if equipped else [])
    d = dict(fp_mage.defaults("Breakthrough"), **STATS)
    d.update(artifacts=arts, artifact_stars={"bottle_of_emotion": 1}, artifact_lines=LINES, typed_includes_artifacts=True,
             timeline_hold=())          # value-window placement pinned off: the row is a fixed-plan what-if, the reference two plain recomputations
    d.update(over)
    return d


def row(equipped, **over):
    res = sensitivity.run(fp_mage, inputs(equipped, **over), which=["artifacts"])
    return next(r for r in res["artifacts"]["rows"] if r["key"] == "bottle_of_emotion")


def test_both_directions_agree_and_match_the_full_runs():
    x_fd = min(art.sv("bottle_of_emotion_final_damage_cap", 1), art.sv("bottle_of_emotion_final_damage_per_3pct_as", 1) / 3 * (STATS["attack_speed"] - 60))
    # the same character with / without the Bottle: equipped typed values include its Final Damage and its +14 Status Effect Damage line, unequipped typed values do not
    line = 14.0
    on = fp_mage.compute(inputs(True, status_effect_damage=STATS["status_effect_damage"] + line))
    off = fp_mage.compute(inputs(False, final_damage=((1 + STATS["final_damage"] / 100) / (1 + x_fd / 100) - 1) * 100))

    def branches(r):
        c = r["companion"] or {}
        return r["player_boss_dps"] + c.get("boss_dps", 0.0), r["player_normal_dps"] + c.get("normal_dps", 0.0)
    (on_b, on_n), (off_b, off_n) = branches(on), branches(off)
    w = 0.30                                      # "More Boss": the time weight of the normal-monster branch.  Breakthrough blends the two branches' RELATIVE gains by it
    true = ((1 - w) * on_b / off_b + w * on_n / off_n - 1) * 100        # (not the dollar delta of the two totals: bug 9, by design)
    equipped = row(True, status_effect_damage=STATS["status_effect_damage"] + line)["pct_gain"] - 100
    unequipped = row(False)["pct_gain"] - 100
    assert abs(equipped - unequipped) < 0.1, (equipped, unequipped)           # was 1.6 points apart (21.7 vs 20.1)
    assert abs(unequipped - true) < 0.2 and abs(equipped - true) < 0.2, (equipped, unequipped, true)


def test_the_lines_scale_with_the_effect_ratio():
    r = row(False)
    assert abs(r["potential_gain"] / sensitivity.run(fp_mage, inputs(False), which=["artifacts"])["artifacts"]["baseline_total"] - 0.0) > 0       # a real amount
    base = sensitivity.run(fp_mage, inputs(False), which=["artifacts"])["artifacts"]["baseline_total"]
    flat = row(False, artifact_lines={})                                       # the same row without the lines
    assert abs((r["dps_gain"] - flat["dps_gain"]) - r["potential_gain"]) < 1e-6 * base
    assert r["ratio"] > 1.0 and r["potential_gain"] > 0


def test_lines_on_a_stat_the_artifact_shares_are_exact():
    """Found by the 2026-12-14 scan: a line on the stat bucket the artifact's own effect shares (Boss Damage next to Star Rock / Candle, Crit Rate next to Ring of Cycles, Damage % next
    to the Hexagon Necklace) or on a diminishing-returns stat (Defense Penetration) was priced by a rate x points estimate and read up to 7 points off.  The lines are now applied to the
    block's stats: equipped and unequipped rows equal the true with / without gain of two plain compute() runs (World Boss: pure boss content)."""
    from cases import make_inputs
    from sens_cases import STARS, STATS_S
    from engine import potentials

    def inp(arts, **over):
        d = make_inputs("World Boss", 200, STATS_S, "blaze", **over)
        d["artifacts"] = arts
        d["artifact_stars"] = dict(STARS)
        return d
    star_rock_boss = art.sv("star_rock_boss_damage", STARS["star_rock"])
    combos = [("hexagon_necklace", "Damage %", "damage", {}, {}), ("ring_of_cycles", "Critical Rate %", "crit_rate", {}, {}), ("candle", "Boss Monster Damage %", "boss_damage", {}, {}),
              ("alliance_badge", "Defense Penetration %", "def_pen", {}, {}),
              ("star_rock", "Boss Monster Damage %", "boss_damage", dict(boss_damage=40.0), dict(boss_damage=40.0 + star_rock_boss))]
    for key, stat, ik, off_o, on_o in combos:
        v = potentials.VALUES[stat]["Legendary"]
        slot = [{"key": key, "star": STARS[key]}]
        on_o = dict(on_o)
        cur = inp(slot, **on_o).get(ik, 0.0)
        on_o[ik] = 100 * (1 - (1 - cur / 100) * (1 - v / 100)) if ik == "def_pen" else cur + v
        t_off, t_on = fp_mage.compute(inp([], **off_o))["total_dps"], fp_mage.compute(inp(slot, **on_o))["total_dps"]
        true = (t_on / t_off - 1) * 100
        lines = {key: {"star": STARS[key], "lines": [{"rarity": "Legendary", "stat": stat}, {"rarity": "Rare", "stat": "(none)"}, {"rarity": "Rare", "stat": "(none)"}]}}
        for arts, over, label in (([], off_o, "unequipped"), (slot, on_o, "equipped")):
            res = sensitivity.run(fp_mage, dict(inp(arts, **over), artifact_lines=lines), which=["artifacts"])
            got = next(r for r in res["artifacts"]["rows"] if r["key"] == key)["pct_gain"] - 100
            assert abs(got - true) < 0.02, (key, stat, label, got, true)


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
