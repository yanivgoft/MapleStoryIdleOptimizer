"""Offline Night Walker comparison. Ties process ticks before new applications."""
from collections import defaultdict
from functools import partial
from pathlib import Path
from statistics import median
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.classes import night_walker as job
from engine.rotations import night_walker as rotation


def shared(rolls, limit, end, *, final=True):
    """Each path retains one next tick and at most limit ordered expiry times."""
    paths = {(0, ()): 1.}
    hits = defaultdict(float)
    for at, p in [*rolls, (end, 0.)]:
        states = defaultdict(float)
        for (due, expiry), mass in paths.items():
            while expiry and due <= at and due < end:
                expiry = tuple(x for x in expiry if x > due or (final and x == due))
                if expiry:
                    hits[due] += mass * len(expiry)
                due += 1000
            if at >= end:
                continue
            expiry = tuple(x for x in expiry if x > at)
            due = due if expiry else 0
            if p < 1:
                states[due, expiry] += mass * (1 - p)
            if p:
                states[due or at + 1000, (expiry + (at + 5000,))[-limit:]] += mass * p
        paths = states
        if at >= end:
            break
    return sorted(hits.items())


def check():
    assert shared([(0, 1), (500, 1)], 4, 6000) == [(i, 2) for i in range(1000, 6000, 1000)]
    assert shared([(0, 1), (500, 1)], 1, 6000) == [(i, 1) for i in range(1000, 6000, 1000)]
    assert shared([(0, .5), (500, .5)], 4, 1600) == [(1000, .75), (1500, .25)]
    assert shared([(0, 1)], 1, 5000) == shared([(0, 1)], 1, 5001, final=False)
    assert shared([(0, 1), (5500, 1)], 4, 6501)[-1] == (6500, 1)


def measure(content):
    args = dict(job.defaults(content), level=150, attack_speed=57.3,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
    for label, fn in (("current", None), ("inclusive", shared), ("exclusive", partial(shared, final=False))):
        times = []
        with patch.object(rotation, "samples", partial(rotation.samples, shared=fn)):
            for _ in range(6):
                start = perf_counter()
                model = job._Model(args)
                times.append(1000 * (perf_counter() - start))
        if fn is None:
            baseline = model.total_dps
        print(content, label, round(100 * (model.total_dps / baseline - 1), 4),
              "pct", round(median(times[1:]), 2), "ms")


if __name__ == "__main__":
    check()
    for content in ("World Boss", "Breakthrough", "Equipment Dungeon"):
        measure(content)
