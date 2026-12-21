"""Build a review table from the recovery's stage_index and boss_operations CSVs.

Only explicitly listed skill paths are in scope. A path does not prove a hit.
The input records retain every root. Prefer the shortest route to the same
operation so a NextSkill link cannot duplicate a separately listed action.
"""
import argparse
import csv
from pathlib import Path


def records(path):
    with path.open() as f:
        yield from csv.DictReader(f)


def key(row):
    return tuple(row[k] for k in ("mode", "chapter", "stage", "creature"))


def candidates(folder):
    stages = {key(r): r for r in records(folder / "stage_index.csv")}
    unique = {}
    for r in records(folder / "boss_operations.csv"):
        if r["kind"] not in {"debuff", "control?", "shield"}:
            continue
        path = r["path"].split(">")
        ident = key(r), path[-1], r["operation"]
        if ident in unique and len(path) >= len(unique[ident]["path"].split(">")):
            continue
        unique[ident] = r
    grouped = {}
    for (stage, _, _), r in unique.items():
        mode, chapter, number, creature = stage
        # Self with no area is not a player debuff (e.g. 9103220).
        state = r["state"] or r["type"]
        if r["kind"] == "debuff" and r["op_target"] == "Myself" and not (r["radius_mm"] or r["rectangle"]):
            continue
        if mode == "Trial" and stages[stage]["trial_condition"] == "KillBoss":
            # Equivalent Chapter Boss entry is already present.
            continue
        fields = ("path", "operation", "root_min_ms", "root_max_ms", "root_cd_ms",
                  "leaf_ticks_ms", "op_target", "parent_target", "duration_ms", "delay_ms",
                  "queue_ms", "condition", "parent_condition", "skill_condition")
        shape = r["rectangle"] or r["radius_mm"] or r["parent_rectangle"] or r["parent_radius_mm"]
        signature = (mode, chapter, creature, state, shape, *(r[f] for f in fields))
        grouped.setdefault(signature, []).append(int(number))
    for signature, stages in grouped.items():
        numbers = sorted(stages)
        label = (f"{numbers[0]}-{numbers[-1]}" if len(numbers) > 1 and numbers[-1]-numbers[0]+1 == len(numbers)
                 else " ".join(map(str, numbers)))
        yield (*signature[:2], label, *signature[2:])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    data = list(candidates(args.folder))
    with (Path(__file__).resolve().parents[1] / "boss-candidates.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("mode chapter stages creature state shape path op root_min_ms root_max_ms root_cd_ms leaf_ticks_ms target parent_target duration_ms delay_ms queue_ms condition parent_condition skill_condition".split())
        writer.writerows(data)
