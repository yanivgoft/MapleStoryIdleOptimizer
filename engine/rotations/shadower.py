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
        self.rolls = []
        self.ready = 0
        self.spends = []

    def allows(self, row, at):
        return sum(self.rolls) >= 1

    def observe(self, cast):
        if cast.skill == 103030:
            if cast.events:
                self.spends.append((cast.start, cast.events[0], self.rolls))
            self.rolls = []
        elif cast.basic or cast.skill in SOURCES:
            for at in cast.events:
                if at >= self.ready:
                    n = self.targets if at < self.split else 1
                    # At most one success per 100 ms, including packs.
                    self.rolls.append(1 - (1 - self.p)**n)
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
        limit = data.BLOOD_MONEY_STACK_MAX if blood else data.MESO_STACK_MAX
        boss, normal = [], []
        for start, event, rolls in state.spends:
            at = start + 800 if blood else event
            probs = [1.]
            for chance in rolls:
                p = chance * data.BLOOD_MONEY_CHANCE if blood else chance
                probs = [a*(1-p) + b*p for a,b in zip(probs + [0.], [0.] + probs)]
            boss.append((at, 1 - probs[0]))
            count = sum(p * min(cap, min(limit, n) * (mult if blood else 1))
                        for n,p in enumerate(probs))
            normal.append((at, count / min(cap, targets) if cap and targets else 0.))
        rows[key] = (rate, rate), (boss, normal)
    return rows


def assassinate_weights(clock, level, primary, finisher, average):
    """Normalize primary and finisher damage against the ledger's per-cast amount."""
    from . import state_for
    state = state_for(clock.actions)
    weights = {}
    no_blood = 1.
    for cast in clock.casts:
        if state:
            state.observe(cast)
        if cast.skill == 103030 and cast.events and state and level >= data.ASSASSINATE["bloody_level"]:
            # The charge persists until the next finisher. A second spend
            # cannot double an already enhanced finisher again.
            for chance in state.spends[-1][2]:
                no_blood *= 1 - chance * data.BLOOD_MONEY_CHANCE
        if cast.skill == 104020 and cast.events:
            weights[cast.events[0]] = primary / average
            if len(cast.events) > 1:
                weights[cast.events[1]] = finisher * (2 - no_blood) / average
                no_blood = 1.
    return weights
