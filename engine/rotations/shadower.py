"""Meso generation and conditional Bloody Pocket on 103031."""
from collections import defaultdict, deque
from functools import lru_cache
from typing import NamedTuple
from heapq import heappop, heappush

from ..common.damage import q_roll
from ..common.skill_clock import active_delay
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


class BloodClock:
    """Track the joint distribution of lock, stacks, pending clear and finisher charge."""

    def __init__(self, starts, finishers, tick_clock=False):
        self.hit_delay = active_delay(data.BLOOD_MONEY_HIT_MS, tick_clock)
        clear_delay = active_delay(data.BLOOD_MONEY_CLEAR_MS, tick_clock)
        self.states = {(0, 0, False, False): 1.}
        self.hits, self.charges = {}, {}
        edges = [(t, "finish") for t in finishers]
        for t in starts:
            edges.extend(((t, "start"), (t + self.hit_delay, "hit"),
                          (t + clear_delay, "clear")))
        self.edges = deque(sorted(edges))

    def advance(self, now):
        while self.edges and self.edges[0][0] <= now:
            at, event = self.edges.popleft()
            if event == "hit":
                probs = [0.] * (data.BLOOD_MONEY_STACK_MAX + 1)
                for (_, count, active, _), mass in self.states.items():
                    probs[count if active else 0] += mass
                self.hits[at] = probs
                continue
            after = defaultdict(float)
            charged = 0.
            for (ready, count, active, charge), mass in self.states.items():
                if event == "start":
                    active = count > 0
                    charge = charge or active
                elif event == "clear":
                    if active:
                        count = 0
                    active = False
                else:
                    if charge:
                        charged += mass
                    charge = False
                after[ready if ready > at else 0, count, active, charge] += mass
            self.states = after
            if event == "finish":
                self.charges[at] = charged

    def contact(self, at, chance):
        self.advance(at)
        after = defaultdict(float)
        for (ready, count, active, charge), mass in self.states.items():
            if ready > at:
                after[ready, count, active, charge] += mass
                continue
            after[0, count, active, charge] += mass * (1 - chance)
            lock = at + data.MESO_LOCK_MS
            gain = data.BLOOD_MONEY_CHANCE
            after[lock, count, active, charge] += mass * chance * (1 - gain)
            after[lock, min(count + 1, data.BLOOD_MONEY_STACK_MAX), active, charge] += mass * chance * gain
        self.states = after


class _Projection(NamedTuple):
    chance: float
    spends: tuple
    split: int
    hit_delay: int
    hits: dict
    charges: dict


def _projection(clock):
    gate = next((a["gate"] for a in clock.actions if "gate" in a), None)
    return _replay(tuple(clock.casts), gate, getattr(clock, "tick_clock", False)) if gate else None


@lru_cache(maxsize=64)
def _replay(casts, gate, tick_clock):
    """Share completed rolls across finishers and spends, never the mutable combat state."""
    state = gate[0](*gate[1:])
    starts = [c.start for c in casts if c.skill == 103030 and c.events]
    finishers = [c.events[1] for c in casts if c.skill == 104020 and len(c.events) > 1]
    result = BloodClock(starts, finishers, tick_clock)
    for cast in casts:
        state.observe(cast)
    end = max([0, *finishers, *(at + result.hit_delay for at in starts)])
    state.advance(end)
    for at, chance in state.contacts:
        result.contact(at, chance)
    result.advance(end)
    return _Projection(state.p, tuple(state.spends), state.split, result.hit_delay, result.hits, result.charges)


