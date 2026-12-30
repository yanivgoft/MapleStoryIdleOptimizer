#!/usr/bin/env python3
"""ENGINE-ONLY: PvP through the timeline (owner, 2026-12-16: "in PvP we can finish our model correctly; the fight is 5-15 seconds long").

PvP is a fixed-length single-target duel of ``pvp_fight_length`` seconds (``Content.make_timed_pvp``): the rotation (buffs first, skills by priority, MP rules), the timed
impact weights and the companion run exactly like in every other fixed-length content, while the opponent keeps the PvP rules (one enemy, no Boss / Normal Monster
Damage%, the typed Defense).  The Average model stays for ``timeline_mode = "Average"`` (the goldens pin it) and for fights over 75 s.

    python3 tests/golden/test_pvp_timeline.py        (also pytest-collectable)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import CLASSES  # noqa: E402
from engine.common.model import MAX_TIMED_PVP  # noqa: E402
from snapshot_common import class_module, make_inputs  # noqa: E402

# Timeline / Average Total DPS in a 15 s duel (late-game stat set of snapshot_common at level 140, no companion, no MP limit), measured 2026-12-16.  The two models are NOT expected to
# agree: the averaged PvP model casts every cooldown skill ONCE at t = 0, even the trigger-cooldown surrogates of procs (Venom, Mark of Assassin, Revenge of the Evil Eye, the Serpent
# rows ... get ONE trigger in the whole fight), and has no buff-casting time; the timed model casts a skill again whenever its cooldown allows, scores every impact at the buffs that
# are really up, pays for the buff casts first, and lands a DoT tick only after its interval (Ifrit's first tick is 5 s after the cast).  Where the ratio is far from 1 (Dark Knight,
# Buccaneer, Shadower, Night Lord) the rows with trigger cooldowns make most of it.  The band is a regression guard of the pinned behaviour (+-6 %), not a claim of accuracy.
# Combat review. Bishop counts individual Feather arrivals and the damaging Big Bang tick.
# Bowmaster uses the mastered Hurricane animation and damage-only Covering Fire ticks.
# Night Lord and Shadower roll Venom on eligible attacks, with their own attack schedules.
# Paladin pays the timed buff startup and scores only impacts inside the duel.
# Dawn Warrior pays for Slash inside Cycle and counts Luna arrivals before the duel ends.
# Buccaneer now counts paid Octopunch activations and the subsequent Serpent Mark windows.
# Pirate ratios include the level 126 passive mastery in both scoring modes.
# Periodic Blizzard/Nautilus rolls and single-line Blood Money change Average.
# Assault Mode is applied once. Check actual cast and proc counts below.
RATIO_15S = {
    "fp_mage": 1.0605, "hero": 1.1248, "ice_lightning_mage": 0.7920, "blaze_wizard": 1.0196, "paladin": 1.0120, "bowmaster": 0.9448, "bishop": 0.8759,
    "dark_knight": 1.2761, "marksman": 0.9272, "buccaneer": 2.0067, "corsair": 0.7779, "night_lord": 1.0605, "shadower": 1.0056, "dawn_warrior": 1.1612,
    "night_walker": 0.9884, "wind_archer": 1.0182,  # 15 s Storm Bringer window, conditional 500 ms arrow ICD
}
BAND = 0.06
LENGTHS = (5, 10, 15)

_CACHE = {}


def pvp(cid, mode="Timeline", **over):
    """Total-DPS result of the class's late-game PvP character (memoised: the same input is asked for by several checks)."""
    key = (cid, mode, tuple(sorted(over.items())))
    if key not in _CACHE:
        module = class_module(cid)
        _CACHE[key] = module.compute(make_inputs(module, "PvP", "late", False, timeline_mode=mode, **over))
    return _CACHE[key]


def test_every_class_covers_the_pvp_ratio_table():
    assert set(RATIO_15S) == set(CLASSES)                                       # a new class needs its measured ratio here


def test_pvp_defaults_to_the_timeline_and_chapter_hunt_does_not_get_it():
    for cid in CLASSES:
        module = class_module(cid)
        field = next(f for f in module.schema()["fields"] if f["key"] == "timeline_mode")
        assert "PvP" in field["applicable"] and "Chapter Hunt" not in field["applicable"], cid
        assert module.defaults("PvP")["timeline_mode"] == "Timeline" and module.defaults("Chapter Hunt")["timeline_mode"] is None, cid


def test_timed_pvp_is_a_fixed_length_single_target_fight():
    for cid in CLASSES:
        for length in LENGTHS:
            r = pvp(cid, pvp_fight_length=length)
            end = round(length * 1000)
            t = r["timeline"]
            d = r["derived"]
            assert t["end_ms"] == end and d["fight_duration"] == length and d["fixed_duration_active"] and d["monster_type"] == "pvp", (cid, length)
            assert t["boss_ms"] == 0 and not t["down_windows"], (cid, length)                          # no pack phase, no KO windows
            assert t["player_events"] and all(start < end for _, start, _ in t["player_events"]), (cid, length)
            assert all(at < end for _, _, events in t["player_events"] for at in events), (cid, length)
            assert r["total_dps"] > 0 and r["player_dps"] > 0, (cid, length)
            assert r["boss_dps"] == r["total_dps"], (cid, length)                                       # the single (boss-type) branch IS the total; the normal branch is never blended in


