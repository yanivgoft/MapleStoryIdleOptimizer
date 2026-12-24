"""The SIGNED PLAN HINT (api/hint.py ``issue_plan`` / ``verify_plan``, engine/common/warm.py, engine/plan_hint.py; 2026-12-24).

``compute`` answers with a signed ``plan_hint`` (the plan state of the plan it displays: the hold, the potion, its gain, its macro signature, the character's structure id and numbers) and accepts one back; every
other tab request (Stat values, cubes, equipment, artifact potentials) accepts it too and prices the plan of the DISPLAYED compute.  The result is a PURE FUNCTION of (inputs, verified hint):

* the answer WITHOUT a hint is bit-identical to the engine's ``compute`` (the additive ``plan_hint`` field is the only difference) and to the answer before this feature;
* the same inputs + the same hint give the same answer, on any instance that shares the secret (a second app, a cold process memo);
* an unsigned / forged / edited / foreign hint (another class, another content type, a pool hint, a non-dict) is IGNORED: the answer is the one without a hint;
* the hint is an optional hidden request key on every endpoint (never a 422), the engine's hidden input ``_plan_hint`` itself is rejected like every other hidden input;
* the plan's identity is part of every key made from the inputs: the same inputs with hint A, hint B or none are separate pool entries / result-cache entries / engine memos, never shared;
* the hint of exactly this character pins its plan: the other tabs price the plan the compute displayed (the Stat values baseline total equals the compute's total).
"""
import json

import pytest
from fastapi.testclient import TestClient

from api import hint as hint_mod, pool as pool_mod, registry
from api.cache import cache_key
from api.main import create_app
from api.settings import Settings
from api.validation import validate_inputs
from engine.common import goals, placement, potion, warm

CHEAP_DEFAULT = warm.CHEAP_CONTENTS                                       # the production gate of ``warm.CHEAP_CONTENTS`` (the four dungeons are never warm-started)
SECRET = "plan-hint-secret"
CLASS = "fp_mage"
BASE = f"/api/classes/{CLASS}"
BODY = {"content_type": "Weapon Dungeon", "level": 122, "flat_attack": 1446815, "attack_pct": 35416, "crit_rate": 199, "crit_damage": 352, "attack_speed": 68, "boss_damage": 265, "damage": 975,
        "final_damage": 168, "skill_lvl_4th": 100, "total_mp": 19349, "companion_choice": "Blaze Wizard", "companion_level": 4, "def_pen": 54.5, "min_damage": 317, "max_damage": 332, "flat_int": 81823,
        "int_pct": 317, "luk": 992, "defense": 54763}
BODY2 = dict(BODY, boss_damage=BODY["boss_damage"] * 1.1)


def make_app(**kw):
    for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute"):
        kw.setdefault(k, 0)
    kw.setdefault("pool_secret", SECRET)
    return create_app(Settings(**kw))


def cold():
    placement._CACHE.clear()
    placement._CLIMBS.clear()
    potion._CACHE.clear()
    goals._CACHE.clear()


def norm(x):
    """JSON data in one canonical form (the API's answer has string keys; the engine's dict may have int keys)."""
    return json.dumps(json.loads(json.dumps(x, default=repr)), sort_keys=True)


def without_hint(answer):
    return {k: v for k, v in answer.items() if k != "plan_hint"}


@pytest.fixture(autouse=True)
def the_warm_start_on_the_cheap_content(monkeypatch):
    """BODY is a Weapon Dungeon, one of the cheap contents the production gate keeps cold: the gate is switched off here so that these tests keep exercising the warm start through the API
    (``test_a_cheap_content_ignores_a_hint_that_is_not_exactly_its_character`` switches it back on)."""
    monkeypatch.setattr(warm, "CHEAP_CONTENTS", ())


@pytest.fixture(scope="module")
def client():
    return TestClient(make_app())


