"""Compare the optimizer's early mastery increments with decoded Skill and HeroSkillMastery rows."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.early import resolve
from engine.common.factors import SkillLevels, legacy_clamp
from engine.common.timeline import PLAYERS


def check(directory):
    skills = {r["SkillIndex"]: r for r in json.loads((directory / "Skill").read_text())}
    masteries = json.loads((directory / "HeroSkillMastery").read_text())
    columns = {"GiveDamagePower1": "damage", "ModStatAddValue": "boss_damage",
               "MaxHitCount": "targets", "Value": "hits"}
    count = 0
    for job, casts in PLAYERS.items():
        ids = {a["id"] for a in casts if a["basic"] and a["job"] < 4}
        nodes = [r for r in masteries if r.get("ParentSkillIndex") in ids]
        if len(nodes) != 20:
            raise ValueError(f"{job} has {len(nodes)} early mastery nodes")
        for row in nodes:
            level = row["RequireCreatureLevel"]
            fields = set()
            for op in filter(None, skills[row["SkillIndex"]]["Operations"]):
                if op["Type"] == "ModSkillEnabled":  # Blaze Wizard's extra visual effect
                    continue
                key, value = op["Values"][2:4]
                attr = columns[key]
                amount = int(value) / (10 if attr in ("damage", "boss_damage") else 1)
                fields.add((attr, amount))  # primary and splash share an increment
            (attr, expected), = fields
            before, after = [resolve(job, i, SkillLevels(i, 0, 0, 0, 0, 0))
                             for i in (level - 1, level)]
            actual = getattr(after, attr) - getattr(before, attr)
            if actual != expected:
                raise ValueError(f"{job} at {level} changed {attr} by {actual}, expected {expected}")
            count += 1
    return count


if __name__ == "__main__":
    with legacy_clamp(False):
        print(f"Verified {check(Path(sys.argv[1]))} early mastery increments across {len(PLAYERS)} classes.")
