"""FP Mage target-local poison distribution and recurring damage."""
from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache
from math import prod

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
    dget = damage.get
    last = end - 1
    for at, seed in (*events, (end, None)):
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
    return stacks[:-1], tuple(damage.items())


class Poison:
    def __init__(self, model, events, ticks, split, end, fire=(), random_fire=None):
        tol = model.raw_inputs.get("_poison_tol") or 1e-13        # (the potion choice's cheap ranking builds only, engine/common/potion.py)
        attempts = [(at, False) for skill in D.POISON_ATTEMPT_SKILLS for at in events[skill]]
        attempts.extend((at, False) for key in D.POISON_ATTEMPT_ROWS
                        for at in ticks.get(key, ()))
        if model.level >= REGION["unlock"]:
            attempts.extend((at, True) for start in events[D.TOXIN_SKILL]
                            for at in periodic_hits(start, REGION["tick_ms"], REGION["duration_ms"], end))
        factors = [1 + mage_stack_bonus(model.level, n, model.fervent_drain_pct) / 100 for n in range(6)]
        relative = [v / factors[5] for v in factors]
        seed_ratio = model.coeff_pct(80, 21, True, 2) / model.coeff_pct(120, 21, True, 2)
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
            rolls = {t: chances for t, chances in (random_fire or {}).items() if start <= t < stop}
            self.toxin.update(_toxin_cached(tuple(phase), tuple(t for t in fire if start <= t < stop), tuple(events[D.TOXIN_SKILL]),
                                            tuple(sorted((t, tuple(chances)) for t, chances in rolls.items())), tol))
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


@lru_cache(maxsize=256)
def _toxin_cached(phase, fires, windows, rolls, tol=1e-13):
    """``toxin_attempts`` of one phase, memoised: the placement search rebuilds the model many times and most candidates leave one phase's attempts / fire hits unchanged (a pure function, the
    result is bit-identical)."""
    return tuple(toxin_attempts(phase, fires, windows, {t: list(chances) for t, chances in rolls}, tol))


def toxin_attempts(phase, fires, windows, rolls=None, tol=1e-13):
    """One target, with a separate two-second lock after each 53032 hit.  (Hoisted branches / plain dicts like ``distribution``: bit-identical to the original loop.)"""
    # Keep poison and the lock correlated. A failed poison roll cannot
    # become a new chance simply because another fire hit arrives.
    states = {(0, 0): 1.}
    schedule = [(t, 1, seed) for t, seed in phase if seed is not None]
    # Marginal arrival approximation. Distinct random sources are treated
    # independently. Direct fire in the same frame guarantees contact.
    contact = {at: 1 - prod(1 - p for p in chances) for at, chances in (rolls or {}).items()}
    contact.update(dict.fromkeys(fires, 1.))
    schedule.extend((at, 0, False) for at in contact
                    if any(start <= at < start + REGION["duration_ms"] for start in windows))
    for at, apply, seed in sorted(schedule):
        updated = {}
        uget = updated.get
        hit = 0.
        if apply:
            fresh = at + LIFE
            if not seed:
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
            c = contact[at]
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
            yield at, hit


class ElementalReset:
    """53060 OnAttack. Each landed direct attack can refresh the target's seven-second state."""
    def __init__(self, model, hits, split):
        self.hits = sorted(hits)
        self.split = split
        self.amount = model.ed_pct
        self.window = D.ELEMENTAL_DECREASE["duration_ms"]
        self.chance = next((c for level, c in D.ELEMENTAL_DECREASE["chance"] if model.level >= level), 0.)

    def probability(self, at):
        from bisect import bisect_right
        first = max(at - self.window, self.split - 1 if at >= self.split else -1)
        count = bisect_left(self.hits, at) - bisect_right(self.hits, first)
        return 1 - (1 - self.chance) ** count

    def value(self, at):
        return self.amount * self.probability(at)
