"""King Castle Golem, skill 9100840. All clocks use battle milliseconds."""
from bisect import bisect_left
from collections import defaultdict

from .damage import defense_reduction

DURATION = 15000
COOLDOWN = 35000
WEAKNESS = 5000


def periodic_hits(start, interval, duration, end, delay=0):
    """First tick after a complete interval. Queued damage may outlive its source."""
    for fire in range(start + interval, start + duration + 1, interval):
        hit = fire + delay
        if hit >= end:
            break
        yield hit


def schedules(hits, end, early=8000, late=10900):
    """Partition possible starts where the first eligible attack changes.

    Each range shares one dispel time. Keep the start range so the natural
    expiry and the dispel are correlated even near a boundary.
    """
    pending = [(early, late)]
    offset = 0
    while pending and early + offset < end:
        missed = []
        for lo, hi in pending:
            for hit in hits[bisect_left(hits, lo + offset):]:
                if hit >= end or lo > hi:
                    break
                if hit < lo + offset:
                    continue
                left = max(lo, hit - offset - DURATION + 1)
                if left > hi:
                    break
                if lo < left:
                    missed.append((lo, left - 1))
                right = min(hi, hit - offset)
                yield left, right, hit, offset
                lo = right + 1
            if lo <= hi:
                missed.append((lo, hi))
        pending = missed
        offset += COOLDOWN
    for lo, hi in pending:
        yield lo, hi, None, None


def live_count(at, lo, hi, offset):
    """Count initial start values for which this cast is still active."""
    return max(0, min(hi, at - offset) - max(lo, at - offset - DURATION + 1) + 1)


def defense_factor(defense, penetration):
    boosted = int(defense * 115 // 100)
    return defense_reduction(boosted, penetration) / defense_reduction(defense, penetration)


class Golem:
    def __init__(self, model, peach, end, silver=None):
        self.silver = silver
        self.end = end
        self.peach = peach
        pen = next(getattr(model, k) for k in ("def_pen_eff", "def_pen_b", "def_pen") if hasattr(model, k))
        self.factor = defense_factor(model.monster_defense, pen)
        self.cases = list(schedules(peach.hits if peach else [], end))
        self.count = sum(hi - lo + 1 for lo, hi, _, _ in self.cases)
        if peach:
            probabilities = defaultdict(float)
            remaining = 0
            for lo, hi, hit, offset in self.cases:
                if hit is not None:
                    probabilities[hit] += (hi - lo + 1) / self.count
                    last = min(hi, end - offset - DURATION)
                    n = max(0, last - lo + 1)
                    remaining += n * ((lo + last) / 2 + offset + DURATION - hit)
                    remaining += (hi - lo + 1 - n) * (end - hit)
            peach.dispels = sorted(probabilities.items())
            peach.trace.update(dispels=peach.dispels,
                               extra_ms=sum(p * min(WEAKNESS, end - t) for t, p in peach.dispels),
                               defense_saved_ms=remaining / self.count)
        pre = model.art_effects.pre
        self.hex_step = pre.hex_v
        self.hex_avg = pre.hex_avg
        self.timing = model.content.timeline
        self.totals = defaultdict(float)
        self.weights = {}
        self.extra_ratio = {}
        self.increment = defaultdict(float)

    def factors(self, at):
        """No dispel, remove Attack Up, remove Defence Up, mean of both."""
        if at in self.weights:
            return self.weights[at]
        active = sum(live_count(at, 8000, 10900, off) for off in range(0, self.end, COOLDOWN))
        regular = 1 - (1 - self.factor) * active / self.count
        attack = defense = regular
        if self.peach:
            other = sum(v for k, _, v in self.timing.active(at) if k == "Weakness")
            if self.silver:
                other += self.silver(at)
            extra = self.peach.amount / (100 + other + self.peach.regular(at))
            self.extra_ratio[at] = extra
            for lo, hi, hit, offset in self.cases:
                if hit is None or at < hit:
                    continue
                still_up = live_count(at, lo, hi, offset)
                restored = (1 - self.factor) * still_up / self.count
                defense += restored
                if at < hit + WEAKNESS:
                    # The Weakness window can extend beyond natural buff expiry.
                    attack += extra * ((hi - lo + 1) / self.count - restored)
                    defense += extra * (hi - lo + 1) / self.count
        ramp = (100 + self.hex_step * min(3, at // 20000)) / (100 + self.hex_avg)
        self.weights[at] = tuple(ramp * v for v in (regular, attack, defense, (attack + defense) / 2))
        return self.weights[at]

    def score(self, dps, samples):
        total = sum(w for _, w in samples)
        if not total:
            return dps
        result = 0
        for at, w in samples:
            base = dps * w / total
            regular, attack, defense, _ = self.factors(at)
            self.totals["weakness"] += base * (attack - regular)
            self.totals["defense"] += base * (defense - attack)
            if self.peach:
                # Keep the regular roll and all independent boss buffs in place.
                # This isolates moving just the extra Weakness, not the dispel.
                self.increment[at] += base * regular * self.extra_ratio[at]
            # Retry for Defence Up on the first successful dispel.
            result += base * defense
        return result

    def report(self, player_dps):
        defense = self.totals["defense"]
        attack = player_dps - defense
        points = sorted(self.increment)
        sums = [0.0]
        for at in points:
            sums.append(sums[-1] + self.increment[at])

        def gain(start):
            return sums[bisect_left(points, start + WEAKNESS)] - sums[bisect_left(points, start)]

        # Include only full windows for a fair comparison with the opening.
        curve = [gain(start) for start in range(0, self.end - WEAKNESS + 1, 1000)]
        overlap = [sum(p * max(0, min(t + WEAKNESS, start + 20000, self.end) - max(start, t))
                       for t, p in self.peach.dispels) for start in range(0, self.end, 20000)]
        return dict(window_gains=curve, overlap_ms=overlap,
                    weakness_gain=self.totals["weakness"], defense_gain=defense,
                    regular_only=attack - self.totals["weakness"], remove_attack=attack,
                    remove_defense=player_dps, expected=attack + defense / 2,
                    hex_step=self.hex_step, defense_factor=self.factor)
