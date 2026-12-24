#!/usr/bin/env python3
"""CPU seconds and model builds of an owner profile (the Excel-import JSON the web app exports): the cold compute, the same compute again, one small stat edit, and the Stat values stream.

    python3 tests/perf/owner_profile_cost.py compute "Chapter Boss"            [--profile PATH]
    python3 tests/perf/owner_profile_cost.py compute "Breakthrough" 32-2
    python3 tests/perf/owner_profile_cost.py rows "Breakthrough" 40-2 --total-mp 19349      (units per 1 % of the stat rows + a sha256 of the whole row dump)

One process per call (cold = nothing memoised); CPU = ``time.process_time`` of the process; a build = one ``ModelBase.__init__``.  Run it on a quiet machine, Python 3.11, PYTHONHASHSEED=0 - other jobs
inflate the seconds by 10 - 25 %, never the builds.  Used for docs/performance_2026-12-24.md section 14 (the constant MP potion rule): the same call on the tree before and after.  ``rows`` at
``--total-mp 99999999`` must print the same sha256 before and after any change of the MP potion / MP rules (unlimited-MP bit-identity).
The profile defaults to ``$MSI_OWNER_IMPORT`` or ``~/Downloads/Fire_Poison_Arch_Mage_Excel_import_ (1).json`` (FP Mage; content, stage, companion and artifacts come from its ``perContent``).
"""
import argparse
import hashlib
import importlib
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
DEFAULT = os.environ.get("MSI_OWNER_IMPORT", str(Path.home() / "Downloads" / "Fire_Poison_Arch_Mage_Excel_import_ (1).json"))
ROWS = ("skill_lvl_4th", "skill_lvl_all", "attack_speed", "buff_duration_increase_pct", "skill_cooldown_decrease", "mp_flat", "mp_pct_equips")


def owner_inputs(path, content, **over):
    state = json.load(open(path))["profiles"][0]["state"]
    module = importlib.import_module("engine.classes.fp_mage")
    base = dict(module.defaults(content))
    per = state["perContent"][content]
    for key, value in per.items():
        if value is not None and key in base:
            base[key] = value
    base["level"] = state["shared"]["level"]
    base["companion_choice"] = per["companion_choice"]
    base["companion_level"] = state["companions"]["levels"].get(per["companion_choice"], 0)
    base["artifacts"] = [dict(key=k, star=state["artifacts"].get(k, {}).get("star", 5)) for k in state["equippedArtifacts"][content] if k]
    base["typed_includes_artifacts"] = True
    for key in ("icy_mp", "rush_walk", "timeline_summon", "timeline_shield"):
        base.pop(key, None)
    base.update(over)
    return module, base


def count_builds():
    from engine.common import model as M
    counter = [0]
    original = M.ModelBase.__init__

    def init(self, inputs):
        counter[0] += 1
        return original(self, inputs)
    M.ModelBase.__init__ = init
    return counter


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["compute", "rows"])
    ap.add_argument("content")
    ap.add_argument("stage", nargs="?")
    ap.add_argument("--profile", default=DEFAULT)
    ap.add_argument("--total-mp", type=float)
    a = ap.parse_args()
    over = {}
    if a.stage:
        over["world_boss_stage" if a.content == "World Boss" else "chapter_stage"] = a.stage
    if a.total_mp is not None:
        over["total_mp"] = a.total_mp
    module, base = owner_inputs(a.profile, a.content, **over)
    builds = count_builds()
    if a.what == "compute":
        out = []
        for label, inputs in (("cold", base), ("repeat", dict(base)), ("boss_damage +10 %", dict(base, boss_damage=base["boss_damage"] * 1.10))):
            b0, t0 = builds[0], time.process_time()
            result = module.compute(inputs)
            out.append(dict(label=label, cpu=round(time.process_time() - t0, 2), builds=builds[0] - b0, boss=result["boss_dps"], normal=result["normal_dps"],
                            potions_s=[round(at / 1000, 1) for at, _ in (result.get("timeline") or {}).get("potions", [])][:8]))
        print(json.dumps(dict(content=a.content, stage=over, runs=out)))
    else:
        from engine import sensitivity
        t0 = time.process_time()
        res = sensitivity.run(module, base, which=["stats"])
        rows = {r["key"]: r for r in res["stats"]["rows"]}
        units = {k: (round(rows[k]["units_per_1pct"], 3) if rows[k].get("units_per_1pct") is not None else None) for k in ROWS if k in rows}
        blob = json.dumps(res["stats"]["rows"], sort_keys=True, default=str)
        print(json.dumps(dict(content=a.content, total_mp=base.get("total_mp"), cpu=round(time.process_time() - t0, 1), builds=builds[0], units=units, sha256=hashlib.sha256(blob.encode()).hexdigest()[:16])))


if __name__ == "__main__":
    main()
