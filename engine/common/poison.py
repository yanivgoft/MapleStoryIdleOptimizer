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


@lru_cache(maxsize=64)
def distribution(events, end):
    """Track count, expiry, next tick and whether the source was 53033."""
    states = {(0, 0, 0, False): 1.}
    stacks = []
    damage = defaultdict(float)
    for at, seed in (*events, (end, None)):
        updated = defaultdict(float)
        for (n, expiry, tick, seeded), p in states.items():
            if p < 1e-13:
                continue
            while n and tick <= min(at, expiry, end - 1):
                damage[tick, n, seeded] += p
                tick += TICK
            if expiry <= at:
                n = tick = expiry = 0
                seeded = False
            if seed is None or (seed and n):
                updated[n, expiry, tick, seeded] += p
            elif seed:
                updated[3, at + LIFE, at + TICK, True] += p
            else:
                updated[n, expiry, tick, seeded] += p / 2
                updated[min(5, n + 1), at + LIFE, tick or at + TICK, False] += p / 2
        states = updated
        probabilities = [0.] * 6
        for (n, _, _, _), p in states.items():
            probabilities[n] += p
        stacks.append(tuple(probabilities))
    return stacks[:-1], tuple(damage.items())


class Poison:
    def __init__(self, model, events, ticks, split, end, fire=(), random_fire=None):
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
            self.toxin.update(toxin_attempts_cached(tuple(phase), tuple(t for t in fire if start <= t < stop), tuple(events[D.TOXIN_SKILL]),
                                                   tuple(sorted((t, tuple(c)) for t, c in rolls.items()))))
            probabilities, damage = distribution(tuple(phase), stop)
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
def toxin_attempts_cached(phase, fires, windows, rolls):
    """``toxin_attempts`` as a tuple of ``(time, hit probability)``, memoised: it is a pure function of the poison-relevant events and by far the slowest step of an FP Mage build
    (80 % of it), and every Sensitivity block / potion candidate that leaves those events unchanged repeats the identical call."""
    return tuple(toxin_attempts(list(phase), fires, windows, dict(rolls)))


def toxin_attempts(phase, fires, windows, rolls=None):
    """One target, with a separate two-second lock after each 53032 hit."""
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
        updated = defaultdict(float)
        hit = 0.
        for (expiry, ready), p in states.items():
            if p < 1e-13:
                continue
            if expiry <= at:
                expiry = 0
            if ready <= at:
                ready = 0
            if apply:
                if not seed:
                    updated[expiry, ready] += p / 2
                    updated[at + LIFE, ready] += p / 2
                else:
                    updated[expiry or at + LIFE, ready] += p
            elif expiry and not ready:
                success = p * contact[at]
                hit += success
                updated[expiry, at + LOCK] += success
                updated[expiry, ready] += p - success
            else:
                updated[expiry, ready] += p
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
