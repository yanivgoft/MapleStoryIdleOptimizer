"""The shared per-character pool through the API (api/pool.py + api/features.py + api/main.py, 2026-12-21): the Stat values stream, /cubes/prepare, /cubes, Equipment compare and Artifact
potentials make a character's stat rows ONCE, in either order, with bit-identical answers; a second stream follows a running one; a signed hint lets ANOTHER instance skip the rows and the
baseline searches, a forged / foreign hint is ignored.  Counters wrap the engine's row function and the baseline search (``engine.sensitivity.stat_row``,
``placement._choose``)."""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from engine import sensitivity
from engine.common import placement

CLASS = "hero"
BASE = f"/api/classes/{CLASS}"
CASE = {"content_type": "Breakthrough", "companion_choice": "Blaze Wizard", "companion_level": 10, "total_mp": 9000}
STARS = {"book_of_ancient": 5, "ring_of_cycles": 3}
GEAR = [{"slot": "head", "potential_type": "Potential", "rarity": "epic", "pity": 12, "lines": [{"stat": "Damage %", "value": 12}, {"stat": "Critical Rate %", "value": 3}]},
        {"slot": "ring", "potential_type": "Potential", "rarity": "legendary", "pity": 100, "lines": [{"stat": "Final Damage %", "value": 6}]}]
EQ = {"current": {"attack": 1500, "lines": [{"stat": "Damage %", "value": 14}, {"stat": "Critical Rate %", "value": 3}]}, "new": {"attack": 2200, "lines": [{"stat": "Final Damage %", "value": 6}]}}
POT = {"potentials": {"book_of_ancient": {"star": 5, "lines": [{"rarity": "Legendary", "stat": "Damage %"}]}}}
SECRET = "test-secret-1"


def make_app(**kw):
    for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute"):
        kw.setdefault(k, 0)
    return create_app(Settings(**kw))


def lines(r):
    return [json.loads(x) for x in r.text.splitlines() if x.strip()]


def strip_pool(answer):
    return {k: v for k, v in answer.items() if k != "pool"}


def stats_part(events):
    return next(e["data"] for e in events if e["event"] == "part" and e["part"] == "stats")


@pytest.fixture
def counters(monkeypatch):
    c = {"rows": 0, "placement": 0, "delay": 0.0}
    real_row, real_h = sensitivity.stat_row, placement._choose

    def row(*a, **k):
        c["rows"] += 1
        if c["delay"]:
            time.sleep(c["delay"])
        return real_row(*a, **k)
    monkeypatch.setattr(sensitivity, "stat_row", row)
    monkeypatch.setattr(placement, "_choose", lambda *a, **k: (c.__setitem__("placement", c["placement"] + 1), real_h(*a, **k))[1])
    return c


def n_stat_rows():
    return len(sensitivity.plan(__import__("engine.classes.hero", fromlist=["x"]), {"total_mp": 9000}, ["stats"])["items"]["stats"])


def sequence(client):
    """What the web does for one character, tab by tab; returns every answer."""
    out = {}
    out["stream"] = lines(client.post(f"{BASE}/sensitivity?stream=1", json={**CASE, "artifact_stars": STARS, "which": ["stats", "artifacts"]}))
    out["prepare"] = lines(client.post(f"{BASE}/cubes/prepare", json={**CASE, "gear": GEAR}))
    out["cubes"] = client.post(f"{BASE}/cubes", json={**CASE, "gear": GEAR, "only": ["head"]}).json()
    out["equipment"] = client.post(f"{BASE}/equipment-compare", json={**CASE, **EQ}).json()
    out["potentials"] = client.post(f"{BASE}/artifact-potentials", json={**CASE, **POT}).json()
    out["plain"] = client.post(f"{BASE}/sensitivity", json={**CASE, "artifact_stars": STARS, "which": ["stats"]}).json()
    return out


def comparable(out):
    """The answers without the fields that differ by run (timings, hints)."""
    def norm(x):
        if isinstance(x, dict):
            return {k: norm(v) for k, v in x.items() if k not in ("t", "pool", "request_id", "cached")}
        if isinstance(x, list):
            return [norm(v) for v in x]
        return x
    res = {}
    for k, v in out.items():
        if k in ("stream", "prepare"):
            res[k] = norm([e for e in v if e["event"] in ("base", "part")])
        else:
            res[k] = norm(v)
    return res


