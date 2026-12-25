"""Potential Cubes optimizer: the exact optimal-stopping core of ``src/potential_cubes_ev.py`` as pure functions (no workbook, no CLI).

    from engine import cubes
    pricing = cubes.pricing_from_sensitivity(sens_result, inputs)        # FP-Mage: engine.sensitivity.run(...) result + the compute inputs
    pricing = cubes.Pricing.from_dict({...})                              # any other class: priced directly (see Pricing)
    rows = cubes.recommend(gear_rows, pricing)                            # one dict per (slot, potential type) = one row of the script's CSV

``gear_rows``: list of ``{"slot", "potential_type", "rarity", "pity", "lines": [(stat, value) x 3]}`` (the PotentialCubes sheet; ``cubes.default_gear()``
lists the 15 slots x {Potential, Bonus Potential} at normal / pity 0 / no lines).  Per row the result carries what the CSV does: ``current_value``
(+ ``_pct``: lines mode = what the worn lines ADD to the same gear without them, in % of that base state's DPS - a 5 % Final Damage line reads 5 %; ``row_loss`` /
``line_loss`` (+ ``_pct``) = what removing them takes off TODAY's Total DPS, 4.76 % for that line; the EVs below stay in % of the CURRENT Total DPS), ``smallest_n`` (first cube count with positive EV), ``n_for_50pct`` / ``n_for_75pct`` (cubes for that chance that AT LEAST ONE reroll beats
the current value), ``milestone_ev`` / ``milestone_ev_pct`` (EV at the 24 cube counts ``CUBE_MILESTONES``), rows ordered like the CSV (Potential first,
then Bonus Potential, each by ``smallest_n`` ascending, never-positive last).

Methodology = the script's (see its docstring): every cube re-rolls all 3 lines, so the decision value is the optimal-stopping value
``W_k(tier, pity)`` solved by backward induction (``E[max(roll, W_{k-1})]`` with the tier-upgrade pity mechanic), the per-roll distribution comes
from the full line1 x line2 x line3 enumeration (``combined_dps_gain``: same-stat lines add, different stats multiply), Skill Cooldown Decrease is priced
from the CDR milestone curve and Companion Summoning Time from the companion model (both step functions).

LINES MODE (2026-12-17, the default of ``pricing_from_sensitivity`` with the character's inputs; ``Pricing.line_curves``): the typed stats contain every worn line, a worn line is worth
f(typed) against f(typed - own) and a roll f(typed - own + candidate) against f(typed), every stat with a non-linear response being read off the whole class model (see
``line_pricing`` and KNOWN_GAPS "Lines priced by removal"); the paragraph below describes the 2026-11-25 behaviour that ``exact_stats="legacy"`` keeps.

Step / capped stats (2026-11-25): Skill Cooldown Decrease, Buff Duration Increase % and Companion Summoning Time are priced on the REAL model at every total
(``ExactCurve`` / ``CompanionPricing``, memoised per total) when the pricing comes from ``pricing_from_sensitivity`` with ``inputs``.  The Inputs value INCLUDES every
line of that stat on the gear (both potential tracks, any slot), so b0 = max(0, typed - all held lines) and a row is priced on top of ``b0 + the OTHER rows' lines``
(= ``max(typed, held) - own``): its held lines are worth f(base + own) / f(base), a reroll f(base + candidate) / f(base), the same scale, including totals BELOW the
typed one.  Rows also carry ``line_loss`` / ``row_loss`` (+ ``_pct``): the real DPS lost by removing one held line / the whole row.  The engine reproduces the script's numerics
(golden: ``tests/golden/test_cubes.py``, rel 1e-9) - it is a re-implementation, not an import, because the script loads a workbook at import time.

Two backends with the same algorithm: numpy (the script's own vectorised form; used when numpy is importable) and pure Python (bisect loops;
``backend="python"``).  numpy is optional and used ONLY in this module.  Timing (30 rows, 1000 cubes, all starting at `normal`): see engine/README.md.

Data: ``data/cube_potential_data.json`` (roll tables, pity caps: Potential and Bonus Potential have SEPARATE caps - CLAUDE.md item 17) plus the slot
specials the builder hand-adds (``SLOT_SPECIAL_BLOCKS`` below, a copy of ``build_fp_mage_workbook.py``'s; ``tests/golden/test_cubes.py`` checks the
resulting roll table against the builder's ``CubeData`` rows).
"""
import bisect
import itertools
import json
import math
import threading
from array import array
from collections import OrderedDict
from pathlib import Path

from . import line_pricing as LP
from .common import weight_band as WB

try:  # optional: the numpy backend (same algorithm as the script); the engine package stays stdlib-only otherwise
    import numpy as _np
except ImportError:  # pragma: no cover
    _np = None

REPO_ROOT = Path(__file__).resolve().parent.parent
CUBE_DATA_JSON = REPO_ROOT / "data" / "cube_potential_data.json"

MAX_CUBES = 1000
CORE_CACHE_MAX = 256           # roll distributions (G values + probabilities) kept per pricing, least recently used first
CUBE_MILESTONES = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 60, 70, 80, 90, 100, 125, 150, 175, 200, 250, 300, 400, 500, 1000]
RARITY_ORDER = ["normal", "rare", "epic", "unique", "legendary", "mystic"]
POTENTIAL_TYPES = ("Potential", "Bonus Potential")
# The 15 slots of the (frozen) workbooks' PotentialCubes table, in sheet order: every comparison with a workbook / builder / Excel import uses THIS list.
WORKBOOK_CUBE_SLOTS = ["head", "cape", "chest", "shoulders", "legs", "belt", "gloves", "boots",
                       "ring", "neck", "eye-accessory", "ring2", "face", "earrings", "pocket"]
# Slots the game added after the workbooks (engine-only, LAST so the first 15 rows keep their order): "neck2" = Necklace 2 (2026-12-17 game update; its special
# potential line is Final Damage %, the same table as the face accessory).  The workbooks stay at 15 slots, like the 4 artifact slots vs ``artifacts.MAX_SLOTS``.
ENGINE_ONLY_CUBE_SLOTS = ["neck2"]
CUBE_SLOTS = WORKBOOK_CUBE_SLOTS + ENGINE_ONLY_CUBE_SLOTS
SLOT_SPECIFIC_KEY = {"shoulders": "shoulder", "neck": "necklace"}      # CUBE_SLOTS id -> the JSON's own slot id
CDR_STAT = "Skill Cooldown Decrease (seconds)"
COMPANION_STAT = "Companion Summoning Time Increase %"
BUFF_STAT = "Buff Duration Increase %"
MP_STAT = "Max MP %"
NONE_STAT = "(none)"
# Stats whose DPS is a step / capped function of the TOTAL, priced by exact full-model evaluation (``ExactCurve``) when the pricing carries one: stat -> (default
# Sensitivity / Inputs key, note key reported when the gear's lines of that stat exceed the typed total, how the two content branches blend).  Cooldown Decrease
# is blended like the other two (time-weighted relative growth of the boss and normal branches, user decision 2026-11-26; the old CDR milestone table used the
# DOLLAR-blended Total).  Companion Summoning Time has its own exact model (``CompanionPricing``, summon time -> cast counts, weighted) and its own note.
EXACT_STATS = {CDR_STAT: ("skill_cooldown_decrease", "cdr_lines_exceed_inputs", "weighted"), BUFF_STAT: ("buff_duration_increase_pct", "buff_lines_exceed_inputs", "weighted"),
               MP_STAT: ("mp_pct_equips", "mp_lines_exceed_inputs", "weighted")}
COMPANION_NOTE = "companion_lines_exceed_inputs"
CSV_COLUMNS = (["Slot", "PotentialType", "Rarity", "Pity", "CurrentValue", "CurrentValue%", "SmallestNPositive", "NFor50PctChance", "NFor75PctChance"]
               + [f"EV@{n}" for n in CUBE_MILESTONES] + [f"EV%@{n}" for n in CUBE_MILESTONES])

# Slot specials the builder hand-adds on top of the JSON (stat, {tier: value}); every slot special is rolled the same way (_slot_specific_tier_block)
SLOT_SPECIAL_BLOCKS = {
    "ring2": ("Basic Attack Damage %", {"epic": 8, "unique": 14, "legendary": 21, "mystic": 30}),
    "face": ("Final Damage %", {"epic": 3, "unique": 5, "legendary": 8, "mystic": 12}),
    "neck2": ("Final Damage %", {"epic": 3, "unique": 5, "legendary": 8, "mystic": 12}),         # Necklace 2 (2026-12-17): same line as the face accessory
    "earrings": ("Skill Damage %", {"epic": 8, "unique": 14, "legendary": 21, "mystic": 30}),
    "ring": ("All Skill Level", {"epic": 5, "unique": 8, "legendary": 12, "mystic": 16}),
    "necklace": ("All Skill Level", {"epic": 5, "unique": 8, "legendary": 12, "mystic": 16}),
    "head": (CDR_STAT, {"epic": 0.5, "unique": 1, "legendary": 1.5, "mystic": 2}),
    "chest": ("Basic Attack Target Increase", {"unique": 1, "legendary": 2, "mystic": 3}),            # no epic option (user-confirmed)
    "belt": ("Buff Duration Increase %", {"epic": 5, "unique": 8, "legendary": 12, "mystic": 20}),
    "boots": (COMPANION_STAT, {"epic": 5, "unique": 8, "legendary": 12, "mystic": 20}),
    "eye-accessory": ("Main Stat Per Level", {"epic": 10, "unique": 20, "legendary": 35, "mystic": 50}),
    "pocket": ("Main Stat % per 4 Levels", {"epic": 0.4, "unique": 0.6, "legendary": 0.8, "mystic": 1.2}),
}
# Skill Cooldown Decrease is rolled ONLY on the hat ("head") and Buff Duration Increase % ONLY on the belt (their slot blocks above), like every other slot-exclusive
# line: they are NOT selectable on other slots (a stored line on another slot is kept but flagged "not rollable on this slot" by the client).


def _slot_special_block(stat, values_by_tier):
    """Port of the builder's ``_slot_specific_tier_block``: {tier: {line1/2/3: [entries]}}; the first tier present has no non-prime fallback."""
    out = {}
    tiers = [t for t in RARITY_ORDER if t in values_by_tier]
    for i, tier in enumerate(tiers):
        value = values_by_tier[tier]
        block = {"line1": [{"stat": stat, "value": value, "weight": 1, "prime": True}]}
        if i == 0:
            block["line2"] = [{"stat": stat, "value": value, "weight": 0.24, "prime": True}]
            block["line3"] = [{"stat": stat, "value": value, "weight": 0.08, "prime": True}]
        else:
            prev = values_by_tier[tiers[i - 1]]
            block["line2"] = [{"stat": stat, "value": value, "weight": 0.24, "prime": True}, {"stat": stat, "value": prev, "weight": 0.76, "prime": False}]
            block["line3"] = [{"stat": stat, "value": value, "weight": 0.08, "prime": True}, {"stat": stat, "value": prev, "weight": 0.92, "prime": False}]
        out[tier] = block
    return out


_DATA = None


