"""Event projection for Dawn Warrior, independent of DPS pricing."""
from .impact import retained
from ..data import dawn_warrior as data
from .timeline import queued_time, ms


def project(clock, level, split, end):
    """Return Cycle intervals and Luna impact times in battle milliseconds.

    Model OnActiveSkill at basic cast start. The child selects its target
    after its queue. A projectile cannot transfer to a newly spawned boss.
    """
    if level < data.LUNA_TRAVEL[0][0]:
        return (), ()
    _, _, travel = max(row for row in data.LUNA_TRAVEL if row[0] <= level)
    spec = data.EQUINOX_CYCLE
    unlock, multiplier = spec["duration_mastery"]
    duration = ms(1000 * spec["duration"] * (multiplier if level >= unlock else 1) * (1 + clock.bdi / 100))

    def queued(at, delay):
        return queued_time(delay, at, lambda t: clock.snapshot(t)[0], clock.speed_changes,
                           tick_clock=getattr(clock, "tick_clock", False))

    windows = []
    for cast in clock.casts:
        if cast.skill == data.CYCLE_CAST and cast.events:
            start = queued(cast.events[0], data.CYCLE_QUEUE_MS)
            if start < end:
                windows.append((start, min(end, start + duration)))
    hits = []
    for cast in clock.casts:
        if not cast.basic or not any(a <= cast.start < b for a, b in windows):
            continue
        release = queued(cast.start, data.LUNA_QUEUE_MS)
        if release >= end:
            continue
        distance = clock.motion.distance(release) if clock.motion else 0
        hit = release + int(distance * travel / 1000)
        if hit < end and not release < split <= hit and retained(clock.motion, release, hit):
            hits.append(hit)
    return tuple(windows), tuple(sorted(hits))
