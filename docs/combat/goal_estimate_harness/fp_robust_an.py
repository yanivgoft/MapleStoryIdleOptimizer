"""Robustness analysis: the true weight (replay + bisection) against the table's weight under small changes of the rotation keys.

    python3 fp_robust_an.py TABLE.jsonl STAGES.jsonl ROBUST.jsonl [tl|avg]
"""
import json
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fp_eval3 as F          # noqa: E402


def main():
    feature = sys.argv[4] if len(sys.argv) > 4 else "tl"
    tab = F.Step(F.load(sys.argv[1], "table"), "nearest", feature)
    sf = F.stage_factors(F.load(sys.argv[2], "stage"))
    rows = F.load(sys.argv[3], "robust")
    g = defaultdict(dict)
    for r in rows:
        g[r["idx"]][r["variant"]] = r
    names = ["cdr+1", "cdr-1", "buff+5", "buff-5", "skill+10", "skill-10"]
    for variant in ("identity", "flag"):
        res = defaultdict(lambda: ([], [], []))
        for idx, d in g.items():
            if "base" not in d or any(n not in d for n in names):
                continue
            base = d["base"]
            wb = F.w_of(*tab.progress(base, variant, sf))
            for n in names:
                r = d[n]
                wv = F.w_of(*tab.progress(r, variant, sf))
                res[n][0].append(abs(r["w"] - base["w"]) * 100)          # true jitter
                res[n][1].append(abs(wv - wb) * 100)                     # table jitter
                res[n][2].append(abs(wv - r["w"]) * 100)                 # table error at the perturbed character
        print("== table variant", variant)
        allt, allb = [], []
        for n in names + ["ALL"]:
            if n == "ALL":
                t = [x for k in names for x in res[k][0]]
                b = [x for k in names for x in res[k][1]]
                e = [x for k in names for x in res[k][2]]
            else:
                t, b, e = res[n]
            q = lambda v, p: sorted(v)[int(p * (len(v) - 1))]
            print("  %-9s n=%3d  true |dw|: mean %.2f median %.2f p90 %.1f max %.1f, >3 pts %.0f%%, >5 pts %.0f%% | table |dw|: mean %.2f median %.2f p90 %.1f max %.1f, >3 pts %.0f%%, >5 pts %.0f%%" % (
                n, len(t), S.mean(t), S.median(t), q(t, .9), max(t), 100 * sum(x > 3 for x in t) / len(t), 100 * sum(x > 5 for x in t) / len(t),
                S.mean(b), S.median(b), q(b, .9), max(b), 100 * sum(x > 3 for x in b) / len(b), 100 * sum(x > 5 for x in b) / len(b)))
        # how often does the table weight not move at all (a bracket not crossed) - steps explainable by a crossed bracket
        flat = [x for k in names for x in res[k][1] if x < 1e-9]
        tot = [x for k in names for x in res[k][1]]
        print("  table weight identical (no bracket crossed AND no live DPS change in the weight): %.0f%% of the changes" % (100 * len(flat) / len(tot)))
        # the true weight moves although the table says (almost) nothing
        pairs = [(t, b) for k in names for t, b in zip(res[k][0], res[k][1])]
        print("  true |dw| > 3 while the table moved < 1: %.0f%% of the changes; true < 1 while table > 3: %.0f%%" % (100 * sum(1 for t, b in pairs if t > 3 and b < 1) / len(pairs), 100 * sum(1 for t, b in pairs if t < 1 and b > 3) / len(pairs)))


if __name__ == "__main__":
    main()
