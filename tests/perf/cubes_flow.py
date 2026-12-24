#!/usr/bin/env python3
"""The flow of the Cubes tab as the web app drives it, through the API test client (in-process), with CPU seconds / model builds / requests per step.

    .venv/bin/python tests/perf/cubes_flow.py "Breakthrough" 40-2 [--track Potential|Both] [--no-plan-hint] [--stats-first] [--steps compute,prepare,rows,stat,gear]
    .venv/bin/python tests/perf/cubes_flow.py "World Boss"

What the web does (web/src/lib/cubesRunner.ts, CubesPanel.tsx): after the debounced compute (the answer carries `plan_hint`), pressing Calculate sends ONE `cubes/prepare` stream (inputs + gear +
`plan_hint` + `pool_hint`), then the rows in chunks of `CUBES_CHUNK_ROWS` = 3 (`only` = [{slot, potential_type}]) SEQUENTIALLY, each chunk repeating the body.  The default track is "Potential".
The owner's profile (`msi-profiles (4).json`: FP Mage, companion, artifacts, the 16 x 2 cube rows he typed) supplies the character and the gear; the committed fixtures of
`tests/golden/fp_mage_owner_*_inputs.json` are the fallback when the profile file is not on the machine.  CPU seconds = `time.process_time` of this process (every thread);
a "build" = one `ModelBase.__init__`.  Run with Python 3.11, PYTHONHASHSEED=0, on a quiet machine (the script prints the load average).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
PROFILE = Path(os.environ.get("MSI_OWNER_PROFILE", "/Users/yaniv/Downloads/msi-profiles (4).json"))
FIXTURE = {"Breakthrough": "breakthrough_40_2", "Chapter Boss": "chapter_boss", "World Boss": "world_boss"}
CHUNK = 3


class Meter:
    """CPU seconds, model builds and requests of one step."""
    builds = 0
    build_s = 0.0

    @classmethod
    def install(cls):
        from engine.common import model as M
        orig = M.ModelBase.__init__
        if getattr(orig, "_meter", False):
            return

        def init(self, inputs):
            t = time.process_time()
            try:
                return orig(self, inputs)
            finally:
                cls.builds += 1
                cls.build_s += time.process_time() - t
        init._meter = True
        M.ModelBase.__init__ = init


def owner_inputs(content, stage=None):
    import importlib
    module = importlib.import_module("engine.classes.fp_mage")
    if PROFILE.exists():
        st = json.load(open(PROFILE))["profiles"][0]["state"]
        base = dict(module.defaults(content))
        pc = st["perContent"][content]
        for k, v in pc.items():
            if v is not None and k in base:
                base[k] = v
        base["level"] = st["shared"]["level"]
        comp = pc["companion_choice"]
        base["companion_choice"] = comp
        base["companion_level"] = st["companions"]["levels"].get(comp, 0)
        base["artifacts"] = [dict(key=k, star=st["artifacts"].get(k, {}).get("star", 5)) for k in st["equippedArtifacts"][content] if k]
        cubes = st["cubes"]
    else:
        base = {k: v for k, v in json.load(open(REPO / "tests" / "golden" / f"fp_mage_owner_{FIXTURE[content]}_inputs.json")).items() if v is not None}
        cubes = {}
    for k in ("icy_mp", "rush_walk", "timeline_summon", "timeline_shield", "typed_includes_artifacts"):
        base.pop(k, None)
    if stage:
        base["world_boss_stage" if content == "World Boss" else "chapter_stage"] = stage
    return base, cubes


def gear_payload(cubes):
    """web/src/lib/cubes.ts `gearPayload`: every configured row in slot / type order."""
    from engine import cubes as C
    out = []
    for slot in C.CUBE_SLOTS:
        for t in C.POTENTIAL_TYPES:
            r = cubes.get(f"{slot}|{t}")
            if not r:
                continue
            out.append(dict(slot=slot, potential_type=t, rarity=r["rarity"], pity=max(0, int(r.get("pity") or 0)),
                            lines=[dict(stat=l["stat"], value=l.get("value") or 0) for l in r["lines"] if l["stat"] != "(none)"]))
    return out


def rows_of(gear, track):
    from engine import cubes as C
    types = C.POTENTIAL_TYPES if track == "Both" else (track,)
    have = {(g["slot"], g["potential_type"]) for g in gear}
    return [dict(slot=s, potential_type=t) for s in C.CUBE_SLOTS for t in types if (s, t) in have]


def lines(r):
    return [json.loads(x) for x in r.text.splitlines() if x.strip()]


class Web:
    """The web app's state of one profile: the last plan hint of the compute, the pool hint of the last stream."""

    def __init__(self, client, class_id="fp_mage", send_plan_hint=True):
        self.c, self.id = client, class_id
        self.plan_hint = None
        self.pool_hint = None
        self.send_plan_hint = send_plan_hint
        self.requests = 0

    def post(self, path, body):
        self.requests += 1
        return self.c.post(f"/api/classes/{self.id}/{path}", json=body)

    def _plan(self):
        return {"plan_hint": self.plan_hint} if (self.send_plan_hint and self.plan_hint) else {}

    def _pool(self):
        return {"pool_hint": self.pool_hint} if self.pool_hint else {}

    def compute(self, inputs):
        r = self.post("compute", {**inputs, **self._plan()})
        assert r.status_code == 200, r.text[:300]
        j = r.json()
        self.plan_hint = j.get("plan_hint") or self.plan_hint
        return j

    def stat_values(self, inputs, which=("stats",)):
        r = self.post("sensitivity?stream=1", {**inputs, "which": list(which), **self._plan()})
        assert r.status_code == 200, r.text[:300]
        ev = lines(r)
        done = ev[-1]
        if done.get("pool"):
            self.pool_hint = done["pool"]
        return ev

    def prepare(self, inputs, gear):
        r = self.post("cubes/prepare", {**inputs, "gear": gear, **self._pool(), **self._plan()})
        assert r.status_code == 200, r.text[:300]
        ev = lines(r)
        assert ev[-1]["event"] == "done", ev[-1]
        if ev[-1].get("pool"):
            self.pool_hint = ev[-1]["pool"]
        return ev

    def rows(self, inputs, gear, rows, chunk=CHUNK):
        out = []
        for i in range(0, len(rows), chunk):
            r = self.post("cubes", {**inputs, "gear": gear, "only": rows[i:i + chunk], **self._pool(), **self._plan()})
            assert r.status_code == 200, r.text[:300]
            out.append(r.json())
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("content", nargs="?", default="Breakthrough")
    ap.add_argument("stage", nargs="?")
    ap.add_argument("--track", default="Potential", choices=["Potential", "Bonus Potential", "Both"])
    ap.add_argument("--no-plan-hint", action="store_true")
    ap.add_argument("--stats-first", action="store_true", help="open the Stat values tab (the stats part) before the Cubes tab")
    ap.add_argument("--steps", default="compute,prepare,rows,stat,gear")
    ap.add_argument("--stat", default="boss_damage")
    ap.add_argument("--factor", type=float, default=1.10)
    ap.add_argument("--json", help="write the step table here")
    ap.add_argument("--cprofile", help="step name to profile (prints the top of cProfile)")
    a = ap.parse_args()
    os.environ.setdefault("MSI_INCLUDE_UNPUBLISHED", "1")
    from fastapi.testclient import TestClient
    from api.main import create_app
    from api.settings import Settings
    from engine.common import placement
    Meter.install()
    kw = {k: 0 for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute")}
    client = TestClient(create_app(Settings(**kw)))
    web = Web(client, send_plan_hint=not a.no_plan_hint)
    inputs, cubes = owner_inputs(a.content, a.stage)
    if not cubes:
        print("no profile file: the cube gear of the profile is missing")
        return 2
    gear = gear_payload(cubes)
    mp_lines = sum((l["value"] or 0) for g in gear for l in g["lines"] if l["stat"] == "Max MP %")
    with_mp = dict(inputs, mp_pct_potentials=mp_lines) if mp_lines > 0 else dict(inputs)
    rows = rows_of(gear, a.track)
    steps = set(a.steps.split(","))
    table = []
    import cProfile
    import pstats

    def step(name, fn):
        placement.STATS.update(builds=0)
        Meter.builds, Meter.build_s, web.requests = 0, 0.0, 0
        pr = cProfile.Profile() if a.cprofile == name else None
        t = time.process_time()
        w = time.perf_counter()
        if pr:
            pr.enable()
        res = fn()
        if pr:
            pr.disable()
        cpu, wall = time.process_time() - t, time.perf_counter() - w
        table.append(dict(step=name, cpu=round(cpu, 2), wall=round(wall, 2), builds=Meter.builds, build_s=round(Meter.build_s, 2), search_builds=placement.STATS["builds"], requests=web.requests))
        print("%-46s cpu %7.2f s  wall %7.2f s  builds %5d (%5.2f s)  search builds %4d  requests %3d" % (name, cpu, wall, Meter.builds, Meter.build_s, placement.STATS["builds"], web.requests), flush=True)
        if pr:
            pstats.Stats(pr).sort_stats("cumulative").print_stats(40)
        return res

    print("load average %s; content %s %s; %d gear rows, %d rows to calculate (track %s), plan hint %s, Max MP %% lines %s" %
          (os.getloadavg(), a.content, a.stage or "", len(gear), len(rows), a.track, "off" if a.no_plan_hint else "on", mp_lines))
    if "compute" in steps:
        step("compute (cold)", lambda: web.compute(inputs))
    if a.stats_first:
        step("Stat values stream (stats part)", lambda: web.stat_values(dict(inputs, **({"mp_pct_potentials": mp_lines} if mp_lines else {}))))
    if "prepare" in steps:
        step("cubes/prepare", lambda: web.prepare(with_mp, gear))
    if "rows" in steps:
        step("cubes: %d rows in %d requests" % (len(rows), (len(rows) + CHUNK - 1) // CHUNK), lambda: web.rows(with_mp, gear, rows))
        step("cubes: the same rows again (all cached)", lambda: web.rows(with_mp, gear, rows))
    if "gear" in steps:
        # edit ONE gear row and press Calculate again: prepare + every row (only the edited one is new).  (a) a linear line (Damage % +5 on ring|Potential: no model run), (b) a Critical Rate line
        # (gloves|Bonus Potential 6 -> 9: new base totals of a curve stat), (c) a Max MP % line (legs|Bonus 6 -> 9: another pricing key, every row is new)
        def edited(slot, ptype, line_stat, delta):
            g2 = json.loads(json.dumps(gear))
            for g in g2:
                if g["slot"] == slot and g["potential_type"] == ptype:
                    for l in g["lines"]:
                        if l["stat"] == line_stat:
                            l["value"] = (l["value"] or 0) + delta
                            break
            return g2
        for label, slot, ptype, stat, delta in (("linear line", "ring", "Potential", "Damage %", 5), ("Critical Rate line", "chest", "Potential", "Critical Rate %", 3), ("Max MP % line", "legs", "Bonus Potential", "Max MP %", 3)):
            g2 = edited(slot, ptype, stat, delta)
            mp2 = sum((l["value"] or 0) for g in g2 for l in g["lines"] if l["stat"] == "Max MP %")
            wm = dict(inputs, mp_pct_potentials=mp2) if mp2 > 0 else dict(inputs)
            step("edit %s (%s|%s): prepare" % (label, slot, ptype), lambda wm=wm, g2=g2: web.prepare(wm, g2))
            step("edit %s: rows" % label, lambda wm=wm, g2=g2: web.rows(wm, g2, rows))
    if "stat" in steps:
        inputs2 = dict(inputs, **{a.stat: inputs[a.stat] * a.factor})
        with_mp2 = dict(inputs2, mp_pct_potentials=mp_lines) if mp_lines > 0 else dict(inputs2)
        step("edit one stat (%s x%.2f): compute" % (a.stat, a.factor), lambda: web.compute(inputs2))
        step("edit one stat: prepare", lambda: web.prepare(with_mp2, gear))
        step("edit one stat: rows", lambda: web.rows(with_mp2, gear, rows))
    tot = sum(r["cpu"] for r in table)
    print("TOTAL cpu %.2f s" % tot)
    if a.json:
        json.dump(table, open(a.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
