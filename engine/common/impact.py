"""Shared-skill rows can have separate event clocks after the animation fires."""
from ..data import timeline_rules as rules

from ..data.timeline_rules import BOSS_FOLLOWUP_MS

# Skill 54040 creates projectile 54041. Its sole fire of 54042 is at +1900 ms.
# The moving burn uses projectile 54040 instead and depends on target contact.
DELAY_MS = {("FLAME_HAZE_BURST", 54040): 1900}


def impact_time(key, skill, event):
    return event + DELAY_MS.get((key, skill), rules.BASIC_IMPACT_DELAY.get(skill, 0))

# Fixed GetDamageR queue delays. Operations with SyncQueueDelayBySkillSpeed
# need a separate clock. Only the second hit of each split pair is queued.
DELAY_MS.update({
    **{("MAGIC_CRASH", skill): 900 for skill in (14040, 24040, 34040)},
    (rules.SPARK_EXPLOSION, 132020): 400,
    ("BOLT_SURPLUS", 84050): 100,
    ("ANGEL_RAY_BOSS_PROC", 64020): 200,
    ("IMPALING_RAYS_PIERCE", 164040): 5000,
    ("DIVINE_MARK_DETONATION", 24020): 700,
    ("GUNGNIRS_DESCENT", 34020): 600,
    ("GUNGNIRS_DESCENT", 34021): 600,
    ("BLIZZARD", 44030): 1000,
    ("BLIZZARD_FINAL_ATTACK", 44031): 800,
    ("METEOR_SHOWER_BURST", 54030): 1000,
    ("METEOR_PROC", 54031): 1000,
    # 124050 queue + ship tick + child 124051 tick before 124053.
    ("BROADSIDE_BURST", 124050): 3000 + 800 + 500,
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
TARGET_BOUND = {34020, 34021, 124020, 143020, 44031, 54031, 114031, 124031}


# GetDamageR.DistanceDelayMs per metre. Night Walker 132010–134010
# dispatch through stationary, zero-tick children 132011–134011.
from ..data.timeline_rules import PER_METRE


def retained(motion, release, hit):
    """A queued operation keeps its release target, even if a new one is closer."""
    if motion is None or not getattr(motion, "tracks_pack", lambda t: False)(release):
        return True
    target = motion.closest(release)
    return target is not None and motion.live(target, hit)


# Direct GetDamageR queues submitted by UpdateUsingSkill, before UpdateOperationQueue.
# Exclude projectile callbacks, target reservations and passive triggers.
DIRECT_QUEUES = frozenset({
    *(("MAGIC_CRASH", sid) for sid in (14040, 24040, 34040)),
    ("GUNGNIRS_DESCENT", 34020), ("GUNGNIRS_DESCENT", 34021), ("BLIZZARD", 44030), ("METEOR_SHOWER_BURST", 54030),
    ("NAUTILUS_STRIKE", 114030), ("NAUTILUS_STRIKE", 124030),
    ("DIVINE_MARK_DETONATION", 24020), ("PINPOINT_PIERCE_ARROW2", 143020),
})


def contact_clock(timeline):
    """Resolve once per replay so item and skill triggers use the damage clock."""
    if not getattr(timeline, "tick_clock", False):
        return landed_time
    if getattr(timeline, "target_updates_later", False):
        from functools import partial
        return partial(tick_landed_time, target_updates_later=True)
    return tick_landed_time


def tick_landed_time(key, skill, event, split, end, motion=None, *, target_updates_later=False):
    from .skill_clock import STEP
    credit = STEP if (key, skill) in DIRECT_QUEUES or skill in rules.BASIC_QUEUE_MS else 0
    if target_updates_later and skill in rules.BASIC_RESERVE_MS:
        credit = STEP
    return landed_time(key, skill, event, split, end, motion, credit)


def landed_time(key, skill, event, split, end, motion=None, credit=0):
    if key == "IMPALING_RAYS_PIERCE" and event < split:
        return None  # The original victim must carry the mark.
    at = impact_time(key, skill, event) - credit
    if key == "FLAME_HAZE_BURST" and getattr(motion, "waves", ()):
        origin = motion.player(event)
        facing = 1 if motion.target(event) >= origin else -1
        if not motion.overlaps(at, origin, 5500, 100, facing):
            return None
    reserved = motion is not None and skill in PER_METRE and key != rules.SPARK_EXPLOSION
    if skill == rules.COSMIC_PROJECTILE and motion is not None:
        at = cosmic_contact(motion, event)
    if reserved:
        at += int(motion.distance(event) * PER_METRE[skill] / 1000)
    if at is None or at >= end or ((reserved or skill in TARGET_BOUND) and
                     (event < split <= at or not retained(motion, event, at))):
        return None
    return at


def boss_followup(skill, event, split, end, target_updates_later=False):
    """Time of the second operation of a skill in ``BOSS_FOLLOWUP_MS`` (Octopunch): it requires a boss already hit by operation 1; None otherwise."""
    delay = BOSS_FOLLOWUP_MS.get(skill)
    if delay and target_updates_later:
        from .skill_clock import active_delay
        delay = active_delay(delay, True)
    return event + delay if delay and split <= event and event + delay < end else None


def haze_contact(motion, event, end):
    """54040 advances 150 mm before each 100 ms check, with 1400 mm forward reach."""
    if motion is None:
        return event
    moving = bool(getattr(motion, "waves", ()))
    if moving:
        origin = motion.player(event)
        sign = 1 if motion.target(event) >= origin else -1
    for tick in range(1, 20):
        at = event + tick * 100
        if at >= end:
            break
        if moving:
            if motion.overlaps(at, origin + sign*150*tick, 1400, 1200, sign):
                return at
            continue
        if -1200 <= min(3000, motion.distance(at)) - 150 * tick <= 1400:
            return at
    return None


def home(motion, event, reach):
    """Travel at 12 mm/ms from a fixed launch point, turning only on target loss."""
    start = event
    x = motion.player(event)
    while True:
        pack = motion.tracks_pack(start)
        target = motion.closest(start, x) if pack else None
        if pack and target is None:
            return None

        wave = motion.selected_wave(start) if not pack and start < motion.split and motion.waves else None

        def gap(at):
            if wave is not None:
                return motion.wave_position(wave, at) - x
            return (motion.position(target, at) if pack else motion.target(at)) - x

        sign = 1 if gap(start) >= 0 else -1
        lo, hi = start, start + (reach+11)//12
        # A fallback map can have a phase boundary without explicit slots.
        # Treat it as target loss even if the boss is closer on the other side.
        switch = not pack and start < motion.split <= hi
        if switch:
            hi = motion.split
        # The target's run speed is below projectile speed. Find the
        # first contact or invalidation, whichever happens earlier.
        while lo < hi:
            mid = (lo + hi)//2
            if (pack and not motion.live(target, mid)) or 12*(mid-start) >= min(reach, abs(gap(mid))):
                hi = mid
            else:
                lo = mid+1
        if not (switch and lo == motion.split) and (not pack or motion.live(target, lo)):
            return lo
        x += sign * 12 * (lo-start)
        start = lo


def cosmic_contact(motion, event, reach=4500, lifetime=3000):
    """First millisecond a 12 mm/ms homing projectile can reach its target."""
    changes_phase = event < getattr(motion, "split", 0) <= event + (reach + 11) // 12
    if (getattr(motion, "slots", ()) or getattr(motion, "moves", ())
            or (changes_phase and hasattr(motion, "tracks_pack"))):
        hit = home(motion, event, reach)
        return hit if hit is not None and hit < event + lifetime else None
    # rules.COSMIC_PROJECTILE follows SkillTarget. A later spawn cannot steal a live target.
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
    return lo if lo < event + lifetime else None
