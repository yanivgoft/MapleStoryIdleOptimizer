"""Robustness of the true weight (replay + bisection) against the table's weight under small changes of the rotation keys (FP Mage pilot).

    python3 fp_robust.py run HELD_A.jsonl OUT.jsonl NPROC [N]     # N base characters (default 150) x 7 variants (base, cooldown +-1 s, buff duration +-5 %, skill levels +-10)
"""
import json
import sys
import time
import traceback
import multiprocessing as mp
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_pilot as P          # noqa: E402

VARIANTS = (("base", {}), ("cdr+1", dict(cdr=1.0)), ("cdr-1", dict(cdr=-1.0)), ("buff+5", dict(buff=5.0)), ("buff-5", dict(buff=-5.0)), ("skill+10", dict(skill=10)), ("skill-10", dict(skill=-10)))


def job(args):
    idx, spec, scale, name, d = args
    try:
        buff = max(0.0, spec["buff"] + d.get("buff", 0.0))
        cdr = max(0.0, spec["cdr"] + d.get("cdr", 0.0))
        extra = dict(spec["extra"])
        sl_all = spec["sl_all"] + d.get("skill", 0)
        if sl_all < 0:                      # keep every bonus non-negative: take the rest off the 4th-job bonus
            extra["skill_lvl_4th"] = max(0, extra["skill_lvl_4th"] + sl_all)
            sl_all = 0
        m, inp = P.character(spec["level"], spec["comp"], buff, cdr, sl_all, attack_speed=spec["attack_speed"], stage=spec["stage"], comp_level=spec["comp_level"], extra=extra, summon=spec.get("summon", 0.0))
        inp = dict(inp, final_damage=P.fd_for(scale, inp["final_damage"]))
        f = P.features(m, inp, want_true=True, want_unc=True, want_avg=False)
        return dict(kind="robust", idx=idx, variant=name, spec=spec, buff=buff, cdr=cdr, sl_all=sl_all, skill4=extra["skill_lvl_4th"], p_n=f["p_n"], p_b=f["p_b"], w=f["w"], p_n_u=f["p_n_u"], p_b_u=f["p_b_u"],
                    tl_boss=f["tl_boss"], tl_normal=f["tl_normal"], pl_b=f["tl_boss_player"], pl_n=f["tl_normal_player"], cmp_own_b=f["cmp_own_b"], cmp_own_n=f["cmp_own_n"], cmp_eff_b=f["cmp_eff_b"], cmp_eff_n=f["cmp_eff_n"])
    except Exception as e:
        return dict(kind="robust", idx=idx, variant=name, error=repr(e)[:200], tb=traceback.format_exc()[-400:])


if __name__ == "__main__":
    assert sys.argv[1] == "run"
    held = [json.loads(l) for l in open(sys.argv[2])]
    held = sorted([r for r in held if "error" not in r], key=lambda r: r["idx"])[:int(sys.argv[5]) if len(sys.argv) > 5 else 150]
    jobs = [(r["idx"], r["spec"], r["scale"], name, d) for r in held for name, d in VARIANTS]
    P.run_pool(job, jobs, sys.argv[3], int(sys.argv[4]), "robust")
