"""SKILL-LEVEL LINES ARE PRICED AS IF THE MP WERE UNLIMITED through the API (owner, 2026-12-25: 'let cubes price all skill levels as if we had infinite MP; we don't want the user to think he has a bad roll
when he just has MP problems to fix'; KNOWN_GAPS "MP rows priced by analytic MP pressure 2026-12-25").  The Cubes and Equipment compare answers carry the additive ``skill_level_pricing: "unlimited_mp"``
when a Total MP is entered (the web says it under the result; the app always has one: a blank is filled with the placeholder); the Artifact potentials have no skill-level stat and carry nothing.  A skill-level line of the
Equipment compare is the same number at any Total MP (the damage with the MP economy held), the Stat values row of the level keeps its own.
"""
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings

CLASS = "hero"
BASE = f"/api/classes/{CLASS}"
GEAR = [{"slot": "head", "potential_type": "Potential", "rarity": "epic", "pity": 12,
         "lines": [{"stat": "All Skill Level", "value": 3}, {"stat": "Damage %", "value": 12}]}]
EQ = {"current": {"attack": 0, "lines": []}, "new": {"attack": 0, "lines": [{"stat": "Skill Level Bonus — All Skills", "value": 6}]}}
POT = {"potentials": {"book_of_ancient": {"star": 5, "lines": [{"rarity": "Legendary", "stat": "Damage %"}]}}}


def make_app(**kw):
    for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute"):
        kw.setdefault(k, 0)
    return create_app(Settings(**kw))


def body(total_mp):
    out = {"content_type": "Weapon Dungeon", "timeline_mode": "Average"}
    if total_mp is not None:
        out["total_mp"] = total_mp
    return out


def test_cubes_and_equipment_say_they_priced_skill_levels_without_the_mp():
    c = TestClient(make_app())
    with_mp = body(9000)
    cubes = c.post(f"{BASE}/cubes", json={**with_mp, "gear": GEAR, "only": ["head"]}).json()
    equip = c.post(f"{BASE}/equipment-compare", json={**with_mp, **EQ}).json()
    potentials = c.post(f"{BASE}/artifact-potentials", json={**with_mp, **POT}).json()
    assert cubes["skill_level_pricing"] == "unlimited_mp" and equip["skill_level_pricing"] == "unlimited_mp"
    assert "skill_level_pricing" not in potentials                                      # (no skill-level stat in the potentials)
    again = c.post(f"{BASE}/cubes", json={**with_mp, "gear": GEAR, "only": ["head"]})
    assert again.headers["X-Cache"] == "HIT" and again.json()["skill_level_pricing"] == "unlimited_mp"      # a cached row still carries it
    # (Total MP is required in the app: a request without one is filled with the placeholder default, so the field is there too; the engine says None for a character without a Total MP, tests/golden/test_mp_pressure.py)
    blank = body(None)
    assert c.post(f"{BASE}/equipment-compare", json={**blank, **EQ}).json()["skill_level_pricing"] == "unlimited_mp"


def test_an_equipment_skill_level_line_does_not_depend_on_the_total_mp():
    """Hero (no Element Amplification: the carried-plan MP pricing) at a tiny and a generous pool: the +6 All Skills line is the same damage-only number (Average mode: closed form; a Timeline fight is
    in tests/golden/test_mp_pressure.py)."""
    c = TestClient(make_app())
    pct = [c.post(f"{BASE}/equipment-compare", json={**body(mp), **EQ}).json()["new"]["pct"] for mp in (1500, 9000, None)]
    assert pct[0] > 0 and abs(pct[0] / pct[2] - 1) < 1e-9 and abs(pct[1] / pct[2] - 1) < 1e-9, pct
