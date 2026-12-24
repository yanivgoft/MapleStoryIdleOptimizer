"""FP Mage PILOT of the efficiency truth table (2026-12-24, docs/combat/goal_weight_estimate.md section 11).

    python3 fp_pilot.py table OUT.jsonl NPROC [STAGE [ATTACK_SPEED]]  # the full 5 x 17 x 3 x 3 x 2 truth table (one true derivation per entry)
    python3 fp_pilot.py heldout OUT.jsonl NPROC N SEED [A|B]  # N random characters (A: the table's axes + damage-type stats; B: + row-mix stats): true derivation + features
    python3 fp_pilot.py stages OUT.jsonl NPROC                 # the stage factor: 8 reference combos x all 418 stages
    python3 fp_pilot.py axis OUT.jsonl NPROC                   # attack speed / total MP / companion level / stage probes around reference entries

The reference character of an entry is the generic late-game sample (``snapshot_common`` LATE set) with the entry's level, companion (Lv10 unless stated), buff duration, cooldown decrease and skill level
bonus (``skill_lvl_all`` = the SL axis, ``skill_lvl_4th`` = 0, the other tiers as in the sample), attack speed 20, Total MP 30000 (the app's placeholder: above the MP sweet spot at every level), stage
40-2.  Its damage-type stats are scaled with ``final_damage`` to steer the boss progress to ~0.75: the efficiency ``e = progress / (DPS x T / HP)`` is flat along the damage scale (+-1 %), so the damage-type
stats (damage, boss / normal damage, crit, final damage, defence penetration) can be rescaled out of the table and are carried by the live DPS instead.  ``e`` is stored for both feature types: the
plain-rotation timeline build ('tl', ~15 ms) and the Average-mode build ('avg', ~2 ms); phase lengths are the CONTENT's (``content.breakthrough_phases``), so no timeline is needed online.
"""
import json
import math
import os
import random
import sys
import time
import traceback
import multiprocessing as mp
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from est_lib import *          # noqa: E402,F401  (SC, G, branch_totals, STAGES, BOSS_HP, stage_hp, avg_model, baseline_model, features, fd_for, base_inputs)
from engine.common import content as CONTENT, goal_estimate as GE          # noqa: E402

CID = "fp_mage"
COMPANIONS = ['None', 'Wind Archer', 'Dawn Warrior', 'Blaze Wizard', 'IL Mage', 'FP Mage', 'Bishop', 'Night Walker', 'Hero', 'Paladin', 'Dark Knight', 'Bow Master', 'Marksman', 'Night Lord', 'Shadower', 'Buccaneer', 'Corsair']
# level brackets of FP Mage (engine/data/fp_mage.py): (name, first level, anchor level used to build the table)
BRACKETS = (("below Mist Eruption (< 103)", 1, 100), ("Mist Eruption (103 - 117)", 103, 110), ("Flame Haze fog + masteries (118 - 121)", 118, 120),
            ("Mist Eruption mastery (122 - 124)", 122, 123), ("Fervent Drain (>= 125)", 125, 160))
BUFFS = (0.0, 20.0, 40.0)
CDRS = (0.0, 2.0, 4.0)
SLS = (100, 200)
SUMMONS = (0.0, 12.0, 24.0, 40.0)             # Companion Summoning Time Increase % brackets (owner: Blaze Wizard's 2nd boss stun appears exactly at +12 %)
REF = dict(attack_speed=20, total_mp=30000, stage="40-2", comp_level=10)
TARGET_PB = 0.75


def bracket_of(level):
    b = 0
    for i, (_, first, _) in enumerate(BRACKETS):
        if level >= first:
            b = i
    return b


def character(level, comp, buff, cdr, sl, attack_speed=REF["attack_speed"], total_mp=REF["total_mp"], stage=REF["stage"], comp_level=REF["comp_level"], extra=None, summon=0.0):
    m = SC.class_module(CID)
    inp = base_inputs(m, CID, stage, comp != "None", "late", level)
    inp["companion_choice"] = comp
    inp["companion_level"] = 0 if comp == "None" else comp_level
    inp["buff_duration_increase_pct"] = buff
    inp["skill_cooldown_decrease"] = cdr
    inp["skill_lvl_all"] = sl
    inp["skill_lvl_4th"] = 0
    inp["attack_speed"] = attack_speed
    inp["total_mp"] = total_mp
    inp["companion_summon_time_increase_pct"] = summon
    inp.update(extra or {})
    return m, inp


