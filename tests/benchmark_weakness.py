"""Fixed synthetic HP pressure, same normal damage scale for both replay modes."""
from pathlib import Path
from statistics import median
import sys
from timeit import repeat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.classes import corsair, hero, paladin, wind_archer
from engine.common.rush_replay import report


def measure(module):
    inputs = dict(module.defaults("Breakthrough"), level=150, attack_speed=57.3,
                  timeline_mode="Timeline", timeline_hold=(), chapter_stage="39-2",
                  _no_sweet_spot=True)
    model = module._Model(inputs)
    scale = (0.8 / report(model)["removed_fraction"], 1.)
    rules = model.pack_weakness
    samples = {False: [], True: []}
    results = {}
    for i in range(6):
        for enabled in (bool(i % 2), not bool(i % 2)):
            model.pack_weakness = rules if enabled else None
            result = report(model, scale=scale)
            outcome = result["killed"], round(result["removed_fraction"], 5)
            if results.setdefault(enabled, outcome) != outcome:
                raise AssertionError("Nondeterministic replay")
            samples[enabled].append(250 * repeat(lambda: report(model, scale=scale), number=4, repeat=1)[0])
    for enabled in (False, True):
        print(module.CLASS_ID, "per target" if enabled else "global", *results[enabled],
              round(median(samples[enabled]), 3), "ms")


if __name__ == "__main__":
    for job in (corsair, wind_archer, paladin, hero):
        measure(job)
