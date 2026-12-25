"""The MP cost of a stat, priced analytically on the plan's own fight (2026-12-25; owner: 'We don't want to neglect the MP cost, but averaging everything isn't correct here.  A good plan makes sure
only BASIC ATTACKS lose the buff (Element Amplification), so the cost of less MP margin is more BASIC attacks that don't get the boost, which is much cheaper.  The same goes for attack speed gains').

THE PROBLEM.  Element Amplification gives the mages +27 % Final Damage to every damage event that lands with the pool at / above 35 %; MP Eater's Attack Speed mastery is on the same line.  A character whose
Total MP is near the pool that keeps the damage above the line sits on a cliff: a skill level, a faster caster or a smaller pool moves a few events across the line.  The old pricing read that off whole model
runs of a CARRIED plan (a plan replayed at the changed stat idles at every pinned cast, one cast moves across a window edge ...): the owner's skill-level row read 7.2 units per 1 % at 18,456 Total MP against
3.9 without an MP limit, the Max MP row 628 / 1,391 MP per 1 % with two small changes of the potion rule, Breakthrough 403 against 1,834.

THE PRICE.  A stat's value is split in two parts that never meet in one noisy run:

* the DAMAGE it brings, read off the model with the MP economy held at the baseline's (skill levels: ``timeline.cost_levels`` freezes every skill's cost and MP Eater's recovery; the pool: unchanged) - a
  clean number - and
* the MP it costs (a level raises every cast's cost by the model's own ``mpFactors`` ratio, a faster caster drains the pool faster, a smaller pool has less to spend), priced HERE on the PLAN's own events.

The plan's pool trace is a sawtooth (the potion refills it every 12 s).  Changing the economy rescales the drain from the last potion: ``pool'(t) = C' - rho (C - pool(t))`` with ``C'`` the new Total MP and
``rho`` the new net drain over the old, so an event at the plan's pool ``p`` is below Element Amplification's line ``a C'`` exactly when ``p < C - (1 - a) C' / rho`` - the line slides along the plan's own
trace.  Every damage event of the plan (``model.impact_samples``: the model's own damage per impact) loses the share ``f = fd / (100 + fd)``
of its damage below the line, so a row's DPS moves by ``S(line') / S(line)`` with ``S = sum over its events w_ideal (1 - f below)``.

WHAT PAYS (owner, 2026-12-25: 'assume the burst skills are placed in the right window by the plan, WITHOUT verifying it, so they never pay; price the basic attack, the procs and the DoT ticks'): the Basic Attack
row's hits, the PROCS a below-line attack triggers (Ignite, Elemental Drain, Meteor proc ... : rows of no cast) and the DoT / summon TICKS (rows the model computes as periodic ticks, ``model.periodic_counts``) are
priced; the BURSTS of a cooldown skill's cast (``burst_rows``) are not: its direct hits and the field / delayed row the class links to it (``FIELD_ROWS``: Mist Eruption, the second burst of Poison Mist; the owner:
'Mist Eruption shouldn't be priced either') - a burst skill's own DoT row stays priced.  The classification reads the model's data (the cast table's ``basic`` flag and cooldown, ``timeline.SOURCES``,
``periodic_counts``, ``FIELD_ROWS``), never a skill name.  This is the model's own accounting (``event_damage.amp_factor``) at the
plan's own cast times: at a bigger pool it reproduces the carried-plan row ratios of the full model to 4 digits (owner profile, Chapter Boss at 20,000 Total MP: basic attack +1.29 % against +1.29 %, Meteor
proc +1.29 %, Flame Haze fog +1.51 %), but it has none of the carried plan's noise (no pinned cast idles, no cast crosses a window edge): the plan keeps its cast times, only the line moves.

SMOOTH, AND TRUE: MP Eater is a dice roll (50 % chance of 2.4 % of the pool per attack cast), so the pool at a given moment of a potion cycle is the plan's EXPECTED trace plus noise with sd
``sigma x sqrt(attack casts since the potion)`` (``sigma`` = amount x sqrt(chance (1 - chance)): 228 MP at the owner's pool, ~900 MP at the end of a cycle - his own log: 5,698 .. 7,826 MP before the five
potions).  An event is below the line with probability ``Phi((line' - p) / sd)``, not 0 / 1: the loss is the model's hard staircase AVERAGED over the dice, so it is a smooth, monotone function of Total MP
(a +1 % larger pool is never worth less than a +0.5 % one).  It never reaches exactly 0 at ``mp_sweet_spot`` (the least pool at which the EXPECTED trace keeps every attack cast above the line): at that pool
the line is still crossed in about every other cycle, and the row value only fades out ~2 sd (about 2,000 MP at the owner's pool) beyond it.

WHERE IT IS USED (one function, so every price agrees): ``engine/sensitivity.py`` ``_Base.block`` multiplies the DAMAGE-side block of a skill-level or Max MP what-if by ``Economy.factors`` - the Stat values rows of
the skill levels and of Max MP (flat / %), the cube lines and Equipment compare lines of those stats, Artifact potentials all go through it - and the Attack Speed row (the analytic stack of
``engine/smoothing.py``) adds ``Economy.speed_eps``.  The economy exists only for a timed fight of a mage with a Total MP and without Icy Soul Rock / a Bishop pulse (``economy``); every other character keeps
the carried-plan pricing, Average mode and unlimited MP are untouched bit for bit.

NOT PRICED (named): the BURSTS of the cooldown skills - direct hits and the ``FIELD_ROWS`` row (assumed to sit in a window above the line, unverified: a burst cast that lands below it at a small pool is not charged, ``burst_rows``; KNOWN_GAPS has Chapter Boss 12,000 / 14,000 / 19,800), MP Eater's +7 % Attack Speed below the line (the plan's cast grid is fixed: ~0.1 % at the owner's pool), the casts a pool cannot FUND (the price is the whole MP cost while the pool pays
every attack cast of the unlimited-MP rotation - the owner's Chapter Boss down to 14,000 Total MP, Breakthrough 40-2 down to ~15,000; below that MP also binds through lost casts, elasticity 0.35 - 0.66 of DPS to
the pool against ~0.1 here: a lower bound for the value of MP, an upper bound for a level), the companion's damage, and the plan's own adaptation - a plan can shift an expensive skill to just after a potion, which keeps the pool of the cycle's end higher (the owner's fresh-plan searches read a level's cost between 4 % and 55 % of
its damage; this price, at his pool, reads 33 %: an upper bound for the plan that keeps its cast times).
"""
import math
from bisect import bisect_right
from importlib import import_module

