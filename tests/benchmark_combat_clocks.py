"""Compare fixed rotations without changing live defaults. Run in a fresh process."""
from importlib import import_module
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import CLASSES
from engine.common.finisher_score import _build


def measure(job, content):
    module = import_module("engine.classes." + job)
    args = dict(module.defaults(content), level=150, attack_speed=57.3,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
    builds = (lambda: module._Model(args), lambda: _build(module, args))
    times = [[], []]
    results = [None, None]
    for trial in range(6):
        for i in ((0, 1) if trial % 2 else (1, 0)):
            start = perf_counter()
            model = builds[i]()
            if trial:
                times[i].append(1000 * (perf_counter() - start))
            casts = model.content.timeline.casts
            basic = sum(c.basic for c in casts)
            row = model.total_dps, basic, len(casts) - basic
            if results[i] is not None and row != results[i]:
                raise AssertionError((job, content, results[i], row))
            results[i] = row
    a, b = results
    return (job, round(100 * (b[0] / a[0] - 1), 3), b[1]-a[1], b[2]-a[2],
            *[round(median(t), 3) for t in times])


if __name__ == "__main__":
    for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
        print(content, "DPS_pct basic_delta other_delta live_ms tick_ms")
        for job in CLASSES:
            print(*measure(job, content))
