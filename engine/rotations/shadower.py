"""Meso generation and conditional Bloody Pocket on 103031."""
from heapq import heappop, heappush

from ..common.damage import q_roll
from ..data.timeline_rules import BASIC_IMPACT_DELAY, SOURCES
from ..data import shadower as data


class Pocket:
    @staticmethod
    def options(level, inputs):
        return {103030}

    @staticmethod
    def gate_args(inputs):
        return (inputs.get("basic_attack_target_increase") or 0,)

    def __init__(self, level, cdr, split, targets, basic_extra=0):
        base, unlock, boosted = data.MESO_CHANCE
        self.p = boosted if level >= unlock else base
        self.split, self.targets = split, targets or float("inf")
        self.basic_cap = data.CRUEL_STAB_TARGET_BASE + basic_extra
        self.flare_interval = 1500 if level >= 104 else 2000
        self.pending = []
        self.rolls = []
        self.ready = 0
        self.spends = []

    def advance(self, now):
        while self.pending and self.pending[0][0] <= now:
            at, cap = heappop(self.pending)
            if at >= self.ready:
                count = min(cap, self.targets) if at < self.split else 1
                self.rolls.append(q_roll(self.p, count))
                self.ready = at + 100

    def allows(self, row, at):
        self.advance(at)
        return sum(self.rolls) >= 1

    def observe(self, cast):
        self.advance(cast.start)
        if cast.skill == 103030:
            if cast.events:
                self.spends.append((cast.start, cast.events[0], self.rolls))
            self.rolls = []
        elif cast.skill == 103040:
            flare = data.DAMAGE_SKILLS["DARK_FLARE"]
            for event in cast.events:
                for delay in range(self.flare_interval, flare["window"] * 1000 + 1, self.flare_interval):
                    heappush(self.pending, (event + delay, flare["targets"]))
        elif cast.basic or cast.skill in SOURCES:
            key = SOURCES.get(cast.skill, "").split()
            cap = self.basic_cap if cast.basic else data.DAMAGE_SKILLS[key[0]]["targets"]
            for event in cast.events:
                heappush(self.pending, (event + BASIC_IMPACT_DELAY.get(cast.skill, 0), cap))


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
