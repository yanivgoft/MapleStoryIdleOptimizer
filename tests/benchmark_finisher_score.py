"""Check every branch and compare median fixed-plan scoring time. Run with Python 3.11."""
from pathlib import Path
import sys
from statistics import median
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.classes import fp_mage, shadower
from engine.common.finisher_score import score_companion, _build


def measure(module, repeats=3):
    args = dict(module.defaults("World Boss"), level=150, attack_speed=57.3,
                companion_choice="Shadower", companion_level=4, timeline_summon=6,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
    times = {name: [] for name in ("single", "all", "reuse")}
    runs = dict(single=lambda: _build(module, args).total_dps,
                all=lambda: score_companion(module, args, reuse=False),
                reuse=lambda: score_companion(module, args))
    for i in range(repeats + 1):
        values = {}
        for name in (list(runs) if i % 2 else reversed(runs)):
            start = perf_counter()
            values[name] = runs[name]()
            elapsed = perf_counter() - start
            if i:
                times[name].append(elapsed * 1000)
        if values["all"] != values["reuse"]:
            raise AssertionError("Branch probability, child IDs or DPS changed")
    dps, rows = values["all"]
    print(module.__name__, len(rows), "outcomes", "DPS change %",
          round(100 * (dps / values["single"] - 1), 6),
          "median ms", {name: round(median(samples), 2) for name, samples in times.items()})


if __name__ == "__main__":
    for module in (fp_mage, shadower):
        measure(module)
