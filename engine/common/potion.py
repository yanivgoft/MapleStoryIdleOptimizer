"""The first MP-potion moment, chosen by the model's own Total DPS (2026-12-17).

The potion restores the pool to full (12 s cooldown) and the player decides WHEN to drink: in the rotation this is a threshold (MP %, 10 % steps from the class floor to 100 %:
"drink as soon as the pool is at or below it").  The old rule picked the threshold funding the most MP worth of casts - a proxy that ignores which casts land where (Element
Amplification's Final Damage, MP Eater procs, buffs up at the right time), so a tiny cost change flipped the choice and Total DPS jumped about 1 % either way (FP Mage Chapter Boss:
skill level 161 .. 181 read 19.06 / 19.03 / 19.09 / 19.28 / 19.22 / 18.95 / 19.18 e9).  Like the placement search (``placement.choose_hold``) the choice is now made with the full model:
every DISTINCT candidate rotation is built and the best Total DPS wins, a tie keeps the LOWEST threshold (drink as late as possible).

* Candidates that give the identical rotation for the damage (same casts and the same moments at / above the MP thresholds the model reads: always the case when the pool never runs low) are built once; unlimited MP and content without a
  timeline have nothing to choose.  The candidates are enumerated from a light build that stops right after the ``Timeline`` exists (``TimelineOnly``), not a full model.
* Fixed-length content: the candidate rotations are the timeline's own (``Timeline.potion_variants``).  Chapter Hunt: the steady-state simulation's funded / amplified shares
  (``timeline.steady_potion_variants``).
* The result is the hidden engine input ``timeline_potion`` (int MP %), carried through ``sensitivity._Base`` so every block / probe of a table compares the same potion timing as its
  baseline; a probe that changes the rotation (Total MP, skill levels, cast speed, cooldowns: ``sensitivity.RECHOOSE_KEYS``) chooses again, but keeps the baseline's choice while its
  candidate rotations are the baseline's (``signature``: only the damage moved).
"""
import json

from .timeline import timeline_on, potion_candidates

_CACHE = {}
_CACHE_SIZE = 256
BUILDS = 0                      # full model builds made by the choice (tests: cache reuse)


class TimelineOnly(Exception):
    """Raised by ``ModelBase.read_content`` for a build asked for ``_timeline_only``: carries the ``Timeline`` (None for untimed content), nothing else of the model is built."""

    def __init__(self, timeline):
        super().__init__("timeline only")
        self.timeline = timeline


def _build(build, inputs, threshold=None, light=False):
    """The model (or, ``light``, the bare timeline) for ``inputs`` at one potion threshold; the hold is the inputs' own (``()`` when absent: the potion is chosen BEFORE the placement)."""
    global BUILDS
    extra = dict(timeline_potion=threshold, timeline_hold=inputs.get("timeline_hold", ()), _no_sweet_spot=True)
    if light:
        try:
            build(dict(inputs, _timeline_only=True, **extra))
        except TimelineOnly as stop:
            return stop.timeline
        raise RuntimeError("a _timeline_only build must stop in read_content")
    BUILDS += 1
    return build(dict(inputs, **extra))


def _variants(build, inputs):
    """``(job, {threshold: rotation key}, probe model or None)`` of the candidate rotations of ``inputs``, or None when there is nothing to choose (no timeline, no MP limit)."""
    t = _build(build, inputs, light=True)
    if t is not None:
        return (t.job, t.potion_variants(), None) if t.capacity else None
    # continuous content (Chapter Hunt): a plain model supplies the steady-state simulation's input
    probe = _build(build, inputs)
    steady = probe.steady_data()
    if steady is None:
        return None
    from .timeline import steady_potion_variants
    job = probe.DATA.__name__.split(".")[-1]
    return job, steady_potion_variants(job, dict(probe.raw_inputs, total_mp=probe.raw_inputs["total_mp"] + probe.sens.get("mp_extra", 0)), "icy_soul_rock" in probe.eq), probe


def signature(build, inputs):
    """What the candidate rotations of ``inputs`` look like to the choice (``Timeline.potion_variants`` keys per threshold), or None when there is nothing to choose.  Two inputs with
    the same signature differ only in damage: the best threshold is the same (a probe may reuse the baseline's)."""
    if not timeline_on(inputs.get("timeline_mode")) or not inputs.get("total_mp"):
        return None
    found = _variants(build, inputs)
    return None if found is None else tuple(sorted(found[1].items()))


def choose_potion(build, inputs, near=None):
    """First-potion threshold (MP %) for these inputs, or None when there is nothing to choose (no timeline, unlimited MP: the fallback rule of ``timeline.rotate_with_potion``
    then applies).  ``build(inputs)`` -> an evaluated model (``total_dps``).  Memoised per (class, inputs); a ``timeline_hold`` in the inputs is kept (the potion is chosen for that
    placement), without one the hold is ``()``.  ``near`` (a threshold, usually the baseline's choice) = the LOCAL search for bulk pricing (cube / exact-curve probes): start at the
    candidate rotation of that threshold and climb to a neighbouring one while Total DPS rises - about half the model builds of the full search, a local optimum (measured:
    the full optimum in 80 - 96 % of the probes, KNOWN_GAPS "Potion timing chosen by DPS")."""
    if not timeline_on(inputs.get("timeline_mode")) or not inputs.get("total_mp"):
        return None
    key = (getattr(build, "__module__", ""), getattr(build, "__qualname__", repr(build)), json.dumps(inputs, sort_keys=True, default=str), near)
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = _choose(build, inputs, near)
    return _CACHE[key]


def _choose(build, inputs, near=None):
    inputs = {k: v for k, v in inputs.items() if k not in ("timeline_potion", "_timeline_only")}
    found = _variants(build, inputs)
    if found is None:
        return None
    job, variants, _ = found
    groups = {}
    for threshold in potion_candidates(job):         # ascending: the first member of a group is its lowest threshold
        groups.setdefault(variants[threshold], []).append(threshold)
    order = sorted(groups.values())                  # candidate rotations, by their lowest threshold
    if len(order) == 1:
        return order[0][0]
    totals = {}

    def total(i):
        if i not in totals:
            totals[i] = _build(build, inputs, order[i][0]).total_dps
        return totals[i]
    if near is None:                                 # the full search: every distinct rotation, ties keep the lowest threshold
        best = 0
        for i in range(1, len(order)):
            if total(i) > total(best) * (1 + 1e-9):
                best = i
        return order[best][0]
    cur = max((i for i, g in enumerate(order) if g[0] <= near), default=0)       # the rotation `near` drinks as
    improved = True
    while improved:
        improved = False
        for i in (cur - 1, cur + 1):
            if 0 <= i < len(order) and total(i) > total(cur) * (1 + 1e-9):
                cur, improved = i, True
                break
    return order[cur][0]
