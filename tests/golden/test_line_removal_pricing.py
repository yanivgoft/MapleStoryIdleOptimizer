#!/usr/bin/env python3
"""ENGINE-ONLY: lines are priced by REMOVAL / REPLACEMENT on the real model (owner report 2026-12-17; KNOWN_GAPS "Lines priced by removal (2026-12-17)").

A line that is already worn is worth f(typed) against f(typed - own lines); a candidate roll is worth f(typed - own + candidate) against f(typed); ``f`` = the whole class model.  The
old pricing (``rate x value`` at the current total, the cooldown / buff / MP curves and the companion-only model) is exact only for stats linear in their total.  Pinned here, each
against a DIRECT ``compute`` of the with / without inputs (pure-boss content, where the time-weighted blend of the two branches is the plain Total; in blended Breakthrough against
the same blend written out by hand):

  (a) Companion Summoning Time Increase %: the 12 % boots line that gives a 2nd stun (the companion-only model froze the player's DPS and priced it at a fraction),
  (b) Skill Cooldown Decrease: Cubes AND Equipment compare, (c) Critical Rate with Ring of Cycles (202 % -> 187 % loses Ring value although the marginal rate at 202 % is 0),
  (d) Min / Max Damage (the effective minimum is capped by the maximum: the pair is priced jointly), (e) every other non-linear stat (Defense Penetration, Attack Speed, Final Damage,
  skill levels, Max MP %, main stat %), the analytic curves against the full model in all 16 classes, linear stats unchanged, the Equipment compare of whole items, and a runtime bound.

    python3 tests/golden/test_line_removal_pricing.py        (also pytest-collectable)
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
from engine import cubes, equipment, line_pricing as LP, sensitivity, sens_specs  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from engine.common import mp_pressure  # noqa: E402
from importlib import import_module  # noqa: E402
from snapshot_common import make_inputs, slot  # noqa: E402

TOL = 1e-9


def inputs(module, content="World Boss", **over):
    """A late-game state in the app's Timeline mode, the value-window placement pinned off (a plain recomputation of changed inputs would otherwise choose its own plan)."""
    d = make_inputs(module, content, "late", over.pop("comp", False), **{"timeline_mode": "Timeline", "timeline_hold": (), **over})
    d["typed_includes_artifacts"] = False
    return d


def total_of(module, inp, **chg):
    return module.compute(dict(inp, **chg))["total_dps"]


def growth(module, w, base_inp, new_inp):
    """Time-weighted growth of ``new_inp`` over ``base_inp``: each branch's own ratio blended by the normal-monster weight (CLAUDE.md bug 9), from two plain compute() runs."""
    a, b = module.compute(dict(base_inp)), module.compute(dict(new_inp))
    return (1 - w) * b["boss_dps"] / a["boss_dps"] + w * b["normal_dps"] / a["normal_dps"]


def weight(module, inp):
    return sensitivity._Base(dict(inp), class_module=module).w


def lines_model(module, inp, gear, smooth=False):
    """(pricing, CubeModel, normalised rows) of a gear sheet priced in lines mode.  ``smooth=False`` (the default of these tests): one raw model run per total, so every price can be compared
    with a plain recomputation; the smoothed stats (``engine/smoothing.py``) are pinned in ``test_smoothed_curves.py``."""
    sens = sensitivity.run(module, dict(inp), which=["stats"])
    pricing = cubes.pricing_from_sensitivity(sens, dict(inp), module, smooth=smooth)
    assert pricing.line_curves is not None
    return pricing, cubes.CubeModel(pricing), [cubes._normalise_row(r) for r in gear]


def row_of(rows, slot_id, ptype="Potential"):
    return next(r for r in rows if r["slot"] == slot_id and r["potential_type"] == ptype)


def sheet(*rows):
    out = cubes.default_gear()
    for slot_id, ptype, rarity, lines in rows:
        for i, g in enumerate(out):
            if g["slot"] == slot_id and g["potential_type"] == ptype:
                out[i] = dict(g, rarity=rarity, lines=list(lines) + [(cubes.NONE_STAT, 0.0)] * (3 - len(lines)))
    return out


def value_of_row(model, rows, row):
    """(removal value of the row's worn lines, a function candidate lines -> value of replacing the worn ones), both in DPS."""
    bases = model.row_bases(row, rows)
    cur = model.current_value(row["lines"], None, 0.0, bases)
    return cur, (lambda cand: model.combined_dps_gain(cand, None, 0.0, bases) - cur)