def test_timed_total_stays_in_the_pinned_band_of_the_average_model():
    for cid in CLASSES:
        ratio = pvp(cid, timeline_hold=())["total_dps"] / pvp(cid, "Average")["total_dps"]          # (the table-order rotation: the cast-order search of 2026-12-17 has its own test)
        want = RATIO_15S[cid]
        assert want * (1 - BAND) <= ratio <= want * (1 + BAND), (cid, ratio, want)
        if cid in ("ice_lightning_mage", "corsair"):
            # Average pays whole windows. Timed summons must deploy, fire,
            # and finish their damage queue before the duel ends.
            module = class_module(cid)
            model = module.model(make_inputs(module, "PvP", "late", False,
                                             timeline_mode="Timeline", timeline_hold=()))
            expected = ({"THUNDER_SPHERE": 7, "BLIZZARD": 3, "FROZEN_ORB": 20, "ELQUINES": 2}
                        if cid == "ice_lightning_mage" else
                        {"SCURVY_SUMMONS": 11, "ALL_ABOARD": 8, "SIEGE_BOMBER": 10,
                         "BROADSIDE_BURST": 1, "BROADSIDE_SUSTAINED": 1})
            for key, count in expected.items():
                hits = model.impact_samples[key][0]
                assert len(hits) == count and hits[-1][0] < 15000, (cid, key, hits)
            assert round(ratio, 4) == want
        elif cid == "buccaneer":
            # Octopunch at 3219 and 13920 ms fits both Rage arrivals.
            # Average PvP counts one cast and omits the target mark.
            t = pvp(cid, timeline_hold=())["timeline"]
            assert [start for skill, start, _ in t["player_events"] if skill == 114020] == [3219, 13920]
            assert t["expected_procs"]["SEA_SERPENTS_RAGE"]["boss"] == 2
            assert t["expected_procs"]["RAGING_SERPENT_ASSAULT"]["boss"] == 5
            assert t["expected_procs"]["SERPENT_ASSAULT"]["boss"] == 3
            assert round(ratio, 4) == want
        else:
            assert 0.85 <= ratio <= 1.75, (cid, ratio)


def test_the_average_option_is_untouched():
    for cid in CLASSES:
        r = pvp(cid, "Average")
        assert "timeline" not in r and r["derived"]["fight_duration"] == 0 and not r["derived"]["fixed_duration_active"], cid


def test_pvp_has_no_boss_or_normal_monster_bonuses_and_no_pack():
    for cid in CLASSES:
        module = class_module(cid)
        base = make_inputs(module, "PvP", "late", False, timeline_mode="Timeline")
        more = dict(base, boss_damage=(base.get("boss_damage") or 0) + 50, normal_damage=(base.get("normal_damage") or 0) + 50,
                    boss_normal_weight_choice="More Boss", max_enemies_hit=3)
        assert module.compute(more)["total_dps"] == pvp(cid)["total_dps"], cid


def test_a_fight_over_the_timeline_limit_falls_back_to_the_average_model():
    for cid in ("hero", "fp_mage"):
        long_fight = pvp(cid, pvp_fight_length=MAX_TIMED_PVP + 1)
        assert "timeline" not in long_fight and long_fight["derived"]["fight_duration"] == 0, cid
        assert long_fight["total_dps"] == pvp(cid, "Average", pvp_fight_length=MAX_TIMED_PVP + 1)["total_dps"], cid
        assert pvp(cid, pvp_fight_length=MAX_TIMED_PVP)["timeline"]["end_ms"] == MAX_TIMED_PVP * 1000, cid


def test_mp_rules_apply_like_other_timed_content():
    for cid in CLASSES:
        free = pvp(cid)["total_dps"]
        assert pvp(cid, total_mp=10 ** 9, mp_regen=0)["total_dps"] == free, cid                   # an endless pool changes nothing (the mages' Element Amplification is always on)
        poor = pvp(cid, total_mp=1500, mp_regen=10)
        assert poor["total_dps"] < 0.95 * free and poor["timeline"]["potions"], cid                # a small pool funds fewer casts; the potion is drunk
        assert poor["timeline"]["mp_spent"] > 0 and pvp(cid, total_mp=10 ** 9)["mp_sweet_spot"], cid
        assert pvp(cid, total_mp=10 ** 9)["timeline"]["end_ms"] == 15000, cid
    # the Average model ignores MP in PvP (it has no rotation)
    assert pvp("hero", "Average", total_mp=1500, mp_regen=10)["total_dps"] == pvp("hero", "Average")["total_dps"]


def test_a_companion_fights_inside_the_duel():
    for cid in ("hero", "fp_mage", "shadower"):
        module = class_module(cid)
        d = make_inputs(module, "PvP", "late", True, timeline_mode="Timeline", pvp_fight_length=15)
        r = module.compute(d)
        a = module.compute(dict(d, timeline_mode="Average"))
        assert r["companion"] and r["companion"]["dps"] >= 0 and r["total_dps"] == r["player_dps"] + r["companion"]["dps"], cid
        assert 0.8 <= r["total_dps"] / a["total_dps"] <= 1.8, cid


def test_chapter_hunt_is_not_timed():
    for cid in ("hero", "fp_mage"):
        module = class_module(cid)
        d = make_inputs(module, "Chapter Hunt", "late", False)
        assert "timeline" not in module.compute(dict(d, timeline_mode="Timeline")), cid
        assert module.compute(dict(d, timeline_mode="Timeline"))["total_dps"] == module.compute(d)["total_dps"], cid


def test_sensitivity_runs_on_a_timed_pvp_fight():
    from engine import sensitivity
    module = class_module("hero")
    d = make_inputs(module, "PvP", "late", False, timeline_mode="Timeline")
    out = sensitivity.run(module, d, which="stats")
    assert out["content_type"] == "PvP" and out["baseline_total"] == module.compute(d)["total_dps"]
    rows = out["stats"]["rows"]
    assert rows and all(isinstance(r["dps_gain"], float) for r in rows)
    assert next(r for r in rows if r["key"] == "attack_pct")["dps_gain"] > 0


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
