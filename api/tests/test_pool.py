"""The shared per-character pool (api/pool.py, 2026-12-21): single flight, seeding in both directions, key canonicalisation, TTL / size bounds, thread safety, the follower's progress
counters, cancellation and failure paths.  Engine-free: a fake class entry makes the "stats rows" so every build is counted and every moment of a run can be held."""
import threading
import time

import pytest

from api import pool as P

PARTS = ("stats", "artifacts", "companions")


class FakeEntry:
    """What the pool needs of ``registry.ClassEntry``: ``id``, ``sensitivity_plan`` / ``sensitivity_iter`` / ``sensitivity_assemble``; ``n`` rows per part, ``hold(part, i)`` runs before a row."""
    id = "fake"

    def __init__(self, n=4, hold=None, fail_at=None):
        self.n, self.hold, self.fail_at = n, hold, fail_at
        self.runs = []                                   # one entry per sensitivity_iter call: the parts it was asked for
        self.rows_made = {p: 0 for p in PARTS}
        self._lock = threading.Lock()

    def sensitivity_plan(self, inputs, which=None):
        parts = [p for p in PARTS if which is None or p in which]
        items = {p: [dict(key=f"{p}{i}", label=f"{p} {i}", cost=1.0 + i) for i in range(self.n)] for p in parts}
        return dict(parts=parts, items=items, total=sum(len(v) for v in items.values()), cost=sum(i["cost"] for v in items.values() for i in v))

    def sensitivity_iter(self, inputs, which=None, companion_level=None):
        plan = self.sensitivity_plan(inputs, which)
        with self._lock:
            self.runs.append(tuple(plan["parts"]))
        yield (None, "plan", plan)
        yield (None, "base", dict(class_id="fake", baseline_total=100.0 + float(inputs.get("flat_attack", 0)), t=0.0))
        done = cost = 0.0
        for part in plan["parts"]:
            rows = []
            for i, item in enumerate(plan["items"][part]):
                if self.hold:
                    self.hold(part, i)
                if self.fail_at == (part, i):
                    raise RuntimeError("boom")
                with self._lock:
                    self.rows_made[part] += 1
                row = dict(key=item["key"], value=i * 1.5 + float(inputs.get("flat_attack", 0)), mp=float(inputs.get(P.MP_KEY) or 0))
                rows.append(row)
                done += 1
                cost += item["cost"]
                yield (part, "row", dict(index=i, key=item["key"], row=row, done=done, total=plan["total"], cost_done=cost, cost_total=plan["cost"], t=0.1))
            yield (part, "part", dict(data=dict(rows=rows), done=done, total=plan["total"], cost_done=cost, cost_total=plan["cost"], t=0.1))
        yield (None, "done", dict(done=done, total=plan["total"], cost_done=cost, cost_total=plan["cost"], t=0.1))

    @staticmethod
    def sensitivity_assemble(events):
        out, header = {}, None
        for part, kind, payload in events:
            if kind == "base":
                header = {k: v for k, v in payload.items() if k != "t"}
            elif kind == "part":
                out[part] = payload["data"]
        return dict(header, **out)


CLEAN = {"level": 100, "flat_attack": 5, "artifacts": [{"key": "a", "star": 5}], "typed_includes_artifacts": True}


def kinds(events):
    return [(e[0], e[1]) for e in events]


# ---- keys ------------------------------------------------------------------------------------------------------------------------------------
def test_the_character_key_ignores_tab_extras_but_not_real_input_changes():
    k = P.CharacterPool.character_key("fake", CLEAN)
    assert k == P.CharacterPool.character_key("fake", dict(CLEAN, mp_pct_potentials=12.0, artifact_stars={"a": 3}, companion_levels={"x": 1}, artifact_lines={}, companion_potential_lines_pct=3))
    assert k == P.CharacterPool.character_key("fake", dict(reversed(list(CLEAN.items()))))                          # dict order does not matter
    assert k != P.CharacterPool.character_key("fake", dict(CLEAN, flat_attack=6))
    assert k != P.CharacterPool.character_key("other", CLEAN)
    assert k != P.CharacterPool.character_key("fake", dict(CLEAN, artifacts=[{"key": "a", "star": 4}]))
    assert P.stats_inputs(dict(CLEAN, artifact_stars={"a": 1}), 0.0) == CLEAN and P.stats_inputs(CLEAN, 7.5)[P.MP_KEY] == 7.5


