"""Attack speed: how much does it move the weight?  (several classes; the weight at a FIXED boss progress, so only the pack / boss ratio counts)

    python3 fp_attack.py OUT.jsonl NPROC
"""
import json
import statistics as S
import sys
import time
import multiprocessing as mp
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from est_lib import *          # noqa: E402,F401
from engine.common import goal_estimate as GE          # noqa: E402

CLASSES = ["fp_mage", "hero", "bowmaster", "night_lord", "corsair", "marksman", "bishop", "dawn_warrior", "buccaneer", "ice_lightning_mage", "shadower", "wind_archer"]
SPEEDS = (0, 20, 30, 60)
STAGES_ = ("40-2", "29-8")
LEVELS = (110, 140, 200)


def job(args):
    cid, comp, stage, level = args
    rows = []
    try:
        m = SC.class_module(cid)
        for att in SPEEDS:
            inp0 = base_inputs(m, cid, stage, comp, "late", level)
            inp0["attack_speed"] = att
            base_fd = inp0.get("final_damage", 0) or 0
            st = tuple(float(x) for x in stage.split("-"))
            boss_hp, pack_hp = GE.stage_hp(st)
            ab, an = branch_totals(avg_model(m, dict(inp0)))
            tn, tb = GE.content_phases(st)
            s = 0.75 / (0.8 * ab * tb / boss_hp)
            f = features(m, dict(inp0, final_damage=fd_for(s, base_fd)), want_true=False, want_unc=True, want_avg=False)
            rows.append(dict(cid=cid, comp=comp, stage=stage, level=level, attack_speed=att, p_n=f["p_n_u"], p_b=f["p_b_u"], tl_boss=f["tl_boss"], tl_normal=f["tl_normal"]))
    except Exception as e:
        rows.append(dict(cid=cid, comp=comp, stage=stage, level=level, error=repr(e)[:200]))
    return rows


if __name__ == "__main__":
    out, nproc = sys.argv[1], int(sys.argv[2])
    jobs = [(c, comp, st, lv) for c in CLASSES for comp in (False, True) for st in STAGES_ for lv in LEVELS]
    t0 = time.time()
    with mp.Pool(nproc) as pool, open(out, "w") as fh:
        for i, rows in enumerate(pool.imap_unordered(job, jobs)):
            for r in rows:
                fh.write(json.dumps(r) + "\n")
            fh.flush()
    print("attack done %.0fs" % (time.time() - t0))
    rows = [json.loads(l) for l in open(out)]
    rows = [r for r in rows if "error" not in r]
    g = {}
    for r in rows:
        g.setdefault((r["cid"], r["comp"], r["stage"], r["level"]), {})[r["attack_speed"]] = r
    def w_at(r):
        rho = r["p_n"] / r["p_b"]
        return GE.weight_of(min(1.2, 0.75 * rho), 0.75)          # the weight at boss progress 0.75 with this character's pack / boss ratio
    print("w at boss progress 0.75 (the pack / boss ratio decides) - shift against attack speed 20, in points:")
    for att in (0, 30, 60):
        d = [(w_at(v[att]) - w_at(v[20])) * 100 for v in g.values() if att in v and 20 in v]
        rr = [(v[att]["p_n"] / v[att]["p_b"]) / (v[20]["p_n"] / v[20]["p_b"]) - 1 for v in g.values() if att in v and 20 in v]
        q = lambda x, p: sorted(x)[int(p * (len(x) - 1))]
        ab = [abs(x) for x in d]
        print("  attack speed %2d: mean shift %+.2f, mean |shift| %.2f, median %.2f, p90 %.2f, max %.2f points; share |shift| > 3: %.0f%%; pack/boss ratio change median %+.1f%% (p10 %+.1f%%, p90 %+.1f%%)  n=%d" % (
            att, S.mean(d), S.mean(ab), S.median(ab), q(ab, .9), max(ab), 100 * sum(x > 3 for x in ab) / len(ab), 100 * S.median(rr), 100 * q(rr, .1), 100 * q(rr, .9), len(d)))
    print("per class mean |shift| (0 / 30 / 60):")
    for c in CLASSES:
        line = []
        for att in (0, 30, 60):
            d = [abs(w_at(v[att]) - w_at(v[20])) * 100 for k, v in g.items() if k[0] == c and att in v and 20 in v]
            line.append("%.1f" % S.mean(d) if d else "-")
        print("   %-19s %s" % (c, " / ".join(line)))
