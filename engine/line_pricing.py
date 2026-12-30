"""Lines priced by REMOVAL / REPLACEMENT on the real model (2026-12-17, owner report).

A potential / equipment line that is already worn is worth what happens when it is REMOVED (``f(typed)`` against ``f(typed - own lines)``), and a candidate roll is worth what
happens when it REPLACES the worn lines (``f(typed - own + candidate)`` against ``f(typed)``), where ``f`` is the whole class model (``engine.sensitivity._Base.block``)
and ``typed`` the character the user entered (its Inputs already contain every worn line).  The old pricing (``rate x value``, the marginal gain of adding that much more at
the CURRENT total) is exact only for stats whose DPS is linear in their total; it misses every threshold / cap / dependent effect:

* Companion Summoning Time (a 2nd stun cast), Skill Cooldown Decrease and Buff Duration (whole casts), Max MP % (whole casts), skill levels (steps),
* Critical Rate (Ring of Cycles' Basic Attack Damage keeps growing to 200 % total, Book of Ancient / Rainbow Snail Shell dependents, the 100 % hit cap),
* Min / Max Damage (the effective minimum is capped by the maximum), Defense Penetration and Attack Speed (diminishing returns, whole casts), Final Damage (multiplicative).

This module holds the pieces both ``engine.cubes`` and ``engine.sensitivity`` (Equipment compare) share:

* the stat KINDS (how lines of one stat combine into the typed total: additive points, diminishing returns, multiplicative);
* ``LineRunner``: the class model at several changed typed totals at once, with the Sensitivity block-only terms (``sensitivity._stat_sens``: Book of Ancient's dependent
  Crit Damage, the main stat's flat-Attack channel, passive levels, ...) applied exactly as the Stat values table does, memoised per set of totals;
* ``equipment_exact``: Equipment compare of two items on the real model (what the web tab shows).
"""

import hashlib
import threading
from collections import OrderedDict

from .common import mp_pressure
from .common import weight_band as WB

# ---- the model runs of a character, shared by every runner of it in the process (2026-12-24, KNOWN_GAPS "Cube pricing speed") --------------------------------------------------------------
# A ``LineRunner`` run is a pure function of the character's model inputs and the changed totals: the Cubes pricing of one character is rebuilt whenever the gear's Max MP % total (a part of the
# pricing key) changes, Equipment compare builds a runner of its own, the pricing cache expires - each used to repeat every model run of the character.  Keyed by the canonical inputs
# (``memokey.inputs_json``: the tab-only keys are not in it), the changed totals (plus the Max MP % lines of the gear when an MP stat is among them: only those runs read it).
RUN_MEMO_SIZE = 4096            # entries (a key digest + three floats: < 1 MB), least recently used first
_RUNS = OrderedDict()
_RUNS_LOCK = threading.Lock()


def clear_run_memo():
    with _RUNS_LOCK:
        _RUNS.clear()


KIND_ADD = "add"
DR100, DR150, MULT = "dr100", "dr150", "mult"
_DR = {DR100: 100.0, DR150: 150.0}


def kind_of(sens_type):
    """Line-combination kind of a sweep type (``flat`` / ``pct`` / ``level`` add; ``dr100`` / ``dr150`` / ``mult`` combine multiplicatively)."""
    return sens_type if sens_type in (DR100, DR150, MULT) else KIND_ADD


def fold(kind, a, b):
    """Two sets of lines of one stat combined into one equivalent amount (``a`` and ``b`` are points; ``fold(kind, 0, b) == b``)."""
    if kind in _DR:
        d = _DR[kind]
        return (1 - (1 - a / d) * (1 - b / d)) * d
    if kind == MULT:
        return ((1 + a / 100) * (1 + b / 100) - 1) * 100
    return a + b


def compose(kind, total, points):
    """The typed total after ADDING ``points`` of lines to ``total``."""
    return fold(kind, total, points)


def remove(kind, total, points):
    """The typed total after REMOVING ``points`` of lines (the inverse of ``compose``), floored at 0 (a line larger than the typed total cannot be taken out)."""
    if not points:
        return total
    if kind in _DR:
        d = _DR[kind]
        left = 1 - points / d
        return max(0.0, (1 - (1 - total / d) / left) * d) if left > 0 else 0.0
    if kind == MULT:
        return max(0.0, ((1 + total / 100) / (1 + points / 100) - 1) * 100)
    return max(0.0, total - points)