def _load_data():
    """(rarity upgrade rates {potential type: {rarity: {rate, max}}}, roll table {(slot, rarity, line): [(stat, value, weight)]}, all stat names,
    roll values {("ALL" | slot, rarity, line): {stat: {value: prime}}} = the same entries without weights, with the data's ``prime`` flag)."""
    global _DATA
    if _DATA is None:
        data = json.loads(CUBE_DATA_JSON.read_text())
        rates = data["RARITY_UPGRADE_RATES"]
        generic = data["EQUIPMENT_POTENTIAL_DATA"]
        specific = dict(data["SLOT_SPECIFIC_POTENTIALS"])
        for slot, (stat, values) in SLOT_SPECIAL_BLOCKS.items():
            specific[slot] = _slot_special_block(stat, values)
        table = {}
        values = {}

        def add(key, e):
            table.setdefault(key, []).append((e["stat"], float(e["value"]), float(e["weight"])))
            by_value = values.setdefault(key, {}).setdefault(e["stat"], {})
            by_value[float(e["value"])] = by_value.get(float(e["value"]), False) or bool(e["prime"])
        for rarity in RARITY_ORDER:                         # the generic pool, shared by every slot
            for line in (1, 2, 3):
                for e in generic[rarity][f"line{line}"]:
                    add(("ALL", rarity, line), e)
        for slot in CUBE_SLOTS:                             # + the slot's own additions
            block = specific.get(SLOT_SPECIFIC_KEY.get(slot, slot))
            if not block:
                continue
            for rarity, lines in block.items():
                for line_name, entries in lines.items():
                    for e in entries:
                        add((slot, rarity, int(line_name[-1])), e)
        stats = sorted({s for entries in table.values() for s, _v, _w in entries})
        _DATA = (rates, table, stats, values)
    return _DATA


def rarity_rates():
    """{potential type: {rarity: {"next", "rate", "max"}}} (max = pity cap: the cube count that forces the upgrade)."""
    return _load_data()[0]


def roll_table():
    """{(slot | "ALL", rarity, line): [(stat, value, weight)]} - what the workbook's CubeData A:G rows hold (same order)."""
    return _load_data()[1]


def roll_values():
    """{("ALL" | slot, rarity, line): {stat: {value: prime}}} - the values a line can show, keyed like ``roll_table()`` (the generic pool under "ALL" and each slot's
    own additions); ``prime`` is the data's flag (True when ANY entry of that value is a prime roll)."""
    return _load_data()[3]


def all_potential_stats():
    """Every stat name that can sit on a potential line (the workbook's CubeData!J dropdown, without the leading "(none)"); the slot-exclusive ones (hat Skill Cooldown Decrease, belt Buff Duration Increase, ...) are included."""
    return list(_load_data()[2])


def default_gear(slots=None):
    """The PotentialCubes sheet's blank state: every slot x potential type at ``normal``, pity 0, no lines (``slots`` = the slot ids, default every
    ``CUBE_SLOTS`` slot; ``WORKBOOK_CUBE_SLOTS`` = the frozen workbooks' 15-slot table)."""
    return [dict(slot=s, potential_type=t, rarity="normal", pity=0, lines=[(NONE_STAT, 0.0)] * 3) for s in (CUBE_SLOTS if slots is None else slots) for t in POTENTIAL_TYPES]


# ----------------------------------------------------------------------------------------------------------------------------------------------
# pricing
# ----------------------------------------------------------------------------------------------------------------------------------------------
class CompanionPricing:
    """Companion Summoning Time Increase % pricing: ``run(inc)`` is the companion model at a TOTAL summoning time ``inc`` (a callable returning a dict with
    ``comp_boss_dps`` / ``comp_norm_dps``), ``b0`` = the Inputs value WITHOUT the summoning-time lines listed on the gear, ``w`` = normal-branch time weight,
    ``player_boss`` / ``player_norm`` = the player's boss-only / normal-only DPS.  ``factor(extra, base)`` = relative growth of ``extra`` % on top of ``base`` %
    (above b0), each branch's own growth blended by w - never dollar totals."""

    def __init__(self, run, b0, w, player_boss, player_norm, total=None, current_blend=None, typed=None, held=0.0):
        self._run, self.b0, self.w = run, float(b0), float(w)
        self.player_boss, self.player_norm = float(player_boss), float(player_norm)
        self.total, self.current_blend = total, current_blend
        self.typed = None if typed is None else float(typed)     # the Inputs value (incl. the gear's lines) and the lines b0 excluded: only for the "lines exceed inputs" note
        self.held = float(held or 0.0)
        self._cache = {}
        self.evaluations = 0

    def at(self, x):
        key = round(float(x), 6)
        if key not in self._cache:
            self.evaluations += 1
            self._cache[key] = self._run(self.b0 + key)
        return self._cache[key]

    def lines_exceed_inputs(self):
        return self.typed is not None and self.held > self.typed + 1e-9

    def factor(self, extra, base):
        pb, pn, w = self.player_boss, self.player_norm, self.w
        rb, rx = self.at(base), self.at(base + extra)
        boss = (pb + rx["comp_boss_dps"]) / (pb + rb["comp_boss_dps"]) if pb + rb["comp_boss_dps"] > 0 else 1.0
        norm = (pn + rx["comp_norm_dps"]) / (pn + rb["comp_norm_dps"]) if pn + rb["comp_norm_dps"] > 0 else 1.0
        return (1 - w) * boss + w * norm


class ExactCurve:
    """Exact DPS-vs-TOTAL curve of one Inputs stat (Skill Cooldown Decrease, Buff Duration Increase %, Critical Rate, Defense Penetration, ...): ``run(x)`` is the full class
    model at a TOTAL ``x`` of the stat (``(total, boss-only, normal-only)`` DPS, e.g. ``sensitivity._Base.block`` / ``line_pricing.LineRunner.run``), ``typed`` = the Inputs value
    (it INCLUDES every line of that stat on the gear), ``w`` = the normal-branch time weight.  ``factor(extra, base)`` = relative growth of ``extra`` points of lines on top of
    the total ``base`` evaluated on the real model at both totals, memoised per total (``evaluations`` counts the runs): ``blend="weighted"`` = each branch's own growth blended by
    w (CLAUDE.md bug 9, the convention of every Sensitivity gain), ``"total"`` = the ratio of the dollar-blended Totals.  ``kind`` says how lines combine into the total
    (``line_pricing``: additive points by default; ``dr100`` / ``dr150`` combine multiplicatively like Defense Penetration / Attack Speed)."""
    components = (None,)
    heavy = True                 # every distinct total is a model run (lines mode prices multi-line combinations of a generic stat from single lines: ``CubeModel.lines_factor``)

    def __init__(self, run, typed, w, blend="weighted", kind=LP.KIND_ADD, cid=None):
        self._run, self.typed, self.w, self.blend = run, float(typed), float(w), blend
        self.kind, self.cid = kind, cid
        self._cache = {}
        self.evaluations = 0

    def at(self, x):
        key = round(float(x), 6)                         # (the cache key only: the model runs at the exact total - a staircase can sit within 1e-6 of a composed total)
        hit = self._cache.get(key)
        if hit is None:
            self.evaluations += 1
            hit = self._cache[key] = tuple(float(v) for v in self._run(float(x)))
        return hit

    def factor(self, extra, base):
        if not extra:
            return 1.0
        (t0, b0, n0), (t1, b1, n1) = self.at(base), self.at(base + extra if self.kind == LP.KIND_ADD else LP.compose(self.kind, base, extra))
        if self.blend == "total":
            return t1 / t0 if t0 != 0 else 1.0
        return (1 - self.w) * (b1 / b0 if b0 != 0 else 1.0) + self.w * (n1 / n0 if n0 != 0 else 1.0)

    # ---- the interface the removal pricing (``CubeModel`` lines mode) uses -----------------------------------------------------------------
    def fold(self, comp, a, b):
        return LP.fold(self.kind, a, b)

    def row_base(self, own, held):
        """``(total WITHOUT this row's own lines, held lines exceed the typed total?)``: the typed total minus the row's own points (every other row's lines stay); additive
        stats whose held lines exceed the typed total are clamped (the typed value cannot contain them: ``max(typed, held) - own``)."""
        o, h = own.get(None, 0.0), held.get(None, 0.0)
        if self.kind == LP.KIND_ADD:
            return max(self.typed, h) - o, bool(o > 0 and h > self.typed + 1e-9)
        return LP.remove(self.kind, self.typed, o), False

    def typed_base(self):
        return self.typed

    def group_factor(self, comps, base):
        return self.factor(comps.get(None, 0.0), base)


class SmoothCurve(ExactCurve):
    """A curve whose response is a polynomial of degree 2 in the stat's total - the main stat (flat and %) reaches the model through two linear channels (flat Attack and the
    Stat Damage bucket), so DPS is their product.  Three model runs fix the parabola, a fourth at an off-grid total CHECKS it (relative deviation < 1e-9 for the total and both
    branches); a class / character where the check fails falls back to a model run per total, like ``ExactCurve``.  Saves ~80 runs per stat per sheet."""
    heavy = False

    def __init__(self, run, typed, w, blend="weighted", kind=LP.KIND_ADD, cid=None, h=20.0):
        super().__init__(run, typed, w, blend, kind, cid)
        self._h, self._poly = float(h), None

    def _fit(self):
        t, h = self.typed, self._h
        xs = [t - h, t, t + h] if t >= h else [t, t + h, t + 2 * h]
        ys = [ExactCurve.at(self, x) for x in xs]
        poly = []
        for i in range(3):                                               # Lagrange form per component (total, boss, normal)
            poly.append(tuple(y[i] for y in ys))
        check = t + 0.37 * h
        want = ExactCurve.at(self, check)
        self._poly = (xs, poly)
        got = self._eval(check)
        ok = all(abs(g - x) <= 1e-9 * max(abs(x), 1e-300) for g, x in zip(got, want))
        self._poly = (xs, poly) if ok else False

    def _eval(self, x):
        xs, poly = self._poly
        out = []
        for ys in poly:
            v = 0.0
            for i in range(3):
                term = ys[i]
                for j in range(3):
                    if j != i:
                        term *= (x - xs[j]) / (xs[i] - xs[j])
                v += term
            out.append(v)
        return tuple(out)

    def at(self, x):
        if self._poly is None:
            self._poly = False
            self._fit()
        if self._poly is False or x < 0:
            return ExactCurve.at(self, x)
        key = round(float(x), 6)
        hit = self._cache.get(key)
        if hit is None:
            hit = self._eval(key)
        return hit


class MultCurve(ExactCurve):
    """Final Damage: the model multiplies by ``1 + FD / 100`` (every Final Damage source multiplies), so the curve is analytic (no model run; ``tests/golden/test_line_removal_pricing.py``
    checks it against the full model in every class)."""
    heavy = False

    def __init__(self, typed, cid="final_damage"):
        super().__init__(None, typed, 0.0, "weighted", LP.MULT, cid)

    def factor(self, extra, base):
        if not extra:
            return 1.0
        return (1 + LP.compose(LP.MULT, base, extra) / 100) / (1 + base / 100)


