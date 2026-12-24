"""Chapter Breakthrough: the boss / normal weights come from the goal progress (engine/common/goals.py), the Boss/Normal Emphasis no longer applies to it (owner, 2026-12-23).

Old saved profiles, API clients and Excel imports still send ``boss_normal_weight_choice`` for Breakthrough: it is accepted and IGNORED (the field is simply not applicable to that content
type, like every field that does not apply: the validator forces it to None); Hero Dungeon keeps it.
"""
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings

ROOT = "/api/classes/fp_mage/"


def client():
    return TestClient(create_app(Settings(rate_limit_per_minute=0)))


def test_the_schema_offers_the_emphasis_to_hero_dungeon_only():
    schema = client().get(ROOT + "schema").json()
    field = next(f for f in schema["fields"] if f["key"] == "boss_normal_weight_choice")
    assert field["applicable"] == ["Hero Dungeon"]
    assert "Hero Dungeon" in field["help"] and "Breakthrough" in field["help"]
    defaults = client().get(ROOT + "defaults", params={"content_type": "Breakthrough"}).json()
    assert defaults["boss_normal_weight_choice"] is None


def test_the_emphasis_is_accepted_and_ignored_for_breakthrough_and_honoured_for_hero_dungeon():
    c = client()
    base = dict(level=200, content_type="Breakthrough", chapter_stage="28-9", timeline_mode="Average", total_mp=19349)
    seen = []
    for choice in (None, "More Normal", "More Boss", "Whatever"):            # (an old client may send anything: not applicable -> forced to None, not validated)
        body = dict(base, **({} if choice is None else {"boss_normal_weight_choice": choice}))
        r = c.post(ROOT + "compute", json=body)
        assert r.status_code == 200, (choice, r.text[:200])
        seen.append(r.json()["weights"])
    assert all(w == seen[0] for w in seen), seen
    assert seen[0] == {"boss": 0.5, "normal": 0.5}                               # Average mode has no replay: Equal, and the notes say so
    notes = c.post(ROOT + "compute", json=base).json()["notes"]
    assert any("Equal (50 % / 50 %)" in n and "timeline is off" in n for n in notes), notes
    for choice, normal in (("More Normal", 0.7), ("Equal", 0.5), ("More Boss", 0.3)):
        r = c.post(ROOT + "compute", json=dict(level=200, content_type="Hero Dungeon", timeline_mode="Average", total_mp=19349, boss_normal_weight_choice=choice))
        assert r.status_code == 200 and abs(r.json()["weights"]["normal"] - normal) < 1e-12, (choice, r.text[:200])
        assert "goals" not in r.json()
    bad = c.post(ROOT + "compute", json=dict(level=200, content_type="Hero Dungeon", boss_normal_weight_choice="Nonsense"))
    assert bad.status_code == 422                                               # (where it applies, a wrong value is still an error)
    typo = c.post(ROOT + "compute", json=dict(base, boss_normal_wieght_choice="Equal"))
    assert typo.status_code == 422                                              # (a typo is still an unknown field)


def test_a_saved_profile_of_the_old_app_computes_with_derived_weights():
    c = client()
    profile = dict(level=200, content_type="Breakthrough", chapter_stage="28-9", timeline_mode="Timeline", total_mp=19349, boss_normal_weight_choice="More Normal",
                   rush_walk=1.0, icy_mp=50, timeline_summon=6, timeline_shield=0, flat_attack=500000, flat_int=40000, attack_speed=57.3)
    r = c.post(ROOT + "compute", json=profile)
    assert r.status_code == 200, r.text[:300]
    out = r.json()
    goals = out["goals"]
    assert goals["source"] in ("replay", "equal") and goals["margin"] == 120.0
    assert abs(out["weights"]["normal"] - goals["normal_weight"]) < 1e-12 and abs(out["weights"]["boss"] - goals["boss_weight"]) < 1e-12
    assert 0 < out["weights"]["normal"] < 1
    if goals["source"] == "replay":
        assert 0 < goals["normal_progress"] <= 120.0 and 0 < goals["boss_progress"] <= 120.0
        assert not any("weights" in n for n in out.get("notes", []))
    same = c.post(ROOT + "compute", json=dict(profile, boss_normal_weight_choice="More Boss")).json()
    assert same["weights"] == out["weights"] and same["boss_dps"] == out["boss_dps"]       # whatever the old emphasis said


def test_a_stage_without_replay_data_says_so():
    r = client().post(ROOT + "compute", json=dict(level=200, content_type="Breakthrough", chapter_stage="12-3", timeline_mode="Timeline", total_mp=19349))
    assert r.status_code == 200
    out = r.json()
    assert out["weights"] == {"boss": 0.5, "normal": 0.5}
    assert out["goals"]["source"] == "equal" and out["goals"]["normal_progress"] is None
    assert any("no data for stage 12-3" in n for n in out["notes"]), out["notes"]
