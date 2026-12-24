"""POST /api/classes/{id}/cubes/prepare (2026-12-21): the heavy first step of a cube Calculate as an NDJSON stream with progress; the /cubes requests after it find the pricing cached."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from api import registry
from api.main import create_app
from api.settings import Settings
from api.tests._unsupported import unsupported_class

CASE = {"content_type": "World Boss", "companion_choice": "Blaze Wizard", "companion_level": 10}
PREPARE = "/api/classes/hero/cubes/prepare"
CUBES = "/api/classes/hero/cubes"
GEAR = [{"slot": "head", "potential_type": "Potential", "rarity": "epic", "pity": 12, "lines": [{"stat": "Damage %", "value": 12}, {"stat": "Critical Rate %", "value": 3}]},
        {"slot": "ring", "potential_type": "Potential", "rarity": "legendary", "pity": 100, "lines": [{"stat": "Final Damage %", "value": 6}]}]


def make_client(**kw):
    for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute"):
        kw.setdefault(k, 0)
    return TestClient(create_app(Settings(**kw)))


def lines(r):
    return [json.loads(x) for x in r.text.splitlines() if x.strip()]


def test_prepare_streams_progress_then_the_chunks_find_the_pricing_cached():
    c = make_client()
    service = c.app.state.pricing
    r = c.post(PREPARE, json={**CASE, "gear": GEAR})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson") and "no-transform" in r.headers["cache-control"]
    ev = lines(r)
    kinds = [e["event"] for e in ev]
    assert kinds[0] == "plan" and kinds[1] == "base" and kinds[-1] == "done"
    assert ev[0]["parts"] == ["stats"] and ev[0]["total"] == kinds.count("row") and 3 <= ev[0]["total"] <= 9        # the stat rows the pricing reads are the progress (the light rows: test_cubes_light.py; the whole table is 29)
    assert kinds.index("stage") > max(i for i, k in enumerate(kinds) if k == "row")             # then the pricing model is built (a stage line, no rows)
    assert [e["stage"] for e in ev if e["event"] == "stage"] == ["pricing"] and ev[-1]["cached"] is False
    assert service.pricing_builds == 1
    # the chunks are quick now: no second build, and the rows are those of a call without any prepare
    first = c.post(CUBES, json={**CASE, "gear": GEAR, "only": ["head"]})
    assert first.status_code == 200 and service.pricing_builds == 1
    again = lines(c.post(PREPARE, json={**CASE, "gear": GEAR}))
    assert [e["event"] for e in again] == ["done"] and again[0]["cached"] is True and service.pricing_builds == 1
    plain = make_client().post(CUBES, json={**CASE, "gear": GEAR, "only": ["head"]})
    assert plain.json()["rows"] == first.json()["rows"] and plain.json()["baseline_total"] == first.json()["baseline_total"]


def test_the_gears_max_mp_lines_belong_to_the_pricing_key():
    c = make_client()
    lines(c.post(PREPARE, json={**CASE, "gear": GEAR}))
    mp_gear = GEAR + [{"slot": "gloves", "potential_type": "Potential", "rarity": "epic", "pity": 0, "lines": [{"stat": "Max MP %", "value": 6}]}]
    again = lines(c.post(PREPARE, json={**CASE, "gear": mp_gear}))
    assert again[-1]["event"] == "done" and again[-1]["cached"] is False                         # another pricing: Total MP is the base MP x (1 + this %)


def test_validation_501_404_and_the_limit_bucket(monkeypatch):
    c = make_client()
    bad = c.post(PREPARE, json={**CASE, "gear": [{"slot": "nope"}]})
    assert bad.status_code == 422 and bad.headers["content-type"] == "application/json" and bad.json()["errors"]
    assert c.post(PREPARE, json={"level": 0}).status_code == 422
    cid = unsupported_class(monkeypatch)
    r = c.post(f"/api/classes/{cid}/cubes/prepare", json={})
    assert r.status_code == 501
    assert c.post("/api/classes/nope/cubes/prepare", json={}).status_code == 404
    # counted with the stat values (one call of the same cost), not with the cube rows
    limited = make_client(rate_limit_sens_per_minute=1, rate_limit_cubes_per_minute=0)
    assert limited.post(PREPARE, json={**CASE, "gear": GEAR[:1]}).status_code == 200
    assert limited.post(PREPARE, json={**CASE, "gear": GEAR[:1]}).status_code == 429
    assert limited.post(CUBES, json={**CASE, "gear": GEAR[:1], "only": ["head"]}).status_code == 200


def test_a_failure_is_an_error_event(monkeypatch):
    c = make_client()

    def boom(self, inputs, which=None, companion_level=None, stat_keys=None):
        raise RuntimeError("secret internals")
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", boom)
    r = c.post(PREPARE, json={**CASE, "gear": GEAR[:1]})
    ev = lines(r)
    assert ev[-1] == {"event": "error", "status": 500, "detail": "computation failed for these inputs"} and "secret" not in r.text


def test_prepare_timeout_text_names_the_prices(monkeypatch):
    c = make_client(sens_timeout_s=1, sens_stream_ping_s=1)

    def slow(self, inputs, which=None, companion_level=None, stat_keys=None):
        def gen():
            yield (None, "plan", {"parts": ["stats"], "items": {"stats": []}, "total": 0, "cost": 0.0})
            time.sleep(2.2)
            yield (None, "done", {"done": 0, "total": 0, "cost_done": 0.0, "cost_total": 0.0, "t": 0.0})
        return gen()
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", slow)
    ev = lines(c.post(PREPARE, json={**CASE, "gear": GEAR[:1]}))
    assert ev[-1] == {"event": "error", "status": 504, "detail": "cube prices took longer than 1 s; try again"}
    time.sleep(1.5)
