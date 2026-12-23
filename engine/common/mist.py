"""Breakthrough Mist Eruption. The trigger is shared, fire limits belong to fields."""
from collections import defaultdict
from dataclasses import dataclass

from ..data.fp_mage import MIST_ERUPTION as RULE


@dataclass(eq=False)
class Field:
    start: int
    x: float
    remaining: int

    def contains(self, x):
        return abs(x - self.x) <= RULE["radius"]


class Mist:
    key = RULE["row"]
    radius = RULE["radius"]

    def __init__(self, level, starts, damage):
        self.starts = tuple(starts)
        self.damage = damage
        self.capacity = 2 if level >= 118 else 1
        self.limit, self.cooldown = (3, 3000) if level >= 108 else (2, 4000)
        self.ready = 0
        self.fields = []
        self.pending = defaultdict(list)

    def place(self, at, x, schedule):
        field = Field(at, x, self.limit)
        self.fields.append(field)
        self.fields = self.fields[-self.capacity:]
        fire = at + RULE["fire_ms"]
        self.pending[fire].append((field, False))
        schedule(fire)

    def deaths(self, at, positions, schedule):
        if at < self.ready:
            return
        active = [f for f in self.fields if at < f.start + RULE["duration"]]
        if not any(f.contains(x) for x in positions for f in active):
            return
        self.ready = at + self.cooldown
        fire = at + RULE["trigger_ms"]
        # FireProjectile selects all owned 54020 children, not only the
        # parent's rectangle that satisfied the death condition.
        for field in active:
            if field.remaining:
                self.pending[fire].append((field, True))
                schedule(fire)

    def fire(self, at, live, boss_x):
        for field, triggered in self.pending.pop(at, ()):
            if field not in self.fields or at >= field.start + RULE["duration"]:
                continue
            targets = [-1] if boss_x is not None and field.contains(boss_x) else []
            targets.extend(i for x, i in live if field.contains(x))
            # UpdateProjectileTicked skips the fire counter on an empty
            # target list. The earlier passive activation still spent its ICD.
            if not targets:
                continue
            if triggered:
                field.remaining -= 1
            yield at + RULE["reserve_ms"], targets[:RULE["targets"]]
