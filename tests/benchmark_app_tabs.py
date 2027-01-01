"""Time the local app API from Calculator through Equipment Compare.

From the repo root with the API dependencies installed:
    PYTHONHASHSEED=0 python3 tests/benchmark_app_tabs.py [shadower corsair ...]

One fresh interpreter per class. Each tab shares the same worker and planner
hint. This measures request wall time, excluding network and browser paint.
"""
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import CLASSES, cubes


def measure(job):
    from api.tests.test_cubes_prepare import make_client

    profile = dict(level=150, content_type="World Boss", timeline_mode="Timeline",
                   attack_speed=57.3, companion_choice="Shadower", companion_level=4,
                   flat_attack=300000)
    gear = [dict(row, rarity="epic", lines=[dict(stat="Damage %", value=3)])
            for row in cubes.default_gear()]
    refs = [{k: row[k] for k in ("slot", "potential_type")} for row in gear]
    result = {"class": job}

    with make_client() as client:
        def request(path, **fields):
            response = client.post(f"/api/classes/{job}/{path}", json={**profile, **fields},
                                   headers={"accept-encoding": "identity"})
            response.raise_for_status()
            if "ndjson" in response.headers["content-type"]:
                events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
                if events[-1]["event"] != "done":
                    raise RuntimeError(events[-1])
                return events
            return response.json()

        start = perf_counter()
        answer = request("compute")
        result["calculator_s"] = perf_counter() - start
        if answer.get("plan_hint"):
            profile["plan_hint"] = answer["plan_hint"]

        start = perf_counter()
        events = request("sensitivity?stream=1", which=["stats", "artifacts"])
        result["stat_values_s"] = perf_counter() - start
        result["first_row_server_s"] = next((e["t"] for e in events if e["event"] == "row"), None)

        start = perf_counter()
        request("cubes/prepare", gear=gear)
        count = 0
        for offset in range(0, len(refs), 3):
            batch = request("cubes", gear=gear, only=refs[offset:offset + 3])
            count += len(batch["rows"])
            if offset == 0:
                result["first_cube_batch_s"] = perf_counter() - start
        result["cubes_s"] = perf_counter() - start
        if count != len(refs):
            raise RuntimeError(f"Expected {len(refs)} cube rows, got {count}")

        start = perf_counter()
        request("equipment-compare", current={}, new=dict(lines=[dict(stat="Attack Speed %", value=4)]))
        result["equipment_s"] = perf_counter() - start
    return result


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        print(json.dumps(measure(sys.argv[2])))
    else:
        for job in sys.argv[1:] or CLASSES:
            if job not in CLASSES:
                raise SystemExit(f"Unknown class {job}")
            subprocess.run([sys.executable, __file__, "--worker", job], check=True)
