"""Offline Night Walker comparison. Ties process ticks before new applications."""
from bisect import bisect_left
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
                expiry = tuple(x for x in expiry if x[0] > due or (x[0] == due and (final is True or (final is None and x[1]))))
                if expiry:
                    hits[due] += mass * len(expiry)
                due += 1000
            if at >= end:
                continue
            expiry = tuple(x for x in expiry if x[0] > at)
            due = due if expiry else 0
            if p < 1:
                states[due, expiry] += mass * (1 - p)
            if p:
                states[due or at + 1000, (expiry + ((at + 5000, bool(expiry)),))[-limit:]] += mass * p
        paths = states
        if at >= end:
            break
    return sorted(hits.items())


def compact(rolls, limit, end, *, final=True):
    """Factor each mark's inherited phase from its independent later replacements."""
    hits = defaultdict(float)
    recent = []
    for i, (at, p) in enumerate(rolls):
        if at >= end:
            break
        if not p:
            continue
        # Condition on success here. The last success in the preceding
        # five seconds supplies the phase. No predecessor starts a new clock.
        recent = [row for row in recent if row[0] + 5000 > at]
        phases = defaultdict(float)
        left = p
        for _, q, previous in reversed(recent):
            for phase, mass in previous.items():
                phases[phase] += left * mass
            left *= 1 - q
            if not left:
                break
        if left:
            phases[at % 1000] += left
        recent.append((at, p, phases))
        # Precompute the probability that fewer than limit later rolls
        # succeeded. Equal-time applications happen after the tick.
        dist = [1.] + [0.] * (limit - 1)
        times, survival = [at], [1.]
        stop = min(end, at + 5000 + int(final is not False))
        for j in range(i + 1, len(rolls)):
            when, chance = rolls[j]
            if when >= stop:
                break
            for k in range(limit - 1, 0, -1):
                dist[k] += chance * (dist[k-1] - dist[k])
            dist[0] *= 1 - chance
            times.append(when)
            survival.append(sum(dist))
        for phase, mass in phases.items():
            first = at + 1000 - (at - phase) % 1000
            for due in range(first, stop, 1000):
                # In registration order the mark starting a chain precedes
                # its child DoT. Later stacks follow it, even on the same phase.
                eligible = mass - left if final is None and due == at + 5000 else mass
                value = eligible * survival[bisect_left(times, due) - 1]
                if value:
                    hits[due] += value
    return sorted(hits.items())


def check():
    from random import Random
    from math import isclose
    rng = Random(121)
    for limit in range(1, 5):
        for _ in range(50):
            rolls = sorted((rng.randrange(24) * 500, rng.choice((0., .2, .4, 1.))) for _ in range(12))
            for final in (True, False, None):
                a, b = (dict(fn(rolls, limit, 15000, final=final)) for fn in (shared, compact))
                assert a.keys() == b.keys() and all(isclose(a[t], b[t], abs_tol=1e-12) for t in a), (rolls, a, b)

    assert shared([(0, 1), (500, 1)], 4, 6000) == [(i, 2) for i in range(1000, 6000, 1000)]
    assert shared([(0, 1), (500, 1)], 1, 6000) == [(i, 1) for i in range(1000, 6000, 1000)]
    assert shared([(0, .5), (500, .5)], 4, 1600) == [(1000, .75), (1500, .25)]
    assert shared([(0, 1)], 1, 5000) == shared([(0, 1)], 1, 5001, final=False)
    assert compact([(0, 1), (1000, 1)], 4, 6001, final=None)[-2:] == [(5000, 1), (6000, 1)]
    assert shared([(0, 1), (5500, 1)], 4, 6501)[-1] == (6500, 1)


def measure(content):
    args = dict(job.defaults(content), level=150, attack_speed=57.3,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
    cases = [("current", None)]
    for name, final in (("inclusive", True), ("exclusive", False), ("ordered", None)):
        cases.extend([(name, partial(shared, final=final)), ("compact-" + name, partial(compact, final=final))])
    for label, fn in cases:
        times = []
        with patch.object(rotation, "samples", partial(rotation.samples, shared=fn)):
            for _ in range(6):
                start = perf_counter()
                model = job._Model(args)
                times.append(1000 * (perf_counter() - start))
        if fn is None:
            baseline = model.total_dps
        if label.startswith("compact"):
            assert abs(model.total_dps / reference - 1) < 1e-12
        else:
            reference = model.total_dps
        print(content, label, round(100 * (model.total_dps / baseline - 1), 4),
              "pct", round(median(times[1:]), 2), "ms")


if __name__ == "__main__":
    check()
    for content in ("World Boss", "Breakthrough", "Equipment Dungeon"):
        measure(content)
