"""Breakthrough Chalice. Only the first activation is reset for."""
from bisect import bisect_left, bisect_right

from ..data.artifacts import CHALICE_PROC_CHANCE


class Clock:
    def __init__(self, bdi):
        self.duration = round(30000 * (1 + bdi / 100))
        self.kills = []

    def chance(self, at):
        # A kill cannot boost its own hit or a summon already on that frame.
        kills = self.kills
        if len(kills) < 5 or at <= kills[4]:
            return 0.
        if at < kills[4] + self.duration:
            return 1.
        # Later kills refresh even when the guaranteed window is still up.
        first = bisect_right(kills, at - self.duration, 5)
        n = bisect_left(kills, at, first) - first
        return 1 - (1 - CHALICE_PROC_CHANCE) ** n

    def mean(self, start, end):
        if start >= end or len(self.kills) < 5:
            return 0.
        points = {start, end}
        for k in self.kills[4:]:
            for t in (k, k + self.duration):
                if start < t < end:
                    points.add(t)
        times = sorted(points)
        return sum((b-a) * self.chance((a+b)/2) for a, b in zip(times, times[1:])) / (end-start)


def ratio(effects, boss, probability, companion=False):
    """Replace the branch average (or old full summon credit) exactly once."""
    avg = effects.rows["chalice_boss" if boss else "chalice_normal"]
    bucket = effects.agg_fd_boss_only if boss else effects.agg_fd_normal_only
    other = 100 + bucket - avg
    return (other + effects.chalice_full * probability) / (other + (effects.chalice_full if companion else avg))
