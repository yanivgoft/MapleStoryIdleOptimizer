#!/usr/bin/env python3
"""What a compute costs per content, and what the WARM START saves there: the measurement behind ``warm.CHEAP_CONTENTS`` (docs/performance_2026-12-24.md "Cheap contents").

For every placed content, in a FRESH process (cold memos), CPU seconds (``time.process_time``) and model builds of

  * COLD     the first ``compute`` of the character,
  * REPEATED the same compute after a small stat change (boss damage x 1.10), the full search, no hint (what the app does without a hint),
  * WARM     the same changed compute with the signed-hint plan state of the first one (the warm start; ``warm.CHEAP_CONTENTS`` is emptied for this measurement),

and the verdict "cheap" = the cold compute is at most ``--limit-s`` seconds (default 4: the warm start then saves about a second and a refused change pays the failed attempt on top of a search that short).

    python3 tests/perf/content_cost.py [--class fp_mage] [--contents "Weapon Dungeon" ...] [--limit-s 4] [--factor 1.10]

The characters are those of ``warm_matrix.base_inputs`` (the owner's committed fixtures for Breakthrough 40-2 / Chapter Boss / World Boss, the late-game sample with Total MP 12 000 for the dungeons).  Python 3.11, PYTHONHASHSEED=0.
Run it on a quiet machine and say so: CPU seconds stay comparable under load, but a loaded machine inflates them (cache contention).
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))

CONTENTS = ("Weapon Dungeon", "EXP Dungeon", "Equipment Dungeon", "Enhancement Dungeon", "Hero Dungeon", "Chapter Boss", "World Boss", "Breakthrough")


def one(cls, content, factor):
    """Measure one content in this process (cold memos): the numbers as a dict."""
    import warm_matrix
    from engine import plan_hint
    from engine.common import placement, warm
    warm.CHEAP_CONTENTS = ()                                  # the measurement is of the warm start itself
    module, d = warm_matrix.base_inputs(cls, content)
    d["timeline_mode"] = "Timeline"

    def run(inputs):
        b0 = placement.STATS["builds"]
        t = time.process_time()
        r = module.compute(inputs)
        return r, time.process_time() - t, placement.STATS["builds"] - b0

    _r, cold, cold_builds = run(d)
    state = plan_hint.state_of(module, d)
    d2 = dict(d, boss_damage=d["boss_damage"] * factor)
    placement._CACHE.clear()
    _r, repeated, repeated_builds = run(d2)
    placement._CACHE.clear()
    w0 = placement.STATS["warm"]
    _r, warm_s, warm_builds = run(dict(d2, _plan_hint=state))
    return dict(content=content, cold_s=cold, cold_builds=cold_builds, repeated_s=repeated, repeated_builds=repeated_builds, warm_s=warm_s, warm_builds=warm_builds,
                warm_taken=placement.STATS["warm"] - w0, state=bool(state))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--class", dest="cls", default="fp_mage")
    ap.add_argument("--contents", nargs="*", default=list(CONTENTS))
    ap.add_argument("--limit-s", type=float, default=4.0)
    ap.add_argument("--factor", type=float, default=1.10)
    ap.add_argument("--one", help="(internal) measure this content in this process and print JSON")
    a = ap.parse_args()
    if a.one:
        print("RESULT " + json.dumps(one(a.cls, a.one, a.factor)))
        return
    env = dict(os.environ, PYTHONHASHSEED="0")
    print("load average", os.getloadavg())
    rows = []
    for content in a.contents:
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--class", a.cls, "--factor", str(a.factor), "--one", content], env=env, capture_output=True, text=True)
        line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")]
        if not line:
            print(f"{content}: FAILED\n{p.stdout[-500:]}\n{p.stderr[-1500:]}")
            continue
        rows.append(json.loads(line[-1][7:]))
    from engine.common import warm
    print(f"{'content':22s} {'cold s':>7s} {'builds':>6s} {'repeated s':>10s} {'warm s':>7s} {'warm builds':>11s} {'taken':>5s}  verdict (limit {a.limit_s:g} s)      in warm.CHEAP_CONTENTS")
    for r in rows:
        cheap = r["cold_s"] <= a.limit_s
        print(f"{r['content']:22s} {r['cold_s']:7.1f} {r['cold_builds']:6d} {r['repeated_s']:10.1f} {r['warm_s']:7.1f} {r['warm_builds']:11d} {r['warm_taken']:5d}  {'cheap' if cheap else 'keeps the warm start':26s} "
              f"{'yes' if r['content'] in warm.CHEAP_CONTENTS else 'no'}")


if __name__ == "__main__":
    main()