class Pocket:
    @staticmethod
    def options(level, inputs):
        return {103030}

    @staticmethod
    def gate_args(inputs, target_updates_later=False):
        return (inputs.get("basic_attack_target_increase") or 0, target_updates_later)

    def __init__(self, level, cdr, split, targets, basic_extra=0, target_updates_later=False):
        from ..common.skill_clock import STEP
        self.basic_credit = STEP if target_updates_later else 0
        self.bloody_enabled = level >= data.ASSASSINATE["bloody_level"]
        base, unlock, boosted = data.MESO_CHANCE
        self.p = boosted if level >= unlock else base
        self.split, self.targets = split, targets or float("inf")
        self.basic_cap = data.CRUEL_STAB_TARGET_BASE + basic_extra
        self.flare_interval = 1500 if level >= 104 else 2000
        self.pending = []
        self.contacts = []
        self.clear_at = -1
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
            # The target list is fixed at activation. Rolls during windup
            # still trigger Bloody Pocket and the lock, but Meso clears at fire.
            self.contacts.append((at, chance))
            if at >= self.clear_at:
                if not self.attempts:
                    self.initial_locks = tuple(self.locks)
                self.rolls.append(success)
                self.attempts.append((at, chance))
            self.locks.append((at + data.MESO_LOCK_MS, success))

    def allows(self, row, at):
        self.advance(at)
        return sum(p for (t, _), p in zip(self.attempts, self.rolls) if t < at) >= 1

    def observe(self, cast):
        self.advance(cast.start)
        if cast.skill == 103030:
            if cast.events:
                before = [roll for roll in self.attempts if roll[0] < cast.start]
                self.clear_at = cast.events[0]
                self.spends.append((cast.start, self.clear_at, before, self.initial_locks))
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
            delay = BASIC_IMPACT_DELAY.get(cast.skill, 0)
            if delay:
                delay -= self.basic_credit
            for event in cast.events:
                heappush(self.pending, (event + delay, cap))


class LanePocket:
    """Reprice a fixed rotation from landed hits, keeping the two spends linked."""

    finisher_key = "ASSASSINATE"
    sources = ("CRUEL_STAB", "PHASE_DASH", "DARK_FLARE", "ASSASSINATE", "SUDDEN_RAID_BURST")

    def __init__(self, spec):
        self.chance, self.mult, self.spends = spec[:3]
        self.finishers = spec[3] if len(spec) > 3 else {}
        starts = {start for _, start in self.spends.values()}
        self.blood = BloodClock(starts, self.finishers, spec[4] if len(spec) > 4 else False)
        self.history = []
        self.locks = deque()

    def selection_time(self, key, at):
        if key == "MESO_EXPLOSION" and (key, at) in self.spends:
            return self.spends[key, at][1]

    def contact(self, at, count):
        if not count:
            return
        while self.locks and self.locks[0][0] <= at:
            self.locks.popleft()
        p = q_roll(self.chance, count)
        self.blood.contact(at, p)
        success = p * max(0., 1 - sum(v for _, v in self.locks))
        self.history.append((at, p, tuple(self.locks)))
        self.locks.append((at + data.MESO_LOCK_MS, success))

    def distribution(self, previous, start, blood):
        attempts = [(t, p, locks) for t, p, locks in self.history if previous <= t < start]
        return stack_distribution([(t, p) for t, p, _ in attempts], attempts[0][2] if attempts else (), blood)

    def finisher_ratio(self, at):
        self.blood.advance(at)
        return (1 + self.blood.charges[at]) / self.finishers[at]

    def shares(self, key, at):
        blood = key == "BLOOD_MONEY"
        if blood:
            self.blood.advance(at)
            probs = self.blood.hits[at]
        else:
            probs = self.distribution(*self.spends[key, at], False)
        # Victim j requires at least j stacks (or ceil(j / multiplier)).
        return tuple(sum(probs[i:]) for i in range(1, len(probs)) for _ in range(self.mult if blood else 1))


def samples(clock, rates, cap, mult, model=None):
    projection = _projection(clock)
    if not projection:
        return {}
    chance, spends, split, hit_delay, hits, _ = projection
    rows = {}
    windows, masses = {}, {}
    for key, (rate, targets) in rates.items():
        blood = key == "BLOOD_MONEY"
        limit = data.BLOOD_MONEY_STACK_MAX if blood else data.MESO_STACK_MAX
        boss, normal = [], []
        previous = -1
        for start, event, attempts, locks in spends:
            at = start + hit_delay if blood else event
            windows[key, at] = previous, start
            previous = event
            probs = hits[at] if blood else stack_distribution(attempts, locks)
            boss.append((at, min(1., sum(probs[1:]))))
            count = sum(p * min(cap, min(limit, n) * (mult if blood else 1))
                        for n,p in enumerate(probs))
            normal.append((at, count / min(cap, targets) if cap and targets else 0.))
            masses[key, at] = normal[-1][1] if at < split else boss[-1][1]
        rows[key] = (rate, rate), (boss, normal)
    if model is not None and hasattr(model, "pack_samples"):
        model.pack_spends = (chance, mult, windows, getattr(model, "finisher_spends", {}),
                             getattr(clock, "tick_clock", False)), masses
    return rows


