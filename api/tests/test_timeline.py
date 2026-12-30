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
    profile = dict(old, timeline_mode="Buffs first")
    result = client.post(root + "compute", json=profile)
    assert result.status_code == 200, result.text[:250]
    trace = result.json()["timeline"]
    assert trace["proc_target"] == "breakthrough"
    assert all(v > 0 for v in trace["expected_procs"]["METEOR_PROC"].values())
    # The boss arrives at 20 s. Holding the opening Breath
    # puts two later hits inside the boss phase alongside both Blaze Wizard stuns.
    assert trace["end_ms"] == 42140
    # (re-pinned 2026-12-22 for the placement pipeline: Poison Breath's stun now lands 0.6 s after the boss arrives, the second one overlaps the companion's, and the cast order is searched)
    # (re-derived 2026-12-23 on the Codex branch (documented rule, docs/combat/breakthrough.md "Rotation selection and limits"): this preset (flat attack 50,000, Lv 200) removes ~5e-10 of the stage's HP in the
    # replay, so no plan kills or clears anything and ``rush_replay.fastest_clear`` ranks the candidates by (kills, -escapes, normal HP removed, boss HP removed).  The compact opener WITH the later optimized
    # holds (17 entries) dominates the weighted winner on both HP measures (boss +2.7 %, normal +1.6 %) and wins; it casts Poison Breath at 1.7 s (stun on the boss at 20.135 s, the second at 38.58 s)
    # and carries no priority order, so the Cast Planner has no searched order to show)
    # (re-derived 2026-12-24 for the survivors-first replay rules: the replay's clear rule now picks a plan whose Breaths stun the boss at 20.78 s and 39.23 s)
    # (re-derived 2026-12-24 for the constant MP potion rule - the potion is no longer searched per plan, so the placement search ends at another 11-note plan: the Breaths stun at 20.761 s / 39.206 s
    # instead of 20.78 s / 39.23 s, Magic Guard is cast twice and Infinity / Ifrit are placed; the companion's stuns, the snapshot speed and the ally impacts below are unchanged)
    assert trace["stun_events"] == [["Player", 20761, 705, 1], ["Companion", 23085, 2115, 1], ["Player", 39206, 705, 1], ["Companion", 39401, 2115, 1]]
    # (re-derived 2026-12-24 for the goal weights: this weak preset (flat attack 50,000) reaches no goal in the replay, so its Breakthrough weights are Equal (progress 5 % / 5 %) instead of the old default
    # emphasis (60 % normal); and again for the survivors-first replay rules, whose clear rule picks this 11-note plan: the Breaths stun at 20.78 s / 39.23 s, the snapshot speed and the ally impacts below unchanged)
    assert [p["name"] for p in trace["placement"]] == ["Poison Breath", "Magic Guard", "Magic Guard", "Infinity", "Creeping Toxin", "Ifrit", "Meditation", "Poison Mist", "Meteor Shower",
                                                       "Meteor Shower", "Flame Haze"] and all(p["natural_ms"] < p["start_ms"] for p in trace["placement"])
    assert not trace.get("cast_order")
    assert trace["snapshot_speed"] == 70.4634      # 57.3 typed + MP Eater's +7 % (MP is full) + Nimble Feet
    assert [t for skill, t in trace["ally_impacts"] if skill == 815430] == [7004, 23085, 39401]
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
        return result.json()
    placeholder = compute(0)                                     # 0 / blank = not entered: the placeholder pool, never unlimited MP (owner, 2026-12-17)
    assert any("placeholder" in n for n in placeholder["notes"])
    assert placeholder["timeline"]["mp_spent"] == compute(30000)["timeline"]["mp_spent"] and "notes" not in compute(30000)
    assert compute(None)["notes"] == placeholder["notes"]
    limited = compute(3000)["timeline"]
    assert limited["potions"]                                    # the potion is used automatically and restores to full
    assert all(0 < amount <= 3000 for _, amount in limited["potions"])
    assert all(b[0] - a[0] >= 12000 for a, b in zip(limited["potions"], limited["potions"][1:]))
    assert limited["mp_spent"] < placeholder["timeline"]["mp_spent"]        # a small pool funds fewer casts than the placeholder pool
    assert client.post("/api/classes/fp_mage/compute", json=dict(level=200, content_type="Chapter Boss", total_mp=-5)).status_code == 422


