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
    # Perturb only movement. Never shift damage samples, force hits or change the live planner.
    try:
        for delay in (0, 43, 44, 100):
            stops = ((19000, 19000 + delay, 1),) + field.stops if delay else field.stops
            lane = replace(field, stops=stops)
            object.__setattr__(timeline, "motion", lane)
            exit_ms = lane.rush_exit_ms()
            print("delay", delay, "survivor exit", round(exit_ms, 2),
                  [(actor, at, "before wall" if at < exit_ms else "late")
                   for actor, at, *_ in model.event_info["stun_events"]],
                  rush_replay.report(model, outcome_only=True))
    finally:
        object.__setattr__(timeline, "motion", field)


if __name__ == "__main__":
    for stage in ("39-19", "40-2"):
        compare(stage)
