"""FastAPI application: stateless DPS API.  ``uvicorn api.main:app`` from the repository root.

GET  /api/health
GET  /api/classes
GET  /api/classes/{id}/schema
GET  /api/classes/{id}/defaults?content_type=...
POST /api/classes/{id}/compute          body: inputs dict (missing keys take the content type's defaults) + the optional signed ``plan_hint`` of an earlier answer; the answer carries a fresh ``plan_hint``
                                        (api/hint.py ``issue_plan``: the warm start of the placement search, and the plan the other tabs price; no hint = the plain search, bit-identical)
POST /api/classes/{id}/companion-replay World Boss plan of one companion replayed with every owned companion (``companion_levels``); the stat values' guard / rate limit
POST /api/classes/{id}/sensitivity      body: the same inputs + optional ``which`` / ``companion_comparison_level`` / ``artifact_stars`` / ``artifact_lines`` -> stat values;
                                        ``?stream=1`` (or ``Accept: application/x-ndjson``) streams the rows as they are computed (NDJSON, see api/README.md "Streamed stat values")
GET  /api/classes/{id}/sensitivity/meta labels / types / notes of the stats and artifact toggles
GET  /api/classes/{id}/cubes/meta       slots, rarities, stat options, pity caps, milestones (+ equipment-compare / artifact-potential tables)
POST /api/classes/{id}/cubes            inputs + ``gear`` (+ ``only``) -> cube optimizer rows (engine.cubes.recommend)
                                        (cubes / cubes/prepare / equipment-compare / artifact-potentials also take the optional ``pool_hint`` the server's earlier answers carried as ``pool``: api/hint.py;
                                        a character's stat rows are made once for all of them: api/pool.py, api/README.md "Shared character pool")
POST /api/classes/{id}/cubes/prepare    the same body -> NDJSON stream: the pricing the first ``/cubes`` request would build, with progress (the next ``/cubes`` requests are quick)
POST /api/classes/{id}/equipment-compare  inputs + ``current`` / ``new`` equips -> % DPS gain of each, delta (engine.equipment.compare)
POST /api/classes/{id}/artifact-potentials  inputs + ``potentials`` -> DPS gain per artifact potential line (engine.potentials)
"""
import asyncio
import json
import logging
import math
import sys
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import features, registry, validation
from . import hint as hint_mod
from . import pool as pool_mod
from .cache import TTLCache, cache_key
from .middleware import BodySizeLimitMiddleware, RateLimitMiddleware, RequestLogMiddleware, is_compare_call, is_cubes_call, is_sensitivity_call
from .settings import Settings

log = logging.getLogger("msi.api")
API_VERSION = "0.1.0"
SENS_UNSUPPORTED = "stat values are not modelled for this class yet"
STREAM_MEDIA_TYPE = "application/x-ndjson"
STREAM_CAP_FACTOR = 4                              # hard cap of one stat-value stream = this x the inactivity guard (MSI_SENS_TIMEOUT_S) unless MSI_SENS_STREAM_CAP_S says otherwise


