"""usage: run_matrix.py OUT.jsonl NPROC STATS CLASSES(comma|all) STAGES(comma) COMP(both|comp|nocomp) [LEVEL]"""
import sys, json, os, time, traceback
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from est_lib import *
import multiprocessing as mp

LADDER = [0.35, 0.6, 0.8, 1.0, 1.1, 1.5, 2.2]
CLASSES = ["fp_mage", "hero", "ice_lightning_mage", "blaze_wizard", "paladin", "bowmaster", "bishop", "dark_knight",
           "marksman", "buccaneer", "corsair", "night_lord", "shadower", "dawn_warrior", "night_walker", "wind_archer"]

def run_group(args):
    cid, stage, comp, stats, level, ladder, variants = args
    rows = []
    try:
        m = SC.class_module(cid)
        inp0 = base_inputs(m, cid, stage, comp, stats, level)
        base_fd = inp0.get("final_damage", 0) or 0
        mk = lambda s, **o: dict(inp0, final_damage=fd_for(s, base_fd), **o)
        am = avg_model(m, mk(1.0))
        ab, an = branch_totals(am)
        tm = baseline_model(m, mk(1.0))
        motion = tm.content.timeline.motion
        st = (tm.content.chapter, tm.content.stage)
        if not motion or st not in STAGES:
            return [dict(cid=cid, stage=stage, comp=comp, stats=stats, level=level, error="no replay data")]
        Tb = tm.fight_duration - motion.split / 1000
        s = 0.9 / (ab * Tb / BOSS_HP[st])
        t_find = time.time()
        for it in range(8):
            f = features(m, mk(s), want_avg=False)
            pb = f.get("p_b")
            if pb is None:
                break
            if 0.06 < pb < 1.15:
                s *= 0.9 / pb
                break
            s *= min(18.0, max(1 / 18.0, 0.9 / pb))
        t_find = time.time() - t_find
        for f0 in ladder:
            for var in variants:
                over = {}
                if var == "boss+50": over = dict(boss_damage=(inp0.get("boss_damage") or 0) + 50)
                elif var == "normal+50": over = dict(normal_damage=(inp0.get("normal_damage") or 0) + 50)
                elif var != "base": continue
                if var != "base" and f0 != 1.0:
                    continue
                inp = mk(s * f0, **over)
                f = features(m, inp)
                f.update(cid=cid, stage_s=stage, comp=comp, stats=stats, level=inp0["level"], f=f0, var=var, scale=s * f0, s0=s, t_find=t_find)
                rows.append(f)
    except Exception as e:
        rows.append(dict(cid=cid, stage=stage, comp=comp, stats=stats, level=level, error=repr(e)[:300], tb=traceback.format_exc()[-600:]))
    return rows

if __name__ == "__main__":
    out, nproc, stats, classes, stages, compm = sys.argv[1:7]
    level = int(sys.argv[7]) if len(sys.argv) > 7 else None
    ladder = LADDER
    variants = ["base", "boss+50", "normal+50"]
    if os.environ.get("MSI_LADDER"):
        ladder = [float(x) for x in os.environ["MSI_LADDER"].split(",")]
    if os.environ.get("MSI_VARIANTS"):
        variants = os.environ["MSI_VARIANTS"].split(",")
    cl = CLASSES if classes == "all" else classes.split(",")
    comps = {"both": [True, False], "comp": [True], "nocomp": [False]}[compm]
    jobs = [(c, st, cp, stats, level, ladder, variants) for c in cl for st in stages.split(",") for cp in comps]
    done = set()
    if os.path.exists(out):
        for line in open(out):
            r = json.loads(line); done.add((r.get("cid"), r.get("stage_s", r.get("stage")), r.get("comp")))
    jobs = [j for j in jobs if (j[0], j[1], j[2]) not in done]
    print(len(jobs), "groups", flush=True)
    t0 = time.time()
    with mp.Pool(int(nproc)) as pool, open(out, "a") as fh:
        for i, rows in enumerate(pool.imap_unordered(run_group, jobs)):
            for r in rows:
                fh.write(json.dumps(r) + "\n")
            fh.flush()
            if rows and "error" in rows[0]:
                print("ERR", rows[0]["cid"], rows[0].get("stage"), rows[0]["error"], flush=True)
            if i % 10 == 0:
                print(i + 1, "/", len(jobs), "%.0fs" % (time.time() - t0), flush=True)
    print("done %.0fs" % (time.time() - t0))
