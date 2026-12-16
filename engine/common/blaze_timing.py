"""Average-mode bridge to the shared companion rotation for FP Mage Breakthrough."""
from .damage import actions_per_second
from ..data.timeline_rules import MAELSTROM


def maelstrom_events(level, duration, speed):
    from .timeline import ally_rotation
    casts = ally_rotation(MAELSTROM["companion"], level, round(speed, 6), round(duration * 1000))
    return tuple(c.events[0] / 1000 for c in casts if c.skill == MAELSTROM["skill"] and c.events)


def snapshot(base, bonus, duration, cooldown):
    """Assume opening Nimble Feet and snapshot its full value at summon."""
    def events(level, window, summon):
        active = cooldown > 0 and summon % cooldown < duration
        speed = (actions_per_second(base, bonus if active else 0) - 1) * 100
        return maelstrom_events(level, window, speed)
    return events
