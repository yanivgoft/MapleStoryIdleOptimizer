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
    return level >= 1 and (name == "Bishop" or name in FIXED_HASTE)


def haste(name, start, stop):
    skill, bonus, duration = FIXED_HASTE[name]
    begin = start + 100
    end = min(stop, begin + duration) if duration else stop
    return skill, ((begin, end, bonus),) if begin < end else ()
