"""Offline Hero Dungeon thresholds. HP is reconstructed, not a live override."""
import argparse
import json
from pathlib import Path


def stages(root):
    def read(name):
        return json.loads((root / name).read_text())

    families = {x["FamilyIndex"]: x["Monster"] for x in read("CampFamily")}
    stats = {x["CreatureIndex"]: x["Stat"] for x in read("CreatureStat")}
    tiers = {x["TierIndex"]: x["StatRatio"] for x in read("MonsterTier")}
    skills = {x["SkillIndex"]: x for x in read("Skill")}
    actions = {(x["StateName"], x["StackCount"]): x["StatValue"] for x in read("StateAction")}
    assert skills[23]["TriggerType"] == "OnKill"
    assert [op["Values"] for op in skills[23]["Operations"][1:]] == [["Attack", "20"], ["RunSpeedMms", "10"]]
    assert skills[21]["TriggerType"] == "OnDie"
    assert [(op["State"], op["AddStateCount"], op["DurationMs"]) for op in skills[21]["Operations"][1:]] == [
        ("AttackUp", "5", 60000), ("AttackSpeedUp", "5", 60000)]
    assert all(actions[name, 5] == 350 for name in ("AttackUp", "AttackSpeedUp"))
    result = {}
    for row in read("Dungeon"):
        if row["ChapterIndex"] != 1004:
            continue
        assert row["DungeonPassiveSkillIndices"] == [23] and row["BossSpawnTimerMs"] == 30000
        assert row["ClearCondition"] == [dict(Type="KillBoss", Values=["1"], TimeLimitMs=[50000])]
        targets = {}
        for camp in row["OverrideFamilyIndex"]:
            if not camp:
                continue
            mob, = families[camp["Value"]]
            cid = mob["CreatureIndex"]
            if cid in (100010, 100040, 100080):
                assert not mob.get("ExtraSkill") and not mob.get("IsBoss")
            if cid == 100060:
                assert 21 in mob["ExtraSkill"] and not mob.get("IsBoss")
            base, ratio = stats[cid], tiers[mob["TierIndex"]]
            hp, defense = (base[key] * ratio[key] / 1000 for key in ("MaxHp", "Defence"))
            value = hp, defense, mob["SpawnCount"]
            assert targets.setdefault(cid, value) == value
        assert set(targets) == {100010, 100040, 100080, 100050, 100060, 100090}
        result[row["DungeonIndex"]] = targets
    return result


def break_even(attack_pool, lost_kills, speed_gain, per_kill=2):
    """Max fraction of baseline boss damage tradable for the side buff.

    attack_pool includes 100 and the farm route's additive Attack bonuses.
    speed_gain is measured rotation gain in percent, not attack speed.
    lost_kills counts net credited kills, including the side kill if credited.
    """
    if attack_pool <= 0 or speed_gain <= -100 or attack_pool + 35 <= per_kill * lost_kills:
        raise ValueError("Invalid route factors")
    ratio = (attack_pool + 35 - per_kill * lost_kills) / attack_pool
    return 1 - 1 / (ratio * (1 + speed_gain / 100))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("stage", type=int)
    args = parser.parse_args()
    table = stages(args.rows)[args.stage]
    print("creature  group  HP each  defense  required focused DPS")
    for cid in (100010, 100040, 100080, 100060, 100090):
        hp, defense, count = table[cid]
        print(cid, count, f"{hp:,.0f}", defense, f"{hp / (20 if cid == 100090 else 30):,.0f}")
