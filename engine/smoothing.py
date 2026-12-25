"""Smoothed responses of the stats whose DPS-vs-total curve is noisy (2026-12-22; owner report: the earrings read 7 % - their 7 % Attack Speed line was "worth" -2.9 %).

The whole class model is a chaotic function of some stats: the cast timeline re-aligns itself with every change (whole casts, stun / knockdown windows, the held plan, the potion
moment, the companion's summon), so DPS(total) of Attack Speed, Skill Cooldown Decrease, Buff Duration, Max MP %, skill levels and Companion Summoning Time zig-zags by a few %
(and in Breakthrough the boss branch drops 25 - 40 % at about a third of the totals because a held cast lands one frame outside a stun window).  A line is worth the DIFFERENCE of two
points of that curve, so one bad point made a line of 7 % read negative and the gap between "worn" and "rolled" lines inconsistent.

``StatSmoother`` replaces the raw model runs of those stats by a smooth, monotone curve built ONCE and shared by every consumer (cube lines, Equipment compare, the Stat values Attack Speed
row) through ``line_pricing.LineRunner`` and the process memo below.  Per branch (boss-only / normal-only DPS, blended by the time weight afterwards like every Sensitivity gain, CLAUDE.md bug 9):

* ``ANALYTIC`` (Attack Speed, in a fight with a cast timeline; owner, 2026-12-22): the value is DERIVED from the current optimised plan instead of searched.  Attack speed changes the number of
  basic attacks (player AND companion) and the rate of every proc / artifact that depends on it, so the slope of each branch is the STACK of those effects over the rows of the typed plan's own fight:
  ``slope_b = sum over rows r of share_r * eps_r`` - ``share_r`` = the row's DPS in the TIMELINE result's branch total (the companion block is one row), ``eps_r`` = the relative growth per EFFECTIVE Attack
  Speed point of that row measured on the model's CLOSED-FORM rows (``timeline_mode`` Average: smooth by construction, procs and artifacts included), a finite difference typed -> typed + ``Spec.probe``
  (8 points; +4 gives the same).  The Basic Attack row's ``eps`` is replaced by the timeline's own TIME BUDGET: the plan casts the same skills, only faster (they take ``T_s / rho``), and the basic attacks
  fill what is left, so their count grows by ``(rho - 1) * T_fight / T_basic`` (``rho`` = actions per second at the probe / at the typed total, ``T_basic`` = the plan's basic cast count / actions per second;
  owner profile, Breakthrough: 59 basics in a 42.1 s fight, 33.5 s of it basic attacks, so +1 effective point = +0.645 % basics where the rate alone gives +0.51 %; the basic row carries 21 % of the boss branch).  Rows without a closed-form counterpart contribute 0 and are listed in ``info``.  Each branch
  gets its own exponent ``k_b = slope_b * (100 + typed)`` (``>= 0``): ``S_b(x) / S_b(typed) = ((100 + x) / (100 + typed)) ^ k_b``, the branches blended by the time weight afterwards like every gain (bug 9).
  No placement search, no plays, no stun edge: one timeline result that already exists plus two closed-form runs (a few ms on FP Mage).  History (KNOWN_GAPS "Attack Speed: analytic stack of the
  AS-dependent rows"): a robust fit through 21 knot runs of the baseline plan read 12.08 line points per +1 % in Breakthrough (the plan is not re-optimised at another speed: a faster caster fills a 5 ms gap
  before a floor with a whole basic attack and the boss's first stun moves half a second); the optimum of six placement searches played at six totals read 7.37 (``STEP``, below) but cost 21 of 27 s and
  depended on search luck (Breakthrough 4.3 .. 7.3 with different three-search pools, Enhancement Dungeon 21.7 for a two-step version); the analytic stack is 6.90 (timeline-off model 7.08).
* ``STEP`` (the search-based estimator, ``STEP_REFERENCE``): kept ONLY as an opt-in REFERENCE for tests (``LineRunner.step_reference``; production never reaches it).  More attack speed can never lose under
  OPTIMAL play, so the curve is the growth of the OPTIMUM: the model played with the best placement plan (hold) FOUND AT each total, the best of the baseline's plan, its EXACT REPLAY (strict floors,
  ``timeline.Strict``) and six light placement searches at typed -6 .. +30, all played at the typed total and at +6 .. +30 effective points and chosen by the placement objective of that total (reference = the
  plain rotation there).  Both branches carry one exponent, the least-squares slope of ``ln`` of the running maximum of the blended growth on ``ln((100 + x) / (100 + typed))``.  EDGE totals - the winning
  plan has FEWER stun events than the baseline's fight (the companion's action grid is a knife-edge: Breakthrough, typed 68, its third Maelstrom at 39380 ms is dropped at 77 and 80, the fight ends
  2115 ms earlier, boss -26 %) - are not samples: left out of the regression and the running maximum, the grid grows by 6 points (a search each) until four totals are valid or +48 (``info["fallback"]``).
  The curve is a function of the EFFECTIVE Attack Speed (the total after diminishing returns): a line of ``a`` points added at ``t`` moves it by ``a (1 - t/150)`` (a 7 line at 68: +3.83), removing a
  worn one by ``t - remove(t, a)`` (63.99: -4.01); ``LineRunner`` / ``CubeModel`` / ``equipment_exact`` / the Stat values row only ever hand it totals.
* ``RECORDS`` (Cooldown Decrease, Buff Duration, Max MP %, Companion Summoning Time, skill levels): a player with more of the stat can always play the plan of a player with less (hold
  casts back, spend less MP), so the response is the running maximum of the knots (the envelope: a search failure can only be a dip) interpolated linearly between the knots; flat past the
  last knot and below the first.  Skill levels follow the same envelope (owner decision 2026-12-23: a level that costs more MP can make an MP-starved rotation cast fewer skills, and that is worth 0 - an MP-starved caster would not take the level - never a loss).  Every knot is one model
  run of the ONE changed stat with the Sensitivity block-only terms (``LineRunner``; the MP potion follows the constant rule of the changed character by itself); knots are computed on demand (a curve only needs the knots below the queried total).

Everything the smoother computes is stored in a process-wide memo keyed by (class, character, stat), so the Stat values stream, the cube pricing and Equipment compare of one character
share it.  No randomness: the same character gives the same curve whatever the request order.
"""
import math
from collections import OrderedDict


