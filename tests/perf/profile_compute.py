#!/usr/bin/env python3
"""Cold compute vs the same compute again after ONE small stat change ("steady state"), with a per-stage table (calls, seconds, model builds, ms per build).

    python3 tests/perf/profile_compute.py [content] [stage] [--stat boss_damage] [--factor 1.10] [--cprofile] [--inputs path.json]

Without ``--inputs`` the committed owner inputs of ``tests/golden/fp_mage_owner_*_inputs.json`` are used (Breakthrough 40-2 / Chapter Boss / World Boss); ``stage`` overrides the chapter-stage
(Breakthrough, Chapter Boss) or the World Boss stage.  Run it on a quiet machine (timings are wall clock; say so when it was not) with Python 3.11 and PYTHONHASHSEED=0.
"""
import argparse
import cProfile
import json
import os
import pstats
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
OWNER = {"Breakthrough": "breakthrough_40_2", "Chapter Boss": "chapter_boss", "World Boss": "world_boss"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("content", nargs="?", default="Breakthrough")
    ap.add_argument("stage", nargs="?")
    ap.add_argument("--stat", default="boss_damage")
    ap.add_argument("--factor", type=float, default=1.10)
    ap.add_argument("--inputs")
    ap.add_argument("--cprofile", action="store_true")
    ap.add_argument("--class", dest="cls", default="fp_mage")
    a = ap.parse_args()
    import importlib
    import stages
    from engine.common import placement
    module = importlib.import_module(f"engine.classes.{a.cls}")
    path = a.inputs or REPO / "tests" / "golden" / f"fp_mage_owner_{OWNER[a.content]}_inputs.json"
    d = {k: v for k, v in json.load(open(path)).items() if v is not None}
    d["typed_includes_artifacts"] = True
    if a.stage:
        d["world_boss_stage" if a.content == "World Boss" else "chapter_stage"] = a.stage
    stages.install()

    def one(label, inputs, profile):
        stages.reset()
        placement.STATS.update(builds=0, chips=0, summons=0, pinned=0)
        pr = cProfile.Profile() if profile else None
        t = time.perf_counter()
        if pr:
            pr.enable()
        r = module.compute(inputs)
        if pr:
            pr.disable()
        dt = time.perf_counter() - t
        stages.report(dt, "%s: boss %.4e normal %.4e" % (label, r["boss_dps"], r["normal_dps"]))
        if pr:
            pstats.Stats(pr).sort_stats("tottime").print_stats(25)
        return dt

    print("load average", os.getloadavg())
    cold = one("COLD", d, a.cprofile)
    d2 = dict(d, **{a.stat: d[a.stat] * a.factor})
    steady = one("SECOND (%s x%.2f)" % (a.stat, a.factor), d2, False)
    print("SUMMARY %s cold %.1f s second %.1f s (%.0f %%)" % (a.content, cold, steady, 100 * steady / cold))


if __name__ == "__main__":
    main()
