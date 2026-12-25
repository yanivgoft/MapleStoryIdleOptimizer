"""Cube optimizer, Equipment Compare and Artifact potential lines: request validation, static metadata and the (cached) pricing they share.

The engine does the maths (``engine.cubes`` / ``engine.equipment`` / ``engine.potentials``); this module only

* validates the extra body keys (``gear`` / ``only`` | ``current`` / ``new`` | ``potentials``) against the engine's own tables (slots, rarities, stat lists),
* builds ``GET .../cubes/meta`` (everything the UI needs to render the three editors without computing anything),
* prices stats once per character: ``rates_context`` (Sensitivity column H + the live crit-cap facts; used by Equipment Compare and Artifact potentials) and
  ``cubes_pricing`` (the cube optimizer's ``Pricing``, incl. the CDR curve and the summoning-time model).  Both are expensive (~1-3 s: they run the
  sensitivity module), so they are kept in small in-memory LRU+TTL caches, which is what makes "request the rows slot by slot" cheap after the first call.

Class capability = the sensitivity module's (``ClassEntry.supports_sensitivity``, ``registry.SENSITIVITY_CLASSES``): pricing comes from it.  Classes get their own
potential / equipment stat -> sweep-key maps through ``STAT_TO_KEY_BY_CLASS`` (empty = the engine's FP-Mage / INT defaults).
"""
import json
import os
import logging
import math
import threading

from . import hint as hint_mod
from . import pool as pool_mod
from .cache import TTLCache, cache_key

log = logging.getLogger("msi.features")

try:                                                     # a broken engine module only disables these three features (they answer 501)
    from engine import artifacts as artifact_engine, cubes, equipment, potentials
    from engine.data import artifacts as artifact_data
except Exception:                                        # noqa: BLE001
    log.exception("engine.cubes / equipment / potentials failed to import; cube features disabled")
    cubes = equipment = potentials = artifact_data = artifact_engine = None

CUBES_UNSUPPORTED = "cube recommendations are not available for this class yet"
EQUIPMENT_UNSUPPORTED = "equipment compare is not modelled for this class yet"
POTENTIALS_UNSUPPORTED = "artifact potentials are not modelled for this class yet"
ZERO_DPS = "DPS is 0"                # the marker of a character that does no damage: the API turns it into a 422 (the app shows no dollar total, so the words are plain)

# class id -> {"cubes": {...}, "equipment": {...}, "potentials": {...}, "cubes_sub_stat_pct": {...}} stat -> sweep key maps (None / missing = the engine's default tables,
# which are FP-Mage's).  The maps live in the class's Sensitivity spec (``SensSpec.stat_to_key``, engine/sens_specs/<class>.py); a class with maps is listed here.
try:
    from engine import sens_specs
    STAT_TO_KEY_BY_CLASS = {cid: sens_specs.get(cid).stat_to_key for cid in sens_specs.CLASS_IDS if sens_specs.get(cid) is not None and sens_specs.get(cid).stat_to_key}
except Exception:                                        # noqa: BLE001
    log.exception("engine.sens_specs failed to import; per-class stat maps disabled")
    STAT_TO_KEY_BY_CLASS = {}

SLOT_LABELS = {
    "head": "Head", "cape": "Cape", "chest": "Chest", "shoulders": "Shoulders", "legs": "Legs", "belt": "Belt", "gloves": "Gloves", "boots": "Boots",
    "ring": "Ring", "neck": "Necklace", "eye-accessory": "Eye accessory", "ring2": "Ring 2", "face": "Face accessory", "earrings": "Earrings", "pocket": "Pocket",
    "neck2": "Necklace 2",
}
RARITY_LABELS = {"normal": "Normal", "rare": "Rare", "epic": "Epic", "unique": "Unique", "legendary": "Legendary", "mystic": "Mystic"}
MAX_PITY = 10000
MAX_LINE_VALUE = 1_000_000.0
MAX_ATTACK = 1e12
STAR_OPTIONS = (0, 1, 2, 3, 4, 5, 6, 7, "Not Unlocked")      # 6 and 7: Legendary artifacts only (patch 2026-11-26), see engine.artifacts.max_star


def available():
    return cubes is not None and equipment is not None and potentials is not None


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _num(v, name, errors, lo=0.0, hi=MAX_LINE_VALUE):
    """Finite number within [lo, hi] (``None`` reads as 0, like a blank cell); appends to ``errors`` and returns 0.0 otherwise."""
    if v is None:
        return 0.0
    if not _is_number(v) or (isinstance(v, float) and not math.isfinite(v)):
        errors.append({"field": name, "message": "must be a number"})
        return 0.0
    if v < lo or v > hi:
        errors.append({"field": name, "message": f"must be between {lo:g} and {hi:g}"})
        return 0.0
    return float(v)


def split_body(body, keys):
    """``(compute body without the extra keys, {extra key: raw value})``; a non-dict body is returned unchanged for the compute validator to reject."""
    if not isinstance(body, dict):
        return body, {}
    extras = {k: body[k] for k in keys if k in body}
    return {k: v for k, v in body.items() if k not in extras}, extras


# ----------------------------------------------------------------------------------------------------------------------------------------------
# Cubes
# ----------------------------------------------------------------------------------------------------------------------------------------------
CUBES_EXTRA_KEYS = ("gear", "only", "pool_hint", "plan_hint")        # ``pool_hint``: the signed hint of api/hint.py (checked by ``PricingService.seed``, never validated here)