def test_claim_gives_one_flight_per_character_and_max_mp_total():
    pool = P.CharacterPool(8, 600)
    a, prod = pool.claim("fake", CLEAN)
    assert prod
    b, prod = pool.claim("fake", dict(CLEAN, artifact_stars={}))
    assert b is a and not prod and pool.started == 1 and pool.joined == 1
    c, prod = pool.claim("fake", CLEAN, mp=12.0)                    # the Cubes tab's Max MP % lines move the two MP rows: another flight of the same character
    assert c is not a and prod
    d, prod = pool.claim("fake", dict(CLEAN, mp_pct_potentials=12.0))
    assert d is c and not prod
    e, prod = pool.claim("fake", dict(CLEAN, flat_attack=6))
    assert e is not a and prod and pool.started == 3


# ---- single flight ---------------------------------------------------------------------------------------------------------------------------
def test_two_concurrent_requests_make_the_rows_once():
    gate = threading.Event()
    entry = FakeEntry(hold=lambda part, i: gate.wait(5) if (part, i) == ("stats", 2) else None)
    pool = P.CharacterPool(8, 600)
    out = {}

    def producer():
        out["p"] = list(P.request_events(pool, entry, CLEAN, dict(CLEAN, artifact_stars={}), ["stats", "artifacts"], None, None))

    t = threading.Thread(target=producer)
    t.start()
    for _ in range(200):
        if entry.rows_made["stats"] >= 2:
            break
        time.sleep(0.01)
    follower = {}

    def follow():
        follower["events"] = list(P.request_events(pool, entry, CLEAN, dict(CLEAN, artifact_stars={"a": 1}), ["stats", "artifacts"], None, None))

    f = threading.Thread(target=follow)
    f.start()
    time.sleep(0.2)
    assert f.is_alive()                                              # it waits for the rows that are not there yet
    gate.set()
    t.join(10)
    f.join(10)
    assert entry.rows_made["stats"] == 4 and pool.started == 1 and pool.joined == 1
    assert entry.runs == [("stats", "artifacts"), ("artifacts",)]    # the follower computed only the OTHER part itself
    p, fo = out["p"], follower["events"]
    assert p[0][1] == "plan" and p[1][1] == "base" and p[-1][1] == "done"
    stats_p = [e for e in p if e[0] == "stats" and e[1] == "part"][0][2]["data"]
    stats_f = [e for e in fo if e[0] == "stats" and e[1] == "part"][0][2]["data"]
    assert stats_p == stats_f
    idx = [e[2]["index"] for e in fo if e[0] == "stats" and e[1] == "row"]
    assert idx[:2] == [0, 1] and idx == sorted(set(idx))               # it got the rows that were there; rows that finished before it looked arrive with the part
    assert stats_f["rows"][3]["key"] == "stats3"
    total = sum(len(v) for v in entry.sensitivity_plan({}, ["stats", "artifacts"])["items"].values())
    assert fo[-1][1] == "done" and fo[-1][2]["done"] == fo[-1][2]["total"] == total
    done_counts = [e[2]["done"] for e in fo if e[1] in ("row", "part")]
    assert done_counts == sorted(done_counts) and done_counts[-1] == total


