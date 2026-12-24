"""Real breakpoints of the FP Mage rotation along the cooldown / buff duration / summon time axes, and the accuracy of step brackets (fixed vs real).

    python3 fp_breakpoints.py sweep OUT.json            # signatures along fine grids (builds only, no replay)
    python3 fp_breakpoints.py fine OUT.jsonl NPROC      # e along fine grids (true derivations)
    python3 fp_breakpoints.py analyse SWEEP.json FINE.jsonl
"""
import json
import statistics as S
import sys
import time
import multiprocessing as mp
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_pilot as P          # noqa: E402

LEVELS = [a for _, _, a in P.BRACKETS]
SIG_COMPS = ("None", "Blaze Wizard", "Hero", "Night Lord", "Bishop")
CDR_GRID = [round(0.05 * i, 2) for i in range(0, 161)]            # 0 .. 8 s
BUFF_GRID = [round(0.5 * i, 1) for i in range(0, 161)]            # 0 .. 80 %
SUMMON_GRID = [round(0.5 * i, 1) for i in range(0, 121)]          # 0 .. 60 %


def signature(m, inp):
    """(cast count per non-basic skill, the player's effect windows (count per effect), the companion's discrete choice: candidate index + the stunned share of the boss / pack phase)."""
    model = P.baseline_model(m, inp)
    t = model.content.timeline
    counts = tuple(sorted(Counter(c.skill for c in t.casts if not c.basic).items()))
    windows = tuple(sorted((k[0], k[1], len(v)) for k, v in t.effects.items()))
    cr = model.companion_result
    comp = (cr["best"], round(cr["stunfracB"], 3), round(cr["stunfracN"], 3)) if cr else None
    return counts, windows, comp


def sweep_job(args):
    axis, level, comp = args
    m = P.SC.class_module(P.CID)
    grid = {"cdr": CDR_GRID, "buff": BUFF_GRID, "summon": SUMMON_GRID}[axis]
    sigs = []
    for x in grid:
        kw = dict(buff=0.0, cdr=0.0, summon=0.0)
        kw[axis] = x
        m, inp = P.character(level, comp, kw["buff"], kw["cdr"], 100, summon=kw["summon"])
        sigs.append(signature(m, inp))
    # change points of each signature component
    def points(idx):
        return [grid[i] for i in range(1, len(grid)) if sigs[i][idx] != sigs[i - 1][idx]]
    return dict(axis=axis, level=level, comp=comp, order=points(0), windows=points(1), companion=points(2), all=[grid[i] for i in range(1, len(grid)) if sigs[i] != sigs[i - 1]])


def sweep(out):
    jobs = [("cdr", lv, c) for lv in LEVELS for c in SIG_COMPS] + [("buff", lv, c) for lv in LEVELS for c in SIG_COMPS] + [("summon", lv, c) for lv in (110, 160) for c in P.COMPANIONS if c != "None"]
    res = []
    t0 = time.time()
    with mp.Pool(2) as pool:
        for r in pool.imap_unordered(sweep_job, jobs):
            res.append(r)
    json.dump(res, open(out, "w"))
    print("sweep done %.0fs, %d combos" % (time.time() - t0, len(res)))


# --------------------------------------------------------------------------- fine e grids
FINE_COMBOS = [(b, c) for b in (1, 2, 4) for c in ("None", "Blaze Wizard", "Hero", "Night Lord", "Bishop", "Marksman")]
FINE = {"cdr": [round(0.25 * i, 2) for i in range(0, 25)], "buff": [round(2.5 * i, 1) for i in range(0, 25)], "summon": [round(2.0 * i, 1) for i in range(0, 26)]}


def fine_job(args):
    axis, b, comp, x = args
    try:
        kw = dict(buff=0.0, cdr=0.0, summon=0.0)
        kw[axis] = x
        m, inp = P.character(P.BRACKETS[b][2], comp, kw["buff"], kw["cdr"], 100, summon=kw["summon"])
        row = P.measure(m, inp, "40-2")
        row.update(kind="fine", axis=axis, bracket=b, comp=comp, x=x)
        return row
    except Exception as e:
        return dict(kind="fine", error=repr(e)[:200], axis=axis, bracket=b, comp=comp, x=x)