def _validate_lines(raw, name, errors, stats, n):
    """Up to ``n`` ``{stat, value}`` lines -> ``n`` (stat, value) tuples (missing lines = "(none)", 0)."""
    out = []
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        errors.append({"field": name, "message": f"must be a list of up to {n} {{stat, value}} lines"})
        return [(cubes.NONE_STAT, 0.0)] * n
    if len(raw) > n:
        errors.append({"field": name, "message": f"at most {n} lines"})
    for i, ln in enumerate(raw[:n]):
        lname = f"{name}[{i}]"
        if not isinstance(ln, dict):
            errors.append({"field": lname, "message": "must be an object {stat, value}"})
            out.append((cubes.NONE_STAT, 0.0))
            continue
        extra = set(ln) - {"stat", "value"}
        if extra:
            errors.append({"field": lname, "message": f"unknown keys: {', '.join(sorted(extra))}"})
        stat = ln.get("stat")
        if stat is None or stat == "":
            stat = cubes.NONE_STAT
        if not isinstance(stat, str) or (stat != cubes.NONE_STAT and stat not in stats):
            errors.append({"field": f"{lname}.stat", "message": "unknown stat"})
            stat = cubes.NONE_STAT
        value = _num(ln.get("value"), f"{lname}.value", errors)
        out.append((stat, 0.0 if stat == cubes.NONE_STAT else value))
    while len(out) < n:
        out.append((cubes.NONE_STAT, 0.0))
    return out


def validate_gear(raw):
    """``(full gear rows, errors)``.  ``raw`` = list of ``{slot, potential_type, rarity, pity, lines: [{stat, value} x <=3]}`` (every key but ``slot`` optional;
    a (slot, potential type) pair may appear once).  The result always holds every slot of ``cubes.CUBE_SLOTS`` (the 15 of the workbooks + the engine-only ``neck2``) x 2 potential types in ``cubes.default_gear()`` order: pairs the client
    did not send stay at the blank state (normal, pity 0, no lines) - the other rows' lines matter for cross-row baselines (summoning time), so the engine
    always sees the whole gear."""
    errors = []
    rows = {(r["slot"], r["potential_type"]): r for r in cubes.default_gear()}
    if raw is None:
        return list(rows.values()), errors
    if not isinstance(raw, list):
        return None, [{"field": "gear", "message": "must be a list of {slot, potential_type, rarity, pity, lines}"}]
    if len(raw) > len(rows):
        errors.append({"field": "gear", "message": f"at most {len(rows)} rows ({len(cubes.CUBE_SLOTS)} slots x Potential / Bonus Potential)"})
        return None, errors
    stats = set(cubes.all_potential_stats())
    seen = set()
    for i, r in enumerate(raw):
        name = f"gear[{i}]"
        if not isinstance(r, dict):
            errors.append({"field": name, "message": "must be an object"})
            continue
        extra = set(r) - {"slot", "potential_type", "rarity", "pity", "lines"}
        if extra:
            errors.append({"field": name, "message": f"unknown keys: {', '.join(sorted(extra))}"})
        slot, ptype = r.get("slot"), r.get("potential_type", "Potential")
        if slot not in cubes.CUBE_SLOTS:
            errors.append({"field": f"{name}.slot", "message": f"must be one of: {', '.join(cubes.CUBE_SLOTS)}"})
            continue
        if ptype not in cubes.POTENTIAL_TYPES:
            errors.append({"field": f"{name}.potential_type", "message": f"must be one of: {', '.join(cubes.POTENTIAL_TYPES)}"})
            continue
        if (slot, ptype) in seen:
            errors.append({"field": name, "message": f"duplicate row for {slot} / {ptype}"})
            continue
        seen.add((slot, ptype))
        rarity = r.get("rarity", "normal")
        rarity = rarity.strip().casefold() if isinstance(rarity, str) else rarity
        if rarity not in cubes.RARITY_ORDER:
            errors.append({"field": f"{name}.rarity", "message": f"must be one of: {', '.join(cubes.RARITY_ORDER)}"})
            rarity = "normal"
        pity = r.get("pity", 0)
        if pity is None:
            pity = 0
        if not _is_number(pity) or (isinstance(pity, float) and (not math.isfinite(pity) or pity != int(pity))):
            errors.append({"field": f"{name}.pity", "message": "must be a whole number"})
            pity = 0
        elif pity < 0 or pity > MAX_PITY:
            errors.append({"field": f"{name}.pity", "message": f"must be between 0 and {MAX_PITY}"})
            pity = 0
        lines = _validate_lines(r.get("lines"), f"{name}.lines", errors, stats, 3)
        rows[(slot, ptype)] = dict(slot=slot, potential_type=ptype, rarity=rarity, pity=int(pity), lines=lines)
    return (list(rows.values()) if not errors else None), errors


def validate_only(raw, gear):
    """``(sorted row indices into ``gear``, errors)``: ``only`` = list of slot ids (both potential types) and / or ``{slot, potential_type}`` objects; absent = every row."""
    if raw is None:
        return list(range(len(gear))), []
    errors = []
    if not isinstance(raw, list) or not raw:
        return None, [{"field": "only", "message": "must be a non-empty list of slot ids or {slot, potential_type} objects"}]
    wanted = set()
    for i, o in enumerate(raw):
        slot, ptype = (o, None) if isinstance(o, str) else ((o.get("slot"), o.get("potential_type")) if isinstance(o, dict) else (None, None))
        if slot not in cubes.CUBE_SLOTS or (ptype is not None and ptype not in cubes.POTENTIAL_TYPES):
            errors.append({"field": f"only[{i}]", "message": f"must be a slot id ({', '.join(cubes.CUBE_SLOTS)}) or an object {{slot, potential_type}}"})
            continue
        wanted.update((slot, t) for t in ([ptype] if ptype else cubes.POTENTIAL_TYPES))
    if errors:
        return None, errors
    return [i for i, g in enumerate(gear) if (g["slot"], g["potential_type"]) in wanted], []


def validate_cubes_extras(extras):
    """``(gear rows, only indices, errors)`` of a cubes request's extra keys."""
    gear, errors = validate_gear(extras.get("gear"))
    if errors:
        return None, None, errors
    only, errors = validate_only(extras.get("only"), gear)
    return gear, only, errors


