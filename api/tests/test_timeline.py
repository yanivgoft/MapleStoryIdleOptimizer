from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings


def test_timeline_and_saved_profile():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    root = "/api/classes/fp_mage/"
    old = dict(level=200, content_type="Breakthrough", chapter_stage="39-2", flat_attack=50000,
               flat_int=5000, attack_speed=57.3, companion_choice="Blaze Wizard", companion_level=4,
               companion_summon_time_increase_pct=40, skill_cooldown_decrease=0)
    old["timeline_mode"] = "Average"
    baseline = client.post(root + "compute", json=old)
    assert baseline.status_code == 200 and "timeline" not in baseline.json()
    profile = dict(old, timeline_mode="Buffs first", timeline_summon=6)
    result = client.post(root + "compute", json=profile)
    assert result.status_code == 200, result.text[:250]
    trace = result.json()["timeline"]
    assert trace["proc_target"] == "breakthrough"
    assert all(v > 0 for v in trace["expected_procs"]["METEOR_PROC"].values())
    # Since 2026-12-17 the scored rotation holds casts where they are worth more (engine/common/placement.py): here Poison Breath's first cast waits for 4.9 s, which drops the 19.5 s and
    # 37.5 s Breaths of the plain rotation (it ended at 42140 ms with stuns at 19523 / 23085 / 37534 / 39401; that observed plain run is pinned with ``timeline_hold=()`` in tests/golden/test_combat_audit.py)
    assert trace["end_ms"] == 39320
    assert trace["stun_events"] == [["Companion", 23085, 2115, 1], ["Player", 23608, 705, 1]]
    assert [p["name"] for p in trace["placement"]] == ["Poison Breath", "Meteor"] and trace["placement"][0]["natural_ms"] < trace["placement"][0]["start_ms"]
    assert trace["snapshot_speed"] == 70.4634      # 57.3 typed + MP Eater's +7 % (MP is full) + Nimble Feet
    assert [t for skill, t in trace["ally_impacts"] if skill == 815430] == [7004, 23085]
    response = client.post(root + "equipment-compare", json=dict(profile, current={}, new={
        "lines": [{"stat": "Attack Speed %", "value": 10}]}))
    assert response.status_code == 200, response.text[:250]
    assert response.json()["timeline"]
    assert response.json()["current"]["total_gain"] == 0


def test_mp_inputs_and_the_automatic_full_restore_potion():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    def compute(total_mp):
        result = client.post("/api/classes/fp_mage/compute", json=dict(
            level=200, content_type="Chapter Boss", timeline_mode="Timeline", total_mp=total_mp, mp_regen=5))
        assert result.status_code == 200
        return result.json()["timeline"]
    free, limited = compute(0), compute(3000)
    assert not free["potions"] and not free["mp_spent"] == 0
    assert limited["potions"]                                    # the potion is used automatically and restores to full
    assert all(0 < amount <= 3000 for _, amount in limited["potions"])
    assert all(b[0] - a[0] >= 12000 for a, b in zip(limited["potions"], limited["potions"][1:]))
    assert limited["mp_spent"] < free["mp_spent"]                # a small pool funds fewer casts than unlimited MP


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
    # (the plan of 2026-12-17, see test_timeline_and_saved_profile: the plain run's window was [6000, 42140] with stuns at 19523 / 23085 / 37534 / 39401)
    assert t["horn_window"] == [6000, 39320]
    assert t["watch_stacks"] == [[6000 + n * 3000, n] for n in range(1, 11)]
    assert [t["lava"][k] for k in ("buff", "debuff", "shield")] == [8, 16, 120]
    assert t["lava"]["shield_kind"] is None
    assert [at for _, at, _, _ in t["stun_events"]] == [23085, 24846]
