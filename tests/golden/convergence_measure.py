"""Measurements shared by ``test_convergence.py`` (which checks them against ``convergence_tolerance.json``) and ``gen_convergence_tolerance.py`` (which writes the table).

Everything compares the TIMED model (``timeline_mode="Timeline"``: the discrete rotation / event model) with the AVERAGED model (``timeline_mode="Average"``: the closed-form
workbook-style estimate) on the same inputs.  A ratio of 1.0 = converged.  The numbers are measurements, not targets: the table records the gap each pair has today.
"""
import random
import sys
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")

import engine  # noqa: E402
from engine.common.goals import Goal  # noqa: E402
from engine.common.passive import activations  # noqa: E402

CLASSES = list(engine.CLASSES)
# the fixed-length contents (PvP and Chapter Hunt have no timed fight here: PvP is being reworked on another branch, Chapter Hunt is continuous)
CONTENTS = ("Chapter Boss", "Breakthrough", "EXP Dungeon", "Equipment Dungeon", "Weapon Dungeon", "Enhancement Dungeon", "Hero Dungeon", "World Boss")
LEVEL = 200
# The Breakthrough sample: with the DEFAULT stats (Flat ATTACK 10 000, everything else 0) a level-200 character is thousands of times short of even the weakest stage with replay data (20-2: the boss has 3.3e11 HP, the character
# removes ~1e-4 of it), so the replay's NO-CLEAR tie-break (more normal kills, fewer escapes, more normal HP removed) picks the plan from differences of 1e-5 and the timed / Average ratio of a class moves by tens of points
# with every replay rule (Shadower 0.8293 -> 0.6307, 2026-12-24).  Such 'hopeless' runs are not interesting.  The Breakthrough sample is therefore the weakest replay stage and a Flat ATTACK that brings every class NEAR the goals
# (goal progress at the baseline, 20-2: normal 0.29 .. 1.20, boss 0.14 .. 1.20 over the 16 classes), where the replay has real progress to rank plans by.  The averaged and the timed model read the same character.
BREAKTHROUGH_STAGE = "20-2"
BREAKTHROUGH_FLAT_ATTACK = 7e7


def module(job):
    return import_module("engine.classes." + job)


def inputs(job, content, level=LEVEL, **extra):
    p = dict(module(job).defaults(content), level=level, **extra)
    if content == "Breakthrough":
        for key, value in (("chapter_stage", BREAKTHROUGH_STAGE), ("flat_attack", BREAKTHROUGH_FLAT_ATTACK)):
            if key not in extra:                                      # (the class defaults carry both keys: setdefault would keep the defaults)
                p[key] = value
        # Breakthrough's boss / normal weights are derived per character (engine/common/goals.py; Average mode has no replay and reads Equal): the timed and the averaged model of the same
        # character must blend with the SAME weights here, the table measures the model gap and not a weight difference - Equal, the weights of Average mode
        p.setdefault("_goal", Goal(0.5, None, None, None))
    return p


# ---- 1. totals: class x content ---------------------------------------------------------------------------------------------------------------------
def total_ratio(job, content, level=LEVEL):
    """(timed / Average Total DPS, [(row key, share of the Average total the row moved by)] largest first)."""
    m = module(job)
    p = inputs(job, content, level)
    a = m.compute(dict(p, timeline_mode="Average"))
    t = m.compute(dict(p, timeline_mode="Timeline"))
    total = a["total_dps"]
    ra = {s["key"]: s["dps"] for s in a["skills"]}
    rt = {s["key"]: s["dps"] for s in t["skills"]}
    moved = [(k, (rt.get(k, 0.0) - v) / total) for k, v in ra.items()]
    comp = (t["companion"]["dps"] - a["companion"]["dps"]) / total if isinstance(a.get("companion"), dict) and "dps" in a["companion"] else 0.0
    if comp:
        moved.append(("COMPANION", comp))
    moved.sort(key=lambda kv: -abs(kv[1]))
    return t["total_dps"] / total, moved[:2]