def _num_out(v):
    return int(v) if float(v).is_integer() else v


def _roll_values_meta():
    """``{"ALL" | slot: {rarity: {line "1".."3": {stat: [[value, prime], ...]}}}}``: the values a line can roll, prime first then descending.  "ALL" is the pool shared by
    every slot, a slot key holds only that slot's own additions; a client merges the two for (slot, rarity, line) (``rollValueOptions`` in web/src/lib/cubes.ts)."""
    out = {}
    for (slot, rarity, line), stats in cubes.roll_values().items():
        by_stat = out.setdefault(slot, {}).setdefault(rarity, {}).setdefault(str(line), {})
        for stat, vals in stats.items():
            by_stat[stat] = [[_num_out(v), bool(p)] for v, p in sorted(vals.items(), key=lambda kv: (not kv[1], -kv[0]))]
    return out


_META = None


def cubes_meta():
    """Static metadata of ``GET .../cubes/meta`` (computed once per process): slots, rarities, stat options per slot, pity caps, milestones, equipment and
    artifact-potential tables.  Nothing here depends on the class's inputs."""
    global _META
    if _META is None:
        rates = cubes.rarity_rates()
        table = cubes.roll_table()
        all_stats = cubes.all_potential_stats()
        by_slot = {}
        for slot in cubes.CUBE_SLOTS:
            have = {s for (sl, _r, _l), entries in table.items() if sl in ("ALL", slot) for s, _v, _w in entries}
            by_slot[slot] = sorted(have)
        _META = {
            "slots": [{"key": s, "label": SLOT_LABELS.get(s, s)} for s in cubes.CUBE_SLOTS],
            "workbook_slots": list(cubes.WORKBOOK_CUBE_SLOTS),           # the slots of the Excel workbooks' PotentialCubes table (the rest are engine-only, e.g. neck2)
            "potential_types": list(cubes.POTENTIAL_TYPES),
            "rarities": [{"key": r, "label": RARITY_LABELS.get(r, r.title())} for r in cubes.RARITY_ORDER],
            "none_stat": cubes.NONE_STAT,
            "stats": all_stats,
            "stats_by_slot": by_slot,
            "roll_values": _roll_values_meta(),
            "pity_caps": {t: {r: int(v["max"]) for r, v in rates[t].items()} for t in cubes.POTENTIAL_TYPES},
            "upgrade_rates": {t: {r: v["rate"] for r, v in rates[t].items()} for t in cubes.POTENTIAL_TYPES},
            "milestones": list(cubes.CUBE_MILESTONES),
            "max_cubes": cubes.MAX_CUBES,
            "csv_columns": list(cubes.CSV_COLUMNS),
            "max_rows": len(cubes.CUBE_SLOTS) * len(cubes.POTENTIAL_TYPES),
            "limits": {"max_pity": MAX_PITY, "max_line_value": MAX_LINE_VALUE},
            "equipment": {"stats": list(equipment.DROPDOWN_STATS), "lines": equipment.N_LINES, "attack_stat": equipment.ATTACK_STAT, "none_stat": equipment.NONE_STAT},
            "artifact_potentials": {
                "rarities": list(potentials.RARITIES),
                "stats": list(potentials.POTENTIAL_STATS),
                "values": {s: dict(v) for s, v in potentials.VALUES.items()},
                "line_min_star": {rank: list(v) for rank, v in potentials.LINE_MIN_STAR_BY_RANK.items()},
                "default_rarity": potentials.DEFAULT_RARITY,
                "none_stat": potentials.NONE_STAT,
                "star_options": list(STAR_OPTIONS),
                "artifacts": [{"key": k, "label": label, "rank": artifact_data.ARTIFACT_RANK[k], "lines": potentials.num_lines(k),
                               "default_star": potentials.default_star(k), "max_star": artifact_engine.max_star(k)} for k, label in artifact_data.ARTIFACT_LABELS.items()],
            },
        }
    return _META


# ----------------------------------------------------------------------------------------------------------------------------------------------
# Equipment compare
# ----------------------------------------------------------------------------------------------------------------------------------------------
EQUIPMENT_EXTRA_KEYS = ("current", "new", "pool_hint", "plan_hint")


def _validate_equip(raw, name, errors):
    if raw is None:
        return {"attack": 0.0, "lines": []}
    if not isinstance(raw, dict):
        errors.append({"field": name, "message": "must be an object {attack, lines: [{stat, value} x <=5]}"})
        return {"attack": 0.0, "lines": []}
    extra = set(raw) - {"attack", "lines"}
    if extra:
        errors.append({"field": name, "message": f"unknown keys: {', '.join(sorted(extra))}"})
    attack = _num(raw.get("attack"), f"{name}.attack", errors, 0.0, MAX_ATTACK)
    lines = _validate_lines(raw.get("lines"), f"{name}.lines", errors, set(equipment.DROPDOWN_STATS), equipment.N_LINES)
    return {"attack": attack, "lines": lines}


def validate_equipment_extras(extras):
    """``((current, new), errors)`` - each ``{"attack", "lines": [(stat, value) x 5]}``."""
    errors = []
    cur = _validate_equip(extras.get("current"), "current", errors)
    new = _validate_equip(extras.get("new"), "new", errors)
    return (None if errors else (cur, new)), errors


# ----------------------------------------------------------------------------------------------------------------------------------------------
# Artifact potentials
# ----------------------------------------------------------------------------------------------------------------------------------------------
POTENTIALS_EXTRA_KEYS = ("potentials", "pool_hint", "plan_hint")


