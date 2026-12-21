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
    checked. Measured traces override provisional estimates.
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


# Provisional MaxHp * tier / 1000 from Research/boss-stats.csv.
ESTIMATED_HP = {31: 2.70310068082824e16, 44: 2.38038515691324e21}


def estimate(model, inputs):
    """Estimate pre-dispel pools using a dry rotation with the same decisions."""
    from .factors import legacy_clamp_enabled
    ct = model.content
    if (ct.content_type != "Chapter Boss" or ct.chapter not in SHIELDS or legacy_clamp_enabled()
            or "timeline_shield" in inputs or hasattr(ct.timeline, "shield_durations")
            or not {"flaming_lava", "peach_tree"}.intersection(model.art_effects.equipped)):
        return
    # Chapter Boss finales have no normal phase. The dry rotation assumes
    # all pre-dispel damage hits the shield from battle time zero.
    # Pin the already selected potion and hold plan. timeline_shield also stops recursion.
    probe = type(model)(dict(inputs, timeline_shield=0, _probe=True, typed_includes_artifacts=False))
    end = ct.timeline.duration
    multiplier = 1 + model.art_effects.rows["flaming_lava"] * .075
    remainder = probe.total_dps
    lines = []
    for _, samples, (boss, _) in probe.probe["rows"].values():
        mass = sum(w for _, w in samples)
        if mass > 0 and boss > 0:
            remainder -= boss
            scale = boss * end / 1000 * multiplier / mass
            lines.extend((at, w * scale) for at, w in samples if w > 0)
    # Spread untimed passives and companion damage in 100 ms intervals.
    if remainder > 0:
        lines.extend((at, remainder * multiplier / 10) for at in range(99, end, 100))
    trace = ShieldTrace(ct.chapter, ESTIMATED_HP[ct.chapter], tuple(sorted(lines)))
    ct.timeline.shield_durations = trace.durations(end)
    times = ", ".join(f"{ms / 1000:g}s" for ms in ct.timeline.shield_durations)
    ct.notes.append(f"Estimated shield lifetimes before dispel ({times}) use provisional boss HP and simulated damage.")
