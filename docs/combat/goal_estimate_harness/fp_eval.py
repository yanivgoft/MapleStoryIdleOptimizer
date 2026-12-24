"""Evaluation of the FP Mage efficiency truth table (pilot): lookup + interpolation, held-out accuracy, companion relaxations.

    python3 fp_eval.py TABLE.jsonl HELDOUT.jsonl
"""
import json
import math
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_pilot as P                    # noqa: E402  (axes, brackets)
from engine.common.goals import weight_of, MARGIN, P_MIN          # noqa: E402

COMPS = P.COMPANIONS
BUFFS, CDRS, SLS = P.BUFFS, P.CDRS, P.SLS


def load(path, kind=None):
    rows = [json.loads(line) for line in open(path)]
    rows = [r for r in rows if "error" not in r]
    return [r for r in rows if kind is None or r.get("kind") == kind]


class Table:
    """e per (bracket, companion, buff, cdr, sl); ``feature`` 'tl' | 'avg'."""

    def __init__(self, rows, feature="tl"):
        self.feature = feature
        self.d = {}
        for r in rows:
            k = (r["bracket"], r["comp"], BUFFS.index(r["buff"]), CDRS.index(r["cdr"]), SLS.index(r["sl"]))
            self.d[k] = (r["e_n_" + feature], r["e_b_" + feature])

    def corner(self, b, comp, i, j, k):
        return self.d[(b, comp, i, j, k)]

    def lookup(self, level, comp, buff, cdr, sl, level_mode="step", comp_override=None):
        """(e_normal, e_boss): trilinear in (buff, cdr, skill level), level by bracket (``step``) or linear between the bracket anchors (``interp``)."""
        def grid(x, pts):
            x = min(max(x, pts[0]), pts[-1])
            for i in range(len(pts) - 1):
                if x <= pts[i + 1]:
                    t = (x - pts[i]) / (pts[i + 1] - pts[i])
                    return i, t
            return len(pts) - 2, 1.0
        gi, ti = grid(buff, BUFFS)
        gj, tj = grid(cdr, CDRS)
        gk, tk = grid(sl, SLS)

        def at_bracket(b):
            n = bl = 0.0
            for di, wi in ((0, 1 - ti), (1, ti)):
                for dj, wj in ((0, 1 - tj), (1, tj)):
                    for dk, wk in ((0, 1 - tk), (1, tk)):
                        w = wi * wj * wk
                        if w:
                            e = self.get(b, comp, gi + di, gj + dj, gk + dk)
                            n += w * e[0]
                            bl += w * e[1]
            return n, bl
        b = P.bracket_of(level)
        if level_mode == "step":
            return at_bracket(b)
        anchors = [a for _, _, a in P.BRACKETS]
        if level <= anchors[0]:
            return at_bracket(0)
        if level >= anchors[-1]:
            return at_bracket(len(anchors) - 1)
        for i in range(len(anchors) - 1):
            if level <= anchors[i + 1]:
                t = (level - anchors[i]) / (anchors[i + 1] - anchors[i])
                lo, hi = at_bracket(i), at_bracket(i + 1)
                return lo[0] * (1 - t) + hi[0] * t, lo[1] * (1 - t) + hi[1] * t

    def get(self, b, comp, i, j, k):
        return self.d[(b, comp, i, j, k)]


def w_of(p_n, p_b):
    return weight_of(min(MARGIN, max(P_MIN, p_n)), min(MARGIN, max(P_MIN, p_b)))


def near_cliff(r, tol=0.10):
    """True progress within 10 % of the 120 % line on either goal."""
    return any(abs(p / MARGIN - 1) <= tol for p in (r["p_n_u"], r["p_b_u"]))


def evaluate(held, lookup, feature, subset=lambda r: True):
    errs = []
    cliff = []
    for r in held:
        if not subset(r):
            continue
        s = r["spec"]
        e_n, e_b = lookup(r)
        a, b = (r["tl_normal"], r["tl_boss"]) if feature == "tl" else (r["avg_normal"], r["avg_boss"])
        p_n = e_n * a * r["t_normal"] / r["pack_hp"]
        p_b = e_b * b * r["t_boss"] / r["boss_hp"]
        err = abs(w_of(p_n, p_b) - r["w"]) * 100
        errs.append(err)
        cliff.append(near_cliff(r))
    return errs, cliff


def stats(errs):
    if not errs:
        return None
    v = sorted(errs)
    n = len(v)
    return dict(n=n, mean=S.mean(v), median=v[n // 2], p90=v[int(0.9 * n)], max=v[-1], within5=100 * sum(e < 5 for e in v) / n)


def fmt(st):
    return "n=%3d mean %.1f median %.1f p90 %.1f max %.1f within5 %.0f%%" % (st["n"], st["mean"], st["median"], st["p90"], st["max"], st["within5"]) if st else "-"


def table_summary(table_rows):
    t = {f: Table(table_rows, f) for f in ("tl", "avg")}
    return t


if __name__ == "__main__":
    trows = load(sys.argv[1], "table")
    held = load(sys.argv[2], "heldout")
    print("table entries", len(trows), "held-out", len(held))
    tabs = table_summary(trows)
    for feature in ("tl", "avg"):
        for mode in ("step", "interp"):
            def lk(r, t=tabs[feature], mode=mode):
                s = r["spec"]
                return t.lookup(s["level"], s["comp"], s["buff"], s["cdr"], s["extra"]["skill_lvl_4th"] + s["sl_all"], mode)
            errs, cliff = evaluate(held, lk, feature)
            far = [e for e, c in zip(errs, cliff) if not c]
            ref_as = [e for e, r in zip(errs, held) if r["spec"]["attack_speed"] == 20]
            print("%-3s level %-6s all: %s" % (feature, mode, fmt(stats(errs))))
            print("%-3s level %-6s not within 10%% of the cliff: %s" % (feature, mode, fmt(stats(far))))
            print("%-3s level %-6s attack speed = 20 (table reference): %s" % (feature, mode, fmt(stats(ref_as))))