def validate_potentials_extras(extras):
    """``(state, errors)``: ``potentials`` = ``{artifact id: {"star": 0..5 (0..7 Legendary) | "Not Unlocked" | null (optional), "lines": [{rarity, stat} x <= 2 (3 for Legendary)]}}``;
    state = ``{artifact id: {"star"?: ..., "lines": [(rarity, stat)]}}`` (an absent ``star`` is kept absent: the engine's default by rank / the equip slot's star)."""
    raw = extras.get("potentials")
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return None, [{"field": "potentials", "message": "must be an object {artifact id: {star, lines}}"}]
    errors, state = [], {}
    stats = set(potentials.POTENTIAL_STATS)
    for art, s in raw.items():
        name = f"potentials.{art}"
        if art not in artifact_data.ARTIFACT_LABELS:
            errors.append({"field": name, "message": "unknown artifact"})
            continue
        if not isinstance(s, dict):
            errors.append({"field": name, "message": "must be an object {star, lines}"})
            continue
        extra = set(s) - {"star", "lines"}
        if extra:
            errors.append({"field": name, "message": f"unknown keys: {', '.join(sorted(extra))}"})
        entry = {}
        if "star" in s:
            star = s["star"]
            if star is not None and not (star in STAR_OPTIONS and not isinstance(star, bool)
                                         and (not isinstance(star, int) or star <= artifact_engine.max_star(art))):
                errors.append({"field": f"{name}.star", "message": "must be 0-5 (0-7 for Legendary artifacts), 'Not Unlocked' or null"})
            else:
                entry["star"] = star
        n = potentials.num_lines(art)
        raw_lines = s.get("lines")
        if raw_lines is None:
            raw_lines = []
        if not isinstance(raw_lines, list):
            errors.append({"field": f"{name}.lines", "message": f"must be a list of up to {n} {{rarity, stat}} lines"})
            raw_lines = []
        elif len(raw_lines) > n:
            errors.append({"field": f"{name}.lines", "message": f"at most {n} lines for this artifact ({artifact_data.ARTIFACT_RANK[art]})"})
        lines = []
        for i, ln in enumerate(raw_lines[:n]):
            lname = f"{name}.lines[{i}]"
            if not isinstance(ln, dict) or set(ln) - {"rarity", "stat"}:
                errors.append({"field": lname, "message": "must be an object {rarity, stat}"})
                continue
            rarity = ln.get("rarity", potentials.DEFAULT_RARITY)
            if rarity is None:
                rarity = potentials.DEFAULT_RARITY
            if rarity not in potentials.RARITIES:
                errors.append({"field": f"{lname}.rarity", "message": f"must be one of: {', '.join(potentials.RARITIES)}"})
                continue
            stat = ln.get("stat")
            if stat is None or stat == "":
                stat = potentials.NONE_STAT
            if not isinstance(stat, str) or (stat != potentials.NONE_STAT and stat not in stats):
                errors.append({"field": f"{lname}.stat", "message": "unknown stat"})
                continue
            lines.append((rarity, stat))
        entry["lines"] = lines
        state[art] = entry
    return (None if errors else state), errors


def validate_artifact_lines(raw):
    """``(state, errors)`` of the ``artifact_lines`` extra of POST .../sensitivity: the same shape as ``potentials`` of ``/artifact-potentials`` ({artifact id: {star?,
    lines: [{rarity, stat}]}}), the lines the user entered on the Artifacts tab; the engine prices them and adds them to the artifact's equip / removal row."""
    state, errors = validate_potentials_extras({"potentials": raw})
    for e in errors or []:
        e["field"] = e["field"].replace("potentials", "artifact_lines", 1)
    return state, errors


# ----------------------------------------------------------------------------------------------------------------------------------------------
# Pricing (expensive, cached)
# ----------------------------------------------------------------------------------------------------------------------------------------------
LIGHT_STATS = os.environ.get("MSI_CUBES_LIGHT_STATS", "1") != "0"        # the cube pricing builds only the stat rows it reads (``PricingService.light_keys``); "0" / False = the character's whole table through the pool, as before (kill switch, tests, measurements)


