"""Blaze Wizard first-event offsets in seconds, matching the planner's millisecond clock."""
from functools import lru_cache

from .damage import actions_per_second


@lru_cache(maxsize=512)
def maelstrom_events(level, duration, speed):
    # companionCasts.json priority, animation length, cooldown. Orbital Flame fills gaps.
    skills = [(815420, 800, 9000), (815430, 800, 16000)]
    if level >= 4:
        skills.append((815440, 1400, 12000))
    skills.append((815410, 1000, 0))
    scale = 1 + max(0, min(150, speed)) / 100
    ready = {}
    time = 300
    hits = []
    while time < duration * 1000:
        skill, length, cd = next(row for row in skills if ready.get(row[0], 0) <= time)
        if skill == 815430:
            hits.append((time + int(400 / scale + .5)) / 1000)
        ready[skill] = time + cd
        time += int(length / scale + .5)
    return tuple(hits)


def snapshot(base, bonus, duration, cooldown):
    """Assume opening Nimble Feet and snapshot its full value at summon."""
    def events(level, window, summon):
        active = cooldown > 0 and summon % cooldown < duration
        speed = (actions_per_second(base, bonus if active else 0) - 1) * 100
        return maelstrom_events(level, window, speed)
    return events
