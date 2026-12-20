"""Single-source CreateShieldByMaxHpR pools. All times are battle milliseconds."""
from dataclasses import dataclass
from math import isfinite

from ..data.timeline_rules import LAVA_SHIELD

# Chapter 31 skill 9107150 and chapter 44 skill 9108740.
SHIELDS = {31: ("removable", 100), 44: ("fixed", 250)}


@dataclass
class Pool:
    remaining: float

    def absorb(self, damage):
        """DamageShield.ApplyShield 0xb595e34. Return absorbed and health damage."""
        if damage < 0 or not isfinite(damage):
            raise ValueError("Expected a finite nonnegative damage line")
        absorbed = min(self.remaining, damage)
        self.remaining -= absorbed
        return absorbed, damage - absorbed


@dataclass(frozen=True)
class ShieldTrace:
    """Pre-dispel incoming final lines, including any applicable companion damage.

    Each pair is (time_ms, damage). The trace must match the exact build being
    checked. The app never guesses maximum HP from provisional tier estimates.
    """
    chapter: int
    maximum_hp: float
    lines: tuple

    def durations(self, end):
        if not isfinite(self.maximum_hp) or self.maximum_hp <= 0:
            raise ValueError("Expected a positive finite maximum HP")
        kind, ratio = SHIELDS[self.chapter]
        first, period = LAVA_SHIELD[kind]
        result = []
        hits = iter(self.lines)
        hit = next(hits, None)
        for start in range(first, end, period):
            pool = Pool(self.maximum_hp * ratio / 1000)
            stop = min(start + period, end)
            expiry = stop
            while hit is not None and hit[0] < stop:
                at, damage = hit
                if at >= start and pool.remaining > 0:
                    pool.absorb(damage)
                    if pool.remaining == 0:
                        # The breaking line sees a shield. The planner's finest
                        # timestamp is one millisecond, including tied lines.
                        expiry = at + 1
                hit = next(hits, None)
                if hit is not None and hit[0] < at:
                    raise ValueError("Shield damage must be chronological")
            result.append(expiry - start)
        return tuple(result)
