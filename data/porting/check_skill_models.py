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
from engine.common.timeline import ALLIES, FACTORS, PLAYERS
from engine.data import timeline_rules, ice_lightning_mage, bishop, night_lord, shadower
from engine.common.impact import impact_time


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
        same(f"{sid} basic delay", delay, damage.get("DelayMs") or damage["QueueDelayMs"][0])
    pierce = raw[164040]["Operations"][4]
    same("Impaling Rays delay", impact_time("IMPALING_RAYS_PIERCE", 164040, 0), pierce["DelayMs"])
    mastery = read("HeroSkillMastery")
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
    from engine.data import buccaneer, corsair
    shell = next(op for op in raw[123042]["Operations"] if op and op["Type"] == "CreateProjectile")
    fixed, per_m = shell["QueueDelayMs"]
    same("All Aboard queue", (corsair.DEPLOYMENTS["ALL_ABOARD"][1],
                              corsair.DEPLOYMENT_QUEUE_MS_PER_M["ALL_ABOARD"]),
         (fixed + int(projectiles[123042]["TickTimeMs"][0]), per_m))
    for sid, skill in ((114031, buccaneer.NAUTILUS_FINAL_ATTACK),
                             (124031, corsair.NAUTILUS_FA)):
        row = raw[sid]
        same(f"{sid} trigger", (skill["chance"], skill["icd"]),
             (int(row["TriggerRatio"]) / 1000, int(row["CoolTimeMs"]) / 1000))
        buffs = {}
        for node in mastery:
            for op in raw.get(node.get("SkillIndex"), {}).get("Operations", []):
                if not op or op.get("Values", [])[:3] != [str(sid), "1", "GiveDamagePower1"]:
                    continue
                buffs[node["RequireCreatureLevel"]] = int(op["Values"][3]) / 10
        same(f"{sid} passive mastery", skill["mastery"], buffs)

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