class PricingService:
    """The shared, cached pricing of a character: ``rates_context`` (stats part) and ``cubes_pricing`` (stats part + the pricing model).  Thread-safe; one build at a time per kind
    (a second request for the same key waits for the first and then hits the cache).  The character's STAT ROWS come from the shared ``pool`` (``api/pool.py``): the Stat values stream,
    ``/cubes/prepare``, Equipment compare and the cube pricing all read the same flight instead of each running its own ``engine.sensitivity`` build."""

    def __init__(self, ttl_s=600, rates_entries=32, pricing_entries=16, clock=None, pool=None, signer=None):
        kw = {} if clock is None else {"clock": clock}
        self.rates = TTLCache(rates_entries, ttl_s, **kw)
        self.pricing = TTLCache(pricing_entries, ttl_s, **kw)
        self.runners = TTLCache(pricing_entries, ttl_s, **kw)
        self.ctxs = TTLCache(rates_entries, ttl_s, **kw)       # rates contexts by (class, character, Max MP % total): derived from a pool flight or SEEDED by a verified hint
        self.plans = TTLCache(rates_entries, ttl_s, **kw)      # baseline plans (phase placement) taken over from a verified hint
        self.hints = TTLCache(rates_entries, ttl_s, **kw)      # issued hints
        self.light = TTLCache(rates_entries, ttl_s, **kw)      # the cube pricing's LIGHT stat rows by (class, character, Max MP % total): a handful of rows, not the table (``light_keys``)
        self.pool = pool if pool is not None else pool_mod.CharacterPool(0)         # (no pool = every build private: the pre-pool behaviour)
        self.signer = signer                                    # api.hint.HintSigner; None = no hints issued, none accepted
        self._rates_lock = threading.Lock()
        self._light_lock = threading.Lock()
        self.light_builds = 0                                 # light row sets made (tests / diagnostics)
        self._pricing_lock = threading.Lock()
        self._runner_lock = threading.Lock()
        self.rates_builds = self.pricing_builds = 0           # (tests / diagnostics)
        self.hints_seeded = 0

    # -- Sensitivity column H + the crit-cap facts ---------------------------------------------------------------------------------------------
    def rates_key(self, class_id, clean):
        return cache_key("rates", class_id, clean)

    def cached_rates(self, class_id, clean):
        hit = self.rates.get(self.rates_key(class_id, clean))
        if hit is None:                                       # a verified hint of another instance may have seeded the context
            hit = self.ctxs.get(self._ctx_key(class_id, clean, clean.get(pool_mod.MP_KEY)))
            if hit is not None:
                self.rates.put(self.rates_key(class_id, clean), hit)
        return hit

    def _ctx_key(self, class_id, clean, mp):
        return cache_key("ctx", class_id, pool_mod.character_inputs(clean), pool_mod.normalize_mp(mp))

    def _derive_ctx(self, entry, clean, sens):
        ctx = {"rates": cubes.sweep_rates(sens), "rates_long_term": cubes.sweep_rates(sens, long_term=True), "total_dps": sens["baseline_total"], "content_type": sens.get("content_type"),
               "normal_weight": sens.get("normal_weight")}
        ctx.update(_crit_facts(entry, clean))
        return ctx

    def rates_context(self, entry, clean):
        key = self.rates_key(entry.id, clean)
        hit = self.cached_rates(entry.id, clean)
        if hit is not None:
            return hit
        sens = pool_mod.stats_result(self.pool, entry, clean, clean.get(pool_mod.MP_KEY))          # the character's stat rows: the pool's (single flight), made here only when nobody has them
        with self._rates_lock:                                                                    # (the context itself is built once per key)
            hit = self.rates.get(key)
            if hit is not None:
                return hit
            ctx = self._derive_ctx(entry, clean, sens)
            self.rates_builds += 1
            self.rates.put(key, ctx)
            self.ctxs.put(self._ctx_key(entry.id, clean, clean.get(pool_mod.MP_KEY)), ctx)
            return ctx

    # -- cross-instance hints (api/hint.py) ---------------------------------------------------------------------------------------------------
    def with_plan(self, entry, clean):
        """``clean`` plus the baseline plan of a verified hint (``timeline_hold``): the search is not run again on this instance.  Without a hint: ``clean`` as it is
        (the search is memoised per process: ``engine/common/memokey.py``).  A plan issued before 2026-12-24 also carries ``potion``: ignored (the MP potion is the constant rule of ``timeline.trigger_for``)."""
        plan = self.plans.get(cache_key("plan", entry.id, pool_mod.character_inputs(clean)))
        if plan is None:
            return clean
        return dict(clean, timeline_hold=hint_mod.tuplify(plan["hold"]))

    def seed(self, entry, clean, mp, hint):
        """Take over the context and plan of a hint THIS deployment issued for exactly this character (HMAC + class + character key + Max MP % total + revision), unless the instance
        has them already.  Anything else - no signer, a forged / edited / foreign hint, a different character - is ignored: the request builds as if there were none.  True = seeded."""
        if self.signer is None or hint is None:
            return False
        character = pool_mod.CharacterPool.character_key(entry.id, clean)
        verified = self.signer.verify(hint, entry.id, character, pool_mod.normalize_mp(mp))
        if verified is None:
            return False
        ctx, plan = verified
        ckey, pkey = self._ctx_key(entry.id, clean, mp), cache_key("plan", entry.id, pool_mod.character_inputs(clean))
        if self.ctxs.get(ckey) is None and isinstance(ctx, dict) and isinstance(ctx.get("rates"), dict) and isinstance(ctx.get("rates_long_term"), dict) and ctx.get("total_dps"):
            self.ctxs.put(ckey, ctx)
            self.hints.put(ckey, hint)
        if self.plans.get(pkey) is None and isinstance(plan, dict) and isinstance(plan.get("hold"), list):
            self.plans.put(pkey, {"hold": plan["hold"]})
        self.hints_seeded += 1
        return True

    def hint_for(self, entry, clean, mp=None):
        """The signed hint of a character whose stat rows exist on this instance (the pool's finished flight, or a context already seeded), else None: nothing is built for it."""
        if self.signer is None:
            return None
        mp = clean.get(pool_mod.MP_KEY) if mp is None else mp
        ckey = self._ctx_key(entry.id, clean, mp)
        hint = self.hints.get(ckey)
        if hint is not None:
            return hint
        ctx = self.ctxs.get(ckey)
        if ctx is None:
            flight = self.pool.peek(entry.id, clean, mp)
            if flight is None:
                return None
            sens = entry.sensitivity_assemble([(None, "base", flight.header), ("stats", "part", dict(data=flight.part))])
            ctx = self._derive_ctx(entry, clean, sens)
            self.ctxs.put(ckey, ctx)
        plan = self.plans.get(cache_key("plan", entry.id, pool_mod.character_inputs(clean)))
        if plan is None:
            from engine import sensitivity
            hold = sensitivity.baseline_plan(entry.module, clean)                # (memoised: this instance has just searched it)
            plan = {"hold": json.loads(json.dumps(hold))}
        hint = self.signer.issue(entry.id, pool_mod.CharacterPool.character_key(entry.id, clean), mp, ctx, plan)
        if hint is not None:
            self.hints.put(ckey, hint)
        return hint

    def _stub(self, ctx):
        """A ``sensitivity`` result carrying what the pricing reads of the stats part (the rates, the baseline DPS), built from a seeded context."""
        return {"baseline_total": ctx["total_dps"], "normal_weight": ctx.get("normal_weight"), "content_type": ctx.get("content_type"),
                "stats": {"rows": [{"key": k, "dps_gain": v} for k, v in (ctx.get("rates_long_term") or ctx["rates"]).items()]}}       # (the cube pricing reads the LONG-TERM rates, ``cubes.sweep_rates``)

    def _seeded(self, entry, clean, mp):
        """The seeded context of this character when this instance has no flight of its own (a hint stood in for the stat rows), else None."""
        if self.pool.find(entry.id, clean, mp) is not None:
            return None
        return self.ctxs.get(self._ctx_key(entry.id, clean, mp))

    # -- the cube pricing's stat rows: only the ones it reads (2026-12-24) -----------------------------------------------------------------------
    def light_keys(self, entry, clean):
        """The stat row keys the cube pricing reads (``engine.cubes.lines_rate_keys``: the stats WITHOUT a model curve; None = everything / switched off)."""
        if not LIGHT_STATS:
            return None
        return cubes.lines_rate_keys(entry.module, clean, _map(entry.id, "cubes"), _map(entry.id, "cubes_sub_stat_pct"))

    def _light_key(self, entry, clean, mp):
        return cache_key("light", entry.id, pool_mod.character_inputs(clean), pool_mod.normalize_mp(mp))

    def light_events(self, entry, clean, mp, keys, box=None):
        """The light stat rows of a character as engine events (``plan``, ``base``, ``row`` x n, ``part``, ``done``) - made here and cached, or NO events when they are cached already.  Only when nobody
        has the character's whole table: a running / finished pool flight is followed instead (``prices_from``).  ``box`` (a list) receives the assembled result when it was made here (a disabled
        cache keeps nothing).  The caller must run the generator to its end: the rows are stored after the last event."""
        key = self._light_key(entry, clean, mp)
        with self._light_lock:                                           # (one build per character at a time: a chunk request that arrives meanwhile waits and then hits the cache)
            if self.light.get(key) is not None:
                return
            collected = []
            for event in entry.sensitivity_iter(pool_mod.stats_inputs(clean, mp), which=["stats"], stat_keys=keys):
                if event[1] in ("base", "part"):
                    collected.append(event)
                yield event
            result = entry.sensitivity_assemble(collected)
            self.light.put(key, result)
            self.light_builds += 1
            if box is not None:
                box.append(result)

    def prices_from(self, entry, clean, mp):
        """``"seeded"`` / ``"light"`` / ``"pool"``: where the cube pricing takes the character's stat rows from.  A context seeded by a verified hint wins, then the character's own pool flight (running or
        finished: the whole table is there or on its way), then the cached or freshly made light rows."""
        if self._seeded(entry, clean, mp) is not None:
            return "seeded"
        if self.pool.find(entry.id, clean, mp) is not None or self.light_keys(entry, clean) is None:
            return "pool"
        return "light"

    def light_result(self, entry, clean, mp):
        """The ``sensitivity`` result of the light rows (header + a ``stats`` part holding only the needed rows), blocking."""
        key = self._light_key(entry, clean, mp)
        hit = self.light.get(key)
        if hit is None:
            box = []
            for _event in self.light_events(entry, clean, mp, self.light_keys(entry, clean), box):
                pass
            hit = box[0] if box else self.light.get(key)
        return hit

    # -- the cube optimizer's Pricing ---------------------------------------------------------------------------------------------------------
    def pricing_key(self, class_id, clean, companion_pct, mp_pct=0.0):
        # (lines mode, 2026-12-17: the summoning-time lines of the gear no longer move the pricing - the typed total contains them and every row removes its OWN lines from it)
        return cache_key("pricing", class_id, clean, mp_pct)

    def cubes_pricing(self, entry, clean, companion_pct, mp_pct=0.0):
        key = self.pricing_key(entry.id, clean, companion_pct, mp_pct)
        hit = self.pricing.get(key)
        if hit is not None:
            return hit
        # the MP % of the gear's lines is part of Total MP (the base MP is Total / (1 + MP %)); every stat with a non-linear response is priced on the real model by removal /
        # replacement (``engine.cubes`` lines mode), so only the stat rates of the Sensitivity run are needed here (no cooldown table, no summoning-time table): the character's
        # ``stats`` rows are the pool's (the Stat values stream / an Equipment compare of the same character has them already)
        inputs = self.with_plan(entry, dict(clean, mp_pct_potentials=mp_pct))
        source = self.prices_from(entry, clean, mp_pct)
        if source == "seeded":
            sens = self._stub(self._seeded(entry, clean, mp_pct))
        elif source == "light":
            sens = self.light_result(entry, clean, mp_pct)
        else:
            sens = pool_mod.stats_result(self.pool, entry, clean, mp_pct)
        with self._pricing_lock:
            hit = self.pricing.get(key)
            if hit is not None:
                return hit
            return self._store_pricing(entry, key, inputs, sens)

    def _store_pricing(self, entry, key, inputs, sens):
        pricing = cubes.pricing_from_sensitivity(sens, dict(inputs), entry.module, stat_to_key=_map(entry.id, "cubes"), sub_stat_pct_lines=_map(entry.id, "cubes_sub_stat_pct"))
        self.pricing_builds += 1
        self.pricing.put(key, pricing)
        return pricing

    def prepare_events(self, entry, clean, companion_pct, mp_pct=0.0, cancel=None):
        """``POST .../cubes/prepare``: the first request of a Calculate builds the shared pricing (the Stat values rows + the pricing model, 6 - 17 s on FP Mage), so it is its own STREAM
        (the ``stats`` rows as progress - the pool's: followed when the Stat values page / another tab is making them, produced here otherwise - then a ``stage`` event while the pricing
        model is built); the chunk requests that follow find it in the cache.  Yields engine events ``(part, kind, payload)``; the last one is ``done`` (``cached`` = the pricing was already there)."""
        key = self.pricing_key(entry.id, clean, companion_pct, mp_pct)
        if self.pricing.get(key) is not None:
            yield (None, "done", dict(done=0, total=0, cost_done=0.0, cost_total=0.0, t=0.0, cached=True))
            return
        inputs = self.with_plan(entry, dict(clean, mp_pct_potentials=mp_pct))
        collected, last = [], None
        source = self.prices_from(entry, clean, mp_pct)
        seeded = self._seeded(entry, clean, mp_pct) if source == "seeded" else None
        box = []
        if source == "light":
            events = self.light_events(entry, clean, mp_pct, self.light_keys(entry, clean), box)
        elif source == "pool":
            events = pool_mod.stats_only_events(self.pool, entry, clean, mp_pct, cancel)
        else:
            events = ()
        for event in events:
            part, kind, payload = event
            if kind == "done":
                last = payload                                  # (the stream ends with it: let the generator finish - the light build stores its rows after the last event)
                continue
            if kind in ("base", "part"):
                collected.append(event)
            yield event
        yield (None, "stage", dict(stage="pricing"))
        with self._pricing_lock:
            if self.pricing.get(key) is None:                 # (a concurrent chunk request may have built it meanwhile)
                if source == "seeded":
                    sens = self._stub(seeded)
                elif source == "light":
                    sens = box[0] if box else self.light_result(entry, clean, mp_pct)          # (made by the events above, or already cached: no events then)
                else:
                    sens = entry.sensitivity_assemble(collected)
                self._store_pricing(entry, key, inputs, sens)
        yield (None, "done", dict(last or dict(done=0, total=0, cost_done=0.0, cost_total=0.0, t=0.0), cached=False))

    # -- Equipment compare: the character's model runner (the typed state, the empty-slot state ... are shared between edits of the two items) ---------------------------------------
    def equipment_runner(self, entry, clean):
        key = cache_key("equip-runner", entry.id, clean)
        hit = self.runners.get(key)
        if hit is not None:
            return hit
        with self._runner_lock:
            hit = self.runners.get(key)
            if hit is None:
                from engine import sensitivity
                from engine.line_pricing import LineRunner
                hit = LineRunner(sensitivity._Base(dict(self.with_plan(entry, clean)), class_module=entry.module), long_term=True)       # (a long-term tab: the weight band, ``engine/common/weight_band.py``)
                self.runners.put(key, hit)
        return hit


