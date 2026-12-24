"""usage: run_comp.py OUT.jsonl NPROC CLASSES STAGES COMPLEVEL -- e_n / e_b per companion choice (one uncapped true point each)."""
import sys, json, os, time, traceback
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from est_lib import *
import multiprocessing as mp
TARGET = 0.75
COMPS = ['None', 'Wind Archer', 'Dawn Warrior', 'Blaze Wizard', 'IL Mage', 'FP Mage', 'Bishop', 'Night Walker', 'Hero', 'Paladin', 'Dark Knight', 'Bow Master', 'Marksman', 'Night Lord', 'Shadower', 'Buccaneer', 'Corsair']
def run_group(args):
    cid, stage, lvl = args
    rows = []
    try:
        m = SC.class_module(cid)
        for comp in COMPS:
            inp0 = base_inputs(m, cid, stage, False)
            inp0["companion_choice"] = comp; inp0["companion_level"] = 0 if comp == "None" else lvl
            base_fd = inp0.get("final_damage", 0) or 0
            mk = lambda s: dict(inp0, final_damage=fd_for(s, base_fd))
            am = avg_model(m, mk(1.0)); ab, an = branch_totals(am)
            tm = baseline_model(m, mk(1.0)); motion = tm.content.timeline.motion
            st = (tm.content.chapter, tm.content.stage)
            Tb = tm.fight_duration - motion.split / 1000
            s = TARGET / (ab * Tb / BOSS_HP[st])
            f = features(m, mk(s), want_avg=True, want_unc=True)
            f.update(cid=cid, stage_s=stage, comp=comp, clevel=lvl, scale=s)
            rows.append(f)
    except Exception as e:
        rows.append(dict(cid=cid, stage_s=stage, error=repr(e)[:300], tb=traceback.format_exc()[-600:]))
    return rows
if __name__ == "__main__":
    out, nproc, classes, stages, lvl = sys.argv[1:6]
    jobs = [(c, st, int(lvl)) for c in classes.split(",") for st in stages.split(",")]
    t0 = time.time()
    with mp.Pool(int(nproc)) as pool, open(out, "a") as fh:
        for i, rows in enumerate(pool.imap_unordered(run_group, jobs)):
            for r in rows: fh.write(json.dumps(r) + "\n")
            fh.flush()
            if rows and "error" in rows[0]: print("ERR", rows[0]["cid"], rows[0]["error"], flush=True)
            print(i + 1, "/", len(jobs), "%.0fs" % (time.time() - t0), flush=True)
    print("done %.0fs" % (time.time() - t0))
