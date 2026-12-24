"""ARTIFACT POTENTIALS READ THE TIME-WEIGHTED GROWTH through the API (owner, 2026-12-24; engine/sensitivity.py ``potential_answer``, KNOWN_GAPS "Artifact potentials: time-weighted growth").

Mixed content (Breakthrough, Hero Dungeon: both phases count): a line's value is ``(1-w') boss_new/boss_base + w' normal_new/normal_base - 1`` with the long-term band's weights, computed here BY HAND
from two plain ``/compute`` answers (the stat typed +value) - and the old dollar value ``total_new / total_base - 1`` is shown to be another number.  A single-branch content keeps ``changed Total -
Total`` (the dollar blend IS the branch's growth).  The answer only ADDS fields (``gain_pct`` per line, ``total_pct`` per artifact).  Closed-form model (``timeline_mode`` Average); the Breakthrough
goal weights are forced through ``goals._derive`` (the replay needs a 30 s Timeline run).
"""
import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from engine.common import goals

BASE = "/api/classes/{cid}"
POT = {"potentials": {"book_of_ancient": {"star": 5, "lines": [{"rarity": "Legendary", "stat": "Boss Monster Damage %"}, {"rarity": "Epic", "stat": "Damage %"}, {"rarity": "Rare", "stat": "(none)"}]},
                      "hexagon_necklace": {"star": 5, "lines": [{"rarity": "Legendary", "stat": "Normal Monster Damage %"}]}}}
VALUES = {"Boss Monster Damage %": 14.0, "Damage %": 6.0, "Normal Monster Damage %": 14.0}       # Legendary / Epic values of the potential tables
KEY = {"Boss Monster Damage %": "boss_damage", "Damage %": "damage", "Normal Monster Damage %": "normal_damage"}


def make_app(**kw):
    for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute"):
        kw.setdefault(k, 0)
    return create_app(Settings(**kw))


@pytest.fixture
def force_weight(monkeypatch):
    def set_weight(w):
        goals._CACHE.clear()
        monkeypatch.setattr(goals, "_derive", lambda build, inputs: goals.Goal(w, 1.1, 0.7, None))
    yield set_weight
    goals._CACHE.clear()


def typed(client, cid, body, key):
    """The typed value of ``key`` the API validated for ``body`` (the defaults fill what the body omits)."""
    entry = client.app.state.classes[cid]
    from api.validation import validate_inputs
    clean, errors = validate_inputs(entry.schema, entry.defaults, body)
    assert not errors
    return clean[key]


def hand(client, cid, body, stats, w):
    """(time-weighted growth, dollar growth) of adding the Legendary / Epic value of every stat in ``stats`` to the typed inputs: two plain /compute runs."""
    r0 = client.post(f"{BASE.format(cid=cid)}/compute", json=body).json()
    changed = dict(body)
    for stat in stats:
        changed[KEY[stat]] = typed(client, cid, body, KEY[stat]) + VALUES[stat]
    r1 = client.post(f"{BASE.format(cid=cid)}/compute", json=changed).json()
    weighted = (1 - w) * r1["boss_dps"] / r0["boss_dps"] + w * r1["normal_dps"] / r0["normal_dps"] - 1.0
    return weighted, r1["total_dps"] / r0["total_dps"] - 1.0, r0


def potentials(client, cid, body):
    r = client.post(f"{BASE.format(cid=cid)}/artifact-potentials", json={**body, **POT})
    assert r.status_code == 200, r.text
    return r.json()


def row_of(answer, key):
    return next(r for r in answer["rows"] if r["key"] == key)


# the owner's characters: FP Mage with a Blaze Wizard companion on Breakthrough 32-2 / 40-2, Hero on a Hero Dungeon
CASES = [("fp_mage", {"content_type": "Breakthrough", "chapter_stage": "32-2", "companion_choice": "Blaze Wizard", "companion_level": 10}),
         ("fp_mage", {"content_type": "Breakthrough", "chapter_stage": "40-2", "companion_choice": "Blaze Wizard", "companion_level": 10}),
         ("hero", {"content_type": "Hero Dungeon", "boss_normal_weight_choice": "A Little More Boss"}),
         ("hero", {"content_type": "Breakthrough", "chapter_stage": "40-2"})]


