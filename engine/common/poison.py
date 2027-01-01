"""FP Mage target-local poison distribution and recurring damage."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import lru_cache
from math import prod
from threading import local

from .damage import mage_stack_bonus
from .persistent import periodic_hits
from ..data import fp_mage as D

LIFE, TICK, LOCK = D.POISON_STACK_LIFE_MS, D.POISON_TICK_MS, D.POISON_TOXIN_LOCK_MS      # the timed poison model is Fire/Poison Mage's (class data)
REGION = D.POISON_REGION


@lru_cache(maxsize=192)
def distribution(events, end, tol=1e-13):
    """Track count, expiry, next tick and whether the source was 53033.  (Plain dicts with ``get`` instead of defaultdicts and hoisted branches: the same arithmetic in the same
    order as the original loop - bit-identical results, ~1.5x faster; the DP is most of an FP Mage build.)"""
    states = {(0, 0, 0, False): 1.}
    stacks = []
    damage = {}
    # Adjacent candidate rotations often differ only near the end. Resume
    # only an identical event prefix, including same-frame order. Tick
    # damage is cumulative, while each step replaces the state dictionary.
    checkpoints = []
    # The planner alternates candidate schedules. Keep a bounded history
    # rather than losing a shared opening whenever another plan intervenes.
    recent = getattr(_previous, "drain", None) or ()
    for cutoff, threshold, old, snapshots, previous_stacks in recent:
        if cutoff != end or threshold != tol or len(snapshots) <= len(checkpoints):
            continue
        count = _shared_blocks(old, events, len(snapshots), _DRAIN_STEP)
        if count > len(checkpoints):
            checkpoints = snapshots[:count]
            stacks = previous_stacks[:count * _DRAIN_STEP]
    if checkpoints:
        states, accumulated = checkpoints[-1]
        damage = accumulated.copy()
    dget = damage.get
    last = end - 1
    for at, seed in (*events[len(stacks):], (end, None)):
        updated = {}
        uget = updated.get
        fresh = at + LIFE
        for key, p in states.items():
            if p < tol:
                continue
            n, expiry, tick, seeded = key
            # The next tick for a live stack lies in the next TICK ms.
            # If it has not fired, no earlier tick can advance onto it.
            # A refresh in this frame can collide only at expiry == fresh.
            if tick > at and at < expiry < fresh:
                if seed is not None and not seed:
                    h = p / 2
                    updated[key] = h
                    k = (n + 1 if n < 5 else 5, fresh, tick, False)
                    updated[k] = uget(k, 0.) + h
                else:
                    updated[key] = p
                continue
            if n:
                lim = expiry if expiry < at else at
                if lim > last:
                    lim = last
                while tick <= lim:
                    k = (tick, n, seeded)
                    damage[k] = dget(k, 0.) + p
                    tick += TICK
            if expiry <= at:
                n = tick = expiry = 0
                seeded = False
            if seed is None or (seed and n):
                k = (n, expiry, tick, seeded)
                updated[k] = uget(k, 0.) + p
            elif seed:
                k = (3, at + LIFE, at + TICK, True)
                updated[k] = uget(k, 0.) + p
            else:
                h = p / 2
                k = (n, expiry, tick, seeded)
                updated[k] = uget(k, 0.) + h
                k = (n + 1 if n < 5 else 5, at + LIFE, tick or at + TICK, False)
                updated[k] = uget(k, 0.) + h
        states = updated
        probabilities = [0.] * 6
        for (n, _, _, _), p in states.items():
            probabilities[n] += p
        stacks.append(tuple(probabilities))
        if len(stacks) % _DRAIN_STEP == 0 and len(stacks) <= len(events) and len(checkpoints) < _MAX_CHECKPOINTS:
            checkpoints.append((states, damage.copy()))
    if checkpoints:
        _previous.drain = ((end, tol, events, checkpoints, stacks), *recent[:3])
    return stacks[:-1], tuple(damage.items())


class Poison:
    def __init__(self, model, events, ticks, split, end, fire=(), random_fire=None):
        tol = 1e-13
        attempts = [(at, False) for skill in D.POISON_ATTEMPT_SKILLS for at in events[skill]]
        attempts.extend((at, False) for key in D.POISON_ATTEMPT_ROWS
                        for at in ticks.get(key, ()))
        if model.level >= REGION["unlock"]:
            attempts.extend((at, True) for start in events[D.TOXIN_SKILL]
                            for at in periodic_hits(start, REGION["tick_ms"], REGION["duration_ms"], end))
        factors = [1 + mage_stack_bonus(model.level, n, model.fervent_drain_pct) / 100 for n in range(6)]
        relative = [v / factors[5] for v in factors]
        seed_ratio = model.coeff_pct(80, 21, True, 2) / model.coeff_pct(120, 21, True, 2)
        self.relative = relative
        self.seed_times = frozenset(t for t, seed in attempts if seed)
        self.clock = []
        self.empty = [1.]
        self.bonus = [relative[0]]
        self.toxin = {}
        self.drain = defaultdict(float)
        self.counts = dict(normal=0., boss=0.)
        for start, stop in ([(0, split), (split, end)] if split else [(0, end)]):
            phase = [(at, seed) for at, seed in attempts if start <= at < stop]
            # Expiries can fall between two attacks. Reset on boss spawn.
            phase.extend((at, None) for at in {t + LIFE for t, _ in phase if t + LIFE < stop})
            phase.sort(key=lambda pair: (pair[0], pair[1] is not None, bool(pair[1])))
            self.toxin.update(toxin_attempts(phase, fire, events[D.TOXIN_SKILL], random_fire, tol,
                                             start=start, stop=stop))
            probabilities, damage = distribution(tuple(phase), stop, tol)
            self.clock.append(start - 1)
            self.empty.append(1.)
            self.bonus.append(relative[0])

            for (at, _), probs in zip(phase, probabilities):
                self.clock.append(at)
                self.empty.append(probs[0])
                self.bonus.append(sum(p * factor for p, factor in zip(probs, relative)))

            branch = "normal" if start < split or model.monster_type == "normal" else "boss"
            for (at, n, seeded), p in damage:
                self.counts[branch] += p * n
                self.drain[at] += p * n * relative[n] * (seed_ratio if seeded else 1.)

    def factor(self, at):
        # The source attack sees the stacks before its own OnHit roll.
        return self.bonus[bisect_left(self.clock, at)]


def toxin_attempts(phase, fires, windows, rolls=None, tol=1e-13, *, start=0, stop=None):
    """Cache only contacts inside this phase and a live Creeping Toxin window."""
    starts = sorted(windows)
    if not starts:
        return iter(())
    duration = REGION["duration_ms"]

    def eligible(at):
        if at < start or (stop is not None and at >= stop):
            return False
        i = bisect_right(starts, at)
        return i > 0 and at < starts[i - 1] + duration

    # A direct hit guarantees contact even with other arrivals in the same frame.
    contact = {at: 1. for at in fires if eligible(at)}
    for at, chances in (rolls or {}).items():
        if at not in contact and eligible(at):
            contact[at] = 1 - prod(1 - p for p in chances)
    if not contact:
        return iter(())
    # Contact precedes application on a tie. Keep all prior poison rolls,
    # including those outside the region, since they affect later eligibility.
    last = max(contact)
    schedule = [(t, 1, seed) for t, seed in phase if seed is not None and t < last]
    schedule.extend((at, 0, chance) for at, chance in contact.items())
    return iter(_toxin_cached(tuple(sorted(schedule)), tol))


# Adjacent planner candidates often share the opening. Keep three recent schedules
# per worker so alternating boss and pack phases can reuse their own prefixes. States are replaced (never mutated) at each event.
_previous = local()
_CHECKPOINT = 128
_DRAIN_STEP = 96
_MAX_CHECKPOINTS = 12


def _shared_blocks(old, new, limit, step):
    """Only resume after complete, identical blocks in original tie order."""
    for i in range(limit):
        start = i * step
        if old[start:start + step] != new[start:start + step]:
            return i
    return limit


@lru_cache(maxsize=256)
def _toxin_cached(schedule, tol):
    """One target, with a separate two-second lock after each 53032 hit."""
    hits = []
    states = {(0, 0): 1.}
    checkpoints = []
    recent = getattr(_previous, "toxin", None) or ()
    for threshold, events, snapshots, previous_hits in recent:
        if threshold != tol or len(snapshots) <= len(checkpoints):
            continue
        i = _shared_blocks(events, schedule, len(snapshots), _CHECKPOINT)
        if i > len(checkpoints):
            checkpoints = snapshots[:i]
            states, count = checkpoints[-1]
            hits = list(previous_hits[:count])
    offset = len(checkpoints) * _CHECKPOINT
    for index, (at, apply, value) in enumerate(schedule[offset:], offset + 1):
        updated = {}
        uget = updated.get
        hit = 0.
        if apply:
            fresh = at + LIFE
            if not value:  # ordinary application, not a region seed
                for key, p in states.items():
                    if p < tol:
                        continue
                    expiry, ready = key
                    h = p / 2
                    # A failed roll keeps a live locked pair unique, unless
                    # another application already refreshed it this frame.
                    if ready > at and at < expiry < fresh:
                        updated[key] = h
                    else:
                        if ready <= at:
                            ready = 0
                        k = (expiry if expiry > at else 0, ready)
                        updated[k] = uget(k, 0.) + h
                    k = (fresh, ready)
                    updated[k] = uget(k, 0.) + h
            else:
                for key, p in states.items():
                    if p < tol:
                        continue
                    expiry, ready = key
                    if ready > at and at < expiry < fresh:
                        updated[key] = p
                        continue
                    k = (expiry if expiry > at else fresh, ready if ready > at else 0)
                    updated[k] = uget(k, 0.) + p
        else:
            c = value  # contact probability
            lock = at + LOCK
            for key, p in states.items():
                if p < tol:
                    continue
                expiry, ready = key
                # An unchanged locked pair has one predecessor. Expiry or
                # unlock merges into zero, and this frame's sole contact
                # can only create a later lock. Preserve iteration order.
                if ready > at and expiry > at:
                    updated[key] = p
                    continue
                if expiry <= at:
                    expiry = 0
                if ready <= at:
                    ready = 0
                if expiry and not ready:
                    success = p * c
                    hit += success
                    k = (expiry, lock)
                    updated[k] = uget(k, 0.) + success
                    k = (expiry, ready)
                    updated[k] = uget(k, 0.) + (p - success)
                else:
                    k = (expiry, ready)
                    updated[k] = uget(k, 0.) + p
        states = updated
        if hit:
            hits.append((at, hit))
        if index % _CHECKPOINT == 0 and len(checkpoints) < _MAX_CHECKPOINTS:
            checkpoints.append((states, len(hits)))
    result = tuple(hits)
    if checkpoints:
        _previous.toxin = ((tol, schedule, checkpoints, result), *recent[:2])
    return result


class ElementalReset:
    """53060 OnAttack. Each landed direct attack can refresh the target's seven-second state."""
    def __init__(self, model, hits, split):
        self.hits = sorted(hits)
        self.split = split
        self.amount = model.ed_pct
        self.window = D.ELEMENTAL_DECREASE["duration_ms"]
        self.chance = next((c for level, c in D.ELEMENTAL_DECREASE["chance"] if model.level >= level), 0.)

    def probability(self, at):
        first = max(at - self.window, self.split - 1 if at >= self.split else -1)
        count = bisect_left(self.hits, at) - bisect_right(self.hits, first)
        return 1 - (1 - self.chance) ** count

    def value(self, at):
        return self.amount * self.probability(at)


class LanePoison:
    """Opening wave only. No stack can expire before the 20 s lifetime."""
    sources = frozenset((*D.POISON_ATTEMPT_ROWS, "POISON_MIST_BURST", "POISON_BREATH"))

    def __init__(self, shared):
        self.shared = shared
        self.stacks = {}
        self.factors = {}

    def apply(self, slot, seed=False):
        p = self.stacks.get(slot, (1., 0., 0., 0., 0., 0.))
        if seed:
            p = (0., p[1], p[2], p[3] + p[0], p[4], p[5])
        else:
            p = (p[0]/2, (p[0]+p[1])/2, (p[1]+p[2])/2,
                 (p[2]+p[3])/2, (p[3]+p[4])/2, p[5]+p[4]/2)
        self.stacks[slot] = p
        self.factors[slot] = sum(v*w for v, w in zip(p, self.shared.relative))

    def ratio(self, slot, at):
        return self.factors.get(slot, self.shared.relative[0]) / self.shared.factor(at)