def phases(stage):
    ch = int(stage.split("-")[0])
    return CONTENT.breakthrough_phases(ch)          # (normal-phase seconds, boss-phase seconds)


def measure(m, inp, stage, p_target=TARGET_PB, refine=True):
    """True uncapped progress of the character scaled to ~p_target on the boss; returns the stored row (e for 'tl' and 'avg' features, the progress and the scale)."""
    base_fd = inp.get("final_damage", 0) or 0
    st = tuple(float(x) for x in stage.split("-"))
    tn, tb = phases(stage)
    boss_hp, pack_hp = GE.stage_hp(st)
    ab, an = branch_totals(avg_model(m, dict(inp)))
    s = p_target / (0.8 * ab * tb / boss_hp)
    for it in range(2 if refine else 1):
        f = features(m, dict(inp, final_damage=fd_for(s, base_fd)), want_true=False, want_unc=True)
        pb = f["p_b_u"]
        if not refine or 0.6 < pb < 0.9 or it == 1:
            break
        s *= p_target / max(pb, 1e-6)
    hn = tn / pack_hp
    hb = tb / boss_hp
    return dict(p_n=f["p_n_u"], p_b=f["p_b_u"], scale=s,
                e_n_tl=f["p_n_u"] / (f["tl_normal"] * hn), e_b_tl=f["p_b_u"] / (f["tl_boss"] * hb),
                e_n_avg=f["p_n_u"] / (f["avg_normal"] * hn), e_b_avg=f["p_b_u"] / (f["avg_boss"] * hb),
                tl_boss=f["tl_boss"], tl_normal=f["tl_normal"], avg_boss=f["avg_boss"], avg_normal=f["avg_normal"], t_unc=f.get("t_unc"), t_build=f["t_build"], t_avg=f.get("t_avg"),
                pl_b=f["tl_boss_player"], pl_n=f["tl_normal_player"], cmp_own_b=f["cmp_own_b"], cmp_own_n=f["cmp_own_n"], cmp_eff_b=f["cmp_eff_b"], cmp_eff_n=f["cmp_eff_n"], cmp_s=f["cmp_s"])


# --------------------------------------------------------------------------- the truth table
def entry_job(args):
    b, comp, buff, cdr, sl, stage, att, summon = args
    try:
        m, inp = character(BRACKETS[b][2], comp, buff, cdr, sl, attack_speed=att, stage=stage, summon=summon)
        t0 = time.time()
        row = measure(m, inp, stage)
        row.update(kind="table", bracket=b, level=BRACKETS[b][2], comp=comp, buff=buff, cdr=cdr, sl=sl, stage=stage, attack_speed=att, summon=summon, seconds=time.time() - t0)
        return row
    except Exception as e:
        return dict(kind="table", error=repr(e)[:200], tb=traceback.format_exc()[-500:], bracket=b, comp=comp, buff=buff, cdr=cdr, sl=sl)


def table_jobs(stage, att=REF["attack_speed"]):
    """5 brackets x (none + 16 companions x 4 summon brackets) x buff x cdr x skill level = 5 x 65 x 18 = 5850 entries."""
    return [(b, c, bf, cd, sl, stage, att, sm) for b in range(len(BRACKETS)) for c in COMPANIONS for sm in (SUMMONS if c != "None" else SUMMONS[:1]) for bf in BUFFS for cd in CDRS for sl in SLS]


REAL_CDR = (0.0, 0.12, 0.4, 0.72, 0.91, 1.47, 2.0, 2.25, 3.23, 3.6)                 # the breakpoints of the cast-count signature (fp_breakpoints.py), merged within 0.15 s
REAL_BUFF = (0.0, 2.58, 6.56, 10.25, 12.0, 14.75, 16.5, 18.5, 21.5, 23.25, 26.6)       # ... within 1 %


def real_jobs(stage="40-2"):
    """The no-companion table on the REAL breakpoints of cooldown decrease and buff duration (5 x 11 x 10 x 2 = 1100 entries)."""
    return [(b, "None", bf, cd, sl, stage, REF["attack_speed"], 0.0) for b in range(len(BRACKETS)) for bf in REAL_BUFF for cd in REAL_CDR for sl in SLS]


# --------------------------------------------------------------------------- held-out characters
HELD_STAGES = ("20-2", "29-8", "32-2", "36-11", "39-2", "40-2", "42-9", "45-7", "50-18")