def test_a_finished_flight_serves_every_consumer_without_a_build():
    entry = FakeEntry()
    pool = P.CharacterPool(8, 600)
    events = list(P.request_events(pool, entry, CLEAN, dict(CLEAN, artifact_stars={}), ["stats", "artifacts"], None, None))        # (the "stream" seeds the pool)
    assert pool.started == 1 and entry.rows_made["stats"] == 4
    sens = P.stats_result(pool, entry, CLEAN, None)                                      # rates_context / cubes pricing read it
    assert sens == FakeEntry.sensitivity_assemble([(None, "base", events[1][2]), ("stats", "part", [e for e in events if e[0] == "stats" and e[1] == "part"][0][2])])
    prep = list(P.stats_only_events(pool, entry, CLEAN, None))
    assert [k for _p, k, _ in prep] == ["plan", "base", "part", "done"] and prep[-1][2]["done"] == prep[-1][2]["total"] == 4
    assert entry.rows_made["stats"] == 4 and pool.started == 1 and pool.joined == 2      # two more consumers, no second build


def test_the_other_direction_a_consumer_that_had_to_build_seeds_the_stream():
    entry = FakeEntry()
    pool = P.CharacterPool(8, 600)
    sens = P.stats_result(pool, entry, CLEAN, None)                                      # an Equipment compare of a fresh character
    assert entry.rows_made["stats"] == 4 and entry.runs == [("stats",)]
    ev = list(P.request_events(pool, entry, CLEAN, dict(CLEAN, artifact_stars={"a": 2}), ["stats", "artifacts"], None, None))
    assert entry.rows_made["stats"] == 4 and entry.runs == [("stats",), ("artifacts",)]  # the Stat values stream computed only its artifact rows
    assert [e[1] for e in ev if e[0] == "stats"] == ["part"] and ev[-1][2]["done"] == 8
    assert [e for e in ev if e[0] == "stats"][0][2]["data"] == sens["stats"]


def test_a_request_without_the_stats_part_does_not_touch_the_pool():
    entry = FakeEntry()
    pool = P.CharacterPool(8, 600)
    ev = list(P.request_events(pool, entry, CLEAN, dict(CLEAN), ["artifacts"], None, None))
    assert pool.started == pool.joined == 0 and entry.runs == [("artifacts",)] and ev[-1][1] == "done"


def test_the_plain_result_equals_the_plain_engine_result():
    entry = FakeEntry()
    result = P.request_result(P.CharacterPool(8, 600), entry, CLEAN, dict(CLEAN), ["stats", "artifacts"], None, None)
    direct = FakeEntry.sensitivity_assemble(e for e in entry.sensitivity_iter(dict(CLEAN), ["stats", "artifacts"]) if e[1] in ("base", "part"))
    assert result == direct
    disabled = P.request_result(P.CharacterPool(0, 600), entry, CLEAN, dict(CLEAN), ["stats", "artifacts"], None, None)        # MSI_POOL_ENTRIES=0
    assert disabled == direct


def test_a_disabled_pool_shares_nothing():
    entry = FakeEntry()
    pool = P.CharacterPool(0, 600)
    assert not pool.enabled
    for _ in range(3):
        P.stats_result(pool, entry, CLEAN, None)
    assert entry.rows_made["stats"] == 12 and len(pool) == 0 and pool.joined == 0


# ---- producer going away / failing -----------------------------------------------------------------------------------------------------------
def test_a_producer_whose_client_left_goes_on_for_the_followers():
    gate = threading.Event()
    entry = FakeEntry(hold=lambda part, i: gate.wait(5) if (part, i) == ("stats", 1) else None)
    pool = P.CharacterPool(8, 600)
    gen = P.request_events(pool, entry, CLEAN, dict(CLEAN), ["stats"], None, None)
    for _ in range(3):                                               # plan, base, row 0
        next(gen)
    got = {}
    f = threading.Thread(target=lambda: got.update(sens=P.stats_result(pool, entry, CLEAN, None)))
    f.start()
    for _ in range(200):
        flight, _prod = pool.claim("fake", CLEAN)
        if flight.followers:
            break
        time.sleep(0.01)
    assert flight.followers == 1
    closer = threading.Thread(target=gen.close)                       # the producer's client goes away while a follower waits
    closer.start()
    time.sleep(0.1)
    gate.set()
    closer.join(10)
    f.join(10)
    assert not f.is_alive() and entry.rows_made["stats"] == 4         # the remaining rows were still made
    assert got["sens"]["stats"]["rows"][3]["key"] == "stats3" and pool.started == 1