def fine(out, nproc):
    jobs = [(a, b, c, x) for a in ("cdr", "buff") for b, c in FINE_COMBOS for x in FINE[a]] + [("summon", b, c, x) for b in (1, 2, 4) for c in ("Blaze Wizard", "Hero", "Night Lord", "Bishop", "Marksman") for x in FINE["summon"]]
    P.run_pool(fine_job, jobs, out, nproc, "fine")


def cluster(points, gap):
    pts = sorted(points)
    out = []
    for p in pts:
        if out and p - out[-1][-1] <= gap:
            out[-1].append(p)
        else:
            out.append([p])
    return [S.mean(c) for c in out]


def analyse(sweep_path, fine_path):
    res = json.load(open(sweep_path))
    gaps = {"cdr": 0.15, "buff": 1.0, "summon": 0.6}
    real = {}
    for axis in ("cdr", "buff", "summon"):
        rs = [r for r in res if r["axis"] == axis]
        per = [len(r["all"]) for r in rs]
        union = cluster([p for r in rs for p in r["all"]], gaps[axis])
        # breakpoints that EVERY / most combos share
        order_only = cluster([p for r in rs for p in r["order"]], gaps[axis])
        real[axis] = union
        print("%-6s change points per (level, companion) combo: median %d max %d; union over %d combos (merged within %s): %d  -> %s" % (axis, S.median(per), max(per), len(rs), gaps[axis], len(union), [round(u, 2) for u in union][:40]))
        print("       cast-order changes only: %d  -> %s" % (len(order_only), [round(u, 2) for u in order_only][:40]))
        cnt = Counter(round(p, 1) for r in rs for p in r["all"])
        print("       most shared points:", [(k, v) for k, v in cnt.most_common(8)])
    rows = [json.loads(l) for l in open(fine_path)]
    rows = [r for r in rows if "error" not in r]
    g = {}
    for r in rows:
        g.setdefault((r["axis"], r["bracket"], r["comp"]), {})[r["x"]] = (r["e_n_tl"], r["e_b_tl"])
    fixed = {"cdr": (0.0, 2.0, 4.0), "buff": (0.0, 20.0, 40.0), "summon": (0.0, 12.0, 24.0, 40.0)}
    def rep_floor(x, lows):
        return max(l for l in lows if l <= x)
    def rep_near(x, lows):
        return min(lows, key=lambda l: abs(l - x))
    grid_ok = {"cdr": FINE["cdr"], "buff": FINE["buff"], "summon": FINE["summon"]}
    for axis in ("cdr", "buff", "summon"):
        lim = {"cdr": 4.0, "buff": 40.0, "summon": 40.0}[axis]          # the range the table is used in
        realb = [0.0] + [u for u in real[axis] if 0 < u <= lim]
        # representatives must be on the fine grid: snap to the nearest grid value at or below
        def snap(l):
            return max(x for x in grid_ok[axis] if x <= l + 1e-9)
        realb_s = sorted({snap(u) for u in realb})
        for name, lows, rep in (("fixed %s, floor" % (fixed[axis],), list(fixed[axis]), rep_floor), ("fixed %s, nearest" % (fixed[axis],), list(fixed[axis]), rep_near), ("real breakpoints (%d brackets), floor" % len(realb_s), realb_s, rep_floor)):
            en, eb = [], []
            for (ax, b, c), d in g.items():
                if ax != axis:
                    continue
                for x, e in d.items():
                    if x > lim + 1e-9:
                        continue
                    r_ = d[rep(x, lows)] if rep(x, lows) in d else None
                    if r_ is None:
                        continue
                    en.append(abs(r_[0] / e[0] - 1))
                    eb.append(abs(r_[1] / e[1] - 1))
            q = lambda v, p: sorted(v)[int(p * (len(v) - 1))]
            print("  %-7s %-46s e_n rel err mean %.1f%% median %.1f%% p90 %.1f%% | e_b mean %.1f%% p90 %.1f%%  (n=%d)" % (axis, name, 100 * S.mean(en), 100 * S.median(en), 100 * q(en, .9), 100 * S.mean(eb), 100 * q(eb, .9), len(en)))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "sweep":
        sweep(sys.argv[2])
    elif cmd == "fine":
        fine(sys.argv[2], int(sys.argv[3]))
    elif cmd == "analyse":
        analyse(sys.argv[2], sys.argv[3])
