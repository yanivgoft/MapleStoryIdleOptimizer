"""FP Mage pilot, design 2 (owner refinements 2026-12-24): step lookups, no companion identity axis (summon bracket + the companion's snapshot / window numbers instead).

    python3 fp_eval3.py TABLE.jsonl STAGES.jsonl HELD_A.jsonl HELD_B.jsonl

Companion handling variants (all with STEP lookups on level, summon time, buff duration, cooldown, skill level):
  identity   one entry per companion x summon bracket (the 16-companion table; the reference)
  flag       one entry per summon bracket for 'a companion' (median over the 16 companions)
  decomp     p = h x (a x PLAYER + b x COMPANION_OWN + c x COMPANION_EFFECTS): the three numbers come from the live model (the companion's snapshot damage and the damage its windows add to the
             player), a = the no-companion entry of the cell, (b, c) fitted per (level bracket, summon bracket) over the 16 companions
  decomp_g   the same with (b, c) per summon bracket only
"""
import json
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_pilot as P          # noqa: E402
from engine.common import goal_estimate as GE          # noqa: E402

M = 1.2
BUFFS, CDRS, SLS, SUMMONS = P.BUFFS, P.CDRS, P.SLS, P.SUMMONS


def load(path, kind=None):
    rows = [json.loads(l) for l in open(path)]
    rows = [r for r in rows if "error" not in r]
    return [r for r in rows if kind is None or r.get("kind") == kind]


def bucket(x, lows, mode):
    """Index of the bracket of ``x``: 'floor' = the largest lower bound <= x (a threshold: 0-11.9 % is the 0 bracket), 'nearest' = the closest lower bound."""
    if mode == "floor":
        return max((i for i, l in enumerate(lows) if l <= x + 1e-9), default=0)
    return min(range(len(lows)), key=lambda i: abs(lows[i] - x))


def w_of(p_n, p_b):
    return GE.weight_of(min(M, max(GE.P_MIN, p_n)), min(M, max(GE.P_MIN, p_b)))


def near_cliff(r, tol=0.10):
    return any(abs(p / M - 1) <= tol for p in (r["p_n_u"], r["p_b_u"]))