class PairCurve(ExactCurve):
    """Min Damage / Max Damage: the damage spread is ``(min(min, max) + max) / 2`` (``engine.common.damage.expected_hit``), a joint effect of the two stats - the effective minimum
    is capped by the maximum, so a Min Damage line is worth 0 while min >= max and a Max Damage line moves both.  Analytic on the model's EFFECTIVE min / max (``off_*`` = effective
    - typed: class passives / Athena's Gloves), validated against the full model in every class by the tests.  Components ``"min"`` / ``"max"``; a base is the pair (min, max)."""
    components = ("min", "max")
    heavy = False

    def __init__(self, typed_min, typed_max, off_min=0.0, off_max=0.0, cid="min_max_damage"):
        super().__init__(None, 0.0, 0.0, "weighted", LP.KIND_ADD, cid)
        self.typed_min, self.typed_max, self.off_min, self.off_max = float(typed_min), float(typed_max), float(off_min), float(off_max)

    def _spread(self, mn, mx):
        mn, mx = mn + self.off_min, mx + self.off_max
        return (min(mn, mx) + mx) / 2

    def group_factor(self, comps, base):
        bm, bM = base
        s0 = self._spread(bm, bM)
        return self._spread(bm + comps.get("min", 0.0), bM + comps.get("max", 0.0)) / s0 if s0 else 1.0

    def row_base(self, own, held):
        om, oM, hm, hM = own.get("min", 0.0), own.get("max", 0.0), held.get("min", 0.0), held.get("max", 0.0)
        return (max(self.typed_min, hm) - om, max(self.typed_max, hM) - oM), bool((om > 0 and hm > self.typed_min + 1e-9) or (oM > 0 and hM > self.typed_max + 1e-9))

    def typed_base(self):
        return (self.typed_min, self.typed_max)


class Pricing:
    """What a stat is worth, for one character state (the workbook's CubeData!J:K + Sensitivity CDR table + Companion sheet).

    ``baseline_dps``  current Total DPS.
    ``dps_per_unit``  {stat name: DPS gained per +1 unit}: potential-line stat names; unlisted / ``"(none)"`` = 0.  Class-specific rules (Main Stat Per Level x level, Critical
                      Rate at the 100% cap priced as Critical Damage, ...) are already baked in - ``dps_per_unit_table`` builds it from Sensitivity rates.
    ``cdr_current``   Inputs Skill Cooldown Decrease (s), already includes the CDR on the gear.
    ``cdr_table``     [(cdr seconds, DPS)] from the CDR milestone sweep (None = linear +1 s rate); the (cdr_current, baseline_dps) point is added.  From ``pricing_from_sensitivity`` the DPS is
                      baseline x the time-weighted growth (``_cdr_points``); a table given as such (workbook-derived goldens) is the workbook's dollar totals.
    ``cdr_exact``     optional callable(cdr) -> DPS (the same unit as the table), used once per value when a row's CDR baseline falls below the table's first step (None = +1 s rate).
    ``companion``     optional CompanionPricing (None = linear rate of ``dps_per_unit["Companion Summoning Time Increase %"]``).
    ``exact``         optional {stat name (``EXACT_STATS``): ExactCurve}: those stats are priced on the real model at every achievable total (``cdr_table`` /
                      ``cdr_exact`` / the linear rate are then not used for them).
    ``line_curves``   optional {line stat name: (curve, component, points per unit of the line's value)} = LINES MODE (2026-12-17, ``pricing_from_sensitivity`` default with the
                      character's inputs): every stat with a non-linear DPS response is priced BY REMOVAL / REPLACEMENT on the real model - a row's worn lines are worth
                      f(typed) against f(typed - own), a candidate f(typed - own + candidate) against f(typed), ``CubeModel.lines_factor`` / ``row_bases``; the stats without a
                      curve keep the linear rate (own-aware).  ``exact`` / ``companion`` / the CDR table are not used then.  ``runner`` = the ``LineRunner`` behind the curves.
    """

    def __init__(self, baseline_dps, dps_per_unit, cdr_current=0.0, cdr_table=None, cdr_exact=None, companion=None, exact=None, line_curves=None, runner=None, weights_used=None):
        self.baseline_dps = float(baseline_dps)
        self.weights_used = weights_used          # lines mode: ``weight_band.report`` - the boss / normal weights the pricing blends with (the long-term band; None = the derived ones, the other modes)
        self.dps_per_unit = dict(dps_per_unit)
        self.cdr_current = float(cdr_current)
        self.cdr_exact = cdr_exact
        self.companion = companion
        self.exact = dict(exact or {})
        self.line_curves = None if line_curves is None else dict(line_curves)
        self.runner = runner
        self.skill_level_pricing = runner.skill_level_pricing() if runner is not None and hasattr(runner, "skill_level_pricing") else None      # lines mode: 'unlimited_mp' with a Total MP (the skill-level lines carry no MP price)
        self.shared_lock = threading.Lock()
        self.shared = {}                 # lines mode: the G distributions (``CubeModel._lines_core``) and counters shared by every ``CubeModel`` built on this pricing (the web's chunked requests, both tracks)
        self.cdr_points = None
        if cdr_table:
            pts = {float(x): float(t) for x, t in cdr_table}
            pts[self.cdr_current] = self.baseline_dps       # the live model state is exact, wherever it falls on the grid
            self.cdr_points = sorted(pts.items())

    def model_evaluations(self):
        """Full-model runs the exact curves / the companion model have made so far (diagnostics: they are memoised per total)."""
        if self.line_curves is not None:
            return self.runner.evaluations if self.runner is not None else 0
        return sum(c.evaluations for c in self.exact.values()) + (self.companion.evaluations if self.companion is not None else 0)

    @classmethod
    def from_dict(cls, d):
        """``{"baseline_dps", "dps_per_unit", "cdr_current", "cdr_table": [[x, total], ...] | None}`` (no companion / exact-CDR callables)."""
        return cls(d["baseline_dps"], d["dps_per_unit"], d.get("cdr_current", 0.0), d.get("cdr_table"))


def as_pricing(p):
    return p if isinstance(p, Pricing) else Pricing.from_dict(p)