def _num(v):
    return 0.0 if v is None else float(v)


class _View:
    """``base`` (an ``engine.sensitivity._Base``) with some typed Inputs replaced: the stat-sweep hooks read the typed values of the OTHER keys through ``inputs``, so changing
    several stats one after the other (each hook seeing the previous ones already applied) telescopes exactly (main stat flat + %, several skill-level keys)."""

    def __init__(self, base):
        self._base = base
        self.inputs = dict(base.inputs)

    def __getattr__(self, name):
        return getattr(self._base, name)


def _merge(sens, new):
    """Merge ``_stat_sens`` terms: ratios / factors multiply, numbers add, anything else (tuples) is replaced."""
    for k, v in new.items():
        old = sens.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and isinstance(old, (int, float)):
            sens[k] = old * v if k.endswith(("_ratio", "_factor")) else old + v
        else:
            sens[k] = v


class LineRunner:
    """The class model at changed typed totals: ``run({sweep key: typed total})`` -> ``(Total, boss-only, normal-only)`` DPS, memoised per set of totals (``evaluations``
    counts the model runs).  ``base`` = ``sensitivity._Base`` built from the (artifact-stripped) typed inputs.  Every key is applied with the Sensitivity block-only terms of the
    Stat values table (``_stat_sens``), so a Critical Rate total carries Book of Ancient's dependent Crit Damage, a main-stat total the flat-Attack channel, ...; ``weighted``
    blends two runs by the time weight like every Sensitivity gain (CLAUDE.md bug 9).

    The stats of ``smoothing.SPECS`` (Attack Speed, Skill Cooldown Decrease, Buff Duration, Max MP %, All Skill Level, Companion Summoning Time) are NOT read off one model run per total
    (a timed rotation re-aligns with every change, so DPS(total) zig-zags): they come from a smoothed, monotone curve built once from a few knot runs (``smoother``; shared by every
    consumer of the character through ``smoothing.store_for``).  The model runs for the OTHER changed stats of the same call, and each smoothed stat scales the boss / normal branches by its own
    ratio (independent factors, like several stats on one cube row).  ``smooth=False`` = one raw model run per total (the 2026-12-17 behaviour; tests / measurements).

    ``w`` = the normal-monster weight this runner blends the two branches' growth with (``ratio``, the smoothers, the scaled total).  ``long_term=True`` (the Cubes / Equipment compare runners)
    clamps the derived ``base.w`` into the LONG-TERM band (``engine/common/weight_band.py``: where both phases count, each side keeps at least 30 %); the default is the derived weight (the Stat
    values' runner, tests).  Only the BLEND moves: the model runs, the plan and every decision inside a block keep the derived weights of ``base``."""

    def __init__(self, base, smooth=True, long_term=False):
        self.base = base
        self.smooth = smooth
        self.long_term = bool(long_term)
        self.w = WB.long_term_weight(base.w) if long_term else base.w
        self._cache = {}
        self._smoothers = {}
        self._references = {}
        self._anchor_value = None
        self.evaluations = 0                                    # model runs made through this runner (knots included; a run that the process memo ``_RUNS`` answered counts too)
        self.memo_hits = 0                                      # ... of which answered by the process memo (diagnostics / tests)

    def weights_used(self):
        """The additive ``weights_used`` block of the answers built on this runner (``weight_band.report``)."""
        return WB.report(self.base.w, applied=self.long_term)

    def skill_level_pricing(self):
        """The additive ``skill_level_pricing`` field of the answers built on this runner: ``"unlimited_mp"`` where the character has a Total MP (the skill-level lines of the cubes / Equipment compare are
        priced by their damage alone - owner, 2026-12-25: 'we don't want the user to think he has a bad roll when he just has MP problems to fix' - while the Stat values rows carry the MP price), else None
        (no MP limit: the one price there is)."""
        return "unlimited_mp" if _num(self.base.inputs.get("total_mp")) > 0 else None

    def typed(self, key):
        return _num(self.base.inputs.get(key))

    # ---- the smoothed stats ----------------------------------------------------------------------------------------------------------
    def smoother(self, key):
        """The ``smoothing.StatSmoother`` of ``key`` (None: no smoothing for that stat / switched off / the stat does not exist, e.g. Max MP % without a Total MP)."""
        from . import smoothing as SM
        if not self.smooth or not SM.ENABLED:
            return None
        spec = SM.SPECS.get(key)
        if spec is None or (key in SM.MP_KEYS and not _num(self.base.inputs.get("total_mp")) > 0):
            return None
        if key in SM.MP_KEYS and mp_pressure.economy(self.base) is not None:
            return None                                           # Max MP %: priced on the plan's own events (engine/common/mp_pressure.py: smooth and monotone by construction, no knots)
        m = self.base.model
        if spec.method in (SM.STEP, SM.ANALYTIC):
            if not getattr(m.content, "timeline", None):
                return None                                       # no cast timeline = no placement to optimise: the curve is exact (Chapter Hunt, Average mode)
        elif not (getattr(m.content, "timeline", None) or getattr(m, "status_on", False)):
            return None                                           # a closed-form fight (Chapter Hunt, Average mode) has no cast alignment: its curves are exact and monotone as they are
        sm = self._smoothers.get(key)
        if sm is None:
            plans = _AnalyticOps(self, key) if spec.method == SM.ANALYTIC else None
            sm = self._smoothers[key] = SM.StatSmoother(key, spec, self.typed(key), self.w, lambda x: self._knot_run(key, x, spec), self._anchor, SM.store_for(self.base, key),
                                                        floor=-_num(self.base.inputs.get("mp_pct_potentials")) if key in SM.MP_KEYS else 0.0, plans=plans)
        return sm

    def step_reference(self, key="attack_speed"):
        """The search-based Attack Speed estimator (``smoothing.STEP_REFERENCE``: placement searches played at several totals) as a ``StatSmoother`` of its own - an opt-in REFERENCE for tests and
        measurements; no production path calls it (``smoother`` gives the analytic curve).  None without a cast timeline."""
        from . import smoothing as SM
        if not getattr(self.base.model.content, "timeline", None):
            return None
        sm = self._references.get(key)
        if sm is None:
            sm = self._references[key] = SM.StatSmoother(key, SM.STEP_REFERENCE, self.typed(key), self.w, lambda x: self._knot_run(key, x, SM.STEP_REFERENCE), self._anchor,
                                                         SM.store_for(self.base, key + "~step"), plans=_PlanOps(self, key))
        return sm

    def _knot_run(self, key, x, spec):
        if key == "skill_cooldown_decrease" and float(x) > self.typed(key) + 1e-9:
            # MORE cooldown decrease than the character has: the chains the shorter cooldown allows, read off the baseline plan (``_Base.cooldown_block``, engine/common/cooldown_chains.py) - never below the
            # baseline, no placement search per knot; a knot BELOW the typed total (a worn line removed) is still a plain model run (the plan's casts may no longer be reachable)
            self.evaluations += 1
            overrides, sens = self._apply([(key, float(x))])
            return self.base.cooldown_block(key, float(x), sens)
        return self._run([(key, float(x))])

    def _anchor(self):
        """The typed totals' own run (the reference every smoothed ratio is taken against)."""
        if self._anchor_value is None:
            self._anchor_value = tuple(float(v) for v in self._run([]))
        return self._anchor_value

    # ---- one set of totals -------------------------------------------------------------------------------------------------------------
    def run(self, totals):
        key = tuple(sorted((k, round(float(v), 6)) for k, v in totals.items()))       # (the cache key only: the model runs at the exact totals)
        hit = self._cache.get(key)
        if hit is None:
            hit = self._cache[key] = self._compute(sorted((k, float(v)) for k, v in totals.items()))
        return hit

    def _compute(self, items):
        smooth, rest = [], []
        for k, v in items:
            sm = self.smoother(k)
            if sm is not None and abs(v - self.typed(k)) > 1e-9:
                smooth.append((sm, v))
            else:
                rest.append((k, v))
        if not smooth:
            return tuple(float(x) for x in self._run(rest))
        t, b, n = self._anchor() if not rest else self._run(rest)
        w = self.w
        old = (1 - w) * b + w * n
        for sm, v in smooth:
            rb, rn = sm.ratios(v)
            b, n = b * rb, n * rn
        new = (1 - w) * b + w * n
        return (float(t * (new / old) if old else t), float(b), float(n))

    def _apply(self, items):
        """``(overrides, block-only terms)`` of changing the typed totals ``items`` one after the other (each stat hook sees the previous ones applied)."""
        from . import sensitivity as S
        base = self.base
        view = _View(base)
        sens, overrides = {}, {}
        for k, new in items:
            cur = _num(view.inputs.get(k))
            if k in ("mp_flat", "mp_pct_equips") and not _num(base.inputs.get("total_mp")) > 0:
                continue                                    # no Total MP entered: the MP stats do not exist
            _merge(sens, S._stat_sens(view, k, cur, new))
            view.inputs[k] = new
            if k not in ("mp_flat", "mp_pct_equips"):               # the MP stats reach the model only through ``mp_extra`` (the typed MP % is just the split of Total MP)
                overrides[k] = new
        return overrides, sens

    def _memo_key(self, items):
        """The key of one model run in ``_RUNS`` (see there)."""
        ident = self.__dict__.get("_ident")
        if ident is None:
            from .common.memokey import builder_id, inputs_json
            ident = self._ident = hashlib.sha1(repr((builder_id(self.base.module.model), inputs_json(self.base.inputs), bool(self.base.naive))).encode()).hexdigest()
        mp = float(_num(self.base.inputs.get("mp_pct_potentials"))) if any(k in ("mp_flat", "mp_pct_equips") for k, _v in items) else 0.0
        return (ident, tuple(sorted((k, float(v)) for k, v in items)), mp)

    def _run(self, items):
        self.evaluations += 1                    # (a run of THIS runner's own work, whoever made it: the count is a function of the request - ``equipment_exact`` answers it - never of the process memo's history)
        key = self._memo_key(items) if RUN_MEMO_SIZE else None
        if key is not None:
            with _RUNS_LOCK:
                hit = _RUNS.get(key)
                if hit is not None:
                    _RUNS.move_to_end(key)
                    self.memo_hits += 1
                    return hit
        overrides, sens = self._apply(items)
        out = self.base.block_or_loose(overrides or None, sens, free_levels=True)          # (the PRICING of skill-level lines carries no MP price: damage only, the baseline's MP economy held)
        if key is not None:
            with _RUNS_LOCK:
                _RUNS[key] = out
                while len(_RUNS) > RUN_MEMO_SIZE:
                    _RUNS.popitem(last=False)
        return out

    def ratio(self, state, reference):
        """Relative growth of the model at ``state`` (a ``run`` result) over ``reference`` (same shape), each branch's own growth blended by the time weight."""
        (_t1, b1, n1), (_t0, b0, n0) = state, reference
        w = self.w
        return (1 - w) * (b1 / b0 if b0 else 1.0) + w * (n1 / n0 if n0 else 1.0)


