"""Ablation of the FP Mage truth table: what does each axis buy?  (collapse an axis = every entry replaced by the mean over that axis)

    python3 fp_ablation.py TABLE.jsonl AXIS.jsonl HELD_A.jsonl HELD_B.jsonl
"""
import statistics as S
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_eval as F          # noqa: E402
import fp_eval2 as F2        # noqa: E402


def collapse(t, axes):
    """Table with the listed axes averaged out: bracket (0), companion (1), buff (2), cdr (3), sl (4); companion collapses to {none, with companion}."""
    d = F.Table.__new__(F.Table)
    d.feature = t.feature
    d.d = {}
    keys = list(t.d)

    def group(key):
        b, c, i, j, k = key
        return (None if 0 in axes else b, ("any" if c != "None" else "None") if 1 in axes else c, None if 2 in axes else i, None if 3 in axes else j, None if 4 in axes else k)
    buckets = {}
    for key in keys:
        buckets.setdefault(group(key), []).append(t.d[key])
    for key in keys:
        vals = buckets[group(key)]
        d.d[key] = (S.mean(v[0] for v in vals), S.mean(v[1] for v in vals))
    return d


def main():
    table, axis, ha, hb = sys.argv[1:5]
    helds = {"A": F.load(ha, "heldout"), "B": F.load(hb, "heldout")}
    sf = F2.stage_factors(F.load(axis, "axis"), "tl")
    t = F.Table(F.load(table, "table"), "tl")
    import fp_companion as C
    def separable(tab):
        r = C.ratios(tab)
        c_all = {c: (S.median(v[0]), S.median(v[1])) for c, v in r.items()}
        return C.derived(tab, lambda b, c: c_all[c])
    variants = [("full table (5 x 17 x 3 x 3 x 2)", []), ("- skill level axis", [4]), ("- buff duration axis", [2]), ("- cooldown axis", [3]), ("- buff, cooldown and skill level (level x companion only)", [2, 3, 4]),
                ("- cooldown and skill level (level x companion x buff)", [3, 4]), ("- level brackets", [0]), ("- companion identity (none / any companion)", [1]), ("- companion, brackets", [0, 1]), ("one e (everything collapsed)", [0, 1, 2, 3, 4])]
    for name, axes in variants + [("level x companion only, companion SEPARABLE (5 + 16 factors)", "sep"), ("level x companion x buff, companion SEPARABLE", "sep_buff")]:
        if axes == "sep":
            tab = separable(collapse(t, [2, 3, 4]))
        elif axes == "sep_buff":
            tab = separable(collapse(t, [3, 4]))
        else:
            tab = collapse(t, axes) if axes else t
        line = "%-58s" % name
        for hn, held in helds.items():
            for use_sf in (False, True):
                errs, cliff = F2.run(held, lambda l, c, b, d, s, a, tab=tab: tab.lookup(l, c, b, d, s), "tl", sf if use_sf else None)
                st = F.stats(errs)
                line += "  %s%s %.1f/%.0f%%" % (hn, "+sf" if use_sf else "   ", st["mean"], st["within5"])
        print(line)


if __name__ == "__main__":
    main()