@pytest.fixture(scope="module")
def first(client):
    """The compute of BODY: its answer and the hint it carries."""
    r = client.post(BASE + "/compute", json=BODY)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_answer_without_a_hint_is_the_engines_compute_plus_one_additive_field(client, first):
    assert set(first["plan_hint"]) == {"v", "kind", "cls", "content", "structure", "rev", "state", "sig"}
    assert first["plan_hint"]["cls"] == CLASS and first["plan_hint"]["content"] == "Weapon Dungeon" and first["plan_hint"]["kind"] == "plan"
    entry = registry.discover()[CLASS]
    clean, errors = validate_inputs(entry.schema, entry.defaults, dict(BODY))
    assert not errors
    plain = entry.compute(clean)                                                  # the engine's own compute of the same cleaned inputs
    got = without_hint(first)
    for key in ("total_dps", "boss_dps", "normal_dps", "player_dps", "skills", "derived", "timeline", "companion"):
        assert norm(got[key]) == norm(plain[key]), key


def test_same_inputs_and_same_hint_give_the_same_answer_on_any_instance(client, first):
    hint = first["plan_hint"]
    a = client.post(BASE + "/compute", json=dict(BODY2, plan_hint=hint)).json()
    cold()                                                                        # another process: nothing memoised
    other = TestClient(make_app())                                                # another instance with the same secret
    b = other.post(BASE + "/compute", json=dict(BODY2, plan_hint=hint)).json()
    assert a == b                                                                 # (the answer carries a fresh hint too: it is part of the pure function)
    c = client.post(BASE + "/compute", json=dict(BODY2, plan_hint=hint)).json()
    assert c == a


def test_no_hint_unchanged_and_every_invalid_hint_is_ignored(client, first):
    hint = first["plan_hint"]
    reference = client.post(BASE + "/compute", json=BODY2).json()
    state = hint["state"]
    bad = {
        "unsigned": {k: v for k, v in hint.items() if k != "sig"},
        "garbled signature": dict(hint, sig="0" * 64),
        "edited state": dict(hint, state=dict(state, gain=state["gain"] * 2)),
        "edited plan": dict(hint, state=dict(state, plan=[]), structure=state["structure"]),
        "another class": dict(hint, cls="hero"),
        "another content": dict(hint, content="Chapter Boss"),
        "another revision": dict(hint, rev="not-this-one"),
        "foreign secret": make_app(pool_secret="another-secret").state.signer.issue_plan(CLASS, "Weapon Dungeon", state),
        "a pool hint": {"v": 1, "cls": CLASS, "k": "x", "mp": 0.0, "rev": "local", "ctx": {}, "plan": {}, "sig": "ab"},
        "not a dict": "garbage",
        "a list": [1, 2],
    }
    for name, h in bad.items():
        got = client.post(BASE + "/compute", json=dict(BODY2, plan_hint=h))
        assert got.status_code == 200, name
        assert without_hint(got.json()) == without_hint(reference), name         # ignored: exactly the answer without a hint
    assert client.post(BASE + "/compute", json=dict(BODY2, plan_hint=None)).status_code == 200


def test_the_hint_of_another_class_or_content_is_ignored(client, first):
    hero = TestClient(make_app())
    other = hero.post("/api/classes/hero/compute", json={"content_type": "Weapon Dungeon", "level": 122, "total_mp": 12000, "companion_choice": "Blaze Wizard", "companion_level": 4})
    assert other.status_code == 200
    hero_hint = other.json().get("plan_hint")
    for h in filter(None, [hero_hint]):
        a = client.post(BASE + "/compute", json=dict(BODY2, plan_hint=h)).json()
        assert without_hint(a) == without_hint(client.post(BASE + "/compute", json=BODY2).json())
    chapter = client.post(BASE + "/compute", json=dict(BODY2, content_type="Chapter Boss", chapter_stage="39"))
    forced = client.post(BASE + "/compute", json=dict(BODY2, content_type="Chapter Boss", chapter_stage="39", plan_hint=first["plan_hint"]))
    assert without_hint(forced.json()) == without_hint(chapter.json())           # a Weapon Dungeon hint on a Chapter Boss request