# ----------------------------------------------------------------------------------------------------------------------------------------------
# the optimizer
# ----------------------------------------------------------------------------------------------------------------------------------------------
class CubeModel:
    """One pricing + one roll table: roll distributions (cached), the optimal-stopping trace and the improvement-probability chain."""

    def __init__(self, pricing, backend=None, rates=None, table=None):
        self.pricing = as_pricing(pricing)
        self.rates = rates if rates is not None else rarity_rates()
        self.table = table if table is not None else roll_table()
        if backend is None:
            backend = "numpy" if _np is not None else "python"
        if backend == "numpy" and _np is None:
            raise RuntimeError("numpy backend requested but numpy is not installed")
        self.backend = backend
        self.cdr_points = [tuple(p) for p in self.pricing.cdr_points] if self.pricing.cdr_points else None
        self.exact = self.pricing.exact          # {stat: ExactCurve}: priced on the real model at every total (the CDR table / rate below are then unused for it)
        self.lines_mode = self.pricing.line_curves is not None      # removal / replacement pricing of every non-linear stat (``Pricing.line_curves``)
        self._lc = self.pricing.line_curves or {}
        self._curves = {curve.cid: curve for curve, _comp, _per in self._lc.values()}
        self._cdr_exact_failed = set()
        self.notes = set()
        self._dist_cache = {}
        self._prep_cache = {}
        # the G distributions of lines mode (``_lines_core``) depend on the pricing only: shared by every model of it (the web's next 3-row chunk, the other track).  Compact (two ``array('d')``
        # per entry, ~24 KB) and bounded (``CORE_CACHE_MAX``): the derived tables (scaled values, tails) are cheap and stay per model.
        self._core_cache = self.pricing.shared.setdefault("core", OrderedDict()) if self.lines_mode else OrderedDict()
        self.stats = self.pricing.shared.setdefault("counters", {"enumerations": 0, "core_hits": 0, "core_misses": 0}) if self.lines_mode else {"enumerations": 0, "core_hits": 0, "core_misses": 0}

    # ---- pricing of lines -------------------------------------------------------------------------------------------------
    def dps_per_unit(self, stat):
        return self.pricing.dps_per_unit.get(stat, 0.0)

    def cdr_total_dps(self, cdr):
        """Total DPS at a TOTAL Skill Cooldown Decrease: piecewise-linear through the table; beyond the top step the last slope continues; below the first
        step (one row holding all of the character's CDR) the model is re-evaluated once (``pricing.cdr_exact``), else the +1 s rate is used."""
        pts = self.cdr_points
        xs = [x for x, _ in pts]
        if cdr < xs[0] and not any(abs(cdr - x) < 1e-9 for x in xs):
            exact = self._exact_total_at_cdr(cdr)
            if exact is not None:
                pts.append((float(cdr), exact))
                pts.sort()
                return self.cdr_total_dps(cdr)
        if cdr <= xs[0]:
            if cdr < xs[0]:
                self.notes.add("below")
            return max(0.0, pts[0][1] - (xs[0] - cdr) * self.pricing.dps_per_unit.get(CDR_STAT, 0.0))
        if cdr >= xs[-1]:
            if cdr > xs[-1]:
                self.notes.add("above")
            (x0, t0), (x1, t1) = pts[-2], pts[-1]
            return t1 + (cdr - x1) * max(0.0, (t1 - t0) / (x1 - x0))
        i = bisect.bisect_right(xs, cdr)
        (x0, t0), (x1, t1) = pts[i - 1], pts[i]
        return t0 + (t1 - t0) * (cdr - x0) / (x1 - x0)

    def _exact_total_at_cdr(self, cdr):
        fn = self.pricing.cdr_exact
        if fn is None or cdr in self._cdr_exact_failed:
            return None
        self._cdr_exact_failed.add(cdr)         # cleared again on success, so a failure is only ever attempted once
        try:
            value = fn(cdr)
        except Exception:                       # fall back to the +1 s rate rather than failing the whole run
            return None
        if value is None:
            return None
        self._cdr_exact_failed.discard(cdr)
        return float(value)

    def cdr_factor(self, extra_cdr, baseline_cdr):
        if self.cdr_points is None:             # no milestone table: the linear +1 s rate
            return 1.0 + extra_cdr * self.pricing.dps_per_unit.get(CDR_STAT, 0.0) / self.pricing.baseline_dps
        base = self.cdr_total_dps(baseline_cdr)
        return self.cdr_total_dps(baseline_cdr + extra_cdr) / base if base > 0 else 1.0

    def row_cdr_baseline(self, state):
        """Total CDR the character would have WITHOUT this row's own current CDR lines (note when the lines exceed the Inputs CDR)."""
        own = sum(v for stat, v in state["lines"] if stat == CDR_STAT)
        if own > self.pricing.cdr_current + 1e-9:
            self.notes.add(f"cdr_lines_exceed_inputs:{state['slot']}/{state['potential_type']}")
        return max(0.0, self.pricing.cdr_current - own)

    def row_exact_bases(self, state, all_rows):
        """{stat: total the character would have WITHOUT this row's own lines of that stat} for the exact-priced stats = b0 + the lines on every OTHER row (both
        potential tracks, any slot), b0 = max(0, typed - all held lines): ``max(typed, held) - own``.  A reroll is priced as f(base + candidate lines) / f(base) and the
        row's own current value as f(base + own lines) / f(base), all on the real model; held lines larger than the typed total are noted (b0 clamps at 0)."""
        out = {}
        for stat, curve in self.exact.items():
            own = sum(v for s, v in state["lines"] if s == stat)
            held = sum(v for r in all_rows for s, v in r["lines"] if s == stat)
            out[stat] = max(curve.typed, held) - own
            if own > 0 and held > curve.typed + 1e-9:
                self.notes.add(f"{EXACT_STATS[stat][1]}:{state['slot']}/{state['potential_type']}")
        return out

    def row_companion_notes(self, state):
        comp = self.pricing.companion
        if comp is not None and comp.lines_exceed_inputs() and any(s == COMPANION_STAT and v > 0 for s, v in state["lines"]):
            self.notes.add(f"{COMPANION_NOTE}:{state['slot']}/{state['potential_type']}")

    @staticmethod
    def row_companion_base(state, all_rows):
        """Summoning time (%) on every OTHER row's current lines, i.e. what stays equipped while this row is rerolled."""
        return sum(v for other in all_rows if other is not state for stat, v in other["lines"] if stat == COMPANION_STAT)

    # ---- LINES MODE: removal / replacement pricing on the real model ---------------------------------------------------------------------------
    def lines_factor(self, stat_value_pairs, bases=None, special=None):
        """G = the character's DPS WITH these lines over the DPS of the row's BASE state (``bases`` = ``row_bases``: the typed character minus the row's own lines), as a product
        over independent stats: the lines of one stat combine first (same-stat lines add / combine by the stat's kind), a stat with a curve is read off the real model at
        base -> base + lines (the min / max pair jointly), every other stat is linear: ``1 + lines x rate / (Total - own x rate)`` (own = this row's current lines of that stat).
        ``special`` (reroll enumeration only): the slot's own special stat; two or three lines of ANOTHER model-run stat in one roll (about 1 % of the rolls, each
        combination a model run of its own) are priced as the product of their single lines instead of a run per sum."""
        total = self.pricing.baseline_dps
        bases = bases or {}
        lin, cur, singles = {}, {}, {}
        for stat, value in stat_value_pairs:
            if not stat or stat == NONE_STAT or not value:
                continue
            spec = self._lc.get(stat)
            if spec is None:
                lin[stat] = lin.get(stat, 0.0) + value
                continue
            curve, comp, per = spec
            d = cur.setdefault(curve.cid, {})
            pts = value * per
            d[comp] = curve.fold(comp, d[comp], pts) if comp in d else pts
            if special is not None and curve.heavy and stat != special:
                singles.setdefault(curve.cid, []).append((comp, pts))
        f = 1.0
        for stat, extra in lin.items():
            rate = self.dps_per_unit(stat)
            if rate:
                den = total - bases.get(("lin", stat), 0.0) * rate
                f *= 1.0 + extra * rate / (den if den > 0 else total)
        for cid, comps in cur.items():
            curve = self._curves[cid]
            base = bases[cid] if cid in bases else curve.typed_base()
            lines = singles.get(cid)
            if lines is not None and len(lines) > 1:
                for comp, pts in lines:
                    f *= curve.group_factor({comp: pts}, base)
            else:
                f *= curve.group_factor(comps, base)
        return f

    def row_bases(self, state, all_rows):
        """The row's base state for lines mode: {curve id: total of that stat WITHOUT this row's own lines (``curve.row_base``: typed - own; every other row's lines stay)},
        {("lin", stat): the row's own points of a linear stat}, ``"_scale"`` = the DPS of that base state = Total / G(own lines).  Held lines above the typed total are noted."""
        own, held = {}, {}
        lin_own = {}

        def add(target, curve, comp, pts):
            d = target.setdefault(curve.cid, {})
            d[comp] = curve.fold(comp, d[comp], pts) if comp in d else pts
        for stat, v in state["lines"]:
            if not v or stat == NONE_STAT:
                continue
            spec = self._lc.get(stat)
            if spec is None:
                lin_own[stat] = lin_own.get(stat, 0.0) + v
            else:
                add(own, spec[0], spec[1], v * spec[2])
        for r in all_rows:
            for stat, v in r["lines"]:
                spec = self._lc.get(stat) if v and stat != NONE_STAT else None
                if spec is not None:
                    add(held, spec[0], spec[1], v * spec[2])
        bases = {}
        for cid, curve in self._curves.items():
            o = own.get(cid, {})
            if not o and not held.get(cid):
                continue
            base, exceeds = curve.row_base(o, held.get(cid, {}))
            bases[cid] = base
            if exceeds:
                tag = self.EXCEED_TAGS.get(cid)
                self.notes.add(f"{tag + '_' if tag else ''}lines_exceed_inputs:{state['slot']}/{state['potential_type']}")
        for stat, o in lin_own.items():
            bases[("lin", stat)] = o
        g_own = self.lines_factor(state["lines"], bases)
        bases["_scale"] = self.pricing.baseline_dps / g_own if g_own > 0 else self.pricing.baseline_dps
        return bases

    # curve id -> the note prefix of "<tag>_lines_exceed_inputs:slot/potential type" (the tags the web knows)
    EXCEED_TAGS = {"skill_cooldown_decrease": "cdr", "buff_duration_increase_pct": "buff", "companion_summon_time_increase_pct": "companion", "mp_pct_equips": "mp"}

    def combined_dps_gain(self, stat_value_pairs, cdr_baseline=None, companion_base=0.0, exact_bases=None):
        """Absolute DPS delta of a set of lines: same-stat lines add before any DPS math, different stats multiply (1.01 x 1.01 - 1), CDR via the milestone
        curve on top of ``cdr_baseline`` (default: all current CDR), Companion Summoning Time via the companion model on top of ``companion_base``; a stat with an
        exact curve (``pricing.exact``) is priced on the real model on top of ``exact_bases[stat]`` (default: the typed total).  Lines mode (``Pricing.line_curves``):
        ``exact_bases`` = ``row_bases`` and the result is ``scale x (G - 1)``, the DPS the lines add to the row's base state (``lines_factor``)."""
        if self.lines_mode:
            bases = exact_bases or {}
            return bases.get("_scale", self.pricing.baseline_dps) * (self.lines_factor(stat_value_pairs, bases) - 1.0)
        grouped = {}
        for stat, value in stat_value_pairs:
            if not stat or stat == NONE_STAT:
                continue
            grouped[stat] = grouped.get(stat, 0.0) + value
        base = self.pricing.baseline_dps
        factor = 1.0
        for stat, total_value in grouped.items():
            curve = self.exact.get(stat)
            if curve is not None:
                factor *= curve.factor(total_value, curve.typed if not exact_bases or stat not in exact_bases else exact_bases[stat])
            elif stat == CDR_STAT:
                factor *= self.cdr_factor(total_value, self.pricing.cdr_current if cdr_baseline is None else cdr_baseline)
            elif stat == COMPANION_STAT and self.pricing.companion is not None:
                factor *= self.pricing.companion.factor(total_value, companion_base)
            else:
                factor *= 1.0 + (total_value * self.dps_per_unit(stat)) / base
        return base * (factor - 1.0)

    def current_value(self, lines, cdr_baseline=None, companion_base=0.0, exact_bases=None):
        return self.combined_dps_gain(lines, cdr_baseline, companion_base, exact_bases)

    # ---- one roll's distribution ------------------------------------------------------------------------------------------
    def _line_pools(self, rarity, slot):
        pools = []
        for line in (1, 2, 3):
            entries = list(self.table.get(("ALL", rarity, line), [])) + list(self.table.get((slot, rarity, line), []))
            total = sum(w for _, _, w in entries)
            pools.append([(stat, v, w / total) for stat, v, w in entries])
        return pools

    @staticmethod
    def _bases_key(exact_bases):
        if not exact_bases:
            return None
        return tuple(sorted((str(k), tuple(round(x, 6) for x in v) if isinstance(v, tuple) else round(v, 6)) for k, v in exact_bases.items()))

    def roll_distribution(self, rarity, slot, cdr_baseline=None, companion_base=0.0, exact_bases=None):
        """(values ascending, cdf) of one roll's combined DPS value at (rarity, slot): the full line1 x line2 x line3 enumeration collapsed by identical
        value.  Lines on distinct, plainly priced stats take a precomputed-factor fast path (bit-identical to ``combined_dps_gain``)."""
        key = (rarity, slot, None if cdr_baseline is None else round(cdr_baseline, 6), round(companion_base, 6), self._bases_key(exact_bases))
        hit = self._dist_cache.get(key)
        if hit is not None:
            return hit
        if self.lines_mode:
            return self._dist_cache.setdefault(key, self._lines_distribution(rarity, slot, exact_bases or {}))
        base = self.pricing.baseline_dps
        comp_live = self.pricing.companion is not None

        def special(stat):
            return stat == CDR_STAT or (stat == COMPANION_STAT and comp_live) or stat in self.exact

        def prep(pool):
            # (stat, value, p, term, special?)  term = the stat's factor when it stands alone: 1.0 + (0.0 + v) * rate / baseline
            return [(s, v, p, 1.0 + ((0.0 + v) * self.dps_per_unit(s)) / base if (s and s != NONE_STAT and not special(s)) else None, special(s) or not s or s == NONE_STAT)
                    for s, v, p in pool]
        p1, p2, p3 = (prep(p) for p in self._line_pools(rarity, slot))
        gen = self.combined_dps_gain
        combos = {}
        get = combos.get
        for s1, v1, w1, t1, sp1 in p1:
            for s2, v2, w2, t2, sp2 in p2:
                pair_fast = not (sp1 or sp2 or s1 == s2)
                pre = 1.0 * t1 * t2 if pair_fast else None
                w12 = w1 * w2
                for s3, v3, w3, t3, sp3 in p3:
                    if pair_fast and not sp3 and s3 != s1 and s3 != s2:
                        v = base * (pre * t3 - 1.0)
                    else:
                        v = gen([(s1, v1), (s2, v2), (s3, v3)], cdr_baseline, companion_base, exact_bases)
                    combos[v] = get(v, 0.0) + w12 * w3
        values = sorted(combos)
        cdf = list(itertools.accumulate(combos[v] for v in values))
        cdf[-1] = 1.0  # guard against float drift so F(v) is exactly 1 at the top of the support
        self._dist_cache[key] = (values, cdf)
        return values, cdf

    def _lines_distribution(self, rarity, slot, bases):
        """``roll_distribution`` of lines mode: one roll's value = scale x (G - 1) over the full line1 x line2 x line3 enumeration.  Lines on distinct stat groups multiply their
        precomputed single-line factors; lines sharing a group (same stat, or the min / max pair) go through ``lines_factor``.  The enumeration is of G alone (``_lines_core``, memoised
        per roll pool and per base state of the stats in it - the DPS scale does not enter): rows of one rarity whose slots roll the same lines and whose base states coincide share it."""
        scale = bases.get("_scale", self.pricing.baseline_dps)
        fvalues, probs = self._lines_core(rarity, slot, bases)
        values, weights = [], []
        for f, p in zip(fvalues, probs):
            v = scale * (f - 1.0)
            if values and v == values[-1]:
                weights[-1] += p
            else:
                values.append(v)
                weights.append(p)
        cdf = list(itertools.accumulate(weights))
        cdf[-1] = 1.0
        return values, cdf

    def _core_key(self, pools, slot, bases):
        """(pool signature, the bases of exactly the stat groups the pool can roll)."""
        relevant = set()
        for pool in pools:
            for s, v, _p in pool:
                if s and s != NONE_STAT and v:
                    spec = self._lc.get(s)
                    relevant.add(spec[0].cid if spec is not None else ("lin", s))
        sub = {k: v for k, v in bases.items() if k != "_scale" and k in relevant}
        return (tuple(tuple(p) for p in pools), SLOT_SPECIAL_BLOCKS.get(SLOT_SPECIFIC_KEY.get(slot, slot), (None,))[0], self._bases_key(sub))

    def _lines_core(self, rarity, slot, bases):
        """(G values ascending, their probabilities) of one roll at (rarity, slot) over the base state ``bases`` (``_scale`` ignored)."""
        pools = self._line_pools(rarity, slot)
        key = self._core_key(pools, slot, bases)
        with self.pricing.shared_lock:
            hit = self._core_cache.get(key)
            if hit is not None:
                self.stats["core_hits"] += 1
                self._core_cache.move_to_end(key)
                return hit
        self.stats["core_misses"] += 1
        self.stats["enumerations"] += 1

        def prep(pool):
            out = []
            for s, v, p in pool:
                if not s or s == NONE_STAT or not v:
                    out.append((None, 1.0, p, s, v))
                    continue
                spec = self._lc.get(s)
                out.append((spec[0].cid if spec is not None else ("lin", s), self.lines_factor([(s, v)], bases), p, s, v))
            return out
        p1, p2, p3 = (prep(p) for p in pools)
        special = SLOT_SPECIAL_BLOCKS.get(SLOT_SPECIFIC_KEY.get(slot, slot), (None,))[0]
        gen = lambda pairs: self.lines_factor(pairs, bases, special or "")
        combos = {}
        get = combos.get
        for g1, t1, w1, s1, v1 in p1:
            for g2, t2, w2, s2, v2 in p2:
                d12 = g1 is None or g2 is None or g1 != g2
                w12 = w1 * w2
                t12 = t1 * t2
                for g3, t3, w3, s3, v3 in p3:
                    if d12 and (g3 is None or ((g1 is None or g1 != g3) and (g2 is None or g2 != g3))):
                        f = t12 * t3
                    else:
                        f = gen([(s1, v1), (s2, v2), (s3, v3)])
                    combos[f] = get(f, 0.0) + w12 * w3
        fvalues = sorted(combos)
        out = (array("d", fvalues), array("d", [combos[f] for f in fvalues]))
        with self.pricing.shared_lock:
            self._core_cache[key] = out
            while len(self._core_cache) > CORE_CACHE_MAX:
                self._core_cache.popitem(last=False)
        return out

    # ---- tier tables ----------------------------------------------------------------------------------------------------
    def _tail_tables(self, rarity, slot, cdr_baseline, companion_base, exact_bases=None):
        """(values, tail_prob, tail_exp) of a tier's roll distribution: tail_prob[i] = P(roll >= values[i]), tail_exp[i] = E[roll 1{roll >= values[i]}], 0 appended."""
        key = ("tail", rarity, slot, None if cdr_baseline is None else round(cdr_baseline, 6), round(companion_base, 6), self._bases_key(exact_bases), self.backend)
        hit = self._prep_cache.get(key)
        if hit is None:
            values, cdf = self.roll_distribution(rarity, slot, cdr_baseline, companion_base, exact_bases)
            probs = [cdf[0] - 0.0] + [cdf[i] - cdf[i - 1] for i in range(1, len(cdf))]
            tp = list(itertools.accumulate(reversed(probs)))[::-1] + [0.0]
            te = list(itertools.accumulate(v * p for v, p in zip(reversed(values), reversed(probs))))[::-1] + [0.0]
            if self.backend == "numpy":
                hit = (_np.array(values), _np.array(tp), _np.array(te))
            else:
                hit = (values, tp, te)
            self._prep_cache[key] = hit
        return hit

    # ---- optimal stopping (backward induction) -----------------------------------------------------------------------------
    def optimal_stopping_trace(self, start_rarity, start_pity, slot, current_value, potential_type, max_cubes=MAX_CUBES, cdr_baseline=None, companion_base=0.0,
                               exact_bases=None):
        """trace[k] = max(current_value, W_k(start tier, start pity)) = the value held after optimally spending up to k cubes (trace[0] = current_value)."""
        rates = self.rates[potential_type]
        tiers = RARITY_ORDER[RARITY_ORDER.index(start_rarity):]
        tails = [self._tail_tables(t, slot, cdr_baseline, companion_base, exact_bases) for t in tiers]
        start_bucket = min(max(int(start_pity), 0), max(int(rates[start_rarity]["max"]), 1) - 1) if start_rarity != tiers[-1] else 0
        if self.backend == "numpy":
            return self._trace_numpy(tiers, tails, rates, start_bucket, current_value, max_cubes)
        return self._trace_python(tiers, tails, rates, start_bucket, current_value, max_cubes)

    @staticmethod
    def _trace_numpy(tiers, tails, rates, start_bucket, current_value, max_cubes):
        np = _np

        def emax(tail, c):
            values, tail_prob, tail_exp = tail
            idx = np.searchsorted(values, c, side="right")
            surv_prob, surv_exp = tail_prob[idx], tail_exp[idx]
            with np.errstate(invalid="ignore"):
                general = c + (surv_exp - c * surv_prob)
            return np.where(np.isneginf(c), surv_exp, general)      # c=-inf: no continuation, forced to accept this roll
        n_t = len(tiers)
        W_prev = [np.full(max(int(rates[t]["max"]), 1), -np.inf) for t in tiers]
        trace = np.empty(max_cubes + 1)
        trace[0] = current_value
        for k in range(1, max_cubes + 1):
            W_cur = []
            for ti, t in enumerate(tiers):
                if ti == n_t - 1 or rates[t]["max"] <= 0:
                    W_cur.append(emax(tails[ti], W_prev[ti]))
                    continue
                rate, max_pity = rates[t]["rate"], int(rates[t]["max"])
                n = len(W_prev[ti])
                prob_upgrade = np.where(np.arange(n) + 1 >= max_pity, 1.0, rate)
                c_stay = np.empty(n)
                c_stay[:-1] = W_prev[ti][1:]
                c_stay[-1] = -np.inf
                e_stay = emax(tails[ti], c_stay)
                e_up = emax(tails[ti + 1], W_prev[ti + 1][0:1])[0]
                W_cur.append((1 - prob_upgrade) * e_stay + prob_upgrade * e_up)
            W_prev = W_cur
            trace[k] = max(current_value, W_prev[0][start_bucket])
        return trace.tolist()

    @staticmethod
    def _trace_python(tiers, tails, rates, start_bucket, current_value, max_cubes):
        br = bisect.bisect_right
        n_t = len(tiers)
        info = []
        for ti, t in enumerate(tiers):
            terminal = ti == n_t - 1 or rates[t]["max"] <= 0
            n = max(int(rates[t]["max"]), 1)
            info.append((terminal, n, rates[t]["rate"]))
        trace = [0.0] * (max_cubes + 1)
        trace[0] = current_value
        # k = 1: W_0 = -inf everywhere, E[max(roll, -inf)] = E[roll] = tail_exp[0]
        W_prev = []
        for ti in range(n_t):
            terminal, n, rate = info[ti]
            e = tails[ti][2][0]
            if terminal:
                W_prev.append([e] * n)
            else:
                e_up = tails[ti + 1][2][0]
                W_prev.append([(1 - (rate if i + 1 < n else 1.0)) * e + (rate if i + 1 < n else 1.0) * e_up for i in range(n)])
        trace[1] = max(current_value, W_prev[0][start_bucket])
        for k in range(2, max_cubes + 1):
            W_cur = []
            for ti in range(n_t):
                terminal, n, rate = info[ti]
                V, TP, TE = tails[ti]
                wp = W_prev[ti]
                if terminal:
                    out = []
                    ap = out.append
                    for c in wp:
                        j = br(V, c)
                        ap(c + (TE[j] - c * TP[j]))
                    W_cur.append(out)
                    continue
                Vn, TPn, TEn = tails[ti + 1]
                c = W_prev[ti + 1][0]
                j = br(Vn, c)
                e_up = c + (TEn[j] - c * TPn[j])
                keep, up = 1 - rate, rate * e_up
                # With k rolls left, at most max_cubes-k rolls have built
                # pity. Higher tiers start at zero after promotion. Keep
                # bucket zero for the previous tier's upgrade calculation.
                limit = min(n, max_cubes - k + (start_bucket if ti == 0 else 0) + 1)
                # All buckets too far from a forced upgrade share the
                # same continuation. Compute that prefix just once.
                common = min(limit, n - k)
                if common > 0:
                    c = wp[1]
                    j = br(V, c)
                    out = [keep * (c + (TE[j] - c * TP[j])) + up] * common
                else:
                    out = []
                ap = out.append
                for i in range(len(out), min(limit, n - 1)):
                    c = wp[i + 1]
                    j = br(V, c)
                    ap(keep * (c + (TE[j] - c * TP[j])) + up)
                if limit == n:
                    ap(e_up)
                W_cur.append(out)
            W_prev = W_cur
            v = W_prev[0][start_bucket]
            trace[k] = v if v > current_value else current_value
        return trace

    @staticmethod
    def smallest_n_positive(trace, current_value):
        """First cube count whose EV is positive (the optimal-stopping value never decreases with more cubes), None if never within the trace."""
        for k in range(1, len(trace)):
            if trace[k] > current_value:
                return k
        return None

    # ---- P(at least one roll beats the current value within N cubes) -------------------------------------------------------
    def roll_beat_probability(self, rarity, slot, current_value, cdr_baseline=None, companion_base=0.0, exact_bases=None):
        values, cdf = self.roll_distribution(rarity, slot, cdr_baseline, companion_base, exact_bases)
        idx = bisect.bisect_right(values, current_value) - 1
        return 1.0 - (cdf[idx] if idx >= 0 else 0.0)

    def probability_any_better_roll(self, start_rarity, start_pity, slot, current_value, potential_type, max_cubes=MAX_CUBES, cdr_baseline=None, companion_base=0.0,
                                    exact_bases=None):
        """prob_any[k] = P(some one of the first k rerolls beats ``current_value``): an absorbing chain over (tier, pity) - tier-upgrade timing does not
        depend on roll outcomes - with every cube checked against the ORIGINAL value (no continuation value)."""
        rates = self.rates[potential_type]
        tiers = RARITY_ORDER[RARITY_ORDER.index(start_rarity):]
        n_t = len(tiers)
        p = [self.roll_beat_probability(t, slot, current_value, cdr_baseline, companion_base, exact_bases) for t in tiers]
        sizes = [max(int(rates[t]["max"]), 1) for t in tiers]
        terminal = [ti == n_t - 1 or rates[t]["max"] <= 0 for ti, t in enumerate(tiers)]
        start_bucket = min(max(int(start_pity), 0), sizes[0] - 1) if not terminal[0] else 0
        prob_any = [0.0] * (max_cubes + 1)
        if self.backend == "numpy":
            np = _np
            surv = [np.zeros(s) for s in sizes]
            surv[0][start_bucket] = 1.0
            for k in range(1, max_cubes + 1):
                new = [np.zeros_like(a) for a in surv]
                for ti in range(n_t):
                    arr = surv[ti]
                    if terminal[ti]:
                        new[ti][0] += float(arr.sum()) * (1 - p[ti])
                        continue
                    rate, max_pity = rates[tiers[ti]]["rate"], int(rates[tiers[ti]]["max"])
                    prob_upgrade = np.where(np.arange(len(arr)) + 1 >= max_pity, 1.0, rate)
                    stay_mass, upgrade_mass = arr * (1 - prob_upgrade), arr * prob_upgrade
                    new[ti][1:] += (stay_mass * (1 - p[ti]))[:-1]
                    new[ti + 1][0] += float(np.sum(upgrade_mass * (1 - p[ti + 1])))
                surv = new
                prob_any[k] = 1.0 - sum(float(a.sum()) for a in surv)
            return prob_any
        surv = [[0.0] * s for s in sizes]
        surv[0][start_bucket] = 1.0
        for k in range(1, max_cubes + 1):
            new = [[0.0] * s for s in sizes]
            total = 0.0
            for ti in range(n_t):
                arr = surv[ti]
                if terminal[ti]:
                    new[ti][0] += math.fsum(arr) * (1 - p[ti])
                    continue
                rate = rates[tiers[ti]]["rate"]
                n = len(arr)
                f = (1 - rate) * (1 - p[ti])
                dst = new[ti]
                dst[1:n] = [x * f for x in arr[:n - 1]]                  # += onto zeros (the previous tier's upgrade mass only ever lands on bucket 0)
                up = (math.fsum(arr[:n - 1]) * rate + arr[n - 1]) * (1 - p[ti + 1])
                new[ti + 1][0] += up
            for ti in range(n_t):
                total += math.fsum(new[ti])
            surv = new
            prob_any[k] = 1.0 - total
        return prob_any

    @staticmethod
    def smallest_n_for_probability(prob_any, threshold):
        for k in range(1, len(prob_any)):
            if prob_any[k] >= threshold:
                return k
        return None


