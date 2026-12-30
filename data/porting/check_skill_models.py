"""Compare player and companion casts and selected operations to decoded client rows.

Run python3 data/porting/check_skill_models.py ROWS from the repository.
Timestamps are before speed modifiers. Operation selectors are checked separately.
"""
import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.factors import get_factor
from engine.common.timeline import EFFECTS, ALLIES, FACTORS, PLAYERS
from engine.data import timeline_rules, ice_lightning_mage, bishop, night_lord, shadower
from engine.common.impact import impact_time, DIRECT_QUEUES, TARGET_BOUND


def check(path):
    def read(name):
        return json.loads((path / name).read_text())

    def same(label, actual, expected):
        if actual != expected:
            raise ValueError(f"{label}: model {actual!r}, client {expected!r}")

    raw = {r["SkillIndex"]: r for r in read("Skill")}
    projectiles = {r["ProjectileIndex"]: r for r in read("SkillProjectile")}
    active = {(r["CreatureIndex"], r["SkillIndex"]): r for r in read("HeroSkill")
              if r["HeroSkillType"] == "ActiveSkill"}
    for kind, kits in (("player", PLAYERS), ("companion", ALLIES)):
        for job, kit in kits.items():
            creature = next(c["id"] // 10000 for c in kit if c.get("basic")) if kind == "player" else None
            for cast in kit:
                sid = cast["id"]
                src = raw[sid]
                label = f"{job} {sid}"
                releases = [int(x.split("[")[0]) for x in src.get("TickTimeMs", ())]
                same(label + " releases", cast["events"], releases)
                same(label + " duration", cast["duration"], int(src.get("DurationTimeMs", 1)))
                same(label + " cooldown", cast["cd"], int(src.get("CoolTimeMs", 0)))
                if creature is None:
                    continue
                same(label + " mp", cast["mp"], src.get("Mp", 0))
                hero = active.pop((creature, sid), None)
                if hero is not None:
                    same(label + " unlock", cast["unlock"], hero.get("RequireLevel", 1))
                    same(label + " job", cast["job"], hero.get("JobStep", 0))
                    same(label + " fixed MP", cast["fixed"], bool(hero.get("DisableSkillLevel")))
        print(kind, len(kits), "kits,", sum(map(len, kits.values())), "casts")
    same("unscheduled manual selector", set(active), {(15, 153040)})
    same("spirit selection", "NoAutoUse" in raw[153040]["TriggerFlag"], True)
    levels = read("SkillLevelFactor")
    same("MP curve length", len(FACTORS), len(levels))
    for row in levels:
        level = row["Level"]
        same(f"MP level {level}", FACTORS[level - 1], int(row["Factor"][20]))
        for graph, v in enumerate(row["Factor"]):
            same(f"factor {graph} level {level}", get_factor(level, graph), int(v))

    for sid in TARGET_BOUND:
        source = raw[sid]
        same(f"{sid} retained target", (source["SkillTargetType"], source["TargetCount"],
             bool(source.get("RetargetOnFire")), bool(source.get("RetargetOnDead"))),
             ("TriggerTarget" if sid in (44031, 54031, 114031, 124031) else "Enemy", "1", False, False))

    for key, sid in DIRECT_QUEUES:
        delay = impact_time(key, sid, 0)
        assert delay >= 100 and delay % 100 == 0
        same(f"{sid} direct queue", [op.get("QueueDelayMs") for op in raw[sid]["Operations"]
                                     if op and op["Type"] == "GetDamageR" and op.get("QueueDelayMs")], [[delay]])

    for sid, op, key, data in ((44030, 1, "BLIZZARD", ice_lightning_mage),
                               (64020, 3, "ANGEL_RAY_BOSS_PROC", bishop)):
        source = raw[sid]
        damage = source["Operations"][op]
        row = data.SKILL_TEMPLATES[key]
        same(key + " lines", row["hits"], len(source["TickTimeMs"]) * int(damage["Values"][2]))
        same(key + " coefficient", row["base"], int(damage["Values"][0]))
        same(key + " queue", impact_time(key, sid, 0), damage.get("DelayMs") or damage["QueueDelayMs"][0])

    for sid, data in ((94070, night_lord), (104070, shadower)):
        source = raw[sid]
        same(f"{sid} chance", data.SHADOW_SHIFTER["chance"], int(source["TriggerRatio"]) / 1000)
        same(f"{sid} lock", data.SHADOW_SHIFTER["icd"] * 1000, int(source["CoolTimeMs"]))
    for sid, delay in timeline_rules.BASIC_IMPACT_DELAY.items():
        damage = raw[sid]["Operations"][1]
        if sid in timeline_rules.BASIC_QUEUE_MS:
            same(f"{sid} basic queue", [delay], damage["QueueDelayMs"])
        else:
            same(f"{sid} basic reservation", delay, damage["DelayMs"])
    follow = raw[114020]["Operations"][2]
    same("Octopunch reserved boss hit", (follow["TargetType"], follow["ParentOperationNo"], follow["EnableCondition"],
         follow["DelayMs"], follow["Values"][2]),
         ("Parent", 1, "$CreatureIsBoss(TargetCreature) == 1", timeline_rules.BOSS_FOLLOWUP_MS[114020], "2"))
    pierce = raw[164040]["Operations"][4]
    same("Impaling Rays delay", impact_time("IMPALING_RAYS_PIERCE", 164040, 0), pierce["DelayMs"])
    mastery = read("HeroSkillMastery")
    # Check the actual schedule at unlock, including buffs absent from DPS rows.
    from engine.common.timeline import player_actions
    jobs = {cast["id"]: job for job in PLAYERS for cast in player_actions(job, dict(level=150))}
    checked = set()
    for gate in mastery:
        for op in raw.get(gate.get("SkillIndex"), {}).get("Operations") or ():
            if not op or op.get("Type") != "ModSkillR":
                continue
            values = op.get("Values", [])
            if values[1:3] != ["0", "SkillCoolTimeMs"]:
                continue
            skill = int(values[0])
            if skill not in jobs:
                continue
            level = gate["RequireCreatureLevel"]
            actions = player_actions(jobs[skill], dict(level=level))
            cd = next((a["cd"] for a in actions if a["id"] == skill), None)
            expected = int(raw[skill]["CoolTimeMs"]) * (1000 + int(values[3])) // 1000
            same(f"{skill} cooldown at {level}", cd, expected)
            checked.add(skill)
    print(f"{len(checked)} scheduled skills checked for percentage cooldown mastery.")
    for op in raw[143030]["Operations"][1:]:
        same("Flower speed scaling", "SyncQueueDelayBySkillSpeed" in op["Flag"], True)
        same("Flower queue", timeline_rules.SYNC_QUEUE[143030], op["QueueDelayMs"][0])
    for sid, key in ((43030, "THUNDER_SPHERE"), (44020, "FREEZING_BREATH"),
                     (44040, "FROZEN_ORB"), (44060, "ELQUINES")):
        field = projectiles[sid]
        row = ice_lightning_mage.SKILL_TEMPLATES[key]
        same(key + " duration", row["window"] * 1000, field["DurationTimeMs"])
        interval = int(field["TickTimeMs"][0])
        same(key + " interval", round((row["icd"][0] if isinstance(row["icd"], tuple) else row["icd"]) * 1000), interval)
        targets = ice_lightning_mage.NORMAL_MONSTER_TARGETS.get(key, ice_lightning_mage.ELQUINES_TARGETS[0])
        same(key + " targets", targets, field["MaxTargetCount"])
        child = raw[field["SkillIndex"][0]]["Operations"][1]
        same(key + " child delay", timeline_rules.PERSISTENT_DELAY_MS.get(key, 0), child.get("QueueDelayMs", [0])[0])
    from engine.data import (buccaneer, corsair, bowmaster, marksman, fp_mage,
                             hero, paladin, dark_knight, night_walker, wind_archer, blaze_wizard, dawn_warrior)
    for skill in (154072, 154074):
        op = raw[skill]["Operations"][1]
        same(f"{skill} delay", blaze_wizard.FOX_DAMAGE_DELAY_MS, op["DelayMs"])
        same(f"{skill} travel", blaze_wizard.FOX_TRAVEL_MS_PER_M, op["DistanceDelayMs"])
    same("Fox queues", blaze_wizard.FOX_STRIKE_OFFSETS,
         tuple(op["QueueDelayMs"][0] for op in raw[154071]["Operations"][1:]
               if op["Values"] == ["154074"]))
    base, _, upgraded = blaze_wizard.FOX_TOWERING_STRIKE_HITS
    same("Fox lines", base, int(raw[154074]["Operations"][1]["Values"][2]))
    same("Fox mastery", ["154074", "1", "Value", str(upgraded - base), "2"],
         raw[150295]["Operations"][2]["Values"])
    # Map each non-basic passive separately, including hits folded into a parent.
    passive = {
        12070: hero.FINAL_ATTACK, 22070: paladin.FINAL_ATTACK,
        32080: dark_knight.FINAL_ATTACK, 34062: dark_knight.DAMAGE_SKILLS["REVENGE_OF_THE_EVIL_EYE"],
        44031: ice_lightning_mage.SKILL_TEMPLATES["BLIZZARD_FINAL_ATTACK"],
        54031: dict(mastery=fp_mage.METEOR_MASTERY), 63051: bishop.TRIUMPH_FEATHER,
        72030: bowmaster.DAMAGE_SKILLS["QUIVER_CARTRIDGE"], 72070: bowmaster.DAMAGE_SKILLS["FINAL_ATTACK_BOW"],
        73020: bowmaster.DAMAGE_SKILLS["FLASH_MIRAGE"], 82060: marksman.FINAL_ATTACK_CROSSBOW,
        84022: marksman.DAMAGE_SKILLS["SNIPE"], 84050: marksman.BOLT_SURPLUS,
        92041: night_lord.DAMAGE_SKILLS["MARK_OF_ASSASSIN"], 93031: night_lord.SHADOW_PARTNER,
        94080: night_lord.TOXIC_VENOM, 103051: shadower.SHADOW_PARTNER,
        104051: shadower.DAMAGE_SKILLS["BLOOD_MONEY"], 104080: shadower.TOXIC_VENOM,
        114080: buccaneer.DAMAGE_SKILLS["SEA_SERPENTS_RAGE"], 114031: buccaneer.NAUTILUS_FINAL_ATTACK,
        124031: corsair.NAUTILUS_FA, 124090: corsair.MAJESTIC_PRESENCE,
        131033: night_walker.MARK, 144041: wind_archer.STORM_BRINGER_RULES,
        152081: blaze_wizard.ORBITAL_EXPLOSION,
    }
    bonuses = {}
    for node in mastery:
        for op in raw.get(node.get("SkillIndex"), {}).get("Operations", []):
            values = (op or {}).get("Values", [])
            if len(values) < 4 or values[2] != "GiveDamagePower1":
                continue
            sid = int(values[0])
            row = raw[sid]
            if not (row.get("IsPassiveSkill") or row.get("TriggerType")):
                continue
            if sid in (41011, 51011, 61011, 92011):  # early basic attacks
                continue
            bonuses.setdefault(sid, {})[node["RequireCreatureLevel"]] = int(values[3]) / 10
    same("passive mastery coverage", sorted(passive), sorted(bonuses))
    for sid, spec in passive.items():
        bonus = spec.get("mastery", spec.get("gated"))
        same(f"{sid} passive mastery", dict([bonus]) if isinstance(bonus, tuple) else bonus, bonuses[sid])
    print(len(passive), "non-basic passive damage mastery schedules match.")
    # Smoke test the production path. Some bonuses feed basics, a shared
    # multiplier or a folded hit, so there is no universal standalone row.
    from unittest.mock import patch
    jobs = (None, hero, paladin, dark_knight, ice_lightning_mage, fp_mage,
            bishop, bowmaster, marksman, night_lord, shadower, buccaneer,
            corsair, night_walker, wind_archer, blaze_wizard)
    for sid, spec in passive.items():
        job = jobs[sid // 10000].__name__.split(".")[-1]
        module = importlib.import_module("engine.classes." + job)
        inputs = dict(module.defaults("World Boss"), level=150, timeline_mode="Timeline",
                      timeline_hold=(), _no_sweet_spot=True)
        full = module.model(inputs).total_dps
        bonus = spec.get("mastery", spec.get("gated"))
        remove = (patch.dict(spec, mastery=(bonus[0], 0)) if isinstance(bonus, tuple)
                  else patch.dict(bonus, clear=True))
        with remove:
            without = module.model(inputs).total_dps
        if not full > without:
            raise ValueError(f"{job} {sid}: no positive mastery effect ({full} vs {without})")
    print(len(passive), "mastery removals reduced level-150 World Boss DPS.")
    unlocks = {row["SkillIndex"]: row["RequireLevel"] for row in read("HeroSkill") if "RequireLevel" in row}
    def changes(sid):
        return [(node["RequireCreatureLevel"], effect["Values"]) for node in mastery
                for effect in raw.get(node.get("SkillIndex"), {}).get("Operations", [])
                if effect and effect.get("Values", [])[:1] == [str(sid)]]

    mark = night_walker.MARK
    macros = {r["MacroName"]: r["MacroCondition"] for r in read("ExpressionMacro")}
    same("Mark target ratio", macros["Element_Darkness_Ratio"],
         "#if( $CreatureIsBoss(TargetCreature) ; {0} ; ({0} * 2) )")
    same("Mark normal multiplier", mark["chance_normal_mult"], (night_walker.MARK_TIERS[-1][0], 2))
    same("Mark stack count", macros["Element_Darkness_Dot"],
         "( $CreatureStateCountByFiredCreature(TargetCreature;Element_Darkness_Mark) * {0} )")
    for sid in (131031, 131032, 131033):
        row = raw[sid]
        ratio = str(int(mark["chance"] * 10))
        if sid == 131033:
            ratio = f"#Element_Darkness_Ratio({ratio})"
        same(f"{sid} attack roll", (row["TriggerType"], row["TriggerRatio"], row["SkillTargetType"]),
             ("OnAttack", ratio, "TriggerTarget"))
        state, gate, dot = row["Operations"][1:4]
        same(f"{sid} mark and shared tick", (state["DurationMs"], dot["TickTimeMs"], dot["ParentOperationNo"],
             gate["EnableCondition"]), (mark["duration"] * 1000, mark["tick"] * 1000, 2,
             "$CreatureStateCountByFiredCreature(TargetCreature;Element_Darkness_Dot) == 0"))

    for sid, (graph, step) in timeline_rules.WEAKNESS_LEVELS.items():
        op = raw[sid]["Operations"][2]
        value, duration = EFFECTS[sid]["Weakness"]
        same(f"{sid} Weakness graph", (op["Values"], op["ValueLevelFactors"], op["DurationMs"],
             op["ParentOperationNo"]), (["Weakness", str(int(value * 10))], [1, graph], duration, 1))
        same(f"{sid} job step", step, dawn_warrior.TRUE_SIGHT_TAKEN["step"])

    for sid, (_, level, growth) in timeline_rules.MASTERED_BUFFS.items():
        op = raw[sid]["Operations"][1]
        stat, = EFFECTS[sid]
        amount, duration = EFFECTS[sid][stat]
        same(f"{sid} buff", (op["Values"], op["ValueLevelFactors"], op["DurationMs"]),
             ([stat, str(int(amount * 10))], [1, 21], duration))
        same(f"{sid} duration mastery", [(lv, int(v[3])) for lv, v in changes(sid)
             if v[2:3] == ["DurationMs"]], [(level, growth)])

    for sid, (delay, scaled) in timeline_rules.ATTACK_QUEUES.items():
        op = raw[sid]["Operations"][1]
        same(f"{sid} Attack queue", (op["QueueDelayMs"], "SyncQueueDelayBySkillSpeed" in op.get("Flag", "")),
             ([delay], scaled))

    for sid, delay in timeline_rules.START_DELAY.items():
        same(f"{sid} self reservation", {op["DelayMs"] for op in raw[sid]["Operations"]
             if op and op["Type"].startswith("ModStat") and op.get("DelayMs")}, {delay})

    states = {s["StateName"]: s for s in read("State")}
    for sid, (level, key) in timeline_rules.HIT_EFFECTS.items():
        operations = raw[sid]["Operations"]
        (index, op), = [(i, op) for i, op in enumerate(operations)
                        if op and op.get("Values", [])[:1] == ["Weakness"]]
        pct, duration = EFFECTS[sid]["Weakness"]
        same(f"{sid} Weakness", (op["Flag"], op["TargetType"], int(op["Values"][1]), op["DurationMs"]),
             ("Disabled", "Parent", pct * 10, duration))
        same(f"{sid} Weakness cap", states[op["State"]]["MaxStack"], timeline_rules.WEAKNESS_STACKS.get(sid, 1))
        parent = operations[op["ParentOperationNo"]]
        delay = parent.get("DelayMs") or parent.get("QueueDelayMs", [0])[0]
        same(f"{sid} parent", (parent["Type"], delay), ("GetDamageR", impact_time(key, sid, 0) if key else 0))
        same(f"{sid} mastery gate", [lv for lv, v in changes(sid) if v[1:] == [str(index)]], [level])

    rapid, presence = raw[124040], raw[124090]
    same("Rapid Fire shots", list(map(int, rapid["TickTimeMs"])), list(range(400, 1301, 150)))
    same("Rapid Fire travel", timeline_rules.PER_METRE[124040], rapid["Operations"][1]["DistanceDelayMs"])
    same("Majestic Presence eligibility", (presence["TriggerType"], presence["TriggerCondition"]),
         ("OnAttack", "$Trigger.DamageFlag & DamageFlag.BaseAttack || $Trigger.SkillIndex == 124020 || $Trigger.SkillIndex == 124040"))
    same("Majestic Presence roll", (int(presence["TriggerRatio"]), int(presence["CoolTimeMs"])),
         (corsair.MAJESTIC_PRESENCE["chance"] * 1000, corsair.MAJESTIC_PRESENCE["icd"] * 1000))

    judgment = raw[24070]
    projectile = judgment["Operations"][2]
    same("Judgment activation", (judgment["TriggerType"], judgment["TriggerCondition"],
         states["DivineJudgement"]["MaxStack"], projectile["EnableCondition"]),
         ("OnActiveSkill", "$Trigger.IsBaseAttack == 1", 10,
          "$CreatureStateCount(FiredCreature;DivineJudgement) == 10"))
    same("Judgment delays", (projectile["DelayMs"], raw[24071]["Operations"][1]["DelayMs"]), (500, 200))
    # Sea Serpent checks basic hits, not every damage line of Hook Bomber.
    trigger = raw[112030]
    same("Burst source", (trigger["TriggerType"], trigger["TriggerCondition"]),
         ("OnAttack", "$Trigger.DamageFlag & DamageFlag.BaseAttack"))
    cooldown, cuts = buccaneer.SSB_COOLDOWN
    same("Burst cooldown", int(trigger["CoolTimeMs"]), cooldown * 1000)
    same("Burst reuse", sorted((lv, -int(v[3]) / 1000) for lv, v in changes(112030)
                               if v[2:3] == ["SkillCoolTimeMs"]), list(cuts))
    same("Starting stones", (raw[110135]["TriggerType"], states["SerpentStone"]["MaxStack"],
         [op["Values"] for op in raw[110135]["Operations"][1:]]), ("OnWaveStart", 5, [["113032"]] * 5))
    same("Stone mastery levels", sorted(node["RequireCreatureLevel"] for node in mastery
         if node.get("SkillIndex") in (110135, 110215)), [68, 104])
    same("Second stone", raw[110215]["Operations"][1]["Values"], ["112031", "5"])
    same("Stone awards", [op["Values"] for op in raw[112031]["Operations"][4:6]], [["113032"]] * 2)
    same("Spend stones", raw[113030]["Operations"][2]["Values"], ["SerpentStone"])
    same("Assault queue", raw[113051]["Operations"][1]["QueueDelayMs"], [500])
    mode = raw[113030]["Operations"][1]
    stone = raw[113032]["Operations"][1]
    scale = buccaneer.SERPENT_SCALE
    same("Serpent Stone level source", raw[113032]["FollowLevelIndex"], 113030)
    for op, key in ((mode, "base"), (stone, "stone_base")):
        same("Serpent Scale " + key, (op["Values"], op["ValueLevelFactors"]),
             (["FinalDamage", str(scale[key])], [1, scale["fidx"]]))
    base, level, bonus = buccaneer.ASSAULT_DURATION
    same("Assault Mode duration", (mode["State"], mode["DurationMs"]), ("AssaultMode", base * 1000))
    same("Persistence mastery", [(lv, values) for lv, values in changes(113030) if "DurationMs" in values],
         [(level, ["113030", "1", "DurationMs", str(bonus * 1000)])])
    state = next(row for row in read("State") if row["StateName"] == "AssaultMode")
    same("Assault Mode state", (state["MaxStack"], state["StackRule"], bool(state.get("Buff"))),
         (1, "Override", False))

    for sid, toxic, data, weaken in ((93060, 94080, night_lord, night_lord.VENOM_WEAKEN),
                                      (103060, 104080, shadower, shadower.MONSTER_DMG_BONUS)):
        dot, weakness = raw[sid]["Operations"][1:3]
        same(f"{sid} poison", (data.VENOM["unlock"], data.VENOM["lifetime_ms"], 1000),
             (unlocks[sid], dot["DurationMs"], dot["TickTimeMs"]))
        same(f"{sid} linked weakness", (weakness["ParentOperationNo"], weakness["WatchOperationNo"],
                                        weakness["Values"]), (1, 1, ["Weakness", str(int(weaken[1] * 10))]))
        activation, = [level for level, values in changes(sid) if values[1:] == ["2"]]
        same(f"{sid} weakness unlock", weaken[0], activation)
        upgrade, = [(level, int(v[3])) for level, v in changes(sid) if v[2:3] == ["SkillTriggerRatio"]]
        base = int(raw[sid]["TriggerRatio"])
        same(f"{sid} Venom roll", data.VENOM["chance"], ((upgrade[0], (base + upgrade[1]) / 1000), (0, base / 1000)))
        same(f"{toxic} Toxic Venom roll", data.TOXIC_VENOM["chance"], int(raw[toxic]["TriggerRatio"]) / 1000)
    mark = raw[92040]
    spec = night_lord.DAMAGE_SKILLS["MARK_OF_ASSASSIN"]
    same("mark selection", ("RandomEnemy", night_lord.MARK_RANGE_MM),
         (mark["SkillTargetType"], mark["MaxRangeMm"][0]))
    increase, = [int(op["Values"][3]) for op in raw[94050]["Operations"]
                 if op and op.get("Values", [])[:3] == ["92040", "0", "SkillTargetCount"]]
    count = int(mark["TargetCount"])
    same("mark cap", spec["targets"], (count, unlocks[94050], count + increase))
    for level, values in changes(92040):
        initial = (mark["Operations"][1]["DurationMs"] if values[2] == "DurationMs"
                   else int(mark["TriggerTimeMs"][int(values[4])]))
        same("mark period and lifetime", spec["cooldown"], (initial / 1000, level, (initial + int(values[3])) / 1000))

    for sid, index, queue, reserve in ((24070, 2, [], 500), (142050, 1, [500], 0),
            (114080, 1, [buccaneer.RAGE_QUEUE_MS], buccaneer.RAGE_RESERVE_MS),
            (120255, 1, [], 200)):
        op = raw[sid]["Operations"][index]
        same(f"{sid} active trigger timing",
             (raw[sid]["TriggerType"], op.get("QueueDelayMs", []), op.get("DelayMs", 0)),
             ("OnActiveSkill", queue, reserve))
    crew = corsair.AHOY_FD_PROC
    grant = raw[120255]["Operations"][1]
    crew_level, = [r["RequireCreatureLevel"] for r in mastery if r.get("SkillIndex") == 120255]
    same("Crew Commandership grant",
         (crew_level, raw[120255]["TriggerCondition"], grant["Values"], grant["DurationMs"], grant["DelayMs"]),
         (crew["level"], f"$Trigger.SkillIndex == {crew['trigger']}", ["FinalDamage", str(crew["pct"] * 10)],
          crew["duration"] * 1000, crew["delay"]))
    # Meso rolls once per enemy contact, then the successful operation rolls Bloody Pocket.
    meso, blood = raw[103031], raw[104051]
    stacks = {row["StateName"]: row.get("MaxStack") for row in read("State")}
    same("pocket caps", (shadower.MESO_STACK_MAX, shadower.BLOOD_MONEY_STACK_MAX),
         (stacks["Meso"], stacks["BloodyPocket"]))
    same("Meso exclusions", meso["TriggerCondition"],
         "$Trigger.SkillIndex != 103030 && $Trigger.SkillIndex != 104051")
    same("Meso clock", ("OnAttack", shadower.MESO_LOCK_MS), (meso["TriggerType"], int(meso["CoolTimeMs"])))
    boost = raw[103080]["Operations"][1]["Values"]
    same("Meso mastery selector", boost[:3], ["103031", "0", "SkillTriggerRatio"])
    base = int(meso["TriggerRatio"])
    same("Meso chance", shadower.MESO_CHANCE, (base / 1000, unlocks[103080], (base + int(boost[3])) / 1000))
    same("Bloody Pocket enable", raw[104050]["Operations"][1]["Values"], ["103031", "3"])
    same("Bloody Pocket child", meso["Operations"][3]["Values"], ["104052"])
    same("Blood Money condition", blood["TriggerCondition"],
         "$Trigger.SkillIndex == 103030 && $CreatureStateCount(FiredCreature;BloodyPocket) > 0")
    same("Blood Money queue and reset", (blood["Operations"][1]["QueueDelayMs"], blood["Operations"][2]["DelayMs"]),
         ([shadower.BLOOD_MONEY_HIT_MS], shadower.BLOOD_MONEY_CLEAR_MS))
    same("Blood Money lines per victim", shadower.DAMAGE_SKILLS["BLOOD_MONEY"]["hits"],
         int(blood["Operations"][1]["Values"][2]))
    same("Blood Money victim count", blood["Operations"][1]["MaxHitCount"],
         "$CreatureStateCount(FiredCreature;BloodyPocket)")
    clear = blood["Operations"][2]
    same("Blood Money cleared state", (clear["Type"], clear["Values"]), ("ClearState", ["BloodyPocket"]))
    same("Blood Money scaling", sorted(shadower.BLOOD_MONEY_TARGET_MULT),
         sorted((lvl, int(v[3].split("*")[-1])) for lvl, v in changes(104051) if v[2:3] == ["MaxHitCount"]))
    explosion = raw[103030]
    count = "$CreatureStateCount(FiredCreature;Meso)"
    same("Meso target snapshot", (explosion["TriggerCondition"], explosion["TargetCount"],
         bool(explosion.get("RetargetOnFire")), bool(explosion.get("RetargetOnDead"))),
         (count + " > 0", count, False, False))
    impact = explosion["Operations"][1]
    same("Meso direct damage without separate area or flags",
         (impact["Type"], sorted(k for k, v in impact.items() if v and k not in
          ("Type", "Values", "ValueLevelFactors"))), ("GetDamageR", []))
    clear = explosion["Operations"][2]
    same("Meso clear at fire", (explosion["TickTimeMs"], clear["Type"], clear["TargetType"],
         clear["Values"], clear.get("DelayMs", 0), clear.get("QueueDelayMs", [])),
         (["600"], "ClearState", "Myself", ["Meso"], 0, []))
    same("Meso range", raw[103030]["MaxRangeMm"][:2], [4000, 4000])
    same("Blood Money range", blood["Operations"][1]["RectAreaMm"][:2], ["4000", "4000"])
    for sid, name in ((103020, "PHASE_DASH"), (104030, "SUDDEN_RAID_BURST")):
        same(name + " cap", shadower.DAMAGE_SKILLS[name]["targets"], int(raw[sid]["Operations"][1]["MaxHitCount"]))
    same("Dark Flare cap", shadower.DAMAGE_SKILLS["DARK_FLARE"]["targets"], projectiles[103040]["MaxTargetCount"])

    from data.porting.probe_skill_ticks import Controller
    from engine.common.skill_clock import SkillClock
    from engine.data.companion_rules import ALLY_EVENTS, FINISHER, FINISHER_CHAIN
    from itertools import repeat
    for kits, parent, child in ((PLAYERS, 104020, 104021), (ALLIES, FINISHER, 810441)):
        actions = {a["id"]: a for kit in kits.values() for a in kit}
        same("linked casts", {sid: raw[sid]["NextSkillIndex"] for sid in actions
                              if raw[sid].get("NextSkillIndex")}, {parent: child})
        animated = {sid: a for sid, a in actions.items() if raw[sid].get("DurationTimeMs")}
        for sid, action in animated.items():
            for speed in (1., 1.573):
                controller = Controller()
                clock = SkillClock()
                for _ in range(4):
                    t = controller.complete(sid, action["duration"], action["events"], repeat(speed))
                    actual = clock.animate(sid, 0, action["duration"], action["events"],
                                           lambda at: (speed - 1) * 100)
                    same(f"{sid} animation", actual, (t.next_available, t.fires))
                    same(f"{sid} reachable thresholds", len(t.fires), len(action["events"]))
        print(len(animated), "distinct animated skills checked for repeated threshold crossings.")
    from engine.data import companion_rules as ally
    same("companion finisher IDs", ally.FINISHER_IDS, (raw[FINISHER]["NextSkillIndex"],
         int(raw[FINISHER]["Operations"][2]["Values"][-1])))
    same("companion finisher chance", ally.FINISHER_STUN_CHANCE,
         int(raw[FINISHER]["Operations"][2]["FireChance"]) / 1000)
    same("companion finisher damage", raw[810441]["Operations"][1]["Values"],
         raw[810442]["Operations"][1]["Values"])
    stun = raw[810442]["Operations"][2]
    same("companion finisher stun", (stun["Type"], stun["DurationMs"]), ("Stun", 1000))
    same("companion finisher switch", raw[FINISHER]["Operations"][2]["Values"],
         [str(FINISHER), "0", "SkillNextSkillIndex", "810442"])
    for sid in (810441, 810442):
        same(f"{sid} companion chain", FINISHER_CHAIN,
             (1, int(raw[sid]["TickTimeMs"][0]), int(raw[sid]["DurationTimeMs"])))
        parent_ms = int(raw[FINISHER]["DurationTimeMs"])
        child_ms = int(raw[sid]["DurationTimeMs"])
        events = [int(x) for x in raw[FINISHER]["TickTimeMs"]]
        events.extend(parent_ms + int(x) for x in raw[sid]["TickTimeMs"])
        controller = Controller()
        for skill in (FINISHER, sid):
            thresholds = [int(x) for x in raw[skill]["TickTimeMs"]]
            timing = controller.complete(skill, int(raw[skill]["DurationTimeMs"]),
                                         thresholds, repeat(1.573), linked=skill == sid)
            same(f"{skill} first credit at 1.573x", timing.fires, (300,) if skill == sid else (200,))
        same(f"{sid} combined companion animation", ALLY_EVENTS[FINISHER],
             dict(duration=parent_ms + child_ms, events=events))

    # Test resolved IDs without assuming a particular Bloody proc rate.
    for regular, bloody in ((104021, 104022), (810441, 810442)):
        for sequence in ((regular,) * 4, (regular, bloody) * 2):
            clock = SkillClock()
            probe = Controller()
            for sid in sequence:
                duration = int(raw[sid]["DurationTimeMs"])
                offsets = [int(x) for x in raw[sid]["TickTimeMs"]]
                result = clock.animate(sid, 0, duration, offsets, lambda _: 57.3, linked=True)
                expected = probe.complete(sid, duration, offsets, repeat(1.573), linked=True)
                same(f"{sid} resolved carry", result, (expected.next_available, expected.fires))

    # 104020 is the only chained action in the current player kits.
    chain = raw[104020]
    asn = shadower.ASSASSINATE
    count, offset, duration = timeline_rules.CHAIN_CAST[104020]
    same("player finisher IDs", shadower.FINISHER_IDS, (chain["NextSkillIndex"],
         int(chain["Operations"][3]["Values"][-1])))
    same("player finisher charge", chain["Operations"][3]["EnableCondition"],
         "$CreatureStateCount(FiredCreature;Bloody_Assassination) > 0")
    same("player finisher consumption", raw[104022]["Operations"][4]["Values"], ["Bloody_Assassination"])
    same("Assassinate chain", chain["NextSkillIndex"], 104021)
    same("Bloody switch", chain["Operations"][3]["Values"], ["104020", "0", "SkillNextSkillIndex", "104022"])
    same("Bloody gate", [lvl for lvl, v in changes(104020) if v[1:] == ["3"]], [asn["bloody_level"]])
    same("Blood Money probability", shadower.BLOOD_MONEY_CHANCE,
         int(raw[103031]["Operations"][3]["FireChance"]) / 1000)
    for sid in (104020, 104021, 104022):
        row = raw[sid]
        op = 2 if sid == 104020 else 1
        level, bonus = asn["fold"]
        same(f"{sid} mastery", [(lvl, int(v[3]) / 10) for lvl, v in changes(sid)
                                 if v[1:3] == [str(op), "GiveDamagePower1"]], [(level, bonus)])
        if sid != 104020:
            same(f"{sid} stack condition", row["TriggerCondition"],
                 f"$CreatureStateCount(FiredCreature;Assassination) > {count - 1}")
            same(f"{sid} finisher clock", (offset, duration), (int(row["TickTimeMs"][0]), int(row["DurationTimeMs"])))
            same(f"{sid} finisher damage", row["Operations"][op]["Values"],
                 [str(asn["finisher_base"] * (2 if sid == 104022 else 1)), "None", "1"])

    snipe = raw[84021]["Operations"]
    follow = raw[84022]
    same("Snipe mark", (snipe[2]["State"], snipe[2]["ParentOperationNo"]), ("Sniping", 1))
    same("Snipe trigger", (follow["TriggerType"], follow["TriggerCondition"]),
         ("OnAttack", "$Trigger.SkillIndex == 84021 && $CreatureStateCount(TargetCreature;Sniping) > 0"))
    same("Snipe follow-up delay", follow["Operations"][1]["QueueDelayMs"], [600])
    same("Snipe reset", follow["Operations"][2]["Values"], ["Sniping"])
    easton = raw[124010]["Operations"]
    same("Quickdraw coefficient", int(easton[2]["Values"][0]), 2 * int(easton[1]["Values"][0]))
    same("Quickdraw consumption", easton[3]["Values"], ["QuickDraw_FusilladeBuff"])
    draw = raw[124071]
    parent = next(r for r in read("HeroSkill") if 124071 in r.get("ExtraSkillIndex", []))
    unlock, every, groups, reduction = timeline_rules.COOLDOWN_DRAW[124010]
    same("Quickdraw trigger", (unlock, "OnActiveSkill", "$Trigger.SkillIndex == 124010"),
         (parent["RequireLevel"], draw["TriggerType"], draw["TriggerCondition"]))
    choices = draw["Operations"][2:]
    same("Quickdraw weights", [op["FireRatio"] for op in choices], ["1", "1"])
    for op, chosen in zip(choices, groups, strict=True):
        same("Quickdraw count", f"$CreatureStateCount(UsedCreature;QuickDraw) == {every}",
             op["EnableCondition"])
        fallback, primary, clear = raw[int(op["Values"][0])]["Operations"][1:4]
        same("Quickdraw fallback", f"$CreatureSkillCoolTime(UsedCreature;{chosen}) == 0",
             fallback["EnableCondition"])
        same("Quickdraw recipients", [primary["Values"], fallback["Values"]],
             [[str(group), str(-reduction)] for group in (chosen, next(g for g in groups if g != chosen))])
        same("Quickdraw reset", (clear["Type"], clear["Values"]), ("ClearState", ["QuickDraw"]))
    # AddSkillOperationToQueue chooses one positive FireRatio entry.
    for sid in (124055, 124057):
        options = [op for op in raw[sid]["Operations"] if op and op.get("FireRatio")]
        same(f"{sid} bombardment weights", [op["FireRatio"] for op in options], ["1"] * 3)
        same(f"{sid} equivalent outcomes", options, [options[0]] * 3)
        shot = options[0]
        sustained = corsair.DAMAGE_SKILLS["BROADSIDE_SUSTAINED"]
        same(f"{sid} single volley", tuple(sustained[k][2] for k in ("base", "hits", "targets")),
             (int(shot["Values"][0]), int(shot["Values"][2]), int(shot["MaxHitCount"])))
    ship = raw[124050]["Operations"]
    startup = ship[1]["QueueDelayMs"][0] + int(projectiles[124050]["TickTimeMs"][0])
    same("Broadside burst", impact_time("BROADSIDE_BURST", 124050, 0),
         startup + int(projectiles[124051]["TickTimeMs"][0]))
    setup, delays, gate = corsair.DEPLOYMENTS["BROADSIDE_SUSTAINED"]
    same("Broadside startup", setup, startup)
    for sid in (124054, 124055, 124056, 124057):
        for op in raw[sid]["Operations"]:
            if op and op.get("Type") == "GetDamageR":
                same(f"{sid} queue and reservation", delays[1 + sid % 2],
                     op["QueueDelayMs"][0] + op.get("DelayMs", 0))
    for sid, index in ((123030, 2), (124050, 3)):
        op = raw[sid]["Operations"][index]
        levels = [node["RequireCreatureLevel"] for node in mastery
                  for effect in raw.get(node.get("SkillIndex"), {}).get("Operations", [])
                  if effect and effect.get("Type") == "ModSkillEnabled"
                  and effect["Values"] == [str(sid), str(index)]]
        level, queue, amount = timeline_rules.FIRST_COOLDOWN_REDUCTION[sid]
        same(f"{sid} first cooldown", ([level], queue, amount),
             (levels, op["QueueDelayMs"][0], -int(op["Values"][1])))
    same("Broadside second ship", gate, timeline_rules.FIRST_COOLDOWN_REDUCTION[124050][0])
    shell = next(op for op in raw[123042]["Operations"] if op and op["Type"] == "CreateProjectile")
    fixed, per_m = shell["QueueDelayMs"]
    same("All Aboard queue", (corsair.DEPLOYMENTS["ALL_ABOARD"][1],
                              corsair.DEPLOYMENT_QUEUE_MS_PER_M["ALL_ABOARD"]),
         (fixed + int(projectiles[123042]["TickTimeMs"][0]), per_m))
    from engine.common.passive import ORBITAL_START_MS, ORBITAL_PERIOD_MS
    timer = raw[152080]
    grant = timer["Operations"][1]
    energy = next(row for row in read("State") if row["StateName"] == grant["State"])
    same("Fire Energy duration eligibility", (energy["Buff"], energy["MaxStack"], energy["StackRule"]),
         (True, 1, "Override"))
    same("Orbital grant", (timer["TriggerType"], grant["Values"], grant["QueueDelayMs"][0] + grant["DelayMs"],
         grant["DurationMs"], int(timer["TriggerTimeMs"][0]), int(timer["TriggerTimeMs"][1])),
         ("OnTimer", ["152081"], ORBITAL_START_MS, blaze_wizard.ORBITAL_EXPLOSION["window"] * 1000,
          ORBITAL_PERIOD_MS, blaze_wizard.ORBITAL_EXPLOSION["period"] * 1000))
    ifrit = raw[54061]["Operations"][1]
    same("Ifrit attack and arrival", (ifrit["Type"], ifrit["Values"][1:], ifrit["QueueDelayMs"]),
         ("GetDamageR", ["None", "1"], [fp_mage.IFRIT_TICK_DELAY_MS]))
    meteor = raw[54031]
    same("Meteor eligibility", (meteor["TriggerType"], meteor["TriggerCondition"], int(meteor["TriggerRatio"]), int(meteor["CoolTimeMs"])),
         ("OnAttack", "$Trigger.SkillIndex != 54031", fp_mage.METEOR_PROC_CHANCE * 10, fp_mage.METEOR_PROC_ICD * 1000))
    same("Blizzard Final Attack eligibility", (raw[44031]["TriggerType"], raw[44031]["TriggerCondition"]),
         ("OnAttack", "$Trigger.SkillIndex != 44031"))
    for sid, skill in ((114031, buccaneer.NAUTILUS_FINAL_ATTACK),
                             (124031, corsair.NAUTILUS_FA)):
        row = raw[sid]
        same(f"{sid} attack eligibility", (row["TriggerType"], row["TriggerCondition"]),
             ("OnAttack", f"$Trigger.SkillIndex != {sid}"))
        same(f"{sid} trigger", (skill["chance"], skill["icd"]),
             (int(row["TriggerRatio"]) / 1000, int(row["CoolTimeMs"]) / 1000))
    # Compare resolved clocks on both sides of every projectile interval gate.
    clocks = {
        43030: ("ice_lightning_mage", "THUNDER_SPHERE"),
        44040: ("ice_lightning_mage", "FROZEN_ORB"),
        44060: ("ice_lightning_mage", "ELQUINES"),
        53020: ("fp_mage", "POISON_MIST_DOT"),
        73030: ("bowmaster", "PHOENIX"),
        93040: ("night_lord", "DARK_FLARE"),
        103040: ("shadower", "DARK_FLARE"),
        122031: ("corsair", "SCURVY_SUMMONS"),
        123041: ("corsair", "ALL_ABOARD"),
        134020: ("night_walker", "DARK_OMEN"),
        154020: ("blaze_wizard", "BLAZING_EXTINCTION_LION"),
        154022: ("blaze_wizard", "BLAZING_EXTINCTION_FOX"),
        163020: ("dawn_warrior", "COSMIC_SHOWER"),
    }
    checked = []
    for node in mastery:
        for op in raw.get(node.get("SkillIndex"), {}).get("Operations", []):
            if not op or "TickTimeMs" not in op.get("Values", []):
                continue
            sid, _, delta, index = op["Values"]
            sid, delta, index = int(sid), int(delta), int(index)
            job, key = clocks[sid]
            module = importlib.import_module("engine.classes." + job)
            gate = node["RequireCreatureLevel"]
            base = int(projectiles[sid]["TickTimeMs"][index])
            if op["Type"] == "ModSkillProjectileR":
                delta = base * delta // 1000
            else:
                same(key, op["Type"], "ModSkillProjectile")
            for level, expected in ((gate - 1, base), (gate, base + delta)):
                model = module.model(dict(module.defaults("World Boss"), level=level,
                                          timeline_hold=(), _no_sweet_spot=True))
                actual = (model.omen_clock[0] if key == "DARK_OMEN"
                          else round(model.skills[key]["icd"] * 1000))
                same(f"{job} {key} level {level} tick {index}", actual, expected)
            checked.append((sid, index))
    same("interval coverage", sorted(checked), sorted((k, i) for k in clocks for i in (0, 1)))
    print(len(clocks), "projectile intervals match before and after mastery.")
    print("Growth, MP and selected damage and projectile rules match.")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
