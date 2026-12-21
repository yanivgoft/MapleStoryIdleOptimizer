"""POST /api/classes/{id}/sensitivity?stream=1 (NDJSON): the streamed stat values (2026-12-21).

Content (stream == the plain call, cache both ways, validation / 501 / 404 / rate limit like the plain call), the guards (inactivity 504, hard cap, 500 without a trace) and - driving the
whole ASGI stack message by message, because the test client buffers a response - that lines leave the app while the calculation runs (also gzip-compressed), that a client who goes
away cancels the work and that a stream is one call for the rate limit.  (No sockets: the sandbox forbids them; the ASGI stack is driven message by message.)
"""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from api import registry
from api.main import create_app
from api.settings import Settings
from api.tests._unsupported import unsupported_class
from engine import sensitivity

URL = "/api/classes/hero/sensitivity"
STREAM = URL + "?stream=1"
CASE = {"content_type": "World Boss", "companion_choice": "Blaze Wizard", "companion_level": 10, "which": ["stats", "artifacts"]}


def make_client(**kw):
    kw.setdefault("rate_limit_per_minute", 0)
    kw.setdefault("rate_limit_sens_per_minute", 0)
    return TestClient(create_app(Settings(**kw)))


def lines(response):
    return [json.loads(x) for x in response.text.splitlines() if x.strip()]


@pytest.fixture(scope="module")
def client():
    return make_client()


@pytest.fixture(scope="module")
def streamed(client):
    r = client.post(STREAM, json=CASE)
    assert r.status_code == 200, r.text
    return r, lines(r)


# ---- content ---------------------------------------------------------------------------------------------------------------------------------
def test_stream_headers_and_event_shapes(streamed):
    r, ev = streamed
    assert r.headers["content-type"].startswith("application/x-ndjson")
    assert "no-cache" in r.headers["cache-control"] and "no-transform" in r.headers["cache-control"]
    assert r.headers["x-accel-buffering"] == "no" and r.headers["x-cache"] == "MISS"
    kinds = [e["event"] for e in ev]
    assert kinds[0] == "plan" and kinds[1] == "base" and kinds[-1] == "done"
    assert set(kinds) <= {"plan", "base", "row", "part", "done", "ping"}
    plan = ev[0]
    assert plan["parts"] == ["stats", "artifacts"] and plan["total"] == kinds.count("row") == sum(len(v) for v in plan["items"].values())
    assert [e["done"] for e in ev if e["event"] == "row"] == list(range(1, plan["total"] + 1))
    row = next(e for e in ev if e["event"] == "row")
    assert {"part", "index", "key", "row", "done", "total", "cost_done", "cost_total", "t"} <= set(row)
    assert ev[1]["class_id"] == "hero" and "baseline_total" in ev[1]
    assert ev[-1]["done"] == ev[-1]["total"] == plan["total"]


def test_stream_assembles_to_the_plain_answer_and_fills_the_cache():
    c = make_client()
    r = c.post(STREAM, json=CASE)
    ev = lines(r)
    assembled = sensitivity.assemble([(e.get("part"), e["event"], {k: v for k, v in e.items() if k not in ("event", "part")}) for e in ev])
    plain = c.post(URL, json=CASE)
    assert plain.headers["x-cache"] == "HIT"                                  # the finished stream put its result into the same cache the plain call reads
    other = make_client().post(URL, json=CASE)                                # (another app = a cold cache: really computed)
    assert other.headers["x-cache"] == "MISS"
    assert plain.content == other.content                                     # byte-identical to the non-streaming answer
    assert assembled == json.loads(other.content)
    # a second stream is a replay from the cache: plan, base, one part per part, done
    r2 = c.post(STREAM, json=CASE)
    assert r2.headers["x-cache"] == "HIT"
    replay = lines(r2)
    assert [e["event"] for e in replay] == ["plan", "base", "part", "part", "done"]
    assert [e["part"] for e in replay if e["event"] == "part"] == ["stats", "artifacts"]
    assert {e["part"]: e["data"] for e in replay if e["event"] == "part"} == {p: json.loads(other.content)[p] for p in ("stats", "artifacts")}
    assert replay[0] == ev[0]                                                 # the same plan


