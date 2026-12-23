"""Flat-lane walking estimate for an offline Breakthrough boss."""
from dataclasses import dataclass
from math import ceil

SPAWN_MS = 19000
AI_MS = 100
STEP_MS = 25


@dataclass(frozen=True)
class RushClock:
    speed: int
    stops: tuple = ()
    tick: int = STEP_MS
    first_ai: int = SPAWN_MS

    @property
    def start(self):
        # First RushModeAiImpl update blocks movement until the next AI pass.
        return self.first_ai + AI_MS

    def steps(self, at):
        # Count completed transforms before the wall check. A stun between
        # transforms blocks the first transform at/after its application.
        return max(0, ceil((at - self.start) / self.tick))

    def distance(self, at):
        count = self.steps(at)
        for left, right, chance in self.stops:
            if left >= at:
                break
            count -= (self.steps(min(at, right)) - self.steps(left)) * chance
        return count * (self.speed * self.tick // 1000)

    def exit_ms(self, length, probe=0):
        # Check at the AI cadence, before that frame's transform. Search only
        # until the first crossing, so later stuns cannot resurrect the boss.
        stride = self.speed * self.tick // 1000
        if stride <= 0:
            return None
        low = 0
        high = ceil((ceil(length / stride) * self.tick +
                     sum(b-a for a, b, _ in self.stops) + len(self.stops)*self.tick) / AI_MS)
        while low < high:
            mid = (low + high) // 2
            if self.distance(self.start + mid * AI_MS) + probe >= length:
                high = mid
            else:
                low = mid + 1
        return self.start + low * AI_MS