from . import timeline as TL

ENABLED = True                    # False = no analytic MP pricing anywhere (measurements; the old carried-plan rows)
NOISE = True                      # False = hard thresholds (the model's own deterministic accounting; measurements)



def economy(base):
    """The ``Economy`` of the evaluated character ``base`` (``engine.sensitivity._Base``), or None when the analytic price does not apply: ``ENABLED`` off, the workbook semantics (``naive``), a fight
    without a cast timeline (Chapter Hunt, Average mode: closed-form rows, exact and monotone as they are), no Total MP, no Element Amplification (every other class: an MP-starved caster loses CASTS there, a
    different cost that the carried-plan pricing keeps), Icy Soul Rock (its crit-damage stacks follow the pool) or a Bishop companion pulse (its Final Damage follows the pool).  Built once per character."""
    if not ENABLED or base.naive:
        return None
    hit = base.__dict__.get("_mp_economy", 0)
    if hit != 0:
        return hit
    base._mp_economy = None
    model = base.model
    t = getattr(model.content, "timeline", None)
    samples = getattr(model, "impact_samples", None)
    info = getattr(model, "event_info", None)
    if (t is None or not samples or not info or not t.capacity or not t.amp or len(t.amp) < 3 or not t.amp[2] or t.icy_equipped or t.bishop):
        return None
    base._mp_economy = Economy(t, base.inputs, model.result(), samples, info, exclude=burst_rows(model))
    return base._mp_economy


