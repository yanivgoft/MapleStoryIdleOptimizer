"""Smoothed responses of the stats whose DPS-vs-total curve is noisy (2026-12-22; owner report: the earrings read 7 % - their 7 % Attack Speed line was "worth" -2.9 %).

The whole class model is a chaotic function of some stats: the cast timeline re-aligns itself with every change (whole casts, stun / knockdown windows, the held plan, the potion
moment, the companion's summon), so DPS(total) of Attack Speed, Skill Cooldown Decrease, Buff Duration, Max MP %, skill levels and Companion Summoning Time zig-zags by a few %
(Attack Speed: +- 3 %, and in Breakthrough the boss branch drops 25 - 40 % at about a third of the totals because a held cast lands one frame outside a stun window; a faster caster
read -2.9 % in the owner's profile).  A line is worth the DIFFERENCE of two points of that curve, so one bad point made a line of 7 % read negative and the gap between "worn" and
"rolled" lines inconsistent.

``StatSmoother`` replaces the raw model runs of those stats by a smooth, monotone curve built ONCE from a few model runs (``knots``) and shared by every consumer (cube lines, Equipment
compare, the Stat values Attack Speed row) through ``line_pricing.LineRunner`` and the process memo below.  Per branch (boss-only / normal-only DPS, blended by the time weight afterwards like
every Sensitivity gain, CLAUDE.md bug 9):

* ``TREND`` (Attack Speed): the response is a smooth trend (about +0.2 - 0.3 % per point) under noise larger than the effect of a single line, so a power law
  ``S(x) / S(typed) = ((100 + x) / (100 + typed)) ^ k`` is fitted by least squares to ``ln`` of the knots that are not failed plans (``_trend_exponent``: a failure is an isolated DOWNWARD
  outlier, never an upward one), ``k >= 0``.  One number per branch; monotone, smooth, ratios compose multiplicatively (the DR-combined totals of several lines).
* ``RECORDS`` (Cooldown Decrease, Buff Duration, Max MP %, Companion Summoning Time, skill levels): a player with more of the stat can always play the plan of a player with less (hold
  casts back, spend less MP), so the response is the running maximum of the knots (the envelope: a search failure can only be a dip) interpolated linearly between the knots; flat past the
  last knot and below the first.  Skill levels keep the raw curve when its trend is negative (an MP-starved rotation: every level raises every MP cost, ``negative_ok``).

Every knot is one model run of the ONE changed stat with the Sensitivity block-only terms (``LineRunner``); Attack Speed knots keep the baseline potion (``fixed_potion``: measured
equal to the re-chosen one within noise, 5 - 10x cheaper), the others choose it again like every probe of a rotation-changing stat.  Knots are computed on demand (a ``RECORDS`` curve only
needs the knots below the queried total) and stored in a process-wide memo keyed by (class, character, stat), so the Stat values stream, the cube pricing and Equipment compare of one
character share them.  No randomness: the same character gives the same curve whatever the request order.
"""
import math
from collections import OrderedDict

TREND, RECORDS = "trend", "records"
ENABLED = True                 # False = one raw model run per total everywhere (tests that compare the pricing with plain model runs; measurements)
LOCAL_MAX_HALF = 2             # TREND: a knot is compared with the best of its +- LOCAL_MAX_HALF neighbours (an isolated downward failure is flagged)
TREND_FAIL = 0.08              # TREND: a knot this far (ratio points) below its neighbours' best / the fitted line is a failed plan and is left out of the fit
TREND_PASSES = 3


class Spec:
    """One stat's smoothing rule: the method, the window of knots around the typed total (``below`` / ``above`` in the stat's own units, ``step`` apart, the grid anchored at the typed total
    and floored at 0), whether the knots keep the baseline potion, and whether a negative trend is real (skill levels of an MP-starved rotation)."""

    def __init__(self, method, below, above, step, fixed_potion=False, negative_ok=False):
        self.method, self.below, self.above, self.step = method, float(below), float(above), float(step)
        self.fixed_potion, self.negative_ok = fixed_potion, negative_ok


SPECS = {
    "attack_speed": Spec(TREND, below=24, above=36, step=3, fixed_potion=True),
    "skill_lvl_all": Spec(RECORDS, below=12, above=24, step=12, negative_ok=True),
    "skill_cooldown_decrease": Spec(RECORDS, below=6, above=4.5, step=1.5),
    "buff_duration_increase_pct": Spec(RECORDS, below=20, above=30, step=10),
    "mp_pct_equips": Spec(RECORDS, below=30, above=30, step=15),
    "companion_summon_time_increase_pct": Spec(RECORDS, below=12, above=40, step=4),
}
MP_KEYS = ("mp_pct_equips",)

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


def _line(ls, ys, keep):
    """Least-squares line y = a + b l through the points ``keep``."""
    n = len(keep)
    ml, my = sum(ls[i] for i in keep) / n, sum(ys[i] for i in keep) / n
    sxx = sum((ls[i] - ml) ** 2 for i in keep)
    b = sum((ls[i] - ml) * (ys[i] - my) for i in keep) / sxx if sxx > 0 else 0.0
    return my - b * ml, b