def random_character(rng, mode="B"):
    """Mode 'A' = exactly the table's axes + damage-type stats (the owner's list); mode 'B' adds the stats the table does not index (row-mix: skill damage, basic attack damage,
    status effect damage, basic attack targets, the 1st - 3rd job skill levels)."""
    level = rng.randint(90, 200)
    comp = rng.choice(COMPANIONS)
    if mode.endswith("0"):                              # 'A0': no companion (the isolated test of the cooldown / buff duration brackets)
        comp = "None"
    buff = round(rng.uniform(0, 40), 1)
    cdr = round(rng.uniform(0, 4), 2)
    total = rng.randint(100, 200)                        # the table's skill-level index = skill_lvl_4th + skill_lvl_all
    skill4 = rng.randint(0, total)
    attack_speed = rng.choice((20, 20, 20, 0, 40, 60))
    stage = rng.choice(HELD_STAGES)
    extra = dict(skill_lvl_4th=skill4, boss_damage=rng.randint(0, 80), normal_damage=rng.randint(0, 80), damage=rng.randint(0, 80), crit_damage=rng.randint(50, 200), def_pen=rng.randint(0, 60))
    if mode.startswith("B"):
        extra.update(skill_lvl_1st=rng.randint(0, 60), skill_lvl_2nd=rng.randint(0, 60), skill_lvl_3rd=rng.randint(0, 80), skill_damage=rng.randint(0, 60),
                     basic_attack_damage=rng.randint(0, 60), status_effect_damage=rng.randint(0, 60), basic_attack_target_increase=rng.randint(0, 6))
    # the overall damage scale: log-uniform so that the boss progress is anywhere in ~0.25 .. 1.6 (both sides of the 120 % cliff)
    scale_wish = math.exp(rng.uniform(math.log(0.25), math.log(1.6)))
    summon = round(rng.uniform(0, 45), 1) if comp != "None" else 0.0
    return dict(level=level, comp=comp, buff=buff, cdr=cdr, sl_all=total - skill4, attack_speed=attack_speed, stage=stage, extra=extra, comp_level=10, scale_wish=scale_wish, mode=mode, summon=summon)


def heldout_job(args):
    idx, spec = args
    try:
        m, inp = character(spec["level"], spec["comp"], spec["buff"], spec["cdr"], spec["sl_all"], attack_speed=spec["attack_speed"], stage=spec["stage"], comp_level=spec["comp_level"], extra=spec["extra"], summon=spec.get("summon", 0.0))
        base_fd = inp["final_damage"]
        tn, tb = phases(spec["stage"])
        st = tuple(float(x) for x in spec["stage"].split("-"))
        boss_hp, pack_hp = GE.stage_hp(st)
        ab, an = branch_totals(avg_model(m, dict(inp)))
        s = spec["scale_wish"] / (0.8 * ab * tb / boss_hp)
        inp = dict(inp, final_damage=fd_for(s, base_fd))
        f = features(m, inp, want_true=True, want_unc=True, want_avg=True)
        # the mp sweet spot (the table assumes Total MP above it)
        row = dict(kind="heldout", idx=idx, spec=spec, scale=s, p_n=f["p_n"], p_b=f["p_b"], w=f["w"], p_n_u=f["p_n_u"], p_b_u=f["p_b_u"],
                   tl_boss=f["tl_boss"], tl_normal=f["tl_normal"], avg_boss=f["avg_boss"], avg_normal=f["avg_normal"], boss_hp=boss_hp, pack_hp=pack_hp, t_normal=tn, t_boss=tb,
                   t_progress=f["t_progress"], t_unc=f["t_unc"], t_build=f["t_build"], t_avg=f["t_avg"], model_tn=f["T_norm"], model_tb=f["T_boss"],
                   pl_b=f["tl_boss_player"], pl_n=f["tl_normal_player"], cmp_own_b=f["cmp_own_b"], cmp_own_n=f["cmp_own_n"], cmp_eff_b=f["cmp_eff_b"], cmp_eff_n=f["cmp_eff_n"])
        return row
    except Exception as e:
        return dict(kind="heldout", idx=idx, error=repr(e)[:200], tb=traceback.format_exc()[-500:], spec=spec)