# ---- one build, every tab ----------------------------------------------------------------------------------------------------------------
def test_every_tab_reads_the_one_build_and_the_answers_equal_the_pool_free_ones(counters, monkeypatch):
    c = TestClient(make_app())
    pooled = sequence(c)
    rows, svc, pool = counters["rows"], c.app.state.pricing, c.app.state.pool
    assert rows == n_stat_rows() and pool.started == 1 and svc.rates_builds <= 1 and svc.pricing_builds == 1       # (the context may have been derived by the stream's hint already)
    assert pool.joined >= 2                                                          # prepare and the cube pricing followed the finished flight (the others found the character's context)
    counters["rows"] = 0
    from api import features
    monkeypatch.setattr(features, "LIGHT_STATS", False)                              # (the cube pricing's light rows are another feature, ``test_cubes_light.py``: here the old per-endpoint behaviour is the reference)
    free = sequence(TestClient(make_app(pool_entries=0)))                           # MSI_POOL_ENTRIES=0: the pre-pool behaviour (every request builds its own rows)
    assert counters["rows"] >= 3 * n_stat_rows()
    a, b = comparable(pooled), comparable(free)
    for k in a:
        assert a[k] == b[k], k
    # the stream is also the plain answer, bit for bit
    plain_full = TestClient(make_app(pool_entries=0)).post(f"{BASE}/sensitivity", json={**CASE, "artifact_stars": STARS, "which": ["stats", "artifacts"]}).json()
    assert stats_part(pooled["stream"]) == plain_full["stats"]


def test_the_other_order_equipment_first_then_the_stream_and_the_cubes(counters):
    c = TestClient(make_app())
    eq = c.post(f"{BASE}/equipment-compare", json={**CASE, **EQ})
    assert eq.status_code == 200 and counters["rows"] == n_stat_rows()
    stream = lines(c.post(f"{BASE}/sensitivity?stream=1", json={**CASE, "artifact_stars": STARS, "which": ["stats", "artifacts"]}))
    prepare = lines(c.post(f"{BASE}/cubes/prepare", json={**CASE, "gear": GEAR}))
    pots = c.post(f"{BASE}/artifact-potentials", json={**CASE, **POT})
    assert pots.status_code == 200 and counters["rows"] == n_stat_rows() and c.app.state.pool.started == 1        # nothing was built a second time
    kinds = [e["event"] for e in stream]
    assert kinds[0] == "plan" and kinds[1] == "base" and kinds[-1] == "done" and "part" in kinds
    assert stream[0]["parts"] == ["stats", "artifacts"] and stream[-1]["done"] == stream[-1]["total"] == stream[0]["total"]
    counts = [e["done"] for e in stream if e["event"] in ("row", "part")]
    assert counts == sorted(counts) and counts[-1] == stream[0]["total"]              # the progress counters of the mixed stream still end on the whole plan
    assert prepare[-1]["event"] == "done" and any(e["event"] == "stage" for e in prepare)
    fresh = TestClient(make_app(pool_entries=0)).post(f"{BASE}/sensitivity", json={**CASE, "artifact_stars": STARS, "which": ["stats", "artifacts"]}).json()
    assert stats_part(stream) == fresh["stats"]
    assert {e["part"]: e["data"] for e in stream if e["event"] == "part"}["artifacts"] == fresh["artifacts"]


def test_a_changed_input_or_max_mp_lines_is_another_character_the_tab_extras_are_not(counters):
    c = TestClient(make_app())
    c.post(f"{BASE}/equipment-compare", json={**CASE, **EQ})
    first = counters["rows"]
    c.post(f"{BASE}/sensitivity?stream=1", json={**CASE, "artifact_stars": STARS, "companion_levels": {"Blaze Wizard": 4}, "which": ["stats"]})
    assert counters["rows"] == first                                                  # other extras: the same character
    c.post(f"{BASE}/equipment-compare", json={**CASE, "flat_attack": 123456, **EQ})
    assert counters["rows"] == 2 * first                                              # a real input change: a new character
    c.post(f"{BASE}/equipment-compare", json={**CASE, "mp_pct_potentials": 10, **EQ})
    assert counters["rows"] == 3 * first                                              # Max MP % lines move the two MP rows: another flight of the same character
    assert c.app.state.pool.started == 3


