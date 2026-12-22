"""Request shapes of the lines-priced-by-removal features (2026-12-17): the typed Inputs contain the worn lines, the gear rows carry them, Equipment compare takes the current item out.

Engine side: tests/golden/test_line_removal_pricing.py.  Here: what the API sends / returns for the owner's cases (Summoning Time 12 % on the boots, Critical Rate with Ring of Cycles,
Min Damage above Max Damage, Cooldown Decrease on the hat), the new equipment dropdown stats, the cached runner and the latency of a full 32-row call.
"""
import time

import pytest
from fastapi.testclient import TestClient

from api import registry
from api.main import create_app
from api.settings import Settings
from api.validation import validate_inputs
from engine import cubes, equipment, sensitivity
from engine.classes import fp_mage

CUBES = "/api/classes/fp_mage/cubes"
EQUIP = "/api/classes/fp_mage/equipment-compare"
BASE = {"content_type": "World Boss", "level": 200, "flat_attack": 900000, "attack_pct": 800, "crit_damage": 250, "damage": 300, "final_damage": 60, "def_pen": 50,
        "flat_int": 60000, "min_damage": 314, "max_damage": 312, "crit_rate": 202, "attack_speed": 60, "skill_cooldown_decrease": 3.0, "total_mp": 0,
        "artifacts": [{"key": "Ring of Cycles", "star": 5}]}


def client():
    return TestClient(create_app(Settings(rate_limit_per_minute=0, rate_limit_sens_per_minute=0, rate_limit_cubes_per_minute=0, rate_limit_compare_per_minute=0)))


def clean(body):
    entry = registry.discover()["fp_mage"]
    out, errors = validate_inputs(entry.schema, entry.defaults, body)
    assert not errors, errors
    return dict(out)


def grow(body, **changes):
    """The model's growth (boss / normal blended by the time weight) of the typed inputs with ``changes`` over the typed inputs themselves."""
    base = sensitivity._Base(clean(body), class_module=fp_mage)
    t, b, n = base.block(changes, {})
    return base.weighted_ratio(b, n)


def gear(slot, lines, ptype="Potential", rarity="legendary"):
    return {"slot": slot, "potential_type": ptype, "rarity": rarity, "lines": [{"stat": s, "value": v} for s, v in lines]}


pytestmark = pytest.mark.usefixtures("raw_model_runs")          # every test here compares the pricing with plain model runs


def test_crit_rate_with_ring_of_cycles_the_worn_line_is_worth_its_removal():
    c = client()
    body = dict(BASE, gear=[gear("gloves", [("Critical Rate %", 15)])], only=["gloves"])
    out = c.post(CUBES, json=body).json()
    row = next(r for r in out["rows"] if r["potential_type"] == "Potential")
    expect = 1 - grow(BASE, crit_rate=187.0)                           # (pure-boss content: the loss is what the model drops to without the line)
    assert row["row_loss_pct"] == pytest.approx(expect * 100, rel=1e-9)
    assert row["row_loss_pct"] > 2.0                                   # (the old marginal price of a 15 % line at 202 % crit rate: ~0)
    assert row["line_loss"][0] == pytest.approx(row["row_loss"])


def test_min_damage_above_max_damage_the_worn_line_is_not_free():
    c = client()
    out = c.post(CUBES, json=dict(BASE, gear=[gear("gloves", [("Min Damage Multiplier %", 15)])], only=["gloves"])).json()
    row = next(r for r in out["rows"] if r["potential_type"] == "Potential")
    assert row["row_loss_pct"] == pytest.approx((1 - grow(BASE, min_damage=299.0)) * 100, rel=1e-9) and row["row_loss_pct"] > 1.5


