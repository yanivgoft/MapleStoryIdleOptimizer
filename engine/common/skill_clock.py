"""Animation progress for ordinary reservations and linked follow-ups."""

STEP = 100


def boundary(at, origin=0):
    return origin + (at - origin + STEP - 1) // STEP * STEP


def active_delay(delay, tick_clock):
    """Unscaled delay submitted before this controller's update in the same tick."""
    return max(0, boundary(delay) - STEP) if tick_clock else delay


class SkillClock:
    """One instance per creature and replay. Keys are resolved animation IDs."""

    def __init__(self):
        self.credit = {}

    def animate(self, skill, start, duration, offsets, speed, *, linked=False, preview=False):
        """Return next reservation time and threshold crossings in battle ms."""
        elapsed = self.credit.get(skill, 0.)
        events = [start if offset <= 0 else None for offset in offsets]
        at = start + (STEP if linked else 0)
        while True:
            elapsed += STEP * (1 + speed(at) / 100)
            for i, offset in enumerate(offsets):
                if events[i] is None and elapsed >= offset:
                    events[i] = at
            at += STEP
            if elapsed >= duration:
                break
        if not preview:
            self.credit[skill] = min(duration, elapsed - duration)
        return at, tuple(t for t in events if t is not None)
