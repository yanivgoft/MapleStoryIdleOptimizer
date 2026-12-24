# api/ - stateless FastAPI layer over `engine/`

Pure HTTP wrapper: no database, no sessions.  Everything a request needs is in the request.

```
GET  /api/health
GET  /api/classes                                  [{id, name, family, stat_identity, artifacts_modelled, status}]  (every class, discovered from engine/classes/*.py - the first 12 are workbook-verified, the Cygnus classes engine-native;
                                                   status = {companions, artifacts, stat_values}: what is modelled)
GET  /api/classes/{id}/schema                      engine schema(): fields (label/group/type/unit/default/applicable/options/computed), dps_rows, artifacts
GET  /api/classes/{id}/defaults?content_type=...   workbook defaults resolved for a content type
POST /api/classes/{id}/compute                     body: inputs dict -> engine result (boss_dps, normal_dps, weights, skills, companion, derived, `timeline.plan_vs_plain`, ... and `total_dps`, the dollar blend the app never shows: "DPS display rule" below)
POST /api/classes/{id}/sensitivity                 body: the compute inputs + optional which / companion_comparison_level / artifact_stars / artifact_lines -> stat values (below); 501 for classes without them;
                                                   `?stream=1` (or `Accept: application/x-ndjson`) streams the rows as they are calculated ("Streamed stat values" below)
GET  /api/classes/{id}/sensitivity/meta            stat list (key, label, type, step, semantic note), artifact toggle list, parts, CDR milestones, metric definitions
GET  /api/classes/{id}/cubes/meta                  slots, rarities, stat options per slot, pity caps (Potential vs Bonus Potential), milestones + the equipment-compare and artifact-potential tables
POST /api/classes/{id}/cubes                       body: the compute inputs + gear (+ only) -> cube optimizer rows (below); 501 for classes without stat values
POST /api/classes/{id}/cubes/prepare               the same body -> NDJSON stream: the pricing the first `/cubes` request would build, with progress (the `/cubes` requests that follow find it cached)
POST /api/classes/{id}/equipment-compare           body: the compute inputs + current / new equip -> % gain of each, delta
POST /api/classes/{id}/artifact-potentials         body: the compute inputs + potentials -> DPS gain of every artifact potential line, per artifact total
POST /api/classes/{id}/companion-replay             body: the compute inputs (World Boss, timeline, an owned companion) + `companion_levels` -> the chosen companion's plan replayed with every owned companion; runs in the stat values' worker pool under `MSI_SENS_TIMEOUT_S` (504) and counts against their rate limit
GET  /api/docs                                     Swagger UI
```

A class is any `engine/classes/<id>.py` exposing `compute`, `defaults`, `schema`; it appears at startup (a module that fails to import is
logged and skipped).

## Compute inputs and validation

Body = flat inputs dict (`schema().fields[].key`).  Missing keys take the content type's defaults; `null` on a numeric field reads as 0; fields
that do not apply to the content type are forced to `null`; computed fields are ignored; unknown keys are rejected.  An optional
`"artifacts": [{"key": <id or display name or "(none)">, "star": 0..5|"Not Unlocked"|null}, ...]` (<= 5 slots = `schema.artifacts.max_slots`; the workbooks have 4, see `engine/README.md` "Fifth artifact slot") is accepted for classes whose
schema says `artifacts_modelled`; for every other class `artifacts` gets a clear
`422 {field: "artifacts", message: "artifacts are not modelled for this class yet"}`.  Types/enums/ranges are checked against the schema (`api/validation.py`): numeric bounds are each field's own `min` / `max`
(`engine/common/schema.py` `FIELD_BOUNDS`, deliberately permissive; a blank Level / PvP Fight Length is 'is required'); `chapter_stage` may also arrive as a JSON number; bad input gives

```json
422 {"detail": "Invalid inputs", "errors": [{"field": "level", "message": "must be between 1 and 300"}, ...]}
```