def test_a_second_stream_follows_the_running_one(counters):
    counters["delay"] = 0.05                                                          # the rows take a while: the second stream arrives in the middle
    app = make_app()
    first_clients, results = TestClient(app), {}

    def run(name, client, extra):
        results[name] = lines(client.post(f"{BASE}/sensitivity?stream=1", json={**CASE, "which": ["stats", "artifacts"], **extra}))

    t1 = threading.Thread(target=run, args=("a", first_clients, {"artifact_stars": STARS}))
    t1.start()
    for _ in range(400):
        if counters["rows"] >= 3:
            break
        time.sleep(0.01)
    t2 = threading.Thread(target=run, args=("b", TestClient(app), {"artifact_stars": {"book_of_ancient": 1}}))
    t2.start()
    t1.join(120)
    t2.join(120)
    assert counters["rows"] == n_stat_rows() and app.state.pool.started == 1 and app.state.pool.joined == 1
    a, b = results["a"], results["b"]
    assert stats_part(a) == stats_part(b)
    assert [e["event"] for e in b][:2] == ["plan", "base"] and b[-1]["event"] == "done" and b[-1]["done"] == b[-1]["total"]
    arts_a = {e["part"]: e["data"] for e in a if e["event"] == "part"}["artifacts"]
    arts_b = {e["part"]: e["data"] for e in b if e["event"] == "part"}["artifacts"]
    assert arts_a != arts_b                                                           # the follower computed ITS OWN artifact ranking (other stars), only the stats were shared
    solo = TestClient(make_app(pool_entries=0)).post(f"{BASE}/sensitivity", json={**CASE, "which": ["stats", "artifacts"], "artifact_stars": {"book_of_ancient": 1}}).json()
    assert arts_b == solo["artifacts"] and stats_part(b) == solo["stats"]
    # the finished follower stream fills the response cache like any other: the plain call afterwards is a hit
    assert TestClient(app).post(f"{BASE}/sensitivity", json={**CASE, "which": ["stats", "artifacts"], "artifact_stars": {"book_of_ancient": 1}}).headers["x-cache"] == "HIT"


def test_a_stream_for_a_class_without_stat_values_and_validation_errors_do_not_touch_the_pool():
    c = TestClient(make_app())
    assert c.post(f"{BASE}/sensitivity?stream=1", json={**CASE, "level": 0, "which": ["stats"]}).status_code == 422
    assert c.post(f"{BASE}/equipment-compare", json={**CASE, "current": {"attack": -1}}).status_code == 422
    assert c.post("/api/classes/nope/sensitivity?stream=1", json=CASE).status_code == 404
    assert c.app.state.pool.started == 0


# ---- the hint: another instance ----------------------------------------------------------------------------------------------------------
def test_the_answers_carry_a_hint_and_another_instance_uses_it_without_building(counters):
    a = TestClient(make_app(pool_secret=SECRET))
    out = sequence(a)
    hint = out["equipment"]["pool"]
    assert out["potentials"]["pool"] == hint and [e for e in out["stream"] if e["event"] == "done"][0]["pool"] == hint
    assert [e for e in out["prepare"] if e["event"] == "done"][0]["pool"] == hint
    assert set(hint) == {"v", "cls", "k", "mp", "rev", "ctx", "plan", "sig"} and len(json.dumps(hint)) < 4000
    again = lines(a.post(f"{BASE}/sensitivity?stream=1", json={**CASE, "artifact_stars": STARS, "which": ["stats", "artifacts"]}))      # a cached replay carries it too
    assert again[-1]["pool"] == hint

    # another instance (own pool, own caches, cold search memos): the hint stands in for the stat rows AND the baseline searches
    placement._CACHE.clear()
    for k in ("rows", "placement"):
        counters[k] = 0
    b = TestClient(make_app(pool_secret=SECRET))
    eq = b.post(f"{BASE}/equipment-compare", json={**CASE, **EQ, "pool_hint": hint}).json()
    pots = b.post(f"{BASE}/artifact-potentials", json={**CASE, **POT, "pool_hint": hint}).json()
    prep = lines(b.post(f"{BASE}/cubes/prepare", json={**CASE, "gear": GEAR, "pool_hint": hint}))
    assert counters["rows"] == 0 and counters["placement"] == 0 and b.app.state.pool.started == 0
    cubes = b.post(f"{BASE}/cubes", json={**CASE, "gear": GEAR, "only": ["head"], "pool_hint": hint}).json()
    assert counters["rows"] == 0 and counters["placement"] == 0 and b.app.state.pool.started == 0 and b.app.state.pricing.hints_seeded == 4      # (the cube rows' own probes - Cooldown Decrease, MP ... - search as ever)
    assert strip_pool(eq) == strip_pool(out["equipment"]) and strip_pool(pots) == strip_pool(out["potentials"])
    assert cubes["rows"] == out["cubes"]["rows"] and cubes["baseline_total"] == out["cubes"]["baseline_total"]
    assert [e["event"] for e in prep][-2:] == ["stage", "done"] and prep[-1]["cached"] is False
    # ... and the Stat values page of that instance still builds its own rows (a hint carries no rows)
    stream = lines(b.post(f"{BASE}/sensitivity?stream=1", json={**CASE, "which": ["stats"]}))
    assert counters["rows"] == n_stat_rows() and stats_part(stream) == stats_part(out["stream"])


