"""Cases of the LONG-TERM PRICING WEIGHT BAND tests (2026-12-24, ``engine/common/weight_band.py``): shared by ``test_long_term_band.py`` and the generator of the pre-change baseline.

``price(cid, inputs)`` runs what the three long-term tabs run - the cube pricing + ``recommend`` of a small gear, Equipment compare of two items (``line_pricing.equipment_exact``) and the
Artifact potentials (``sensitivity.potential_rows``) - on a character in the CLOSED-FORM model (``timeline_mode`` Average: milliseconds per case) with the Breakthrough / Hero Dungeon
boss / normal weights FORCED through the engine's own ``_goal`` input (``goals.Goal``: the weights every model of the character reads), and returns plain numbers.

(2026-12-24: the Artifact potentials moved from the dollar blend to the time-weighted growth in MIXED content: ``potentials`` of the 51 Breakthrough / Hero Dungeon cases was refreshed with the band
off (nothing else moved), the ``total`` / ``lines`` of every single-branch case are byte-for-byte the 230f8dc ones, and every case now carries ``total_pct`` / ``lines_pct`` (the growth in %) next to
the dollar fields - so the ``*_pct`` potential fields need the 2026-12-24 engine, the rest of the generator is still valid at 230f8dc.)

``tests/golden/long_term_band_baseline.json`` holds the output of the SAME functions made by the engine BEFORE the band existed (commit 230f8dc): inside the band and in every single-branch
content the engine must reproduce it bit for bit.  Only the functions of this module and the engine API that existed before the band are used, so the generator is valid at both commits (but for the ``*_pct`` potential fields above).
It is NOT a model golden: it is "the engine with the band switched off" (``weight_band.ENABLED`` False = the derived weights, the code path of 230f8dc).  When an unrelated, on-purpose model
change moves the closed-form numbers of these cases, regenerate it with the band OFF (``python3 tests/golden/long_term_cases.py --write-baseline`` switches it off itself) after checking that
``test_the_switch_off_is_the_engine_without_the_band`` still holds for the new engine - never to make an in-band difference pass.
"""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))

BASELINE_PATH = HERE / "long_term_band_baseline.json"
BASELINE_COMMIT = "230f8dc"
CLASSES = ("dawn_warrior", "fp_mage", "hero")                    # the baseline: an engine-native class and two workbook classes (production mode = extended growth for all of them)
WEIGHTS = (0.02, 0.1, 0.23, 0.3, 0.4, 0.5, 0.6, 0.7, 0.77, 0.9, 0.98)         # forced normal-monster weights of Breakthrough (0.3 / 0.7 = the band's edges)
STAT_KEYS = ("damage", "boss_damage", "normal_damage", "final_damage", "crit_rate", "crit_damage", "basic_attack_damage", "skill_damage", "basic_attack_target_increase",
             "attack_speed", "skill_cooldown_decrease", "skill_lvl_all", "def_pen", "min_damage", "max_damage", "buff_duration_increase_pct")

GEAR = [dict(slot="head", potential_type="Potential", rarity="epic", pity=12, lines=[("Damage %", 12.0), ("Basic Attack Target Increase", 1.0), ("Critical Rate %", 3.0)]),
        dict(slot="cape", potential_type="Potential", rarity="unique", pity=0, lines=[("Skill Cooldown Decrease (seconds)", 0.5), ("Attack Speed %", 4.0), ("Final Damage %", 3.0)]),
        dict(slot="boots", potential_type="Bonus Potential", rarity="epic", pity=3, lines=[("Basic Attack Damage %", 9.0), ("All Skill Level", 1.0), ("(none)", 0.0)])]
EQUIP = {"current": {"attack": 1500.0, "lines": [("Damage %", 14.0), ("Boss Monster Damage %", 20.0), ("Critical Rate %", 3.0)]},
         "new": {"attack": 2200.0, "lines": [("Normal Monster Damage %", 20.0), ("Basic Attack Damage %", 10.0), ("Final Damage %", 6.0)]}}
POTENTIALS = {"book_of_ancient": {"star": 5, "lines": [("Legendary", "Damage %"), ("Epic", "Critical Rate %")]},
              "pigs_ribbon": {"star": 3, "lines": [("Unique", "Defense Penetration %"), ("Rare", "Normal Monster Damage %")]},
              "hexagon_necklace": {"star": 5, "lines": [("Legendary", "Boss Monster Damage %"), ("Epic", "Damage %")]}}


def class_module(cid):
    import importlib
    return importlib.import_module(f"engine.classes.{cid}")


def inputs_for(cid, content, weight=None, comp=False, **over):
    """The character of a case: the generic late-game stat set of ``snapshot_common`` in ``content`` (closed-form model), the Breakthrough / Hero Dungeon weights forced to ``weight``
    (normal-monster weight; None = the content's own)."""
    import snapshot_common as sc
    from engine.common import goals
    inp = sc.make_inputs(class_module(cid), content, "late", comp, **over)
    if weight is not None:
        inp["_goal"] = goals.Goal(float(weight), None, None, None)
    return inp


