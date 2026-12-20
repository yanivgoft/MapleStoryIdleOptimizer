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
    events: tuple  # (time_ms, probability) pairs. Empty is a measured absence.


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
                changes[max(at + QUEUE, previous_end)] += mass * p
                changes[min(end, at + QUEUE + self.duration)] -= mass * p
            states = after
        self.times = sorted(changes)
        self.values = []
        total = live = 0.0
        for t in self.times:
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
                              (9500, 'Stun area starts'), (15000, 'Stun')):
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


def estimated_contacts(content):
    """Nominal grounded contact, before player avoidance or boss interruption."""
    from ..data.boss_cadence import APPLICATIONS
    end = round(content.fight_duration * 1000)
    if content.content_type == "Weapon Dungeon":
        ticks = weapon_contacts(5500, end)
    elif content.content_type == "World Boss":
        ticks = (at for at, _ in world_contacts(7450, end))
    elif content.content_type == "Chapter Boss" and 1 <= content.chapter <= 50:
        ticks = {at for first, period in APPLICATIONS.get(content.chapter, ())
                 for at in range(first, end, period)}
    else:
        return None
    return Applications(tuple((at, 1.) for at in sorted(ticks)))


def incoming_rate(content, override):
    """Shadow Shifter opportunities per second, one per damaging action."""
    from ..data.boss_cadence import ATTACKS
    from .factors import legacy_clamp_enabled
    if override is not None:
        return override
    key = {"Weapon Dungeon": "Weapon", "Enhancement Dungeon": "Enhancement",
           "Chapter Boss": f"Chapter {content.chapter}"}.get(content.content_type, content.content_type)
    if legacy_clamp_enabled():
        return 0  # frozen workbook treats a blank cell as zero
    if key not in ATTACKS:
        return 1
    rate = sum(at < content.fight_duration * 1000 for at in ATTACKS[key]) / content.fight_duration
    content.notes.append(f"Shadow Shifter estimates {rate:.2f} incoming hits/s, counting one contact per damaging boss action.")
    return rate