# the engine-only MP stats: no workbook (and so no per-class Sensitivity spec) knows them, every class prices them the same way
MP_STAT_KEYS = {"cubes": {"Max MP %": "mp_pct_equips"},
                "equipment": {"Max MP %": "mp_pct_equips", "Max MP (flat)": "mp_flat", "Skill Cooldown Decrease (seconds)": "skill_cooldown_decrease",
                              "Buff Duration Increase %": "buff_duration_increase_pct", "Companion Summoning Time Increase %": "companion_summon_time_increase_pct"}}


def _map(class_id, feature):
    own = (STAT_TO_KEY_BY_CLASS.get(class_id) or {}).get(feature)
    extra = MP_STAT_KEYS.get(feature)
    if extra is None or own is None:
        return own                      # None = the engine's default table, which already lists the MP stats
    return {**own, **extra}


def _crit_facts(entry, clean):
    """Live crit-rate total (Inputs + artifact bucket) and the Ring of Cycles / Book of Ancient flags: the cap rule of Critical Rate lines (CLAUDE.md item 13)."""
    model_fn = getattr(entry.module, "model", None)
    if model_fn is None:
        return {"crit_rate_total": float(clean.get("crit_rate") or 0), "ring_of_cycles_equipped": False, "book_of_ancient_equipped": False}
    m = model_fn(dict(clean))
    eq = getattr(m, "eq", {}) or {}
    return {"crit_rate_total": float(getattr(m, "crit_rate_total", m.crit_rate)), "ring_of_cycles_equipped": "ring_of_cycles" in eq, "book_of_ancient_equipped": "book_of_ancient" in eq}


