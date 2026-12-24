#!/usr/bin/env python3
"""ENGINE-ONLY: the MP model (owner, 2026-12-16): Total MP / MP % from equipment / MP recovery per second as inputs, flat and % MP priced in Stat values, cubes and Equipment compare.

* the model sees only Total MP (the preset page, every % inside); the base MP is Total / (1 + MP %), MP % = the typed equipment MP % + the potential lines of the Cubes tab
  (``mp_pct_potentials``, the hidden request key); one flat point adds (1 + MP %/100) to Total MP, one percentage point adds base / 100.
* the potion restores to full, 12 s cooldown, the first use at the constant trigger (mages 40 %, others 10 % / the dearest cast), then every 12 s.
* Total MP 0 = not entered = unlimited MP (nothing changes).

    python3 tests/golden/test_mp_model.py        (also pytest-collectable)
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import cubes, sensitivity  # noqa: E402
from engine.classes import fp_mage, hero  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def inputs(module, **over):
    return make_inputs(module, "World Boss", "late", False, **{"timeline_mode": "Timeline", "attack_speed": 60, "timeline_hold": (), **over})      # (placement pinned off: plain recomputations vs fixed-plan rows)


def test_unlimited_when_total_mp_is_not_entered():
    a = hero.compute(inputs(hero))
    b = hero.compute(inputs(hero, total_mp=0, mp_pct_equips=300, mp_regen=50))       # MP % and recovery mean nothing without a Total MP
    assert a["total_dps"] == b["total_dps"] and not a["timeline"]["potions"]
    assert hero.compute(inputs(hero, total_mp=2000))["total_dps"] < a["total_dps"]    # a small pool funds fewer casts


def test_more_mp_never_costs_much_and_saturates():
    prev, totals = 0.0, []
    for mp in (2000, 4000, 8000, 16000, 32000, 64000):
        totals.append(hero.compute(inputs(hero, total_mp=mp, mp_regen=30))["total_dps"])
    assert totals[-1] == totals[-2] > totals[0]                                       # saturates: once everything is funded more MP changes nothing
    assert all(b >= a * 0.97 for a, b in zip(totals, totals[1:]))                      # discrete casts jitter by a few percent at most


def test_the_mp_stat_rows_average_the_gain_per_unit_over_several_probe_sizes():
    base = inputs(hero, total_mp=6000, mp_regen=30, mp_pct_equips=50, mp_pct_potentials=20)
    res = sensitivity.run(hero, dict(base), which=["stats"])
    rows = {r["key"]: r for r in res["stats"]["rows"]}
    p = 70.0
    base_mp = 6000 / (1 + p / 100)
    now = hero.compute(base)["total_dps"]
    for key, per_unit in (("mp_pct_equips", base_mp / 100), ("mp_flat", 1 + p / 100)):          # Total MP one percentage point / one flat point adds
        gains = []
        for amount in sensitivity.MP_PROBES:                                                     # +100, +300, +500, +1000 Total MP, each re-run through the full rotation
            gains.append((hero.compute(dict(base, total_mp=6000 + amount))["total_dps"] / now - 1) / (amount / per_unit))
        expected = sum(gains) / len(gains)
        assert math.isclose(rows[key]["pct_gain"], 100 * (1 + expected), rel_tol=1e-9), key
        assert rows[key]["units_per_1pct"] is None or math.isclose(rows[key]["units_per_1pct"], 1 / (100 * expected), rel_tol=1e-9)
    assert "mp_flat" not in {r["key"] for r in sensitivity.run(hero, inputs(hero), which=["stats"])["stats"]["rows"]}     # hidden until Total MP is entered


def test_a_max_mp_line_is_priced_on_the_real_model():
    base = inputs(hero, total_mp=5000, mp_regen=30, mp_pct_equips=40, mp_pct_potentials=10)
    sens = sensitivity.run(hero, dict(base), which=["stats"])
    pricing = cubes.pricing_from_sensitivity(sens, dict(base), hero, smooth=False)       # (raw model runs: the smoothed Max MP % curve is pinned in test_smoothed_curves.py)
    curve = pricing.exact["Max MP %"]
    base_mp = 5000 / 1.5
    assert curve.typed == 50.0
    t_now = hero.compute(base)["total_dps"]
    t_new = hero.compute(dict(base, total_mp=base_mp * (1 + 70 / 100)))["total_dps"]       # a +20 line on top of the typed 50 %
    model = cubes.CubeModel(pricing)
    gain = model.combined_dps_gain([("Max MP %", 20.0)])
    # boss / normal branches are blended by the time weight; World Boss is pure boss, so the weighted ratio equals the total ratio
    assert math.isclose(gain, t_now * (t_new / t_now - 1), rel_tol=1e-9)


def test_sweet_spot_is_where_more_mp_stops_adding_dps():
    from engine.classes import bishop
    for module in (hero, fp_mage, bishop):
        low = module.compute(inputs(module, total_mp=3000, mp_regen=50))
        spot = low["mp_sweet_spot"]
        value = spot["full"] if spot["full"] is not None else spot["amp"]
        assert value and (spot["full"] is None) == (module is not hero)      # the mages report the Element Amplification spot, the others the funded-everything spot
        at = module.compute(inputs(module, total_mp=value, mp_regen=50))["total_dps"]
        way_above = module.compute(inputs(module, total_mp=value * 5, mp_regen=50))["total_dps"]
        unlimited = module.compute(inputs(module, total_mp=0, mp_regen=50))["total_dps"]
        assert math.isclose(at, way_above, rel_tol=1e-2) and math.isclose(at, unlimited, rel_tol=1e-2), (module.__name__, at, way_above, unlimited)
        assert module.compute(inputs(module, total_mp=value * 0.5, mp_regen=50))["total_dps"] < at * 0.995     # clearly less below the spot
        assert module.compute(inputs(module, total_mp=3000, mp_regen=50, timeline_mode="Average"))["mp_sweet_spot"] is None


def test_element_amplification_needs_35_percent_mp_and_costs_more():
    from engine.common import timeline as T
    from engine.data import fp_mage as D
    assert (D.MP_RULES["amp"]["threshold"], D.MP_RULES["amp"]["cost_pct"]) == (35, 10)
    action = dict(id=1, cost=100, duration=1000, events=[0], cd=0, attack=True, basic=False)
    casts = T.rotate([action], 5000, 0, capacity=1000, amp=(35, 10, 20.0))
    assert casts[0].amped and casts[0].cost == 110                 # at / above 35 % MP: 10 % dearer
    for skill, base, expected in [(53030, 65, 71), (43030, 75, 82), (1, 109, 119), (1, 0, 0)]:
        row = dict(action, id=skill, cost=base)
        def run(balance):
            return T.rotate([row], 1000, 0, capacity=150, initial=balance, amp=(35, 10, 20.0))
        if expected:
            assert not run(expected - 1)
        assert run(expected or 100)[0].cost == expected
    assert T.rotate([action], 1000, 0, capacity=1000, initial=350, amp=(35, 10))[0].amped
    low = T.rotate([action], 3000, 0, capacity=1000, initial=300, amp=(35, 10, 20.0))
    assert not low[0].amped and low[0].cost == 100                 # below 35 %: normal cost, no Final Damage


def test_mp_eater_recovers_mp_on_attacks():
    from engine.common import timeline as T
    action = dict(id=1, cost=100, duration=1000, events=[0], cd=0, attack=True, basic=True)
    plain = T.rotate([action], 20000, 0, capacity=300, initial=300)
    eater = T.rotate([action], 20000, 0, capacity=300, initial=300, eater=0.4)        # 40 % of the pool per attack: never runs dry
    assert len(eater) == 20 > len(plain)
    amp, eat, agile = T.mp_rules("fp_mage", dict(level=200, skill_lvl_all=94))
    assert amp is not None and amp[0] == 35 and 0 < eat < 0.02          # 50 % x ~2.4 % of the maximum MP per attack
    assert T.mp_rules("hero", dict(level=200)) == (None, 0.0, None)
    assert T.mp_rules("bishop", dict(level=200))[2] == (35, 7) and T.mp_rules("bishop", dict(level=48))[2] is None     # MP Eater (Lv49): +7 % Attack Speed at / above 35 % MP


def test_mp_eater_speed_bonus_follows_the_mp():
    from engine.common import timeline as T
    action = dict(id=1, cost=10, duration=1000, events=[0], cd=0, attack=True, basic=True)
    fast = T.rotate([action], 20000, 0, capacity=1000, agile=(35, 7))                       # MP stays high: every cast gets +7 % speed
    slow = T.rotate([action], 20000, 0, capacity=1000, initial=300, agile=(35, 7), potion=0)  # starts below 35 %, never recovers above it: no bonus
    plain = T.rotate([action], 20000, 0, capacity=1000)
    assert len(fast) > len(plain) and len(slow) <= len(plain) + 1
    assert [c.release - c.start for c in fast][0] < [c.release - c.start for c in plain][0]
    assert T.rotate([action], 20000, 0, agile=(35, 7))[0].release - 0 == fast[0].release          # unlimited MP: always on


def test_the_first_potion_trigger_of_the_mages():
    from engine.common.timeline import potion_trigger
    base = dict(level=200, total_mp=30000, timeline_mode="Timeline")
    assert [potion_trigger(j, dict(base)) for j in ("fp_mage", "ice_lightning_mage", "bishop", "hero", "shadower")] == [40, 40, 40, 10, 10]


def test_mp_costs_use_the_damage_skill_level():
    from engine.common import timeline as T
    low = {a["id"]: a["cost"] for a in T.player_actions("fp_mage", dict(level=200, skill_lvl_1st=0, skill_lvl_2nd=0, skill_lvl_3rd=0, skill_lvl_4th=0, skill_lvl_all=0))}
    high = {a["id"]: a["cost"] for a in T.player_actions("fp_mage", dict(level=200, skill_lvl_all=100))}
    assert high[54030] > low[54030] > 0                                                  # Meteor: the cost grows with the skill level like its damage does


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