def case_list(cid):
    """[(case id, content, forced normal weight or None, companion)]: every content type of the class; Breakthrough at every forced weight; Hero Dungeon at its dropdown values."""
    from engine.common import content as C
    out = []
    for content in class_module(cid).schema()["content_types"]:
        if content == "Breakthrough":
            out += [(f"Breakthrough/w{w}", content, w, False) for w in WEIGHTS]
        elif content == "Hero Dungeon":
            out += [(f"Hero Dungeon/{choice}", content, None, False) for choice in C.BOSS_NORMAL_WEIGHT_CHOICES]
        else:
            out.append((content, content, None, False))
    out.append(("Breakthrough/w0.5/comp", "Breakthrough", 0.5, True))
    return out


def hero_inputs(cid, choice):
    """A Hero Dungeon character at one value of its Boss / Normal Emphasis dropdown."""
    return inputs_for(cid, "Hero Dungeon", None, False, boss_normal_weight_choice=choice)


def stat_rows(base, spec, keys=STAT_KEYS):
    """The Stat values rows of ``keys`` (the pool's rows of the API, without the heavy ones): what the linear cube / equipment pricing reads."""
    from engine import sensitivity
    return [sensitivity.stat_row(base, k, label, kind) for k, label, kind in spec.stat_list if k in keys]


def make_sens(base, spec):
    from engine import sensitivity
    return dict(baseline_total=base.total, normal_weight=base.w, stats=sensitivity.stats_part(base, stat_rows(base, spec)))


def trim_cube_row(row):
    keep = ("slot", "potential_type", "current_value", "current_value_pct", "smallest_n", "n_for_50pct", "n_for_75pct", "milestone_ev_pct", "row_loss_pct", "line_loss_pct")
    return {k: row.get(k) for k in keep}


def price(cid, inputs):
    """The numbers of the three long-term tabs for one character (plain, JSON-able)."""
    from engine import cubes, equipment, sens_specs, sensitivity
    from engine import line_pricing as LP
    m = class_module(cid)
    spec = sens_specs.get(cid)
    maps = spec.stat_to_key or {}
    base = sensitivity._Base(dict(inputs), class_module=m)
    sens = make_sens(base, spec)
    pricing = cubes.pricing_from_sensitivity(sens, dict(inputs), m, stat_to_key=maps.get("cubes"), sub_stat_pct_lines=maps.get("cubes_sub_stat_pct"))
    rows = cubes.recommend(copy.deepcopy(GEAR), pricing, sort=False)
    eq = LP.equipment_exact(m, dict(inputs), EQUIP["current"], EQUIP["new"], maps.get("equipment") or equipment.STAT_TO_SWEEP_KEY)
    pot = sensitivity.potential_rows(m, dict(inputs), copy.deepcopy(POTENTIALS), [])
    return json.loads(json.dumps(dict(
        weight=base.w, boss=base.boss_only, normal=base.normal_only, total=base.total,
        pricing=dict(baseline_dps=pricing.baseline_dps, dps_per_unit=pricing.dps_per_unit),
        cubes=[trim_cube_row(r) for r in rows],
        equipment=dict(current=dict(pct=eq["current"]["pct"], gains=[r["gain"] for r in eq["current"]["rows"]]), new=dict(pct=eq["new"]["pct"], gains=[r["gain"] for r in eq["new"]["rows"]]),
                       delta_pct=eq["delta_pct"], delta_dps=eq["delta_dps"]),
        potentials=[dict(key=r["key"], total=r["total"], total_pct=r["total_pct"], lines=[l["gain"] for l in r["lines"]], lines_pct=[l["gain_pct"] for l in r["lines"]]) for r in pot if r["key"] in POTENTIALS],
    )))


def all_cases(cid):
    """{case id: inputs} of ``case_list`` (Hero Dungeon cases carry their dropdown value)."""
    out = {}
    for case_id, content, weight, comp in case_list(cid):
        out[case_id] = hero_inputs(cid, case_id.split("/", 1)[1]) if content == "Hero Dungeon" else inputs_for(cid, content, weight, comp)
    return out


def generate(classes=CLASSES):
    """The baseline: every case of every class priced by the engine WITHOUT the band (``weight_band.ENABLED`` False; at 230f8dc there was no band)."""
    import factor_mode
    factor_mode.pin("extended")
    try:
        from engine.common import weight_band as WB
    except ImportError:                                                           # (the commit before the band)
        WB = None
    was = None if WB is None else WB.ENABLED
    if WB is not None:
        WB.ENABLED = False
    try:
        out = {"meta": {"source": f"the engine WITHOUT the long-term weight band (first made at commit {BASELINE_COMMIT}, before engine/common/weight_band.py existed); tests/golden/long_term_cases.py --write-baseline",
                        "classes": list(classes), "weights": list(WEIGHTS)}, "cases": {}}
        for cid in classes:
            for case_id, inputs in all_cases(cid).items():
                out["cases"][f"{cid}/{case_id}"] = price(cid, inputs)
    finally:
        if WB is not None:
            WB.ENABLED = was
    return out


if __name__ == "__main__":
    if "--write-baseline" in sys.argv:
        BASELINE_PATH.write_text(json.dumps(generate(), indent=0, sort_keys=True) + "\n")
        print("wrote", BASELINE_PATH, "bytes", BASELINE_PATH.stat().st_size)