# ----------------------------------------------------------------------------------------------------------------------------------------------
# The three computations (pure given a pricing; what the endpoints run)
# ----------------------------------------------------------------------------------------------------------------------------------------------
def companion_pct(gear):
    return cubes.companion_lines_pct(gear)


def mp_pct(gear):
    return cubes.stat_lines_pct(gear, cubes.MP_STAT)


def cubes_row_key(class_id, clean, gear, i):
    """Cache key of ONE gear row's result: the inputs, the gear's total summoning-time % (it moves the pricing's b0), the row's own state and the summoning time on
    the OTHER rows (the only cross-row dependency).  Rows are cached one by one, so recalculating after editing one slot hits the cache for every other slot and a
    slot-by-slot request series shares work with a full call."""
    return cache_key("cubes-row", class_id, clean, mp_pct(gear), gear[i], _exact_held_part(class_id, clean, gear))


def _exact_held_part(class_id, clean, gear):
    """The gear-wide lines of every stat priced on the real model, but only where they exceed the typed total (then the base of a row stops being ``typed - own`` and depends on the
    other rows): in the normal case a row depends on the Inputs and its own lines only, so editing the hat does not invalidate the other rows."""
    mapping = dict(_map(class_id, "cubes") or cubes.POTENTIAL_STAT_TO_SWEEP_KEY)
    mapping.setdefault(cubes.COMPANION_STAT, "companion_summon_time_increase_pct")
    totals = {}
    for g in gear:
        for s, v in g["lines"]:
            if s in mapping and mapping[s] in cubes.HELD_CHECK_KEYS:
                totals[mapping[s]] = totals.get(mapping[s], 0.0) + v
    out = []
    for key in sorted(totals):
        typed = float(clean.get(key) or 0)
        if key == "mp_pct_equips":
            typed += mp_pct(gear)                      # the exact curve's typed total includes the gear's own MP % lines
        out.append((key, totals[key]) if totals[key] > typed + 1e-9 else None)
    return out


