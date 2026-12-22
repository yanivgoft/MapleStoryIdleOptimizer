"""Compare rotation scores across builds. Run from the root with Python 3.11."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import CLASSES
from engine.common import placement as P
from engine.common.companion import EARLIEST_SUMMON
from engine.common.timeline import MUSIC_SUMMON


def measure(case):
    job, content, sweep = case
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
    result = job, content, score, round(elapsed, 3), (chosen.companion_result or {}).get("s")
    if not sweep:
        return result

    # Keep player holds, replay the companion on auto, and include the
    # chosen fractional time so ties and fractional winners have zero gap.
    holds = tuple(e for e in plan if e[0] != MUSIC_SUMMON)
    best, when = score, result[-1]
    ref = P.branch_totals(plain)
    for at in range(int(EARLIEST_SUMMON), int(chosen.fight_duration)):
        trial = module.model(dict(inputs, timeline_hold=holds, timeline_summon=at))
        value = P.objective(trial, ref)
        if value > best:
            best, when = value, at
    return *result, when, 100 * (best / score - 1)


if __name__ == "__main__":
    from engine.classes import hero
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summons", action="store_true",
                        help="World Boss only, compare each whole-second summon with the chosen plan")
    args = parser.parse_args()
    contents = ["World Boss"] if args.summons else hero.schema()["content_types"]
    cases = [(job, content, args.summons) for content in contents for job in CLASSES]
    columns = ["class", "content", "score_ratio", "search_seconds", "summon_seconds"]
    if args.summons:
        columns += ["best_summon_seconds", "remaining_gain_pct"]
    print(*columns, sep="\t")
    with ProcessPoolExecutor(4) as pool:
        for result in pool.map(measure, cases):
            print(*result, sep="\t", flush=True)