def test_a_cheap_content_ignores_a_hint_that_is_not_exactly_its_character(client, first, monkeypatch):
    """Owner decision 2026-12-24 (``warm.CHEAP_CONTENTS``): a Weapon Dungeon (the whole search is ~3 s) is never warm-started - the answer with a neighbour's hint is the answer without one, and the hint of exactly
    this character still pins its plan."""
    monkeypatch.setattr(warm, "CHEAP_CONTENTS", CHEAP_DEFAULT)
    assert "Weapon Dungeon" in warm.CHEAP_CONTENTS
    cold()
    reference = client.post(BASE + "/compute", json=BODY2).json()
    cold()
    before = placement.STATS["warm_cheap"]
    hinted = client.post(BASE + "/compute", json=dict(BODY2, plan_hint=first["plan_hint"]))
    assert hinted.status_code == 200 and placement.STATS["warm_cheap"] > before
    assert without_hint(hinted.json()) == without_hint(reference)
    cold()
    again = client.post(BASE + "/compute", json=dict(BODY, plan_hint=first["plan_hint"])).json()
    assert without_hint(again) == without_hint(first)


def test_the_hint_of_exactly_this_character_pins_its_plan_and_the_tabs_price_it(client, first):
    hint = first["plan_hint"]
    again = client.post(BASE + "/compute", json=dict(BODY, plan_hint=hint)).json()
    assert without_hint(again) == without_hint(first)                             # the same character with its own hint: the displayed plan, unchanged
    sens = client.post(BASE + "/sensitivity", json=dict(BODY, which=["stats"], plan_hint=hint)).json()
    assert sens["baseline_total"] == pytest.approx(first["total_dps"], rel=1e-9)  # Stat values price the plan the compute displays


def test_two_plans_of_the_same_inputs_never_share_a_pool_entry_a_result_cache_entry_or_an_engine_memo(client, first):
    hint = first["plan_hint"]
    entry = registry.discover()[CLASS]
    clean, _ = validate_inputs(entry.schema, entry.defaults, dict(BODY2))
    plain = dict(clean)
    hinted = dict(clean, _plan_hint=hint["state"])
    assert pool_mod.CharacterPool.character_key(CLASS, plain) != pool_mod.CharacterPool.character_key(CLASS, hinted)
    assert cache_key(CLASS, plain, {}) != cache_key(CLASS, hinted, {})
    other_state = dict(hint["state"], plan=[list(e) for e in hint["state"]["plan"]][:-1] or hint["state"]["plan"], gain=hint["state"]["gain"] * 1.001)
    assert pool_mod.CharacterPool.character_key(CLASS, hinted) != pool_mod.CharacterPool.character_key(CLASS, dict(clean, _plan_hint=other_state))
    # through the API: the stat rows of hint A and of no hint are separate flights of the pool, each priced on its own plan
    before = len(client.app.state.pool._cache)
    a = client.post(BASE + "/sensitivity", json=dict(BODY2, which=["stats"], plan_hint=hint)).json()
    b = client.post(BASE + "/sensitivity", json=dict(BODY2, which=["stats"])).json()
    assert len(client.app.state.pool._cache) == before + 2
    c = client.post(BASE + "/compute", json=dict(BODY2, plan_hint=hint)).json()
    d = client.post(BASE + "/compute", json=BODY2).json()
    assert a["baseline_total"] == pytest.approx(c["total_dps"], rel=1e-9) and b["baseline_total"] == pytest.approx(d["total_dps"], rel=1e-9)
    # the engine's memo of the search keeps them apart too (inputs with a state are another key than inputs without)
    n = len(placement._CACHE)
    entry.compute(dict(plain, total_mp=plain["total_mp"]))                       # (a memo hit: nothing new)
    assert len(placement._CACHE) == n


