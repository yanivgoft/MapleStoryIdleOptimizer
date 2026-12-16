"""Compare artifact rank coefficients with decoded equip skills. Run with a rows directory."""
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine import artifacts

# Artifact ID, operation number and optimizer coefficient. '+' follows a child
# offset from the actual equip skill. Index 525 starts at 9052501.
FIELDS = """
301 1 charm_of_the_undead_attack_pct
303 1 shamaness_marble_buff_duration_increase_pct
304 1 contract_of_darkness_crit_rate
401 1 rainbow_snail_shell_crit_rate
401 2 rainbow_snail_shell_crit_damage
402 1 hexagon_necklace_damage
403 1 arwens_glass_shoes_summon_time_increase_pct
405 1 clear_spring_water_final_damage
406 1 athena_gloves_attack_speed
406 2 athena_gloves_max_damage_pct_of_attack_speed
501 1 chalice_final_damage
502 2 old_music_box_attack_pct
503 1 silver_pendant_enemy_dmg_taken
504 2 star_rock_boss_damage
505 1 book_of_ancient_crit_rate
505 2 book_of_ancient_crit_damage_pct_of_crit_rate
507 1 fire_flower_final_damage_per_target
508 1 soul_contract_cooldown_decrease_pct
509 1 lit_lamp_final_damage
510 1 soul_pouch_final_damage
512+1 1 icy_soul_rock_crit_damage
512+1 2 icy_soul_rock_crit_damage
513 2 flaming_lava_final_damage_debuffed
514+1 1 sayrams_necklace_normal_damage
514+1 2 sayrams_necklace_boss_damage
515 1 bottle_of_emotion_attack_pct
515 2 bottle_of_emotion_final_damage_per_3pct_as
516+1 1 peach_tree_enemy_dmg_taken
516+2 2 peach_tree_enemy_dmg_taken
517 1 candle_final_damage
517 2 candle_boss_damage
518+1 1 alliance_badge_attack_pct
519 1 horn_flute_final_damage
520 3 cursed_doll_final_damage
521 1 reindeer_spear_attack_pct
521 2 reindeer_spear_def_pen
522 1 secret_map_attack_pct
522 2 secret_map_final_damage
523 4 ring_of_cycles_skill_damage
523 5 ring_of_cycles_basic_attack_damage_per_point
523 6 ring_of_cycles_crit_rate
524 4 sealed_bottle_final_damage
524+1 1 sealed_bottle_normal_damage_per_kill
524+1 2 sealed_bottle_boss_damage_per_kill
525 1 shiny_watch_attack_pct
525+1 1 shiny_watch_companion_final_damage_per_stack
526 1 mummydogs_bandages_attack_pct
"""


def audit(rows):
    roots = {r["Index"]: r["EquipSkillIndices"] for r in json.loads((rows / "Artifact").read_text())}
    skills = {r["SkillIndex"]: r for r in json.loads((rows / "Skill").read_text())}
    for line in FIELDS.strip().splitlines():
        source, operation, key = line.split()
        item, _, offset = source.partition("+")
        for star, root in enumerate(roots[int(item)]):
            skill = root + int(offset or 0)
            expr = skills[skill]["Operations"][int(operation)]["Values"][-1]
            # GetFinalStatRatio puts the coefficient after the stat name.
            # Other conditional expressions use the first argument.
            match = re.search(r"(?:\(|;|\* |^)(\d+)", expr)
            raw = int(match.group(1))
            value = raw / (100 if key.endswith("_per_point") else 10)
            expected = artifacts.sv(key, star)
            yield item, star, skill, operation, key, value, round(expected, 6)


if __name__ == "__main__":
    records = list(audit(Path(sys.argv[1])))
    mismatches = [r for r in records if r[-1] != r[-2]]
    with (ROOT / "data/artifact-ranks.csv").open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(("item", "star", "skill", "operation", "coefficient", "decoded", "optimizer"))
        writer.writerows(records)
    print(len(records), "comparisons,", len(mismatches), "differences")
    for row in mismatches:
        print(*row)
    sys.exit(bool(mismatches))