def test_a_producer_nobody_follows_stops_and_the_next_request_takes_over():
    entry = FakeEntry()
    pool = P.CharacterPool(8, 600)
    gen = P.request_events(pool, entry, CLEAN, dict(CLEAN), ["stats"], None, None)
    for _ in range(3):
        next(gen)
    gen.close()                                                       # nobody follows: it gives the flight up after the row in progress
    assert entry.rows_made["stats"] == 1
    flight, producer = pool.claim("fake", CLEAN)
    assert producer and flight.state == P.RUNNING                     # (an aborted flight is replaced, not joined)
    flight.abort()
    sens = P.stats_result(pool, entry, CLEAN, None)
    assert [r["key"] for r in sens["stats"]["rows"]] == ["stats0", "stats1", "stats2", "stats3"]


def test_a_follower_takes_over_when_the_producer_aborts_mid_way_without_repeating_rows():
    gate = threading.Event()
    entry = FakeEntry(hold=lambda part, i: gate.wait(5) if (part, i) == ("stats", 2) else None)
    pool = P.CharacterPool(8, 600)
    gen = P.stats_feed(pool, entry, CLEAN, None)                       # a producer driven by hand
    seen = [next(gen) for _ in range(3)]                               # base, row 0, row 1
    flight, producer = pool.claim("fake", CLEAN)
    assert not producer
    got = []
    f = threading.Thread(target=lambda: got.extend(P.stats_feed(pool, entry, CLEAN, None)))
    f.start()
    time.sleep(0.1)
    flight.abort()                                                    # the producer vanishes (as if its stream had closed with nobody following)
    gate.set()
    f.join(10)
    assert not f.is_alive()
    idx = [i[1] for i in got if i[0] == "row"]
    assert [i[0] for i in got][-1] == "part" and sorted(idx) == [0, 1, 2, 3] and len(idx) == len(set(idx)) == 4      # every row exactly once to this consumer
    assert seen[0][0] == "base"


def test_a_failed_build_fails_the_followers_and_the_next_request_starts_again():
    entry = FakeEntry(fail_at=("stats", 1))
    pool = P.CharacterPool(8, 600)
    with pytest.raises(RuntimeError):
        P.stats_result(pool, entry, CLEAN, None)
    flight, producer = pool.claim("fake", CLEAN)
    assert producer and flight.state == P.RUNNING                     # the failed flight is gone
    entry.fail_at = None
    flight.abort()
    assert len(P.stats_result(pool, entry, CLEAN, None)["stats"]["rows"]) == 4
    # followers of a failed flight see the failure too (a NotImplementedError stays one: the API maps it to 501)
    f = P.Flight()
    f.fail(NotImplementedError("x"))
    with pytest.raises(NotImplementedError):
        f.result()
    g = P.Flight()
    g.fail(ValueError("secret detail"))
    with pytest.raises(RuntimeError) as exc:
        g.result()
    assert "secret" not in str(exc.value)


def test_a_waiting_follower_honours_cancel_and_the_time_cap():
    flight = P.Flight(wait_cap_s=0.3)
    flight.set_header({"x": 1})
    cancel = threading.Event()
    threading.Timer(0.1, cancel.set).start()
    with pytest.raises(P.FlightCancelled):
        flight.result(cancel)
    t0 = time.perf_counter()
    with pytest.raises(P.FlightTimeout):
        flight.result()
    assert 0.25 < time.perf_counter() - t0 < 2
    assert flight.followers == 0