@pytest.mark.parametrize("cid, extra", CASES)
@pytest.mark.parametrize("forced", [None, 0.08])
def test_mixed_content_potential_lines_are_the_time_weighted_growth(force_weight, cid, extra, forced):
    if forced is not None:
        if extra["content_type"] != "Breakthrough":
            pytest.skip("the Hero Dungeon weight is its dropdown choice")
        force_weight(forced)
    c = TestClient(make_app())
    body = {"timeline_mode": "Average", "total_mp": 12000, "flat_attack": 250000, "attack_pct": 1800, "boss_damage": 40, "normal_damage": 25, **extra}
    answer = potentials(c, cid, body)
    used = answer["weights_used"]
    assert 0.0 < used["derived"]["normal"] < 1.0
    wl = used["normal"]
    assert wl == min(0.7, max(0.3, used["derived"]["normal"]))
    boss = row_of(answer, "book_of_ancient")
    # line 1 = Boss Monster Damage % (boss side only), line 2 = Damage %, the artifact's total = both together (the model multiplies different stats)
    g1, d1, r0 = hand(c, cid, body, ["Boss Monster Damage %"], wl)
    g2, d2, _ = hand(c, cid, body, ["Damage %"], wl)
    gt, dt, _ = hand(c, cid, body, ["Boss Monster Damage %", "Damage %"], wl)
    assert answer["baseline_total"] == pytest.approx(r0["total_dps"], rel=1e-9)
    for line, g in zip(boss["lines"][:2], (g1, g2)):
        assert line["gain_pct"] == pytest.approx(g * 100, rel=1e-9, abs=1e-9)
        assert line["gain"] / answer["baseline_total"] == pytest.approx(g, rel=1e-9, abs=1e-12)              # (the web's old share: gain / baseline_total = the growth)
    assert boss["total_pct"] == pytest.approx(gt * 100, rel=1e-9) and boss["total"] / answer["baseline_total"] == pytest.approx(gt, rel=1e-9)
    assert boss["lines"][2]["gain_pct"] == 0.0
    nrm = row_of(answer, "hexagon_necklace")["lines"][0]
    gn, dn, _ = hand(c, cid, body, ["Normal Monster Damage %"], wl)
    assert nrm["gain_pct"] == pytest.approx(gn * 100, rel=1e-9, abs=1e-9)
    # the old (dollar) value is another number wherever the two branches' DPS differ a lot (a regression to it must fail this test)
    spread = max(r0["boss_dps"], r0["normal_dps"]) / min(r0["boss_dps"], r0["normal_dps"])
    eff = used["derived"]["normal"] * r0["normal_dps"] / ((1 - used["derived"]["normal"]) * r0["boss_dps"] + used["derived"]["normal"] * r0["normal_dps"])
    if spread > 1.5 and abs(eff - wl) > 0.1:
        assert abs(d1 * 100 - boss["lines"][0]["gain_pct"]) > 0.05 * abs(boss["lines"][0]["gain_pct"])
        assert abs(dn * 100 - nrm["gain_pct"]) > 0.05 * abs(nrm["gain_pct"])


@pytest.mark.parametrize("content", ["World Boss", "Chapter Boss", "Weapon Dungeon", "Chapter Hunt", "EXP Dungeon"])
def test_single_branch_contents_keep_the_plain_difference_of_totals(content):
    c = TestClient(make_app())
    body = {"content_type": content, "timeline_mode": "Average", "total_mp": 12000, "boss_damage": 40, "normal_damage": 25}
    answer = potentials(c, "hero", body)
    assert answer["weights_used"]["clamped"] is False and answer["weights_used"]["derived"]["normal"] in (0.0, 1.0)
    r0 = c.post(f"{BASE.format(cid='hero')}/compute", json=body).json()
    assert answer["baseline_total"] == r0["total_dps"]
    boss = row_of(answer, "book_of_ancient")
    key = "normal_damage" if content in ("Chapter Hunt", "EXP Dungeon") else "boss_damage"
    stat = "Normal Monster Damage %" if key == "normal_damage" else "Boss Monster Damage %"
    r1 = c.post(f"{BASE.format(cid='hero')}/compute", json=dict(body, **{key: typed(c, "hero", body, key) + 14.0})).json()
    own = boss["lines"][0]["gain"] if key == "boss_damage" else row_of(answer, "hexagon_necklace")["lines"][0]["gain"]
    assert own == pytest.approx(r1["total_dps"] - r0["total_dps"], rel=1e-9)                              # the dollar blend IS the branch's growth here
    pct = boss["lines"][0]["gain_pct"] if key == "boss_damage" else row_of(answer, "hexagon_necklace")["lines"][0]["gain_pct"]
    assert pct == pytest.approx(own / answer["baseline_total"] * 100, rel=1e-12) and pct == pytest.approx((r1["total_dps"] / r0["total_dps"] - 1) * 100, rel=1e-9)
    assert stat in VALUES


def test_the_shape_only_gains_fields():
    c = TestClient(make_app())
    answer = potentials(c, "hero", {"content_type": "Breakthrough", "chapter_stage": "32-2", "timeline_mode": "Average", "total_mp": 12000})
    assert set(answer) == {"class_id", "baseline_total", "rows", "weights_used", "pool"}                      # (the old top-level keys + the signed pool hint of every answer, nothing renamed)
    row = answer["rows"][0]
    assert set(row) == {"key", "label", "rank", "equipped", "star", "lines", "total", "total_pct"}
    assert all(set(l) == {"rarity", "stat", "active", "gain", "gain_pct"} for r in answer["rows"] for l in r["lines"])


def test_a_potential_line_equals_the_same_equipment_line_in_the_api(force_weight):
    """The same +14 Boss Monster Damage % as a potential line and as a new equipment item against an empty slot: one number (the same band weights, the same growth)."""
    force_weight(0.08)
    c = TestClient(make_app())
    body = {"content_type": "Breakthrough", "chapter_stage": "32-2", "timeline_mode": "Average", "total_mp": 12000, "boss_damage": 40, "normal_damage": 25}
    answer = potentials(c, "hero", body)
    eq = c.post(f"{BASE.format(cid='hero')}/equipment-compare", json={**body, "current": {"attack": 0, "lines": []},
                                                                      "new": {"attack": 0, "lines": [{"stat": "Boss Monster Damage %", "value": 14}]}}).json()
    assert eq["weights_used"] == answer["weights_used"]
    assert row_of(answer, "book_of_ancient")["lines"][0]["gain_pct"] == pytest.approx(eq["new"]["pct"], rel=1e-9)
