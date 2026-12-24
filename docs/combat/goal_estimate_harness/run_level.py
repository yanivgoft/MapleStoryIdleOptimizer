"""usage: run_level.py OUT.jsonl NPROC CLASSES STAGE COMP LEVELS(a-b[:step]) -- uncapped true progress + features per character level (milestone study)."""
import sys, json, os, time, traceback
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from est_lib import *
import multiprocessing as mp
CLASSES = ["fp_mage", "hero", "ice_lightning_mage", "blaze_wizard", "paladin", "bowmaster", "bishop", "dark_knight",
           "marksman", "buccaneer", "corsair", "night_lord", "shadower", "dawn_warrior", "night_walker", "wind_archer"]
TARGET = 0.75
def run_group(args):
    cid, stage, comp, levels = args
    rows = []
    try:
        m = SC.class_module(cid)
        for lv in levels:
            inp0 = base_inputs(m, cid, stage, comp, "late", lv)
            base_fd = inp0.get("final_damage", 0) or 0
            mk = lambda s: dict(inp0, final_damage=fd_for(s, base_fd))
            am = avg_model(m, mk(1.0)); ab, an = branch_totals(am)
            tm = baseline_model(m, mk(1.0)); motion = tm.content.timeline.motion
            st = (tm.content.chapter, tm.content.stage)
            Tb = tm.fight_duration - motion.split / 1000
            s = TARGET / (ab * Tb / BOSS_HP[st])
            f = features(m, mk(s), want_avg=True, want_unc=True, want_rows=True)
            f.update(cid=cid, stage_s=stage, comp=comp, stats="late", level=lv, scale=s)
            rows.append(f)
    except Exception as e:
        rows.append(dict(cid=cid, stage_s=stage, comp=comp, error=repr(e)[:300], tb=traceback.format_exc()[-600:]))
    return rows
if __name__ == "__main__":
    out, nproc, classes, stage, compm, lv = sys.argv[1:7]
    a, _, rest = lv.partition("-"); b, _, step = rest.partition(":")
    levels = list(range(int(a), int(b) + 1, int(step or 1)))
    cl = CLASSES if classes == "all" else classes.split(",")
    comps = {"both": [True, False], "comp": [True], "nocomp": [False]}[compm]
    jobs = [(c, stage, cp, levels) for c in cl for cp in comps]
    t0 = time.time()
    with mp.Pool(int(nproc)) as pool, open(out, "a") as fh:
        for i, rows in enumerate(pool.imap_unordered(run_group, jobs)):
            for r in rows: fh.write(json.dumps(r) + "\n")
            fh.flush()
            if rows and "error" in rows[0]: print("ERR", rows[0]["cid"], rows[0]["error"], flush=True)
            print(i + 1, "/", len(jobs), "%.0fs" % (time.time() - t0), flush=True)
    print("done %.0fs" % (time.time() - t0))