# ----------------------------------------------------------------------------------------------------------------------------------------------
# recommendations
# ----------------------------------------------------------------------------------------------------------------------------------------------
def _normalise_row(row):
    lines = []
    for ln in list(row.get("lines") or [])[:3]:
        stat, val = (ln["stat"], ln.get("value")) if isinstance(ln, dict) else ln
        lines.append((stat if stat else NONE_STAT, float(val) if val is not None else 0.0))
    while len(lines) < 3:
        lines.append((NONE_STAT, 0.0))
    return dict(slot=row["slot"], potential_type=row.get("potential_type", "Potential"), rarity=row.get("rarity", "normal"),
                pity=float(row.get("pity") or 0), lines=lines)


def ev_pct_curve(trace, current_value, base, digits=6):
    """EV as % of the current Total DPS after n cubes, n = 0..len(trace)-1 (``trace[n] - current_value``), each rounded to ``digits`` significant digits (rounding is
    monotone, so the curve stays non-decreasing).  Lets a client price ANY cube count, not only the 24 milestones."""
    if not base:
        return [0.0] * len(trace)
    fmt = f".{digits}g"
    return [float(format((v - current_value) / base * 100, fmt)) for v in trace]


def recommend(gear_rows, pricing, milestones=None, max_cubes=MAX_CUBES, backend=None, include_trace=False, sort=True, model=None, only=None, include_curve=False):
    """One result row per gear row, the script's CSV columns: ``current_value`` / ``current_value_pct``, ``smallest_n``, ``n_for_50pct``, ``n_for_75pct``,
    ``milestone_ev`` {n: EV} and ``milestone_ev_pct`` {n: EV as % of the current Total DPS} (+ ``trace`` with ``include_trace``; + ``ev_pct_by_cubes`` with
    ``include_curve``: the EV % for EVERY cube count 0..``max_cubes``, index n = n cubes, 6 significant digits - what the web app uses to price an exact cube count).  Rows are ordered like the CSV
    unless ``sort=False``.  ``milestones`` default ``CUBE_MILESTONES`` (each must be <= ``max_cubes``).  ``only``: compute just some rows - a set of indices
    into ``gear_rows`` or a callable(row dict) -> bool; the other rows still count for the cross-row baselines (summoning time, cooldown decrease and buff duration
    on the OTHER rows).  Extra per-row keys: ``line_loss`` (3 entries, None for an empty line) / ``line_loss_pct`` / ``row_loss`` / ``row_loss_pct`` = the real DPS
    (% of Total) lost by removing that one held line / all of the row's lines while everything else stays = Total x (1 - G_without / G_all), G = the lines' exact factor."""
    milestones = list(CUBE_MILESTONES if milestones is None else milestones)
    if max(milestones, default=0) > max_cubes:
        raise ValueError("every milestone must be <= max_cubes")
    model = model or CubeModel(pricing, backend=backend)
    base = model.pricing.baseline_dps
    rows = [_normalise_row(r) for r in gear_rows]
    out = []
    # One request has fixed rates, backend and cube budget. Different
    # slots may yield identical distributions even after line removal.
    # Keep stopping decisions local so later gear edits cannot reuse them.
    decisions = {}
    for idx, state in enumerate(rows):
        if only is not None and not (only(state) if callable(only) else idx in only):
            continue
        if state["potential_type"] not in model.rates:
            raise ValueError(f"unknown potential type {state['potential_type']!r}")
        if state["rarity"] not in RARITY_ORDER:
            raise ValueError(f"unknown rarity {state['rarity']!r}")
        if model.lines_mode:
            cbase, cdr_base, ebases = 0.0, None, model.row_bases(state, rows)
        else:
            cbase = model.row_companion_base(state, rows)
            cdr_base = model.row_cdr_baseline(state) if CDR_STAT not in model.exact else None       # an exact CDR curve takes its base from ``ebases``
            ebases = model.row_exact_bases(state, rows) if model.exact else None
            model.row_companion_notes(state)
        cur = model.current_value(state["lines"], cdr_base, cbase, ebases)
        rarity, slot = state["rarity"], state["slot"]
        tiers = RARITY_ORDER[RARITY_ORDER.index(rarity):]
        distributions = tuple(tuple(map(tuple, model.roll_distribution(t, slot, cdr_base, cbase, ebases)))
                              for t in tiers)
        decision = (rarity, state["pity"], state["potential_type"], cur, distributions)
        if decision not in decisions:
            args = (rarity, state["pity"], slot, cur, state["potential_type"], max_cubes, cdr_base, cbase, ebases)
            decisions[decision] = (model.optimal_stopping_trace(*args), model.probability_any_better_roll(*args))
        trace, prob_any = decisions[decision]
        # the negative side: the REAL DPS lost by removing one held line (``line_loss``) or the whole row (``row_loss``) while everything else stays = Total x (1 - G_without /
        # G_all), G = the lines' exact combined factor (a step stat makes a line's worth depend on every other line of that stat, so single losses do not add up to the row's)
        g_all = 1.0 + cur / base if base else 1.0
        g_without = lambda ls: 1.0 + model.current_value(ls, cdr_base, cbase, ebases) / base
        if model.lines_mode:                       # G of the lines over the row's base state (the base-state DPS is Total / G(own))
            g_all = model.lines_factor(state["lines"], ebases)
            g_without = lambda ls: model.lines_factor(ls, ebases)
        loss = [None if (stat == NONE_STAT or not stat or not v) else (base * (1.0 - g_without(state["lines"][:i] + state["lines"][i + 1:]) / g_all) if base and g_all else 0.0)
                for i, (stat, v) in enumerate(state["lines"])]
        row_loss = base * (1.0 - 1.0 / g_all) if base and g_all else 0.0
        ev = {n: trace[n] - cur for n in milestones}
        if model.lines_mode:       # "worth now" = what the worn lines ADD to the same gear without them, in % of that base state's DPS (a 5 % Final Damage line reads 5 %, two of them 10.25 %)
            scale = ebases.get("_scale") or base
            cur_pct = cur / scale * 100 if scale else 0.0
        else:                      # the workbook convention: % of the current Total DPS
            cur_pct = cur / base * 100 if base else 0.0
        row = dict(state, lines=[list(x) for x in state["lines"]], current_value=cur, current_value_pct=cur_pct,
                   smallest_n=model.smallest_n_positive(trace, cur), n_for_50pct=model.smallest_n_for_probability(prob_any, 0.5),
                   n_for_75pct=model.smallest_n_for_probability(prob_any, 0.75), milestone_ev=ev,
                   milestone_ev_pct={n: (v / base * 100 if base else 0.0) for n, v in ev.items()},
                   line_loss=loss, line_loss_pct=[None if x is None else (x / base * 100 if base else 0.0) for x in loss],
                   row_loss=row_loss, row_loss_pct=row_loss / base * 100 if base else 0.0)
        if include_curve:
            row["ev_pct_by_cubes"] = ev_pct_curve(trace, cur, base)
        if include_trace:
            row["trace"] = list(trace)
            row["prob_any"] = list(prob_any)
        out.append(row)
    if sort:
        order = {"Potential": 0, "Bonus Potential": 1}
        out.sort(key=lambda r: (order.get(r["potential_type"], 2), r["smallest_n"] if r["smallest_n"] is not None else float("inf")))
    return out