An optional boolean `"typed_includes_artifacts"` (not a schema field, like `artifacts`; every compute-input endpoint takes it) says that the typed stats are the in-game preset page values, which already contain the equipped artifacts' bonus.
**The API fills it `true` when a request omits it** (the web never sends it); `false` asks for the workbooks' convention (live artifacts added on top of the typed values); anything but a boolean is `422 {field: "typed_includes_artifacts", message: "must be true or false"}`.
With `true` the result's `artifacts.typed` = `{includes_artifacts, notes, typed, base, amounts}` (what was stripped; `notes` e.g. `typed_below_artifact:<id>`); Calculator, Stat values, Cubes, Equipment compare and Artifact potentials all price the same
character (their `baseline_total` is the compute result's `total_dps`, the internal dollar blend).  See `engine/README.md` "Typed stats include the equipped artifacts".

**DPS display rule** (owner, 2026-12-23).  The app never shows `total_dps` (the dollar blend `(1-w) boss + w normal` of the two branches: a cast among 15 normal monsters is worth far more dollars than the same cast on the boss).  It shows `boss_dps` and `normal_dps`
SEPARATELY - both where the content counts both phases, one figure otherwise - and every other DPS amount as a % (a skill's share of ITS OWN branch, or the growth blended by the time weights).  The API keeps sending every field (goldens, tests and pins use `total_dps`); two additive,
optional fields tell the client what to show: `weights` = `{boss, normal}` (the time weights of the branches, they add up to 1: both strictly between 0 and 1 = Breakthrough / Hero Dungeon, `{1, 0}` = a boss fight or a PvP duel (`derived.monster_type` "pvp"), `{0, 1}` = EXP / Equipment Dungeon,
Chapter Hunt) and, for a timed fight whose plan holds casts or fixes an order, `timeline.plan_vs_plain` = `{boss_pct, normal_pct}` (the relative change in % of the plan's boss-only and normal-only DPS over the plain rotation, `engine/common/plain_reference.py`; a side is `null` when the plain rotation has no DPS there; absent in Average mode, without a plan and when the plan equals the plain rotation).
Only `compute` pays the one extra plain-rotation evaluation (memoised); Stat values, Cubes, Equipment compare and Artifact potentials never do.

**Inputs the app removed on 2026-12-17** (the model knows them, or they are a `MISSING_DATA.md` row): `rush_walk`, `icy_mp`, `timeline_summon`, `timeline_shield`.  A saved profile / old client may still send them: they are accepted and dropped silently (`validation.REMOVED_KEYS`, no 422, the result is the same as without them).  `timeline_mode` is a HIDDEN schema field (`"hidden": true`; the UI never shows it, it stays an API parameter for tests / goldens / fixtures; default `Timeline`).  **Total MP is required** (schema `min` 1, default 30,000 = `engine/data/mp_defaults.py`; the engine itself still reads 0 as unlimited MP): a blank / 0 value is replaced by the placeholder and `compute` adds a message to `result["notes"]` (`validation.PLACEHOLDER_KEYS`); `defaults` and `schema` carry the placeholder (`registry.app_schema`).

An engine failure is `500 {"detail": "computation failed for these inputs"}` (the traceback goes to the log only).  Other statuses: 404 unknown
class, 413 body too large, 429 rate limited (+ `Retry-After`).

## Stat values (`/sensitivity`)

`POST /api/classes/{id}/sensitivity` runs `engine.sensitivity.run` on the validated inputs (same body and validator as `/compute`, including `artifacts`) and returns its
result: `baseline_total`, `normal_weight` and the requested parts `stats` (27 rows: `current`, `new`, `dps_gain`, `pct_gain`, `units_per_1pct` = units of the stat for +1% DPS,
**lower = more valuable per unit**, `null` = n/a), `artifacts` (36 equip toggles + ranking), `companions`, `summon_time`, `cdr`.  Extra optional body keys (everything else is a
compute input): `which` (non-empty list of `stats | artifacts | companions | summon_time | cdr`, default all; the UI asks for `stats` first and the rest lazily),
`companion_comparison_level` (whole number, level of every companion in the comparison table; default: the chosen companion's level), `companion_levels` (`{companion name: 0..18}`, 0 = not unlocked, a
companion left out takes `companion_comparison_level` / the chosen companion's level; the web Companions tab sends all 16), `companion_potential_lines_pct` (number >= 0: summoning-time % of boots lines already
inside `companion_summon_time_increase_pct`; the `summon_time` table measures against none of them) and `artifact_stars` (`{artifact id: 0..5 |
"Not Unlocked" | null}`, stars of artifacts that are not equipped).  NaN / inf become `null`.

* `501 {"detail": "stat values are not modelled for this class yet"}` for classes without a sensitivity module (checked before validation; `GET .../sensitivity/meta` too).  The
  capability is `engine.sensitivity.supports(class_module)` if the engine grows one, else `registry.SENSITIVITY_CLASSES` (today `("fp_mage",)`; the single place to extend);
  it also drives `status.stat_values` in `GET /api/classes`.
* Validation errors are the same `422 {"detail": "Invalid inputs", "errors": [{field, message}]}` (extra keys included: `which`, `companion_comparison_level`, `companion_levels.<name>`, `companion_potential_lines_pct`, `artifact_stars.<id>`, `artifact_lines.<id>...`).
* A call costs ~0.5-1 s, so: its own per-IP limit (`MSI_RATE_LIMIT_SENS_PER_MIN`, default 20 per window, on top of the general limit; cache hits count too), an in-memory LRU+TTL result
  cache keyed by a hash of (class, canonical validated inputs, extras) - response header `X-Cache: HIT | MISS` -, at most `MSI_SENS_WORKERS` (2) evaluations at a time and a
  `504 {"detail": "stat values took longer than N s; try again"}` guard after `MSI_SENS_TIMEOUT_S` (the worker thread cannot be killed; it finishes in the background and its result is
  discarded).  `GET .../sensitivity/meta` is static, cheap and not part of the sensitivity limit.

## Streamed stat values (`POST .../sensitivity?stream=1`, 2026-12-21)

Why: on a big class a full stat-value call takes tens of seconds (FP Mage Breakthrough: ~7 s to build the character, then ~25 s of rows, the Attack Speed row alone 9 - 16 s), and one long wait with no sign of life is the
worst answer.  The stream sends every row as soon as it is calculated.  The plain call above is unchanged (old clients, the cache's format); `?stream=1` - or an `Accept` header that names `application/x-ndjson` - selects
the stream.  Same body, same validation, same limits as the plain call: **422 / 501 / 404 / 413 / 429 are ordinary JSON responses with their status, sent before the stream starts** (a stream is ONE call for the
`MSI_RATE_LIMIT_SENS_PER_MIN` limit and for the CORS preflight).  `200` with `Content-Type: application/x-ndjson`, one JSON object per line, strict JSON (NaN / inf are `null`):

| `event` | when | fields |
|---|---|---|
| `plan` | first, at once (nothing is built yet) | `parts` (the asked parts in table order), `items` = `{part: [{key, label, cost}]}` (EVERY row of every part in table order: stat key / artifact id / companion name / summon total % / CDR value; `cost` = estimated work, relative units, only for a progress bar), `total` rows in all, `cost` |
| `base` | when the character is built (the placement choice happens ONCE per stream) | the top-level fields of the plain answer (`class_id`, `content_type`, `baseline_total`, `baseline_boss_total`, `baseline_normal_total`, `normal_weight`, `semantics`, `typed_notes`?) + `t` |
| `row` | per finished row | `part`, `index` (its table position), `key`, `row` (exactly as the final table has it; the ranking fields `rank_position` of artifact / companion rows are `null` until their part is complete), `done`, `total`, `cost_done`, `cost_total`, `t` (seconds since the stream started) |
| `part` | when a part is complete | `part`, `data` (the part exactly as the plain answer has it, ranking and notes included), the same counters |
| `done` | last | the counters; `cached` on `cubes/prepare` |
| `ping` | every `MSI_SENS_STREAM_PING_S` (10) seconds of silence | nothing (keeps idle proxies from cutting a long row; not progress) |
| `error` | instead of `done` | `status` (504 guard, 500 failure, 501) and `detail` (the same plain texts as the plain call, never a trace); rows already sent stay valid |

* **Order**: the rows come in order of their estimated work, cheap and high-value first (a stat's +1 step, artifacts, companions), the heavy probes last (cooldown decrease, the skill-level rows, Max MP, then Attack Speed's re-planned
  probes); the `part` events and the final tables keep the table order.  The rows are independent, so the tables are **bit-identical** to the plain call (`tests/golden/test_sensitivity_stream.py`).
* **Cache**: a finished stream stores the assembled result under the plain call's key (byte-identical to the plain answer, `X-Cache: MISS`); a stream whose result is cached is replayed at once as `plan`, `base`, one `part` per part (no
  `row` events), `done` (`X-Cache: HIT`); a plain call after a stream (or the reverse) is a hit.  A stream that ends in an error or is abandoned stores nothing.
* **Guards**: `MSI_SENS_TIMEOUT_S` (150) is an INACTIVITY guard (no event for that long ends the stream with `error` 504 "stat values took longer than N s; try again"; a long run that keeps producing rows is fine) and
  `MSI_SENS_STREAM_CAP_S` (default 0 = 4 x the guard) a hard cap on the whole stream.  Cloud Run's own `--timeout` (300 s in `deploy/deploy_api.sh`) cuts first when it is the smaller one: the client then sees a connection that
  ended before `done` and keeps the rows it has.  A client that goes away (aborted fetch) cancels the stream: the worker stops before its NEXT row (a thread cannot be killed, the row in progress is finished).
* **No buffering**: the response is chunked (no `Content-Length`), `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`; with `Accept-Encoding: gzip` every line is compressed on its own sync-flush boundary by the app
  itself (`Content-Encoding: gzip`; the GZip middleware leaves an already encoded response alone), so no proxy or middleware version has to be trusted to flush.  Pure ASGI middlewares only (no `BaseHTTPMiddleware`).  Cloud Run
  streams HTTP/1.1 chunked responses unbuffered; `api/Dockerfile` needs no change (no new file).  `api/tests/test_sensitivity_stream.py` drives the whole stack message by message (sockets are not needed to see WHEN the app sends).
* **`POST .../cubes/prepare`** (same body as `/cubes`, ignores `only`): the first `/cubes` request of a Calculate used to build the character's shared pricing (the stat values' `stats` rows + the pricing model: 6 - 17 s on FP Mage) before
  its first row.  `prepare` is that step as its own stream - the `plan` / `base` / `row` / `part` events of the `stats` part as progress (since 2026-12-24 only the 6 - 9 rows the pricing reads when nobody has the character's whole table, 0.7 s instead of 6 - 8 s: `engine.cubes.lines_rate_keys`, `MSI_CUBES_LIGHT_STATS`; a pool flight that exists is followed with its whole plan), then `{"event": "stage", "stage": "pricing"}` while the pricing model is built, then
  `done` (`cached: true` and no rows when the pricing was already there) - so the UI can show progress and the `/cubes` chunks that follow take ~0.4 s each.  Same guards; counted with the stat values' rate limit (one call of the
  same cost), not with the cube rows'.
* Equipment compare and Artifact potentials stay plain calls (the web puts the stat values stream, with its progress bar, in front of them): the character's rows come from the shared pool, see "Shared character pool" below.

## Shared character pool and pool hints (2026-12-21)

Why: the Stat values stream, `/cubes/prepare` + `/cubes`, Equipment compare and Artifact potentials each ran their own `engine.sensitivity` build of the SAME `stats` rows of a character (FP Mage: 6 - 20 s each, behind a spinner;
KNOWN_GAPS "Shared character pool").  Now there is ONE store, `api/pool.py`, and the rows are made once.

* **One character, one flight**: the key is the class + the cleaned inputs without the keys only the Sensitivity / Cubes layers read (`engine/common/memokey.py` `NON_MODEL_KEYS`: `artifact_stars`, `artifact_lines`, `companion_levels`,
  `companion_potential_lines_pct`, `mp_pct_potentials`) + the Max MP % total of the Cubes lines (the one extra that moves a stat row: the two MP rows).  The first request that needs the rows PRODUCES them (its own worker thread, the
  usual `run_iter`); every other one - a second stream, a plain call, `/cubes/prepare`, the pricing of a cube row, Equipment compare, Artifact potentials - FOLLOWS: it gets the rows that exist, waits for the rest, never starts a second
  copy.  A follower stream sends `plan`, `base`, the OTHER parts it computes itself (artifact ranking ...), then the stat rows as they arrive (a finished flight sends its `part` at once), `done` - the same events, counters renumbered over
  the whole request.  A producer whose client went away goes on while somebody follows and stops before its next row otherwise (an abandoned flight is taken over by the next request).  Answers are bit-identical to the old
  per-endpoint builds (`api/tests/test_pool_api.py` compares with the pool switched off).
* **Policy**: `MSI_POOL_ENTRIES` (32 characters, LRU; **0 = off**: every request builds its own rows, the pre-pool behaviour), `MSI_POOL_TTL_S` (600, from the END of the build), at most 4 Max MP % variants per character; a failed or
  abandoned flight is not kept.  Per instance, in memory (see the hint below for the other instance).  The result cache `sens_cache`, the `rates` / `pricing` caches and the cube row cache are unchanged on top of it.
* **Search memo**: the placement search that makes the baseline (2 - 5 s on FP Mage; the MP potion is the constant rule of `timeline.trigger_for`, no search) is memoised per EXACT inputs, so a Stat values call (`artifact_stars` in the inputs), a Cubes call (`mp_pct_potentials: 0.0`) and an
  Equipment call (neither) each searched again.  The memo key now ignores `NON_MODEL_KEYS` and treats a class's `model()` and its `_Model` as one builder.  This alone cut FP Mage's Equipment compare after the Stat values stream from
  13.6 s to 1.9 s.
* **Pool hint (cross-instance)**: Cloud Run runs up to two instances with in-memory caches.  After a character's rows exist the server answers with `pool` = `{v, cls, k, mp, rev, ctx, plan, sig}` (~1.6 KB): `ctx` = the rates the
  Equipment / Potentials / Cube pricing use (+ crit-cap facts), `plan` = the baseline's phase placement (`hold`; a plan issued before 2026-12-24 also carries `potion`: accepted, ignored), `k` = the hash of the character, `mp` its Max MP % total, `rev` the code revision (`K_REVISION`), `sig` =
  HMAC-SHA256 of all of it with `MSI_POOL_SECRET`.  Where: the `done` event of `sensitivity?stream=1` (also of a cached replay) and of `cubes/prepare`, the JSON of `equipment-compare` and `artifact-potentials` (not the plain
  `/sensitivity` answer, which stays byte-identical to its cache).  The client sends it back as the extra key **`pool_hint`** of `equipment-compare`, `artifact-potentials`, `cubes` and `cubes/prepare`.  An instance that does not have the
  character checks it against the character IT computes from the request (class, cleaned inputs, Max MP % total, revision) and the HMAC; a match seeds its caches (no stat rows, no baseline searches: FP Mage Equipment compare on a
  cold instance 13 - 20 s -> ~0.3 s, identical numbers); a forged, edited, foreign-character or older-revision hint, or a malformed `pool_hint`, is silently ignored and the request builds as if there were none (never a 4xx).  Client
  numbers are never trusted unsigned.  `MSI_POOL_SECRET` unset = a random key per process (hints verify on the issuing instance only); `deploy/deploy_api.sh` generates one per deployment so both instances share it.  The Stat
  values stream itself still builds its rows on a cold instance (a hint carries the rates, not the 30 rows the page shows).

## Plan hint: the warm start of the placement search (2026-12-24)

`POST /api/classes/{id}/compute` answers with an additive field **`plan_hint`** = `{v, kind: "plan", cls, content, structure, rev, state, sig}` (about 2 - 4 KB; `sig` = HMAC-SHA256 of the rest with `MSI_POOL_SECRET`, `api/hint.py` `issue_plan`): the STATE of the plan the compute displays
(`engine/common/warm.py`: the hold entries, their gain over the plain rotation, their macro signature, the id of the character's structure and its numbers).  The client sends it back as the optional key **`plan_hint`** of the next `compute` of the same profile and
content AND of every tab request (`sensitivity`, `cubes`, `cubes/prepare`, `equipment-compare`, `artifact-potentials`; not validated as an input, removed from the body first).  A hint this deployment issued for this class and content type is verified (`verify_plan`) and its state becomes the hidden
engine input `_plan_hint` of that request; anything else - unsigned, forged, edited, another class / content / older revision, a pool hint, a malformed value, `null` - is IGNORED and the request is exactly what it is without one (never a 4xx).

* **A hint of another character of the same structure** (everything that is not a plain number is equal, the numbers within `warm.MAX_CHANGE`): the placement search starts from its plan when the plan keeps its macro structure here (`engine/common/macro.py`) - a repeated compute at 17 - 25 % of the CPU time of the full search (KNOWN_GAPS "Performance 2026-12-24").
* **A hint of exactly this character**: its plan IS the plan (the tabs price the plan of the displayed compute).
* `compute` is a pure function of (inputs, hint): the same inputs and the same hint give the same answer on any instance; without a hint nothing changes (bit-identical).  The hint is part of the cleaned inputs, so the pool, the result caches and the pool hint tell two plans of the same inputs apart.

## Cubes, Equipment compare, Artifact potentials

Same capability gate as `/sensitivity` (`registry.SENSITIVITY_CLASSES`, today FP-Mage; the stat prices come from the sensitivity module): every other class answers
`501 {"detail": "... is not modelled for this class yet"}` on all four routes (checked before validation), and the web tabs show "not available for this class yet".  All three bodies
are the compute inputs (same validator, incl. `artifacts`) plus extra keys (anything else is a compute input; 422 `{detail: "Invalid inputs", errors: [{field, message}]}` as everywhere).
The code is `api/features.py` (validation, meta, pricing caches, the three computations); the maths is `engine/cubes.py`, `equipment.py`, `potentials.py`.

* `GET .../cubes/meta` (static, cheap, not rate limited with the others): `slots` [{key, label}] (every slot of `engine.cubes.CUBE_SLOTS`: the workbooks' 15 + the engine-only `neck2` "Necklace 2", last), `workbook_slots` (the 15 of the frozen workbooks), `max_rows`, `potential_types`, `rarities` [{key, label}] (`normal` .. `mystic`), `stats` (every stat selectable on a line),
  `stats_by_slot` (what the slot can roll; Skill Cooldown Decrease only on the hat, Buff Duration Increase only on the belt, like the other slot-exclusive lines), `roll_values` {`ALL` | slot: {rarity: {line `1`..`3`: {stat: [[value, prime], ...]}}}} (the values a line can show, prime first then descending: the pool shared by every slot once + each slot's own additions, ~18 KB / ~2 KB gzipped; a client merges `ALL` and the slot), `pity_caps` {Potential | Bonus Potential: {rarity: cap}} (**separate tables**, CLAUDE.md item 17), `upgrade_rates`, `milestones` (24 cube counts), `max_cubes`,
  `csv_columns`, `limits`, `equipment` {stats (21), lines (5)} and `artifact_potentials` {rarities, stats, values {stat: {rarity: value}}, line_min_star, artifacts [{key, label, rank, lines, default_star}]}.
* `POST .../cubes`: extra keys `gear` = list of `{slot, potential_type: "Potential"|"Bonus Potential", rarity: normal|rare|epic|unique|legendary|mystic (case-insensitive), pity: whole number >= 0,
  lines: [{stat, value} x <= 3]}` (any row may be omitted = normal, pity 0, no lines; a (slot, type) pair once; stats from `meta.stats` or "(none)"; values 0 .. 1e6) and `only` = which rows to compute (slot ids
  = both tracks, and / or `{slot, potential_type}` objects; default all slots x 2 tracks).  The engine always sees the whole gear (the other rows' summoning-time lines move the pricing), `only` just limits the work, so the UI
  asks a few slots at a time and shows rows as they arrive.  Answer: `{class_id, baseline_total, milestones, csv_columns, backend, notes, rows: [engine.cubes.recommend row: slot, potential_type, rarity, pity, lines,
  current_value(_pct), line_loss[3] / line_loss_pct[3] / row_loss(_pct) (real DPS lost by removing one held line / the row's lines), smallest_n, n_for_50pct, n_for_75pct, milestone_ev{n}, milestone_ev_pct{n}, ev_pct_by_cubes[0..max_cubes]]}` in the script's CSV order (Potential first, then Bonus Potential, each by smallest N, never-positive last);
  `ev_pct_by_cubes` (added 2026-11-24, 6 significant digits, index n = EV as % of the baseline DPS after n cubes, the time-weighted growth) lets the web app price an exact typed cube count without another request (~8 KB per row: a 6-row chunk grows from ~9 KB to ~57 KB, gzip from ~3.7 KB to ~24.5 KB; clients fall back to the milestones when it is absent).  `null` = not reached within `max_cubes`.  A character's prices (sensitivity stats + CDR + summon-time parts, ~1 s) are built once and cached, so every later chunk of the same character costs only its own rows
  (~0.2 s per row without numpy; the full 32 rows ~3-7 s).  Results are cached PER ROW (key = hash of class, validated inputs, the gear's total summoning-time %, the row's own state and the summoning time on the
  other rows) in an LRU+TTL cache: `X-Cache: HIT` (all rows cached) / `PARTIAL` / `MISS`; editing one slot re-computes only that slot.
* `POST .../equipment-compare`: extra keys `current` / `new` = `{attack: number >= 0 (the fixed Attack line), lines: [{stat, value} x <= 5]}` (stats from `meta.equipment.stats` or "(none)").  Answer: the engine's
  `compare` (`current` / `new` {rows (6: stat, value, gain, first, group, factor), total_gain, pct}, `delta_pct`, `delta_dps`, `better`) + `baseline_total`, `crit_rate_total`, `crit_priced_as_crit_damage`
  (Critical Rate priced as Critical Damage at a live crit total >= 100% unless Ring of Cycles / Book of Ancient is equipped) and `rate_by_stat`.
* `POST .../artifact-potentials`: extra key `potentials` = `{artifact id: {star?: 0..5 | "Not Unlocked" | null, lines: [{rarity: Rare|Epic|Unique|Legendary|Mystic|Mystic (Prime), stat}]}}` (<= 2 lines for Epic /
  Unique artifacts, 3 for Legendary; line n counts from its rank's star (Epic 2 / 4, Unique 1 / 3, Legendary 1 / 3 / 5); an artifact in `artifacts` takes its slot's star unless the entry has its own `star`; unlisted artifacts are at the workbook default).  Answer:
  `{class_id, baseline_total, rows: [key, label, rank, equipped, star, lines [{rarity, stat, active, gain, gain_pct}], total, total_pct] for all artifacts, weights_used}`; `gain_pct` / `total_pct` (additive, 2026-12-24) are the value in % of today's DPS = the TIME-WEIGHTED growth
  `(1-w') boss_new/boss_base + w' normal_new/normal_base - 1` in a content where both phases count (Breakthrough, Hero Dungeon; `w'` = `weights_used.normal`, the same band as Cubes / Equipment compare), the growth of the one branch otherwise - what the app shows; `gain` / `total` / `baseline_total` keep the units of the character's Total (`gain / baseline_total` = the growth, never a dollar-blend difference of two Totals in a mixed content).  The `total`s are exactly what
  `engine.sensitivity` takes as `inputs["artifact_potential_gain"]`.  **`include_potentials` on `/sensitivity` was deliberately NOT added** (a boolean flag would need the potentials state anyway); 2026-11-25 the ranking got the lines through an explicit optional extra instead: `POST .../sensitivity` takes `artifact_lines` (the same `{artifact id: {star?, lines: [{rarity, stat}]}}` shape as `potentials` above, errors reported as `artifact_lines.<id>...`).  The engine prices them at the character's own stat rates (one extra ~30 ms stats pass when only `artifacts` is asked) and adds them to that artifact's equip / removal row (`potential_gain` on the row); the key is part of the cache key, absent = byte-for-byte the old answer.  Reason: an EQUIPPED artifact's value is what removing it loses, and its lines are real stats of the preset (Arwen's Glass Shoes read 0% once its +40% summoning time was past the companion's last step, although it carried lines).
* **`weights_used`** (additive, 2026-12-24) in the answers of `cubes`, `equipment-compare` and `artifact-potentials` - the three LONG-TERM tabs: `{boss, normal, clamped, derived: {boss, normal}, band: [0.3, 0.7]}`, the boss / normal-monster weights their percentages were blended with.  Where both phases count (Breakthrough, Hero
  Dungeon) the derived normal weight is clamped into the band (each side keeps at least 30 %; `clamped` true, `derived` = what the character's own weights are); a single-branch content and everything inside the band are unchanged.  The artifact potentials read the same weights (their `gain_pct` is the time-weighted growth at them; `baseline_total` stays the character's own Total).  `compute`, `sensitivity` (Stat
  values, artifacts, companions) and the plan keep the derived weights.  Engine: `engine/common/weight_band.py`, KNOWN_GAPS "Long-term pricing weight band".
* Protections: `/cubes` has its own per-IP limit (`MSI_RATE_LIMIT_CUBES_PER_MIN`, 20: a full UI Calculate is 5 requests; cache hits count), its own worker pool (`MSI_CUBES_WORKERS`, 2 evaluations at a time, the rest queue)
  and `504 {"detail": "cube optimizer took longer than N s; try again"}` after `MSI_CUBES_TIMEOUT_S` (150; the worker thread finishes in the background, a timed-out chunk is not cached).  `equipment-compare` and
  `artifact-potentials` are cheap once the character's stat prices are cached (the live UI calls them while you type), so they share a looser per-IP limit (`MSI_RATE_LIMIT_COMPARE_PER_MIN`, 60); a cache miss runs one
  sensitivity `stats` pass in the sensitivity worker pool under `MSI_SENS_TIMEOUT_S` (504 `equipment compare took longer than ...`).  500 never leaks a trace; 429 carries `Retry-After`.

## Configuration (environment)

| variable | default | meaning |
|---|---|---|
| `PORT` | 8080 (Docker) | listen port (Cloud Run sets it) |
| `MSI_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | comma list of allowed origins (`*` = any) |
| `MSI_RATE_LIMIT_PER_MINUTE` | 120 | per-IP sliding window on `/api/*` except health; 0 disables (in memory, per instance) |
| `MSI_RATE_LIMIT_WINDOW_S` | 60 | window length |
| `MSI_MAX_BODY_BYTES` | 65536 | request body cap |
| `MSI_RATE_LIMIT_SENS_PER_MIN` | 20 | per-IP limit of `POST .../sensitivity` (same window as above); 0 disables |
| `MSI_SENS_CACHE_ENTRIES` | 128 | LRU size of the sensitivity result cache; 0 disables |
| `MSI_SENS_CACHE_TTL_S` | 600 | lifetime of a cached sensitivity result |
| `MSI_SENS_TIMEOUT_S` | 150 | request guard of `/sensitivity` (504 after this) |
| `MSI_SENS_WORKERS` | 2 | sensitivity evaluations running at the same time |
| `MSI_RATE_LIMIT_CUBES_PER_MIN` | 20 | per-IP limit of `POST .../cubes` (same window); 0 disables |
| `MSI_RATE_LIMIT_COMPARE_PER_MIN` | 60 | per-IP limit of `POST .../equipment-compare` and `.../artifact-potentials`; 0 disables |
| `MSI_CUBES_CACHE_ENTRIES` | 256 | LRU size of the per-row cube result cache (a full call = 32 rows); 0 disables it and the pricing caches |
| `MSI_CUBES_CACHE_TTL_S` | 600 | lifetime of a cached cube row / character pricing |
| `MSI_CUBES_TIMEOUT_S` | 150 | request guard of `/cubes` (504 after this) |
| `MSI_CUBES_WORKERS` | 2 | cube evaluations running at the same time |
| `MSI_POOL_ENTRIES` | 32 | characters whose stat rows the shared pool keeps (api/pool.py); 0 disables the pool |
| `MSI_POOL_TTL_S` | 600 | lifetime of a pooled character, from the end of its build |
| `MSI_PLAN_HINT` | 1 | the signed plan hint of `compute` (section "Plan hint"): 0 = none is issued and a received one is ignored (every request runs the full placement search) |
| `MSI_CUBES_LIGHT_STATS` | 1 | the cube pricing (`/cubes/prepare`, `/cubes`) builds only the stat rows it reads (6 - 9 of the 29 / 31: `engine.cubes.lines_rate_keys`) when nobody has the character's whole Stat values table; 0 = it always goes through the pool's whole table, as before 2026-12-24 (the numbers are the same either way) |
| `MSI_POOL_SECRET` | unset | HMAC key of the signed pool and plan hints; set the same value on every instance (`deploy/deploy_api.sh` generates one per deployment); unset = random per process |
| `MSI_PROXY_HOPS` | 0 | trusted reverse proxies in front; >0 reads the client IP from `X-Forwarded-For` (verify the right count on Cloud Run before relying on it) |
| `MSI_LOG_LEVEL` | INFO | one JSON line per request (`event`, `id`, `method`, `path`, `status`, `ms`, `ip`) on stdout |
| `MSI_INCLUDE_UNPUBLISHED` | unset | `1` = also serve the classes whose engine module exports `PUBLISHED = False` (classes under development). Unset (production, the Docker image, `deploy/`) = they are hidden: not in `GET /api/classes`, every `/api/classes/<id>/...` route answers 404 `unknown class`, `/api/health` does not count them. `tests/run_all.py` and `api/tests/conftest.py` set it so such a class is still tested; `web/scripts/gen_fixtures.py --include-unpublished` sets it for fixture generation |

## Run / test

```bash
python3 -m venv .venv && .venv/bin/pip install -r api/requirements-dev.txt
.venv/bin/uvicorn api.main:app --reload --port 9000          # from the REPOSITORY ROOT
.venv/bin/python -m pytest api/tests -q                      # FP-Mage golden + validation/limits/CORS (test_api.py); every class the API lists: list, schema, defaults x10 content types,
                                                             # compute, companions, artifacts 422, golden totals (test_all_classes.py); stat values (test_sensitivity.py): golden vs the engine,
                                                             # which / options, 501, meta, cache hit + expiry, own rate limit, validation, 500 / 504;
                                                             # cube features (test_cubes.py): golden vs engine.cubes / equipment / potentials, meta, 501, validation, row cache, own limits, 500 / 504, worker cap
```

## Docker (Cloud Run)

`api/Dockerfile` (python:3.11-slim) must be built with the repository root as context:
`docker build -f api/Dockerfile -t msi-api .`  It copies `engine/`, the three `src/` modules the engine imports (`companion_kits`,
`companion_python_model`, `status_timeline`), `data/factor_table.json`, `data/cube_potential_data.json` (the cube roll tables) and the API modules (`cache`, `features`, `main`, `middleware`, `registry`, `settings`, `validation`), and runs `uvicorn` on `$PORT`.  The ignore rules
are in `api/Dockerfile.dockerignore` (BuildKit's per-Dockerfile ignore file; a builder that only reads a `.dockerignore` at the context
root needs that file copied there).  Not built or run so far.
