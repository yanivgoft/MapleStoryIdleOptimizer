"""Companion relaxations of the FP Mage efficiency truth table (pilot).

    python3 fp_companion.py TABLE.jsonl HELD_A.jsonl [HELD_B.jsonl]

The full table has an entry per companion (17 choices incl. none).  Variants tried against it:
  sep      e(b, comp, ...) = e(b, none, ...) x c(comp)             (16 factors)
  sep_b    ... x c(bracket, comp)                                    (5 x 16 factors)
  cluster  the sep factor replaced by the mean of k clusters of companions (k = 3, 4, 5)
  flag     one factor for 'any companion'
"""
import math
import statistics as S
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_eval as F          # noqa: E402

P = F.P


def ratios(t, b=None):
    """{comp: ([r_n...], [r_b...])} of e(comp) / e(none) over the other axes (optionally one bracket only)."""
    out = {c: ([], []) for c in F.COMPS if c != "None"}
    for (bb, c, i, j, k), (en, eb) in t.d.items():
        if c == "None" or (b is not None and bb != b):
            continue
        n0, b0 = t.d[(bb, "None", i, j, k)]
        out[c][0].append(en / n0)
        out[c][1].append(eb / b0)
    return out


def derived(t, factor):
    """A table whose companion entries are none-entry x factor(b, comp) -> (f_n, f_b)."""
    d = F.Table.__new__(F.Table)
    d.feature = t.feature
    d.d = {}
    for (b, c, i, j, k), v in t.d.items():
        if c == "None":
            d.d[(b, c, i, j, k)] = v
        else:
            fn, fb = factor(b, c)
            n0, b0 = t.d[(b, "None", i, j, k)]
            d.d[(b, c, i, j, k)] = (n0 * fn, b0 * fb)
    return d


def kmeans(points, k, iters=50):
    pts = list(points.items())
    # deterministic init: spread over the sorted first coordinate
    ordered = sorted(pts, key=lambda kv: kv[1][0])
    cent = [ordered[int((i + 0.5) * len(ordered) / k)][1] for i in range(k)]
    assign = {}
    for _ in range(iters):
        new = {name: min(range(k), key=lambda c: (p[0] - cent[c][0]) ** 2 + (p[1] - cent[c][1]) ** 2) for name, p in pts}
        if new == assign:
            break
        assign = new
        for c in range(k):
            m = [points[n] for n, a in assign.items() if a == c]
            if m:
                cent[c] = (S.mean(x[0] for x in m), S.mean(x[1] for x in m))
    return assign, cent


def table_error(full, var):
    en, eb = [], []
    for key, v in full.d.items():
        if key[1] == "None":
            continue
        w = var.d[key]
        en.append(abs(w[0] / v[0] - 1))
        eb.append(abs(w[1] / v[1] - 1))
    q = lambda v, x: sorted(v)[int(x * len(v))]
    return "e_n rel err median %.1f%% p90 %.1f%% max %.0f%% | e_b median %.1f%% p90 %.1f%% max %.0f%%" % (100 * S.median(en), 100 * q(en, .9), 100 * max(en), 100 * S.median(eb), 100 * q(eb, .9), 100 * max(eb))


def variants(t):
    out = {}
    r = ratios(t)
    c_all = {c: (S.median(v[0]), S.median(v[1])) for c, v in r.items()}
    out["sep (16 factors)"] = derived(t, lambda b, c: c_all[c])
    cb = {(b, c): (S.median(v[0]), S.median(v[1])) for b in range(5) for c, v in ratios(t, b).items()}
    out["sep per bracket (80 factors)"] = derived(t, lambda b, c: cb[(b, c)])
    pts = {c: (math.log(v[0]), math.log(v[1])) for c, v in c_all.items()}
    clusters = {}
    for k in (3, 4, 5, 6):
        assign, cent = kmeans(pts, k)
        fac = {c: (math.exp(cent[a][0]), math.exp(cent[a][1])) for c, a in assign.items()}
        out["%d clusters" % k] = derived(t, lambda b, c, fac=fac: fac[c])
        clusters[k] = (assign, cent)
    gn = S.median(v[0] for v in c_all.values())
    gb = S.median(v[1] for v in c_all.values())
    out["flag (1 factor)"] = derived(t, lambda b, c: (gn, gb))
    return out, c_all, clusters


if __name__ == "__main__":
    rows = F.load(sys.argv[1], "table")
    helds = {p: F.load(p, "heldout") for p in sys.argv[2:]}
    for feature in ("tl", "avg"):
        t = F.Table(rows, feature)
        var, c_all, clusters = variants(t)
        print("== feature", feature)
        if feature == "tl":
            print("companion factor c(comp) = (pack, boss) relative to none: " + "; ".join("%s %.2f/%.2f" % (c, v[0], v[1]) for c, v in sorted(c_all.items(), key=lambda kv: kv[1][0])))
            for k, (assign, cent) in clusters.items():
                print("  %d clusters:" % k, [[c for c, a in assign.items() if a == i] for i in range(k)], ["%.2f/%.2f" % (math.exp(x), math.exp(y)) for x, y in cent])
        tables = dict([("full table", t)] + list(var.items()))
        for name, tab in tables.items():
            line = "%-30s" % name
            if name != "full table":
                line += " table: " + table_error(t, tab)
            print(line)
            for path, held in helds.items():
                def lk(r, tab=tab):
                    s = r["spec"]
                    return tab.lookup(s["level"], s["comp"], s["buff"], s["cdr"], s["extra"]["skill_lvl_4th"] + s["sl_all"], "step")
                errs, cliff = F.evaluate(held, lk, feature)
                far = [e for e, c in zip(errs, cliff) if not c]
                print("      %-34s all %s" % (path.split("/")[-1], F.fmt(F.stats(errs))))
                print("      %-34s far %s" % ("", F.fmt(F.stats(far))))