def csv_row(row, milestones=None):
    """A result row in the script's CSV column order (``CSV_COLUMNS``)."""
    ms = list(CUBE_MILESTONES if milestones is None else milestones)
    return ([row["slot"], row["potential_type"], row["rarity"], row["pity"], row["current_value"], row["current_value_pct"],
             row["smallest_n"], row["n_for_50pct"], row["n_for_75pct"]] + [row["milestone_ev"][n] for n in ms] + [row["milestone_ev_pct"][n] for n in ms])


def stat_lines_pct(gear_rows, stat):
    """Total of a potential-line stat (e.g. ``MP_STAT``) on the gear's current lines."""
    return sum(float(v or 0) for r in gear_rows for ln in (r.get("lines") or []) for s, v in [(ln["stat"], ln.get("value")) if isinstance(ln, dict) else ln] if s == stat)


def companion_lines_pct(gear_rows):
    """Total Companion Summoning Time Increase % on the gear's current lines (feed it to ``sensitivity.run`` as ``companion_potential_lines_pct``: the
    summoning-time baseline b0 excludes exactly these lines)."""
    return sum(float(v or 0) for r in gear_rows for ln in (r.get("lines") or []) for stat, v in [(ln["stat"], ln.get("value")) if isinstance(ln, dict) else ln]
               if stat == COMPANION_STAT)


# ----------------------------------------------------------------------------------------------------------------------------------------------
# stat -> DPS-per-unit table (CubeData!J:K) and the adapter from engine.sensitivity
# ----------------------------------------------------------------------------------------------------------------------------------------------
# potential-line stat name -> Sensitivity sweep key (FP-Mage: INT main stat; Str / Dex / Luk lines and the other unmodelled stats are worth 0).  Other
# classes map their own main stat (their builder's POTENTIAL_STAT_TO_SWEEP_KEY / POTENTIAL_SUB_STAT_PCT_LINES): pass ``stat_to_key``.
POTENTIAL_STAT_TO_SWEEP_KEY = {
    "Critical Rate %": "crit_rate", "Critical Damage %": "crit_damage", "Attack Speed %": "attack_speed", "Damage %": "damage",
    "Final Damage %": "final_damage", "Min Damage Multiplier %": "min_damage", "Max Damage Multiplier %": "max_damage",
    "Defense Penetration": "def_pen", "Basic Attack Damage %": "basic_attack_damage", "Skill Damage %": "skill_damage",
    "Skill Cooldown Decrease (seconds)": "skill_cooldown_decrease", "Buff Duration Increase %": "buff_duration_increase_pct", "Max MP %": "mp_pct_equips",
    "All Skill Level": "skill_lvl_all", "Basic Attack Target Increase": "basic_attack_target_increase", "Int %": "int_pct", "Int": "flat_int",
}


