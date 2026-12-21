"""Basic attack replacements before job four. Preserve the stable ledger row key."""
from dataclasses import dataclass

from . import factors


@dataclass(frozen=True)
class Basic:
    name: str
    coefficient: float
    hits: int
    targets: int
    damage: int
    boss_damage: int


# HeroSkillMastery main paths, 20 nodes per class. Each new attack
# replaces its predecessor, including the predecessor's mastery chain.
DAMAGE = {1: {12: 15, 19: 20, 26: 20},
          2: {32: 15, 42: 20, 52: 20},
          3: {62: 10, 66: 11, 76: 12, 80: 13, 88: 14, 92: 15}}
BOSS = {1: {}, 2: {47: 15}, 3: {71: 10, 84: 10}}


def unlocked_basic(job, level):
    from .timeline import PLAYERS
    return max((a for a in reversed(PLAYERS.get(job, ())) if a["basic"] and a["unlock"] <= level),
               key=lambda a: a["unlock"], default=None)


def resolve(job, level, levels):
    if level >= 100 or factors.legacy_clamp_enabled():
        return None
    cast = unlocked_basic(job, level)
    if not cast:
        return None
    # GetDamageR on NN1010 / NN2010 / NN3010 (Night Walker projectile children).
    tier = cast["job"]
    base, hits, targets = {1: (260, 2, 3), 2: (400, 3, 5), 3: (800, 5, 6)}[tier]
    # Explorer mage Energy Bolt and Night Lord Shuriken Burst include
    # one primary and an ExcludeTarget child hitting 2 or 4 others.
    targets += sum(level >= threshold for threshold in {1: (15, 22), 2: (37,), 3: ()}[tier])
    hits += int((tier == 2 and level >= 56) or (tier == 3 and level >= 96))
    coefficient = factors.operation_value(base, levels.input_level(tier), 21) / 10
    return Basic(cast["name"], coefficient, hits, targets,
                 factors.level_gated_sum(level, DAMAGE[tier]), factors.level_gated_sum(level, BOSS[tier]))