class _AnalyticOps:
    """What ``smoothing.StatSmoother`` needs of the model for the ANALYTIC Attack Speed curve: the typed plan's own fight (the rows of the TIMELINE result per branch + its time budget) and the
    CLOSED-FORM rows (``timeline_mode`` Average: smooth by construction) at a total of the stat, built with the same block-only terms (``_stat_sens``) as every other block."""

    def __init__(self, runner, key):
        self.runner, self.key = runner, key

    @staticmethod
    def _rows(res):
        out = {}
        for br, field in (("boss", "boss_dps"), ("normal", "normal_dps")):
            rows = {s["key"]: s[field] for s in res["skills"]}
            if res.get("companion"):
                rows["companion"] = res["companion"][field]               # the companion's whole block is one row
            out[br] = rows
        return out

    def timeline(self):
        """The typed plan's fight: ``branches`` = {branch: (the branch's DPS, {row key: DPS})}, ``basic_key`` = the class's basic attack row (its first row), ``fight_s`` = the fight's length in the
        timeline, ``basic_s`` = the time the plan spends on basic attacks (its basic cast count - the actions of the timeline flagged ``basic`` - over the actions per second)."""
        base = self.runner.base
        res = base.model.result()
        info = res["timeline"]
        rows = self._rows(res)
        basic_ids = {a["id"] for a in base.model.content.timeline.actions if a.get("basic")}
        n_basic = sum(count for skill, count in info["casts"].items() if skill in basic_ids)
        aps = res["derived"]["actions_per_second"]
        names = {s["key"]: s["name"] for s in res["skills"]}
        names["companion"] = "Companion"
        return dict(branches={"boss": (res["boss_dps"], rows["boss"]), "normal": (res["normal_dps"], rows["normal"])}, basic_key=res["skills"][0]["key"], fight_s=info["end_ms"] / 1000.0,
                    basic_s=n_basic / aps if aps else 0.0, n_basic=n_basic, names=names)

    def mp_pressure(self, basic_rate, dx, pool=0.0):
        """The MP term of the Attack Speed stack (``engine/common/mp_pressure.py``): per branch and row the relative growth per speed point that the pool a faster caster drains takes back
        (``{branch: {row key: eps <= 0}}``; ``basic_rate`` = the growth of the basic attack count at the probe ``dx``), read off the same economy the skill-level and Max MP rows are priced with; None where the analytic MP price
        does not apply (no Element Amplification, no Total MP, Icy Soul Rock, a Bishop pulse)."""
        economy = mp_pressure.economy(self.runner.base)
        if economy is None:
            return None
        return economy.speed_eps({s["key"] for s in self.runner.base.model.result()["skills"]}, dx, basic_rate, pool)

    def closed_form(self, x):
        """``{"rows": {branch: {row key: DPS}}, "aps": actions per second}`` of the closed-form model with the stat at the total ``x``."""
        base = self.runner.base
        overrides, sens = self.runner._apply([(self.key, float(x))])
        d = base._block_inputs(overrides, sens)
        d.pop("timeline_hold", None)
        d["timeline_mode"] = "Average"
        # Estimate speed within the scored fight. Re-selecting a summon can
        # move damage between waves and make the local speed slope discontinuous.
        comp = base.model.companion_result
        if comp and base.model.content.boss_appear > 0 and 0 < base.model.normal_weight < 1:
            d["_sens"]["comp_pin"] = (comp["s"], comp["E"])
        self.runner.evaluations += 1
        res = base.module.model(d).result()
        return dict(rows=self._rows(res), aps=res["derived"]["actions_per_second"])


