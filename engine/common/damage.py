"""Damage-pipeline pieces that are identical across classes (damage reduction, crit/min-max averaging, attack speed)."""
from ..data import mage_rules as MR


def attack_value(flat_attack, attack_pct):
    """ATTACK = Flat ATTACK x (1 + ATTACK%/100) (Inputs!B31)."""
    return flat_attack * (1 + attack_pct / 100)


MAX_DEF_PEN = 99.9  # 999 per thousand


def effective_defense(monster_defense, def_pen):
    """Resolve ordinary pierce from percent. Preserve fractional estimates until the final truncation."""
    if monster_defense <= 0:
        return 0
    pierce = min(MAX_DEF_PEN, max(0, def_pen)) * 10
    raw = monster_defense * (1000 - pierce) / 1000
    # Composed percentages can put a mathematically integral result just below its boundary.
    return max(1, int(round(raw, 9)))


def defense_reduction(monster_defense, def_pen, *, ignore_defense=False):
    """Return the surviving damage fraction. Explicit bypass is independent of penetration."""
    if ignore_defense or monster_defense <= 0:
        return 1.0
    return 5000 / (6000 + effective_defense(monster_defense, def_pen))


def crit_probability(rate):
    """Critical chance truncated to per mille (compared with a 0-999 roll), capped at 100 %.  Enemy Critical Resistance is not modelled (PvP only: owner, 2026-12-16)."""
    return max(0, min(1000, int(round(rate * 10, 9)))) / 1000


def expected_hit(base_hit, min_damage, max_damage, crit_rate, crit_damage):
    """Expected damage of one hit: min/max damage spread averaged, then crit (rate capped at 100%) averaged in."""
    non_crit_min = base_hit * min(min_damage, max_damage) / 100
    non_crit_max = base_hit * max_damage / 100
    non_crit_avg = (non_crit_min + non_crit_max) / 2
    crit_avg = non_crit_avg * (1 + crit_damage / 100)
    cr = crit_probability(crit_rate)
    return non_crit_avg * (1 - cr) + crit_avg * cr


def actions_per_second(attack_speed_base, as_bonus):
    """Actions per second from base Attack Speed% and the live Attack-Speed buff bonus (150% combined cap)."""
    return 1 + min(150, 150 * (1 - (1 - attack_speed_base / 150) * (1 - as_bonus / 150))) / 100


def q_roll(chance, n_enemies):
    """Probability that at least one of ``n_enemies`` independent rolls of ``chance`` succeeds (proc chances roll once per attack
    per enemy hit, user 2026-11-04); with an ICD only 'at least one success' matters."""
    return 1 - (1 - chance) ** n_enemies


def mage_stack_bonus(level, stacks, attribute_pct):
    """Separate general and matching-element damage fields, returned as a combined percent."""
    per_stack = next((pct for from_level, pct in MR.PER_STACK if level >= from_level), 0)
    matching = attribute_pct if level >= MR.MATCHING_ELEMENT_LEVEL else 0
    return 100 * ((1 + per_stack * stacks / 100) * (1 + matching * stacks / 100) - 1)
