"""Real breakpoints vs fixed brackets, measured in WEIGHT points on no-companion characters (the isolated test).

    python3 fp_real.py TABLE.jsonl STAGES.jsonl TABLEREAL.jsonl HELD_A0.jsonl
The fixed table is the main table's no-companion entries (cooldown 0 / 2 / 4, buff duration 0 / 20 / 40, nearest); the real table has a bracket per breakpoint of the cast-count signature
(fp_breakpoints.py: 10 cooldown, 11 buff-duration brackets), looked up by FLOOR (a threshold: the bracket starts at its breakpoint).
"""
import statistics as S
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_eval3 as F          # noqa: E402
import fp_pilot as P          # noqa: E402


def main():
    rows = F.load(sys.argv[1], "table")
    sf = F.stage_factors(F.load(sys.argv[2], "stage"))
    real = F.load(sys.argv[3], "table")
    held = F.load(sys.argv[4], "heldout")
    fixed = F.Step(rows, "nearest")
    ent = {}
    for r in real:
        ent[(r["bracket"], P.REAL_BUFF.index(r["buff"]), P.REAL_CDR.index(r["cdr"]), P.SLS.index(r["sl"]))] = (r["e_n_tl"], r["e_b_tl"])

    def real_e(s):
        b = P.bracket_of(s["level"])
        i = F.bucket(s["buff"], list(P.REAL_BUFF), "floor")
        j = F.bucket(s["cdr"], list(P.REAL_CDR), "floor")
        k = F.bucket(s["extra"]["skill_lvl_4th"] + s["sl_all"], P.SLS, "nearest")
        return ent[(b, i, j, k)]
    for name in ("fixed brackets (3 x 3), nearest", "real breakpoints (11 x 10), floor", "fixed brackets, floor"):
        errs, pe = [], []
        for r in held:
            s = r["spec"]
            st = tuple(float(x) for x in s["stage"].split("-"))
            tn, tb = P.phases(s["stage"])
            boss_hp, pack_hp = F.GE.stage_hp(st)
            if name.startswith("real"):
                e_n, e_b = real_e(s)
            else:
                tab = fixed if "nearest" in name else F.Step(rows, "floor")
                b = P.bracket_of(s["level"])
                e_n, e_b = tab.none(b, F.bucket(s["buff"], F.BUFFS, tab.mode), F.bucket(s["cdr"], F.CDRS, tab.mode), F.bucket(s["extra"]["skill_lvl_4th"] + s["sl_all"], F.SLS, "nearest"))
            f = sf.get(st, (1.0, 1.0))
            p_n = e_n * f[0] * r["tl_normal"] * tn / pack_hp
            p_b = e_b * f[1] * r["tl_boss"] * tb / boss_hp
            errs.append(abs(F.w_of(p_n, p_b) - r["w"]) * 100)
            pe.append(abs(p_n / r["p_n_u"] - 1))
        st_ = F.stats(errs)
        print("%-36s n=%d  w error: mean %.2f median %.2f p90 %.1f max %.1f within5 %.1f%% | p_n rel err median %.1f%% p90 %.1f%%" % (name, st_["n"], st_["mean"], st_["median"], st_["p90"], st_["max"], st_["within5"], 100 * S.median(pe), 100 * sorted(pe)[int(.9 * len(pe))]))


if __name__ == "__main__":
    main()
