"""Meso generation and conditional Bloody Pocket on 103031."""
from ..data.timeline_rules import SOURCES
from ..data import shadower as data


class Pocket:
    @staticmethod
    def options(level, inputs):
        return {103030}

    def __init__(self, level, cdr, split, targets):
        self.p = .75 if level >= 75 else .5
        self.split, self.targets = split, min(6, targets or 6)
        self.draws = self.ready = 0
        self.spends = []

    def allows(self, row, at):
        return self.draws * self.p >= 1

    def observe(self, cast):
        if cast.skill == 103030:
            if cast.events:
                self.spends.append((cast.events[0], self.draws))
            self.draws = 0
        elif cast.basic or cast.skill in SOURCES:
            for at in cast.events:
                if at >= self.ready:
                    n = self.targets if at < self.split else 1
                    # At most one success per 100 ms, including packs.
                    self.draws += (1 - (1 - self.p)**n) / self.p
                    self.ready = at + 100


def samples(clock, rates, cap, mult):
    from . import state_for
    state = state_for(clock.actions)
    if not state:
        return {}
    for cast in clock.casts:
        state.observe(cast)
    rows = {}
    for key, (rate, targets) in rates.items():
        blood = key == "BLOOD_MONEY"
        p = state.p * data.BLOOD_MONEY_CHANCE if blood else state.p
        limit = data.BLOOD_MONEY_STACK_MAX if blood else data.MESO_STACK_MAX
        boss, normal = [], []
        for at, draws in state.spends:
            # Fractional effective draws approximate multi-target cooldown contention.
            boss.append((at, 1 - (1 - p)**draws))
            count = min(limit, draws * p) * (mult if blood else 1)
            normal.append((at, min(cap, count) / min(cap, targets) if cap and targets else 0.))
        rows[key] = (rate, rate), (boss, normal)
    return rows
