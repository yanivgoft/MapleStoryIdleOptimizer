"""Axis probes of the FP Mage pilot: how much does the efficiency move along the axes the table does not index (or indexes coarsely)?

    python3 fp_axes.py AXIS.jsonl
"""
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_eval as F          # noqa: E402

REFVAL = dict(attack_speed=20, total_mp=30000, comp_level=10, stage="40-2", buff=0.0, cdr=0.0, sl=100)


def main(path, feature="tl"):
    rows = F.load(path, "axis")
    g = defaultdict(dict)                    # (axis, bracket, comp) -> {val: (e_n, e_b)}
    for r in rows:
        g[(r["axis"], r["bracket"], r["comp"])][r["val"]] = (r["e_n_" + feature], r["e_b_" + feature], r)
    axes = sorted({k[0] for k in g})
    for axis in axes:
        print("== axis", axis, "(relative change of e_normal / e_boss against the reference value %s; median over the 18 (bracket, companion) combos [p10, p90])" % REFVAL.get(axis, "-"))
        vals = sorted({v for k, d in g.items() if k[0] == axis for v in d}, key=lambda x: (str(type(x)), x))
        ref = REFVAL.get(axis)
        for v in vals:
            dn, db = [], []
            for k, d in g.items():
                if k[0] != axis or v not in d:
                    continue
                base = d.get(ref) if ref in d else None
                if base is None:
                    continue
                dn.append(d[v][0] / base[0] - 1)
                db.append(d[v][1] / base[1] - 1)
            if not dn:
                continue
            q = lambda x, p: sorted(x)[int(p * (len(x) - 1))]
            print("   %-8s e_n %+6.1f%% [%+6.1f, %+6.1f]   e_b %+6.1f%% [%+6.1f, %+6.1f]   (n=%d)" % (v, 100 * S.median(dn), 100 * q(dn, .1), 100 * q(dn, .9), 100 * S.median(db), 100 * q(db, .1), 100 * q(db, .9), len(dn)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "tl")
