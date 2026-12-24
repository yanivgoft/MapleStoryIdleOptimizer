"""usage: run_pert.py OUT.jsonl NPROC STATS CLASSES STAGES COMP [LEVEL] -- stat perturbation pairs around a mid-range base (p_b_u ~ TARGET)."""
import sys, json, os, time, traceback
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from est_lib import *
import multiprocessing as mp
CLASSES = ["fp_mage", "hero", "ice_lightning_mage", "blaze_wizard", "paladin", "bowmaster", "bishop", "dark_knight",
           "marksman", "buccaneer", "corsair", "night_lord", "shadower", "dawn_warrior", "night_walker", "wind_archer"]
TARGET = float(os.environ.get("MSI_TARGET", "0.75"))
PERTS = [("base", None, 0)]
for key in ("damage", "boss_damage", "normal_damage", "crit_damage", "skill_damage", "status_effect_damage", "def_pen"):
    PERTS += [(f"{key}+10", key, 10), (f"{key}+50", key, 50)]
PERTS += [("final_damage x1.1", "final_scale", 1.1), ("final_damage x1.5", "final_scale", 1.5),
          ("attack_speed+10", "attack_speed", 10), ("attack_speed+30", "attack_speed", 30),
          ("cdr+3", "skill_cooldown_decrease", 3), ("cdr+8", "skill_cooldown_decrease", 8),
          ("targets+1", "basic_attack_target_increase", 1), ("targets+3", "basic_attack_target_increase", 3),
          ("skill_lvl_all+10", "skill_lvl_all", 10), ("skill_lvl_all+30", "skill_lvl_all", 30),
          ("buff_dur+10", "buff_duration_increase_pct", 10), ("buff_dur+30", "buff_duration_increase_pct", 30),
          ("level-10", "level", -10), ("level+10", "level", 10)]

def run_group(args):
    cid, stage, comp, stats, level = args
    rows = []
    try:
        m = SC.class_module(cid)
        inp0 = base_inputs(m, cid, stage, comp, stats, level)
        base_fd = inp0.get("final_damage", 0) or 0
        mk = lambda s, **o: dict(inp0, final_damage=fd_for(s, base_fd), **o)
        am = avg_model(m, mk(1.0)); ab, an = branch_totals(am)
        tm = baseline_model(m, mk(1.0)); motion = tm.content.timeline.motion
        st = (tm.content.chapter, tm.content.stage)
        if not motion or st not in STAGES:
            return [dict(cid=cid, stage=stage, comp=comp, stats=stats, error="no replay data")]
        Tb = tm.fight_duration - motion.split / 1000
        s = TARGET / (ab * Tb / BOSS_HP[st])
        for it in range(8):
            f = features(m, mk(s), want_avg=False, want_unc=True)
            pb = f.get("p_b_u")
            if pb is None: break
            if 0.01 < pb < 6:
                s *= TARGET / pb
                break
            s *= min(18.0, max(1 / 18.0, TARGET / max(pb, 0.002)))
        for name, key, val in PERTS:
            over = {}
            sc = s
            if key == "final_scale":
                sc = s * val
            elif key == "level":
                over["level"] = inp0["level"] + val
            elif key is not None:
                cur = inp0.get(key)
                if cur is None: continue
                over[key] = cur + val
            inp = mk(sc, **over)
            f = features(m, inp, want_unc=True)
            f.update(cid=cid, stage_s=stage, comp=comp, stats=stats, level=inp["level"], pert=name, key=key, val=val, scale=sc, s0=s)
            rows.append(f)
    except Exception as e:
        rows.append(dict(cid=cid, stage_s=stage, comp=comp, stats=stats, error=repr(e)[:300], tb=traceback.format_exc()[-600:]))
    return rows

if __name__ == "__main__":
    out, nproc, stats, classes, stages, compm = sys.argv[1:7]
    level = int(sys.argv[7]) if len(sys.argv) > 7 else None
    cl = CLASSES if classes == "all" else classes.split(",")
    comps = {"both": [True, False], "comp": [True], "nocomp": [False]}[compm]
    jobs = [(c, st, cp, stats, level) for c in cl for st in stages.split(",") for cp in comps]
    done = set()
    if os.path.exists(out):
        for line in open(out):
            r = json.loads(line); done.add((r.get("cid"), r.get("stage_s"), r.get("comp")))
    jobs = [j for j in jobs if (j[0], j[1], j[2]) not in done]
    print(len(jobs), "groups", flush=True)
    t0 = time.time()
    with mp.Pool(int(nproc)) as pool, open(out, "a") as fh:
        for i, rows in enumerate(pool.imap_unordered(run_group, jobs)):
            for r in rows: fh.write(json.dumps(r) + "\n")
            fh.flush()
            if rows and "error" in rows[0]: print("ERR", rows[0]["cid"], rows[0].get("stage_s"), rows[0]["error"], flush=True)
            if i % 10 == 0: print(i + 1, "/", len(jobs), "%.0fs" % (time.time() - t0), flush=True)
    print("done %.0fs" % (time.time() - t0))
