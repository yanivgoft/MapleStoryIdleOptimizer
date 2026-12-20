"""Per-run spread of the CHANCE artifacts: how much better (or worse) a run with different luck does than the model's mean (owner request 2026-12-20).

The Artifacts table scores every artifact at its MEAN effect.  Two artifacts are a dice roll per qualifying attack, and one run of them varies a lot (a Chapter Boss run with
108 qualifying attacks: Silver Pendant's mean stack count has a relative standard deviation of about 23 %, a p5-p95 band of 0.69 - 1.52 stacks per attack), so a single run of Silver
Pendant can beat a deterministic artifact that the mean ranks above it.  This module simulates the dice on the model's OWN event timeline and reports, per artifact, the effect of the
run at the 75th and the 90th percentile as a MULTIPLE of the mean effect.  ``engine/sensitivity.py`` (``artifact_row``) maps that multiple to a Total DPS gain exactly, by re-running
the model with the artifact's effect scaled by it (the hidden input ``artifact_effect_scale``, ``engine/artifacts.effect_scales``), so Hexagon / buckets / blending stay identical.

Processes (the model's own constants and semantics, ``engine/common/peach.py`` / ``engine/PEACH.md``):

Content: boss fights (Chapter Boss, World Boss, the weapon / enhancement dungeons, PvP duel) and the boss phase of Breakthrough / Hero Dungeon; not Chapter Hunt (both artifacts are 0 there) and not
pure normal-monster content (rolls are per enemy hit, a pack averages its stacks out).

* **Silver Pendant**: every qualifying attack (``peach.opportunities``: basic attacks and the direct skills) rolls 15 % to add a 5 s debuff stack; the stacks at an impact are the
  successes among the attacks strictly inside the preceding 5 s, capped at 5 (``peach.silver_stacks`` is the exact mean of that count).  Effect of a run = the stack count weighted by
  the model's own damage at every impact of the boss phase.
* **Peach Tree Herb Pouch**: the same attacks roll 20 % to apply / refresh a 5 s Weakness; the debuff is up at an impact when at least one success lies in the preceding 5 s
  (``Peach.regular`` is the exact mean, ``1 - 0.8^n``).  The once-per-wave dispel / World Boss Defence-Up retry is NOT randomised: the headline scores that best case by design (owner).

Weights: ``impacts`` = each impact of the timed rotation carries the damage the model books for it (``model.impact_samples``: the row's DPS spread over its samples by their
``impact_weight``; the weakness bucket itself is not divided out - a first-order weighting, the final number comes from the full model re-run); ``attacks`` = the Average mode
(no timeline) and any model without impact data: every qualifying attack counts equally, attacks at the steady-state action rate over the fight length.

Chalice, Old Music Box and everything else: see KNOWN_GAPS "Chance artifacts: p75 / p90 (2026-12-20)" - the Chalice window of a fixed fight is the owner's 'fish for the outcome' best
case (a deterministic rule), Chapter Hunt is continuous (a 'run' has no length), Old Music Box's debuff schedule is missing data (MISSING_DATA row 15).

Cost: one pass of ``RUNS`` Monte Carlo runs over ~100 qualifying attacks is ~50-100 ms; the result is memoised on the attack times, the impact weights, the process and the seed.
"""
import random
from bisect import bisect_left, bisect_right
from functools import lru_cache
from math import comb, sqrt

RUNS = 1500                       # Monte Carlo runs per artifact (the quantiles' own noise: ~1 % of the spread at p90)
SEED = 20261220                   # fixed: the same inputs give the same numbers
QUANTILES = (0.75, 0.90)          # "better luck than 75 % / 90 % of the runs"
WINDOW_MS = 5000                  # one success covers the impacts strictly inside (attack, attack + 5 s)
# artifact id -> (chance per qualifying attack, stack cap): the constants of engine/common/peach.py (``silver_stacks``: .15 / 5, ``Peach.regular``: 1 - .8^n; a test pins them)
CHANCE = {"silver_pendant": (0.15, 5), "peach_tree": (0.20, 1)}


def has_spread(art):
    """Does the model score this artifact at the mean of a dice roll (so that a run can differ from it)?"""
    return art in CHANCE


@lru_cache(maxsize=1024)
def capped_mean(n, chance, cap):
    """E[min(cap, Binomial(n, chance))]: the mean stack count after ``n`` qualifying attacks in the window (``peach.silver_stacks`` for Silver, ``1 - (1-c)^n`` for ``cap`` 1)."""
    if n <= 0:
        return 0.0
    return sum(1.0 - sum(comb(n, j) * chance ** j * (1 - chance) ** (n - j) for j in range(k)) for k in range(1, min(cap, n) + 1))


def quantile(sorted_values, p):
    """Linear-interpolated quantile of an ascending list."""
    if not sorted_values:
        raise ValueError("no runs")
    x = p * (len(sorted_values) - 1)
    lo = int(x)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (x - lo)


