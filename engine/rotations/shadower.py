"""Meso generation and conditional Bloody Pocket on 103031."""
from collections import defaultdict, deque
from heapq import heappop, heappush

from ..common.damage import q_roll
from ..data.timeline_rules import BASIC_IMPACT_DELAY, SOURCES
from ..data import shadower as data


def stack_distribution(attempts, initial_locks=(), blood=False):
    """Probability of each stack count at a spend, including failed rolls.

    A Meso success starts the lock even when its Bloody Pocket roll fails.
    Keep separate ready times until their lockouts have elapsed.
    """
    limit = data.BLOOD_MONEY_STACK_MAX if blood else data.MESO_STACK_MAX
    gain = data.BLOOD_MONEY_CHANCE if blood else 1.
    states = defaultdict(float)
    states[0, 0] = max(0., 1 - sum(p for _, p in initial_locks))
    for ready, p in initial_locks:
        states[ready, 0] += p
    for at, chance in attempts:
        after = defaultdict(float)
        for (ready, n), mass in states.items():
            if ready > at or n == limit:
                after[ready, n] += mass
                continue
            after[0, n] += mass * (1 - chance)
            lock = at + data.MESO_LOCK_MS
            if blood:
                after[lock, n] += mass * chance * (1 - gain)
            after[lock, n + 1] += mass * chance * gain
        states = after
    result = [0.] * (limit + 1)
    for (_, n), mass in states.items():
        result[n] += mass
    return result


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
        self.locks = deque()
        self.initial_locks = ()
        self.attempts = []
        self.spends = []

    def advance(self, now):
        while self.pending and self.pending[0][0] <= now:
            at, cap = heappop(self.pending)
            while self.locks and self.locks[0][0] <= at:
                self.locks.popleft()
            count = min(cap, self.targets) if at < self.split else 1
            chance = q_roll(self.p, count)
            success = chance * max(0., 1 - sum(p for _, p in self.locks))
            self.locks.append((at + data.MESO_LOCK_MS, success))
            self.rolls.append(success)
            self.attempts.append((at, chance))

    def allows(self, row, at):
        self.advance(at)
        return sum(self.rolls) >= 1

    def observe(self, cast):
        self.advance(cast.start)
        if cast.skill == 103030:
            if cast.events:
                self.spends.append((cast.start, cast.events[0], self.attempts, self.initial_locks))
            self.initial_locks = tuple(self.locks)
            self.attempts = []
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


class LanePocket:
    """Reprice a fixed rotation from landed hits, keeping the two spends linked."""

    finisher_key = "ASSASSINATE"
    sources = ("CRUEL_STAB", "PHASE_DASH", "DARK_FLARE", "ASSASSINATE", "SUDDEN_RAID_BURST")

    def __init__(self, spec):
        self.chance, self.mult, self.spends = spec[:3]
        self.finishers = spec[3] if len(spec) > 3 else {}
        self.history = []
        self.locks = deque()

    def contact(self, at, count):
        if not count:
            return
        while self.locks and self.locks[0][0] <= at:
            self.locks.popleft()
        p = q_roll(self.chance, count)
        success = p * max(0., 1 - sum(v for _, v in self.locks))
        self.history.append((at, p, tuple(self.locks)))
        self.locks.append((at + data.MESO_LOCK_MS, success))

    def distribution(self, previous, start, blood):
        attempts = [(t, p, locks) for t, p, locks in self.history if previous < t <= start]
        return stack_distribution([(t, p) for t, p, _ in attempts], attempts[0][2] if attempts else (), blood)

    def finisher_ratio(self, at):
        # Only Meso casts since the last finisher can provide a charge.
        windows, priced = self.finishers[at]
        empty = 1.
        for previous, start in windows:
            empty *= self.distribution(previous, start, True)[0]
        return (2 - empty) / priced

    def shares(self, key, at):
        blood = key == "BLOOD_MONEY"
        probs = self.distribution(*self.spends[key, at], blood)
        # Victim j requires at least j stacks (or ceil(j / multiplier)).
        return tuple(sum(probs[i:]) for i in range(1, len(probs)) for _ in range(self.mult if blood else 1))


def samples(clock, rates, cap, mult, model=None):
    from . import state_for
    state = state_for(clock.actions)
    if not state:
        return {}
    for cast in clock.casts:
        state.observe(cast)
    rows = {}
    windows, masses = {}, {}
    for key, (rate, targets) in rates.items():
        blood = key == "BLOOD_MONEY"
        limit = data.BLOOD_MONEY_STACK_MAX if blood else data.MESO_STACK_MAX
        boss, normal = [], []
        previous = -1
        for start, event, attempts, locks in state.spends:
            at = start + 800 if blood else event
            windows[key, at] = previous, start
            previous = start
            probs = stack_distribution(attempts, locks, blood)
            boss.append((at, 1 - probs[0]))
            count = sum(p * min(cap, min(limit, n) * (mult if blood else 1))
                        for n,p in enumerate(probs))
            normal.append((at, count / min(cap, targets) if cap and targets else 0.))
            masses[key, at] = normal[-1][1] if at < state.split else boss[-1][1]
        rows[key] = (rate, rate), (boss, normal)
    if model is not None and hasattr(model, "pack_samples"):
        model.pack_spends = (state.p, mult, windows, getattr(model, "finisher_spends", {})), masses
    return rows


def assassinate_weights(clock, level, primary, finisher, average, finishers):
    """Normalize primary and finisher damage against the ledger's per-cast amount."""
    from . import state_for
    state = state_for(clock.actions)
    weights = {}
    no_blood = 1.
    windows = []
    previous = -1
    for cast in clock.casts:
        if state:
            state.observe(cast)
        if cast.skill == 103030 and cast.events and state and level >= data.ASSASSINATE["bloody_level"]:
            # The charge persists until the next finisher. A second spend
            # cannot double an already enhanced finisher again.
            _, _, attempts, locks = state.spends[-1]
            windows.append((previous, cast.start))
            previous = cast.start
            no_blood *= stack_distribution(attempts, locks, blood=True)[0]
        if cast.skill == 104020 and cast.events:
            weights[cast.events[0]] = primary / average
            if len(cast.events) > 1:
                weights[cast.events[1]] = finisher * (2 - no_blood) / average
                if windows:
                    finishers[cast.events[1]] = (tuple(windows), 2 - no_blood)
                    windows.clear()
                no_blood = 1.
    return weights
