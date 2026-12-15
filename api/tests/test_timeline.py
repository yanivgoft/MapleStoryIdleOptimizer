from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings


def test_timeline_and_saved_profile():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    root = "/api/classes/fp_mage/"
    old = dict(level=200, content_type="Breakthrough", chapter_stage="39-2", flat_attack=50000,
               flat_int=5000, attack_speed=57.3, companion_choice="Blaze Wizard", companion_level=4,
               companion_summon_time_increase_pct=40, skill_cooldown_decrease=0)
    baseline = client.post(root + "compute", json=old)
    assert baseline.status_code == 200 and "timeline" not in baseline.json()
    profile = dict(old, timeline_mode="Buffs first", timeline_summon=6)
    result = client.post(root + "compute", json=profile)
    assert result.status_code == 200, result.text[:250]
    trace = result.json()["timeline"]
    assert trace["end_ms"] == 42140
    assert trace["stun_events"] == [
        ["Player", 20014, 705, 1], ["Companion", 23460, 2115, 1],
        ["Player", 38519, 705, 1], ["Companion", 39540, 2115, 1],
    ]
    assert trace["snapshot_speed"] == 66.57
    assert [t for skill, t in trace["ally_impacts"] if skill == 815430] == [7020, 23460, 39540]
    response = client.post(root + "equipment-compare", json=dict(profile, current={}, new={
        "lines": [{"stat": "Attack Speed %", "value": 10}]}))
    assert response.status_code == 200, response.text[:250]
    assert response.json()["timeline"]
    assert response.json()["current"]["total_gain"] == 0