def impact_weights(model, split):
    """``(times, masses)``: the impacts of the boss phase (``at >= split`` ms, ascending, equal times merged) and the DPS the model books for each (None when the model has no impact data)."""
    samples = getattr(model, "impact_samples", None)
    if not samples:
        return None
    merged = {}
    for rows_samples, (boss_dps, _normal_dps) in samples.values():
        weights = [(at, w) for at, w in rows_samples if at >= split]
        total = sum(w for _, w in weights)
        if total <= 0 or boss_dps <= 0:
            continue
        for at, w in weights:
            merged[at] = merged.get(at, 0.0) + boss_dps * w / total
    if not merged:
        return None
    times = sorted(merged)
    return tuple(times), tuple(merged[t] for t in times)


def steady_attacks(model):
    """Average mode: ``(hits, times, masses)`` of qualifying attacks at the steady-state action rate over the fight length (None without either)."""
    duration = getattr(model, "fight_duration", 0) or 0
    aps = getattr(getattr(model, "art_ctx", None), "aps", 0) or 0
    if duration <= 0 or aps <= 0:
        return None
    hits = tuple(round(1000 * k / aps) for k in range(1, int(duration * aps) + 1))
    return hits, hits, tuple(1.0 for _ in hits)


@lru_cache(maxsize=64)
def simulate(chance, cap, hits, times, masses, runs=RUNS, seed=SEED):
    """Monte Carlo of the dice on the attack times ``hits`` (ms, ascending): ``(expected effect, ascending list of the runs' effects)``.

    The effect of a run is ``sum over impacts of mass x min(cap, successes strictly inside the preceding 5 s)``; ``expected effect`` is its exact mean (the model's own
    ``capped_mean`` of the attacks before each impact), so ``run / expected`` is the effect multiplier of that run relative to the model's mean."""
    cum = [0.0]
    for m in masses:
        cum.append(cum[-1] + m)
    ranges = [(bisect_right(times, h), bisect_left(times, h + WINDOW_MS)) for h in hits]     # impacts covered by a success of attack h
    expected = sum(m * capped_mean(bisect_left(hits, t) - bisect_right(hits, t - WINDOW_MS), chance, cap) for t, m in zip(times, masses))
    rand = random.Random(seed).random
    effects = []
    for _ in range(runs):
        events = []
        for lo, hi in ranges:
            if rand() < chance and lo < hi:
                events.append((lo, 1))
                events.append((hi, -1))
        events.sort()
        count = prev = 0
        total = 0.0
        for index, delta in events:
            if index > prev and count:
                total += min(cap, count) * (cum[index] - cum[prev])
            prev = index
            count += delta
        effects.append(total)
    effects.sort()
    return expected, effects


def calibrate(masses, levels, ratio):
    """The multiplier ``s`` with ``sum(mass x min(1, s x level)) = ratio x sum(mass x level)`` for per-impact mean levels in [0, 1] (a window cannot be up more than all the time);
    saturates at the largest reachable effect; without a binding cap it is simply ``ratio``."""
    target = ratio * sum(m * v for m, v in zip(masses, levels))
    top = max((v for v in levels if v > 0), default=0.0)
    if top <= 0 or top * ratio <= 1.0:
        return ratio                                   # no impact reaches 'always up': the cap never binds
    lo, hi = ratio, max(ratio, 1.0 / min(v for v in levels if v > 0))

    def reached(s):
        return sum(m * min(1.0, s * v) for m, v in zip(masses, levels))
    if reached(hi) <= target:
        return hi
    for _ in range(48):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if reached(mid) < target else (lo, mid)
    return (lo + hi) / 2