def _json_safe(x):
    """Engine result -> strictly valid JSON values (tuples to lists, NaN / +-inf to null)."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_safe(v) for v in x]
    return x


def wants_stream(request):
    """Does the sensitivity request ask for the NDJSON stream (``?stream=1`` or an ``Accept`` that names ``application/x-ndjson``)?"""
    if request.query_params.get("stream", "").strip().lower() in ("1", "true", "yes"):
        return True
    return STREAM_MEDIA_TYPE in request.headers.get("accept", "").lower()


def ndjson_line(kind, part, payload):
    """One wire line of the stat-value stream: ``{"event": kind, "part"?: part, **payload}`` + newline (strict JSON: NaN / inf -> null)."""
    obj = {"event": kind}
    if part is not None:
        obj["part"] = part
    obj.update(payload)
    return json.dumps(_json_safe(obj), allow_nan=False, separators=(",", ":")) + "\n"


class _Gzip:
    """Per-line gzip of a stream: every line ends on a sync-flush boundary, so a client can decode it at once (the GZip middleware's own streaming support depends on the Starlette version)."""

    def __init__(self):
        self.z = zlib.compressobj(6, zlib.DEFLATED, 16 + zlib.MAX_WBITS)

    def line(self, text):
        return self.z.compress(text.encode()) + self.z.flush(zlib.Z_SYNC_FLUSH)

    def end(self):
        return self.z.flush()


def _configure_logging(level):
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(stream=sys.stdout, level=level, format="%(message)s")
    else:
        root.setLevel(level)


def create_app(settings=None):
    settings = settings or Settings.from_env()
    _configure_logging(settings.log_level)
    classes = registry.discover()
    log.info('{"event": "startup", "classes": %s}', list(classes))

    app = FastAPI(title="MapleStory Idle DPS API", version=API_VERSION, docs_url="/api/docs", openapi_url="/api/openapi.json",
                  redoc_url=None)
    app.state.classes = classes
    app.state.settings = settings

    app.state.sens_cache = TTLCache(settings.sens_cache_entries, settings.sens_cache_ttl_s)
    sens_pool = ThreadPoolExecutor(max_workers=settings.sens_workers, thread_name_prefix="sens")
    # cube optimizer: its own pool + result cache; pricing caches (stat rates of a character) shared by cubes / equipment-compare / artifact-potentials
    app.state.cubes_cache = TTLCache(settings.cubes_cache_entries, settings.cubes_cache_ttl_s)
    cubes_pool = ThreadPoolExecutor(max_workers=settings.cubes_workers, thread_name_prefix="cubes")
    # the shared per-character pool (api/pool.py): the stat rows of a character are made once for the Stat values stream, the Cubes prices, Equipment compare and Artifact potentials
    char_pool = pool_mod.CharacterPool(settings.pool_entries, settings.pool_ttl_s, wait_cap_s=settings.sens_stream_cap_s or STREAM_CAP_FACTOR * settings.sens_timeout_s)
    app.state.pool = char_pool
    signer = hint_mod.HintSigner(settings.pool_secret or None)
    pricing = features.PricingService(settings.cubes_cache_ttl_s, rates_entries=32 if settings.cubes_cache_entries else 0,
                                      pricing_entries=16 if settings.cubes_cache_entries else 0, pool=char_pool, signer=signer)
    app.state.pricing = pricing
    app.state.signer = signer

    def apply_plan_hint(entry, clean, raw):
        """The optional signed ``plan_hint`` of a request (2026-12-24, api/hint.py ``verify_plan``): a hint this deployment issued for this class and content type puts its plan state into ``clean["_plan_hint"]`` (the
        hidden engine input: the warm start of the placement search, or - for the very same character - the plan the displayed compute played); anything else (unsigned, forged, another class / content / revision)
        is IGNORED and the request runs exactly as it would without one.  ``clean`` carries the state from here on, so every key made from it (pool, result caches, engine memos) tells two plans of the same inputs apart."""
        if raw is None or not settings.plan_hint:
            return
        state = signer.verify_plan(raw, entry.id, clean.get("content_type"))
        if state is not None:
            clean["_plan_hint"] = state

    # last added = outermost: log -> CORS -> body limit -> rate limit(s) -> app (429/413 responses still carry CORS headers)
    app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit_compare_per_minute, window_s=settings.rate_limit_burst_window_s,
                       proxy_hops=settings.proxy_hops, match=is_compare_call)
    app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit_cubes_per_minute, window_s=settings.rate_limit_burst_window_s,
                       proxy_hops=settings.proxy_hops, match=is_cubes_call)
    app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit_sens_per_minute, window_s=settings.rate_limit_burst_window_s,
                       proxy_hops=settings.proxy_hops, match=is_sensitivity_call)
    app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit_per_minute, window_s=settings.rate_limit_burst_window_s,
                       proxy_hops=settings.proxy_hops)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "POST", "OPTIONS"],
                       allow_headers=["Content-Type"], max_age=600)
    # compress the JSON (schemas ~21 KB, sensitivity ~35 KB): Cloud Run does not gzip for us and egress is the tightest free-tier limit
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(RequestLogMiddleware, proxy_hops=settings.proxy_hops)

    def get_class(class_id):
        entry = classes.get(class_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"unknown class {class_id!r}")
        return entry

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(request: Request, exc: RequestValidationError):
        errors = []
        for e in exc.errors():
            loc = [str(p) for p in e.get("loc", ()) if p not in ("body", "query")]
            errors.append({"field": ".".join(loc), "message": e.get("msg", "invalid value")})
        return JSONResponse(status_code=422, content={"detail": "Invalid request", "errors": errors})

    @app.exception_handler(HTTPException)
    async def on_http_error(request: Request, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(Exception)
    async def on_unexpected(request: Request, exc: Exception):
        rid = request.scope.get("state", {}).get("request_id")
        log.error('{"event": "unhandled", "id": "%s", "error": "%s"}', rid, type(exc).__name__, exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "internal error", "request_id": rid})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": API_VERSION, "classes": len(classes)}

    @app.get("/api/classes")
    def list_classes():
        return {"classes": [c.info() for c in classes.values()]}

    @app.get("/api/classes/{class_id}/schema")
    def class_schema(class_id: str):
        return JSONResponse(_json_safe(get_class(class_id).schema))

    @app.get("/api/classes/{class_id}/defaults")
    def class_defaults(class_id: str, content_type: str | None = Query(default=None, max_length=64)):
        entry = get_class(class_id)
        valid = entry.schema["content_types"]
        if content_type is not None and content_type not in valid:
            return JSONResponse(status_code=422, content={"detail": "Invalid request", "errors": [
                {"field": "content_type", "message": f"must be one of: {', '.join(valid)}"}]})
        return JSONResponse(_json_safe(entry.defaults(content_type)))

    @app.post("/api/classes/{class_id}/compute")
    async def class_compute(class_id: str, body: dict = Body(...)):
        entry = get_class(class_id)
        raw_hint = body.get("plan_hint") if isinstance(body, dict) else None
        if isinstance(body, dict) and "plan_hint" in body:
            body = {k: v for k, v in body.items() if k != "plan_hint"}
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, body)
        if errors:
            return JSONResponse(status_code=422, content={"detail": "Invalid inputs", "errors": errors})
        apply_plan_hint(entry, clean, raw_hint)

        def work():
            result = entry.compute(clean)
            try:                                       # the plan hint of this compute: a convenience, never a reason to fail it (memoised search + two builds)
                state = entry.plan_state(clean) if settings.plan_hint else None
            except Exception:                          # noqa: BLE001
                log.error('{"event": "plan_hint_failed", "class": "%s"}', class_id, exc_info=True)
                state = None
            return result, state
        got, err = await run_pooled(sens_pool, work, settings.sens_timeout_s, "compute", class_id, SENS_UNSUPPORTED)
        if err is not None:
            return err
        result, state = got
        if getattr(clean, "result_notes", ()):
            result = dict(result, notes=list(clean.result_notes) + list(result.get("notes") or []))      # a placeholder Total MP stood in for a missing one
        if getattr(clean, "notes", ()):
            result = dict(result, input_notes=list(clean.notes))         # e.g. Defense Penetration above the 99.9 cap was clamped
        if state is not None:
            plan_hint = signer.issue_plan(class_id, clean.get("content_type"), state)
            if plan_hint is not None:
                result = dict(result, plan_hint=plan_hint)
        return JSONResponse(_json_safe(result))

    @app.post("/api/classes/{class_id}/companion-replay")
    async def companion_replay(class_id: str, body: dict = Body(...)):
        """One World Boss plan per request. Only the server creates hold entries.  It rebuilds the model once per owned companion (seconds of CPU each): it runs in the stat values'
        worker pool under their request guard (504 after ``sens_timeout_s``) and counts against their rate limit (``is_sensitivity_call``)."""
        from engine.companion_replay import replay
        from engine.common.timeline import timeline_on
        entry = get_class(class_id)
        inputs = dict(body)
        levels = inputs.pop("companion_levels", None)
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, inputs)
        extra, more = validation.validate_sensitivity_extras(entry.schema, {"companion_levels": levels}, ())
        if errors or more:
            return JSONResponse(status_code=422, content={"detail": "Invalid inputs", "errors": errors + more})
        owned = extra.get("companion_levels", {})
        name = clean.get("companion_choice")
        if (clean.get("content_type") != "World Boss" or not timeline_on(clean.get("timeline_mode"))
                or not name or name == "None" or not owned.get(name)
                or owned[name] != clean.get("companion_level")):
            raise HTTPException(status_code=422, detail="Choose an owned companion and a World Boss timeline")
        build = entry.module.model

        def work():
            return replay(build, clean, owned, build(dict(clean, _no_sweet_spot=True)))
        result, err = await run_pooled(sens_pool, work, settings.sens_timeout_s, "companion replay", class_id, SENS_UNSUPPORTED)
        if err:
            return err
        return JSONResponse(_json_safe(result))

    @app.get("/api/classes/{class_id}/sensitivity/meta")
    def class_sensitivity_meta(class_id: str):
        entry = get_class(class_id)
        if not entry.supports_sensitivity:
            return JSONResponse(status_code=501, content={"detail": SENS_UNSUPPORTED})
        return JSONResponse(_json_safe(entry.sensitivity_meta()))

    def stream_headers(cache_state, gzip_ok):
        # no-transform + X-Accel-Buffering: no intermediaries (nginx, CDNs, Cloud Run's front end) must pass each line on at once and neither compress nor buffer it
        headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "X-Cache": cache_state}
        if gzip_ok:
            headers["Content-Encoding"] = "gzip"
            headers["Vary"] = "Accept-Encoding"
        return headers

    def replay_response(entry, inputs, which, payload, gzip_ok, clean=None):
        """A cached result as a short stream (plan, base, every part, done): the same client code reads it as a live one."""
        events = entry.sensitivity_replay(inputs, which, json.loads(payload))

        async def body():
            z = _Gzip() if gzip_ok else None
            hint = None
            if clean is not None and (which is None or "stats" in which):               # (the pool hint of api/hint.py on the done event, as a live stream sends it)
                try:
                    hint = await asyncio.get_running_loop().run_in_executor(None, lambda: pricing.hint_for(entry, clean, clean.get(pool_mod.MP_KEY)))
                except Exception:                      # noqa: BLE001
                    log.error('{"event": "pool_hint_failed", "class": "%s"}', entry.id, exc_info=True)
            for part, kind, data in events:
                if kind == "done" and hint is not None:
                    data = dict(data, pool=hint)
                line = ndjson_line(kind, part, data)
                yield z.line(line) if z else line.encode()
            if z:
                yield z.end()
        return StreamingResponse(body(), media_type=STREAM_MEDIA_TYPE, headers=stream_headers("HIT", gzip_ok))

    def live_stream_response(make_events, class_id, gzip_ok, on_complete=None, what="stat values"):
        """The events of ``make_events(cancel)`` (an engine generator of ``(part, kind, payload)``; ``cancel`` = the event a waiting follower watches) as they are produced.  It runs in the sensitivity pool and hands its events over through a
        queue; the guard is an INACTIVITY timeout (no event for ``sens_timeout_s`` seconds) plus a hard cap on the whole stream; ``on_complete(collected base / part events)`` runs when
        the ``done`` event arrives (a finished sensitivity stream puts the assembled result into the cache like a normal call).  A client that goes away stops it before its next row."""
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()
        cancel = threading.Event()
        inactivity = settings.sens_timeout_s
        cap = settings.sens_stream_cap_s or STREAM_CAP_FACTOR * inactivity
        ping = max(1, settings.sens_stream_ping_s)

        def put(item):
            try:
                loop.call_soon_threadsafe(queue.put_nowait, item)
            except RuntimeError:                       # the loop is gone (shutdown): nobody listens any more
                cancel.set()

        def worker():
            gen = None
            try:
                gen = make_events(cancel)
                while not cancel.is_set():                 # a cancelled stream stops before its next row (the row in progress is finished: a thread cannot be killed)
                    event = next(gen, None)
                    if event is None:
                        break
                    put(("event", event))
                put(("end", None))
            except NotImplementedError:
                put(("error", (501, SENS_UNSUPPORTED)))
            except Exception as exc:                       # noqa: BLE001 - never leak a stack trace to the client
                log.error('{"event": "sensitivity_failed", "class": "%s"}', class_id, exc_info=exc)
                put(("error", (500, "computation failed for these inputs")))
            finally:
                if gen is not None and hasattr(gen, "close"):
                    gen.close()

        async def body():
            z = _Gzip() if gzip_ok else None

            def out(line):
                return z.line(line) if z else line.encode()
            started = last = loop.time()
            collected = []
            loop.run_in_executor(sens_pool, worker)
            try:
                while True:
                    now = loop.time()
                    if now - last >= inactivity or now - started >= cap:
                        reason = inactivity if now - last >= inactivity else cap
                        log.error('{"event": "sensitivity_timeout", "class": "%s", "timeout_s": %s, "stream": true}', class_id, reason)
                        yield out(ndjson_line("error", None, dict(status=504, detail=f"{what} took longer than {reason} s; try again")))
                        break
                    try:
                        kind, value = await asyncio.wait_for(queue.get(), timeout=max(0.01, min(ping, inactivity - (now - last), cap - (now - started))))
                    except asyncio.TimeoutError:
                        if loop.time() - last < inactivity and loop.time() - started < cap:
                            yield out(ndjson_line("ping", None, {}))          # (keeps idle proxies from cutting a long silent row; does not count as progress)
                        continue
                    last = loop.time()
                    if kind == "event":
                        part, ekind, data = value
                        if ekind in ("base", "part"):
                            collected.append(value)
                        if ekind == "done" and on_complete is not None:
                            try:
                                on_complete(collected)
                            except Exception as exc:               # noqa: BLE001 - a cache failure must not break the stream
                                log.error('{"event": "sensitivity_cache_failed", "class": "%s"}', class_id, exc_info=exc)
                        yield out(ndjson_line(ekind, part, data))
                        continue
                    if kind == "error":
                        yield out(ndjson_line("error", None, dict(status=value[0], detail=value[1])))
                    break
                if z:
                    yield z.end()
            finally:
                cancel.set()                                     # also when the client went away: the worker stops before its next row
        return StreamingResponse(body(), media_type=STREAM_MEDIA_TYPE, headers=stream_headers("MISS", gzip_ok))

    def with_hint(events, entry, clean, mp):
        """The engine events with the signed pool hint (api/hint.py) on the ``done`` event: the web keeps it and sends it with its next cube / equipment / potentials request, so another
        instance can skip the character's stat rows.  Runs in the stream's worker thread (the hint needs the finished rows, never builds them)."""
        for event in events:
            if event[1] == "done":
                try:
                    hint = pricing.hint_for(entry, clean, mp)
                except Exception:                      # noqa: BLE001 - a hint is a convenience: the stream is complete without it
                    log.error('{"event": "pool_hint_failed", "class": "%s"}', entry.id, exc_info=True)
                    hint = None
                if hint is not None:
                    event = (event[0], event[1], dict(event[2], pool=hint))
            yield event

    @app.post("/api/classes/{class_id}/sensitivity")
    async def class_sensitivity(class_id: str, request: Request, body: dict = Body(...)):
        entry = get_class(class_id)
        if not entry.supports_sensitivity:
            return JSONResponse(status_code=501, content={"detail": SENS_UNSUPPORTED})
        compute_body, extras = validation.split_sensitivity_body(body)
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, compute_body)
        extra_clean, extra_errors = validation.validate_sensitivity_extras(entry.schema, extras, registry.SENSITIVITY_PARTS)
        errors = (errors or []) + extra_errors
        if extras.get("artifact_lines") is not None:
            if not entry.schema.get("artifacts_modelled") or not features.available():
                errors.append({"field": "artifact_lines", "message": "artifacts are not modelled for this class yet"})
            else:
                lines_state, line_errors = features.validate_artifact_lines(extras["artifact_lines"])
                errors += line_errors
                if not line_errors:
                    extra_clean["artifact_lines"] = lines_state
        if errors:
            return JSONResponse(status_code=422, content={"detail": "Invalid inputs", "errors": errors})
        apply_plan_hint(entry, clean, extras.get("plan_hint"))
        which = extra_clean.get("which")
        level = extra_clean.get("companion_comparison_level")
        inputs = dict(clean)
        if "artifact_stars" in extra_clean:
            inputs["artifact_stars"] = extra_clean["artifact_stars"]
        if extra_clean.get("artifact_lines"):
            inputs["artifact_lines"] = extra_clean["artifact_lines"]
        for k in ("companion_levels", "companion_potential_lines_pct"):
            if k in extra_clean:
                inputs[k] = extra_clean[k]
        cache = app.state.sens_cache
        key = cache_key(class_id, clean, extra_clean)
        streaming = wants_stream(request)
        gzip_ok = streaming and "gzip" in request.headers.get("accept-encoding", "").lower()
        hit = cache.get(key)
        if hit is not None:
            if streaming:
                return replay_response(entry, inputs, which, hit, gzip_ok, clean)
            return Response(content=hit, media_type="application/json", headers={"X-Cache": "HIT"})
        mp = clean.get(pool_mod.MP_KEY)
        if streaming:
            def cache_result(collected):
                cache.put(key, json.dumps(_json_safe(entry.sensitivity_assemble(collected)), allow_nan=False, separators=(",", ":")).encode())
            wants_stats = which is None or "stats" in which
            return live_stream_response(lambda cancel: with_hint(pool_mod.request_events(char_pool, entry, clean, inputs, which, level, mp, cancel), entry, clean, mp) if wants_stats
                                        else pool_mod.request_events(char_pool, entry, clean, inputs, which, level, mp, cancel), class_id, gzip_ok, cache_result)
        loop = asyncio.get_running_loop()
        try:
            result = await asyncio.wait_for(
                loop.run_in_executor(sens_pool, lambda: pool_mod.request_result(char_pool, entry, clean, inputs, which, level, mp)),
                timeout=settings.sens_timeout_s)
        except asyncio.TimeoutError:
            log.error('{"event": "sensitivity_timeout", "class": "%s", "timeout_s": %s}', class_id, settings.sens_timeout_s)
            return JSONResponse(status_code=504, content={"detail": f"stat values took longer than {settings.sens_timeout_s} s; try again"})
        except NotImplementedError:
            return JSONResponse(status_code=501, content={"detail": SENS_UNSUPPORTED})
        except Exception as exc:                       # noqa: BLE001 - never leak a stack trace to the client
            log.error('{"event": "sensitivity_failed", "class": "%s"}', class_id, exc_info=exc)
            return JSONResponse(status_code=500, content={"detail": "computation failed for these inputs"})
        payload = json.dumps(_json_safe(result), allow_nan=False, separators=(",", ":")).encode()
        cache.put(key, payload)
        return Response(content=payload, media_type="application/json", headers={"X-Cache": "MISS"})

    # ---- cube optimizer / equipment compare / artifact potentials (FP-Mage only for now: their pricing comes from the sensitivity module) ----------------
    def feature_check(entry, message):
        """501 response when the class (or the engine modules) cannot serve these features, else None (checked before validation, like /sensitivity)."""
        if not entry.supports_sensitivity or not features.available():
            return JSONResponse(status_code=501, content={"detail": message})
        return None

    def invalid(errors):
        return JSONResponse(status_code=422, content={"detail": "Invalid inputs", "errors": errors})

    @app.get("/api/classes/{class_id}/cubes/meta")
    def class_cubes_meta(class_id: str):
        entry = get_class(class_id)
        bad = feature_check(entry, features.CUBES_UNSUPPORTED)
        if bad:
            return bad
        return JSONResponse(_json_safe(dict(features.cubes_meta(), class_id=class_id)))

    @app.post("/api/classes/{class_id}/cubes/prepare")
    async def class_cubes_prepare(class_id: str, request: Request, body: dict = Body(...)):
        """The first, heavy step of a cube Calculate as a stream (NDJSON like ``/sensitivity?stream=1``): the character's stat values with progress, then the pricing model; the
        ``/cubes`` requests that follow find the pricing cached.  Same body as ``/cubes`` (the gear's Max MP % lines belong to the pricing key); the rate limit is the stat values' one."""
        entry = get_class(class_id)
        bad = feature_check(entry, features.CUBES_UNSUPPORTED)
        if bad:
            return bad
        compute_body, extras = features.split_body(body, features.CUBES_EXTRA_KEYS)
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, compute_body)
        gear, _only, extra_errors = features.validate_cubes_extras(extras)
        errors = (errors or []) + extra_errors
        if errors:
            return invalid(errors)
        gzip_ok = "gzip" in request.headers.get("accept-encoding", "").lower()
        pct, mp = features.companion_pct(gear), features.mp_pct(gear)
        apply_plan_hint(entry, clean, extras.get("plan_hint"))
        pricing.seed(entry, clean, mp, extras.get("pool_hint"))
        return live_stream_response(lambda cancel: with_hint(pricing.prepare_events(entry, clean, pct, mp, cancel), entry, clean, mp), class_id, gzip_ok, what="cube prices")

    async def run_pooled(pool, fn, timeout_s, what, class_id, unsupported):
        """Run ``fn`` in ``pool`` under the request guard: (result, None) or (None, error response)."""
        loop = asyncio.get_running_loop()
        try:
            return await asyncio.wait_for(loop.run_in_executor(pool, fn), timeout=timeout_s), None
        except asyncio.TimeoutError:
            log.error('{"event": "%s_timeout", "class": "%s", "timeout_s": %s}', what.replace(" ", "_"), class_id, timeout_s)
            return None, JSONResponse(status_code=504, content={"detail": f"{what} took longer than {timeout_s} s; try again"})
        except NotImplementedError:
            return None, JSONResponse(status_code=501, content={"detail": unsupported})
        except Exception as exc:                       # noqa: BLE001 - never leak a stack trace to the client
            log.error('{"event": "%s_failed", "class": "%s"}', what.replace(" ", "_"), class_id, exc_info=exc)
            return None, JSONResponse(status_code=500, content={"detail": "computation failed for these inputs"})

    @app.post("/api/classes/{class_id}/cubes")
    async def class_cubes(class_id: str, body: dict = Body(...)):
        entry = get_class(class_id)
        bad = feature_check(entry, features.CUBES_UNSUPPORTED)
        if bad:
            return bad
        compute_body, extras = features.split_body(body, features.CUBES_EXTRA_KEYS)
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, compute_body)
        gear, only, extra_errors = features.validate_cubes_extras(extras)
        errors = (errors or []) + extra_errors
        if errors:
            return invalid(errors)
        cache = app.state.cubes_cache
        apply_plan_hint(entry, clean, extras.get("plan_hint"))
        pricing.seed(entry, clean, features.mp_pct(gear), extras.get("pool_hint"))
        found, missing = features.cubes_lookup(cache, class_id, clean, gear, only)
        if not missing:
            payload = json.dumps(_json_safe(features.cubes_payload(class_id, found)), allow_nan=False, separators=(",", ":")).encode()
            return Response(content=payload, media_type="application/json", headers={"X-Cache": "HIT"})
        fresh, err = await run_pooled(cubes_pool, lambda: features.run_cubes(pricing, entry, clean, gear, missing, cache, class_id), settings.cubes_timeout_s,
                                      "cube calculation", class_id, features.CUBES_UNSUPPORTED)
        if err:
            return err
        payload = json.dumps(_json_safe(features.cubes_payload(class_id, {**found, **fresh})), allow_nan=False, separators=(",", ":")).encode()
        return Response(content=payload, media_type="application/json", headers={"X-Cache": "PARTIAL" if found else "MISS"})

    async def rates_then(class_id, body, extra_keys, validate_extras, run, unsupported, what):
        """Shared shape of equipment-compare / artifact-potentials: validate, get the character's stat rates (cached, else one sensitivity run in the pool), then
        the cheap engine call inline."""
        entry = get_class(class_id)
        bad = feature_check(entry, unsupported)
        if bad:
            return bad
        compute_body, extras = features.split_body(body, extra_keys)
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, compute_body)
        parsed, extra_errors = validate_extras(extras)
        errors = (errors or []) + extra_errors
        if errors:
            return invalid(errors)
        apply_plan_hint(entry, clean, extras.get("plan_hint"))
        pricing.seed(entry, clean, clean.get(pool_mod.MP_KEY), extras.get("pool_hint"))          # a verified hint of another instance stands in for the character's stat rows
        if pricing.cached_rates(class_id, clean) is None:
            _, err = await run_pooled(sens_pool, lambda: pricing.rates_context(entry, clean), settings.sens_timeout_s, what, class_id, unsupported)
            if err:
                return err
        try:
            result = run(pricing, entry, clean, parsed)
        except ValueError as exc:
            if str(exc) == features.ZERO_DPS:
                return invalid([{"field": "", "message": "DPS is 0 for these inputs, so there is nothing to compare against"}])
            log.error('{"event": "%s_failed", "class": "%s"}', what.replace(" ", "_"), class_id, exc_info=exc)
            return JSONResponse(status_code=500, content={"detail": "computation failed for these inputs"})
        except Exception as exc:                       # noqa: BLE001
            log.error('{"event": "%s_failed", "class": "%s"}', what.replace(" ", "_"), class_id, exc_info=exc)
            return JSONResponse(status_code=500, content={"detail": "computation failed for these inputs"})
        try:
            hint = await asyncio.get_running_loop().run_in_executor(None, lambda: pricing.hint_for(entry, clean, clean.get(pool_mod.MP_KEY)))
        except Exception:                              # noqa: BLE001 - a hint is a convenience
            log.error('{"event": "pool_hint_failed", "class": "%s"}', class_id, exc_info=True)
            hint = None
        return JSONResponse(_json_safe(dict(result, pool=hint) if hint is not None else result))

    @app.post("/api/classes/{class_id}/equipment-compare")
    async def class_equipment_compare(class_id: str, body: dict = Body(...)):
        return await rates_then(class_id, body, features.EQUIPMENT_EXTRA_KEYS, features.validate_equipment_extras,
                                lambda svc, entry, clean, parsed: features.run_equipment(svc, entry, clean, parsed[0], parsed[1]),
                                features.EQUIPMENT_UNSUPPORTED, "equipment compare")

    @app.post("/api/classes/{class_id}/artifact-potentials")
    async def class_artifact_potentials(class_id: str, body: dict = Body(...)):
        return await rates_then(class_id, body, features.POTENTIALS_EXTRA_KEYS, features.validate_potentials_extras,
                                lambda svc, entry, clean, parsed: features.run_potentials(svc, entry, clean, parsed),
                                features.POTENTIALS_UNSUPPORTED, "artifact potentials")

    return app


app = create_app()
