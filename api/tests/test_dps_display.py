"""The DPS display rule (owner, 2026-12-23): the app shows the boss DPS and the normal-monster DPS separately, never the dollar blend ``total_dps``.  The API keeps every field and adds
two optional ones that tell the client what to show: ``weights`` (which branches count) and ``timeline.plan_vs_plain`` (what the shown cast plan buys over casting everything on cooldown).
Nothing the API itself says to a user mentions a "Total DPS"."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import validation
from api.main import create_app
from api.settings import Settings

CONTENTS = {
    "Chapter Boss": (1.0, 0.0), "Weapon Dungeon": (1.0, 0.0), "Enhancement Dungeon": (1.0, 0.0), "World Boss": (1.0, 0.0), "PvP": (1.0, 0.0),
    "EXP Dungeon": (0.0, 1.0), "Equipment Dungeon": (0.0, 1.0), "Chapter Hunt": (0.0, 1.0),
}
EMPHASIS = {"More Normal": 0.7, "A Little More Normal": 0.6, "Equal": 0.5, "A Little More Boss": 0.4, "More Boss": 0.3}


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(Settings(rate_limit_per_minute=0)))


def compute(client, cls="hero", **body):
    r = client.post(f"/api/classes/{cls}/compute", json=dict(level=140, flat_attack=250000, total_mp=100000, **body))
    assert r.status_code == 200, r.text[:300]
    return r.json()


@pytest.mark.parametrize("content", sorted(CONTENTS))
def test_weights_of_single_branch_contents(client, content):
    r = compute(client, content_type=content, timeline_mode="Average")
    assert (r["weights"]["boss"], r["weights"]["normal"]) == CONTENTS[content]
    assert r["weights"]["normal"] == r["derived"]["normal_weight"]
    assert r["derived"]["monster_type"] == ("pvp" if content == "PvP" else "boss" if CONTENTS[content][0] else "normal")


def test_weights_of_hero_dungeon_follow_the_emphasis(client):
    for choice, normal in EMPHASIS.items():
        r = compute(client, content_type="Hero Dungeon", boss_normal_weight_choice=choice, timeline_mode="Average")
        assert r["weights"] == {"boss": pytest.approx(1 - normal), "normal": normal}
        assert 0 < r["weights"]["normal"] < 1
        # (the dollar blend the app no longer shows is exactly the weighted sum of the two branches)
        assert r["total_dps"] == pytest.approx(r["weights"]["boss"] * r["boss_dps"] + r["weights"]["normal"] * r["normal_dps"], rel=1e-9)


def test_weights_of_breakthrough_are_derived_and_ignore_the_emphasis(client):
    """Chapter Breakthrough (owner, 2026-12-23): the weights come from the goal progress of the baseline (Average mode: no replay, Equal), the old emphasis is accepted and ignored."""
    seen = set()
    for choice in EMPHASIS:
        r = compute(client, content_type="Breakthrough", boss_normal_weight_choice=choice, timeline_mode="Average")
        seen.add((r["weights"]["boss"], r["weights"]["normal"]))
        assert 0 < r["weights"]["normal"] < 1
        assert r["total_dps"] == pytest.approx(r["weights"]["boss"] * r["boss_dps"] + r["weights"]["normal"] * r["normal_dps"], rel=1e-9)
    assert seen == {(0.5, 0.5)}


def test_weights_in_every_class(client):
    for c in client.get("/api/classes").json()["classes"]:
        r = compute(client, c["id"], content_type="Breakthrough", timeline_mode="Average")
        assert r["weights"]["boss"] + r["weights"]["normal"] == pytest.approx(1) and 0 < r["weights"]["normal"] < 1, c["id"]


def test_plan_vs_plain_of_a_timed_fight(client):
    r = compute(client, content_type="Breakthrough", companion_choice="Blaze Wizard", companion_level=10, timeline_mode="Timeline")
    plan = r["timeline"]["plan_vs_plain"]
    assert set(plan) == {"boss_pct", "normal_pct"}
    assert all(isinstance(v, float) for v in plan.values())
    # the same number the engine gives for the same cleaned inputs
    entry = client.app.state.classes["hero"]
    clean, errors = validation.validate_inputs(entry.schema, entry.defaults, dict(level=140, flat_attack=250000, total_mp=100000, content_type="Breakthrough",
                                                                                     companion_choice="Blaze Wizard", companion_level=10, timeline_mode="Timeline"))
    assert not errors
    assert entry.compute(clean)["timeline"]["plan_vs_plain"] == plan
    # a plan that moves casts is what it measures: the held casts are listed next to it
    assert r["timeline"].get("placement") or r["timeline"].get("cast_order")


def test_plan_vs_plain_is_absent_without_a_plan(client):
    assert "timeline" not in compute(client, content_type="Breakthrough", timeline_mode="Average")           # Average mode
    assert "plan_vs_plain" not in (compute(client, content_type="Chapter Hunt", timeline_mode="Timeline").get("timeline") or {})   # continuous content


def test_other_tabs_carry_no_plan_field(client):
    body = dict(level=140, flat_attack=250000, total_mp=100000, content_type="World Boss", timeline_mode="Timeline", current={}, new={"lines": [{"stat": "Attack Speed %", "value": 10}]})
    r = client.post("/api/classes/hero/equipment-compare", json=body)
    assert r.status_code == 200 and "plan_vs_plain" not in r.text


def test_the_api_says_no_total_dps_to_a_user():
    root = Path(__file__).resolve().parents[1]
    for name in ("main.py", "features.py", "validation.py", "registry.py", "settings.py", "middleware.py", "hint.py", "pool.py"):
        text = (root / name).read_text()
        assert not re.search(r"total\s+dps", text, re.I), name
