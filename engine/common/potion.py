"""The first MP-potion moment, chosen by the model's own Total DPS (2026-12-17).

The potion restores the pool to full (12 s cooldown) and the player decides WHEN to drink the first one: in the rotation this is a threshold (MP %, 10 % steps from the
class floor to 100 %: "drink as soon as the pool is at or below it").  The old rule picked the threshold funding the most MP worth of casts - a proxy that ignores which casts
land where (Element Amplification's Final Damage, MP Eater procs, buffs up at the right time), so a tiny cost change flipped the choice and Total DPS jumped about 1 % either
way (FP Mage Chapter Boss: skill level 161 .. 181 read 19.06 / 19.03 / 19.09 / 19.28 / 19.22 / 18.95 / 19.18 e9).  Like the phase-aware holds (``placement.choose_hold``) the
choice is now made with the full model: every distinct candidate rotation is built and the best Total DPS wins, a tie keeps the LOWEST threshold (drink as late as possible).

Candidates that give the identical rotation (same casts and potion uses - always the case when the pool never runs low) are evaluated once; unlimited MP and content without a
timeline have nothing to choose.  The result is the hidden engine input ``timeline_potion`` (int MP %), carried through ``sensitivity._Base`` so every block / probe of a table
compares the same potion timing as its baseline.
"""
import json

from .timeline import timeline_on, potion_candidates

_CACHE = {}
_CACHE_SIZE = 256
BUILDS = 0                      # model builds made by the choice (tests: cache reuse)


def choose_potion(build, inputs):
    """First-potion threshold (MP %) for these inputs, or None when there is nothing to choose (no timeline, unlimited MP: the fallback rule of ``timeline.rotate_with_potion``
    then applies).  ``build(inputs)`` -> an evaluated model (``total_dps``, ``content.timeline``).  Memoised per (class, inputs); a ``timeline_hold`` in the inputs is kept
    (the potion is chosen for that placement), without one the hold is ``()``."""
    if not timeline_on(inputs.get("timeline_mode")) or not inputs.get("total_mp"):
        return None
    key = (getattr(build, "__module__", ""), getattr(build, "__qualname__", repr(build)), json.dumps(inputs, sort_keys=True, default=str))
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = _choose(build, inputs)
    return _CACHE[key]


def _evaluate(build, inputs, threshold):
    global BUILDS
    BUILDS += 1
    return build(dict(inputs, timeline_potion=threshold, timeline_hold=inputs.get("timeline_hold", ()), _no_sweet_spot=True))     # (candidates need no MP sweet spot)


def _choose(build, inputs):
    inputs = {k: v for k, v in inputs.items() if k != "timeline_potion"}
    probe = _evaluate(build, inputs, None)           # the fallback rule's rotation: supplies the timeline whose variants are compared (and one candidate's total)
    t = probe.content.timeline
    if t is not None:
        if not t.capacity:
            return None
        job, variants, fallback = t.job, t.potion_variants(), t.potion_threshold
    else:
        steady = probe.steady_data()                 # continuous content (Chapter Hunt): the steady-state simulation's funded shares
        if steady is None:
            return None
        from .timeline import steady_potion_variants
        job = probe.DATA.__name__.split(".")[-1]
        variants = steady_potion_variants(job, dict(probe.raw_inputs, total_mp=probe.raw_inputs["total_mp"] + probe.sens.get("mp_extra", 0)), "icy_soul_rock" in probe.eq)
        fallback = None                              # (the fallback rule's own threshold is not reported by the steady-state run: evaluate every group)
    groups = {}
    for threshold in potion_candidates(job):         # ascending: the first member of a group is its lowest threshold
        groups.setdefault(variants[threshold], []).append(threshold)
    if len(groups) == 1:
        return min(groups.values())[0]
    best = None
    for rotation, members in sorted(groups.items(), key=lambda item: item[1][0]):
        total = probe.total_dps if fallback in members else _evaluate(build, inputs, members[0]).total_dps
        if best is None or total > best[0] * (1 + 1e-9):
            best = (total, members[0])
    return best[1]
