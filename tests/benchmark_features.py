"""Measure one stat table, equipment swap and cube request per class.

Run with Python 3.11 from the repo root. Each class starts a fresh interpreter.
The requests share a character pool in order, as they can in one API worker.
"""
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path.cwd()))
from engine import CLASSES, cubes


def measure(job):
    from api import features, registry, pool

    module = importlib.import_module("engine.classes." + job)
    entry = registry.ClassEntry(job, module)
    inputs = dict(module.defaults("World Boss"), level=150, flat_attack=300000,
                  attack_pct=400, attack_speed=70, crit_rate=80, crit_damage=150,
                  final_damage=60, damage=300, boss_damage=200, min_damage=110,
                  max_damage=150, def_pen=30, total_mp=18000, mp_regen=5,
                  companion_choice="Bishop", companion_level=2)
    service = features.PricingService(pool=pool.CharacterPool())
    current = dict(attack=5000, lines=[("Critical Damage %", 5)])
    new = dict(attack=5500, lines=[("Attack Speed %", 4)])
    gear = cubes.default_gear()
    row = {"class": job}
    for name, fn in (
        ("stats", lambda: pool.stats_result(service.pool, entry, inputs, 0)),
        ("equipment", lambda: features.run_equipment(service, entry, inputs, current, new)),
        ("cubes", lambda: features.run_cubes(service, entry, inputs, gear, range(len(gear)))),
    ):
        start = time.perf_counter()
        result = fn()
        row[name] = round(time.perf_counter() - start, 4)
        row[name + "_sha256"] = hashlib.sha256(json.dumps(result, allow_nan=False).encode()).hexdigest()
    row["stats_builds"] = service.pool.started
    return row


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for job in CLASSES:
            subprocess.run([sys.executable, __file__, job], check=True)
    elif len(sys.argv) == 2 and sys.argv[1] in CLASSES:
        print(json.dumps(measure(sys.argv[1])), flush=True)
    else:
        sys.exit("Pass a class ID or omit it to benchmark every class.")
