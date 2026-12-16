"""Phase-aware placement of long-cooldown skills (Breakthrough / Hero Dungeon; owner, 2026-12-16).

A fight has a normal-monster phase and then the boss.  A skill that can only be cast once or twice per fight is used right away by the timeline (the pack phase), but it may be
worth more on the boss - or the other way round.  The player chooses, so the model does too: every long-cooldown attack skill is tried HELD until the boss arrives (its first
cast waits for ``boss_appear``) and the holds that raise Total DPS are kept (greedy, best single gain first).  The result is the tuple of held skill ids, handed down as the
internal input ``timeline_hold`` (``engine.common.timeline.Timeline`` starts those skills' cooldowns at the boss arrival); Sensitivity blocks and cube pricing reuse it, so
every row compares the same placement.
"""
from .timeline import timeline_on

LONG_COOLDOWN_MS = 15000       # shorter cooldowns recur in both phases anyway
MAX_CANDIDATES = 8


_CACHE = {}
_CACHE_SIZE = 256


def choose_hold(build, inputs):
    """Held skill ids for these inputs.  ``build(inputs)`` -> an evaluated model (with ``total_dps`` and ``content.timeline``).  Memoised per (class, inputs)."""
    if not timeline_on(inputs.get("timeline_mode")):
        return ()
    import json
    key = (getattr(build, "__module__", ""), getattr(build, "__qualname__", repr(build)), json.dumps(inputs, sort_keys=True, default=str))
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = _choose(build, inputs)
    return _CACHE[key]


def _choose(build, inputs):
    base = build(dict(inputs, timeline_hold=()))
    t = base.content.timeline
    if t is None or base.content.boss_appear <= 0:
        return ()
    boss = round(1000 * base.content.boss_appear)
    first = {}
    for c in t.casts:
        first.setdefault(c.skill, c.start)
    # only a skill whose first cast falls before the boss arrives can be moved by a hold
    candidates = [a["id"] for a in t.actions if a["attack"] and not a["basic"] and a["cd"] >= LONG_COOLDOWN_MS and first.get(a["id"], boss) < boss][:MAX_CANDIDATES]
    if not candidates:
        return ()
    gains = []
    for skill in candidates:
        total = build(dict(inputs, timeline_hold=(skill,))).total_dps
        if total > base.total_dps * (1 + 1e-9):
            gains.append((total, skill))
    held, best = [], base.total_dps
    for _, skill in sorted(gains, reverse=True):
        total = build(dict(inputs, timeline_hold=tuple(held + [skill]))).total_dps
        if total > best * (1 + 1e-9):
            held.append(skill)
            best = total
    return tuple(held)
