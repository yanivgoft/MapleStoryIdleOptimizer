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
    ("SHADOW_SPARK_EXPLOSION", 132020): 400,
    ("BOLT_SURPLUS", 84050): 100,
    ("ANGEL_RAY_BOSS_PROC", 64020): 200,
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


# GetDamageR.DistanceDelayMs per metre. Night Walker 132010–134010
# dispatch through stationary, zero-tick children 132011–134011.
PER_METRE = {
    13020: 80, 41010: 50, 44010: 100, 51010: 50, 61010: 50, 63051: 150, 63052: 150, 64020: 100,
    71010: 100, 72020: 100, 74020: 60, 74021: 60, 81010: 100, 82010: 70,
    82020: 100, 83010: 60, 84010: 50, 84020: 50, 84021: 50, 92010: 50,
    93020: 130, 94020: 130, 121010: 80, 122020: 80, 122040: 80, 124040: 60,
    132010: 50, 132020: 60, 133010: 45, 134010: 40, 142010: 80, 142020: 70, 142051: 150, 142052: 150,
    143020: 70, 144020: 60, 144041: 90, 151010: 70, 152010: 70, 153010: 70, 154010: 70,
}


def landed_time(key, skill, event, split, end, motion=None):
    at = impact_time(key, skill, event)
    reserved = motion is not None and skill in PER_METRE and key != "SHADOW_SPARK_EXPLOSION"
    if skill == 162030 and motion is not None:
        at = cosmic_contact(motion, event)
    if reserved:
        at += int(motion.distance(event) * PER_METRE[skill] / 1000)
    if at >= end or ((reserved or skill in TARGET_BOUND) and event < split <= at):
        return None
    return at


def boss_followup(skill, event, split, end):
    """Time of the second operation of a skill in ``BOSS_FOLLOWUP_MS`` (Octopunch): it requires a boss already hit by operation 1; None otherwise."""
    delay = BOSS_FOLLOWUP_MS.get(skill)
    return event + delay if delay and split <= event and event + delay < end else None


def haze_contact(motion, event, end):
    """54040 advances 150 mm before each 100 ms check, with 1400 mm forward reach."""
    if motion is None:
        return event
    for tick in range(1, 20):
        at = event + tick * 100
        if at >= end:
            break
        if -1200 <= min(3000, motion.distance(at)) - 150 * tick <= 1400:
            return at
    return None


def cosmic_contact(motion, event, reach=4500):
    """First millisecond a 12 mm/ms homing projectile can reach its target."""
    # 162030 follows SkillTarget. A later spawn cannot steal a live target.
    # Search each continuous segment separately because the boss gap can jump.
    split = getattr(motion, "split", 0)
    lo, hi = event, event + (reach + 11) // 12
    distance = motion.distance
    if event < split:
        if getattr(motion, "waves", ()):
            wave = motion.selected_wave(event)
            distance = lambda at: motion.wave_distance(wave, at)
        if split <= hi:
            if 12 * (split - 1 - event) >= min(reach, distance(split - 1)):
                hi = split - 1
            else:
                # RetargetOnDead, retaining travel along the same axis.
                lo, distance = split, motion.distance
    while lo < hi:
        mid = (lo + hi) // 2
        if 12 * (mid - event) >= min(reach, distance(mid)):
            hi = mid
        else:
            lo = mid + 1
    return lo
