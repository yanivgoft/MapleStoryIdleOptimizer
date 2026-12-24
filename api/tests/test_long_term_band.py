"""The LONG-TERM PRICING WEIGHT BAND through the API (engine/common/weight_band.py, KNOWN_GAPS "Long-term pricing weight band", owner 2026-12-24): Cubes, Equipment compare and Artifact potentials
blend the boss / normal-monster growth with the derived weight clamped into 30:70 where both phases count, and their answers say so (``weights_used``); the Stat values, the plan and
the character's own compute keep the derived weights.  The Breakthrough goal weights are forced to a known value through the derivation hook (``goals._derive``: the replay needs a 30 s
Timeline run), in the closed-form model (``timeline_mode`` Average).
"""
import pytest
from fastapi.testclient import TestClient

from api import features, registry
from api.main import create_app
from api.settings import Settings
from api.validation import validate_inputs
from engine import cubes, equipment, line_pricing, sensitivity
from engine.common import goals
from engine.common import weight_band as WB

CLASS = "hero"
BASE = f"/api/classes/{CLASS}"
BT = {"content_type": "Breakthrough", "timeline_mode": "Average", "total_mp": 9000, "chapter_stage": "39-16"}
GEAR = [{"slot": "head", "potential_type": "Potential", "rarity": "epic", "pity": 12,
         "lines": [{"stat": "Damage %", "value": 12}, {"stat": "Basic Attack Target Increase", "value": 1}, {"stat": "Critical Rate %", "value": 3}]},
        {"slot": "ring", "potential_type": "Potential", "rarity": "legendary", "pity": 100, "lines": [{"stat": "Final Damage %", "value": 6}]}]
EQ = {"current": {"attack": 1500, "lines": [{"stat": "Damage %", "value": 14}, {"stat": "Boss Monster Damage %", "value": 20}]},
      "new": {"attack": 2200, "lines": [{"stat": "Normal Monster Damage %", "value": 20}, {"stat": "Final Damage %", "value": 6}]}}
POT = {"potentials": {"book_of_ancient": {"star": 5, "lines": [{"rarity": "Legendary", "stat": "Damage %"}]},
                      "hexagon_necklace": {"star": 5, "lines": [{"rarity": "Legendary", "stat": "Boss Monster Damage %"}, {"rarity": "Epic", "stat": "Normal Monster Damage %"}]}}}


def make_app(**kw):
    for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute"):
        kw.setdefault(k, 0)
    return create_app(Settings(**kw))


@pytest.fixture
def force_weight(monkeypatch):
    """``force_weight(w)``: every Breakthrough character derives the normal-monster weight ``w`` (the derivation memo is cleared around it)."""
    def set_weight(w):
        goals._CACHE.clear()
        monkeypatch.setattr(goals, "_derive", lambda build, inputs: goals.Goal(w, 1.1, 0.7, None))
    yield set_weight
    goals._CACHE.clear()


def answers(client, body):
    return dict(
        compute=client.post(f"{BASE}/compute", json=body).json(),
        cubes=client.post(f"{BASE}/cubes", json={**body, "gear": GEAR, "only": ["head", "ring"]}).json(),
        equipment=client.post(f"{BASE}/equipment-compare", json={**body, **EQ}).json(),
        potentials=client.post(f"{BASE}/artifact-potentials", json={**body, **POT}).json())


def expect(w, clamped):
    edge = min(WB.LONG_TERM_WEIGHT_BAND[1], max(WB.LONG_TERM_WEIGHT_BAND[0], w)) if clamped else w
    return {"boss": 1 - edge, "normal": edge, "clamped": clamped, "derived": {"boss": 1 - w, "normal": w}, "band": list(WB.LONG_TERM_WEIGHT_BAND)}


@pytest.mark.parametrize("w, clamped", [(0.04, True), (0.96, True), (0.5, False), (0.3, False), (0.7, False)])
def test_the_three_tabs_say_which_weights_they_blended_with(force_weight, w, clamped):
    force_weight(w)
    c = TestClient(make_app())
    out = answers(c, BT)
    assert out["compute"]["weights"] == {"boss": 1 - w, "normal": w}                       # the character itself keeps the derived weights
    for tab in ("cubes", "equipment", "potentials"):
        assert out[tab]["weights_used"] == expect(w, clamped), tab
    # a cached cube row (second call: nothing is computed) still carries it
    again = c.post(f"{BASE}/cubes", json={**BT, "gear": GEAR, "only": ["head"]})
    assert again.headers["X-Cache"] == "HIT" and again.json()["weights_used"] == expect(w, clamped)


@pytest.mark.parametrize("content, normal", [("World Boss", 0.0), ("Chapter Hunt", 1.0), ("Enhancement Dungeon", 0.0)])
def test_a_single_branch_content_is_never_clamped(content, normal):
    c = TestClient(make_app())
    out = answers(c, {"content_type": content, "timeline_mode": "Average", "total_mp": 9000})
    for tab in ("cubes", "equipment", "potentials"):
        assert out[tab]["weights_used"] == expect(normal, False), tab


