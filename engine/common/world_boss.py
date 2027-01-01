"""King Castle Golem, skill 9100840. All clocks use battle milliseconds."""
from bisect import bisect_left
from collections import defaultdict

from .damage import defense_reduction

DURATION = 15000
COOLDOWN = 35000
WEAKNESS = 5000


# The first Attack Down / Defence Up application rolls 8.0-10.9 s (first cast 6-8.9 s plus the 2 s chain tick). It is taken at its average, 9.45 s (owner, 2026-12-22):
# the box trigger, both buff windows and the Peach dispel are all keyed to that one nominal time. The 35 s repeats keep the same offset.
FIRST_CAST = 9450


def schedules(hits, end, early=FIRST_CAST, late=FIRST_CAST):
    """Partition the start times where the first eligible attack changes.

    Each range shares one dispel time. In production the range is the single
    nominal start; a wider one keeps the natural expiry and the dispel
    correlated even near a boundary.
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
    def __init__(self, model, peach, end, silver=None, reset=None):
        self.lava = None
        self.taken_spans = getattr(model, "timed_taken", ((),))[0]
        self.reset = reset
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
            dispels = sorted(probabilities.items())          # authoritative on World Boss (``Peach.adopt_schedule``)
            peach.adopt_schedule(dispels, sum(p * min(WEAKNESS, end - t) for t, p in dispels), defense_saved_ms=remaining / self.count)
        self.hex_step = model.art_effects.pre.hex_v
        self.timing = model.content.timeline
        self.totals = defaultdict(float)
        self.weights = {}
        self.extra_ratio = {}
        self.increment = defaultdict(float)
        self.landed = defaultdict(float)
        self.before_golem = defaultdict(float)

    def factors(self, at, drain=False):
        """No dispel, remove Attack Up, remove Defence Up, mean of both."""
        # A Peach dispel can outlast the nominal buff window.
        active = at >= FIRST_CAST and (at - FIRST_CAST) % COOLDOWN < DURATION
        if not self.peach and not active:
            return (1., 1., 1., 1.)
        key = (at, drain)
        if key in self.weights:
            return self.weights[key]
        # Both states share a cast. One remains after either dispel.
        buff = 1 + self.lava.buff if self.lava else 1.
        regular = 1 + (self.factor * buff - 1) * active / self.count
        attack = defense = regular
        if self.peach:
            other = sum(v for k, _, v in self.timing.active(at) if k == "Weakness")
            skill_weakness = bool(other) or any(a < at < b for a, b in self.taken_spans)
            if self.reset:
                other += self.reset.value(at)
            if self.silver:
                other += self.silver(at)
            extra = self.peach.amount / (100 + other + self.peach.regular(at))
            if self.lava:
                # A linked dispel guarantees a Debuff for the entire window.
                ordinary = self.lava.factor(at, other + self.peach.regular(at), skill_weakness, drain)
                extra = (1 + extra) / ordinary - 1
            self.extra_ratio[key] = extra
            for lo, hi, hit, offset in self.cases:
                if hit is None or at < hit:
                    continue
                still_up = live_count(at, lo, hi, offset)
                restored = (1 - self.factor) * buff * still_up / self.count
                defense += restored
                if at < hit + WEAKNESS:
                    # The Weakness window can extend beyond natural buff expiry.
                    live_weight = (hi - lo + 1 + (buff - 1) * still_up) / self.count
                    attack += extra * (live_weight - restored)
                    defense += extra * live_weight
        self.weights[key] = (regular, attack, defense, (attack + defense) / 2)
        return self.weights[key]

    def score(self, dps, samples, drain=False):
        total = sum(w for _, w in samples)
        if not total:
            return dps
        result = 0
        if not self.peach:
            # Both buffs stay up for the fixed cast window. All three
            # scenarios coincide, so there is no dispel gain to accumulate.
            buff = 1 + self.lava.buff if self.lava else 1.
            during = 1 + (self.factor * buff - 1) / self.count
            for at, w in samples:
                base = dps * w / total
                active = at >= FIRST_CAST and (at - FIRST_CAST) % COOLDOWN < DURATION
                landed = base * during if active else base
                result += landed
                self.before_golem[at] += base * self.end / 1000
                self.landed[at] += landed
            return result
        for at, w in samples:
            base = dps * w / total
            key = (at, drain)
            regular, attack, defense, _ = self.factors(at, drain)
            self.totals["weakness"] += base * (attack - regular)
            self.totals["defense"] += base * (defense - attack)
            if self.peach:
                # Keep the regular roll and all independent boss buffs in place.
                # This isolates moving just the extra Weakness, not the dispel.
                self.increment[at] += base * regular * self.extra_ratio[key]
            # Retry for Defence Up on the first successful dispel.
            result += base * defense
            self.before_golem[at] += base * self.end / 1000
            self.landed[at] += base * defense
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

    def dispel_gain(self):
        """Incremental player damage from removing one or both Golem buffs.
        Integrate the random natural expiry over each partition of cast starts.
        The base samples already include the Music Box and regular Peach.
        """
        times = sorted(self.before_golem)
        sums, moments = [0.], [0.]
        for t in times:
            amount = self.before_golem[t]
            sums.append(sums[-1] + amount)
            moments.append(moments[-1] + t * amount)
        buff = 1 + self.lava.buff if self.lava else 1.
        single = .5 * (1 - self.factor) * buff
        both = 1 - self.factor * buff

        def gain(at, first, last, removed, entry):
            # Peach already claimed Defence Up in this cycle. Overlapping
            # Peach cycles are left to its dedicated correlated model.
            a = bisect_left(times, at)
            b = bisect_left(times, first + DURATION)
            c = bisect_left(times, last + DURATION)
            base = sums[b] - sums[a]
            base += ((last + DURATION) * (sums[c] - sums[b]) -
                     (moments[c] - moments[b])) / (last - first + 1)
            return base * (both if entry else single if not removed else both - single)
        return gain

    def damage_window(self, player_dps, *, attack_at=None, average=0.):
        """Player damage inside a half-open interval in seconds, including uniform rows."""
        times = sorted(self.landed)
        prefix = [0.]
        # Optional second integral gives damage gained per additional
        # Attack point. Untimed rows retain the mean Attack denominator.
        for at in times:
            amount = self.landed[at]
            if attack_at:
                amount /= 100 + attack_at(at)
            prefix.append(prefix[-1] + amount)
        uniform = max(0., player_dps - sum(self.landed.values())) / (100 + average) if attack_at else max(0., player_dps - prefix[-1])

        def damage(start, stop):
            a, b = round(start * 1000), round(stop * 1000)
            timed = prefix[bisect_left(times, b)] - prefix[bisect_left(times, a)]
            return timed * self.end / 1000 + uniform * (b - a) / 1000

        return damage


# CreatureStat[1008].MaxHp (200000) times MonsterTier[3000000 + stage]
# MaxHp ratio per thousand. Same provisional scaling as chapter shield pools.
MAX_HP = (
    200000, 866600, 7800000, 31200000, 118560000, 414960000, 1244880000,
    3734640000, 11203920000, 33611760000, 168058800000, 840294000000,
    4201470000000, 21007350000000, 105036750000000, 525183750000000,
    2625918750000000, 13129593750000000, 65647968750000000, 328239843750000000,
)


def half_hp_clock(stage, damage, end):
    """First ms below half. Spread estimated companion contribution over its summon."""
    if stage == 20:
        # Dungeon 3000-20 explicitly sets InfiniteBossHp. A damage meter
        # crossing half a tier pool is not evidence of HpRatio < 500.
        return lambda s, duration, extra: end / 1000
    hp = MAX_HP[int(stage) - 1 if 1 <= stage <= len(MAX_HP) else -1]

    def crossing(s, duration, extra):
        lo, hi = 0, end
        while lo < hi:
            mid = (lo + hi) // 2
            elapsed = mid / 1000
            ally = extra * min(1., max(0., (elapsed - s) / duration))
            if damage(0, elapsed) + ally > hp / 2:
                hi = mid
            else:
                lo = mid + 1
        return lo / 1000
    return crossing


def shadower_rolls(cases, summon, attacks, on_remove=None):
    """Expected 810470 hits by attack time. Partition the golem start jitter
    at cast, expiration, Peach and summon boundaries, then track buffs left."""
    count = sum(hi - lo + 1 for lo, hi, _, _ in cases)
    results = defaultdict(float)
    for lo, hi, dispel, offset in cases:
        for shift in range(0, max([summon, *attacks]) + 1, COOLDOWN):
            edges = {lo, hi + 1}
            for at in (summon, *attacks):
                for edge in (at - shift + 1, at - shift - DURATION + 1):
                    if lo < edge <= hi:
                        edges.add(edge)
            edges = sorted(edges)
            for left, right in zip(edges, edges[1:]):
                start = left + shift
                mass0 = (right - left) / count
                def removal(at, mass, removed, entry=False):
                    if on_remove and offset != shift:
                        on_remove(at, start, right - 1 + shift, removed, entry, mass)

                if start <= summon < start + DURATION:
                    removal(summon, mass0, 0, True)
                    continue  # 810400 removes two buffs on entry
                states = {(2, 0): mass0}
                for at in attacks:
                    if not start <= at < start + DURATION:
                        continue
                    nxt = defaultdict(float)
                    for (remaining, ready), mass in states.items():
                        spent = int(offset == shift and dispel is not None and dispel <= at)
                        if remaining <= spent or at < ready:
                            nxt[remaining, ready] += mass
                        else:
                            removal(at, mass * .2, 2 - remaining)
                            results[at] += mass * .2
                            nxt[remaining - 1, at + 3000] += mass * .2
                            nxt[remaining, ready] += mass * .8
                    states = nxt
    return sorted(results.items())
