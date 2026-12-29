"""Per-skill clock diagnostics for fixed plans. All diagnostics stay outside scoring."""
from collections import Counter
from importlib import import_module
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import CLASSES
from engine.common.finisher_score import _build


def coverage(spans, end):
    total = last = 0
    for start, stop, _ in sorted(spans):
        total += max(0, min(stop, end) - max(start, last))
        last = max(last, stop)
    return total


def metrics(model):
    t = model.content.timeline
    end = min(t.duration, model.event_info["end_ms"])
    casts = Counter(c.skill for c in t.casts if c.start < end)
    events = Counter()
    for c in t.casts:
        events[c.skill] += sum(at < end for at in c.events)
    effects = {f"{skill}.{stat}": 100 * coverage(spans, end) / end
               for (stat, skill), spans in t.effects.items()}
    if hasattr(model, "serpent_scale_avg"):
        effects["AssaultMode"] = 100 * model.uptime
    # Projection builds both hypothetical branches even in single-target content.
    used = {"normal": model.normal_weight > 0, "boss": model.normal_weight < 1}
    rolls = {f"{key}.{branch}": value
             for key, counts in model.event_info.get("expected_procs", {}).items()
             for branch, value in counts.items() if used.get(branch, True)}
    return dict(casts=casts, events=events, uptime_pp=effects, procs=rolls)


def compare(job, content):
    module = import_module("engine.classes." + job)
    args = dict(module.defaults(content), level=150, attack_speed=57.3,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
    live, tick = metrics(module._Model(args)), metrics(_build(module, args))
    for kind, rows in live.items():
        for key in sorted(rows.keys() | tick[kind].keys()):
            a, b = rows.get(key, 0), tick[kind].get(key, 0)
            if abs(b - a) > 1e-6:
                yield kind, key, a, b, b - a


if __name__ == "__main__":
    print("content", "job", "metric", "source", "live", "tick", "delta", sep="\t")
    for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
        for job in CLASSES:
            for kind, key, *values in compare(job, content):
                print(content, job, kind, key, *(round(x, 6) for x in values), sep="\t")