def dps_per_unit_table(rates, level=0, crit_rate_total=0.0, ring_of_cycles_equipped=False, book_of_ancient_equipped=False,
                       companion_standin=0.0, stat_to_key=None, main_stat_key="flat_int", main_stat_pct_key="int_pct", sub_stat_pct_lines=None,
                       input_values=None):
    """CubeData!J:K: {stat name: DPS per unit} from Sensitivity ``rates`` {sweep key: DPS gain of one +1 step} (the sheet's column H).  The builder's
    ``dps_per_unit_expr`` rules: Main Stat Per Level = flat-main-stat rate x character level; Main Stat % per 4 Levels = main-stat-% rate x floor(level / 4);
    Critical Rate % at / above the 100% cap (``crit_rate_total`` = Inputs crit rate + the artifact crit-rate bucket - the FULL live total, CLAUDE.md item 13) is
    priced as Critical Damage % UNLESS Ring of Cycles or Book of Ancient is equipped (their dependent mechanics keep scaling with raw crit rate: the literal rate
    is used); the Companion line's linear stand-in (display only; the real value comes from the companion model); unmapped stats = 0.
    ``sub_stat_pct_lines`` {stat name: (sweep key, Inputs key)} = the builder's POTENTIAL_SUB_STAT_PCT_LINES (Dark Knight: "Dex %" -> rate(dex) x Inputs dex / 100;
    ``input_values`` = the compute inputs the Inputs key is read from)."""
    mapping = stat_to_key or POTENTIAL_STAT_TO_SWEEP_KEY
    sub_lines = sub_stat_pct_lines or {}
    input_values = input_values or {}

    def rate(key):
        return float(rates.get(key, 0.0))
    table = {NONE_STAT: 0.0}
    for stat in all_potential_stats():
        if stat == "Main Stat Per Level":
            table[stat] = rate(main_stat_key) * level
        elif stat == "Main Stat % per 4 Levels":
            table[stat] = rate(main_stat_pct_key) * int(level / 4)
        elif stat == "Critical Rate %":
            capped = crit_rate_total >= 100 and not ring_of_cycles_equipped and not book_of_ancient_equipped
            table[stat] = rate("crit_damage") if capped else rate("crit_rate")
        elif stat == COMPANION_STAT:
            table[stat] = float(companion_standin)
        elif stat in sub_lines:
            sweep_key, inputs_key = sub_lines[stat]
            table[stat] = rate(sweep_key) * float(input_values.get(inputs_key) or 0) / 100
        else:
            key = mapping.get(stat)
            table[stat] = rate(key) if key is not None and key in rates else 0.0
    return table


def certain_curve_stats(class_module, inputs, stat_to_key=None):
    """The potential-line stats that CERTAINLY get a model curve in lines mode (``_lines_pricing``), and so never read ``Pricing.dps_per_unit``: Critical Rate, Attack Speed, Defense Penetration, All Skill
    Level, Basic Attack Target Increase, Cooldown Decrease, Buff Duration, Companion Summoning Time (its table entry is a display stand-in), the main stat (flat and %, per level / per 4 levels), Final
    Damage and Max MP % with a Total MP.  A curve that depends on something only the built model knows (the Min / Max Damage pair) is NOT listed.  None = the class has no Sensitivity spec."""
    from . import sens_specs
    spec = sens_specs.get(getattr(class_module, "CLASS_ID", None))
    if spec is None:
        return None
    mapping = dict(stat_to_key or POTENTIAL_STAT_TO_SWEEP_KEY)
    mapping.setdefault(COMPANION_STAT, "companion_summon_time_increase_pct")
    kinds = {k for k, _l, _t in spec.stat_list}
    ms = spec.mainstat
    model_keys = set(LINE_MODEL_KEYS) | {ms.pct, ms.flat}
    sure = set()
    for stat, key in mapping.items():
        if key is None or key not in kinds:
            continue
        if key == "companion_summon_time_increase_pct" or key == "final_damage" or key in model_keys:
            sure.add(stat)
    if ms.pct in kinds:
        sure.add(MAIN_PCT_PER_LEVELS)
    if ms.flat in kinds:
        sure.add("Main Stat Per Level")
    if mapping.get(MP_STAT) == "mp_pct_equips" and float((inputs or {}).get("total_mp") or 0) > 0:
        sure.add(MP_STAT)
    return sure


def lines_rate_keys(class_module, inputs, stat_to_key=None, sub_stat_pct_lines=None):
    """The Stat values row keys whose RATE the lines-mode pricing (``pricing_from_sensitivity`` with ``inputs``) can read - a SUPERSET, never a guess (2026-12-24, KNOWN_GAPS "Cube pricing speed").

    In lines mode a stat with a curve (``certain_curve_stats``) is priced on the real model and never reads ``Pricing.dps_per_unit``; only the stats WITHOUT a curve do (``CubeModel.lines_factor``:
    ``1 + lines x rate / (Total - own x rate)``).  So the rows the pricing needs from the stat table are the keys those stats map to - a handful of plain +1 steps (Damage %, Critical Damage %,
    Boss / Normal Damage, ...) - and not the eight heavy rows (skill levels, Max MP, Cooldown Decrease: 90 % of the table's cost).  ``None`` = the class has no Sensitivity spec (everything is needed).
    The returned keys are those of the class's own table (``sens_specs``) incl. the engine-only MP rows when a Total MP is entered."""
    from . import sens_specs, sensitivity
    sure = certain_curve_stats(class_module, inputs, stat_to_key)
    if sure is None:
        return None
    spec = sens_specs.get(getattr(class_module, "CLASS_ID", None))
    mapping = dict(stat_to_key or POTENTIAL_STAT_TO_SWEEP_KEY)
    ms = spec.mainstat
    sub_lines = sub_stat_pct_lines or {}
    needed = set()
    for stat in all_potential_stats():
        if stat in sure or stat == NONE_STAT or stat == COMPANION_STAT:
            continue                               # (the Companion line's table entry is the display stand-in: it reads no rate)
        if stat == "Main Stat Per Level":
            needed.add(ms.flat)
        elif stat == "Main Stat % per 4 Levels":
            needed.add(ms.pct)
        elif stat == "Critical Rate %":
            needed.update(("crit_rate", "crit_damage"))
        elif stat in sub_lines:
            needed.add(sub_lines[stat][0])
        elif mapping.get(stat) is not None:
            needed.add(mapping[stat])
    has_mp = float((inputs or {}).get("total_mp") or 0) > 0
    return {k for k, _l, _t in sensitivity.stat_entries(spec, has_mp)} & needed


def _cdr_points(cdr, baseline):
    """``[(cdr seconds, baseline dollars x the time-weighted growth)]`` of a CDR milestone sweep (2026-12-23, owner: the dollar blend ``total_dps`` of the boss and the normal-monster
    branch is never a decision input): a row's ``pct_gain_weighted`` is the growth of the boss and the normal-monster DPS blended by the time weights, so the interpolation of
    ``Pricing.cdr_total_dps`` (and ``cdr_factor``, a ratio of two of its values) runs on the same measure as every other stat.  A milestone sweep without it (a workbook-derived Sensitivity
    result, which has only the workbook's dollar totals) keeps those totals: the workbook-derived goldens stay independent."""
    return [(r["cdr"], baseline * (1 + r["pct_gain_weighted"] / 100) if r.get("pct_gain_weighted") is not None else r["total_dps"]) for r in cdr["rows"]]


def sweep_rates(sens_result, long_term=False):
    """{sweep key: DPS gain of one +1 step} = the Sensitivity sheet's column H, from an ``engine.sensitivity.run(...)`` result with the ``stats`` part.

    ``long_term`` (the cube pricing of the app): where both phases count and the derived normal weight lies outside the long-term band (``engine/common/weight_band.py``), each rate is the SAME
    row re-blended with the weight of the band - ``baseline x ((1 - w') boss_ratio + w' normal_ratio - 1)`` from the row's own two branch ratios; a row without them keeps its ``dps_gain``
    (a stub made of already banded rates), and everything inside the band is returned exactly as it is."""
    rows = sens_result["stats"]["rows"]
    if long_term:
        w = sens_result.get("normal_weight")
        wl = WB.long_term_weight(w)
        if wl != w:
            total = sens_result["baseline_total"]
            return {r["key"]: _free_rate(r, total * ((1 - wl) * r["boss_ratio"] + wl * r["normal_ratio"] - 1) if "boss_ratio" in r and "normal_ratio" in r else r["dps_gain"]) for r in rows}
    return {r["key"]: _free_rate(r, r["dps_gain"]) for r in rows}


def _free_rate(row, rate):
    """A skill-level row's rate for PRICING: the damage of a level with the MP economy held (``dps_gain_mp_free``) when the row carries it - the cube / Equipment compare lines price skill levels as if the MP were
    unlimited (owner, 2026-12-25) - else the row's own ``rate``.  (The row's two branch ratios are the same number for a level row: the blend with the long-term band does not change it.)"""
    return row["dps_gain_mp_free"] if row.get("dps_gain_mp_free") is not None else rate


