"""Shared-skill rows can have separate event clocks after the animation fires."""
from ..data.timeline_rules import BOSS_FOLLOWUP_MS

# Skill 54040 creates projectile 54041. Its sole fire of 54042 is at +1900 ms.
# The moving burn uses projectile 54040 instead and depends on target contact.
DELAY_MS = {("FLAME_HAZE_BURST", 54040): 1900}


def impact_time(key, skill, event):
    return event + DELAY_MS.get((key, skill), 0)

# Fixed GetDamageR queue delays. Operations with SyncQueueDelayBySkillSpeed
# need a separate clock. Only the second hit of each split pair is queued.
DELAY_MS.update({
    **{("MAGIC_CRASH", skill): 900 for skill in (14040, 24040, 34040)},
    ("DIVINE_MARK_DETONATION", 24020): 700,
    ("GUNGNIRS_DESCENT", 34020): 600,
    ("BLIZZARD", 44030): 1000,
    ("BLIZZARD_FINAL_ATTACK", 44031): 800,
    ("METEOR_SHOWER_BURST", 54030): 1000,
    ("METEOR_PROC", 54031): 1000,
    ("NAUTILUS_FINAL_ATTACK", 114031): 500,
    ("NAUTILUS_FINAL_ATTACK", 124031): 500,
    ("NAUTILUS_STRIKE", 114030): 2000,
    ("NAUTILUS_STRIKE", 124030): 2000,
    ("PINPOINT_PIERCE_ARROW2", 143020): 600,
})


# Reserved operations use elapsed battle ticks independently of the queue.
DELAY_MS[("BRAIN_SCRAMBLER", 124020)] = 500

# Single-target queues retain the selected enemy. Ground and self-centered
# areas may find a new target when they fire.
TARGET_BOUND = {34020, 124020, 143020, 44031, 54031, 114031, 124031}


def landed_time(key, skill, event, split, end):
    at = impact_time(key, skill, event)
    if at >= end or (skill in TARGET_BOUND and event < split <= at):
        return None
    return at


def boss_followup(skill, event, split, end):
    """Time of the second operation of a skill in ``BOSS_FOLLOWUP_MS`` (Octopunch): it requires a boss already hit by operation 1; None otherwise."""
    delay = BOSS_FOLLOWUP_MS.get(skill)
    return event + delay if delay and split <= event and event + delay < end else None