def _trend_exponent(ls, ratios):
    """The exponent k >= 0 of ``ratio = exp(k l)`` (l = ln((100 + x) / (100 + typed)) of the knots): a least-squares line through ``ln ratio``, fitted to the knots that are NOT failures.  A failed plan is
    an isolated DOWNWARD outlier (a held cast one frame outside a stun window: -25 - 40 % of the boss branch), so a knot is flagged when it is more than ``TREND_FAIL`` below the best of its
    +-``LOCAL_MAX_HALF`` neighbours, and the fit is repeated while knots more than ``TREND_FAIL`` below the fitted line are dropped (checked on synthetic series with 0 - 40 % failures: no
    bias without failures, within +- 5 % with them; the plain least-squares line is off by +25 % at 40 % failures and its spread is twice as large)."""
    n = len(ls)
    logs = [math.log(v) if v > 0 else 0.0 for v in ratios]
    half = LOCAL_MAX_HALF
    keep = [i for i in range(n) if ratios[i] >= max(ratios[max(0, i - half):i + half + 1]) - TREND_FAIL]
    for _ in range(TREND_PASSES):
        a, b = _line(ls, logs, keep)
        new = [i for i in range(n) if ratios[i] >= math.exp(a + max(b, 0.0) * ls[i]) - TREND_FAIL]
        if len(new) < 4 or new == keep:
            break
        keep = new
    if len(keep) < 4:
        keep = list(range(n))
    return max(0.0, _line(ls, logs, keep)[1])


class StatSmoother:
    """The smoothed curve of one stat of one character.  ``run(x)`` = the raw model run (``(total, boss, normal)``) with the stat at the total ``x`` and nothing else changed, ``anchor()`` =
    the run at the typed totals, ``w`` = the normal branch's time weight, ``store`` = the knot memo.  ``ratios(x)`` = ``(S_boss(x) / S_boss(typed), S_normal(x) / S_normal(typed))``;
    ``growth(x0, x1)`` = the blended relative growth from ``x0`` to ``x1`` (bug 9); ``triple(x)`` = the anchor's (total, boss, normal) scaled to the total ``x``."""

    def __init__(self, key, spec, typed, w, run, anchor, store, floor=0.0):
        self.key, self.spec, self.typed, self.w = key, spec, float(typed), float(w)
        self.floor = float(floor)                           # the lowest total the stat can take (0; Max MP %: minus the potential lines' MP %, which are part of Total MP but not of the typed value)
        self._run, self._anchor, self._store = run, anchor, store
        self.xs = self._grid()
        self._fit_cache = {}
        self.knot_runs = 0                                  # model runs THIS smoother made (the memo may have had the rest)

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
    def _trend_k(self):
        hit = self._fit_cache.get("k")
        if hit is None:
            series = self._series(len(self.xs) - 1)
            ls = [math.log((100.0 + x) / (100.0 + self.typed)) for x in self.xs]
            hit = self._fit_cache["k"] = tuple(_trend_exponent(ls, [v[br] for v in series]) for br in (0, 1))
        return hit

    def _records(self, upto):
        """(running maxima of the boss / normal ratios over the knots ``0..upto``) - or the raw ratios when the trend is negative and the stat allows it."""
        series = self._series(upto)
        if self.spec.negative_ok and self._negative_trend():
            return series
        env, best = [], [0.0, 0.0]
        for v in series:
            best = [max(best[0], v[0]), max(best[1], v[1])]
            env.append(tuple(best))
        return env

    def _negative_trend(self):
        hit = self._fit_cache.get("neg")
        if hit is None:
            series = self._series(len(self.xs) - 1)
            n = len(self.xs)
            mx = sum(self.xs) / n
            sxx = sum((x - mx) ** 2 for x in self.xs)
            slopes = []
            for br in (0, 1):
                my = sum(v[br] for v in series) / n
                slopes.append(sum((x - mx) * (v[br] - my) for x, v in zip(self.xs, series)) / sxx if sxx > 0 else 0.0)
            w = self.w
            hit = self._fit_cache["neg"] = ((1 - w) * slopes[0] + w * slopes[1]) < 0
        return hit

    def ratios(self, x):
        """``(boss ratio, normal ratio)`` of the smoothed response at the total ``x`` over the typed total's."""
        x = float(x)
        if self.spec.method == TREND:
            if abs(x - self.typed) < 1e-9:
                return 1.0, 1.0
            f = math.log((100.0 + max(x, 0.0)) / (100.0 + max(self.typed, 0.0)))
            kb, kn = self._trend_k()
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

    def growth(self, x0, x1):
        """The blended relative growth of the smoothed response from the total ``x0`` to ``x1``."""
        (b0, n0), (b1, n1) = self.ratios(x0), self.ratios(x1)
        return (1 - self.w) * _ratio(b1, b0) + self.w * _ratio(n1, n0)

    def triple(self, x):
        """The typed run's ``(total, boss, normal)`` scaled to the total ``x``: boss and normal by their ratios, the total in proportion to their time-weighted blend."""
        t, b, n = self._anchor()
        rb, rn = self.ratios(x)
        nb, nn = b * rb, n * rn
        w = self.w
        old, new = (1 - w) * b + w * n, (1 - w) * nb + w * nn
        return (t * (new / old) if old else t, nb, nn)