class _PlanOps:
    """What ``smoothing.StatSmoother`` needs of the model to find the OPTIMUM at a total of one stat (Attack Speed): the placement plan (hold) a player would find there, played with
    the block-only terms of that stat.  Every call is one stat changed to the total ``x`` and nothing else (the same ``_apply`` as ``LineRunner._run``)."""

    def __init__(self, runner, key):
        self.runner, self.key = runner, key

    def _at(self, x):
        return self.runner._apply([(self.key, float(x))])

    def baseline_plan(self):
        return self.runner.base.baseline_plan()

    def exact_replay(self):
        """The baseline's rotation replayed exactly (strict floors: ``placement.replay_exact``): the floor candidate of every point."""
        from .common.placement import replay_exact
        return tuple(replay_exact(self.runner.base.model))

    def search(self, x):
        """The plan of the normal placement search at ``x`` (one full search: seconds on the heaviest class)."""
        return self.runner.base.search_plan(*self._at(x), light=True)

    def climb(self, x, plan):
        """``plan`` (searched elsewhere) climbed from at ``x`` (a warm start: never below ``plan`` there by the placement objective)."""
        return self.runner.base.climb_plan(plan, *self._at(x))

    def play(self, x, plan):
        """``(total, boss, normal, stun signature)`` at ``x`` played with ``plan``."""
        self.runner.evaluations += 1
        detail = {}
        t, b, n = self.runner.base.play_plan(plan, *self._at(x), detail=detail)
        return t, b, n, detail.get("stuns", ())

    def baseline_stuns(self):
        """The stun signature of the baseline's fight at the typed total."""
        return self.runner.base.baseline_stuns()

    def plain(self, x):
        """``(boss, normal)`` of the plain rotation at ``x`` (the reference of the objective there)."""
        self.runner.evaluations += 1
        return self.runner.base.plain_branches(*self._at(x))