def spread(base, art, runs=RUNS):
    """The spread of ``art`` on the evaluated main model ``base`` (``engine.sensitivity._Base``): ``None`` when the artifact has no chance component in this content / model, else

        dict(kind, runs, weights, attacks, relative_sd, quantiles={"p5","p25","p50","p75","p90","p95"} (multiples of the mean effect),
             effect={"p75": multiple, "p90": multiple}, scale={"p75": s, "p90": s})

    ``effect`` is the multiple of the model's mean effect the percentile run reaches; ``scale`` is the value to feed ``artifact_effect_scale`` so that the re-run model reaches it
    (equal to ``effect`` unless a window clamps at 'always up': Peach Tree)."""
    if art not in CHANCE or runs <= 0:
        return None
    model = base.model
    if model.content_type == "Chapter Hunt" or model.monster_type == "normal":
        return None                                    # Chapter Hunt: both artifacts are exactly 0 there (and the content is continuous); a pack of normal monsters averages its stacks / windows over its targets
    chance, cap = CHANCE[art]
    info = getattr(model, "event_info", None)
    weights = "impacts"
    if model.content.timeline and info:
        from .common.peach import opportunities
        split, end = info["boss_ms"], info["end_ms"]
        hits = tuple(sorted(opportunities(model.content.timeline, split, end)))
        impacts = impact_weights(model, split)
        if impacts is None:
            impacts, weights = (hits, tuple(1.0 for _ in hits)), "attacks"
        times, masses = impacts
    else:
        steady = steady_attacks(model)
        if steady is None:
            return None
        hits, times, masses = steady
        weights = "attacks"
    if not hits or not times:
        return None
    expected, effects = simulate(chance, cap, hits, times, masses, runs, SEED)
    if expected <= 0:
        return None
    ratios = [e / expected for e in effects]
    mean = sum(ratios) / len(ratios)
    sd = sqrt(sum((r - mean) ** 2 for r in ratios) / len(ratios))
    effect = {f"p{round(100 * p)}": quantile(ratios, p) for p in QUANTILES}
    if cap == 1:
        levels = _window_levels(model, art, hits, times)
        scale = {k: calibrate(masses, levels, v) for k, v in effect.items()}
    else:
        scale = dict(effect)
    return dict(kind=art, runs=runs, weights=weights, attacks=len(hits), relative_sd=sd, mean_check=mean,
                quantiles={f"p{p}": quantile(ratios, p / 100) for p in (5, 25, 50, 75, 90, 95)}, effect=effect, scale=scale)


def _window_levels(model, art, hits, times):
    """The model's own mean level of a 0/1 window at each impact (Peach Tree): ``1 - 0.8^n`` on the timeline, the Poisson-refreshed uptime where the model keeps an average."""
    from .common import peach
    from . import artifacts as art_mod
    if model.content.timeline and peach.encounter(model.content) is not None:
        chance = CHANCE[art][0]
        return [1.0 - (1.0 - chance) ** (bisect_left(hits, t) - bisect_right(hits, t - WINDOW_MS)) for t in times]
    uptime = art_mod.peach_uptime(model.art_ctx.aps)
    return [uptime] * len(times)


def chalice_fixed_fight(ctx, runs=RUNS, seed=SEED):
    """DIAGNOSTIC, not wired to the artifact rows (see the module docstring): the real Chalice process in a FIXED fight against the model's own assumption.

    The model books the 30 s Final Damage window as 'always up during the last 30 s' (``artifacts.chalice_uptimes``: the owner's 'fish for the outcome' rule - a run is repeated until
    the proc happens).  The real process: normal monsters die at ``CHALICE_KILLS_PER_MINUTE`` while they are on the field (the whole fight in normal content, the normal phase of
    Breakthrough / Hero Dungeon), every kill procs with ``CHALICE_PROC_CHANCE`` and the window lasts ``30 (1 + Buff Duration)`` s from the proc (a later proc refreshes it).
    Returns ``dict(model_normal, model_boss, mean_normal, mean_boss, p_full_boss, p_any, runs)`` - TIME-weighted uptimes of the normal / boss phase, and the share of runs whose
    window covers the whole boss phase (the model's assumption) - or ``None`` where the model has no fixed-fight Chalice (boss-only content, PvP, Chapter Hunt's steady state)."""
    from . import artifacts as art_mod
    from .data import artifacts as AD
    if ctx.monster_type not in ("normal", "breakthrough") or ctx.fight_duration <= 0:
        return None
    fight = ctx.fight_duration
    split = ctx.boss_appear if ctx.monster_type == "breakthrough" else fight
    window = 30 * (1 + ctx.bdi / 100)
    gap = 60.0 / AD.CHALICE_KILLS_PER_MINUTE
    kills = [gap * k for k in range(1, int(split / gap) + 1) if gap * k <= split]
    model_normal, model_boss = art_mod.chalice_uptimes(ctx)
    rand = random.Random(seed).random
    normal_sum = boss_sum = 0.0
    full = anything = 0
    for _ in range(runs):
        procs = [t for t in kills if rand() < AD.CHALICE_PROC_CHANCE]
        covered = 0.0                                   # union of [t, t + window) clipped to the normal phase
        boss_covered = 0.0
        end = -1.0
        for t in procs:
            start = max(t, end)
            stop = t + window
            if stop > start:
                covered += max(0.0, min(stop, split) - min(start, split))
                boss_covered += max(0.0, min(stop, fight) - max(start, split))
                end = stop
        normal_sum += covered / split if split > 0 else 0.0
        if fight > split:
            boss_sum += boss_covered / (fight - split)
            full += boss_covered >= (fight - split) - 1e-9
        anything += bool(procs)
    return dict(model_normal=model_normal, model_boss=model_boss, mean_normal=normal_sum / runs, mean_boss=boss_sum / runs if fight > split else None,
                p_full_boss=full / runs if fight > split else None, p_any=anything / runs, runs=runs)