STEP, RECORDS, ANALYTIC = "step", "records", "analytic"
ENABLED = True                 # False = one raw model run per total everywhere (tests that compare the pricing with plain model runs; measurements)


class Spec:
    """One stat's smoothing rule.  ``RECORDS``: the window of knots around the typed total (``below`` / ``above`` in the stat's own units, ``step`` apart, the grid anchored at the typed total and
    floored at 0; a negative trend is worth 0 for every stat, skill levels included: the envelope).  ``STEP``: ``points`` = the totals (effective points
    above the typed one) whose OPTIMUM is measured, ``extra`` = the totals (effective points from the typed one, 0 = the baseline's own search) whose placement search is one start of every optimum,
    ``climb`` = a warm start (``placement.climb_from``) from the best start at every point; a total at which the winning plan LOSES a stun against the baseline is an ``edge`` (not a sample), so the
    grid grows by ``grow`` points (each with a search of its own) until ``min_valid`` totals are valid or ``cap`` points above the typed total are reached (then every total counts, as before).
    ``ANALYTIC``: ``probe`` = the effective points of the finite difference of the closed-form rows."""

    def __init__(self, method, below=0.0, above=0.0, step=1.0, points=(), extra=(), climb=False, min_valid=4, cap=48.0, grow=6.0, probe=8.0):
        self.method, self.below, self.above, self.step = method, float(below), float(above), float(step)
        self.points, self.extra, self.climb = tuple(float(p) for p in points), tuple(float(e) for e in extra), climb
        self.min_valid, self.cap, self.grow, self.probe = int(min_valid), float(cap), float(grow), float(probe)


STEP_REFERENCE = Spec(STEP, points=(6, 12, 18, 24, 30), extra=(-6, 6, 12, 18, 24, 30))     # the search-based estimator: opt-in, tests only (``LineRunner.step_reference``)
SPECS = {
    "attack_speed": Spec(ANALYTIC, probe=8),
    "skill_lvl_all": Spec(RECORDS, below=12, above=24, step=12),
    "skill_cooldown_decrease": Spec(RECORDS, below=6, above=4.5, step=1.5),
    "buff_duration_increase_pct": Spec(RECORDS, below=20, above=30, step=10),
    "mp_pct_equips": Spec(RECORDS, below=30, above=30, step=15),
    "companion_summon_time_increase_pct": Spec(RECORDS, below=12, above=40, step=4),
}
MP_KEYS = ("mp_pct_equips",)          # (a mage with the analytic MP price - ``common/mp_pressure.economy`` - has no knots for it: ``LineRunner.smoother`` returns None and the pool is priced directly)

