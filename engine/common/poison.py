"""FP Mage target-local poison distribution and recurring damage."""
from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache

from .damage import mage_stack_bonus
from .persistent import periodic_hits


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
                tick += 1000
            if expiry <= at:
                n = tick = expiry = 0
                seeded = False
            if seed is None or (seed and n):
                updated[n, expiry, tick, seeded] += p
            elif seed:
                updated[3, at + 20000, at + 1000, True] += p
            else:
                updated[n, expiry, tick, seeded] += p / 2
                updated[min(5, n + 1), at + 20000, tick or at + 1000, False] += p / 2
        states = updated
        probabilities = [0.] * 6
        for (n, _, _, _), p in states.items():
            probabilities[n] += p
        stacks.append(tuple(probabilities))
    return stacks[:-1], tuple(damage.items())


class Poison:
    def __init__(self, model, events, ticks, split, end):
        attempts = [(at, False) for skill in (52030, 53020) for at in events[skill]]
        attempts.extend((at, False) for key in ("POISON_MIST_DOT", "FLAME_HAZE_FOG")
                        for at in ticks.get(key, ()))
        if model.level >= 73:
            attempts.extend((at, True) for start in events[53030]
                            for at in periodic_hits(start, 2000, 15000, end))
        factors = [1 + mage_stack_bonus(model.level, n, model.fervent_drain_pct) / 100 for n in range(6)]
        relative = [v / factors[5] for v in factors]
        seed_ratio = model.coeff_pct(80, 21, True, 2) / model.coeff_pct(120, 21, True, 2)
        self.clock = []
        self.bonus = [relative[0]]
        self.active = [0.]
        self.drain = defaultdict(float)
        self.counts = dict(normal=0., boss=0.)
        for start, stop in ([(0, split), (split, end)] if split else [(0, end)]):
            phase = [(at, seed) for at, seed in attempts if start <= at < stop]
            # Expiries can fall between two attacks. Reset on boss spawn.
            phase.extend((at, None) for at in {t + 20000 for t, _ in phase if t + 20000 < stop})
            phase.sort(key=lambda pair: (pair[0], pair[1] is not None, bool(pair[1])))
            probabilities, damage = distribution(tuple(phase), stop)
            self.clock.append(start - 1)
            self.bonus.append(relative[0])
            self.active.append(0.)
            for (at, _), probs in zip(phase, probabilities):
                self.clock.append(at)
                self.bonus.append(sum(p * factor for p, factor in zip(probs, relative)))
                self.active.append(1 - probs[0])
            branch = "normal" if start < split or model.monster_type == "normal" else "boss"
            for (at, n, seeded), p in damage:
                self.counts[branch] += p * n
                self.drain[at] += p * n * relative[n] * (seed_ratio if seeded else 1.)

    def factor(self, at):
        # The source attack sees the stacks before its own OnHit roll.
        return self.bonus[bisect_left(self.clock, at)]
