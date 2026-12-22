"""Compare rotation scores across builds. Run from the root with Python 3.11."""
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import CLASSES
from engine.common import placement as P


def measure(case):
    job, content = case
    module = import_module("engine.classes." + job)
    inputs = dict(module.defaults(content), level=200, damage=300, attack_speed=57.3,
                  companion_choice="Bishop", companion_level=4, timeline_potion=None,
                  artifacts=[dict(key=k, star=s) for k, s in
                             (("old_music_box", 1), ("peach_tree", 1), ("hexagon_necklace", 5))])
    plain = module.model(dict(inputs, timeline_hold=()))
    start = time.perf_counter()
    plan = P._choose(module.model, inputs)
    elapsed = time.perf_counter() - start
    chosen = module.model(dict(inputs, timeline_hold=plan))
    score = P.objective(chosen, P.branch_totals(plain))
    return job, content, score, round(elapsed, 3), (chosen.companion_result or {}).get("s")


if __name__ == "__main__":
    from engine.classes import hero
    cases = [(job, content) for content in hero.schema()["content_types"] for job in CLASSES]
    with ProcessPoolExecutor(4) as pool:
        for result in pool.map(measure, cases):
            print(*result, sep="\t", flush=True)