def test_hero_dungeon_choices_are_inside_the_band():
    c = TestClient(make_app())
    for choice, w in (("More Boss", 0.3), ("A Little More Boss", 0.4), ("Equal", 0.5), ("A Little More Normal", 0.6), ("More Normal", 0.7)):
        r = c.post(f"{BASE}/equipment-compare", json={"content_type": "Hero Dungeon", "boss_normal_weight_choice": choice, "timeline_mode": "Average", "total_mp": 9000, **EQ}).json()
        assert r["weights_used"] == expect(w, False), choice


def test_the_answers_equal_the_engine_at_the_band_and_the_character_is_not_the_bands(force_weight):
    """The API's numbers are what the engine's long-term pricing gives; the potentials' baseline is the band's blend of the two branch DPS, the compute's own numbers stay the derived ones."""
    force_weight(0.04)
    c = TestClient(make_app())
    out = answers(c, BT)
    entry = registry.discover()[CLASS]
    clean, errors = validate_inputs(entry.schema, entry.defaults, BT)
    assert not errors
    cur, new = features.validate_equipment_extras(EQ)[0]
    want = line_pricing.equipment_exact(entry.module, dict(clean), cur, new, features._map(CLASS, "equipment") or equipment.STAT_TO_SWEEP_KEY)
    assert out["equipment"]["delta_pct"] == pytest.approx(want["delta_pct"], rel=1e-9) and out["equipment"]["new"]["pct"] == pytest.approx(want["new"]["pct"], rel=1e-9)
    comp = out["compute"]
    assert comp["total_dps"] == pytest.approx(0.96 * comp["boss_dps"] + 0.04 * comp["normal_dps"], rel=1e-9)                  # (the character: the derived blend)
    # the potentials read the TIME-WEIGHTED growth at the band's weights (2026-12-24, tests/golden/test_potentials_weighted.py: by hand from two plain compute runs); their unit is the character's own Total
    assert out["potentials"]["baseline_total"] == pytest.approx(comp["total_dps"], rel=1e-9)
    typed = dict(BT, damage=clean["damage"] + 14.0)                                                                           # Book of Ancient's Legendary Damage % line = +14
    more = c.post(f"{BASE}/compute", json=typed).json()
    growth = 0.7 * more["boss_dps"] / comp["boss_dps"] + 0.3 * more["normal_dps"] / comp["normal_dps"] - 1.0
    line = next(r for r in out["potentials"]["rows"] if r["key"] == "book_of_ancient")["lines"][0]
    assert line["gain_pct"] == pytest.approx(growth * 100, rel=1e-9) and line["gain"] == pytest.approx(growth * comp["total_dps"], rel=1e-9)


def test_inside_the_band_the_potentials_keep_the_characters_own_total(force_weight):
    force_weight(0.5)
    c = TestClient(make_app())
    pots = c.post(f"{BASE}/artifact-potentials", json={**BT, **POT}).json()
    assert pots["baseline_total"] == c.post(f"{BASE}/compute", json=BT).json()["total_dps"] and pots["weights_used"]["clamped"] is False


def test_the_stat_values_keep_the_derived_weights(force_weight):
    """The Stat values table is the 'what to improve NOW' view: its rows are blended with the derived weight whatever the cube tab does."""
    force_weight(0.04)
    c = TestClient(make_app())
    r = c.post(f"{BASE}/sensitivity", json={**BT, "which": ["stats"]}).json()
    stats = r["stats"]
    assert stats["normal_weight"] == pytest.approx(0.04, abs=1e-12)
    assert "weights_used" not in r and "weights_used" not in stats
    for row in stats["rows"]:
        w = stats["normal_weight"]
        assert row["dps_gain"] == pytest.approx(stats["baseline_total"] * ((1 - w) * row["boss_ratio"] + w * row["normal_ratio"] - 1), rel=1e-9, abs=1e-6), row["key"]


def test_a_hint_carries_the_long_term_rates_and_the_seeded_pricing_equals_the_built_one(force_weight):
    """Another instance that takes over a signed hint prices the cubes from the hint's LONG-TERM rates: the same rows as the instance that built them."""
    force_weight(0.04)
    a = TestClient(make_app(pool_secret="s3cret"))
    first = a.post(f"{BASE}/cubes", json={**BT, "gear": GEAR, "only": ["head", "ring"]}).json()
    eq = a.post(f"{BASE}/equipment-compare", json={**BT, **EQ}).json()
    hint = eq["pool"]
    assert set(hint["ctx"]["rates"]) == set(hint["ctx"]["rates_long_term"]) and hint["ctx"]["rates"] != hint["ctx"]["rates_long_term"]
    assert hint["ctx"]["normal_weight"] == pytest.approx(0.04)
    b = TestClient(make_app(pool_secret="s3cret"))
    second = b.post(f"{BASE}/cubes", json={**BT, "gear": GEAR, "only": ["head", "ring"], "pool_hint": hint}).json()
    assert b.app.state.pricing.hints_seeded >= 1 and b.app.state.pool.started == 0
    assert second["rows"] == first["rows"] and second["weights_used"] == first["weights_used"] == expect(0.04, True)