class Step:
    """The design-2 table built from table rows."""

    def __init__(self, rows, mode="floor", feature="tl"):
        self.mode = mode
        self.feature = feature
        self.e = {}                     # (b, comp, s, i, j, k) -> (e_n, e_b, P_n, C_n, U_n, P_b, C_b, U_b, p_n, p_b, h?)
        for r in rows:
            key = (r["bracket"], r["comp"], SUMMONS.index(r["summon"]), BUFFS.index(r["buff"]), CDRS.index(r["cdr"]), SLS.index(r["sl"]))
            self.e[key] = r
        self.comps = [c for c in P.COMPANIONS if c != "None"]
        self._fit()

    def _hn(self, r):                                   # progress -> e conversion factors of an entry (content phases at the table's stage)
        tn, tb = P.phases(r["stage"])
        boss_hp, pack_hp = GE.stage_hp(tuple(float(x) for x in r["stage"].split("-")))
        return tn / pack_hp, tb / boss_hp

    def none(self, b, i, j, k):
        r = self.e[(b, "None", 0, i, j, k)]
        return r["e_n_" + self.feature], r["e_b_" + self.feature]

    def _fit(self):
        # flag: median over the 16 companions per (b, s, i, j, k)
        self.flag = {}
        for b in range(len(P.BRACKETS)):
            for s in range(len(SUMMONS)):
                for i in range(3):
                    for j in range(3):
                        for k in range(2):
                            es = [self.e[(b, c, s, i, j, k)] for c in self.comps]
                            self.flag[(b, s, i, j, k)] = (S.median(r["e_n_" + self.feature] for r in es), S.median(r["e_b_" + self.feature] for r in es))
        # decomposition coefficients: p/h = a x P + b x C + c x U, a = the none entry of the same cell
        def solve(rows, branch):
            # weighted least squares of y = p/h - a P on (C, U), weights 1 / (p/h)^2
            sxx = sxy = syy = sxz = syz = 0.0
            for r, y, x1, x2, wgt in rows:
                sxx += wgt * x1 * x1
                sxy += wgt * x1 * x2
                syy += wgt * x2 * x2
                sxz += wgt * x1 * y
                syz += wgt * x2 * y
            det = sxx * syy - sxy * sxy
            if abs(det) < 1e-30:
                return (1.0, 1.0)
            return ((sxz * syy - syz * sxy) / det, (syz * sxx - sxz * sxy) / det)
        self.coef = {}
        self.coef3 = {}
        groups3 = defaultdict(lambda: ([], []))
        groups = defaultdict(lambda: ([], []))
        gglobal = defaultdict(lambda: ([], []))
        for (b, c, s, i, j, k), r in self.e.items():
            if c == "None":
                continue
            hn, hb = self._hn(r)
            a_n, a_b = self.none(b, i, j, k)
            for idx, (p, h, P_, C_, U_, a) in enumerate(((r["p_n"], hn, r["pl_n"], r["cmp_own_n"], r["cmp_eff_n"], a_n), (r["p_b"], hb, r["pl_b"], r["cmp_own_b"], r["cmp_eff_b"], a_b))):
                y = p / h - a * P_
                x1, x2 = C_, U_
                scale = (p / h)
                row = (r, y / scale, x1 / scale, x2 / scale, 1.0)
                groups3[(b, s)][idx].append((a * P_ / scale, x1 / scale, x2 / scale, 1.0))
                groups[(b, s)][idx].append(row)
                gglobal[s][idx].append(row)
        for key, (n, bs) in groups.items():
            self.coef[("bs",) + key] = (solve(n, 0), solve(bs, 1))
        for s, (n, bs) in gglobal.items():
            self.coef[("s", s)] = (solve(n, 0), solve(bs, 1))

        def solve3(rows):
            # y = 1 (normalised): minimise sum (k x0 + b x1 + c x2 - 1)^2 -> normal equations 3 x 3
            import itertools
            A = [[0.0] * 3 for _ in range(3)]
            v = [0.0] * 3
            for x0, x1, x2, _ in rows:
                xs = (x0, x1, x2)
                for i in range(3):
                    v[i] += xs[i]
                    for j in range(3):
                        A[i][j] += xs[i] * xs[j]
            # gauss
            for i in range(3):
                piv = max(range(i, 3), key=lambda r: abs(A[r][i]))
                A[i], A[piv] = A[piv], A[i]
                v[i], v[piv] = v[piv], v[i]
                for r in range(i + 1, 3):
                    f = A[r][i] / A[i][i]
                    for c in range(i, 3):
                        A[r][c] -= f * A[i][c]
                    v[r] -= f * v[i]
            x = [0.0] * 3
            for i in (2, 1, 0):
                x[i] = (v[i] - sum(A[i][c] * x[c] for c in range(i + 1, 3))) / A[i][i]
            return tuple(x)
        for key, (n, bs) in groups3.items():
            self.coef3[key] = (solve3(n), solve3(bs))

    def progress(self, r, variant, sf=None):
        """(p_n, p_b) estimate of a held-out / robust row ``r`` (needs spec, tl_boss / tl_normal, pl_*, cmp_*)."""
        s = r["spec"] if "spec" in r else r
        stage = s["stage"]
        st = tuple(float(x) for x in stage.split("-"))
        tn, tb = P.phases(stage)
        boss_hp, pack_hp = GE.stage_hp(st)
        hn, hb = tn / pack_hp, tb / boss_hp
        level = s["level"]
        buff = r.get("buff", s["buff"])
        cdr = r.get("cdr", s["cdr"])
        sk = (r["skill4"] + r["sl_all"]) if "skill4" in r else (s["extra"]["skill_lvl_4th"] + s["sl_all"])
        b = P.bracket_of(level)
        i = bucket(buff, BUFFS, self.mode)
        j = bucket(cdr, CDRS, self.mode)
        k = bucket(sk, SLS, "nearest")
        comp = s["comp"]
        sm = bucket(s.get("summon", 0.0), SUMMONS, "floor") if variant != "nosummon" else 0
        if comp == "None":
            e_n, e_b = self.none(b, i, j, k)
            p_n = e_n * r[self.feature + "_normal"] * hn
            p_b = e_b * r[self.feature + "_boss"] * hb
        elif variant in ("identity", "nosummon"):
            ent = self.e[(b, comp, sm, i, j, k)]
            p_n = ent["e_n_" + self.feature] * r[self.feature + "_normal"] * hn
            p_b = ent["e_b_" + self.feature] * r[self.feature + "_boss"] * hb
        elif variant == "flag":
            e_n, e_b = self.flag[(b, sm, i, j, k)]
            p_n = e_n * r[self.feature + "_normal"] * hn
            p_b = e_b * r[self.feature + "_boss"] * hb
        elif variant == "decomp_k":
            (kn, bn, cn), (kb, bb, cb) = self.coef3[(b, sm)]
            a_n, a_b = self.none(b, i, j, k)
            p_n = hn * (kn * a_n * r["pl_n"] + bn * r["cmp_own_n"] + cn * r["cmp_eff_n"])
            p_b = hb * (kb * a_b * r["pl_b"] + bb * r["cmp_own_b"] + cb * r["cmp_eff_b"])
        else:
            key = ("bs", b, sm) if variant == "decomp" else ("s", sm)
            (bn, cn), (bb, cb) = self.coef[key]
            a_n, a_b = self.none(b, i, j, k)
            p_n = hn * (a_n * r["pl_n"] + bn * r["cmp_own_n"] + cn * r["cmp_eff_n"])
            p_b = hb * (a_b * r["pl_b"] + bb * r["cmp_own_b"] + cb * r["cmp_eff_b"])
        if sf:
            f = sf.get(st, (1.0, 1.0))
            p_n, p_b = p_n * f[0], p_b * f[1]
        return p_n, p_b


