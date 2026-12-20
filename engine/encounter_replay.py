"""Compare a recorded encounter with the calculator's fallback.

Run python -m engine.encounter_replay < recording.json. See docs/combat/replay.md.
"""
from importlib import import_module
import json
import math
import sys

from . import CLASSES
from .common.music_box import Applications
from .common.shields import ShieldTrace


def reach_delay_ms(separation_mm, reach_mm, closing_mm_s):
    """Horizontal constant-speed estimate. Caller checks platforms and facing."""
    if not all(math.isfinite(x) for x in (separation_mm, reach_mm, closing_mm_s)):
        raise ValueError("Range and speed must be finite")
    if min(separation_mm, reach_mm) < 0:
        raise ValueError("Separation and reach must be nonnegative")
    if separation_mm <= reach_mm:
        return 0
    if closing_mm_s <= 0:
        return None
    return math.ceil(1000 * (separation_mm - reach_mm) / closing_mm_s)


def replay(recording):
    job = recording["job"]
    if job not in CLASSES:
        raise ValueError("Unknown class")
    module = import_module(f"engine.classes.{job}")
    fields = recording["inputs"]
    inputs = dict(module.defaults(fields["content_type"]), **fields)
    base = module.model(inputs)
    if not base.content.timeline:
        raise ValueError("Use a finite Timeline encounter")
    changes = {}
    result = {"baseline_dps": base.result()["total_dps"]}
    if "applications" in recording:
        if "old_music_box" not in base.art_effects.equipped:
            raise ValueError("Equip Old Music Box before replaying applications")
        changes["_music_box_trace"] = Applications(tuple(map(tuple, recording["applications"])))
    if "shield" in recording:
        trace = recording["shield"]
        if base.content_type != "Chapter Boss" or base.content.chapter not in (31, 44):
            raise ValueError("Shield replay requires chapter 31 or 44 finale")
        changes["_shield_trace"] = ShieldTrace(int(base.content.chapter), trace["maximum_hp"],
                                               tuple(map(tuple, trace["lines"])))
    if "range" in recording:
        result["estimated_reach_delay_ms"] = reach_delay_ms(**recording["range"])
    model = module.model(dict(inputs, **changes))
    result["replay_dps"] = model.result()["total_dps"]
    result["difference"] = result["replay_dps"] - result["baseline_dps"]
    if model.art_pre.music_box:
        result["average_music_box_attack_pct"] = model.art_pre.omb
    if "_shield_trace" in changes:
        result["natural_shield_durations_ms"] = model.content.timeline.shield_durations
    return result


if __name__ == "__main__":
    print(json.dumps(replay(json.load(sys.stdin)), indent=2, allow_nan=False))
