#!/usr/bin/env python3
"""ENGINE-ONLY: the equip row of every artifact equals the true with / without gain of two plain compute() runs, from BOTH directions (user rule 2026-12-14).

The same real character reached by typing the artifact's baked-in stats into the Inputs (the preset page holds what is equipped: Final Damage of Cursed Doll / Lit Lamp / Bottle of
Emotion, Book of Ancient's Crit Rate + Crit Damage, Athena's Gloves' Attack Speed + Max Damage, Star Rock's Boss Damage, Reindeer's Spear's Defense Penetration, Shamaness Marble's
Buff Duration) and with a potential line typed in next to them: an unequipped row (adding) and an equipped row (removing) both report the true gain of the pair (World Boss: pure boss
content, where the blended ratio is the dollar delta).  Three classes: one with no live additive source (FP Mage), Hero (Enrage / Combo Synergy: the classes whose Final Damage used to
share ONE additive bucket with the typed value) and Paladin (timed Final Damage buffs in the timeline strip).  Final Damage sources always multiply (KNOWN_GAPS).

    python3 tests/golden/test_equip_pairs_exact.py        (also pytest-collectable)
"""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import artifacts as art, potentials, sensitivity  # noqa: E402
from engine.data import artifacts as AD  # noqa: E402
from sens_cases import STARS  # noqa: E402

CLASSES = ("fp_mage", "hero", "paladin")
TOL = 0.02                       # percentage points
LINE_STATS = [("Damage %", "damage"), ("Boss Monster Damage %", "boss_damage"), ("Critical Rate %", "crit_rate"), ("Defense Penetration %", "def_pen"),
              ("Status Effect Damage %", "status_effect_damage"), ("Max Damage Multiplier %", "max_damage")]
LIVE = [a for a in AD.ARTIFACT_LABELS if art.effect_kind(a) == "live" and a not in AD.ARTIFACT_NO_DPS_EFFECT and a not in ("reindeer_spear", "secret_map", "clear_spring_water", "soul_pouch")]


def make(m, arts, **over):
    d = dict(m.defaults("World Boss"))
    d.update(level=150, flat_attack=300000, attack_pct=400, attack_speed=90, crit_rate=80, crit_damage=150, final_damage=60, damage=300, boss_damage=200, normal_damage=100,
             status_effect_damage=40, max_damage=150, min_damage=110, def_pen=30, buff_duration_increase_pct=10, companion_choice="None")
    d.update(over)
    d["artifacts"] = arts
    d["timeline_hold"] = ()        # value-window placement pinned off: the rows are fixed-plan what-ifs, the reference is a plain recomputation
    d["artifact_stars"] = {k: v for k, v in STARS.items() if v is not None}
    return d


def pairs():
    out = [(k, {}, {}) for k in LIVE]
    mag = art.sv("reindeer_spear_def_pen", STARS["reindeer_spear"])
    out.append(("reindeer_spear", dict(def_pen=35.0), dict(def_pen=100 * (1 - 0.65 * (1 - mag / 100)))))
    cr, pct = art.sv("book_of_ancient_crit_rate", STARS["book_of_ancient"]), art.sv("book_of_ancient_crit_damage_pct_of_crit_rate", STARS["book_of_ancient"])
    out.append(("book_of_ancient", dict(crit_rate=60.0, crit_damage=150.0), dict(crit_rate=60.0 + cr, crit_damage=150.0 + pct / 100 * (60.0 + cr))))
    for k in ("cursed_doll", "lit_lamp"):
        fd = art.sv(f"{k}_final_damage", STARS[k])
        out.append((k, dict(final_damage=12.0), dict(final_damage=(1.12 * (1 + fd / 100) - 1) * 100)))
    a_d, a_pct = art.sv("athena_gloves_attack_speed", STARS["athena_gloves"]), art.sv("athena_gloves_max_damage_pct_of_attack_speed", STARS["athena_gloves"])
    out.append(("athena_gloves", dict(attack_speed=20.0, max_damage=130.0), dict(attack_speed=20.0 + a_d, max_damage=130.0 + a_pct / 100 * (20.0 + a_d))))
    out.append(("star_rock", dict(boss_damage=40.0), dict(boss_damage=40.0 + art.sv("star_rock_boss_damage", STARS["star_rock"]))))
    out.append(("shamaness_marble", dict(buff_duration_increase_pct=15.0),
                dict(buff_duration_increase_pct=15.0 + art.sv("shamaness_marble_buff_duration_increase_pct", STARS["shamaness_marble"]))))
    x = min(art.sv("bottle_of_emotion_final_damage_cap", STARS["bottle_of_emotion"]), art.sv("bottle_of_emotion_final_damage_per_3pct_as", STARS["bottle_of_emotion"]) / 3 * 30)
    out.append(("bottle_of_emotion", dict(final_damage=12.0), dict(final_damage=(1.12 * (1 + x / 100) - 1) * 100)))
    return [p for p in out if STARS.get(p[0]) is not None and STARS[p[0]] >= 1]


# Not exact BY DESIGN (the row follows more than the plain pair does): Paladin's Buff Duration also moves Combat Orders' uptime and so its passives' time-averaged levels;
# Book of Ancient's dependent Crit Damage follows a live crit-rate source (Dark Knight, Night Lord, Shadower ...: not in the three classes below).
BY_DESIGN = {("paladin", "shamaness_marble")}


def check(cid):
    m = importlib.import_module(f"engine.classes.{cid}")
    worst = 0.0
    for i, (key, off_o, on_o) in enumerate(pairs()):
        if (cid, key) in BY_DESIGN:
            continue
        for stat, ik in ((None, None), LINE_STATS[i % len(LINE_STATS)]):
            on_o = dict(on_o)
            slot = [{"key": key, "star": STARS[key]}]
            lines = None
            if stat:
                v = potentials.VALUES[stat]["Legendary"]
                cur = make(m, slot, **on_o).get(ik, 0.0)
                on_o[ik] = 100 * (1 - (1 - cur / 100) * (1 - v / 100)) if ik == "def_pen" else cur + v
                lines = {key: {"star": STARS[key], "lines": [{"rarity": "Legendary", "stat": stat}, {"rarity": "Rare", "stat": "(none)"}, {"rarity": "Rare", "stat": "(none)"}]}}
            true = (m.compute(make(m, slot, **on_o))["total_dps"] / m.compute(make(m, [], **off_o))["total_dps"] - 1) * 100

            def row(arts, over):
                d = make(m, arts, **over)
                if lines:
                    d["artifact_lines"] = lines
                return next(r for r in sensitivity.run(m, d, which=["artifacts"])["artifacts"]["rows"] if r["key"] == key)["pct_gain"] - 100
            for label, got in (("unequipped", row([], off_o)), ("equipped", row(slot, on_o))):
                dev = abs(got - true)
                worst = max(worst, dev)
                assert dev < TOL, (cid, key, stat, label, got, true)
    return worst


def test_fp_mage():
    check("fp_mage")


def test_hero():
    check("hero")


def test_paladin():
    check("paladin")


def main():
    for cid in CLASSES:
        print(f"ok: {cid} (worst deviation {check(cid):.4f} pp)", flush=True)
    print(f"OK: {len(CLASSES)} classes")


if __name__ == "__main__":
    main()
