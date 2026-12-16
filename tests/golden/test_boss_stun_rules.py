#!/usr/bin/env python3
"""ENGINE-ONLY: Breakthrough fight length from chapter 39 and where skill stuns work on a boss (user, 2026-12-14).

* Chapter Breakthrough from chapter 39: 19 s of normal monsters + 17.5 s of boss = 36.5 s (before: 19 + 20 = 39 s); the boss appears at 19 s.
* Skill stuns (companion and the player's own) do not work on the boss of Chapter Boss / Weapon Dungeon / Enhancement Dungeon / World Boss / Hero Dungeon: those bosses are
  only stunned / knocked out where the content does it itself (``content.ko_windows``: World Boss, Enhancement Dungeon).  Normal monsters are stunned normally.
* The Breakthrough boss has debuff tolerance: stuns on it are 53 % shorter (a 4.5 s companion stun lands as 2.115 s) - in the fight extension and in the stunned share.

    python3 tests/golden/test_boss_stun_rules.py        (also pytest-collectable)
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.common import companion as comp_mod  # noqa: E402
from engine.common import content as content_mod  # noqa: E402
from engine.classes import hero  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

NO_STUN_BOSS = ("Chapter Boss", "Weapon Dungeon", "Enhancement Dungeon", "World Boss", "Hero Dungeon")


def _content(ct, chapter_stage):
    return content_mod.Content(ct, chapter_stage, 0, "Equal")


def test_breakthrough_length_by_chapter():
    for cs in ("28-9", "29-1", "37-5", "38-9"):
        c = _content("Breakthrough", cs)
        assert (c.fight_duration, c.boss_appear) == (39, 19), cs
    for cs in ("39-1", "39-5", "40-3", "45-1"):
        c = _content("Breakthrough", cs)
        assert (c.fight_duration, c.boss_appear) == (36.5, 19), cs
    # the boss spawn follows the chapter (and a measured walk shortens nothing: it lengthens the fight), never the fight length
    assert content_mod.boss_appear_time("Breakthrough", 39) == 19 and content_mod.boss_appear_time("Breakthrough", 3) == 19
    assert content_mod.boss_appear_time("Breakthrough", 2) == 20 and _content("Breakthrough", "2-5").boss_appear == 20
    assert content_mod.Content("Breakthrough", "40-1", 0, "Equal", walk=12).boss_appear == 19
    assert content_mod.boss_appear_time("Hero Dungeon") == 30 and content_mod.boss_appear_time("World Boss") == 0
    for ct in ("Hero Dungeon", "World Boss", "Chapter Boss"):                       # other contents do not depend on the chapter
        assert _content(ct, "45").fight_duration == _content(ct, "28").fight_duration


def test_boss_stun_factor():
    assert content_mod.boss_stun_factor("Breakthrough") == 1 - 0.53
    for ct in NO_STUN_BOSS:
        assert content_mod.boss_stun_factor(ct) == 0.0, ct
    for ct in ("Chapter Hunt", "EXP Dungeon", "Equipment Dungeon", "PvP"):          # normal monsters / players: stunned normally
        assert content_mod.boss_stun_factor(ct) == 1.0, ct


def _stub(ct, chapter_stage):
    c = _content(ct, chapter_stage)
    return comp_mod.stub_host(c, type("F", (), {"max_enemies_hit": 999})(), 15)


def test_companion_stun_extension_in_breakthrough():
    # Blaze Wizard's companion stuns 3 x 1.5 s = 4.5 s in Breakthrough: 2.115 s on the boss (the cast that lands while the boss stands there)
    for cs in ("38-9", "39-5"):
        r = comp_mod.run(_stub("Breakthrough", cs), "Blaze Wizard", 10, 0)
        assert math.isclose(r["E"], 2.115, rel_tol=1e-12), (cs, r["E"])
    # the same run without the engine's rules (workbook / verify scripts): the full 4.5 s
    host = dict(_stub("Breakthrough", "38-9"))
    del host["boss_stun_fac"]
    assert math.isclose(comp_mod.run(host, "Blaze Wizard", 10, 0)["E"], 4.5, rel_tol=1e-12)


def test_no_stun_on_the_boss_of_the_other_contents():
    for ct, cs in (("Chapter Boss", "28"), ("Weapon Dungeon", "80"), ("Enhancement Dungeon", "80"), ("World Boss", "28"), ("Hero Dungeon", "80")):
        r = comp_mod.run(_stub(ct, cs), "Blaze Wizard", 10, 0)
        assert r["stunfracB"] == 0.0 and r["hasstun"] == 0 and r["E"] == 0.0, (ct, r["stunfracB"], r["hasstun"])
    # ... but normal monsters ARE stunned (Hero Dungeon's normal phase, EXP Dungeon)
    assert comp_mod.run(_stub("Hero Dungeon", "80"), "Blaze Wizard", 10, 0)["stunfracN"] > 0
    r = comp_mod.run(_stub("EXP Dungeon", "80"), "Blaze Wizard", 10, 0)
    assert r["stunfracB"] > 0 and r["stunfracN"] > 0 and r["hasstun"] == 1


def test_stunned_shares_are_per_phase():
    # Blaze Wizard Lv10 (summoned at 6 s): 3 x 1.5 s of stun in the normal phase (full length, normal monsters have no tolerance) and one stun of 2.115 s on the boss.
    # Normal phase: stunned seconds / the phase's own length; boss phase: the fight is lengthened by E and the boss branch carries E / (boss phase) of stun windows.
    for cs, tb0, boss in (("38-9", 19, 20), ("39-5", 19, 17.5)):
        r = comp_mod.run(_stub("Breakthrough", cs), "Blaze Wizard", 10, 0)
        assert math.isclose(r["stunfracN"] * tb0, 4.5, rel_tol=1e-12), (cs, r["stunfracN"] * tb0)
        assert math.isclose(r["stunfracB"] * boss, r["E"], rel_tol=1e-12) and math.isclose(r["E"], 2.115, rel_tol=1e-12), (cs, r["stunfracB"], r["E"])
    # Hero Dungeon: the normal phase is stunned, the boss phase is not
    r = comp_mod.run(_stub("Hero Dungeon", "80"), "Blaze Wizard", 10, 0)
    assert r["stunfracB"] == 0.0 and r["stunfracN"] > 0


def _hero(ct, comp, **over):
    return hero.model(make_inputs(hero, ct, "late", comp, **over))


def test_status_effect_damage_needs_a_stunnable_target():
    # Chapter Boss / Weapon Dungeon: only the content could stun the boss and does not -> Status Effect Damage is worth nothing there, with or without stunning skills
    for ct in ("Chapter Boss", "Weapon Dungeon"):
        lo, hi = _hero(ct, True, status_effect_damage=0), _hero(ct, True, status_effect_damage=100)
        assert lo.stf_b == 0.0 and not lo.status_on, ct
        assert math.isclose(lo.total_dps, hi.total_dps, rel_tol=1e-12), ct
    # World Boss: the content's own KO windows still pay it
    lo, hi = _hero("World Boss", False, status_effect_damage=0), _hero("World Boss", False, status_effect_damage=100)
    assert lo.status_on and hi.total_dps > lo.total_dps * 1.01
    # Breakthrough: stunnable (tolerance 53 %): the stunned share of the boss is smaller than without the tolerance, but not zero
    b = _hero("Breakthrough", True, chapter_stage="38-9")
    assert 0 < b.stf_b < b.stf_n


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