def burst_rows(model):
    """The damage rows that are BURSTS of a cooldown skill's cast.  Owner decision, 2026-12-25: 'assume the burst skills are placed in the right window by the plan, without verifying it, so they never pay: price the
    basic attack, the procs and the DoT ticks' (and 'Mist Eruption shouldn't be priced either': it is the second burst of the Poison Mist skill).  Classified from the model's own data, never by name:

    * the DIRECT HITS of a cast: a row of a timeline action that is an attack, is not the basic attack and has a cooldown (``timeline.SOURCES`` maps the cast table's skill id to its damage rows), UNLESS the model
      computes the row as periodic ticks (``model.periodic_counts``: the DoT / summon rows - a tick belongs to the DoT, not to the cast's direct hit, so a burst skill's own DoT row stays priced);
    * the FIELD / delayed rows of such a cast: the class's ``FIELD_ROWS`` (``{row: skill ids}``, the data the placement uses to link the row to its casts, ``anchors.field_skills`` / ``cooldown_chains``: a field's
      explosion that fires seconds after the cast, FP Mage's Mist Eruption <- Poison Mist / Flame Haze) when one of the listed skills is such a cooldown attack.  Another class's delayed field burst follows
      the same rule by listing its row in its ``FIELD_ROWS``.

    The basic attack, the procs (rows of no cast) and the periodic rows are never burst."""
    t = model.content.timeline
    periodic = set(getattr(model, "periodic_counts", {}))
    cooldown_attacks = {a["id"] for a in t.actions if a.get("attack") and not a["basic"] and a["cd"]}
    direct = {key for sid in cooldown_attacks for key in TL.SOURCES.get(sid, "").split() if key not in periodic}
    field = {row for row, ids in (getattr(model, "FIELD_ROWS", None) or {}).items() if cooldown_attacks & set(ids)}
    return frozenset(direct | field)


def _phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


