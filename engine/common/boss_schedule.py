"""Nominal action locks, damaging contacts and player debuffs, in battle ms."""
from ..data import timeline_rules as rules

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from ..data.boss_cadence import PATTERNS
from .music_box import COOLDOWN, QUEUE


@dataclass(frozen=True)
class Contact:
    at: int
    skill: int
    optional: bool
    damage: bool
    states: tuple


@dataclass(frozen=True)
class Plan:
    contacts: tuple
    triggers: tuple
    take: frozenset

    def landed(self, c):
        return not c.optional or (c.at, c.skill) in self.take

    def damage_times(self):
        return sorted(at for at, _ in {(c.at, c.skill) for c in self.contacts if c.damage and self.landed(c)})

    def hits(self):
        return len(self.damage_times())

    def report(self):
        return [dict(at_ms=c.at, skill=c.skill, damage=c.damage, states=c.states,
                     action=("take" if self.landed(c) else "avoid") if c.optional else "expected",
                     proc=c.at in self.triggers and bool(c.states) and self.landed(c))
                for c in self.contacts]


def encounter(content):
    mode = content.content_type
    if mode == "Chapter Boss":
        return f"Chapter {content.chapter:g}"
    return {"Weapon Dungeon": "Weapon", "Enhancement Dungeon": "Enhancement"}.get(mode, mode)


@lru_cache(maxsize=256)
def contacts(key, end):
    actions = PATTERNS[key]
    ready = [a[2] for a in actions]
    clock = 0
    events = defaultdict(set)
    # Keep the scripted chains on their own clocks. A filler cannot begin
    # if it would run through the next reserved cast.
    reserved = rules.RESERVED_BOSS_SKILLS
    while ready and clock < end:
        clock = max(clock, min(ready))
        next_script = min((ready[i] for i, a in enumerate(actions) if a[0] in reserved), default=end + 100000)
        available = [i for i, a in enumerate(actions) if ready[i] <= clock and
                     (a[0] in reserved or clock + a[4] <= next_script)]
        if not available:
            clock = next_script
            continue
        i = min(available, key=lambda i: (actions[i][0] not in reserved, actions[i][1], ready[i]))
        _, _, _, cooldown, lock, pattern = actions[i]
        for offset, skill, optional, damage, state in pattern:
            at = clock + offset
            if at < end:
                events[at, skill, optional].add(state if state else None)
        ready[i] = clock + cooldown
        clock += max(1, lock)
    return tuple(Contact(at, skill, optional, None in values, tuple(sorted(values - {None})))
                 for (at, skill, optional), values in sorted(events.items()))


def choose(events, end):
    """Trigger greedily: the first contact that can start the box, then the first
    one at or after the previous trigger plus the cooldown. Optional and
    mandatory contacts alike (a voluntary hit is never skipped for damage).
    Only one simultaneous contact is needed, a mandatory one before an optional.
    """
    candidates = {}
    for c in events:
        if c.states and c.at + QUEUE < end:
            prev = candidates.get(c.at)
            if prev is None or (c.optional, c.damage) < (prev.optional, prev.damage):
                candidates[c.at] = c
    triggers, take = [], []
    for c in candidates.values():
        if triggers and c.at < triggers[-1] + COOLDOWN:
            continue
        triggers.append(c.at)
        if c.optional:
            take.append((c.at, c.skill))
    return Plan(events, tuple(triggers), frozenset(take))


@lru_cache(maxsize=512)
def plan(key, end, box=False):
    """The boss's contacts of this encounter. ``box``: also pick the Old Music Box triggers."""
    if key not in PATTERNS:
        return None
    events = contacts(key, end)
    return choose(events, end) if box else Plan(events, (), frozenset())
