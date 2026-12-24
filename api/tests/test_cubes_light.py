"""The Cubes pricing builds only the stat rows it reads (2026-12-24, owner: "cube pricing still takes very long"; KNOWN_GAPS "Cube pricing speed"): ``PricingService.light_events`` / ``prices_from``.

* ``/cubes/prepare`` without anybody having the character's whole Stat values table makes a handful of rows (a plan of that size, no pool flight), and the rows of ``/cubes`` are byte-equal to the ones
  made from the whole table (``features.LIGHT_STATS = False``);
* a running or finished pool flight (the Stat values tab, Equipment compare) is FOLLOWED, nothing extra is built; a context seeded by a verified hint wins as before;
* the cache is keyed by the character (the pool's key: class + cleaned inputs without the tab-only keys, plan hint included) and the gear's Max MP % total, bounded and TTL-limited; two plans / two
  Max MP totals / two characters never share an entry (the tab-only keys are the pool's ``NON_MODEL_KEYS``: ``tests/golden/test_pool_memo.py``).
"""
import json

import pytest
from fastapi.testclient import TestClient

from api import features
from api.main import create_app
from api.settings import Settings

CASE = {"content_type": "Chapter Boss", "chapter_stage": "30-1", "companion_choice": "Blaze Wizard", "companion_level": 10, "total_mp": 9000, "level": 120,
        "flat_attack": 120000, "attack_pct": 900, "crit_rate": 70, "crit_damage": 150, "boss_damage": 30, "damage": 20, "skill_lvl_all": 10}
PREPARE = "/api/classes/fp_mage/cubes/prepare"
CUBES = "/api/classes/fp_mage/cubes"
STATS = "/api/classes/fp_mage/sensitivity?stream=1"
GEAR = [{"slot": "head", "potential_type": "Potential", "rarity": "epic", "pity": 12, "lines": [{"stat": "Damage %", "value": 12}, {"stat": "Critical Rate %", "value": 3}]},
        {"slot": "ring", "potential_type": "Potential", "rarity": "legendary", "pity": 100, "lines": [{"stat": "Final Damage %", "value": 6}, {"stat": "All Skill Level", "value": 5}]}]


def make_client(**kw):
    for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute"):
        kw.setdefault(k, 0)
    return TestClient(create_app(Settings(**kw)))


def lines(r):
    return [json.loads(x) for x in r.text.splitlines() if x.strip()]


def rows_of(c, case=CASE, gear=GEAR, only=("head",)):
    r = c.post(CUBES, json={**case, "gear": gear, "only": list(only)})
    assert r.status_code == 200, r.text[:300]
    return r.json()


def test_prepare_makes_only_the_needed_rows_and_no_pool_flight():
    c = make_client()
    service, pool = c.app.state.pricing, c.app.state.pool
    ev = lines(c.post(PREPARE, json={**CASE, "gear": GEAR}))
    kinds = [e["event"] for e in ev]
    assert kinds[0] == "plan" and kinds[1] == "base" and kinds[-1] == "done" and "stage" in kinds
    needed = [i["key"] for i in ev[0]["items"]["stats"]]
    assert ev[0]["total"] == len(needed) == kinds.count("row") and 3 <= len(needed) <= 9                        # (29 rows in the whole table)
    assert not {"skill_lvl_4th", "mp_flat", "mp_pct_equips", "skill_cooldown_decrease", "attack_speed"} & set(needed)
    assert service.light_builds == 1 and pool.started == 0 and len(pool) == 0 and service.pricing_builds == 1
    assert ev[-1]["cached"] is False
    again = lines(c.post(PREPARE, json={**CASE, "gear": GEAR}))
    assert [e["event"] for e in again] == ["done"] and again[0]["cached"] is True and service.light_builds == 1
    # the chunk requests find everything: no further build
    rows_of(c)
    assert service.light_builds == 1 and service.pricing_builds == 1 and pool.started == 0


def test_the_rows_are_byte_equal_to_the_rows_of_the_whole_table(monkeypatch):
    light = make_client()
    a = rows_of(light, only=("head", "ring"))
    assert light.app.state.pool.started == 0
    monkeypatch.setattr(features, "LIGHT_STATS", False)
    full = make_client()
    b = rows_of(full, only=("head", "ring"))
    assert full.app.state.pool.started == 1 and full.app.state.pricing.light_builds == 0
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_a_running_or_finished_flight_is_followed_not_duplicated():
    c = make_client()
    service, pool = c.app.state.pricing, c.app.state.pool
    ev = lines(c.post(STATS, json={**CASE, "which": ["stats"]}))                      # the Stat values tab: the whole table, through the pool
    assert ev[-1]["event"] == "done" and pool.started == 1
    pre = lines(c.post(PREPARE, json={**CASE, "gear": GEAR}))
    assert pre[0]["event"] == "plan" and pre[0]["total"] > 20                          # the whole table's plan: the finished flight, followed
    assert service.light_builds == 0 and pool.started == 1
    rows_of(c)
    assert service.light_builds == 0 and pool.started == 1


def test_the_light_rows_are_keyed_by_the_character_and_the_max_mp_lines():
    c = make_client()
    service = c.app.state.pricing
    rows_of(c)
    assert service.light_builds == 1
    rows_of(c, case={**CASE, "boss_damage": 31})                                                                                   # another character
    assert service.light_builds == 2
    mp_gear = GEAR + [{"slot": "gloves", "potential_type": "Potential", "rarity": "epic", "pity": 0, "lines": [{"stat": "Max MP %", "value": 6}]}]
    rows_of(c, gear=mp_gear)                                                                                                       # another Max MP % total: the two MP rows read it
    assert service.light_builds == 3
    rows_of(c, gear=mp_gear)
    assert service.light_builds == 3


def test_the_cache_is_bounded_and_expires():
    class Clock:
        t = 0.0

        def __call__(self):
            return self.t
    clock = Clock()
    service = features.PricingService(ttl_s=10, rates_entries=2, pricing_entries=2, clock=clock)
    assert service.light.max_entries == 2
    for i in range(5):
        service.light.put(f"k{i}", {"i": i})
    assert len(service.light) <= 2
    clock.t = 11.0
    assert service.light.get("k4") is None


def test_a_pool_hint_seeded_context_still_wins():
    """A context seeded by a verified hint of this deployment is what the pricing reads (no rows are made here at all)."""
    a = make_client()
    ev = lines(a.post(STATS, json={**CASE, "which": ["stats"]}))
    hint = ev[-1].get("pool")
    if hint is None:
        pytest.skip("no hint issued (no signer secret in this environment)")
    b = make_client()
    b.app.state.signer = a.app.state.signer
    b.app.state.pricing.signer = a.app.state.signer
    r = b.post(CUBES, json={**CASE, "gear": GEAR, "only": ["head"], "pool_hint": hint})
    assert r.status_code == 200
    assert b.app.state.pricing.light_builds == 0 and b.app.state.pool.started == 0