def assassinate_weights(clock, level, primary, finisher, average, finishers):
    """Normalize primary and finisher damage against the ledger's per-cast amount."""
    weights = {}
    ids = getattr(clock, "child_ids", None)
    resolved = iter(ids) if ids is not None else None
    bloody = _projection(clock) if resolved is None and level >= data.ASSASSINATE["bloody_level"] else None
    for cast in clock.casts:
        if cast.skill == 104020 and cast.events:
            weights[cast.events[0]] = primary / average
            if len(cast.events) > 1:
                at = cast.events[1]
                multiplier = 1 + bloody.charges[at] if bloody else 1.
                if resolved is not None:
                    multiplier = 2. if next(resolved) == data.FINISHER_IDS[1] else 1.
                weights[at] = finisher * multiplier / average
                if bloody:
                    finishers[at] = multiplier
    return weights


def _charge_probability(state, start, history, tick_clock=False):
    """Condition on previous finishers without discarding correlated Meso locks."""
    clock = BloodClock([s for s, *_ in state.spends], (), tick_clock)
    contacts = iter(state.contacts)
    contact = next(contacts, None)
    # Charge changes only on Meso Explosion or a finisher. No other
    # reservation can occur between Assassinate activation and its child.
    for at, chosen in (*history, (start, None)):
        while contact and contact[0] < at:
            clock.contact(*contact)
            contact = next(contacts, None)
        clock.advance(at)
        if chosen is None:
            return min(1., sum(p for (_, _, _, charge), p in clock.states.items() if charge))
        keep = {(ready, n, active, False): p
                for (ready, n, active, charge), p in clock.states.items()
                if charge == chosen and p}
        total = sum(keep.values())
        clock.states = {key: p / total for key, p in keep.items()}


def _paths(replay, ids, chance):
    """Enumerate short encounters by replaying only reachable outcome prefixes."""
    pending = [((), 1.)]
    while pending:
        prefix, mass = pending.pop()
        history = []

        def choose(state, start):
            nonlocal mass
            i = len(history)
            if i < len(prefix):
                chosen = prefix[i]
            else:
                p = chance(state, start, history)
                if 0 < p < 1:
                    pending.append((tuple(b for _, b in history) + (True,), mass * p))
                chosen = p == 1
                if not chosen:
                    mass *= 1 - p
            history.append((start, chosen))
            return ids[int(chosen)]

        casts = replay(choose)
        yield mass, tuple(ids[int(b)] for _, b in history), casts


def player_paths(actions, end, speed, **options):
    """Tick replay with expected Meso eligibility and outcome-specific animation locks."""
    from ..common.timeline import rotate
    actions = tuple(actions)

    if any(options.get(name) is not None for name in ("uses", "balances", "boosts")):
        raise ValueError("Branch replay does not support shared output lists")

    def replay(choose):
        return rotate(actions, end, speed, tick_clock=True, resolve_child=choose, **options)

    def chance(state, at, history):
        if not state or not state.bloody_enabled:
            return 0.
        return _charge_probability(state, at, history, tick_clock=True)

    return _paths(replay, data.FINISHER_IDS, chance)


def companion_paths(level, speed, duration):
    """Automatic companion attack sequences. Only the alternate child stuns."""
    from ..common.timeline import _ally_rotation
    from ..data import companion_rules as ally

    def replay(choose):
        return _ally_rotation(ally.DISPELLER, level, speed, duration, True, choose)

    return _paths(replay, ally.FINISHER_IDS, lambda *_: ally.FINISHER_STUN_CHANCE)


def finisher_impacts(paths, *, companion=False):
    """Per-tick hit mass, regular-line damage equivalents and stun attempts.

    Apply time-dependent damage multipliers and enemy tolerance after this
    projection. For nonlinear fight outcomes score the complete paths instead.
    """
    from ..data import companion_rules as ally
    parent = ally.FINISHER if companion else 104020
    alternate = ally.FINISHER_IDS[1] if companion else data.FINISHER_IDS[1]
    totals = defaultdict(lambda: [0., 0., 0.])
    for mass, ids, casts in paths:
        children = iter(ids)
        for cast in casts:
            if cast.skill != parent or len(cast.events) < 2:
                continue
            special = next(children) == alternate
            row = totals[cast.events[1]]
            row[0] += mass
            row[1] += mass * (2 if special and not companion else 1)
            if special and companion:
                row[2] += mass
    return {at: tuple(totals[at]) for at in sorted(totals)}
