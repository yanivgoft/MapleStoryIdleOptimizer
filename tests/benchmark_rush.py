"""Compare the saved FP Mage setup with one extra basic target. Output CSV."""
import argparse
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.classes import fp_mage
from engine.data.rush_hp import STAGES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stages", nargs="*", help="chapter-part, default all recovered stages")
    parser.add_argument("--plan", action="store_true", help="allow placement and potion search")
    args = parser.parse_args()
    preset = json.loads((ROOT / "tests/golden/fp_mage_owner_world_boss_inputs.json").read_text())
    for key in ("timeline_hold", "timeline_potion", "timeline_summon", "max_enemies_hit"):
        preset.pop(key, None)
    if not args.plan:
        preset.update(timeline_hold=(), timeline_potion=None, timeline_summon=6)
    writer = csv.writer(sys.stdout)
    labels = ["Killed at 20s", "Escaped at 20s", "Basic contacts", "HP removed percent",
              "Final normal kills", "Final escapes", "Boss HP removed percent", "Clear ms", "First boss hit ms", "Stun-skill boss hits"]
    writer.writerow(["Stage", *labels, *(k + " +1" for k in labels)])

    def values(row):
        outcome = row["outcome"]
        return (row["killed"], row["escaped"], row["basic_hits"], round(row["removed_fraction"] * 100, 4),
                outcome["killed"], outcome["escaped"], round(outcome["boss_fraction"] * 100, 4), outcome["clear_ms"],
                outcome.get("boss_first_ms"), (outcome.get("boss_hits") or {}).get("stun"))

    for stage in args.stages or [f"{c}-{p}" for c, p in STAGES]:
        data = dict(preset, content_type="Breakthrough", chapter_stage=stage, _no_sweet_spot=True)
        replay = fp_mage.compute(data)["timeline"]["rush_replay"]
        writer.writerow(["Stage " + stage, *values(replay), *values(replay["plus_one"])])


if __name__ == "__main__":
    main()
