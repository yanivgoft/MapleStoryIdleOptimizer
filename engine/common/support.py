"""Timed companion effects on the leader. Times are battle milliseconds."""

from threading import local

from ..data.companion_rules import FIXED_HASTE, HEALER, STACKING_HASTE, STACK_SKILL, changes_rotation
from .memokey import inputs_json

_local = local()


def support_plan(build, inputs, choice, level):
    """Cache only immutable results on this worker. Never retain models or skip diagnostic writes."""
    from .timeline import ally_rotation
    data = dict(inputs, _support_probe=True, _no_sweet_spot=True, timeline_hold=inputs.get("timeline_hold", ()))
    trace = any(k.endswith("_trace") for k in data)
    cache = vars(_local).setdefault("plans", {})
    key = (build, inputs_json(data)) if not trace else None
    if key in cache:
        return dict(cache[key])
    probe = build(data)
    cr = probe.companion_result if probe.content.timeline else None
    if not cr:
        return {}
    start, stop = round(cr["s"] * 1000), round((cr["s"] + cr["W"]) * 1000)
    if choice == HEALER:
        plan = dict(_bishop=(start, stop, level))
    else:
        if choice == STACKING_HASTE:
            speed = probe.content.timeline.snapshot(start)[0]
            casts = ally_rotation(choice, level, round(speed, 6), stop - start,
                                  tick_clock=getattr(probe.content.timeline, "tick_clock", False))
            buff = night_walker_haste(casts, start, stop)
        else:
            buff = haste(choice, start, stop)
        plan = dict(_support_start=start, _support_haste=buff)
    if not trace:
        if len(cache) >= 96:
            cache.pop(next(iter(cache)))
        cache[key] = tuple(plan.items())
    return plan


def haste(name, start, stop):
    skill, bonus, duration = FIXED_HASTE[name]
    begin = start + 100
    end = min(stop, begin + duration) if duration else stop
    return skill, ((begin, end, bonus),) if begin < end else ()

def night_walker_haste(casts, start, stop):
    """813470 grants 5% per active cast, capped at five stacks.
    Override refreshes the shared two-second state. Multiple lines and
    delayed projectile operations are not new casts.
    """
    spans = []
    expiry = stacks = 0
    for cast in casts:
        at = start + cast.start
        if at >= stop:
            break
        if cast.basic:
            continue
        if at < expiry:
            spans[-1] = (spans[-1][0], at, stacks * 5)
        else:
            stacks = 0
        stacks = min(5, stacks + 1)
        # OnActiveSkill 813470 refreshes the recipient state. Departure
        # prevents new triggers but does not clear an existing timer.
        expiry = at + 2000
        spans.append((at, expiry, stacks * 5))
    return STACK_SKILL, tuple(spans)