# ---- bounds ----------------------------------------------------------------------------------------------------------------------------------
def test_ttl_and_the_entry_bound_use_the_same_policy_as_the_other_caches():
    now = [0.0]
    entry = FakeEntry()
    pool = P.CharacterPool(2, 100, clock=lambda: now[0])
    for attack in (1, 2, 3):
        P.stats_result(pool, entry, dict(CLEAN, flat_attack=attack), None)
    assert len(pool) == 2 and pool.peek("fake", dict(CLEAN, flat_attack=1)) is None            # the least recently used character went
    assert pool.peek("fake", dict(CLEAN, flat_attack=3)) is not None
    now[0] = 99.0
    assert pool.peek("fake", dict(CLEAN, flat_attack=3)) is not None
    now[0] = 101.0
    assert pool.peek("fake", dict(CLEAN, flat_attack=3)) is None                                # a finished flight lives one TTL from the moment it finished
    P.stats_result(pool, entry, dict(CLEAN, flat_attack=3), None)
    assert entry.rows_made["stats"] == 16


def test_a_character_keeps_a_bounded_number_of_max_mp_variants():
    entry = FakeEntry()
    pool = P.CharacterPool(8, 600)
    for mp in range(P.PER_CHARACTER + 3):
        P.stats_result(pool, entry, CLEAN, float(mp))
    flights = pool._cache.get(pool.character_key("fake", CLEAN))
    assert len(flights) == P.PER_CHARACTER and float(P.PER_CHARACTER + 2) in flights and 0.0 not in flights


def test_the_ttl_restarts_when_the_part_is_finished_not_when_it_was_started():
    now = [0.0]
    gate = threading.Event()
    entry = FakeEntry(hold=lambda part, i: gate.wait(5) if i == 3 else None)
    pool = P.CharacterPool(4, 100, clock=lambda: now[0])
    t = threading.Thread(target=lambda: P.stats_result(pool, entry, CLEAN, None))
    t.start()
    time.sleep(0.1)
    now[0] = 90.0                                                     # the build takes "90 s"
    gate.set()
    t.join(10)
    now[0] = 150.0                                                    # 150 s after the start, 60 s after the end
    assert pool.peek("fake", CLEAN) is not None


# ---- threads ---------------------------------------------------------------------------------------------------------------------------------
def test_many_threads_asking_for_a_few_characters_build_each_once():
    entry = FakeEntry(n=3, hold=lambda part, i: time.sleep(0.002))
    pool = P.CharacterPool(8, 600)
    errors, results = [], []

    def work(n):
        try:
            clean = dict(CLEAN, flat_attack=n % 3)
            results.append((n % 3, P.stats_result(pool, entry, clean, None)))
            list(P.stats_only_events(pool, entry, clean, None))
            list(P.request_events(pool, entry, clean, dict(clean, artifact_stars={}), ["stats", "artifacts"], None, None))
        except Exception as exc:                                       # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=work, args=(n,)) for n in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors and pool.started == 3 and entry.rows_made["stats"] == 9
    for attack, sens in results:
        assert sens["baseline_total"] == 100.0 + attack and [r["value"] for r in sens["stats"]["rows"]] == [attack, attack + 1.5, attack + 3.0]


# ---- counters --------------------------------------------------------------------------------------------------------------------------------
def test_counters_stamp_a_mixed_stream_of_one_request():
    entry = FakeEntry()
    plan = entry.sensitivity_plan({}, ["stats", "artifacts"])
    c = P.Counters(plan)
    first = c.row("artifacts", 0, "artifacts0", {})
    assert first[2]["done"] == 1 and first[2]["cost_done"] == 1.0 and first[2]["total"] == 8
    c.part("artifacts", {})
    assert c._stamp()["done"] == 4                                    # the part counts the rows that never came as row events
    c.row("stats", 1, "stats1", {})
    last = c.part("stats", {})
    assert last[2]["done"] == 8 and last[2]["cost_done"] == plan["cost"] and c.done_event()[2]["done"] == 8