def test_a_plain_call_is_unchanged_and_accept_selects_the_stream(client, streamed):
    r = client.post(URL, json=CASE)
    assert r.headers["content-type"] == "application/json" and r.json()["class_id"] == "hero"
    assert client.post(URL + "?stream=0", json=CASE).headers["content-type"] == "application/json"
    s = client.post(URL, json=CASE, headers={"Accept": "application/x-ndjson, application/json;q=0.9"})
    assert s.headers["content-type"].startswith("application/x-ndjson")


def test_gzip_stream_decodes_and_has_one_content_encoding(client):
    r = client.post(STREAM, json=CASE, headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip"                            # (httpx decoded it: the lines are readable)
    assert lines(r)[0]["event"] == "plan"
    r2 = client.post(STREAM, json=CASE, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in r2.headers and lines(r2)[0]["event"] == "plan"


def test_validation_501_and_404_are_plain_json_errors_like_the_plain_call(client, monkeypatch):
    bad = client.post(STREAM, json={"level": 0, "which": ["stats", "nope"]})
    assert bad.status_code == 422 and bad.headers["content-type"] == "application/json"
    assert {e["field"] for e in bad.json()["errors"]} == {"level", "which"}
    plain = client.post(URL, json={"level": 0, "which": ["stats", "nope"]})
    assert bad.json() == plain.json()
    cid = unsupported_class(monkeypatch)
    r = client.post(f"/api/classes/{cid}/sensitivity?stream=1", json={})
    assert r.status_code == 501 and r.json() == {"detail": "stat values are not modelled for this class yet"}
    assert client.post("/api/classes/nope/sensitivity?stream=1", json={}).status_code == 404


def test_cors_headers_are_on_the_stream():
    c = make_client(cors_origins=("https://app.example",))
    r = c.post(STREAM, json={**CASE, "which": ["cdr"]}, headers={"Origin": "https://app.example"})
    assert r.headers["access-control-allow-origin"] == "https://app.example"
    pre = c.options(STREAM, headers={"Origin": "https://app.example", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert pre.status_code == 200 and "content-type" in pre.headers["access-control-allow-headers"].lower()


# ---- guards: fake engines --------------------------------------------------------------------------------------------------------------------
def fake_events(delays, stop=None, closed=None):
    """An engine stream stand-in: plan, then one ``row`` per delay (the sleep happens BEFORE the row, like a slow row)."""
    def make(self, inputs, which=None, companion_level=None):
        def gen():
            try:
                yield (None, "plan", {"parts": ["stats"], "items": {"stats": [{"key": f"k{i}", "label": f"K{i}", "cost": 1.0} for i in range(len(delays))]}, "total": len(delays), "cost": float(len(delays))})
                for i, d in enumerate(delays):
                    t = 0.0
                    while t < d and not (stop is not None and stop.is_set()):
                        time.sleep(0.05)
                        t += 0.05
                    yield ("stats", "row", {"index": i, "key": f"k{i}", "row": {"key": f"k{i}"}, "done": i + 1, "total": len(delays), "cost_done": float(i + 1), "cost_total": float(len(delays)), "t": 0.0})
            finally:
                if closed is not None:
                    closed.set()
        return gen()
    return make


def test_inactivity_guard_ends_the_stream_with_a_504_event_after_the_rows(monkeypatch):
    c = make_client(sens_timeout_s=1, sens_stream_ping_s=1)
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", fake_events([0.1, 0.1, 3.0]))
    r = c.post(STREAM, json={**CASE, "which": ["stats"]})
    assert r.status_code == 200
    ev = lines(r)
    assert [e["event"] for e in ev if e["event"] != "ping"] == ["plan", "row", "row", "error"]
    assert ev[-1] == {"event": "error", "status": 504, "detail": "stat values took longer than 1 s; try again"}
    assert not any(e["event"] == "done" for e in ev) and len(c.app.state.sens_cache) == 0      # (an unfinished stream is never cached)
    time.sleep(3.2)                                                                              # let the worker thread end before the monkeypatch goes


def test_the_guard_is_inactivity_not_total_time_but_a_hard_cap_ends_a_stream_that_never_stops(monkeypatch):
    c = make_client(sens_timeout_s=1, sens_stream_cap_s=2, sens_stream_ping_s=1)
    stop = threading.Event()
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", fake_events([0.4] * 12, stop=stop))
    t0 = time.time()
    ev = lines(c.post(STREAM, json={**CASE, "which": ["stats"]}))
    took = time.time() - t0
    stop.set()
    rows = [e for e in ev if e["event"] == "row"]
    assert 3 <= len(rows) <= 6 and ev[-1]["event"] == "error" and ev[-1]["status"] == 504 and "longer than 2 s" in ev[-1]["detail"]     # more than the 1 s guard, cut by the cap
    assert 1.8 <= took < 4.5
    time.sleep(0.6)


def test_a_stream_may_run_longer_than_the_guard_while_rows_keep_arriving(monkeypatch):
    c = make_client(sens_timeout_s=1, sens_stream_ping_s=1)
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", fake_events([0.5] * 4))
    ev = lines(c.post(STREAM, json={**CASE, "which": ["stats"]}))
    assert ev[-1]["event"] == "error" or [e["event"] for e in ev][-1] == "row"            # (the fake has no done event: it just ends)
    assert len([e for e in ev if e["event"] == "row"]) == 4                                 # 2 s in all against a 1 s guard


def test_engine_failure_is_an_error_event_without_a_trace(monkeypatch):
    c = make_client()

    def boom(self, inputs, which=None, companion_level=None):
        def gen():
            yield (None, "plan", {"parts": ["stats"], "items": {"stats": []}, "total": 0, "cost": 0.0})
            raise RuntimeError("secret internals")
        return gen()
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", boom)
    r = c.post(STREAM, json={**CASE, "which": ["stats"]})
    ev = lines(r)
    assert ev[-1] == {"event": "error", "status": 500, "detail": "computation failed for these inputs"}
    assert "secret" not in r.text and "Traceback" not in r.text


def test_non_finite_numbers_become_null_on_the_wire(monkeypatch):
    c = make_client()

    def odd(self, inputs, which=None, companion_level=None):
        def gen():
            yield (None, "plan", {"parts": ["stats"], "items": {"stats": [{"key": "a", "label": "A", "cost": 1.0}]}, "total": 1, "cost": 1.0})
            yield ("stats", "row", {"index": 0, "key": "a", "row": {"x": float("nan"), "y": float("inf")}, "done": 1, "total": 1, "cost_done": 1.0, "cost_total": 1.0, "t": 0.0})
        return gen()
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", odd)
    r = c.post(STREAM, json={**CASE, "which": ["stats"]})
    assert "NaN" not in r.text and "Infinity" not in r.text
    assert lines(r)[1]["row"] == {"x": None, "y": None}


# ---- the whole ASGI stack, message by message (the test client buffers a response; sockets are not needed to see WHEN the app sends what) ---------------------------------
class Driver:
    """Calls the app like a server does and records every ``send`` message with its time.  ``disconnect_after`` = a number of response body messages after which the client goes away."""

    def __init__(self, app, path, body, headers=(), disconnect_after=None):
        self.app, self.disconnect_after = app, disconnect_after
        path, _, query = path.partition("?")
        self.scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": path, "raw_path": path.encode(), "query_string": query.encode(),
                      "root_path": "", "scheme": "http", "server": ("testserver", 80), "client": ("127.0.0.1", 5000),
                      "headers": [(b"content-type", b"application/json"), *[(k.lower().encode(), v.encode()) for k, v in headers]]}
        self.data = json.dumps(body).encode()
        self.messages = []

    async def run(self):
        import asyncio
        gone, sent = asyncio.Event(), False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": self.data, "more_body": False}
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            self.messages.append((time.monotonic(), message))
            bodies = [m for _t, m in self.messages if m["type"] == "http.response.body" and m.get("body")]
            if self.disconnect_after is not None and len(bodies) >= self.disconnect_after:
                gone.set()
        await self.app(self.scope, receive, send)
        return self

    @property
    def start(self):
        return next(m for _t, m in self.messages if m["type"] == "http.response.start")

    def header(self, name):
        return next((v.decode() for k, v in self.start["headers"] if k.decode().lower() == name), None)

    def decoded_lines(self):
        """``[(time, event)]``: each line at the moment its bytes (gunzipped on the fly when the response is gzip) had all been sent."""
        import zlib
        gz = self.header("content-encoding") == "gzip"
        d = zlib.decompressobj(16 + zlib.MAX_WBITS) if gz else None
        out, buf = [], b""
        for t, m in self.messages:
            if m["type"] != "http.response.body":
                continue
            chunk = m.get("body", b"")
            buf += d.decompress(chunk) if gz else chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if line.strip():
                    out.append((t, json.loads(line)))
        return out


def drive(app, *a, **k):
    import asyncio
    return asyncio.run(Driver(app, *a, **k).run())


@pytest.mark.parametrize("gz", [False, True])
def test_lines_leave_the_app_while_the_calculation_runs(monkeypatch, gz):
    """Not buffered by any middleware of the stack (GZip, CORS, body limit, rate limit, log): each row is sent when it is calculated, ~0.5 s apart."""
    app = create_app(Settings(rate_limit_per_minute=0, rate_limit_sens_per_minute=0))
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", fake_events([0.5] * 5))
    t0 = time.monotonic()
    d = drive(app, STREAM, {**CASE, "which": ["stats"]}, [("Accept-Encoding", "gzip" if gz else "identity")])
    assert d.start["status"] == 200 and d.header("content-type").startswith("application/x-ndjson")
    assert d.header("content-encoding") == ("gzip" if gz else None) and d.header("content-length") is None      # chunked, never a Content-Length
    rows = [(t - t0, e) for t, e in d.decoded_lines() if e["event"] == "row"]
    assert len(rows) == 5
    assert rows[0][0] < 1.2 and rows[-1][0] > 2.2, [round(t, 2) for t, _e in rows]           # the first row long before the fifth
    assert all(b[0] - a[0] > 0.3 for a, b in zip(rows, rows[1:]))                              # spread out, not delivered in one piece at the end
    bodies = [m for _t, m in d.messages if m["type"] == "http.response.body"]
    assert len(bodies) >= 6 and bodies[-1].get("more_body") is False
    time.sleep(0.2)


def test_a_client_that_goes_away_cancels_the_work(monkeypatch):
    app = create_app(Settings(rate_limit_per_minute=0, rate_limit_sens_per_minute=0))
    closed = threading.Event()
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", fake_events([0.4] * 40, closed=closed))
    t0 = time.monotonic()
    d = drive(app, STREAM, {**CASE, "which": ["stats"]}, [("Accept-Encoding", "identity")], disconnect_after=2)       # the plan and the first row, then the fetch is aborted
    assert time.monotonic() - t0 < 5                                                                                    # (the response ended at once, it did not run 16 s)
    assert closed.wait(8), "the worker kept calculating for a client that left"
    assert len([1 for _t, e in d.decoded_lines() if e["event"] == "row"]) <= 3
    assert len(app.state.sens_cache) == 0


def test_a_stream_counts_as_one_call_for_the_rate_limit(monkeypatch):
    app = create_app(Settings(rate_limit_per_minute=0, rate_limit_sens_per_minute=2))
    monkeypatch.setattr(registry.ClassEntry, "sensitivity_iter", fake_events([0.05] * 6))
    c = TestClient(app)
    for _ in range(2):
        r = c.post(STREAM, json={**CASE, "which": ["stats"]})
        assert r.status_code == 200 and len([e for e in lines(r) if e["event"] == "row"]) == 6
    r = c.post(STREAM, json={**CASE, "which": ["stats"]})
    assert r.status_code == 429 and r.headers["retry-after"] and r.headers["content-type"] == "application/json"
    time.sleep(0.4)


def test_settings_defaults_and_env(monkeypatch):
    s = Settings()
    assert s.sens_timeout_s == 150 and s.sens_stream_cap_s == 0 and s.sens_stream_ping_s == 10
    monkeypatch.setenv("MSI_SENS_STREAM_CAP_S", "77")
    monkeypatch.setenv("MSI_SENS_STREAM_PING_S", "3")
    s = Settings.from_env()
    assert (s.sens_stream_cap_s, s.sens_stream_ping_s) == (77, 3)