class Economy:
    """The MP economy of one character's plan: ``t`` = its ``timeline.Timeline`` (casts, pool trace, potions), ``inputs`` = the model inputs (the skill levels), ``result`` = ``result()`` of the model
    (the rows' DPS per branch), ``samples`` = ``model.impact_samples``, ``info`` = ``model.event_info`` (the boss split, the fight's end), ``exclude`` = the row keys whose events are NOT priced
    (production: ``burst_rows``; a test / measurement passes ``()`` to price every event)."""

    def __init__(self, t, inputs, result, samples, info, exclude=()):
        self.t, self.inputs = t, dict(inputs)
        self.capacity = float(t.capacity)
        self.a = t.amp[0] / 100.0                                    # the line, as a share of Total MP
        fd = t.amp[2]
        self.f = fd / (100.0 + fd)                                   # the share of an event's damage Element Amplification gives
        self.fd = fd
        rules = getattr(import_module(f"engine.data.{t.job}"), "MP_RULES")["eater"]
        chance = rules["chance"] / 100.0
        amount = t.eater * self.capacity / chance if chance else 0.0       # MP one proc recovers (0 below MP Eater's unlock level: no dice, hard thresholds)
        self.sigma = amount * math.sqrt(chance * (1.0 - chance)) if NOISE else 0.0
        split = info["boss_ms"]
        by_id = {a["id"]: a for a in t.actions}
        starts = sorted(c.start for c in t.casts if by_id.get(c.skill, {}).get("attack"))
        times = [b[0] for b in t.balances]
        potions = [u[0] for u in t.potions]
        # the OPENING (before the first potion) is not a cycle of the 12 s cadence: the first potion is drunk when the pool reaches the trigger (40 % of Total MP), so however the costs, the pool or the dice
        # move, the pool of the opening ends at the trigger (to within one poll) - never far below the line.  Its events keep the state the plan has them in.
        opening = potions[0] if potions else float("inf")
        line = self.a * self.capacity                               # Element Amplification's line in MP

        def pool_at(at):
            return t.balances[bisect_right(times, at) - 1][1] if times and times[0] <= at else t.capacity

        def sd_at(at):
            j = bisect_right(potions, at) - 1
            last = potions[j] if j >= 0 else 0
            return self.sigma * math.sqrt(max(0, bisect_right(starts, at) - bisect_right(starts, last)))
        # per branch: the DPS the rows keep (rows without events: closed-form pieces, the companion), and the weighted events of the rows that have them
        out = {}
        self.rows = {}                                               # branch -> {row key: (full, den, ((pool, sd, weight), ...))}: the events of a row with the weight they would have above the line
        skills = {s["key"]: s for s in result["skills"]}
        self.exclude = frozenset(exclude)
        for branch, field in (("boss", "boss_dps"), ("normal", "normal_dps")):
            total = float(result[field])
            fixed = total                                            # the DPS of everything that has no events (closed-form pieces, the companion)
            events = {}                                              # (pool, sd) -> coefficient: the sum over rows of  DPS_r / S_r(line) * w_ideal  of its events there
            constant = 0.0                                           # sum over rows of  DPS_r x full_r / S_r(line)   (their DPS when no event is below the line, scaled to the baseline)
            self.rows[branch] = {}
            for key, (smp, _rows) in samples.items():
                d = skills[key][field] if key in skills else 0.0
                picked = [(at, w) for at, w in smp if (at >= split if branch == "boss" else (not split or at < split))]
                if d <= 0 or not picked or key in self.exclude:
                    continue
                items, kept = [], 0.0                                # items: the events of the potion cycles on the 12 s cadence; kept: the part of the row's loss that does not move
                for at, w in picked:
                    p = pool_at(at)
                    below = 100 * p < t.amp[0] * t.capacity
                    ideal = w * (1.0 + fd / 100.0) if below else w
                    if at < opening:
                        kept += ideal * (self.f if below else 0.0)            # (see ``opening``)
                        items.append((None, 0.0, ideal))
                    else:
                        items.append((round(p, 3), round(sd_at(at), 3), ideal))
                merged = {}
                for p, sd, w in items:
                    merged[p, sd] = merged.get((p, sd), 0.0) + w
                full = sum(w for _, _, w in items)
                moving = tuple(sorted((p, sd, w) for (p, sd), w in merged.items() if p is not None))
                den = full - kept - self.f * sum(w * self._below(p, sd, line) for p, sd, w in moving)          # the row's smoothed baseline: S_r(line)
                if den <= 0:
                    continue
                fixed -= d
                k = d / den
                constant += k * (full - kept)
                self.rows[branch][key] = (full - kept, den, moving)
                for p, sd, w in moving:
                    events[p, sd] = events.get((p, sd), 0.0) + k * w
            out[branch] = dict(total=total, fixed=fixed, constant=constant, events=sorted((p, sd, c) for (p, sd), c in events.items()))
        self.branches = out
        self.line = line
        self.n_events = sum(len(b["events"]) for b in out.values())
        # the plan's own casts and costs, for the drain a level change rescales
        self._by_id = by_id
        self._spent = [(c, by_id[c.skill]) for c in t.casts if c.start < t.duration and c.skill in by_id]
        self._attack_casts = sum(1 for _c, row in self._spent if row.get("attack"))

    @staticmethod
    def _below(p, sd, line):
        """The probability that an event whose expected pool is ``p`` is below ``line`` (sd 0 = the model's own hard test)."""
        return (1.0 if p < line else 0.0) if sd <= 0 else _phi((line - p) / sd)

    # ---- the new line ------------------------------------------------------------------------------------------------------------
    def drain_ratio(self, levels=(), basic_rate=1.0):
        """``rho``: the net MP the plan drains per potion cycle at the changed economy over the typed one.  ``levels`` = ``((level key, levels added), ...)``: every cast of the plan at its new cost (the same
        ``mpFactors`` lookup as the cast table, Element Amplification's +10 % where the cast had it) less MP Eater's recovery at the new levels and the regen; ``basic_rate`` = the growth of the basic
        attack count of a faster caster (the cooldown skills are cast as often as before, the basic attacks - the cheap filler - more often)."""
        t = self.t
        regen = t._regen * (t.duration // 1000)
        delta = dict(levels)
        lv = tuple((self.inputs.get(k) or 0) + delta.get(k, 0.0) for k in TL.LEVEL_FIELDS)
        level = self.inputs["level"]
        eater1 = TL.mp_rules(t.job, dict(self.inputs, **dict(zip(TL.LEVEL_FIELDS, lv))))[1] if levels else t.eater
        base_spend = new_spend = 0.0
        base_rec = new_rec = float(regen)                                        # (the pool recovers by the regen and by MP Eater's procs)
        for c, row in self._spent:
            k = basic_rate if row["basic"] else 1.0
            cost = c.cost
            if levels:
                cost = TL.cast_cost(row, level, lv)
                if c.amped and cost:
                    cost = cost * (1000 + round(t.amp[1] * 10)) // 1000
            base_spend += c.cost
            new_spend += cost * k
            if row.get("attack"):
                base_rec += t.eater * self.capacity
                new_rec += eater1 * self.capacity * k
        base_net = base_spend - base_rec
        new_net = new_spend - new_rec
        return new_net / base_net if base_net > 0 else 1.0

    def _factor(self, branch, line):
        b = self.branches[branch]
        if not b["total"]:
            return 1.0
        below = sum(c * self._below(p, sd, line) for p, sd, c in b["events"])
        return (b["fixed"] + b["constant"] - self.f * below) / b["total"]

    def _line(self, pool, levels, basic_rate):
        """The new line (in MP, on the plan's pool trace) of a change of the economy."""
        rho = self.drain_ratio(levels, basic_rate)
        return self.capacity - (1.0 - self.a) * (self.capacity + pool) / rho, rho

    def row_factor(self, branch, key, pool=0.0, levels=(), basic_rate=1.0):
        """The DPS of ONE row (``key``) in ``branch`` at the changed economy over the typed one - what ``factors`` sums over the rows (diagnostics / tests); 1.0 for a row without events."""
        line, _rho = self._line(pool, tuple((k, v) for k, v in levels if v), basic_rate)
        full, den, items = self.rows[branch].get(key, (0.0, 0.0, ()))
        if not den:
            return 1.0
        return (full - self.f * sum(w * self._below(p, sd, line) for p, sd, w in items)) / den / ((full - self.f * sum(w * self._below(p, sd, self.line) for p, sd, w in items)) / den)

    def factors(self, pool=0.0, levels=(), basic_rate=1.0):
        """``{"boss": r, "normal": r}``: the DPS of each branch at the changed economy over the typed one, from the MP side alone: ``pool`` = MP added to Total MP, ``levels`` = ``((level key, levels
        added), ...)``, ``basic_rate`` = the growth of the basic attack count of a faster caster.  1.0 (exactly) for no change."""
        levels = tuple((k, v) for k, v in levels if v)
        line, rho = self._line(pool, levels, basic_rate)                       # an event at the plan's pool p is below the new line when p < line
        if not pool and abs(rho - 1.0) < 1e-12:
            return {"boss": 1.0, "normal": 1.0}
        return {br: self._factor(br, line) / self._factor(br, self.line) for br in self.branches}

    def speed_eps(self, rows, dx, basic_rate):
        """The relative DPS growth per effective Attack Speed point that the pool a faster caster drains takes back, ``{branch: {row key: eps <= 0}}`` for the ROW keys in ``rows`` that have events (the
        branches share the plan's events, split by the boss arrival): ``dx`` = the probe (effective points), ``basic_rate`` = the growth of the basic attack count at the probe, ``eps = (S_r(line') / S_r(line) - 1) / dx``."""
        line, _rho = self._line(0.0, (), basic_rate)
        out = {}
        for branch, table in self.rows.items():
            out[branch] = {}
            for key, (full, den, items) in table.items():
                if key in rows:
                    below = sum(w * self._below(p, sd, line) for p, sd, w in items)
                    out[branch][key] = min(0.0, ((full - self.f * below) / den - 1.0) / dx)
        return out
