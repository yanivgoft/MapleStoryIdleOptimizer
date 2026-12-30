#!/usr/bin/env python3
"""Writes ``convergence_tolerance.json``: the measured gap between the timed model (Timeline) and the averaged model (Average) per class x fixed-length content, for the proc
rate, the poison rows and the Ring of Cycles gate.  The table DOCUMENTS today's gap; it is not a statement that the gap is right.  Run it only after reviewing why a number
moved (``test_convergence.py`` fails with the old/new value), never to silence a failure without reading the difference.

    PYTHONHASHSEED=0 python3 tests/golden/gen_convergence_tolerance.py [--check]
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import convergence_measure as C  # noqa: E402

OUT = HERE / "convergence_tolerance.json"
TOL = 0.01                      # absolute, on a ratio (1 pp): the numbers are deterministic; this only absorbs an unrelated 1 pp model refinement

TOTAL_REASON = {
    "within": "within 5 %: the two models agree",
}
KEY_TEXT = {"COMPANION": "the companion's damage"}


# Mechanics to check when a ratio moves. The measured row contributions
# below distinguish these timing effects from changes to the averaged model.
TIMING_NOTES = {
    "fp_mage": "Poison stacks and Elemental Decrease build from timed attacks.",
    "hero": "Puncture uptime follows cast placement relative to burst windows.",
    "ice_lightning_mage": "Blizzard Final Attack rolls on periodic attacks. Their spacing affects its shared cooldown.",
    "blaze_wizard": "Orbital Explosion rolls after Fire Energy becomes active.",
    "paladin": "The projectile passive counts actual basic activations.",
    "bowmaster": "Mastered Hurricane and Covering Fire use their damaging ticks.",
    "bishop": "Big Bang has one damaging tick and Feather arrivals use per-target cooldowns.",
    "dark_knight": "Whole casts and buff startup affect the time left for basic attacks.",
    "marksman": "Bolt Surplus arrows share a cooldown and arrive after a queue.",
    "buccaneer": "Sea Serpent’s Rage arrives 900 ms after Octopunch activation and applies a target debuff.",
    "corsair": "Crew and Broadside roll Nautilus on deployment attacks. Simultaneous hits share its cooldown.",
    "night_lord": "Mark consumption and Venom depend on eligible attacks per target.",
    "shadower": "Blood Money hits once per victim. Timed damage depends on pocket availability at each spend and Venom follows eligible contacts.",
    "dawn_warrior": "Projectile contact depends on target movement.",
    "night_walker": "Shadow Bat bounces use first contact for their timing.",
    "wind_archer": "Trifling Wind and Storm Bringer follow actual arrow releases.",
}


def total_entry(args):
    job, content = args
    ratio, moved = C.total_ratio(job, content)
    if abs(ratio - 1) <= 0.05:
        reason = TOTAL_REASON["within"]
    else:
        what = ", ".join(f"{KEY_TEXT.get(k, k)} {v:+.1%}" for k, v in moved)
        reason = (f"{'timed ABOVE' if ratio > 1 else 'timed BELOW'} Average by {abs(ratio - 1):.1%}; the rows that moved most (share of the Average Total DPS): {what}. "
                  "Cause = the discrete rotation (whole casts, placement in the boss phase, MP, stun / KO windows) against the closed-form estimate; not attributed further")
    return dict(job=job, content=content, level=C.LEVEL, ratio=round(ratio, 4), tol=TOL, reason=reason + " " + TIMING_NOTES[job])


def proc_entry(args):
    job, content = args
    out = []
    for (key, branch), (ratio, timed, avg) in sorted(C.proc_real(job, content).items()):
        out.append(dict(job=job, content=content, level=C.LEVEL, passive=key, branch=branch, ratio=round(ratio, 4), timed=round(timed, 3), averaged=round(avg, 3), tol=TOL))
    return out


def build():
    pairs = [(j, c) for j in C.CLASSES for c in C.CONTENTS]
    with ProcessPoolExecutor(max_workers=8) as pool:
        totals = list(pool.map(total_entry, pairs))
        procs = [e for chunk in pool.map(proc_entry, pairs) for e in chunk]
    for e in procs:
        if e["passive"] == "ORBITAL_EXPLOSION":
            e["reason"] = ("Timed basic hits roll during fire energy after a 1.2 s delay, with a 1 s cooldown. "
                           "Average uses duty cycle and a steady attack rate, so burst placement changes the ratio.")
            continue
        if e["passive"] == "BOLT_SURPLUS":
            e["reason"] = ("Timed arrows use branch-specific targets and a shared 100 ms cooldown and queue. "
                           "Average uses one blended enemy-hit rate for both branches, even for absent normal targets.")
            continue
        e["reason"] = ("timed procs are the expected successes on the real attack timeline (an attack that lands exactly when the ICD ends can roll again; every animation event is one attack); "
                       "the averaged value is X / (1 + ICD x X) with X = chance x attacks per second")
    regular = [dict(chance=c, rate=r, icd=i, gap=round(C.proc_gap_regular(c, r, i), 4))
               for c in (0.1, 0.3, 0.5, 1.0) for r in (1, 1.5, 2, 3, 5) for i in (0, 1, 2, 5)]
    poisson = [dict(chance=c, rate=r, icd=i, gap=round(C.proc_gap_poisson(c, r, i), 4)) for c in (0.1, 0.5, 1.0) for r in (1, 2, 5) for i in (1, 2, 5)]
    poison = [dict(content=ct, level=lv, ratios={k: (None if v is None else round(v, 4)) for k, v in C.poison_ratios(ct, lv).items()})
              for ct in ("World Boss", "Chapter Boss", "Breakthrough") for lv in (55, 72, 100, 200)]
    ring = [dict(crit_rate=cr, averaged=round(C.ring_bonus(cr)[0], 4), timed=round(C.ring_bonus(cr)[1], 4)) for cr in (100, 102, 105, 109.9, 110, 120, 150, 200, 250)]
    return {
        "meta": {
            "what": "Measured gap between timed (Timeline) and averaged (Average) model results. A record of today's behaviour, NOT a claim that the gap is correct.",
            "regenerate": "PYTHONHASHSEED=0 python3 tests/golden/gen_convergence_tolerance.py (after reading why a number moved)",
            "ratio": "timed / averaged (1.0 = converged); tol = absolute tolerance on that ratio",
            "excluded": "PvP (timing rework on another branch) and Chapter Hunt (continuous content: no timed fight)",
            "level": C.LEVEL,
            "breakthrough_sample": {"chapter_stage": C.BREAKTHROUGH_STAGE, "flat_attack": C.BREAKTHROUGH_FLAT_ATTACK,
                                    "why": "near the goals (goal progress >= 10 % on both goals for every class, test_convergence.py): at the default stats the replay's no-clear tie-break picks the plan from differences of 1e-5"},
        },
        "totals": totals,
        "proc_regular_grid": {"reason": "attacks on a perfectly regular grid: an attack that lands exactly when the ICD ends can roll again, so the timed rate is ABOVE X/(1+ICD*X) (up to +100 % at chance 1, 1 attack/s, ICD 1 s)",
                              "entries": regular},
        "proc_poisson": {"seconds": 30000, "seed": 1, "max_abs_gap": 0.01,
                         "reason": "attacks arriving as a Poisson stream (the case X/(1+ICD*X) is exact for): the timed rate agrees to < 1 %, so the regular-grid gap is a property of the grid, not an error of the closed form",
                         "entries": poisson},
        "proc_real": procs,
        "poison": {"reason": "Fire/Poison Mage poison rows, timed / Average row DPS: 0.0 = the timed model gives the row nothing (skill gated off by the timed unlock level), the timed stacks are built from the real attack timeline",
                   "entries": poison},
        "ring_gate": {"reason": "Ring of Cycles Basic Attack Damage % while active at a Total Crit Rate (FP Mage Lv200, star 5): averaged = continuous from 100 %, timed = nothing below 110 % (KNOWN_GAPS says continuous from 100; engine/COMBAT_EVIDENCE.md says the 110 % gate)",
                      "entries": ring},
    }


def main():
    data = build()
    text = json.dumps(data, indent=1) + "\n"
    if "--check" in sys.argv:
        print("up to date" if OUT.exists() and OUT.read_text() == text else "DIFFERS")
        return
    OUT.write_text(text)
    print(f"wrote {OUT.name}: {len(data['totals'])} totals, {len(data['proc_real'])} real procs")


if __name__ == "__main__":
    main()