def cubes_lookup(cache, class_id, clean, gear, only):
    """``({row index: cached entry}, [row indices still to compute])``."""
    found, missing = {}, []
    for i in only:
        hit = cache.get(cubes_row_key(class_id, clean, gear, i))
        if hit is None:
            missing.append(i)
        else:
            found[i] = hit
    return found, missing


def run_cubes(service, entry, clean, gear, indices, cache=None, class_id=None):
    """Compute the gear rows ``indices`` (``engine.cubes.recommend(..., only=...)``) and, with a ``cache``, store each row's entry
    ``{"row", "baseline_total", "backend", "notes"}``.  Returns ``{row index: entry}``."""
    pct = companion_pct(gear)
    pricing = service.cubes_pricing(entry, clean, pct, mp_pct(gear))
    model = cubes.CubeModel(pricing)
    rows = cubes.recommend(gear, pricing, only=set(indices), model=model, sort=False, include_curve=True)     # gear order = ascending index
    notes = sorted(model.notes)
    out = {}
    for i, row in zip(sorted(indices), rows):
        out[i] = {"row": row, "baseline_total": pricing.baseline_dps, "backend": model.backend, "notes": notes, "weights_used": pricing.weights_used, "skill_level_pricing": pricing.skill_level_pricing}
        if cache is not None:
            cache.put(cubes_row_key(class_id or entry.id, clean, gear, i), out[i])
    return out


def cubes_payload(class_id, entries):
    """The response of ``POST .../cubes`` from ``{row index: entry}``: rows in the script's CSV order (Potential first, then Bonus Potential, each by smallest N)."""
    order = {"Potential": 0, "Bonus Potential": 1}
    rows = [entries[i]["row"] for i in sorted(entries)]
    rows.sort(key=lambda r: (order.get(r["potential_type"], 2), r["smallest_n"] if r["smallest_n"] is not None else float("inf")))
    first = next(iter(entries.values()))
    out = {"class_id": class_id, "baseline_total": first["baseline_total"], "milestones": list(cubes.CUBE_MILESTONES), "csv_columns": list(cubes.CSV_COLUMNS),
           "backend": first["backend"], "rows": rows, "notes": sorted({n for e in entries.values() for n in e["notes"]})}
    if first.get("weights_used") is not None:                       # (additive: the boss / normal weights the pricing blended with - the long-term band)
        out["weights_used"] = first["weights_used"]
    if first.get("skill_level_pricing") is not None:                # (additive: 'unlimited_mp' = the skill-level lines are priced by their damage alone, whatever the character's MP shortage)
        out["skill_level_pricing"] = first["skill_level_pricing"]
    return out


def run_equipment(service, entry, clean, current, new):
    """Equipment compare on the real model (``engine.line_pricing.equipment_exact``): the typed stats contain the CURRENT item, which is removed; both items are one model run each
    with every line applied together.  ``rate_by_stat`` (the Stat values' marginal rates) is only informational now."""
    ctx = service.rates_context(entry, clean)
    total = ctx["total_dps"]
    if not total or total <= 0:
        raise ValueError(ZERO_DPS)
    from engine.line_pricing import equipment_exact
    mapping = _map(entry.id, "equipment") or equipment.STAT_TO_SWEEP_KEY
    out = equipment_exact(entry.module, clean, current, new, mapping, runner=service.equipment_runner(entry, clean))
    rbs = equipment.stat_rates(ctx["rates"], ctx["crit_rate_total"], ctx["ring_of_cycles_equipped"], ctx["book_of_ancient_equipped"], mapping)
    return dict(out, class_id=entry.id, baseline_total=total, crit_rate_total=ctx["crit_rate_total"], crit_priced_as_crit_damage=False, timeline=_timeline_on(entry, service.with_plan(entry, clean)), rate_by_stat=rbs)


def _timeline_on(entry, clean):
    """Was the character evaluated through the cast timeline (informational: both items are whole-model runs either way)."""
    from engine.common.timeline import timeline_on
    return bool(timeline_on(clean.get("timeline_mode")) and entry.module.model(clean).content.timeline)


def run_potentials(service, entry, clean, state):
    ctx = service.rates_context(entry, clean)
    total = ctx["total_dps"]
    if not total or total <= 0:
        raise ValueError(ZERO_DPS)
    slots = [s["key"] for s in (clean.get("artifacts") or []) if s.get("key") and s["key"] != "(none)"]
    state = {k: dict(v) for k, v in state.items()}
    for s in clean.get("artifacts") or []:                    # an equipped artifact's Star Level is its slot's (the equip slot picker carries it on the web)
        art = _artifact_id(s.get("key"))
        if art and art in state and "star" not in state[art]:
            state[art]["star"] = s.get("star")
        elif art and art not in state:
            state[art] = {"star": s.get("star"), "lines": []}
    from engine import sensitivity as _sens
    table = _sens.potential_answer(entry.module, dict(service.with_plan(entry, clean)), state, slots)       # exact: the lines are applied to the character's stats (2026-12-14), not priced by rate x points
    used = table["weights_used"]
    mixed = 0.0 < used["derived"]["normal"] < 1.0
    # Mixed content (Breakthrough / Hero Dungeon): every gain is the time-weighted growth of the potentials' own model x its own Total (``gain / baseline_total`` = the growth, ``gain_pct`` / ``total_pct``
    # the growth in %), so the baseline is THAT Total; a single-branch content keeps the stat-values Total exactly as before (its gains are the plain differences of the same model's Totals).
    return {"class_id": entry.id, "baseline_total": table["baseline_total"] if mixed else total, "rows": table["rows"], "weights_used": used}


def _artifact_id(key):
    if not key:
        return None
    if key in artifact_data.ARTIFACT_LABELS:
        return key
    low = str(key).casefold()
    return next((k for k, label in artifact_data.ARTIFACT_LABELS.items() if label.casefold() == low), None)
