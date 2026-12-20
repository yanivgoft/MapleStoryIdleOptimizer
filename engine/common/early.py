"""Basic attack replacements before job four. Preserve the stable ledger row key."""
from dataclasses import dataclass

from . import factors


@dataclass(frozen=True)
class Basic:
    name: str
    coefficient: float
    hits: int
    targets: int


def resolve(job, level, levels):
    if level >= 100 or factors.legacy_clamp_enabled():
        return None
    from .timeline import PLAYERS
    cast = next((a for a in reversed(PLAYERS[job]) if a["basic"] and a["unlock"] <= level), None)
    if not cast:
        return None
    # GetDamageR on NN1010 / NN2010 / NN3010 (Night Walker projectile children).
    tier = cast["job"]
    base, hits, targets = {1: (260, 2, 3), 2: (400, 3, 5), 3: (800, 5, 6)}[tier]
    if (tier == 1 and job in ("fp_mage", "bishop", "ice_lightning_mage")) or (tier == 2 and job == "night_lord"):
        targets = 1
    coefficient = factors.operation_value(base, levels.input_level(tier), 21) / 10
    return Basic(cast["name"], coefficient, hits, targets)
