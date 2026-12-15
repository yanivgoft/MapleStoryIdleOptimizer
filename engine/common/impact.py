"""Shared-skill rows can have separate event clocks after the animation fires."""

# Skill 54040 creates projectile 54041. Its sole fire of 54042 is at +1900 ms.
# The moving burn uses projectile 54040 instead and depends on target contact.
DELAY_MS = {("FLAME_HAZE_BURST", 54040): 1900}


def impact_time(key, skill, event):
    return event + DELAY_MS.get((key, skill), 0)