def pricing_from_sensitivity(sens_result, inputs=None, class_module=None, *, level=None, crit_rate_total=None, ring_of_cycles_equipped=None,
                             book_of_ancient_equipped=None, companion=None, cdr_exact="auto", stat_to_key=None, sub_stat_pct_lines=None, exact_stats="auto", smooth=True):
    """Pricing for ``recommend`` from ``engine.sensitivity.run(class_module, inputs, which=["stats", "cdr", ...])``'s result.  ``inputs`` (the compute input dict)
    supplies what the sensitivity result does not carry: the character level, the live crit-rate total (Inputs + artifact bucket), whether Ring of Cycles /
    Book of Ancient is equipped, the companion host (the chosen companion's model) and the exact-CDR fallback; each can be given explicitly instead.  Needs the
    ``stats`` and ``cdr`` parts (the ``summon_time`` part supplies b0 when present).  Any class with a Sensitivity spec (``class_module.model`` is its entry; the main-stat
    keys come from the spec's ``mainstat``; ``class_module`` defaults to FP-Mage).  ``exact_stats="auto"`` (needs ``inputs``): Skill Cooldown Decrease and Buff Duration
    Increase % are priced by ``ExactCurve`` (the real model at every total, see ``EXACT_STATS``) instead of the milestone table / linear rate; ``None`` keeps the table.
    ``"auto"`` (the default) with ``inputs`` is LINES MODE (2026-12-17, ``Pricing.line_curves``): worn lines are priced by REMOVAL and candidates by REPLACEMENT on the real model for every
    stat whose DPS is not linear in its total (``LINE_MODEL_KEYS``: Critical Rate, Attack Speed, Defense Penetration, skill levels, Basic Attack Target Increase, main stat %,
    Cooldown Decrease, Buff Duration, Companion Summoning Time, Max MP %; analytic: Final Damage, the Min / Max Damage pair); ``"legacy"`` = the 2026-11-25 behaviour (only
    Cooldown Decrease / Buff Duration / Max MP % exact, the companion model for Summoning Time, a linear rate for the rest)."""
    cdr = sens_result.get("cdr")
    model = None
    lines_mode = exact_stats == "auto" and inputs is not None
    if exact_stats == "legacy":
        exact_stats = "auto"
    from . import sens_specs
    if class_module is None:
        from .classes import fp_mage as class_module
    if inputs is not None:
        # typed stats that include the equipped artifacts (``typed_includes_artifacts``, the API default): every read below is of the character WITHOUT their effects
        # (the model adds them back live, like the Sensitivity result this pricing is built from)
        from . import typed_artifacts
        inputs, _info = typed_artifacts.strip_if_flagged(class_module, inputs)
    spec = sens_specs.get(getattr(class_module, "CLASS_ID", None))
    main_keys = dict(main_stat_key=spec.mainstat.flat, main_stat_pct_key=spec.mainstat.pct) if spec is not None else {}
    rates = sweep_rates(sens_result, long_term=bool(lines_mode and spec is not None))          # (lines mode = the app's cube pricing: the long-term weight band; the other modes keep the derived weights)
    if inputs is not None:
        from .common.placement import choose_hold              # the same value-window placement as the Sensitivity run this pricing comes from (memoised per inputs)
        plan = inputs["timeline_hold"] if "timeline_hold" in inputs else choose_hold(class_module.model, inputs)
        model = class_module.model(dict(inputs, timeline_hold=plan, _sens={"want_comp_host": True}))
        if level is None:
            level = inputs.get("level")
        if crit_rate_total is None:
            crit_rate_total = getattr(model, "crit_rate_total", model.crit_rate)      # the FULL live total (a class with a live crit source exposes ``crit_rate_total``)
        eq = model.eq
        if ring_of_cycles_equipped is None:
            ring_of_cycles_equipped = "ring_of_cycles" in eq
        if book_of_ancient_equipped is None:
            book_of_ancient_equipped = "book_of_ancient" in eq
    level = 0 if level is None else level
    crit_rate_total = 0.0 if crit_rate_total is None else crit_rate_total
    comp_present = model is not None and model.comp_host is not None and model.companion_choice not in (None, "None", "") and model.companion_level >= 1
    if companion is None and comp_present and not lines_mode:
        companion = _companion_pricing(model, inputs, sens_result)
    baseline = sens_result["baseline_total"]
    standin = 0.0
    if companion is not None:
        # CubeData's linear stand-in: average DPS per 1% over a +20% roll, (Total - current companion blend + blend at b0) x (weighted ratio - 1) / 20
        cur_blend = companion.current_blend if companion.current_blend is not None else 0.0
        standin = (baseline - cur_blend + companion.at(0)["comp_blend_dps"]) * (companion.factor(20, 0) - 1) / 20
    table = dps_per_unit_table(rates, level, crit_rate_total, bool(ring_of_cycles_equipped), bool(book_of_ancient_equipped), standin, stat_to_key,
                               sub_stat_pct_lines=sub_stat_pct_lines, input_values=inputs, **main_keys)
    cdr_table = _cdr_points(cdr, baseline) if cdr else None
    cdr_current = cdr["current_cdr"] if cdr else 0.0
    if lines_mode and spec is not None:
        return _lines_pricing(sens_result, dict(inputs, timeline_hold=plan), class_module, spec, stat_to_key or POTENTIAL_STAT_TO_SWEEP_KEY, table, baseline, level, comp_present, cdr_table, cdr_current, smooth)
    runner = _block_runner(inputs, class_module) if inputs is not None else None
    if cdr_exact == "auto":
        cdr_exact = (lambda cdr: baseline * runner.growth("skill_cooldown_decrease", cdr)) if runner is not None else None       # (the time-weighted growth in baseline dollars, like ``_cdr_points``)
    exact = None
    if exact_stats == "auto" and runner is not None and spec is not None:
        exact = _exact_curves(inputs, runner, spec, stat_to_key or POTENTIAL_STAT_TO_SWEEP_KEY, sens_result.get("normal_weight", 0.0), cdr_current if cdr else None)
    return Pricing(baseline, table, cdr_current, cdr_table, cdr_exact, companion, exact)


# sweep keys priced by running the real model at every total in lines mode (the others are linear, analytic or not DPS stats): the DPS response of each is NOT linear in its total -
# thresholds / caps / dependents (Critical Rate: the 100 % hit cap, Ring of Cycles to 200 %, Book of Ancient, Rainbow Snail Shell), diminishing returns + whole casts (Attack Speed,
# Defense Penetration), steps (skill levels, Basic Attack Target Increase, Cooldown Decrease, Buff Duration, Companion Summoning Time, Max MP %) or a quadratic bucket (main stat %).
# ``tests/golden/test_line_removal_pricing.py`` holds the numeric linearity audit behind the list.
LINE_MODEL_KEYS = ("crit_rate", "attack_speed", "def_pen", "skill_lvl_all", "basic_attack_target_increase", "skill_cooldown_decrease", "buff_duration_increase_pct",
                   "companion_summon_time_increase_pct")
MAIN_PCT_PER_LEVELS = "Main Stat % per 4 Levels"
# the sweep keys whose gear-wide lines can exceed the typed total (a row's base then depends on the other rows): the additive model-run stats + the main stat (the API's row cache key)
HELD_CHECK_KEYS = (set(LINE_MODEL_KEYS) - {"def_pen", "attack_speed"}) | {"mp_pct_equips", "int_pct", "str_pct", "dex_pct", "luk_pct", "flat_int", "flat_str", "flat_dex", "flat_luk"}


def _lines_pricing(sens_result, inputs, class_module, spec, mapping, table, baseline, level, comp_present, cdr_table, cdr_current, smooth=True):
    """Lines-mode ``Pricing`` (see ``pricing_from_sensitivity``): the curves of every non-linear stat of the class, all sharing ONE ``LineRunner`` (one memo of model runs)."""
    from . import sensitivity
    mapping = dict(mapping)
    mapping.setdefault(COMPANION_STAT, "companion_summon_time_increase_pct")
    base = sensitivity._Base(inputs, class_module=class_module)
    runner = base.line_runner(long_term=True) if smooth else LP.LineRunner(base, smooth=False, long_term=True)
    w = runner.w                                                       # the LONG-TERM weights (``weight_band``): the derived ones where one phase only counts / inside the band
    kinds = {k: LP.kind_of(t) for k, _l, t in spec.stat_list}
    ms = spec.mainstat
    model_keys = set(LINE_MODEL_KEYS) | {ms.pct, ms.flat}
    typed = runner.typed
    curves, line_curves, exact = {}, {}, {}

    smooth_keys = {ms.flat, ms.pct}                                           # the main stat (flat and %): a parabola in its total (``SmoothCurve``)

    def model_curve(key):
        if key not in curves:
            cls = SmoothCurve if key in smooth_keys else ExactCurve
            curves[key] = cls(lambda x, key=key: runner.run({key: x}), typed(key), w, "weighted", kinds[key], key)
        return curves[key]
    pair = None
    m = base.model
    if "min_damage" in kinds and "max_damage" in kinds and hasattr(m, "min_damage") and hasattr(m, "max_damage"):
        pair = PairCurve(typed("min_damage"), typed("max_damage"), m.min_damage - typed("min_damage"), m.max_damage - typed("max_damage"))
    for stat, key in mapping.items():
        if key is None or key not in kinds:
            continue
        if key == "companion_summon_time_increase_pct" and not comp_present:
            continue
        if key in ("min_damage", "max_damage") and pair is not None:
            line_curves[stat] = (pair, "min" if key == "min_damage" else "max", 1.0)
        elif key == "final_damage":
            curves.setdefault(key, MultCurve(typed(key)))
            line_curves[stat] = (curves[key], None, 1.0)
        elif key in model_keys:
            line_curves[stat] = (model_curve(key), None, 1.0)
    if ms.pct in kinds:                                                    # "Main Stat % per 4 Levels": floor(level / 4) points of the main stat %
        line_curves[MAIN_PCT_PER_LEVELS] = (model_curve(ms.pct), None, float(int((level or 0) / 4)))
    if ms.flat in kinds:                                                   # "Main Stat Per Level": level points of the flat main stat
        line_curves["Main Stat Per Level"] = (model_curve(ms.flat), None, float(level or 0))
    if mapping.get(MP_STAT) == "mp_pct_equips" and float(inputs.get("total_mp") or 0) > 0:
        pots = float(inputs.get("mp_pct_potentials") or 0)
        held = float(inputs.get("mp_pct_equips") or 0) + pots                # Total MP contains the equipment's and the potential lines' MP % (the gear's lines are inside it)
        curves["mp_pct_equips"] = ExactCurve(lambda x, pots=pots: runner.run({"mp_pct_equips": x - pots}), held, w, "weighted", LP.KIND_ADD, "mp_pct_equips")
        line_curves[MP_STAT] = (curves["mp_pct_equips"], None, 1.0)
    table = dict(table)
    comp_key = mapping.get(COMPANION_STAT)
    if comp_present and comp_key == "companion_summon_time_increase_pct" and COMPANION_STAT in line_curves:
        curve = line_curves[COMPANION_STAT][0]
        table[COMPANION_STAT] = baseline * (curve.factor(20, curve.typed) - 1) / 20       # display stand-in (the real value comes from the model at each total)
    exact = {stat: c for stat, (c, _comp, _per) in line_curves.items() if isinstance(c, ExactCurve) and c.cid not in ("final_damage", "min_max_damage")}
    return Pricing(baseline, table, cdr_current, cdr_table, None, None, exact, line_curves, runner, weights_used=runner.weights_used())


def _exact_curves(inputs, runner, spec, mapping, w, cdr_typed):
    """{stat: ExactCurve} of the ``EXACT_STATS`` the class's Sensitivity spec sweeps; typed = the Inputs value (it includes the lines on the gear)."""
    keys = {k for k, _l, _t in spec.stat_list}
    out = {}
    for stat in EXACT_STATS:
        key = mapping.get(stat)
        if stat == MP_STAT:
            total = float(inputs.get("total_mp") or 0)
            if not total or key is None:
                continue
            held = float(inputs.get("mp_pct_equips") or 0) + float(inputs.get("mp_pct_potentials") or 0)      # Total MP contains both (the lines of the gear are inside it)
            base_mp = total / (1 + held / 100)
            out[stat] = ExactCurve(lambda x, base_mp=base_mp: runner("total_mp", base_mp * (1 + x / 100)), held, w, EXACT_STATS[stat][2])
            continue
        if key is None or key not in keys:
            continue
        typed = cdr_typed if (stat == CDR_STAT and cdr_typed is not None) else float(inputs.get(key) or 0)
        out[stat] = ExactCurve(lambda x, key=key: runner(key, x), typed, w, EXACT_STATS[stat][2])
    return out


def _companion_pricing(model, inputs, sens_result):
    from .common import companion as comp_mod
    from . import artifacts as art_mod
    host, choice, lvl = model.comp_host, model.companion_choice, model.companion_level
    st = sens_result.get("summon_time")
    if st is not None:
        b0 = st["b0"]
    else:
        own = inputs.get("companion_potential_lines_pct") or 0
        b0 = max(0, (inputs.get("companion_summon_time_increase_pct") or 0) - own) + art_mod.summon_time_inc_pct(model.eq)
    return CompanionPricing(lambda inc: comp_mod.run(comp_mod.duration_host(host), choice, lvl, inc), b0, host["w"], host["player_boss"], host["player_norm"],
                            total=model.total_dps, current_blend=model.companion_dps,
                            typed=inputs.get("companion_summon_time_increase_pct") or 0, held=inputs.get("companion_potential_lines_pct") or 0)


def _block_runner(inputs, class_module):
    """``run(input key, total) -> (Total, boss-only, normal-only DPS)``: the class model re-run with ONE Inputs value replaced (a Sensitivity block with the strip
    re-solved and the summon time searched again = a plain ``compute``), the evaluated main model built lazily on the first call."""
    state = {}

    def base():
        if "base" not in state:
            from . import sensitivity
            state["base"] = sensitivity._Base(inputs, class_module=class_module)
        return state["base"]

    def run(key, value):
        return base().block({key: value}, {}, rebuild=True, full_search=True)

    def growth(key, value):
        """The time-weighted growth over the main model of the same run (``_Base.weighted_ratio`` of its two branches)."""
        _total, boss, normal = run(key, value)
        return base().weighted_ratio(boss, normal)
    run.growth = growth
    return run
