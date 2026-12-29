"""Static camp opportunities, not simulated kills. Run with decoded rows, allmaps and stage."""
import argparse
import json
from math import hypot
from pathlib import Path

from hero_routes import stages


def point(row, field="Position"):
    x, y, _ = map(int, row[field].split(","))
    return x, y


def layout(root, maps):
    tower = json.loads(maps.read_text())["GuardianTower.json"]
    families = {x["FamilyIndex"]: x for x in json.loads((root / "CampFamily").read_text())}
    camps = {c["CampIndex"]: c for c in tower["Camps"]}
    reference = {}
    for dungeon in json.loads((root / "Dungeon").read_text()):
        if dungeon["ChapterIndex"] != 1004:
            continue
        assert dungeon["MapDefineFileName"] == "GuardianTower.json"
        for i, camp in camps.items():
            family = families[dungeon["OverrideFamilyIndex"][i]["Value"]]
            mob, = family["Monster"]
            cid = mob["CreatureIndex"]
            row = cid, mob["SpawnCount"], point(camp)
            assert reference.setdefault(i, row) == row
            if cid == 100010:
                assert family["OverrideCoolTimeMs"] == 5000 and family["MonsterDefindeCode"] == "CanFly"
                assert family["SightMm"] == [10000] * 4
            if cid == 100060:
                assert mob["NoWandaring"] and mob["ExtraSkill"] == [3, 21]
    return tower, reference


def inner_edge(tower, side, boss):
    x, y = side
    spans = [(point(p, "StartPoint"), point(p, "EndPoint")) for p in tower["Platforms"]]
    a, b = max(((a, b) for a, b in spans if a[0] <= x <= b[0] and a[1] <= y), key=lambda pair: pair[0][1])
    return min((a, b), key=lambda pt: abs(pt[0] - boss[0]))


def medium(camps, origin, reach):
    return [i for i, (cid, _, p) in camps.items() if cid == 100040 and
            max(abs(a-b) for a,b in zip(origin, p)) <= reach]


def farming_points(tower, camps, reach, inset=200):
    """Sample standing positions at 100 mm intervals. Sight uses camp centers only."""
    bx = camps[1][2][0]
    for sign in (-1, 1):
        candidates = []
        for platform in tower["Platforms"]:
            left, y = point(platform, "StartPoint")
            right, _ = point(platform, "EndPoint")
            for x in range(left + inset, right - inset + 1, 100):
                if sign * (x - bx) < 0:
                    continue
                small = [i for i, (cid, _, (sx, sy)) in camps.items()
                         if cid == 100010 and max(abs(x-sx), abs(y-sy)) <= 10000]
                if len(small) < 2:
                    continue
                nearby = medium(camps, (x, y), reach)
                candidates.append((len(nearby), -abs(x-bx), (x, y), nearby, small))
        yield max(candidates)


def report(root, maps, stage):
    table = stages(root)[stage]
    tower, camps = layout(root, maps)
    start = point(tower["StartingPoints"][0])
    boss = camps[1][2]
    op = next(x for x in json.loads((root / "Skill").read_text()) if x["SkillIndex"] == 52030)["Operations"][1]
    reach, = set(map(int, op["RectAreaMm"]))
    print("Poison Breath reach", reach, "mm, base target cap", op["MaxHitCount"])
    print("medium camp IDs near start", medium(camps, start, reach), "near boss", medium(camps, boss, reach))
    for name, i in (("left", 4), ("right", 2)):
        side = camps[i][2]
        edge = inner_edge(tower, side, boss)
        print(name, "horizontal mm out / back", abs(start[0]-side[0]), abs(side[0]-boss[0]))
        print("medium camp IDs at Lioner", medium(camps, side, reach), "inner edge", medium(camps, edge, reach))
        print("small camp IDs and straight-line mm from Lioner",
              sorted((j, round(hypot(p[0]-side[0], p[1]-side[1]))) for j,(cid,_,p) in camps.items() if cid == 100010))
    for name, (_, _, pos, packs, flying) in zip(("left", "right"), farming_points(tower, camps, reach)):
        print(name, "two-small-camp sight candidate", pos, "medium", packs, "small", flying)
    hp = table[100060][0]
    print("focused DPS required for one side")
    for seconds in (15, 20, 25):
        print(seconds, "seconds", f"{hp/seconds:,.0f}")
    print("medium / small HP equivalents", *(round(hp/table[c][0], 3) for c in (100040, 100010)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("maps", type=Path)
    parser.add_argument("stage", type=int)
    args = parser.parse_args()
    report(args.rows, args.maps, args.stage)