def test_removed_inputs_are_ignored_silently():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    root = "/api/classes/fp_mage/"
    keys = {f["key"] for f in client.get(root + "schema").json()["fields"] if not f.get("hidden")}
    for gone in ("rush_walk", "icy_mp", "timeline_summon", "timeline_shield"):
        assert gone not in keys
    base = dict(level=200, content_type="Breakthrough", chapter_stage="39-2", attack_speed=57.3, companion_choice="Blaze Wizard", companion_level=4,
                total_mp=20000, artifacts=[dict(key="icy_soul_rock", star=5), dict(key="peach_tree", star=0)])
    stale = dict(base, rush_walk=12, icy_mp="Below 50%", timeline_summon=28, timeline_shield=3)
    a, b = client.post(root + "compute", json=base), client.post(root + "compute", json=stale)
    assert a.status_code == b.status_code == 200, b.text[:250]
    assert a.json() == b.json()                                  # a saved profile that still has them gives the same result
    t = a.json()["timeline"]
    assert t["boss_ms"] == 20000 and t["end_ms"] >= 36500        # the 1 s walk-in: 19 s spawn + 1 s


def test_companion_artifact_clocks_share_the_extended_window():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    result = client.post("/api/classes/fp_mage/compute", json=dict(
        level=200, content_type="Breakthrough", chapter_stage="39-2", timeline_mode="Buffs first",
        attack_speed=57.3, companion_choice="Blaze Wizard", companion_level=4,
        companion_summon_time_increase_pct=40, artifacts=[dict(key=k, star=5) for k in (
            "flaming_lava", "shiny_watch", "horn_flute", "peach_tree", "silver_pendant")]))
    assert result.status_code == 200
    t = result.json()["timeline"]
    # (the plan of 2026-12-17, see test_timeline_and_saved_profile; this artifact set re-plans: the window and the two boss stuns below are those of its plan)
    assert t["horn_window"] == [6000, 42140]                              # (the extended window: both Breaths stun the boss, E doubles, the third Maelstrom exists)
    assert t["watch_stacks"] == [[6000 + n * 3000, n] for n in range(1, 11)]
    assert [t["lava"][k] for k in ("buff", "debuff", "shield")] == [8, 16, 120]
    assert t["lava"]["shield_kind"] is None
    # The artifact preset changes both Breath holds. The companion still
    # snapshots at 6 s and both of its boss stuns keep their original times.
    assert [(source, at) for source, at, _, _ in t["stun_events"]] == [
        ("Player", 20211), ("Companion", 23085), ("Player", 38955), ("Companion", 39401)]


def test_the_hidden_placement_inputs_are_never_accepted_from_a_client():
    client = TestClient(create_app(Settings(rate_limit_per_minute=0)))
    for key, value in (("timeline_seed", [[52030, 0, 5000, "x"]]), ("timeline_hold", [[52030, 0, 5000, "x"]]), ("timeline_potion", 40),
                       ("_music_box_trace", []), ("_shield_trace", []), ("_bishop_hp", 90),
                       ("_bishop", []), ("_support_start", 1), ("_support_haste", []), ("_support_probe", True), ("_goal", [0.3, None, None, None])):
        response = client.post("/api/classes/fp_mage/compute", json=dict(level=200, content_type="Breakthrough", timeline_mode="Timeline", **{key: value}))
        assert response.status_code == 422 and any(e["field"] == key for e in response.json()["errors"]), key
