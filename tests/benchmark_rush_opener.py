"""Breakthrough wall sensitivity with fixed damage and cast clocks. Python 3.11."""
import json
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.classes import fp_mage
from engine.common import rush_replay


def compare(stage):
    fixture = Path(__file__).parent / "golden/fp_mage_owner_breakthrough_40_2_inputs.json"
    inputs = dict(json.loads(fixture.read_text()), chapter_stage=stage,
                  timeline_potion=50, _no_sweet_spot=True)

    def run(plan):
        return fp_mage.model(dict(inputs, timeline_hold=plan, _probe=True))

    plan = rush_replay.compact_opener(run)
    if not plan:
        raise ValueError("Fixture no longer supports the opener")
    model = fp_mage.model(dict(inputs, timeline_hold=plan))
    timeline = model.content.timeline
    field = timeline.motion
    print(stage, [(c.skill, c.start) for c in timeline.casts[:6]])
    length = field.boss - field.bounds[0]
    for probe in (0, 200):
        print("probe mm", probe, "survivor exits with successive pauses",
              [replace(field.boss_clock, stops=field.stops[:i]).exit_ms(length, probe)
               for i in range(len(field.stops) + 1)])
    print(model.event_info["stun_events"], rush_replay.report(model, outcome_only=True))


if __name__ == "__main__":
    for stage in ("39-19", "40-2"):
        compare(stage)
