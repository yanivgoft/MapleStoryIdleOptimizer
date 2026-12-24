#!/usr/bin/env python3
"""Speed and accuracy of the Cubes pricing modes (docs/performance_2026-12-24.md "Cube pricing").

    .venv/bin/python tests/perf/cubes_accuracy.py run "Breakthrough" 40-2 --mode exact --out /tmp/acc            # one mode in THIS process: CPU, builds, rows -> /tmp/acc/<content>_<mode>.json
    .venv/bin/python tests/perf/cubes_accuracy.py compare "Breakthrough" 40-2 --ref exact --modes local cdr2 --out /tmp/acc

Each mode runs in a process of its own (the engine memoises potion choices / knots per process: a second mode in the same process would find the first one's work).  The rows are the 32 rows (both tracks)
of the owner's gear through the API service layer (``PricingService.prepare_events`` + ``run_cubes``, 3 rows per call like the web), the character is the owner's saved one for that content.
Modes (switches default OFF in production):
  exact      today's pricing                       (the reference)
  local      knots choose the MP-potion moment by the LOCAL search (``LineRunner.knot_local_potion``)
  cdr2       the Cooldown Decrease chain verification plays 2 proposals per value instead of 5 (``sensitivity.MAX_VERIFY``)
  local+cdr2 both
  reuse / reuse+value   the neighbour-reuse PROTOTYPE (``tests/perf/cubes_neighbour_reuse.patch``, not part of the engine): with ``--prime --edit KEY:FACTOR`` the character BEFORE the edit is priced first in the
             same process, then the edited one reuses its knots' potion decisions (``reuse``) and, after one validating real run per stat group, its model runs scaled to the new anchor (``reuse+value``)
What the owner reads off a row (compared): ``current_value_pct`` (what the worn lines are worth), ``row_loss_pct`` (what removing them costs), ``line_loss_pct`` (per line), ``milestone_ev_pct`` at
5 / 25 / 100 / 300 / 1000 cubes (expected gain after n cubes, % DPS), ``smallest_n`` and the verdict at 100 cubes.  Differences in PERCENTAGE POINTS of DPS.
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
sys.path.insert(0, str(HERE))
os.environ.setdefault("MSI_INCLUDE_UNPUBLISHED", "1")

MODES = {"exact": {}, "local": {"local": True}, "cdr2": {"verify": 2}, "local+cdr2": {"local": True, "verify": 2}, "reuse": {"reuse": True}, "reuse+value": {"reuse": True, "value": True}}
MILESTONES = (5, 25, 100, 300, 1000)


def _edit(inputs, edit):
    if not edit:
        return inputs
    key, factor = edit.split(":")
    return dict(inputs, **{key: inputs[key] * float(factor)})


def run_mode(content, stage, mode, out, edit=None, prime=False):
    import cubes_flow as CF
    from api.main import create_app
    from api.settings import Settings
    from api import validation, features
    from engine import line_pricing, sensitivity
    flags = MODES[mode]
    line_pricing.LineRunner.knot_local_potion = bool(flags.get("local"))
    if flags.get("reuse"):
        assert hasattr(line_pricing, "DECISION_REUSE"), "the neighbour-reuse prototype is not applied (tests/perf/cubes_neighbour_reuse.patch)"
        line_pricing.DECISION_REUSE = True
        line_pricing.VALUE_REUSE = bool(flags.get("value"))
    if "verify" in flags:
        sensitivity.MAX_VERIFY = flags["verify"]
    CF.Meter.install()
    kw = {k: 0 for k in ("rate_limit_per_minute", "rate_limit_sens_per_minute", "rate_limit_cubes_per_minute", "rate_limit_compare_per_minute")}
    inputs0, cubes = CF.owner_inputs(content, stage)
    gear_all = CF.gear_payload(cubes)
    mp_lines = sum((l["value"] or 0) for g in gear_all for l in g["lines"] if l["stat"] == "Max MP %")

    def measure(inputs, tag, state=None):
        app = create_app(Settings(**kw))                          # (fresh service caches; the engine's process memos stay: that is what a running server has)
        entry, service = app.state.classes["fp_mage"], app.state.pricing
        body = dict(inputs, mp_pct_potentials=mp_lines, gear=gear_all)
        compute_body, extras = features.split_body(body, features.CUBES_EXTRA_KEYS)
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, compute_body)
        assert not errors, errors
        gear, _o, _e = features.validate_cubes_extras(dict(extras, only=[]))
        if state is not None:
            clean["_plan_hint"] = state                                # (what the web sends: the plan state of the compute before the edit -> the warm start, the same plan structure)
        entry.compute(clean)                                           # (the plan the pricing reads: made once, outside the measurement)
        plan_state = entry.plan_state(clean)
        pct, mp = features.companion_pct(gear), features.mp_pct(gear)
        CF.Meter.builds, CF.Meter.build_s = 0, 0.0
        t0 = time.process_time()
        for _event in service.prepare_events(entry, clean, pct, mp):
            pass
        t_prepare, b_prepare = time.process_time() - t0, CF.Meter.builds
        rows = CF.rows_of(gear, "Both")
        idx = {(g["slot"], g["potential_type"]): i for i, g in enumerate(gear)}
        t1, b1 = time.process_time(), CF.Meter.builds
        got = {}
        for i in range(0, len(rows), 3):
            ids = [idx[(r["slot"], r["potential_type"])] for r in rows[i:i + 3]]
            got.update(features.run_cubes(service, entry, clean, gear, ids, None, "fp_mage"))
        t_rows, b_rows = time.process_time() - t1, CF.Meter.builds - b1
        print("   %s: prepare %5.2f s (%3d builds)  rows %5.2f s (%3d builds; time inside builds %.2f s)" % (tag, t_prepare, b_prepare, t_rows, b_rows, CF.Meter.build_s), flush=True)
        return dict(prepare_cpu=t_prepare, prepare_builds=b_prepare, rows_cpu=t_rows, rows_builds=b_rows, payload=features.cubes_payload("fp_mage", got), _state=plan_state)
    state = None
    if prime:
        state = measure(inputs0, "prime (the character before the edit)")["_state"]
    elif edit:                                                         # (the reference of an edit: the same plan state the web would send, from the compute of the character before it)
        from engine.classes import fp_mage as _fp
        body0 = dict(inputs0, mp_pct_potentials=mp_lines, gear=gear_all)
        cb0, _x0 = features.split_body(body0, features.CUBES_EXTRA_KEYS)
        entry0 = create_app(Settings(**kw)).state.classes["fp_mage"]
        clean0, _e0 = validation.validate_inputs(entry0.schema, entry0.defaults, cb0)
        entry0.compute(clean0)
        state = entry0.plan_state(clean0)
    res = measure(_edit(inputs0, edit), "measured" + (" (edit %s)" % edit if edit else ""), state)
    res.pop("_state", None)

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    name = f"{content.replace(' ', '_')}{'_' + stage if stage else ''}{'_' + edit.replace(':', '') if edit else ''}_{mode}.json"
    json.dump(dict(mode=mode, edit=edit, **res), open(out / name, "w"), sort_keys=True)
    print("%-11s prepare %5.2f s (%3d builds)  rows %5.2f s (%3d builds, 32 rows)  load %.1f" % (mode, res["prepare_cpu"], res["prepare_builds"], res["rows_cpu"], res["rows_builds"], os.getloadavg()[0]))


def _metrics(row):
    ms = {str(k): v for k, v in row["milestone_ev_pct"].items()}
    out = {"current_value_pct": row["current_value_pct"], "row_loss_pct": row["row_loss_pct"]}
    for i, v in enumerate(row["line_loss_pct"]):
        if v is not None:
            out[f"line_loss_pct[{i}]"] = v
    for n in MILESTONES:
        if str(n) in ms:
            out[f"ev_pct@{n}"] = ms[str(n)]
        else:                                                      # (the curve has every n)
            out[f"ev_pct@{n}"] = row["ev_pct_by_cubes"][n]
    return out


def compare(content, stage, ref, modes, out, edit=None):
    stem = f"{content.replace(' ', '_')}{'_' + stage if stage else ''}{'_' + edit.replace(':', '') if edit else ''}"
    base = json.load(open(Path(out) / f"{stem}_{ref}.json"))
    print("%s %s: reference '%s' prepare %.2f s + rows %.2f s = %.2f s" % (content, stage or "", ref, base["prepare_cpu"], base["rows_cpu"], base["prepare_cpu"] + base["rows_cpu"]))
    ref_rows = {(r["slot"], r["potential_type"]): r for r in base["payload"]["rows"]}
    for mode in modes:
        got = json.load(open(Path(out) / f"{stem}_{mode}.json"))
        diffs, worst, verdict_changes, n_changes = [], (0.0, None), 0, 0
        for key, row in ((( r["slot"], r["potential_type"]), r) for r in got["payload"]["rows"]):
            a, b = _metrics(ref_rows[key]), _metrics(row)
            for m in a:
                d = abs(a[m] - b[m])
                diffs.append(d)
                if d > worst[0]:
                    worst = (d, f"{key[0]}/{key[1]} {m}: {a[m]:.4f} -> {b[m]:.4f}")
            if (ref_rows[key]["smallest_n"] is None) != (row["smallest_n"] is None) or (ref_rows[key]["smallest_n"] or 0) // 10 != (row["smallest_n"] or 0) // 10:
                n_changes += 1
            ev_a, ev_b = ref_rows[key]["ev_pct_by_cubes"][100], row["ev_pct_by_cubes"][100]
            if (ev_a >= 1) != (ev_b >= 1) or (ev_a >= 0.1) != (ev_b >= 0.1):
                verdict_changes += 1
        total = got["prepare_cpu"] + got["rows_cpu"]
        print("  %-11s prepare %.2f + rows %.2f = %.2f s (%.0f %% of reference)   mean |diff| %.4f pp, worst %.3f pp (%s); verdict (yes/maybe/no at 100 cubes) changed in %d rows, smallest N moved by >= 10 in %d rows" %
              (mode, got["prepare_cpu"], got["rows_cpu"], total, 100 * total / (base["prepare_cpu"] + base["rows_cpu"]), sum(diffs) / len(diffs), worst[0], worst[1], verdict_changes, n_changes))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "compare"])
    ap.add_argument("content")
    ap.add_argument("stage", nargs="?", default=None)
    ap.add_argument("--mode", default="exact")
    ap.add_argument("--ref", default="exact")
    ap.add_argument("--modes", nargs="*", default=["local", "cdr2", "local+cdr2"])
    ap.add_argument("--out", default="/tmp/acc")
    ap.add_argument("--edit", help="KEY:FACTOR - measure the character after this stat edit (e.g. boss_damage:1.10)")
    ap.add_argument("--prime", action="store_true", help="first price the character BEFORE the edit in the same process (what the decision reuse starts from)")
    a = ap.parse_args()
    if a.cmd == "run":
        run_mode(a.content, a.stage, a.mode, a.out, a.edit, a.prime)
    else:
        compare(a.content, a.stage, a.ref, a.modes, a.out, a.edit)


if __name__ == "__main__":
    main()