def close(a, b, tol=TOL):
    assert math.isclose(a, b, rel_tol=tol, abs_tol=1e-12), (a, b)


# ---- (a) Companion Summoning Time ----------------------------------------------------------------------------------------------------------------------------------
def test_a_companion_summoning_time_line_is_priced_by_removal_on_the_whole_model():
    """Breakthrough 38-2 with the Blaze Wizard companion: the 12 % boots line (inside the typed 12 %) gives the 2nd Maelstrom stun.  The companion-only model priced it at about a
    quarter of its worth (the player's own DPS was frozen); the line is now worth the whole model's growth without it, and a roll replacing it likewise."""
    inp = inputs(fp_mage, "Breakthrough", comp=True, chapter_stage="38-2", companion_summon_time_increase_pct=12, boss_normal_weight_choice="More Boss", attack_speed=60)
    w = weight(fp_mage, inp)
    assert 0 < w < 1
    gear = sheet(("boots", "Potential", "legendary", [(cubes.COMPANION_STAT, 12.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    T = pricing.baseline_dps
    boots = row_of(rows, "boots")
    cur, replace = value_of_row(model, rows, boots)
    g_own = growth(fp_mage, w, dict(inp, companion_summon_time_increase_pct=0), inp)           # growth without the line -> with it
    close(cur, T * (1 - 1 / g_own))
    assert cur / T > 0.08                                                                  # a big line (the companion-only model said about a third of it; 0.141 until 2026-12-23, when the summon time is chosen by the time-weighted growth: without the line the companion now summons at 11.4 s instead of 6 s, a plan worth +5.2 % weighted, so the line adds 0.0997 of the total)
    for cand in (5.0, 8.0, 20.0):
        g_c = growth(fp_mage, w, dict(inp, companion_summon_time_increase_pct=0), dict(inp, companion_summon_time_increase_pct=cand))
        close(replace([(cubes.COMPANION_STAT, cand)]), T * (g_c / g_own - 1))
    # what the old pricing said (legacy = the 2026-11-25 companion model): far from the truth
    legacy = cubes.pricing_from_sensitivity(sensitivity.run(fp_mage, dict(inp, companion_potential_lines_pct=12), which=["stats", "cdr", "summon_time"]),
                                            dict(inp, companion_potential_lines_pct=12), fp_mage, exact_stats="legacy")
    old = cubes.CubeModel(legacy)
    old_rows = [cubes._normalise_row(r) for r in gear]
    old_cur = old.current_value(row_of(old_rows, "boots")["lines"], None, old.row_companion_base(row_of(old_rows, "boots"), old_rows), old.row_exact_bases(row_of(old_rows, "boots"), old_rows))
    assert old_cur / T < 0.5 * cur / T, (old_cur / T, cur / T)


def test_a_pure_boss_content_equals_two_plain_runs():
    inp = inputs(fp_mage, "Chapter Boss", comp=True, chapter_stage="39-2", companion_summon_time_increase_pct=12)
    gear = sheet(("boots", "Potential", "legendary", [(cubes.COMPANION_STAT, 12.0), ("Damage %", 8.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    T = pricing.baseline_dps
    cur, replace = value_of_row(model, rows, row_of(rows, "boots"))
    f1, f0 = total_of(fp_mage, inp), total_of(fp_mage, inp, companion_summon_time_increase_pct=0, damage=inp["damage"] - 8.0)
    close(cur, T * (1 - f0 / f1))
    f20 = total_of(fp_mage, inp, companion_summon_time_increase_pct=20, damage=inp["damage"] - 8.0)
    close(replace([(cubes.COMPANION_STAT, 20.0)]), T * (f20 / f1 - 1))              # Damage % line gone, 20 % summoning time in


def test_a_the_row_result_carries_the_removal_value_and_does_not_depend_on_the_other_rows_when_typed_holds_the_lines():
    inp = inputs(fp_mage, "Chapter Boss", comp=True, chapter_stage="39-2", companion_summon_time_increase_pct=20)
    gear = sheet(("boots", "Potential", "legendary", [(cubes.COMPANION_STAT, 12.0)]), ("boots", "Bonus Potential", "unique", [(cubes.COMPANION_STAT, 8.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    out = cubes.recommend(gear, pricing, only={i for i, g in enumerate(gear) if g["slot"] == "boots"}, model=model, sort=False, max_cubes=50, milestones=[10, 50])
    by = {r["potential_type"]: r for r in out}
    T = pricing.baseline_dps
    f_all = total_of(fp_mage, inp)
    close(by["Potential"]["row_loss"], T * (1 - total_of(fp_mage, inp, companion_summon_time_increase_pct=8) / f_all))      # without the 12 % line the 8 % line stays
    close(by["Bonus Potential"]["row_loss"], T * (1 - total_of(fp_mage, inp, companion_summon_time_increase_pct=12) / f_all))
    assert by["Potential"]["line_loss"][0] == by["Potential"]["row_loss"] and by["Potential"]["line_loss"][1] is None


def test_a_the_stat_values_summoning_time_table_has_the_whole_model_column():
    """``summon_time`` rows keep the workbook's companion-only ``weighted_dps_change`` and add ``exact_weighted_dps_change`` (the whole model: the player's DPS moves with a 2nd stun)."""
    inp = inputs(fp_mage, "Breakthrough", comp=True, chapter_stage="38-2", companion_summon_time_increase_pct=12, companion_potential_lines_pct=12, boss_normal_weight_choice="More Boss",
                 attack_speed=60)
    rows = {r["total_pct"]: r for r in sensitivity.run(fp_mage, dict(inp), which=["summon_time"])["summon_time"]["rows"]}
    w = weight(fp_mage, inp)
    close(rows[12]["exact_weighted_dps_change"] + 1, growth(fp_mage, w, dict(inp, companion_summon_time_increase_pct=0), inp))
    assert rows[0]["exact_weighted_dps_change"] == 0 and rows[12]["exact_weighted_dps_change"] > rows[12]["weighted_dps_change"] + 0.03


# ---- (b) Skill Cooldown Decrease: Cubes and Equipment compare --------------------------------------------------------------------------------------------------------
def test_b_cooldown_decrease_lines_cubes_and_equipment():
    inp = inputs(fp_mage, "World Boss", skill_cooldown_decrease=3.0)
    gear = sheet(("head", "Potential", "legendary", [(cubes.CDR_STAT, 1.5), ("Damage %", 12.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    T = pricing.baseline_dps
    cur, replace = value_of_row(model, rows, row_of(rows, "head"))
    f1 = total_of(fp_mage, inp)
    close(cur, T * (1 - total_of(fp_mage, inp, skill_cooldown_decrease=1.5, damage=inp["damage"] - 12.0) / f1))
    for cand in (0.5, 1.0, 2.0, 3.0):
        close(replace([(cubes.CDR_STAT, cand)]), T * (total_of(fp_mage, inp, skill_cooldown_decrease=1.5 + cand, damage=inp["damage"] - 12.0) / f1 - 1))
    # Equipment compare: a hat with 1.5 s of Cooldown Decrease against one with 0.5 s (both whole-item model runs)
    out = LP.equipment_exact(fp_mage, inp, {"attack": 0, "lines": [(cubes.CDR_STAT, 1.5)]}, {"attack": 0, "lines": [(cubes.CDR_STAT, 0.5)]}, equipment.STAT_TO_SWEEP_KEY,
                             runner=LP.LineRunner(sensitivity._Base(dict(inp), class_module=fp_mage), smooth=False))
    close(out["delta_pct"], 100 * (total_of(fp_mage, inp, skill_cooldown_decrease=2.0) / f1 - 1))
    close(out["current"]["pct"], 100 * (1 - total_of(fp_mage, inp, skill_cooldown_decrease=1.5) / f1))


# ---- (c) Critical Rate with Ring of Cycles --------------------------------------------------------------------------------------------------------------------------
def test_c_crit_rate_with_ring_of_cycles_beyond_the_cap():
    inp = inputs(fp_mage, "World Boss", crit_rate=202, artifacts=[slot("ring_of_cycles")])
    gear = sheet(("gloves", "Potential", "legendary", [("Critical Rate %", 15.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    T = pricing.baseline_dps
    assert pricing.dps_per_unit["Critical Rate %"] * 15 / T < 0.003              # the marginal rate at 202 % (the old value of the line): nearly nothing
    cur, replace = value_of_row(model, rows, row_of(rows, "gloves"))
    f1 = total_of(fp_mage, inp)
    close(cur, T * (1 - total_of(fp_mage, inp, crit_rate=187) / f1))
    assert cur / T > 0.02                                                       # removing it loses Ring of Cycles' Basic Attack Damage
    for cand in (3.0, 6.0, 12.0, 15.0):
        close(replace([("Critical Rate %", cand)]), T * (total_of(fp_mage, inp, crit_rate=187 + cand) / f1 - 1))


def test_c_crit_rate_below_the_cap_without_ring_is_the_plain_model_too():
    inp = inputs(fp_mage, "World Boss", crit_rate=95)
    gear = sheet(("gloves", "Potential", "legendary", [("Critical Rate %", 9.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    T = pricing.baseline_dps
    cur, replace = value_of_row(model, rows, row_of(rows, "gloves"))
    f1 = total_of(fp_mage, inp)
    close(cur, T * (1 - total_of(fp_mage, inp, crit_rate=86) / f1))
    close(replace([("Critical Rate %", 15.0)]), T * (total_of(fp_mage, inp, crit_rate=86 + 15) / f1 - 1))      # the part beyond 100 % is worth nothing: the model says so, not a substitution


def test_c_crit_rate_with_book_of_ancient_follows_the_dependent_crit_damage():
    """Book of Ancient turns crit rate into crit damage (a block-only term of the Stat values: ``compute`` ignores it); the curve carries it exactly like the Sensitivity row."""
    inp = dict(inputs(fp_mage, "World Boss", crit_rate=120, artifacts=[slot("book_of_ancient")]), typed_includes_artifacts=False)
    base = sensitivity._Base(dict(inp), class_module=fp_mage)
    runner = LP.LineRunner(base)
    row = {r["key"]: r for r in sensitivity.stat_table(base)["rows"]}["crit_rate"]
    t, b, n = runner.run({"crit_rate": base.inputs["crit_rate"] + 1})
    close(runner.ratio((t, b, n), (base.total, base.boss_only, base.normal_only)) * 100, row["pct_gain"])


# ---- (d) Min / Max Damage ---------------------------------------------------------------------------------------------------------------------------------------------
def test_d_min_damage_above_max_damage_and_the_joint_pair():
    inp = inputs(fp_mage, "World Boss", min_damage=314, max_damage=312)
    gear = sheet(("gloves", "Potential", "legendary", [("Min Damage Multiplier %", 15.0)]),
                 ("cape", "Potential", "legendary", [("Max Damage Multiplier %", 10.0)]),
                 ("legs", "Potential", "legendary", [("Min Damage Multiplier %", 10.0), ("Max Damage Multiplier %", 8.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    T = pricing.baseline_dps
    f1 = total_of(fp_mage, inp)
    assert pricing.dps_per_unit["Min Damage Multiplier %"] == 0.0                # min is already above max: the marginal rate is 0
    cur, replace = value_of_row(model, rows, row_of(rows, "gloves"))
    close(cur, T * (1 - total_of(fp_mage, inp, min_damage=299) / f1))            # 314 -> 299 drops the effective minimum below 312
    assert cur / T > 0.015
    close(replace([("Min Damage Multiplier %", 25.0)]), T * (total_of(fp_mage, inp, min_damage=299 + 25) / f1 - 1))
    cur, replace = value_of_row(model, rows, row_of(rows, "cape"))
    close(cur, T * (1 - total_of(fp_mage, inp, max_damage=302) / f1))             # the maximum caps the minimum: 302 -> 314 counts as 302
    cur, replace = value_of_row(model, rows, row_of(rows, "legs"))                # a line on EACH stat: a joint effect, not two separate prices
    close(cur, T * (1 - total_of(fp_mage, inp, min_damage=304, max_damage=304) / f1))
    close(replace([("Min Damage Multiplier %", 3.0), ("Max Damage Multiplier %", 25.0)]), T * (total_of(fp_mage, inp, min_damage=304 + 3, max_damage=304 + 25) / f1 - 1))


# ---- (e) the other non-linear stats ------------------------------------------------------------------------------------------------------------------------------------
def test_e_defense_penetration_final_damage_attack_speed_levels_and_main_stat_percent():
    """One stat per row: the row's price is one model run at base -> base + lines (exact).  Several stats on one row multiply their independent factors (cross terms ignored)."""
    inp = inputs(fp_mage, "World Boss", def_pen=60, attack_speed=60, final_damage=40, skill_lvl_all=12, int_pct=300)
    f1 = total_of(fp_mage, inp)
    dr = lambda total, pts, d: (1 - (1 - total / d) / (1 - pts / d)) * d            # remove ``pts`` of lines from a diminishing-returns total
    mk = lambda total, pts, d: (1 - (1 - total / d) * (1 - pts / d)) * d            # add them
    cases = [
        ("Defense Penetration", 20.0, 12.0, lambda held, cand: dict(def_pen=mk(dr(60, held, 100), cand, 100)), dict(def_pen=dr(60, 20, 100))),
        ("Final Damage %", 12.0, 8.0, lambda held, cand: dict(final_damage=(1.4 / (1 + held / 100) * (1 + cand / 100) - 1) * 100), dict(final_damage=(1.4 / 1.12 - 1) * 100)),
        ("Attack Speed %", 7.0, 10.0, lambda held, cand: dict(attack_speed=mk(dr(60, held, 150), cand, 150)), dict(attack_speed=dr(60, 7, 150))),
        ("All Skill Level", 12.0, 8.0, lambda held, cand: dict(skill_lvl_all=12 - held + cand), dict(skill_lvl_all=0)),
        ("Int %", 15.0, 6.0, lambda held, cand: dict(int_pct=300 - held + cand), dict(int_pct=285)),
    ]
    sb = sensitivity._Base(dict(inp), class_module=fp_mage)

    def reference(chg):
        """The model at changed typed stats: a plain compute(), except the two stats whose Sensitivity block carries a block-only term (skill levels: the passives' level deltas; main
        stat %: the flat-Attack channel) - the same reference the Stat values table uses."""
        hooks = {}
        for k, v in chg.items():
            for name, val in sensitivity._stat_sens(sb, k, sb.inputs[k], v).items():
                hooks[name] = hooks.get(name, 0.0) + val
        return sb.block(dict(chg), hooks)[0]
    for stat, held, cand, direct, without in cases:
        slot_id = "ring" if stat == "All Skill Level" else "cape"
        gear = sheet((slot_id, "Potential", "legendary", [(stat, held)]))
        pricing, model, rows = lines_model(fp_mage, inp, gear)
        T = pricing.baseline_dps
        cur, replace = value_of_row(model, rows, row_of(rows, slot_id))
        run = reference if stat in ("All Skill Level", "Int %") else (lambda chg: total_of(fp_mage, inp, **chg))
        close(cur, T * (1 - run(without) / f1))
        close(replace([(stat, cand)]), T * (run(direct(held, cand)) / f1 - 1))
    gear = sheet(("cape", "Potential", "legendary", [("Defense Penetration", 20.0), ("Final Damage %", 12.0), ("Attack Speed %", 7.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    cur, _ = value_of_row(model, rows, row_of(rows, "cape"))
    both = dict(def_pen=dr(60, 20, 100), final_damage=(1.4 / 1.12 - 1) * 100, attack_speed=dr(60, 7, 150))
    assert abs(cur - pricing.baseline_dps * (1 - total_of(fp_mage, inp, **both) / f1)) < 0.01 * cur       # independent factors: within 1 % of the joint run


def test_e_max_mp_percent_is_priced_by_removal_with_the_lines_inside_total_mp():
    inp = inputs(fp_mage, "World Boss", total_mp=9000, mp_regen=20, mp_pct_equips=30, mp_pct_potentials=12)
    gear = sheet(("belt", "Potential", "legendary", [("Max MP %", 12.0)]))
    pricing, model, rows = lines_model(fp_mage, inp, gear)
    T = pricing.baseline_dps
    cur, replace = value_of_row(model, rows, row_of(rows, "belt"))
    base_mp = 9000 / 1.42
    # Since 2026-12-25 a mage's Max MP % line is priced by the analytic MP economy (engine/common/mp_pressure.py: the pool has no damage side, its value is the Element Amplification line sliding along the plan's own
    # pool trace), not by a model run at another Total MP: the removal value is the economy's pool factor, the roll the same curve (this World Boss, pure boss content: the boss branch is the whole DPS)
    economy = mp_pressure.economy(sensitivity._Base(dict(inp), class_module=fp_mage))
    assert economy is not None
    removed = economy.factors(pool=-0.12 * base_mp)["boss"]
    close(cur, T * (1 - removed))
    close(replace([("Max MP %", 6.0)]), T * (economy.factors(pool=-0.06 * base_mp)["boss"] - 1))
    assert cur > 0 and removed < 1


# ---- the analytic curves are the full model --------------------------------------------------------------------------------------------------------------------------
def test_final_damage_and_min_max_curves_equal_the_full_model_in_every_class():
    for cid in sens_specs.CLASS_IDS:
        module = import_module(f"engine.classes.{cid}")
        inp = inputs(module, "World Boss", min_damage=250, max_damage=240, final_damage=30, level=200)
        base = sensitivity._Base(dict(inp), class_module=module)
        m = base.model
        pair = cubes.PairCurve(inp["min_damage"], inp["max_damage"], m.min_damage - inp["min_damage"], m.max_damage - inp["max_damage"])
        fd = cubes.MultCurve(inp["final_damage"])
        for dmin, dmax in ((15, 0), (-15, 0), (0, 12), (0, -12), (20, 20), (-20, 6)):
            got = base.block({"min_damage": inp["min_damage"] + dmin, "max_damage": inp["max_damage"] + dmax}, {})[0] / base.total
            close(pair.group_factor({"min": dmin, "max": dmax}, pair.typed_base()), got, 1e-9)
        for fd_new in (10.0, 45.0):
            got = base.block({"final_damage": ((1 + 30 / 100) * (1 + fd_new / 100) - 1) * 100}, {})[0] / base.total
            close(fd.factor(fd_new, 30.0), got, 1e-9)


def test_main_stat_curves_are_parabolas_checked_against_the_model():
    for cid in ("fp_mage", "hero", "night_lord", "bishop"):
        module = import_module(f"engine.classes.{cid}")
        inp = inputs(module, "World Boss")
        sens = sensitivity.run(module, dict(inp), which=["stats"])
        pricing = cubes.pricing_from_sensitivity(sens, dict(inp), module)
        smooth = list({id(c): c for c, _comp, _per in pricing.line_curves.values() if isinstance(c, cubes.SmoothCurve)}.values())
        assert len(smooth) == 2, cid                                              # the main stat's flat and % curves
        base = pricing.runner.base
        for curve in smooth:
            curve.at(curve.typed + 3)                                              # (fits + checks)
            assert curve._poly, (cid, curve.cid)
            for x in (curve.typed + 7.3, max(0.0, curve.typed - 11.0), curve.typed + 41.0):
                got = LP.LineRunner(base).run({curve.cid: x})
                for a, b in zip(curve.at(x), got):
                    close(a, b, 1e-9)
        assert pricing.model_evaluations() <= 12                                  # two curves x (3 fit + 1 check) runs


# ---- Equipment compare on whole items --------------------------------------------------------------------------------------------------------------------------------
def test_equipment_compare_is_the_model_with_the_current_item_replaced():
    inp = inputs(fp_mage, "World Boss", crit_rate=202, min_damage=314, max_damage=312, artifacts=[slot("ring_of_cycles")], def_pen=50, attack_speed=60, skill_cooldown_decrease=2.0,
                 comp=True, companion_summon_time_increase_pct=12, flat_attack=300000)
    cur = {"attack": 5000.0, "lines": [("Critical Rate %", 15.0), ("Min Damage %", 15.0), ("Damage %", 20.0), ("Companion Summoning Time Increase %", 12.0), ("Defense Penetration %", 20.0)]}
    new = {"attack": 6000.0, "lines": [("Critical Rate %", 3.0), ("Final Damage %", 6.0), ("Max Damage %", 10.0), ("Skill Cooldown Decrease (seconds)", 1.0), ("Attack Speed %", 8.0)]}
    out = LP.equipment_exact(fp_mage, inp, cur, new, equipment.STAT_TO_SWEEP_KEY, runner=LP.LineRunner(sensitivity._Base(dict(inp), class_module=fp_mage), smooth=False))      # (raw runs: compared with plain computes)
    f1 = total_of(fp_mage, inp)
    swapped = dict(flat_attack=300000 - 5000 + 6000, crit_rate=202 - 15 + 3, min_damage=314 - 15, damage=inp["damage"] - 20, companion_summon_time_increase_pct=0,
                   def_pen=(1 - (1 - 50 / 100) / (1 - 20 / 100)) * 100, final_damage=((1 + inp["final_damage"] / 100) * 1.06 - 1) * 100, max_damage=312 + 10,
                   skill_cooldown_decrease=3.0, attack_speed=(1 - (1 - 60 / 150) * (1 - 8 / 150)) * 150)
    close(out["delta_pct"], 100 * (total_of(fp_mage, inp, **swapped) / f1 - 1), 1e-9)
    empty = dict(swapped, flat_attack=300000 - 5000, crit_rate=187, min_damage=299, max_damage=312, final_damage=inp["final_damage"], skill_cooldown_decrease=2.0, attack_speed=60)
    empty.update(def_pen=swapped["def_pen"], companion_summon_time_increase_pct=0)
    close(out["current"]["pct"], 100 * (1 - total_of(fp_mage, inp, **dict(empty, damage=inp["damage"] - 20)) / f1), 1e-9)
    assert out["current"]["pct"] > 0 and abs(out["new"]["pct"] - out["current"]["pct"] - out["delta_pct"]) < 1e-9
    # the per-line number = what removing that one line takes off its item
    crit = out["current"]["rows"][1]
    close(crit["gain"] / out["baseline_total"], 1 - total_of(fp_mage, inp, crit_rate=187) / f1, 1e-9)
    assert out["current"]["rows"][1]["stat"] == "Critical Rate %" and out["current"]["rows"][1]["first"]
    assert out["better"] in ("new", "current")


def test_equipment_compare_equal_items_and_blank_sides_and_group_rows():
    inp = inputs(fp_mage, "World Boss")
    same = {"attack": 1000.0, "lines": [("Damage %", 10.0), ("Damage %", 5.0)]}
    out = LP.equipment_exact(fp_mage, inp, same, dict(same), equipment.STAT_TO_SWEEP_KEY)
    assert out["delta_pct"] == 0 and out["better"] == "equal"
    assert [r["first"] for r in out["current"]["rows"][:3]] == [True, True, False]
    blank = LP.equipment_exact(fp_mage, inp, {}, {}, equipment.STAT_TO_SWEEP_KEY)
    assert blank["delta_pct"] == 0 and blank["current"]["pct"] == 0 and len(blank["current"]["rows"]) == 6
    f1 = total_of(fp_mage, inp)
    only_new = LP.equipment_exact(fp_mage, inp, {}, {"attack": 0, "lines": [("Damage %", 10.0)]}, equipment.STAT_TO_SWEEP_KEY)      # the slot was empty: the new item is pure gain
    close(only_new["delta_pct"], 100 * (total_of(fp_mage, inp, damage=inp["damage"] + 10) / f1 - 1), 1e-9)


def test_equipment_runner_is_reused_between_edits():
    inp = inputs(fp_mage, "World Boss", crit_rate=90)
    base = sensitivity._Base(dict(inp), class_module=fp_mage)
    runner = LP.LineRunner(base)
    a = LP.equipment_exact(fp_mage, inp, {"lines": [("Critical Rate %", 6.0)]}, {"lines": [("Critical Rate %", 9.0)]}, equipment.STAT_TO_SWEEP_KEY, runner=runner)
    n = runner.evaluations
    b = LP.equipment_exact(fp_mage, inp, {"lines": [("Critical Rate %", 6.0)]}, {"lines": [("Critical Rate %", 9.0)]}, equipment.STAT_TO_SWEEP_KEY, runner=runner)
    assert runner.evaluations == n and a["delta_pct"] == b["delta_pct"]
    LP.equipment_exact(fp_mage, inp, {"lines": [("Critical Rate %", 6.0)]}, {"lines": [("Critical Rate %", 12.0)]}, equipment.STAT_TO_SWEEP_KEY, runner=runner)
    assert runner.evaluations - n <= 5                                                          # only the new item's states are new


# ---- linear stats are unchanged -------------------------------------------------------------------------------------------------------------------------------------
def test_linear_stats_are_priced_as_before():
    """A lines-mode pricing without any curve is the old rate pricing: a row with no worn lines, a worn line replaced by a roll on the SAME linear stat, and the row's current value are
    the old numbers to 1e-9.  The one change is the second-order cross term the product form adds when a roll on ANOTHER stat replaces a worn line (``-eps_A x delta_B``: removing
    the worn A leaves the character weaker, so the new B adds to a smaller base - what two plain runs give; the rate pricing said ``delta_B``)."""
    inp = inputs(fp_mage, "World Boss")
    sens = sensitivity.run(fp_mage, dict(inp), which=["stats"])
    old = cubes.pricing_from_sensitivity(sens, dict(inp), fp_mage, exact_stats=None)
    new = cubes.Pricing(old.baseline_dps, old.dps_per_unit, line_curves={})
    T = old.baseline_dps
    gear = sheet(("cape", "Potential", "legendary", []), ("legs", "Potential", "epic", [("Damage %", 12.0)]), ("shoulders", "Bonus Potential", "unique", [("Skill Damage %", 14.0), ("Skill Damage %", 8.0)]))
    a = cubes.recommend(gear, old, max_cubes=60, milestones=[10, 60], sort=False, backend="python")
    b = cubes.recommend(gear, new, max_cubes=60, milestones=[10, 60], sort=False, backend="python")
    checked = 0
    for x, y in zip(a, b):
        close(x["current_value"], y["current_value"], 1e-9)
        if not any(v for _s, v in x["lines"]):                                    # no worn lines: every EV is the old number
            for n in (10, 60):
                close(x["milestone_ev"][n], y["milestone_ev"][n], 1e-9)
            checked += 1
    assert checked >= 28
    m_old, m_new = cubes.CubeModel(old, backend="python"), cubes.CubeModel(new, backend="python")
    rows = [cubes._normalise_row(r) for r in gear]
    legs = row_of(rows, "legs")
    cur_o, cur_n = m_old.current_value(legs["lines"]), m_new.current_value(legs["lines"], None, 0.0, m_new.row_bases(legs, rows))
    bases = m_new.row_bases(legs, rows)
    same = m_new.combined_dps_gain([("Damage %", 18.0)], None, 0.0, bases) - cur_n
    close(same, m_old.combined_dps_gain([("Damage %", 18.0)]) - cur_o, 1e-9)                       # same stat: unchanged
    other = m_new.combined_dps_gain([("Skill Damage %", 21.0)], None, 0.0, bases) - cur_n
    eps, delta = 12.0 * old.dps_per_unit["Damage %"] / T, 21.0 * old.dps_per_unit["Skill Damage %"] / T
    close(other - (m_old.combined_dps_gain([("Skill Damage %", 21.0)]) - cur_o), -T * eps * delta, 1e-9)


def test_a_roll_is_never_priced_below_zero_when_it_cannot_beat_the_worn_line_and_the_trace_is_monotone():
    inp = inputs(fp_mage, "World Boss", crit_rate=202, artifacts=[slot("ring_of_cycles")])
    gear = sheet(("gloves", "Potential", "legendary", [("Critical Rate %", 15.0), ("Critical Rate %", 15.0)]))
    sens = sensitivity.run(fp_mage, dict(inp), which=["stats"])
    pricing = cubes.pricing_from_sensitivity(sens, dict(inp), fp_mage)
    out = cubes.recommend(gear, pricing, only={i for i, g in enumerate(gear) if g["slot"] == "gloves"}, max_cubes=200, milestones=[10, 200], sort=False)
    for r in out:
        assert r["milestone_ev"][200] >= r["milestone_ev"][10] >= 0
    pot = next(r for r in out if r["potential_type"] == "Potential")
    assert pot["current_value"] > 0
    close(pot["row_loss"], pot["current_value"], 1e-12)


# ---- runtime -----------------------------------------------------------------------------------------------------------------------------------------------------------
def test_a_full_sheet_stays_within_the_time_budget():
    import random
    rnd = random.Random(5)
    values = cubes.roll_values()
    rows = []
    for slot_id in cubes.CUBE_SLOTS:
        for ptype in cubes.POTENTIAL_TYPES:
            rarity = rnd.choice(("epic", "unique", "legendary"))
            lines = []
            for ln in (1, 2, 3):
                pool = {}
                for key in (("ALL", rarity, ln), (slot_id, rarity, ln)):
                    for st, vs in values.get(key, {}).items():
                        pool.setdefault(st, set()).update(vs)
                st = rnd.choice(sorted(pool))
                lines.append((st, float(rnd.choice(sorted(pool[st])))))
            rows.append((slot_id, ptype, rarity, lines))
    gear = sheet(*rows)
    inp = inputs(fp_mage, "Breakthrough", comp=True, chapter_stage="39-2", timeline_hold=())
    sens = sensitivity.run(fp_mage, dict(inp), which=["stats"])
    t0 = time.time()
    pricing = cubes.pricing_from_sensitivity(sens, dict(inp), fp_mage)
    out = cubes.recommend(gear, pricing, max_cubes=300, milestones=[100, 300], sort=False)
    secs = time.time() - t0
    assert len(out) == len(cubes.CUBE_SLOTS) * 2
    assert pricing.model_evaluations() < 600, pricing.model_evaluations()          # the model runs are shared between rows (every total is memoised)
    assert secs < 90, secs


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        t = time.time()
        fn()
        print(f"ok: {fn.__name__} ({time.time() - t:.1f}s)", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
