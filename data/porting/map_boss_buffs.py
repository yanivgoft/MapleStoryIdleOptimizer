"""Run with the decoded rows directory and the encounter join boss-content.csv.

Writes ``data/boss-buffs.csv`` (every state operation found; ``operation_no`` = index of the operation inside its skill, ``operation_type`` = its Type) and
``web/src/lib/bossBuffs.json`` (the scored profiles; ``_generated`` marks it as generated, every time is an integer number of milliseconds or null).
CSV has no comment syntax, so this docstring is the only generated-file notice for it."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def build(rows, roster):
    def ms(value):
        return int(value) if value not in (None, "") else None

    def index(table, key):
        return {r[key]: r for r in json.loads((rows / table).read_text())}

    skills = index("Skill", "SkillIndex")
    projectiles = index("SkillProjectile", "ProjectileIndex")
    states = index("State", "StateName")
    actions = {}
    for action in json.loads((rows / "StateAction").read_text()):
        if "StatValue" in action:
            actions.setdefault(action["StateName"], {})[action.get("StackCount", 1)] = action["StatValue"]
    artifact = index("Artifact", "Index")[516]
    ranks = []
    for root in artifact["EquipSkillIndices"]:
        attack, strip, reset = [skills[int(o["Values"][0])] for o in skills[root]["Operations"] if o]
        assert attack["TriggerType"] == "OnAttack" and attack["TriggerRatio"] == "200"
        assert strip["TriggerCondition"] == "$CreatureAttrStateCount(TargetCreature;Buff) > 0"
        assert strip["TriggerType"] == "OnTryAttack" and strip["TriggerRatio"] == "1000"
        assert strip["Operations"][1]["Values"] == ["Random", "1"]
        assert reset["TriggerType"] == "OnWaveStart"
        assert reset["Operations"][1]["Values"] == [str(strip["SkillIndex"]), "-1000"]
        first, second = attack["Operations"][1], strip["Operations"][2]
        assert first["Values"] == second["Values"] and first["Values"][0] == "Weakness"
        assert first["DurationMs"] == second["DurationMs"] == 5000
        assert first["State"] != second["State"] and second["ParentOperationNo"] == 1
        ranks.append(int(first["Values"][1]) / 10)

    def walk(roots):
        queue = [(x,) for x in roots]
        seen = set()
        for path in queue:
            x = path[-1]
            if x in seen:
                continue
            seen.add(x)
            a = skills[x]
            if a.get("NextSkillIndex"):
                queue.append(path + (a["NextSkillIndex"],))
            for no, op in enumerate(a.get("Operations") or []):
                if not op:
                    continue
                kind = op["Type"]
                values = op.get("Values") or []
                if values and values[0].isdigit():
                    child = int(values[0])
                    if kind == "CreateProjectile":
                        for i in projectiles.get(child, {}).get("SkillIndex", []):
                            if i:
                                queue.append(path + (i,))
                    elif kind.startswith(("UseSkill", "UsePassiveSkill")) and child:
                        queue.append(path + (child,))
                if op.get("State"):
                    yield path, no, op, a

    encounters = {}
    profiles = {}
    with roster.open() as f, (ROOT / "data/boss-buffs.csv").open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow("content chapter dungeon trial camp creature code source path operation_no state buff target stat values operation_type stack_values_raw duration_ms initial_min_ms initial_max_ms ticks_ms cooldown_ms condition flags".split())
        for r in csv.DictReader(f):
            base = [r[k] for k in ("content", "chapter", "dungeon", "trial", "camp", "creature", "code")]
            mode = {"1000": "Weapon Dungeon", "1003": "Enhancement Dungeon", "1004": "Hero Dungeon",
                    "3000": "World Boss"}.get(r["chapter"])
            if r["content"] == "Campaign":
                mode = "Breakthrough" if r["trial"] == "1" else "Chapter Boss"
            key = (r["chapter"] + "-" + r["dungeon"] if mode == "Breakthrough" else
                   r["chapter"] if mode == "Chapter Boss" else r["dungeon"])
            buffs = []
            other = []
            found = False
            for source, cols in (("creature", ["extra_skills", "passive_skills", "active_skills"]),
                                 ("dungeon", ["dungeon_passives"])):
                for path, no, op, a in walk([int(i) for col in cols for i in r[col].split()]):
                    name = op["State"]
                    state = states.get(name, {})
                    buff = bool(state.get("Buff"))
                    root = skills[path[0]]
                    ticks = [ms(v.split("[")[0]) for v in a.get("TickTimeMs") or []
                             if "[" not in v or f"[{no}]" in v]
                    target = op.get("TargetType", a.get("SkillTargetType", ""))
                    cond = " & ".join(filter(None, [root.get("TriggerCondition"), op.get("EnableCondition")]))
                    initial = root.get("InitialMinCoolTimeMs")
                    latest = root.get("InitialMaxCoolTimeMs")
                    cd = root.get("CoolTimeMs")
                    duration = op.get("DurationMs")
                    vals = " ".join(op.get("Values") or [])
                    steps = actions.get(name, {})
                    stack_values = " ".join(f"{n}={v}" for n, v in sorted(steps.items()))
                    writer.writerow(base + [source, ">".join(map(str, path)), no, name, int(buff), target,
                                             state.get("StatType"), vals, op["Type"], stack_values, duration, initial, latest,
                                             " ".join(str(t) for t in ticks), cd, cond, op.get("Flag")])
                    found = True
                    if source == "dungeon":
                        continue
                    if buff:
                        effect = ""
                        if 1 in steps:
                            effect = f"{state['StatType']} {steps[1]/10:+g}% at one stack"
                        elif op["Type"] in ("ModStatR", "ModStat") and len(op.get("Values", [])) > 1:
                            stat, raw = op["Values"][:2]
                            if raw.lstrip("-").isdigit():
                                effect = f"{stat} {int(raw)/10:+g}%"
                        elif op["Type"] == "CreateShieldByMaxHpR" and vals.isdigit():
                            effect = f"{int(vals)/10:g}% of max HP"
                        buffs.append(dict(state=name, effect=effect, skill=path[-1], root=path[0], duration=duration,
                                          initial=ms(initial), maximum=ms(latest), ticks=ticks, cooldown=ms(cd),
                                          condition=cond, values=vals))
                    elif target == "Myself" and not state.get("Debuff"):
                        other.append(name)
            if not found:
                writer.writerow(base + [""] * 16)
            if mode:
                profile = dict(name=r["code"].removeprefix("Monster."), buffs=buffs, other=sorted(set(other)))
                ident = r["creature"] + "-" + " ".join(r[k] for k in ("extra_skills","passive_skills","active_skills"))
                assert profiles.setdefault(ident, profile) == profile
                assert encounters.setdefault(mode, {}).setdefault(key, ident) == ident
    data = dict(_generated="GENERATED by data/porting/map_boss_buffs.py from the decoded boss rows - do not edit by hand. "
                           "Times are integer milliseconds; null = not set.",
                ranks=ranks, encounters=encounters, profiles=profiles)
    (ROOT / "web/src/lib/bossBuffs.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