def stage_factors(stage_rows):
    by = defaultdict(dict)
    for r in stage_rows:
        by[r["stage"]][(r["bracket"], r["comp"])] = (r["e_n_tl"], r["e_b_tl"])
    base = by["40-2"]
    out = {}
    for st, d in by.items():
        fn = S.median(d[k][0] / base[k][0] for k in base)
        fb = S.median(d[k][1] / base[k][1] for k in base)
        out[tuple(float(x) for x in st.split("-"))] = (fn, fb)
    return out


def evaluate(held, tab, variant, sf):
    errs, cliff, pe = [], [], []
    for r in held:
        p_n, p_b = tab.progress(r, variant, sf)
        errs.append(abs(w_of(p_n, p_b) - r["w"]) * 100)
        cliff.append(near_cliff(r))
        pe.append((abs(p_n / r["p_n_u"] - 1), abs(p_b / r["p_b_u"] - 1)))
    return errs, cliff, pe


def stats(v):
    v = sorted(v)
    n = len(v)
    return dict(n=n, mean=S.mean(v), median=v[n // 2], p90=v[int(.9 * n)], max=v[-1], within5=100 * sum(x < 5 for x in v) / n)


def fmt(st):
    return "mean %.2f median %.2f p90 %.1f max %.1f within5 %.1f%%" % (st["mean"], st["median"], st["p90"], st["max"], st["within5"])


if __name__ == "__main__":
    trows = load(sys.argv[1], "table")
    sf = stage_factors(load(sys.argv[2], "stage"))
    helds = {"A": load(sys.argv[3], "heldout"), "B": load(sys.argv[4], "heldout")}
    print("table entries", len(trows), "held-out", {k: len(v) for k, v in helds.items()})
    for mode in ("floor", "nearest"):
        tab = Step(trows, mode)
        if mode == "floor":
            print("decomposition coefficients (pack b, c | boss b, c) per (bracket, summon) [first rows]:")
            for key in sorted(k for k in tab.coef if k[0] == "bs")[:8]:
                (bn, cn), (bb, cb) = tab.coef[key]
                print("   bracket %d summon %d: pack %.2f %.2f | boss %.2f %.2f" % (key[1], key[2], bn, cn, bb, cb))
            for key in sorted(k for k in tab.coef if k[0] == "s"):
                (bn, cn), (bb, cb) = tab.coef[key]
                print("   global summon %d: pack %.2f %.2f | boss %.2f %.2f" % (key[1], bn, cn, bb, cb))
        for variant in ("identity", "nosummon", "flag", "decomp", "decomp_g", "decomp_k"):
            for hn, held in helds.items():
                errs, cliff, pe = evaluate(held, tab, variant, sf)
                far = [e for e, c in zip(errs, cliff) if not c]
                print("[%-7s] %-9s held-out %s all: %s | far %s | p_n rel err median %.1f%% p90 %.1f%%" % (mode, variant, hn, fmt(stats(errs)), "within5 %.1f%% mean %.2f" % (stats(far)["within5"], stats(far)["mean"]),
                                                                                                          100 * S.median(x[0] for x in pe), 100 * sorted(x[0] for x in pe)[int(.9 * len(pe))]))
