"""FP Mage pilot, part 2: attack-speed grid and stage factors on top of the truth table, interpolation adequacy.

    python3 fp_eval2.py TABLE20.jsonl AS0.jsonl AS30.jsonl AS60.jsonl AXIS.jsonl HELD_A.jsonl HELD_B.jsonl
"""
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_eval as F          # noqa: E402
import fp_companion as C     # noqa: E402


class Multi:
    """Tables over an attack-speed grid; ``lookup`` interpolates linearly between the two neighbouring grid tables."""

    def __init__(self, tables):
        self.tables = dict(sorted(tables.items()))
        self.grid = list(self.tables)

    def lookup(self, level, comp, buff, cdr, sl, att, mode="step"):
        g = self.grid
        a = min(max(att, g[0]), g[-1])
        for i in range(len(g) - 1):
            if a <= g[i + 1]:
                t = (a - g[i]) / (g[i + 1] - g[i])
                lo = self.tables[g[i]].lookup(level, comp, buff, cdr, sl, mode)
                hi = self.tables[g[i + 1]].lookup(level, comp, buff, cdr, sl, mode)
                return lo[0] * (1 - t) + hi[0] * t, lo[1] * (1 - t) + hi[1] * t
        return self.tables[g[-1]].lookup(level, comp, buff, cdr, sl, mode)


def stage_factors(axis_rows, feature="tl"):
    ref = {}
    cur = defaultdict(dict)
    for r in axis_rows:
        if r["axis"] == "stage":
            cur[(r["bracket"], r["comp"])][r["val"]] = (r["e_n_" + feature], r["e_b_" + feature])
    out = defaultdict(lambda: ([], []))
    for k, d in cur.items():
        base = d["40-2"]
        for st, e in d.items():
            out[st][0].append(e[0] / base[0])
            out[st][1].append(e[1] / base[1])
    return {st: (S.median(v[0]), S.median(v[1])) for st, v in out.items()}


def run(held, lookup, feature, sf=None):
    def lk(r):
        s = r["spec"]
        e_n, e_b = lookup(s["level"], s["comp"], s["buff"], s["cdr"], s["extra"]["skill_lvl_4th"] + s["sl_all"], s["attack_speed"])
        if sf:
            f = sf.get(s["stage"], (1.0, 1.0))
            e_n, e_b = e_n * f[0], e_b * f[1]
        return e_n, e_b
    errs, cliff = F.evaluate(held, lk, feature)
    return errs, cliff


def main():
    t20, a0, a30, a60, axis, ha, hb = sys.argv[1:8]
    helds = {"A": F.load(ha, "heldout"), "B": F.load(hb, "heldout")}
    axis_rows = F.load(axis, "axis")
    for feature in ("tl", "avg"):
        sf = stage_factors(axis_rows, feature)
        if feature == "tl":
            print("stage factors (median over 18 combos), tl:", {k: "%.2f/%.2f" % v for k, v in sorted(sf.items())})
        single = F.Table(F.load(t20, "table"), feature)
        multi = Multi({0: F.Table(F.load(a0, "table"), feature), 30: F.Table(F.load(a30, "table"), feature), 60: F.Table(F.load(a60, "table"), feature)})
        multi4 = Multi({0: multi.tables[0], 20: single, 60: multi.tables[60]})
        sep_tabs = {a: C.derived(tab, (lambda cc: (lambda b, c: cc[c]))({c: (S.median(v[0]), S.median(v[1])) for c, v in C.ratios(tab).items()})) for a, tab in multi.tables.items()}
        multi_sep = Multi(sep_tabs)
        variants = [
            ("table @AS20 (as built)", lambda l, c, b, d, s, a: single.lookup(l, c, b, d, s), None),
            ("table @AS20 + stage factors", lambda l, c, b, d, s, a: single.lookup(l, c, b, d, s), sf),
            ("AS grid 0/30/60", multi.lookup, None),
            ("AS grid 0/30/60 + stage factors", multi.lookup, sf),
            ("AS grid 0/20/60 (20 = the first table) + stage factors", multi4.lookup, sf),
            ("AS grid + stage factors + separable companion (16 factors)", multi_sep.lookup, sf),
        ]
        print("== feature", feature)
        for name, lk, f in variants:
            for hn, held in helds.items():
                errs, cliff = run(held, lk, feature, f)
                far = [e for e, c in zip(errs, cliff) if not c]
                print("%-62s held-out %s  all %s" % (name, hn, F.fmt(F.stats(errs))))
                print("%-62s            %s  far %s" % ("", " ", F.fmt(F.stats(far))))
    # interpolation adequacy along buff / cdr (probes at the mid points)
    for axis_name, mid, ends in (("buff", (10.0, 30.0), ((0.0, 20.0), (20.0, 40.0))), ("cdr", (1.0, 3.0), ((0.0, 2.0), (2.0, 4.0)))):
        errn, errb = [], []
        g = defaultdict(dict)
        for r in axis_rows:
            if r["axis"] == axis_name:
                g[(r["bracket"], r["comp"])][r["val"]] = (r["e_n_tl"], r["e_b_tl"])
        for k, d in g.items():
            for m, (a, b) in zip(mid, ends):
                if m in d and a in d and b in d:
                    errn.append(abs((d[a][0] + d[b][0]) / 2 / d[m][0] - 1))
                    errb.append(abs((d[a][1] + d[b][1]) / 2 / d[m][1] - 1))
        q = lambda v, x: sorted(v)[int(x * (len(v) - 1))]
        print("linear interpolation of e at %s %s between the grid points 0/20/40: e_n rel err median %.1f%% p90 %.1f%% max %.0f%% | e_b median %.1f%% p90 %.1f%% (n=%d)" % (axis_name, mid, 100 * S.median(errn), 100 * q(errn, .9), 100 * max(errn), 100 * S.median(errb), 100 * q(errb, .9), len(errn)))


if __name__ == "__main__":
    main()
