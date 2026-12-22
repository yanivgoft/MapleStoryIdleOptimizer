"""Old Music Box 9050200. Optional calibrated event traces in battle milliseconds.

Each event is a distinct eligible application and its independent success chance.
Resolve area contact, linked targets, immunity and shared rolls before calling.
"""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass

COOLDOWN = 20000
QUEUE = 200
DURATION = 25000


@dataclass(frozen=True)
class Applications:
    events: tuple  # (time_ms, probability) pairs at their nominal (average) times. Empty is a measured absence.


class MusicBox:
    """Distribute probability across cooldown states, merging equivalent paths.

    Equal-length windows shift by a constant queue delay. At any instant the
    latest successful trigger before that delay determines whether it is live.
    Each successful branch adds only the part beyond its previous expiry.
    """

    def __init__(self, trace, end, bonus, bdi=0):
        if end <= 0:
            raise ValueError("Music Box requires a finite fight")
        self.bonus = bonus
        self.duration = round(DURATION * (1 + bdi / 100))
        self.starts = []
        changes = defaultdict(float)
        states = {None: 1.0}
        for at, p in sorted(trace.events):
            if not isinstance(at, int) or at < 0 or not 0 <= p <= 1:
                raise ValueError("Invalid debuff time or probability")
            if at + QUEUE >= end or not p:
                continue
            after = defaultdict(float)
            for prev, mass in states.items():
                previous_end = 0 if prev is None else prev + QUEUE + self.duration
                if prev is not None and at < prev + COOLDOWN:
                    after[prev] += mass
                    continue
                if p < 1:
                    after[prev if previous_end > at else None] += mass * (1 - p)
                after[at] += mass * p
                changes[min(end, max(at + QUEUE, previous_end))] += mass * p
                changes[min(end, at + QUEUE + self.duration)] -= mass * p
            states = after
        self.times = sorted(changes)
        self.values = []
        total = live = 0.0
        for t in self.times:
            if changes[t] > 0 and t < end:
                self.starts.append(t)
            live += changes[t]
            self.values.append(bonus * live if t < end else 0.0)
            total += (end - t) * changes[t]
        self.mean = bonus * total / end

    def delta(self, at):
        i = bisect_right(self.times, at) - 1
        return (self.values[i] if i >= 0 else 0) - self.mean


def weapon_contacts(first_ms, end):
    """9100110, grounded and within the rectangle. Nominal contacts only."""
    if not 4000 <= first_ms <= 7000:
        raise ValueError("Expected the initial cooldown of 9100110")
    return range(first_ms + 1400, end, 9000)


def world_contacts(first_ms, end):
    """Nominal opportunities relative to the first 9100840 cast, once per chain."""
    from .world_boss import COOLDOWN as PERIOD
    for start in range(first_ms, end, PERIOD):
        for offset, state in ((2000, 'AttackDown'), (5000, 'Weakness'), (6200, 'Weakness'),
                              (11500, 'Stun area contact'), (15000, 'Stun')):
            if start + offset < end:
                yield start + offset, state


def debuff_chance(avoid, hit):
    """Independent eligibility checks (immunity, range, contact) precede this roll."""
    from ..data.encounters import DEBUFF_AVOID
    return 1 - DEBUFF_AVOID[min(100, max(0, int(avoid - hit)))] / 1000


def debuff_duration_factor(resist, ignore):
    """For duration-sensitive effects only. A shorter state still triggers OnState."""
    from ..data.encounters import DEBUFF_DURATION_REDUCTION
    return 1 - DEBUFF_DURATION_REDUCTION[min(100, max(0, int(resist - ignore)))] / 1000


def incoming_rate(content, override, schedule=None):
    """Shadow Shifter uses landed damage contacts from the same avoidance plan."""
    from .boss_schedule import encounter, plan
    from .factors import legacy_clamp_enabled
    if override is not None:
        return override
    if legacy_clamp_enabled():
        return 0
    if schedule is None:
        schedule = plan(encounter(content), round(content.fight_duration * 1000))
    if schedule is None:
        return 1
    rate = schedule.hits() / content.fight_duration
    content.notes.append(f"Shadow Shifter estimates {rate:.2f} damaging contacts/s after avoidance.")
    return rate
