"""Timed companion effects on the leader. Times are battle milliseconds."""

# Skill, attack speed %, duration (None follows despawn). Only the Friend
# operation has DelayMs=100. The ally's own speed is handled by ally_rotation.
FIXED_HASTE = {
    "Bow Master": (807400, 20, 20000),
    "Shadower": (810460, 15, None),
    "Buccaneer": (811400, 15, 15000),
    "Corsair": (812450, 10, None),
}


def changes_rotation(name, level):
    return level >= 1 and (name == "Bishop" or name in FIXED_HASTE or (name == "Night Walker" and level >= 2))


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
    return 813470, tuple(spans)