# --------------------------------------------------------------------------- axis probes (what the table does not cover)
def axis_jobs():
    jobs = []
    combos = [(b, c) for b in (1, 2, 4) for c in ("None", "Blaze Wizard", "Hero", "Night Lord", "Bishop", "Marksman")]
    for b, c in combos:
        for a in (0, 10, 20, 30, 40, 50, 60, 70, 80):
            jobs.append(("attack_speed", b, c, a, dict(attack_speed=a)))
        for mp in (0, 3000, 6000, 10000, 15000, 20000, 30000, 60000):
            jobs.append(("total_mp", b, c, mp, dict(total_mp=mp)))
        for cl in (1, 4, 7, 10, 13, 16):
            jobs.append(("comp_level", b, c, cl, dict(comp_level=cl)))
        for st in ("20-2", "24-5", "28-9", "29-8", "32-2", "36-11", "38-14", "39-2", "40-2", "42-9", "45-7", "50-18"):
            jobs.append(("stage", b, c, st, dict(stage=st)))
        for t in (0, 25, 50, 75, 100):       # buff / cdr / skill-level shape between the table's grid points (checks the linear interpolation)
            jobs.append(("buff", b, c, t * 0.4, dict(buff=t * 0.4)))
            jobs.append(("cdr", b, c, t * 0.04, dict(cdr=t * 0.04)))
        for t in (100, 125, 150, 175, 200):
            jobs.append(("sl", b, c, t, dict(sl=t)))
    return jobs


def axis_job(args):
    axis, b, comp, val, over = args
    try:
        kw = dict(level=BRACKETS[b][2], comp=comp, buff=0.0, cdr=0.0, sl=100)
        kw.update({k: v for k, v in over.items() if k in kw})
        rest = {k: v for k, v in over.items() if k not in kw}
        m, inp = character(kw["level"], kw["comp"], kw["buff"], kw["cdr"], kw["sl"], **rest)
        stage = rest.get("stage", REF["stage"])
        row = measure(m, inp, stage)
        row.update(kind="axis", axis=axis, bracket=b, comp=comp, val=val, stage=stage)
        return row
    except Exception as e:
        return dict(kind="axis", axis=axis, error=repr(e)[:200], tb=traceback.format_exc()[-500:], bracket=b, comp=comp, val=val)


# --------------------------------------------------------------------------- the stage factor over all 418 stages
STAGE_COMBOS = [(b, c) for b in (1, 4) for c in ("None", "Blaze Wizard", "Hero", "Marksman")]


def stage_job(args):
    b, comp, stage = args
    try:
        m, inp = character(BRACKETS[b][2], comp, 0.0, 0.0, 100, stage=stage)
        row = measure(m, inp, stage)
        row.update(kind="stage", bracket=b, comp=comp, stage=stage)
        return row
    except Exception as e:
        return dict(kind="stage", error=repr(e)[:200], tb=traceback.format_exc()[-500:], bracket=b, comp=comp, stage=stage)


def stage_jobs():
    return [(b, c, "%d-%d" % st) for st in sorted(STAGES) for b, c in STAGE_COMBOS]


def run_pool(fn, jobs, out, nproc, label):
    t0 = time.time()
    with mp.Pool(nproc) as pool, open(out, "a") as fh:
        for i, row in enumerate(pool.imap_unordered(fn, jobs, chunksize=4)):
            fh.write(json.dumps(row) + "\n")
            if "error" in row:
                print("ERR", row.get("error"), flush=True)
            if i % 50 == 0:
                fh.flush()
                print(label, i + 1, "/", len(jobs), "%.0fs" % (time.time() - t0), flush=True)
    print(label, "done %.0fs" % (time.time() - t0), flush=True)


if __name__ == "__main__":
    cmd, out, nproc = sys.argv[1], sys.argv[2], int(sys.argv[3])
    if cmd == "table":
        stage = sys.argv[4] if len(sys.argv) > 4 else REF["stage"]
        att = float(sys.argv[5]) if len(sys.argv) > 5 else REF["attack_speed"]
        run_pool(entry_job, table_jobs(stage, att), out, nproc, "table")
    elif cmd == "heldout":
        n, seed = int(sys.argv[4]), int(sys.argv[5])
        mode = sys.argv[6] if len(sys.argv) > 6 else "B"
        rng = random.Random(seed)
        run_pool(heldout_job, [(i, random_character(rng, mode)) for i in range(n)], out, nproc, "heldout")
    elif cmd == "tablereal":
        run_pool(entry_job, real_jobs(), out, nproc, "tablereal")
    elif cmd == "stages":
        run_pool(stage_job, stage_jobs(), out, nproc, "stages")
    elif cmd == "axis":
        run_pool(axis_job, axis_jobs(), out, nproc, "axis")