# ----------------------------------------------------------------------------------------------------------------------------------------------
# Equipment compare on the real model
# ----------------------------------------------------------------------------------------------------------------------------------------------
def _same(a, b):
    return str(a).casefold() == str(b).casefold()


def equipment_exact(module, inputs, current, new, mapping, attack_stat="Attack (flat)", none_stat="(none)", n_lines=5, runner=None):
    """Equipment compare of two items on the real model (``engine.equipment.compare``'s result shape).  ``current`` / ``new`` = ``{"attack": float, "lines": [(stat, value) x <=5]}``;
    ``mapping`` = the class's dropdown stat -> sweep key map (a stat without a key has no DPS effect).

    The typed Inputs contain the CURRENT item, so ``B`` = typed minus its lines (the slot empty); the current item is ``B + current`` (= typed) and the new one ``B + new``,
    each ONE model run with every changed stat applied together (caps, dependents, Ring of Cycles / Book of Ancient, whole casts, the min / max pair ... included).  Growth is
    measured from the current character, each branch blended by the time weight (bug 9): a side's ``pct`` is what that item adds over the empty slot in % of Total DPS (the current
    one: what removing it takes off), so ``delta_pct`` = new - current is the change of Total DPS by swapping the items.  Per line: ``gain`` = what removing that line alone takes
    off its item; ``group`` = the same for every line of its stat together (the first line of a stat carries it, the others read "same stat").

    A LONG-TERM decision: the two branches' growth is blended with the weights of the long-term band (``weight_band``: where both phases count, each side keeps at least 30 %) - a runner of
    ``long_term=True``, which is what this builds when none is given; the answer's ``weights_used`` says which weights were used."""
    from . import sensitivity as S
    if runner is None:
        runner = LineRunner(S._Base(inputs, class_module=module), long_term=True)
    base = runner.base
    total = base.total
    if not total or total <= 0:
        raise ValueError("Total DPS must be positive")
    kinds = {k: kind_of(t) for k, _l, t in tuple(base.spec.stat_list) + S.ENGINE_STATS}

    def items_of(side):
        items = [(attack_stat, float(side.get("attack") or 0))]
        for stat, val in list(side.get("lines") or [])[:n_lines]:
            items.append((stat if stat else none_stat, float(val or 0)))
        while len(items) < 1 + n_lines:
            items.append((none_stat, 0.0))
        return items

    def key_of(stat):
        key = mapping.get(stat)
        return key if key in kinds else None

    def points_of(items, skip=()):
        """{sweep key: equivalent points of the lines of that key} (lines at the indices in ``skip`` left out)."""
        out = {}
        for i, (stat, val) in enumerate(items):
            key = key_of(stat)
            if key is not None and val and i not in skip:
                out[key] = fold(kinds[key], out.get(key, 0.0), val)
        return out

    sides = {"current": items_of(current), "new": items_of(new)}
    cur_pts = points_of(sides["current"])
    keys = set(cur_pts) | set(points_of(sides["new"]))

    def state(plus):
        """The model with the slot's typed lines (the current item's) replaced by ``plus``."""
        totals = {k: compose(kinds[k], remove(kinds[k], runner.typed(k), cur_pts.get(k, 0.0)), plus.get(k, 0.0)) for k in keys | set(plus)}
        return runner.run(totals)

    reference = state(cur_pts)
    g_empty = runner.ratio(state({}), reference)

    def growth(plus):
        g = runner.ratio(state(plus), reference)
        if any(k in S.LEVEL_KEYS for k in plus):
            # owner decision 2026-12-23: a skill level that costs more MP can make an MP-starved rotation cast fewer skills; the caster would not take it, so the levels are worth 0 at worst
            g = max(g, runner.ratio(state({k: v for k, v in plus.items() if k not in S.LEVEL_KEYS}), reference))
        return g

    out = {}
    for name, items in sides.items():
        plus = points_of(items)
        g_side = growth(plus)
        rows = []
        for i, (stat, val) in enumerate(items):
            key = key_of(stat)
            gain = (g_side - growth(points_of(items, skip={i}))) * total if (key is not None and val) else 0.0
            rows.append(dict(stat=stat, value=val, gain=max(0.0, gain) if key in S.LEVEL_KEYS else gain))      # (a skill level line worth < 0 is worth 0: owner, 2026-12-23)
        for i, r in enumerate(rows):
            r["first"] = True if i == 0 else (r["stat"] != none_stat and not any(_same(rows[j]["stat"], r["stat"]) for j in range(i)))
            key = key_of(r["stat"])
            same = {j for j, o in enumerate(rows) if _same(o["stat"], r["stat"])}
            r["group"] = (g_side - growth(points_of(items, skip=same))) * total if (key is not None and r["value"] and r["first"]) else (r["gain"] if r["first"] else 0.0)
            if key in S.LEVEL_KEYS:
                r["group"] = max(0.0, r["group"])
            r["factor"] = 1 + r["group"] / total if r["first"] else 1
        pct = (g_side - g_empty) * 100
        out[name] = dict(rows=rows, total_gain=pct / 100 * total, pct=pct)
    delta = out["new"]["pct"] - out["current"]["pct"]
    out.update(delta_pct=delta, delta_dps=out["new"]["total_gain"] - out["current"]["total_gain"], better="new" if delta > 0 else "current" if delta < 0 else "equal",
               baseline_total=total, evaluations=runner.evaluations, exact=True, weights_used=runner.weights_used(), skill_level_pricing=runner.skill_level_pricing())
    return out