def test_summoning_time_line_inside_the_typed_total_and_cooldown_decrease_on_the_hat():
    c = client()
    body = dict(BASE, content_type="Chapter Boss", chapter_stage="39-2", companion_choice="Blaze Wizard", companion_level=10, companion_summon_time_increase_pct=12,
                gear=[gear("boots", [(cubes.COMPANION_STAT, 12), ("Int", 1000)]), gear("head", [(cubes.CDR_STAT, 1.5)])], only=["boots", "head"])
    out = c.post(CUBES, json=body).json()
    assert not [n for n in out["notes"] if "exceed" in n]
    rows = {r["slot"]: r for r in out["rows"] if r["potential_type"] == "Potential"}
    inp = {k: v for k, v in body.items() if k not in ("gear", "only")}
    g = grow(inp, companion_summon_time_increase_pct=0.0)               # (the Int line is a separate, linear stat: it does not enter the companion line's own loss)
    assert rows["boots"]["line_loss"][0] == pytest.approx(out["baseline_total"] * (1 - g), rel=1e-9)
    assert rows["boots"]["line_loss"][0] > 0 and rows["head"]["row_loss"] > 0
    # the typed value is the SAME number with or without the gear sheet; an empty sheet prices every candidate on top of it
    empty = c.post(CUBES, json=dict(body, gear=[], only=["boots"])).json()
    assert all(r["row_loss"] == 0 for r in empty["rows"])


def test_equipment_takes_the_current_item_out_and_prices_whole_items():
    c = client()
    cur = {"attack": 0, "lines": [{"stat": "Critical Rate %", "value": 15}, {"stat": "Min Damage %", "value": 15}]}
    new = {"attack": 0, "lines": [{"stat": "Critical Rate %", "value": 3}, {"stat": "Max Damage %", "value": 10}]}
    out = c.post(EQUIP, json=dict(BASE, current=cur, new=new)).json()
    assert out["crit_priced_as_crit_damage"] is False and out["exact"] is True
    expect = grow(BASE, crit_rate=202 - 15 + 3.0, min_damage=314 - 15.0, max_damage=312 + 10.0)
    assert out["delta_pct"] == pytest.approx((expect - 1) * 100, rel=1e-9)
    assert out["current"]["pct"] == pytest.approx((1 - grow(BASE, crit_rate=187.0, min_damage=299.0)) * 100, rel=1e-9)


def test_equipment_dropdown_has_the_step_stats_and_validates_them():
    c = client()
    meta = c.get("/api/classes/fp_mage/cubes/meta").json()["equipment"]["stats"]
    for s in ("Skill Cooldown Decrease (seconds)", "Buff Duration Increase %", "Companion Summoning Time Increase %"):
        assert s in meta
    body = dict(BASE, content_type="Chapter Boss", chapter_stage="39-2", companion_choice="Blaze Wizard", companion_level=10, companion_summon_time_increase_pct=12,
                current={"attack": 0, "lines": [{"stat": "Companion Summoning Time Increase %", "value": 12}]},
                new={"attack": 0, "lines": [{"stat": "Skill Cooldown Decrease (seconds)", "value": 1.0}]})
    r = c.post(EQUIP, json=body)
    assert r.status_code == 200, r.text
    inp = {k: v for k, v in body.items() if k not in ("current", "new")}
    assert r.json()["delta_pct"] == pytest.approx((grow(inp, companion_summon_time_increase_pct=0.0, skill_cooldown_decrease=4.0) - 1) * 100, rel=1e-9)


def test_equipment_runner_is_cached_between_edits_and_a_full_call_is_bounded():
    c = client()
    base = dict(BASE, content_type="Chapter Boss", chapter_stage="39-2")
    a = dict(base, current={"attack": 0, "lines": [{"stat": "Critical Rate %", "value": 15}]}, new={"attack": 0, "lines": [{"stat": "Critical Rate %", "value": 3}]})
    assert c.post(EQUIP, json=a).status_code == 200
    t0 = time.perf_counter()
    assert c.post(EQUIP, json=dict(a, new={"attack": 0, "lines": [{"stat": "Critical Rate %", "value": 6}]})).status_code == 200
    assert time.perf_counter() - t0 < 1.5                               # one more state on the cached model runner
    assert c.app.state.pricing.rates_builds == 1