def test_the_plan_hint_is_an_optional_hidden_key_everywhere_and_the_engine_key_is_not_accepted(client, first):
    hint = first["plan_hint"]
    gear = [{"slot": "head", "potential_type": "Potential", "rarity": "epic", "pity": 12, "lines": [{"stat": "Damage %", "value": 12}]}]
    eq = {"current": {"attack": 1500, "lines": []}, "new": {"attack": 2200, "lines": [{"stat": "Final Damage %", "value": 6}]}}
    pot = {"potentials": {"book_of_ancient": {"star": 5, "lines": [{"rarity": "Legendary", "stat": "Damage %"}]}}}
    for path, extra in (("/cubes", {"gear": gear, "only": ["head"]}), ("/equipment-compare", eq), ("/artifact-potentials", pot)):
        for h in (hint, "junk", None):
            r = client.post(BASE + path, json=dict(BODY, plan_hint=h, **extra))
            assert r.status_code == 200, (path, r.text[:200])
    r = client.post(BASE + "/cubes/prepare", json=dict(BODY, gear=gear, plan_hint=hint))
    assert r.status_code == 200
    assert client.post(BASE + "/sensitivity", json=dict(BODY, which=["cdr"], plan_hint="junk")).status_code == 200
    assert client.post(BASE + "/compute", json=dict(BODY, _plan_hint=hint["state"])).status_code == 422        # the engine's hidden input is not a request key
    assert client.post(BASE + "/compute", json=dict(BODY, _want_plan_state=True)).status_code == 422


def test_content_without_a_placement_plan_has_no_hint(client):
    r = client.post(BASE + "/compute", json=dict(BODY, content_type="Chapter Hunt"))
    assert r.status_code == 200 and "plan_hint" not in r.json()
    r = client.post(BASE + "/compute", json=dict(BODY, timeline_mode="Average"))
    assert r.status_code == 200 and "plan_hint" not in r.json()


def test_signer_binds_class_content_and_structure():
    signer = hint_mod.HintSigner("s")
    state = {"structure": "abc", "plan": [], "v": 1}
    h = signer.issue_plan("fp_mage", "World Boss", state)
    assert signer.verify_plan(h, "fp_mage", "World Boss") == state
    assert signer.verify_plan(h, "hero", "World Boss") is None and signer.verify_plan(h, "fp_mage", "Chapter Boss") is None
    assert signer.verify_plan(dict(h, structure="zzz"), "fp_mage", "World Boss") is None            # the structure id is signed
    assert signer.verify_plan(dict(h, state=dict(state, structure="zzz")), "fp_mage", "World Boss") is None
    assert hint_mod.HintSigner("other").verify_plan(h, "fp_mage", "World Boss") is None
    assert signer.issue_plan("fp_mage", "World Boss", {"structure": "a", "x": float("nan")}) is None   # not signable
    assert signer.verify(h, "fp_mage", "x", 0) is None                                                # a plan hint is not a pool hint


def test_the_kill_switch_issues_no_hint_and_ignores_a_received_one(first):
    """``MSI_PLAN_HINT=0`` (``Settings.plan_hint``): no ``plan_hint`` in the answer, a received one changes nothing (the answer is the one without a hint)."""
    off = TestClient(make_app(plan_hint=False))
    cold()
    plain = off.post(BASE + "/compute", json=BODY2).json()
    assert "plan_hint" not in plain
    cold()
    with_hint = off.post(BASE + "/compute", json=dict(BODY2, plan_hint=first["plan_hint"])).json()
    assert "plan_hint" not in with_hint and norm(with_hint["skills"]) == norm(plain["skills"]) and with_hint["boss_dps"] == plain["boss_dps"]
    from api.settings import Settings as S
    assert S().plan_hint is True and S.from_env().plan_hint is True
