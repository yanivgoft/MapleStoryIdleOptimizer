"""Audit an ordinary direct hit with resolved percentages. Run python3 -m engine.hit_trace < hit.json."""
import json
import sys

from .common.damage import defense_reduction, crit_probability
from .common.factors import operation_value


# Hit avoidance per thousand for integer avoidance minus accuracy gaps from 0 through 100.
AVOID = (
    0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 114, 128, 141, 154, 167,
    179, 191, 203, 214, 225, 236, 246, 256, 266, 275, 284, 293, 302, 310, 318, 328,
    337, 346, 355, 364, 372, 380, 388, 396, 403, 412, 420, 428, 436, 444, 451, 458,
    465, 472, 479, 486, 493, 500, 507, 514, 520, 526, 532, 538, 544, 550, 556, 562,
    568, 574, 579, 584, 589, 594, 599, 604, 608, 612, 616, 620, 624, 628, 632, 636,
    639, 643, 647, 651, 654, 657, 660, 663, 666, 669, 672, 675, 678, 681, 684, 687,
    690, 693, 696, 698, 700,
)

def trace(attack, base, level=1, graph=0, *, defense=0, penetration=0, ignore_defense=False,
          attack_pct=0, attack_secondary=0, main_damage=0, source_power=0, damage_fields=(),
          target="boss", boss_power=0, normal_power=0, final=(), boss_final=0, normal_final=0,
          weakness=0, source_weakness=0, type_weakness=0, ignore_weakness=False,
          toughness=0, source_toughness=0, type_toughness=0, ignore_toughness=False,
          defense_power=0, supporter=False, supporter_damage=0, supporter_weakness=0,
          accuracy=0, avoidance=0, ignore_avoid=False, hit_roll=None,
          crit_rate=0, crit_resist=0, crit_damage=0, crit_mode="normal", crit_roll=None,
          variance=100, controlled=False, status_damage=0, servant_ratio=100):
    """Expected damage by default. Supply rolls in [0, 999] for one realization.

    base is the integer coefficient in tenths of a percent. Combine additive bonuses in each
    field before calling. Separate entries in damage_fields represent distinct multiplier groups.
    """
    if target not in ("boss", "normal", "arena") or crit_mode not in ("normal", "forced", "blocked"):
        raise ValueError("Unknown target or critical mode")
    if any(r is not None and (type(r) is not int or not 0 <= r <= 999) for r in (crit_roll, hit_roll)):
        raise ValueError("Rolls must be integer values from 0 through 999")
    if len(damage_fields) > 9 or graph not in range(24):
        raise ValueError("Use up to nine damage fields and graph 0–23")
    stages = []
    amount = attack

    def apply(name, multiplier):
        nonlocal amount
        amount *= multiplier
        stages.append(dict(stage=name, multiplier=multiplier, damage=amount))

    apply("Defense", defense_reduction(defense, penetration, ignore_defense=ignore_defense))
    apply("Weakness", 1 + ((0 if ignore_weakness else weakness) + source_weakness + type_weakness) / 100)
    if supporter:
        apply("Supporter weakness", 1 + supporter_weakness / 100)
    if not ignore_toughness:
        apply("Toughness", 1 - toughness / 100)
    apply("Source toughness", 1 - source_toughness / 100)
    apply("Type toughness", 1 - type_toughness / 100)
    apply("Defense power", 1 - defense_power / 100)
    apply("Attack power", 1 + attack_pct / 100)
    apply("Secondary attack power", 1 + attack_secondary / 100)
    if target != "arena":
        apply(target + " power", 1 + (boss_power if target == "boss" else normal_power) / 100)
    apply("Basic or skill power", 1 + source_power / 100)
    apply("Main damage", 1 + main_damage / 100)
    for i, value in enumerate(damage_fields, 1):
        apply(f"Damage field {i}", 1 + value / 100)
    if supporter:
        apply("Supporter damage", 1 + supporter_damage / 100)
    avoid = 0 if ignore_avoid else AVOID[min(100, max(0, int(avoidance - accuracy)))]
    apply("Hit", 1 - avoid / 1000 if hit_roll is None else int(hit_roll >= avoid))
    if hit_roll is not None and hit_roll < avoid:
        return stages
    probability = crit_probability(crit_rate, crit_resist)
    critical = probability if crit_roll is None else int(crit_roll < round(probability * 1000))
    if crit_mode != "normal":
        critical = int(crit_mode == "forced")
    apply("Critical", 1 + critical * crit_damage / 100)
    apply("Damage roll", variance / 100)
    if controlled:
        apply("Status damage", 1 + status_damage / 100)
    for i, value in enumerate(final, 1):
        apply(f"Final damage {i}", 1 + value / 100)
    if target != "arena":
        apply(target + " final", 1 + (boss_final if target == "boss" else normal_final) / 100)
    apply("Skill coefficient", operation_value(base, level, graph) / 1000)
    if servant_ratio != 100:
        apply("Servant", servant_ratio / 100)
    return stages


if __name__ == "__main__":
    print(json.dumps(trace(**json.load(sys.stdin)), indent=2))