_STORE = OrderedDict()         # (builder, character json, stat key) -> {knot total: (total, boss, normal)}: the knots of one character, shared by every consumer in the process
_STORE_SIZE = 128


def store_for(base, key):
    """The shared knot memo of ``key`` for the character of ``base`` (``engine.sensitivity._Base``): two bases of one character (Stat values, cube pricing, Equipment compare) see the same dict."""
    from .common.memokey import builder_id, inputs_json
    ident = (builder_id(base.module.model), inputs_json(base.inputs), float(base.inputs.get("mp_pct_potentials") or 0.0) if key in MP_KEYS else 0.0, key)
    hit = _STORE.get(ident)
    if hit is None:
        if len(_STORE) >= _STORE_SIZE:
            _STORE.pop(next(iter(_STORE)))
        hit = _STORE[ident] = {}
    return hit


def clear_store():
    _STORE.clear()


def _ratio(v, anchor):
    return v / anchor if anchor else 1.0


class StatSmoother:
    """The smoothed curve of one stat of one character.  ``run(x)`` = the raw model run (``(total, boss, normal)``) with the stat at the total ``x`` and nothing else changed, ``anchor()`` =
    the run at the typed totals, ``w`` = the normal branch's time weight, ``store`` = the memo.  ``plans`` (``STEP`` stats): the placement operations of ``line_pricing._PlanOps`` (baseline plan,
    search, climb, play, plain rotation).  ``ratios(x)`` = ``(S_boss(x) / S_boss(typed), S_normal(x) / S_normal(typed))``; ``growth(x0, x1)`` = the blended relative growth from ``x0`` to ``x1``
    (bug 9); ``triple(x)`` = the anchor's (total, boss, normal) scaled to the total ``x``."""

    def __init__(self, key, spec, typed, w, run, anchor, store, floor=0.0, plans=None):
        self.key, self.spec, self.typed, self.w = key, spec, float(typed), float(w)
        self.floor = float(floor)                           # the lowest total the stat can take (0; Max MP %: minus the potential lines' MP %, which are part of Total MP but not of the typed value)
        self._run, self._anchor, self._store, self._plans = run, anchor, store, plans
        self.xs = self._grid() if spec.method == RECORDS else [round(float(typed), 6)]
        self._fit_cache = {}
        self.knot_runs = 0                                  # model runs THIS smoother made (the memo may have had the rest)
        self.searches = 0                                   # placement searches / climbs THIS smoother ran (a memo hit is not one)
        self.info = None                                    # STEP: what the estimator chose (tests / reports)

    # ---- knots ---------------------------------------------------------------------------------------------------------------
    def _grid(self):
        s, t = self.spec.step, self.typed
        nb, na = int(math.ceil(self.spec.below / s - 1e-9)), int(math.ceil(self.spec.above / s - 1e-9))
        pts = {round(max(self.floor, t + k * s), 6) for k in range(-nb, na + 1)}
        pts.add(round(t, 6))
        return sorted(pts)

    def _raw(self, x):
        if abs(x - self.typed) < 1e-9:
            return self._anchor()
        key = round(x, 6)
        hit = self._store.get(key)
        if hit is None:
            self.knot_runs += 1
            hit = self._store[key] = tuple(float(v) for v in self._run(x))
        return hit

    def _series(self, upto):
        """Per knot ``0..upto`` the (boss, normal) values as ratios to the typed run."""
        a = self._anchor()
        out = []
        for x in self.xs[:upto + 1]:
            r = self._raw(x)
            out.append((_ratio(r[1], a[1]), _ratio(r[2], a[2])))
        return out

    # ---- the curves ----------------------------------------------------------------------------------------------------------------
    # ---- ANALYTIC: the stack of the Attack-Speed-dependent rows of the typed plan --------------------------------------------------
    def _analytic_k(self, pool=0.0):
        """The exponents ``(k_boss, k_normal)`` of the analytic stack.  ``pool`` (MP added to Total MP, 0 = the typed character): the MP term of the stack read at a larger pool - what the Stat values Attack Speed
        row's monotone envelope over the pool needs (``sensitivity._smoothed_average``); everything else of the stack (the closed-form rows, the time budget) does not depend on the pool."""
        pool = round(float(pool), 6)
        hit = self._fit_cache.get(("k", pool)) if pool else self._fit_cache.get("k")
        if hit is None:
            ops, x0, dx = self._plans, self.typed, self.spec.probe

            def counted(key, fn):
                def run():
                    self.knot_runs += 1
                    return fn()
                return self._memo(key, run)
            tl = self._memo(("analytic", "timeline"), ops.timeline)                                          # the typed plan's own fight: rows per branch, its time budget
            a0 = counted(("analytic", "closed", round(x0, 6)), lambda: ops.closed_form(x0))                  # the closed-form rows at the typed total and at the probe
            a1 = counted(("analytic", "closed", round(x0 + dx, 6)), lambda: ops.closed_form(x0 + dx))
            rho = a1["aps"] / a0["aps"] if a0["aps"] else 1.0
            fight, basic = tl["fight_s"], tl["basic_s"]
            eps_basic = (rho - 1.0) * (fight / basic) / dx if fight > 0 and basic > 0 else None            # the basic count grows by (rho - 1) T_fight / T_basic: the skills take 1 / rho of their time, basics fill the rest
            # the pool a faster caster drains (engine/common/mp_pressure.py; None without the mages' rule / a Total MP): the cooldown skills are cast as often as before, only the basic attacks (the cheap filler)
            # are cast more often - by the growth of their count above
            self.basic_rate = 1.0 + (eps_basic if eps_basic is not None else rho - 1.0) * dx                 # the growth of the basic attack count at the probe (the MP term reads it)
            mp = self._memo(("analytic", "mp", pool), lambda: ops.mp_pressure(self.basic_rate, dx, pool)) if hasattr(ops, "mp_pressure") else None
            ks, branches = {}, {}
            for br in ("boss", "normal"):
                total, rows = tl["branches"][br]
                slope, carriers, missing = 0.0, [], []
                for key, dps in rows.items():
                    share = dps / total if total > 0 else 0.0
                    if key == tl["basic_key"] and eps_basic is not None:
                        eps = eps_basic
                    elif a0["rows"][br].get(key, 0.0) > 0 and key in a1["rows"][br]:
                        eps = (a1["rows"][br][key] / a0["rows"][br][key] - 1.0) / dx
                    else:
                        eps = 0.0
                        if share > 0:
                            missing.append((key, share))
                    if mp is not None:
                        eps += mp[br].get(key, 0.0)                                                          # the pool a faster caster drains: <= 0, the rows with damage events only
                    slope += share * eps
                    carriers.append((key, share, eps, share * eps))
                ks[br] = max(0.0, slope * (100.0 + x0))                                                        # S(x) / S(typed) = ((100 + x) / (100 + typed)) ^ k  ->  slope per effective point = k / (100 + typed)
                branches[br] = dict(slope=slope, k=ks[br], carriers=sorted(carriers, key=lambda c: -abs(c[3])), missing=sorted(missing, key=lambda m: -m[1]))
            hit = (ks["boss"], ks["normal"])
            if pool:
                self._fit_cache[("k", pool)] = hit
            else:
                self._fit_cache["k"] = hit
                self.info = dict(method=ANALYTIC, k=hit, rho=rho, mp=mp, eps_basic=eps_basic, fight_s=fight, basic_s=basic, n_basic=tl.get("n_basic"), probe=dx, branches=branches, names=tl.get("names", {}))
        return hit

    # ---- STEP: the growth of the optimum ----------------------------------------------------------------------------------------
    def targets(self):
        """The totals whose optimum is measured besides the typed one: ``spec.points`` effective points above it."""
        return [self.typed + p for p in self.spec.points]

    def _memo(self, key, fn):
        hit = self._store.get(key)
        if hit is None:
            hit = self._store[key] = fn()
        return hit

    def _search(self, x):
        def run():
            self.searches += 1
            return self._plans.search(x)
        return self._memo(("search", round(x, 6)), run)

    def _climb(self, x, plan):
        def run():
            self.searches += 1
            return self._plans.climb(x, plan)
        return self._memo(("climb", round(x, 6), plan), run)

    def _play(self, x, plan):
        def run():
            self.knot_runs += 1
            res = self._plans.play(x, plan)
            return tuple(float(v) for v in res[:3]) + (res[3] if len(res) > 3 else None,)
        return self._memo(("play", round(x, 6), plan), run)

    def _plain(self, x):
        def run():
            self.knot_runs += 1
            return tuple(float(v) for v in self._plans.plain(x))
        return self._memo(("plain", round(x, 6)), run)

    def optimum(self, x, pool):
        """``(boss, normal, plan, score, stuns)`` of the best placement plan at the total ``x``: every plan of ``pool`` played there, then the warm start from the best of them (``spec.climb``), the winner by
        the placement objective of ``x`` - ``(1 - w) boss / boss_plain + w normal / normal_plain``, the reference being the plain rotation at the same ``x``.  The first of equal scores wins.
        ``stuns`` = the winner's ``sensitivity.stun_signature`` (None when the model gives none)."""
        pb, pn = self._plain(x)
        w = self.w

        def score(b, n):
            return (1 - w) * (b / pb if pb else 1.0) + w * (n / pn if pn else 1.0)
        best = None
        for plan in pool:
            _t, b, n, stuns = self._play(x, plan)
            sc = score(b, n)
            if best is None or sc > best[3] + 1e-12:
                best = (b, n, plan, sc, stuns)
        if self.spec.climb and best is not None:
            plan = self._climb(x, best[2])
            if plan != best[2]:
                _t, b, n, stuns = self._play(x, plan)
                sc = score(b, n)
                if sc > best[3] + 1e-12:
                    best = (b, n, plan, sc, stuns)
        return best

    @staticmethod
    def stun_diff(signature, reference):
        """``(lost, gained)`` keys ``(list, source)`` of a stun signature against the reference's: fewer / more events of that list and source."""
        mine, ref = dict(signature or ()), dict(reference or ())
        return sorted(k for k, v in ref.items() if mine.get(k, 0) < v), sorted(k for k, v in mine.items() if v > ref.get(k, 0))

    def _measure(self, totals, pool, reference):
        """The optimum at the typed total and at ``totals`` over ``pool``: ``(anchor optimum, rows)``; a row is ``edge`` when the winning plan has FEWER stun events than ``reference`` (the baseline's) in
        any list / source, and records the lost / gained ones."""
        opt0 = self.optimum(self.typed, pool)
        rows = []
        for t in totals:
            opt = self.optimum(t, pool)
            lost, gained = self.stun_diff(opt[4], reference) if opt[4] is not None else ([], [])
            boss, normal = (opt[0] / opt0[0] if opt0[0] > 0 else 1.0), (opt[1] / opt0[1] if opt0[1] > 0 else 1.0)
            rows.append(dict(total=t, plan=opt[2], boss=boss, normal=normal, growth=(1 - self.w) * boss + self.w * normal, lost=lost, gained=gained, edge=bool(lost), failed=False, optimum=None))
        return opt0, rows

    def _step_k(self):
        hit = self._fit_cache.get("k")
        if hit is None:
            x0, sp = self.typed, self.spec
            reference = self._plans.baseline_stuns() if hasattr(self._plans, "baseline_stuns") else None
            starts = [self._plans.baseline_plan(), self._plans.exact_replay()] + [self._search(x0 + e) for e in sp.extra]
            totals = [x0 + p for p in sp.points]
            reached = max(sp.points) if sp.points else 0.0
            pool = list(dict.fromkeys(starts))                  # (equal plans once; the first of equal scores wins: the baseline's own plan first)
            opt0, rows = self._measure(totals, pool, reference)
            # a total at which the winning plan LOSES a stun (the companion's action grid is a knife-edge: its third Maelstrom is dropped, the fight ends early, -26 % of the boss) is not a sample of
            # what more speed does: it is left out, and the grid grows upwards (each new total with a search of its own) until enough totals are valid or the cap is reached
            while sum(1 for r in rows if not r["edge"]) < sp.min_valid and reached + sp.grow <= sp.cap + 1e-9:
                reached += sp.grow
                totals.append(x0 + reached)
                starts.append(self._search(x0 + reached))
                pool = list(dict.fromkeys(starts))
                opt0, rows = self._measure(totals, pool, reference)
            valid = [r for r in rows if not r["edge"]]
            fallback = len(valid) < sp.min_valid
            used = rows if fallback else valid                  # (cap reached with too few valid totals: every total counts, as before)
            running = 1.0
            for r in used:
                running = max(running, r["growth"])             # more attack speed never loses under optimal play: a dip below the best found at a lower total is a failed search, not the answer
                r["failed"] = r["growth"] < running - 1e-12
                r["optimum"] = running
            # least-squares slope of ln(optimum) on ln((100 + x) / (100 + typed)) over the typed total (1 by definition) and the used totals: the anchor's own luck is one point of several
            xs = [0.0] + [math.log((100.0 + r["total"]) / (100.0 + x0)) for r in used]
            ys = [0.0] + [math.log(r["optimum"]) if r["optimum"] > 0 else 0.0 for r in used]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            sxx = sum((x - mx) ** 2 for x in xs)
            k = max(0.0, sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx) if sxx > 0 else 0.0
            hit = self._fit_cache["k"] = (k, k)                 # both branches carry the blended exponent
            anchor_lost, anchor_gained = self.stun_diff(opt0[4], reference) if opt0[4] is not None else ([], [])
            self.info = dict(anchor=opt0, rows=rows, pool=pool, k=k, reached=reached, valid=len(valid), fallback=fallback, edge_totals=[r["total"] for r in rows if r["edge"]],
                             gained_totals=[r["total"] for r in rows if r["gained"]], anchor_stuns=(anchor_lost, anchor_gained))
        return hit

    def _records(self, upto):
        """Running maxima of the boss / normal ratios over the knots ``0..upto``: a stat never reads as a loss (a falling trend, e.g. the skill levels of an MP-starved rotation, is flat)."""
        series = self._series(upto)
        env, best = [], [0.0, 0.0]
        for v in series:
            best = [max(best[0], v[0]), max(best[1], v[1])]
            env.append(tuple(best))
        return env

    def ratios(self, x, pool=0.0):
        """``(boss ratio, normal ratio)`` of the smoothed response at the total ``x`` over the typed total's.  ``pool``: the analytic stack read at a larger Total MP (see ``_analytic_k``)."""
        x = float(x)
        if self.spec.method in (STEP, ANALYTIC):
            if abs(x - self.typed) < 1e-9:
                return 1.0, 1.0
            f = math.log((100.0 + max(x, 0.0)) / (100.0 + max(self.typed, 0.0)))
            kb, kn = self._step_k() if self.spec.method == STEP else self._analytic_k(pool)
            return math.exp(kb * f), math.exp(kn * f)
        xs = self.xs
        if x <= xs[0]:
            hi = 0
        elif x >= xs[-1]:
            hi = len(xs) - 1
        else:
            hi = next(i for i, v in enumerate(xs) if v >= x)
        env = self._records(max(hi, self._index(self.typed)))
        ti = self._index(self.typed)

        def at(br, xq):
            if xq <= xs[0]:
                return env[0][br]
            if xq >= xs[len(env) - 1]:
                return env[-1][br]
            j = next(i for i, v in enumerate(xs[:len(env)]) if v >= xq)
            x0, x1, y0, y1 = xs[j - 1], xs[j], env[j - 1][br], env[j][br]
            return y0 + (y1 - y0) * (xq - x0) / (x1 - x0) if x1 > x0 else y1
        return tuple(_ratio(at(br, x), env[ti][br]) for br in (0, 1))

    def _index(self, x):
        return min(range(len(self.xs)), key=lambda i: abs(self.xs[i] - x))

    def growth(self, x0, x1, pool=0.0):
        """The blended relative growth of the smoothed response from the total ``x0`` to ``x1`` (``pool``: the analytic stack read at a larger Total MP)."""
        (b0, n0), (b1, n1) = self.ratios(x0, pool), self.ratios(x1, pool)
        return (1 - self.w) * _ratio(b1, b0) + self.w * _ratio(n1, n0)

    def triple(self, x):
        """The typed run's ``(total, boss, normal)`` scaled to the total ``x``: boss and normal by their ratios, the total in proportion to their time-weighted blend."""
        t, b, n = self._anchor()
        rb, rn = self.ratios(x)
        nb, nn = b * rb, n * rn
        w = self.w
        old, new = (1 - w) * b + w * n, (1 - w) * nb + w * nn
        return (t * (new / old) if old else t, nb, nn)
