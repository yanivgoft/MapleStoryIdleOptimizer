"""usage: run_curve.py OUT.jsonl NPROC CLASSES COMP STATS  -- one uncapped true point per stage (all 418) per class: the efficiency curve over the stages."""
import sys, json, os, time, traceback
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from est_lib import *
import multiprocessing as mp
TARGET = 0.75
def run_group(args):
    cid, comp, stats, stages = args
    rows = []
    try:
        m = SC.class_module(cid)
        for st in stages:
            stage = "%d-%d" % st
            inp0 = base_inputs(m, cid, stage, comp, stats)
            base_fd = inp0.get("final_damage", 0) or 0
            mk = lambda s: dict(inp0, final_damage=fd_for(s, base_fd))
            am = avg_model(m, mk(1.0)); ab, an = branch_totals(am)
            tm = baseline_model(m, mk(1.0)); motion = tm.content.timeline.motion
            if not motion or st not in STAGES:
                continue
            Tb = tm.fight_duration - motion.split / 1000
            s = TARGET / (ab * Tb / BOSS_HP[st])
            f = features(m, mk(s), want_avg=True, want_unc=True)
            f.update(cid=cid, stage_s=stage, comp=comp, stats=stats, level=inp0["level"], scale=s)
            rows.append(f)
    except Exception as e:
        rows.append(dict(cid=cid, comp=comp, error=repr(e)[:300], tb=traceback.format_exc()[-600:]))
    return rows
if __name__ == "__main__":
    out, nproc, classes, compm, stats = sys.argv[1:6]
    cl = classes.split(",")
    comps = {"both": [True, False], "comp": [True], "nocomp": [False]}[compm]
    stages = sorted(STAGES)
    chunks = [stages[i::4] for i in range(4)]
    jobs = [(c, cp, stats, ch) for c in cl for cp in comps for ch in chunks]
    t0 = time.time()
    with mp.Pool(int(nproc)) as pool, open(out, "a") as fh:
        for i, rows in enumerate(pool.imap_unordered(run_group, jobs)):
            for r in rows: fh.write(json.dumps(r) + "\n")
            fh.flush()
            if rows and "error" in rows[0]: print("ERR", rows[0]["cid"], rows[0]["error"], flush=True)
            print(i + 1, "/", len(jobs), "%.0fs" % (time.time() - t0), flush=True)
    print("done %.0fs" % (time.time() - t0))
