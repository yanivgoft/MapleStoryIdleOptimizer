"""Time a fresh planner process and fingerprint the full compute response.

Run from the repository root with Python 3.11. Repeat in separate processes
to avoid measuring the placement cache. Accepts either a validation record
or an inputs-only file with --job. No preset data is written to the repo.
"""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import CLASSES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preset", type=Path)
    parser.add_argument("--job", choices=CLASSES, help="class for an inputs-only file")
    parser.add_argument("--replan", action="store_true",
                        help="let the player planner choose holds, summon time and potion")
    args = parser.parse_args()
    record = json.loads(args.preset.read_text())
    job = args.job or record.get("job")
    if job not in CLASSES:
        parser.error("provide a validation record or specify --job")
    module = importlib.import_module("engine.classes." + job)
    preset = record.get("inputs", record)
    inputs = dict(module.defaults(preset["content_type"]), **preset)
    if args.replan:
        for key in ("timeline_hold", "timeline_summon", "timeline_potion"):
            inputs.pop(key, None)

    start = time.perf_counter()
    model = module.model(inputs)
    elapsed = time.perf_counter() - start
    result = json.dumps(model.result(), allow_nan=False)
    summary = dict(job=job, content=inputs["content_type"], seconds=round(elapsed, 3),
                   result_sha256=hashlib.sha256(result.encode()).hexdigest())
    if sys.platform in ("darwin", "linux"):
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        summary["peak_mib"] = round(peak / (1048576 if sys.platform == "darwin" else 1024), 1)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
