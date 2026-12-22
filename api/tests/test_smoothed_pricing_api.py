"""The smoothed pricing through the API (2026-12-22; engine side: tests/golden/test_smoothed_curves.py, test_cubes_shared_work.py).

Owner report: the earrings read 7 % (they are worth over 10 %); their 7 % Attack Speed line was priced -2.9 %.  A timed fight's DPS(attack speed) zig-zags, so the lines of the noisy stats are
read off one smooth, monotone curve per character (``engine/smoothing.py``).  Here: no beneficial line is negative on a timed character, the answer is deterministic (a second app built from
scratch gives the same bits), Cubes and Equipment compare agree about an Attack Speed line (one curve), a closed-form fight keeps the plain runs, and a one-track request is a subset of the
full one (same rows, same numbers).
"""
import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from engine import smoothing

CUBES = "/api/classes/fp_mage/cubes"
EQUIP = "/api/classes/fp_mage/equipment-compare"
TIMED = {"content_type": "Chapter Boss", "chapter_stage": "39-2", "level": 122, "flat_attack": 900000, "attack_pct": 800, "crit_damage": 250, "damage": 300, "final_damage": 60,
         "def_pen": 50, "flat_int": 60000, "min_damage": 200, "max_damage": 300, "crit_rate": 95, "attack_speed": 68, "skill_cooldown_decrease": 0, "total_mp": 9000, "mp_regen": 20,
         "timeline_mode": "Timeline"}
EARRINGS = {"slot": "earrings", "potential_type": "Potential", "rarity": "mystic", "lines": [{"stat": "Skill Damage %", "value": 30}, {"stat": "Attack Speed %", "value": 7}, {"stat": "Int %", "value": 12}]}
FACE = {"slot": "face", "potential_type": "Potential", "rarity": "legendary", "lines": [{"stat": "Final Damage %", "value": 8}, {"stat": "Max MP %", "value": 9}, {"stat": "Damage %", "value": 18}]}


def client():
    return TestClient(create_app(Settings(rate_limit_per_minute=0, rate_limit_sens_per_minute=0, rate_limit_cubes_per_minute=0, rate_limit_compare_per_minute=0)))


def rows_of(c, body, gear, only):
    r = c.post(CUBES, json={**body, "gear": gear, "only": only})
    assert r.status_code == 200, r.text
    return {(x["slot"], x["potential_type"]): x for x in r.json()["rows"]}, r.json()


def test_a_beneficial_line_is_never_priced_negative_and_the_answer_is_deterministic():
    smoothing.clear_store()
    a, _ = rows_of(client(), TIMED, [EARRINGS, FACE], [{"slot": "earrings", "potential_type": "Potential"}, {"slot": "face", "potential_type": "Potential"}])
    for row in a.values():
        for (stat, _v), loss in zip(row["lines"], row["line_loss_pct"]):
            if loss is not None and stat in ("Attack Speed %", "Max MP %", "Skill Damage %", "Final Damage %", "Int %", "Damage %"):
                assert loss >= 0, (stat, loss)
        assert row["row_loss_pct"] > 0 and row["current_value_pct"] >= row["row_loss_pct"]
    as_loss = a[("earrings", "Potential")]["line_loss_pct"][1]
    assert as_loss > 0.05                                               # a faster cast is worth something: the plain runs said -2.9 % in the owner's Breakthrough
    smoothing.clear_store()                                             # a second app, a second character build, the knots made again from scratch
    b, _ = rows_of(client(), TIMED, [EARRINGS, FACE], [{"slot": "earrings", "potential_type": "Potential"}, {"slot": "face", "potential_type": "Potential"}])
    assert {k: (v["line_loss_pct"], v["milestone_ev"], v["smallest_n"]) for k, v in a.items()} == {k: (v["line_loss_pct"], v["milestone_ev"], v["smallest_n"]) for k, v in b.items()}


def test_cubes_and_equipment_compare_price_an_attack_speed_line_from_the_same_curve():
    c = client()
    solo = {"slot": "earrings", "potential_type": "Potential", "rarity": "mystic", "lines": [{"stat": "Attack Speed %", "value": 7}]}
    rows, _ = rows_of(c, TIMED, [solo], [{"slot": "earrings", "potential_type": "Potential"}])
    cube_loss = rows[("earrings", "Potential")]["row_loss_pct"]
    r = c.post(EQUIP, json={**TIMED, "current": {"attack": 0, "lines": [{"stat": "Attack Speed %", "value": 7}]}, "new": {"attack": 0, "lines": []}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["current"]["pct"] == pytest.approx(cube_loss, rel=1e-9)        # pure boss content: the blends coincide, both read S(typed) / S(typed - 7 points by diminishing returns)
    assert out["delta_pct"] == pytest.approx(-cube_loss, rel=1e-9)
    assert cube_loss > 0


def test_a_closed_form_fight_keeps_one_exact_run_per_total():
    c = client()
    body = {**TIMED, "content_type": "Chapter Hunt", "chapter_stage": "39-2"}
    body.pop("timeline_mode")
    rows, _ = rows_of(c, body, [EARRINGS], [{"slot": "earrings", "potential_type": "Potential"}])
    assert rows[("earrings", "Potential")]["line_loss_pct"][1] > 0
    pricing = c.app.state.pricing
    runner = next(iter(pricing.pricing._data.values()))[1].runner
    assert runner._smoothers == {}                                     # no timeline: nothing is smoothed


def test_a_one_track_request_is_the_same_rows_as_the_full_one():
    c = client()
    gear = [EARRINGS, {**FACE, "potential_type": "Bonus Potential"}]
    one, _ = rows_of(c, TIMED, gear, [{"slot": "earrings", "potential_type": "Potential"}])
    both, payload = rows_of(c, TIMED, gear, [{"slot": "earrings", "potential_type": "Potential"}, {"slot": "face", "potential_type": "Bonus Potential"}])
    assert one[("earrings", "Potential")]["milestone_ev"] == both[("earrings", "Potential")]["milestone_ev"]
    assert one[("earrings", "Potential")]["current_value_pct"] == both[("earrings", "Potential")]["current_value_pct"]
    assert payload["rows"] and len(both) == 2