def test_a_hint_plan_that_still_carries_a_potion_is_accepted_and_the_potion_is_ignored(counters):
    """The pool hint's plan used to be ``{"potion", "hold"}``; since 2026-12-24 (constant MP potion rule) it is ``{"hold"}``.  A hint issued with the old shape (same signer, same character) is taken over
    like a new one: nothing is searched on the other instance, the answer is the same, the potion plays no role."""
    a = TestClient(make_app(pool_secret=SECRET))
    honest = a.post(f"{BASE}/equipment-compare", json={**CASE, **EQ}).json()
    hint = honest["pool"]
    assert set(hint["plan"]) == {"hold"}
    old = a.app.state.pricing.signer.issue(hint["cls"], hint["k"], hint["mp"], hint["ctx"], dict(hint["plan"], potion=40))
    assert old is not None and old["plan"]["potion"] == 40
    placement._CACHE.clear()
    for k in ("rows", "placement"):
        counters[k] = 0
    b = TestClient(make_app(pool_secret=SECRET))
    eq = b.post(f"{BASE}/equipment-compare", json={**CASE, **EQ, "pool_hint": old}).json()
    assert counters["rows"] == 0 and counters["placement"] == 0 and b.app.state.pool.started == 0 and b.app.state.pricing.hints_seeded == 1
    assert strip_pool(eq) == strip_pool(honest)


@pytest.mark.parametrize("tamper", ["rate", "plan", "character", "mp", "signature", "missing", "garbage", "revision"])
def test_a_forged_edited_or_foreign_hint_is_ignored(counters, tamper):
    a = TestClient(make_app(pool_secret=SECRET))
    honest = a.post(f"{BASE}/equipment-compare", json={**CASE, **EQ}).json()
    hint = json.loads(json.dumps(honest["pool"]))
    body = {**CASE, **EQ}
    if tamper == "rate":
        hint["ctx"]["rates"][next(iter(hint["ctx"]["rates"]))] *= 3                      # edited numbers
    elif tamper == "plan":
        hint["plan"]["hold"] = [] if hint["plan"]["hold"] else [[54030, 0, 5000, "x"]]                  # (an edited plan: the signature no longer matches)
    elif tamper == "character":
        body["flat_attack"] = 424242                                                      # a genuine hint of ANOTHER character
    elif tamper == "mp":
        body["mp_pct_potentials"] = 9                                                     # ... or of another Max MP % total
    elif tamper == "signature":
        hint["sig"] = "0" * 64
    elif tamper == "missing":
        hint.pop("sig")
    elif tamper == "garbage":
        hint = ["not", "a", "hint"]
    elif tamper == "revision":
        hint["rev"] = "another-revision"
    b = TestClient(make_app(pool_secret=SECRET))
    counters["rows"] = 0
    r = b.post(f"{BASE}/equipment-compare", json={**body, "pool_hint": hint})
    assert r.status_code == 200 and counters["rows"] == n_stat_rows() and b.app.state.pricing.hints_seeded == 0       # built as if there were none
    expect = TestClient(make_app(pool_entries=0)).post(f"{BASE}/equipment-compare", json=body).json()
    assert strip_pool(r.json()) == strip_pool(expect)                                     # and the answer is the honest one


def test_without_a_shared_secret_a_hint_verifies_on_its_own_instance_only(counters):
    a = TestClient(make_app())                                                           # MSI_POOL_SECRET unset: a random key per process
    hint = a.post(f"{BASE}/equipment-compare", json={**CASE, **EQ}).json()["pool"]
    counters["rows"] = 0
    b = TestClient(make_app())
    b.post(f"{BASE}/equipment-compare", json={**CASE, **EQ, "pool_hint": hint})
    assert counters["rows"] == n_stat_rows() and b.app.state.pricing.hints_seeded == 0
    assert a.app.state.pricing.signer.shared is False and make_app(pool_secret=SECRET).state.pricing.signer.shared is True


def test_a_hint_on_a_request_that_does_not_take_one_is_not_a_422():
    c = TestClient(make_app())
    assert c.post(f"{BASE}/compute", json={**CASE, "pool_hint": {}}).status_code == 422              # (compute / sensitivity inputs stay strict: unknown keys are typos)
    assert c.post(f"{BASE}/equipment-compare", json={**CASE, **EQ, "pool_hint": "junk"}).status_code == 200


def test_pool_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("MSI_POOL_ENTRIES", "5")
    monkeypatch.setenv("MSI_POOL_TTL_S", "77")
    monkeypatch.setenv("MSI_POOL_SECRET", " abc ")
    s = Settings.from_env()
    assert (s.pool_entries, s.pool_ttl_s, s.pool_secret) == (5, 77, "abc")
    app = create_app(s)
    assert app.state.pool._cache.max_entries == 5 and app.state.pool._cache.ttl == 77 and app.state.pricing.signer.shared
    monkeypatch.delenv("MSI_POOL_SECRET")
    monkeypatch.delenv("MSI_POOL_ENTRIES")
    assert Settings.from_env().pool_entries == 32 and Settings.from_env().pool_secret == ""
