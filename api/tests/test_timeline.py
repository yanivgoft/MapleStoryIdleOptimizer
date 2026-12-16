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
    assert trace["proc_target"] == "breakthrough"
    assert all(v > 0 for v in trace["expected_procs"]["METEOR_PROC"].values())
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


def test_automatic_mp_potion_is_optional():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    def compute(level):
        result = client.post("/api/classes/fp_mage/compute", json=dict(
            level=200, content_type="Chapter Boss", timeline_mode="Buffs first",
            timeline_mp=1000, timeline_potion=level, timeline_step=9, timeline_threshold=80))
        assert result.status_code == 200
        return result.json()["timeline"]
    off, on = compute(0), compute(30)
    assert not off["potions"]
    assert on["mp_spent"] > off["mp_spent"]
    assert all(0 < amount <= 1000 for _, amount in on["potions"])
    assert all(b[0] - a[0] >= 12000 for a, b in zip(on["potions"], on["potions"][1:]))


def test_short_shield_can_expire_before_peach():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    def dispels(seconds):
        response = client.post("/api/classes/fp_mage/compute", json=dict(
            level=200, content_type="Chapter Boss", chapter_stage="31", timeline_mode="Buffs first",
            timeline_shield=seconds, artifacts=[dict(key="peach_tree", star=0)]))
        assert response.status_code == 200
        return response.json()["timeline"]["peach"]["dispels"]
    assert dispels(1)
    assert not dispels(.001)
    assert dispels(0)


def test_companion_artifact_clocks_share_the_extended_window():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    result = client.post("/api/classes/fp_mage/compute", json=dict(
        level=200, content_type="Breakthrough", chapter_stage="39-2", timeline_mode="Buffs first",
        attack_speed=57.3, companion_choice="Blaze Wizard", companion_level=4, timeline_summon=6,
        companion_summon_time_increase_pct=40, artifacts=[dict(key=k, star=5) for k in (
            "flaming_lava", "shiny_watch", "horn_flute", "peach_tree", "silver_pendant")]))
    assert result.status_code == 200
    t = result.json()["timeline"]
    assert t["horn_window"] == [6000, 42140]
    assert t["watch_stacks"] == [[6000 + n * 3000, n] for n in range(1, 11)]
    assert [t["lava"][k] for k in ("buff", "debuff", "shield")] == [8, 16, 120]
    assert t["lava"]["shield_kind"] is None
    assert [at for _, at, _, _ in t["stun_events"]] == [20014, 23460, 38519, 39540]