# ---- 2. the proc rate X / (1 + ICD x X) -------------------------------------------------------------------------------------------------------------
def proc_gap_regular(chance, rate, icd, seconds=300):
    """timed (``passive.activations`` on attacks every 1/rate s) / averaged (X / (1 + ICD X)) - 1, X = chance x rate."""
    step = 1000 / rate
    attempts = [(round(i * step), chance) for i in range(int(seconds * rate))]
    timed = sum(p for _, p in activations(attempts, round(icd * 1000)))
    x = chance * rate
    return timed / (x / (1 + icd * x) * seconds) - 1


def proc_gap_poisson(chance, rate, icd, seconds=30000, seed=1):
    """The same on attacks that arrive as a Poisson stream (the case the closed form is the exact answer for)."""
    rnd = random.Random(seed)
    t, attempts = 0.0, []
    while True:
        t += rnd.expovariate(rate) * 1000
        if t > seconds * 1000:
            break
        attempts.append((round(t), chance))
    timed = sum(p for _, p in activations(attempts, round(icd * 1000)))
    x = chance * rate
    return timed / (x / (1 + icd * x) * seconds) - 1


def proc_real(job, content, level=LEVEL):
    """{(passive key, branch): (timed expected procs / averaged rate x time, timed count, averaged count)} of a Final-Attack-style proc of the class."""
    m = module(job)
    model = m._Model(inputs(job, content, level, timeline_mode="Timeline"))
    info = getattr(model, "event_info", None)
    if not info or "expected_procs" not in info:
        return {}
    base = round(1000 * model.fight_duration)
    split = info["boss_ms"]
    rates = {k: spec["rates"] for k, spec in getattr(model, "timed_passives", {}).items()}
    if hasattr(model, "meteor_proc_rate"):
        rates["METEOR_PROC"] = model.meteor_proc_rate
    out = {}
    for key, counts in info["expected_procs"].items():
        if key not in rates:
            continue
        for branch in ("boss", "normal"):
            duration = (base - split) if branch == "boss" else (split or base)
            expected = rates[key][branch] * duration / 1000
            if expected > 0:
                out[(key, branch)] = (counts[branch] / expected, counts[branch], expected)
    return out


# ---- 3. poison ------------------------------------------------------------------------------------------------------------------------------------
POISON_ROWS = ("ELEMENTAL_DRAIN", "CREEPING_TOXIN")


def poison_ratios(content, level):
    """Fire/Poison Mage: timed row DPS / Average row DPS of the poison-stack rows (0.0 = the timed model gives the row nothing, None = the Average row is 0)."""
    m = module("fp_mage")
    p = inputs("fp_mage", content, level)
    a = {s["key"]: s["dps"] for s in m.compute(dict(p, timeline_mode="Average"))["skills"]}
    t = {s["key"]: s["dps"] for s in m.compute(dict(p, timeline_mode="Timeline"))["skills"]}
    return {k: (t[k] / a[k] if a[k] else None) for k in POISON_ROWS}


# ---- 4. Ring of Cycles: Basic Attack Damage from the crit rate above 100 % -----------------------------------------------------------------------
def ring_bonus(crit_rate, star=5, content="World Boss"):
    """(averaged, timed) Basic Attack Damage % the Ring of Cycles grants WHILE ACTIVE at this total Crit Rate (Total Crit Rate >= 100 %; FP Mage, Lv 200): the averaged model's
    continuous ``min(100, crit - 100) x per-point`` from 100 %, the timed model's value after its 5 s poll (``CriticalWindows``: nothing below 110 %)."""
    from engine.artifacts import sv
    from engine.common.timed_artifacts import CriticalWindows
    m = module("fp_mage")
    p = inputs("fp_mage", content, timeline_mode="Timeline", crit_rate=crit_rate, crit_damage=100, basic_attack_damage=0, skill_damage=0,
               artifacts=[dict(key="ring_of_cycles", star=star)])
    model = m._Model(p)
    c = CriticalWindows(model, p, 75000)
    per_point = sv("ring_of_cycles_basic_attack_damage_per_point", star)
    averaged = model.art_effects.rows["roc_excess_points"] * per_point
    before, after = c.factor(4999, True, True), c.factor(6000, True, True)
    timed = (100 + c.source[1]) * (after / before - 1)       # valid from 100 %: below it the Ring's crit-rate mode changes the factor instead
    return averaged, timed
