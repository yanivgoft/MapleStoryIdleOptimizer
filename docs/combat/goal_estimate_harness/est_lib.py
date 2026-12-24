"""Harness of the goal-weight estimate research (scratch; results in /tmp/estimate_*.json)."""
import sys, time, json, math
import pathlib
HERE = pathlib.Path(__file__).resolve().parent
ROOT = str(HERE.parents[2])            # the repo root (docs/combat/goal_estimate_harness/)
sys.path.insert(0, ROOT); sys.path.insert(0, ROOT + "/tests/golden")
import snapshot_common as SC
from engine.common import goals as G, factors
from engine.common.placement import branch_totals
from engine.common import rush_replay as RR
from engine.data.rush_hp import STAGES, BOSS_HP, PATTERNS

def stage_hp(stage):
    pat, *v = STAGES[stage]
    return sum(3 * v[int(c)] for c in PATTERNS[pat])

def base_inputs(m, cid, stage, comp, stats="late", level=None, **over):
    inp = SC.make_inputs(m, "Breakthrough", stats, comp, level=level, chapter_stage=stage)
    inp["timeline_mode"] = m.defaults("Breakthrough").get("timeline_mode", "Timeline")
    inp.update(over)
    return inp

def fd_for(scale, base_fd):
    """final_damage % that multiplies the damage by ``scale`` relative to the base's final damage."""
    return 100 * ((1 + base_fd / 100) * scale - 1)

def baseline_model(m, inp):
    return m.model(dict(G.character_of(inp), timeline_hold=(), timeline_potion=None, _no_sweet_spot=True, _goal=G.BASELINE))

def avg_model(m, inp):
    d = dict(G.character_of(inp), timeline_mode="Average", timeline_hold=(), timeline_potion=None, _no_sweet_spot=True, _goal=G.BASELINE)
    return m.model(d)

def features(m, inp, want_true=True, want_avg=True, want_unc=False, want_rows=False):
    """True goal progress + cheap features of one character.  Returns dict (JSON-able)."""
    out = {}
    t0 = time.time()
    model = baseline_model(m, inp)
    t1 = time.time()
    out["t_build"] = t1 - t0
    stage = (model.content.chapter, model.content.stage)
    tl = model.content.timeline
    motion = tl.motion if tl else None
    out["stage"] = list(stage)
    out["ok"] = bool(motion and stage in STAGES and len(motion.slots) == 57)
    if not out["ok"]:
        return out
    bt = branch_totals(model)
    out["tl_boss"], out["tl_normal"] = bt
    out["tl_boss_player"], out["tl_normal_player"] = model.pb_total, model.pn_total
    cr = model.companion_result
    out["cmp_own_b"] = cr["own_boss_dps"] if cr else 0.0              # the companion's own damage (the 'snapshot')
    out["cmp_own_n"] = cr["own_norm_dps"] if cr else 0.0
    out["cmp_eff_b"] = (cr["comp_boss_dps"] - cr["own_boss_dps"]) if cr else 0.0     # what its windows (buffs, stuns, knockdowns) add to the player
    out["cmp_eff_n"] = (cr["comp_norm_dps"] - cr["own_norm_dps"]) if cr else 0.0
    out["cmp_s"] = cr["s"] if cr else None
    out["split_s"] = motion.split / 1000
    out["T_boss"] = model.fight_duration - motion.split / 1000
    out["T_norm"] = motion.split / 1000
    out["boss_hp"] = BOSS_HP[stage]
    out["norm_hp"] = stage_hp(stage)
    if want_true:
        t2 = time.time()
        r0 = RR.report(model, outcome_only=True)
        out["base_outcome"] = None if r0 is None else dict(
            killed=r0["killed"], escaped=r0["escaped"], boss_fraction=r0["boss_fraction"], normal_fraction=r0["normal_fraction"],
            boss_death_ms=r0["boss_death_ms"], cleared=r0["cleared"])
        got = G.progress(model)
        out["t_progress"] = time.time() - t2
        out["replays"] = None
        if got:
            out["p_n"], out["p_b"] = got
            out["w"] = G.weight_of(*got)
    if want_unc:
        t4 = time.time()
        out["p_n_u"], out["p_b_u"] = progress_unc(model)
        out["t_unc"] = time.time() - t4
    if want_rows:
        out["rows_n"] = {k: v[1] for k, v in model.event_rows.items()}
        out["rows_b"] = {k: v[0] for k, v in model.event_rows.items()}
        cr = model.companion_result
        out["comp_n"] = cr["comp_norm_dps"] if cr else 0.0
        out["comp_b"] = cr["comp_boss_dps"] if cr else 0.0
        try:
            rp = RR.report(model)
            out["replay_rows"] = {r["key"]: [r["events"], r["hits"], r["useful_damage"], r["raw_damage"]] for r in rp["rows"]}
            out["replay_omitted"] = rp["omitted"]
        except Exception as e:
            out["replay_rows_err"] = repr(e)[:100]
    if want_avg:
        t3 = time.time()
        am = avg_model(m, inp)
        out["t_avg"] = time.time() - t3
        out["avg_boss"], out["avg_normal"] = branch_totals(am)
    return out


def progress_unc(model, cap=8.0, floor=0.002):
    """Uncapped progress (p_normal, p_boss): the production bisection with MARGIN / P_MIN widened (tolerance unchanged)."""
    old = (G.MARGIN, G.P_MIN)
    G.MARGIN, G.P_MIN = cap, floor
    try:
        got = G.progress(model, G.P_TOL, floor)
    finally:
        G.MARGIN, G.P_MIN = old
    return got
