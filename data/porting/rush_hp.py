"""Generate Breakthrough wave HP and direct player areas from recovered tables."""
import csv
import json
from pathlib import Path
from pprint import pformat
import sys

root = Path(sys.argv[1])
def table(name):
    return json.loads((root / "work/rows" / name).read_text())

stats = {r["CreatureIndex"]: r["Stat"] for r in table("CreatureStat")}
tiers = {r["TierIndex"]: r["StatRatio"] for r in table("MonsterTier")}
waves = {}
bosses = {}
trials = {(d["ChapterIndex"], d["DungeonIndex"]) for d in table("Dungeon")
          if d.get("IsTrial") and 20 <= d["ChapterIndex"] <= 50
          and d["ClearCondition"][0]["Type"] == "RushDefence"}
families = {r["FamilyIndex"]: r for r in table("CampFamily")}
skills = {r["SkillIndex"]: r for r in table("Skill")}
camps = {}
defines = {r["BattleDefineCode"]: r for r in table("DungeonBattleDefine")}
if any(r["DungeonType"] in ("Campaign", "RushDefence", "Trial") for r in table("FixedStatByDungeonType")):
    raise ValueError("Review new fixed-stat dungeon scopes before regenerating HP")
for d in table("Dungeon"):
    if d.get("IsTrial") and (d["ChapterIndex"], d["DungeonIndex"]) in trials:
        stage = d["ChapterIndex"], d["DungeonIndex"]
        for code in ["DEFAULT", *d["BattleDefineCode"]]:
            if defines[code].get("MaxHpMultiplyRatio"):
                raise ValueError(f"Review MaxHpMultiplyRatio at {stage} in {code}")
        camps[stage] = d["OverrideFamilyIndex"]
        assert len(camps[stage]) == 21
        rule = d["ClearCondition"][0]
        assert rule["Values"] == ["1"] and rule["TimeLimitMs"] == [60000]
speeds = {stats[h["CreatureIndex"]]["RunSpeedMms"] for h in table("Hero")}
assert speeds == {2000}

with (root / "outputs/Balance/monster-content.csv").open() as stream:
    for row in csv.DictReader(stream):
        if row["content"] != "Campaign" or row["trial"] != "1":
            continue
        stage = int(row["chapter"]), int(row["dungeon"])
        if stage not in trials:
            continue
        camp = int(row["camp"])
        family = camps[stage][camp]["Value"]
        monster, = families[family]["Monster"]
        expected = (family, monster["CreatureIndex"], monster["TierIndex"], monster["SpawnCount"])
        if expected != tuple(int(row[k]) for k in ("family", "creature", "tier", "spawn_count")):
            raise ValueError(f"Camp export mismatch at {stage} camp {camp}")
        if monster.get("TierRatioGroupName") or any(row[k] for k in
                ("passive_skills", "active_skills", "dungeon_passives")):
            raise ValueError(f"Review possible HP overrides at {stage} camp {camp}")
        for skill in monster.get("ExtraSkill", ()):
            for op in skills[skill]["Operations"]:
                if op and (op["Type"] != "ModStat" or op["Values"][0] != "DebuffResist"):
                    raise ValueError(f"Review camp skill {skill} at {stage} camp {camp}")
        hp = stats[monster["CreatureIndex"]]["MaxHp"] * tiers[monster["TierIndex"]]["MaxHp"] / 1000
        at = int(row["init_ms"])
        if row["boss"] == "1":
            assert stage not in bosses and at == 19000 and int(row["spawn_count"]) == 1
            bosses[stage] = hp
            continue
        group = waves.setdefault(stage, {})
        assert at not in group
        group[at] = (int(row["spawn_count"]), hp)

assert waves.keys() == bosses.keys() == trials
# Each schedule has 19 triples. Store unique health values and their order.
patterns, stages = {}, {}
for stage, group in waves.items():
    assert sorted(group) == list(range(0, 19000, 1000))
    assert all(n == 3 for n, _ in group.values())
    values = [group[t][1] for t in sorted(group)]
    unique = sorted(set(values))
    pattern = ''.join(str(unique.index(h)) for h in values)
    stages[stage] = (patterns.setdefault(pattern, len(patterns)), *unique)

casts = json.loads(Path("web/src/lib/playerCasts.json").read_text())
ids = {a["id"] for job in casts.values() for a in job}
basics = {a["id"] for job in casts.values() for a in job if a["basic"]}
projectiles = {r["ProjectileIndex"]: r for r in table("SkillProjectile")}
locked = sorted(i for i in ids if i in skills and "CanMoveWhileUse" not in skills[i].get("TriggerFlag", ""))
passives = table("HeroSkill")
masteries = table("HeroSkillMastery")
speed_rules = {}
haste = {}
for job, kit in casts.items():
    active = {a["id"] for a in kit}
    owners = {r["CreatureIndex"] for r in passives if r["SkillIndex"] in active and r.get("JobStep", 0) > 0}
    assert len(owners) == 1, (job, owners)
    bonuses = []
    for entry in passives + masteries:
        if entry["CreatureIndex"] not in owners:
            continue
        for op in skills.get(entry.get("SkillIndex"), {}).get("Operations", []):
            if not op or op["Type"] != "ModStatR" or op.get("Values", [])[:1] != ["RunSpeedMms"]:
                continue
            if op.get("Flag") == "IsSticky" and op["TargetType"] == "Myself":
                unlock = entry.get("RequireCreatureLevel", entry.get("RequireLevel", 1))
                bonuses.append((unlock, entry.get("JobStep", 1), int(op["Values"][1]),
                                op.get("ValueLevelFactors", [0, 0])[1]))
    speed_rules[job] = bonuses
areas = {}
for row in skills.values():
    skill = row["SkillIndex"]
    if skill not in ids:
        continue
    for op in row.get("Operations", []):
        if (op and op["Type"] == "ModStatR" and op.get("TargetType") == "Myself"
                and op.get("Values", [])[:1] == ["RunSpeedMms"] and op.get("WatchOperationNo") == 1
                and (row["Operations"][1] or {}).get("Values", [None])[0] == "AttackSpeed"):
            haste[skill] = int(op["Values"][1]) / 1000
        if (op and op["Type"] == "GetDamageR" and (op.get("TargetType") == "Myself" or skill in basics)
                and op.get("RectAreaMm") and not op.get("AreaOffsetMm")):
            areas.setdefault(skill, tuple(map(int, op["RectAreaMm"][:2])))

# Instant basic projectiles select one launch target and apply their
# child damage rectangle to several victims. Do not use MaxTargetCount.
for skill in basics - areas.keys():
    projectile = projectiles.get(skill, {})
    if projectile.get("TickTimeMs") != ["0", "0"]:
        continue
    for child in projectile.get("SkillIndex", ()):
        for op in skills[child]["Operations"]:
            if (op and op["Type"] == "GetDamageR" and op.get("TargetType") == "ProjectilePosition"
                    and op.get("RectAreaMm")):
                areas[skill] = tuple(map(int, op["RectAreaMm"][:2]))

with Path("engine/data/rush_hp.py").open("w") as out:
    print('"""Generated by data/porting/rush_hp.py. HP per creature, horizontal areas in mm."""', file=out)
    for name, data in (("PATTERNS", tuple(patterns)), ("STAGES", stages), ("AREAS", areas), ("BOSS_HP", bosses), ("RUN_SPEED", speeds.pop()),
                       ("WALK_LOCKS", locked), ("RUN_PASSIVES", speed_rules), ("RUN_BUFFS", haste)):
        print(name, "=", pformat(data, width=120), file=out)
print(len(stages), len(patterns), len(areas))
