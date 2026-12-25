#!/usr/bin/env python3
"""ENGINE-ONLY: the MP cost of a stat priced analytically on the plan's own events (engine/common/mp_pressure.py, 2026-12-25; KNOWN_GAPS "MP rows priced by analytic MP pressure 2026-12-25").

    python3 tests/golden/test_mp_pressure.py        (also pytest-collectable; about two minutes: the owner profile is built at nine Total MP in worker processes)

Owner, 2026-12-24 / 25: 'We do not want to neglect the MP cost, but averaging everything is not correct here ... the cost of less MP margin is more basic attacks that do not get the boost'; the skill-level and
Max MP rows of the owner's character jumped by a factor of 2 - 4 with small changes of the potion rule or the plan (carried-plan probes: a plan replayed at a changed stat idles at every pinned cast, one cast
moves across a window edge).  What is pinned here:

* the accounting: with hard thresholds (``mp_pressure.NOISE`` off) the line sliding along the plan's own pool trace reproduces the row ratios of the FULL model with the plan carried to a bigger pool
  (the casts are the same there: only the Element Amplification state of the events moves); the BURST skills (direct hits of a non-basic cooldown skill's cast and its ``FIELD_ROWS`` row, Mist Eruption: owner, 2026-12-25, 'assume they are placed in the
  right window') are never priced, the basic attack, the procs and the DoT ticks are - classified from the model's own data;
* the curves: the pool factor is exactly 1 for no change, monotone, smooth (no staircase step above 0.12 points) and flat once the pool is far above the line; a level costs MP in proportion;
* the owner rows at several Total MP: monotone in Total MP, converging to the unlimited-MP rows, every row >= its no-change value, the cube / Equipment compare lines read the same curves as the Stat values
  rows; unlimited MP and Average mode are bit-identical to the carried-plan pricing (digests of the rows without the two MP rows, pinned from the tree before this change);
* where the price does not apply (no Element Amplification, Icy Soul Rock, a Bishop pulse, closed-form fights, the workbook semantics): the economy is None and the old rows stay.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import hashlib  # noqa: E402

from engine import sensitivity as S  # noqa: E402
from engine import line_pricing as LP  # noqa: E402
from engine.classes import fp_mage, hero  # noqa: E402
from engine.common import mp_pressure as MP  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

CHAPTER_BOSS = HERE / "fp_mage_owner_chapter_boss_2_inputs.json"
BREAKTHROUGH = HERE / "fp_mage_owner_breakthrough_40_2_inputs.json"
# sha256[:16] of the Stat values rows WITHOUT the two Max MP rows, from the tree before this change (79a2c3b): unlimited MP and Average mode read the old bits
DIGESTS = {"cb_unlimited": "b20807cd1506c1f5", "bt_unlimited": "d062c775076424d7", "cb_average": "b43f105eb49b4753", "bt_average": "72b0aa20adc31e3b"}
KEYS = ("skill_lvl_4th", "skill_lvl_all", "attack_speed", "mp_flat", "mp_pct_equips")


def _owner(path=CHAPTER_BOSS, **over):
    return dict(json.loads(path.read_text()), **over)


_CACHE = {}


def owner_base():
    """The evaluated owner Chapter Boss (Total MP 18,456), built once per process."""
    if "cb" not in _CACHE:
        _CACHE["cb"] = S._Base(_owner(), class_module=fp_mage)
    return _CACHE["cb"]


def rows_of(inputs, keys=KEYS):
    base = S._Base(inputs, class_module=fp_mage)
    entries = {k: (label, kind) for k, label, kind in S.stat_entries(base.spec, True)}
    return {k: S.stat_row(base, k, *entries[k]) for k in keys}


def test_hard_accounting_reproduces_the_carried_plan_row_ratios():
    """With hard thresholds the economy is the model's own accounting at the plan's cast times: the owner's plan carried to a 20,000 pool (+1,544 MP: the casts are the same, only the Element Amplification
    state of the events moves) gives the very row ratios the full model gives - for the priced rows (basic attack, procs, DoT ticks); the burst rows are not priced and the full model moves none of them either."""
    base = owner_base()
    t, model = base.model.content.timeline, base.model
    old = MP.NOISE
    MP.NOISE = False
    try:
        hard = MP.Economy(t, base.inputs, model.result(), model.impact_samples, model.event_info, exclude=MP.burst_rows(model))
    finally:
        MP.NOISE = old
    assert hard.sigma == 0
    pool = 20000 - 18456
    carried_model = fp_mage.model(dict(base.inputs, total_mp=20000))
    carried = carried_model.result()
    assert [c.skill for c in carried_model.content.timeline.casts] == [c.skill for c in t.casts]        # the same casts: only the pool moved
    rows0 = {s["key"]: s["boss_dps"] for s in model.result()["skills"]}
    rows1 = {s["key"]: s["boss_dps"] for s in carried["skills"]}
    for key in ("BASIC_ATTACK", "IGNITE", "METEOR_PROC", "FLAME_HAZE_FOG", "FLAME_HAZE_DOT", "POISON_MIST_DOT"):
        truth = rows1[key] / rows0[key]
        mine = hard.row_factor("boss", key, pool=pool)
        assert abs(mine - truth) < 0.0035, (key, mine, truth)
        assert truth > 1.005                                                                           # (a real effect, not a pair of ones)
    for key in MP.burst_rows(model):                                                                   # the burst skills: not priced, and nothing moves in the full model either (their casts sit above the line)
        assert key not in hard.rows["boss"] and hard.row_factor("boss", key, pool=pool) == 1.0 and rows1[key] == rows0[key], key
    boss = hard.factors(pool=pool)["boss"]
    assert abs(boss - carried["boss_dps"] / model.result()["boss_dps"]) < 0.0015, (boss, carried["boss_dps"] / model.result()["boss_dps"])      # (the companion's +0.3 % is not priced)


def test_the_burst_rows_are_classified_from_the_models_data_and_never_pay():
    """The classification (``mp_pressure.burst_rows``): the direct hits of a non-basic cooldown skill's cast and the field / delayed row the class links to such a cast (``FIELD_ROWS``: Mist Eruption, the second
    burst of Poison Mist; owner, 2026-12-25) are burst; the basic attack, the procs (rows of no cast) and the periodic rows (DoT / summon ticks, ``model.periodic_counts``) are priced - a burst skill's own DoT row
    too.  Read from the cast table's ``basic`` flag and cooldown, ``timeline.SOURCES``, ``periodic_counts`` and ``FIELD_ROWS``, not from names."""
    from types import SimpleNamespace
    base = owner_base()
    model = base.model
    burst = MP.burst_rows(model)
    assert burst == {"POISON_BREATH", "POISON_MIST_BURST", "METEOR_SHOWER_BURST", "FLAME_HAZE_BURST", "MIST_ERUPTION"}, sorted(burst)
    econ = MP.economy(base)
    priced = set(econ.rows["boss"])
    assert not (priced & burst) and econ.exclude == burst
    assert {"BASIC_ATTACK", "IGNITE", "ELEMENTAL_DRAIN", "METEOR_PROC"} <= priced                                              # the basic attack and the procs
    assert set(model.periodic_counts) <= priced and {"POISON_MIST_DOT", "FLAME_HAZE_DOT", "FLAME_HAZE_FOG", "IFRIT", "CREEPING_TOXIN"} <= priced      # the DoT / summon ticks, a burst skill's own DoT included
    # data driven: a stub model whose periodic / field rows differ classifies differently with the same cast table; a row of a basic action or of no action is never burst
    actions = model.content.timeline.actions
    stub = lambda periodic, field=None: SimpleNamespace(content=SimpleNamespace(timeline=SimpleNamespace(actions=actions)), periodic_counts={k: 1 for k in periodic}, FIELD_ROWS=model.FIELD_ROWS if field is None else field)
    direct = burst - {"MIST_ERUPTION"}
    assert MP.burst_rows(stub(())) == direct | set(model.periodic_counts) | {"MIST_ERUPTION"}                               # (no periodic rows: every row of a cooldown skill is a direct hit)
    assert MP.burst_rows(stub(("POISON_BREATH",))) == (burst | set(model.periodic_counts)) - {"POISON_BREATH"}                  # (a row the model computes as periodic ticks is never a direct hit)
    assert MP.burst_rows(stub(tuple(model.periodic_counts))) == burst
    # the field row: burst only while the class links it to a cooldown attack; another class's delayed field burst follows the same rule by listing its row
    assert MP.burst_rows(stub(tuple(model.periodic_counts), field={})) == direct
    buff = next(a["id"] for a in actions if not a.get("attack") and a["cd"])                                                    # (a cooldown BUFF is no attack: its field row is not a burst)
    assert MP.burst_rows(stub(tuple(model.periodic_counts), field={"MIST_ERUPTION": (buff,)})) == direct
    assert MP.burst_rows(stub(tuple(model.periodic_counts), field={"SOME_OTHER_FIELD_ROW": (53020,)})) == direct | {"SOME_OTHER_FIELD_ROW"}
    assert "BASIC_ATTACK" not in MP.burst_rows(stub(())) and "IGNITE" not in MP.burst_rows(stub(()))


def test_a_burst_cast_below_the_line_at_a_small_pool_is_not_charged():
    """At a small pool the plan lands burst hits below the line (the owner's Breakthrough 40-2 at 15,000 Total MP: both Meteor Shower casts); the owner's rule assumes the plan places them right, so they are not
    charged - only the basic attack, the procs and the ticks pay.  An economy built with ``exclude=()`` prices every event: its level cost is the larger and a bigger pool is worth more."""
    base = S._Base(_owner(BREAKTHROUGH, total_mp=15000), class_module=fp_mage)
    model, t = base.model, base.model.content.timeline
    econ = MP.economy(base)
    everything = MP.Economy(t, base.inputs, model.result(), model.impact_samples, model.event_info, exclude=())
    below = [(key, p) for key in MP.burst_rows(model) for p, _sd, _w in everything.rows["boss"].get(key, (0, 0, ()))[2] if p < econ.line]
    assert below, "no burst event of this plan lands below the line at 15,000 Total MP"
    assert not any(key in econ.rows["boss"] for key, _p in below)
    levels = (("skill_lvl_4th", 10),)
    assert 1 > econ.factors(levels=levels)["boss"] > everything.factors(levels=levels)["boss"]
    assert 1 < econ.factors(pool=1000)["boss"] < everything.factors(pool=1000)["boss"]


def test_the_pool_curve_is_exact_at_zero_monotone_smooth_and_flat_far_above_the_line():
    econ = MP.economy(owner_base())
    assert econ is not None and econ.sigma > 200
    assert econ.factors() == {"boss": 1.0, "normal": 1.0} and econ.factors(pool=0.0, levels=(("skill_lvl_4th", 0),)) == {"boss": 1.0, "normal": 1.0}
    pools = list(range(-4000, 9001, 100))
    boss = [econ.factors(pool=p)["boss"] for p in pools]
    assert all(b >= a - 1e-12 for a, b in zip(boss, boss[1:])), "more pool is never worth less"
    steps = [b - a for a, b in zip(boss, boss[1:])]
    assert max(steps) < 0.0012, max(steps)                                                             # no staircase: the hard accounting steps by up to 0.17 points per 100 MP
    assert boss[pools.index(8000)] - boss[pools.index(6000)] < 5e-4                                    # flat far above the line (the dice reach ~ 2 sd above it)
    assert 1.002 < econ.factors(pool=1000)["boss"] < 1.0075 and econ.factors(pool=-1000)["boss"] < 0.998
    # the normal branch of a pure boss fight has no events of its own
    assert econ.factors(pool=3000)["normal"] == 1.0


def test_a_level_costs_mp_in_proportion_and_levels_of_different_tiers_combine():
    econ = MP.economy(owner_base())
    lv = {n: econ.factors(levels=(("skill_lvl_4th", n),))["boss"] for n in (1, 5, 10, 20)}
    assert 1 > lv[1] > lv[5] > lv[10] > lv[20] > 0.96
    per_level = [(1 - lv[n]) / n for n in (1, 5, 10, 20)]
    assert max(per_level) / min(per_level) < 1.4, per_level                                            # near-linear: the price per level moves slowly with the amount
    assert 0.0004 < per_level[1] < 0.0015                                                              # 0.04 - 0.15 points of DPS per level against 0.26 of damage
    both = econ.factors(levels=(("skill_lvl_4th", 5), ("skill_lvl_all", 5)))["boss"]
    assert both < min(econ.factors(levels=(("skill_lvl_4th", 5),))["boss"], econ.factors(levels=(("skill_lvl_all", 5),))["boss"])
    assert econ.drain_ratio((("skill_lvl_4th", 10),)) > 1.05 and econ.drain_ratio((("skill_lvl_all", 10),)) > 1.05 > 1 > econ.drain_ratio((("skill_lvl_4th", -10),))       # (all tiers also raise MP Eater's recovery: a little less than the 4th job alone)
    # a faster caster drains faster (the basic attacks are the cheap filler: more of them), a smaller pool is worth less
    assert econ.factors(basic_rate=1.05)["boss"] < econ.factors(basic_rate=1.02)["boss"] < 1.0
    eps = econ.speed_eps({s["key"] for s in owner_base().model.result()["skills"]}, 8.0, 1.035)
    assert eps["boss"]["BASIC_ATTACK"] < 0 and all(v <= 0 for rows in eps.values() for v in rows.values())
    assert not (set(eps["boss"]) & MP.burst_rows(owner_base().model))                                  # the burst skills never pay


def _rows_at(args):
    """A worker process: the owner's character at Total MP ``mp`` -> the rows of ``KEYS`` (units per 1 %, pct gain)."""
    path, mp = args
    rows = rows_of(_owner(Path(path), total_mp=mp))
    return {k: (r["units_per_1pct"], r["pct_gain"]) for k, r in rows.items()}


def test_the_owner_rows_are_monotone_in_total_mp_and_converge_to_the_unlimited_rows():
    jobs = [(str(CHAPTER_BOSS), mp) for mp in (17000, 18456, 22000, 30000, 99999999)] + [(str(BREAKTHROUGH), mp) for mp in (15000, 19349, 25000, 99999999)]
    with ProcessPoolExecutor(max_workers=3) as pool:
        out = list(pool.map(_rows_at, jobs))
    cb, bt = dict(zip((17000, 18456, 22000, 30000, 99999999), out[:5])), dict(zip((15000, 19349, 25000, 99999999), out[5:]))
    for name, table in (("Chapter Boss", cb), ("Breakthrough 40-2", bt)):
        mps = sorted(table)
        for key in ("skill_lvl_4th", "skill_lvl_all", "attack_speed"):
            units = [table[mp][key][0] for mp in mps]
            assert all(u > 0 for u in units), (name, key, units)
            assert all(b <= a * 1.05 for a, b in zip(units, units[1:])), (name, key, units)          # more Total MP never makes a level / a point of speed worth less (5 %: the baseline plan is searched anew at every Total MP, a different plan has a different event layout near the line - a 15-pool sweep of the owner's Chapter Boss shows bumps of up to 5 % between neighbours that the MP model does not make)
            assert all(table[mp][key][1] >= 100 for mp in mps), (name, key)                           # every row >= its no-change value
        for key in ("mp_flat", "mp_pct_equips"):
            units = [table[mp][key][0] if table[mp][key][0] is not None else float("inf") for mp in mps]
            assert all(b >= a * 0.97 for a, b in zip(units, units[1:])), (name, key, units)          # a point of pool is worth less the more pool there is
            assert units[-1] == float("inf"), (name, key)                                              # (unlimited MP: nothing to gain)
            assert all(table[mp][key][1] >= 100 for mp in mps)
    # Chapter Boss: the MP price is real at 18,456 and gone at 30,000 (the rows are then the unlimited ones)
    for key in ("skill_lvl_4th", "skill_lvl_all", "attack_speed"):
        assert abs(cb[30000][key][0] / cb[99999999][key][0] - 1) < 0.01, (key, cb[30000][key][0], cb[99999999][key][0])
        assert cb[18456][key][0] > cb[99999999][key][0] * 1.1, key
    assert 5.0 < cb[18456]["skill_lvl_4th"][0] < 6.8 and 2.6 < cb[18456]["skill_lvl_all"][0] < 3.3 and 6.8 < cb[18456]["attack_speed"][0] < 8.5
    assert 1000 < cb[18456]["mp_flat"][0] < 2500 and 10 < cb[18456]["mp_pct_equips"][0] < 25
    # Breakthrough 40-2: the same shape (the old rows read 403 MP per 1 % and 3.98 units at 19,349: the cliff of the carried plan)
    assert 4.0 < bt[19349]["skill_lvl_4th"][0] < 5.0 and 2.3 < bt[19349]["skill_lvl_all"][0] < 2.8 and 1200 < bt[19349]["mp_flat"][0] < 3500          # (4.23 / 2.47 / 2,596)
    assert bt[19349]["mp_flat"][0] > bt[15000]["mp_flat"][0]            # (15,000 funds 97 % of the attack casts; 12,000 funds 74 %: MP also binds through lost casts there, outside what the price covers - KNOWN_GAPS)


def digest(fixture, **over):
    res = json.loads(json.dumps(S.run(fp_mage, dict(json.loads(fixture.read_text()), **over), which="stats"), default=str))
    mp_rows = [r for r in res["stats"]["rows"] if r["key"] in ("mp_flat", "mp_pct_equips")]
    res["stats"]["rows"] = [r for r in res["stats"]["rows"] if r["key"] not in ("mp_flat", "mp_pct_equips")]
    return hashlib.sha256(json.dumps(res, sort_keys=True).encode()).hexdigest()[:16], mp_rows


def test_unlimited_mp_and_average_mode_are_bit_identical_to_the_carried_plan_pricing():
    """The rows without the two Max MP rows hash to the digests of the tree before this change.  The Max MP rows at 99,999,999 Total MP read 'nothing to gain' (units None; the old runs read a float residue of 1e-12
    relative DPS as 7.6e9 units)."""
    got = {}
    for name, fixture, over in (("cb_unlimited", CHAPTER_BOSS, dict(total_mp=99999999)), ("bt_unlimited", BREAKTHROUGH, dict(total_mp=99999999)),
                                ("cb_average", CHAPTER_BOSS, dict(timeline_mode="Average")), ("bt_average", BREAKTHROUGH, dict(timeline_mode="Average"))):
        sha, mp_rows = digest(fixture, **over)
        got[name] = sha
        if name.endswith("unlimited"):
            assert all(r["units_per_1pct"] is None or r["units_per_1pct"] > 1e6 for r in mp_rows), (name, mp_rows)
    assert got == DIGESTS, got


def test_cube_and_equipment_lines_read_the_same_curves_as_the_stat_values_rows():
    base = owner_base()
    rows = rows_of(_owner(), keys=("skill_lvl_all", "mp_pct_equips", "mp_flat"))
    runner = base.line_runner()
    reference = runner.run({})
    cur = base.inputs["skill_lvl_all"]
    # All Skill Level: the Stat values row (the average over +5 / +10 / +20 levels) and the cube line curve (the smoothed curve through the same blocks)
    per_level = rows["skill_lvl_all"]["pct_gain"] - 100
    for levels in (3, 10):
        line = (runner.ratio(runner.run({"skill_lvl_all": cur + levels}), reference) - 1) * 100 / levels
        assert abs(line / per_level - 1) < 0.03, (levels, line, per_level)
    # Max MP %: the cube line is the pool factor itself (no knots, no model run), and the Stat values row averages the same curve
    pct, econ = base.inputs["mp_pct_equips"], MP.economy(base)
    base_pool = S._mp_base(base.inputs)
    for points in (1, 5, 10):
        line = runner.ratio(runner.run({"mp_pct_equips": pct + points}), reference)
        assert abs(line - econ.factors(pool=base_pool * points / 100)["boss"]) < 1e-9, points
    probes = [(econ.factors(pool=a)["boss"] - 1) / (a / (base_pool / 100)) for a in S.MP_PROBES]
    assert abs((rows["mp_pct_equips"]["pct_gain"] - 100) / 100 - sum(probes) / len(probes)) < 1e-9
    # Equipment compare of a +10 All Skills line against nothing: the same curve again
    mapping = {"Skill Level Bonus — All Skills": "skill_lvl_all", "Max MP %": "mp_pct_equips"}
    cur_item = {"attack": 0.0, "lines": []}
    out = LP.equipment_exact(fp_mage, base.typed_inputs, cur_item, {"attack": 0.0, "lines": [("Skill Level Bonus — All Skills", 10.0)]}, mapping, runner=base.line_runner(long_term=True))
    lt = base.line_runner(long_term=True)
    want = (lt.ratio(lt.run({"skill_lvl_all": cur + 10}), lt.run({})) - 1) * 100
    assert abs(out["new"]["pct"] - want) < 1e-9, (out["new"]["pct"], want)
    assert out["new"]["pct"] > 0


def test_the_attack_speed_row_uses_the_same_economy_and_never_reads_better_than_without_mp():
    rows = rows_of(_owner(), keys=("attack_speed",))
    unlimited = rows_of(_owner(total_mp=99999999), keys=("attack_speed",))
    assert 6.8 < rows["attack_speed"]["units_per_1pct"] < 8.5 and abs(unlimited["attack_speed"]["units_per_1pct"] - 5.87) < 0.05
    assert rows["attack_speed"]["units_per_1pct"] > unlimited["attack_speed"]["units_per_1pct"] * 1.1


def test_what_the_price_reads_and_the_pool_rows_need_no_model_build():
    """A Max MP row has no damage side: no model is built for it; a skill-level row builds its three probes (frozen economy), nothing else."""
    base = owner_base()
    calls = []
    real = fp_mage.model
    fp_mage.model = lambda d: (calls.append(1), real(d))[1]
    try:
        entries = {k: (label, kind) for k, label, kind in S.stat_entries(base.spec, True)}
        S.stat_row(base, "mp_flat", *entries["mp_flat"])
        S.stat_row(base, "mp_pct_equips", *entries["mp_pct_equips"])
        assert calls == []
        S.stat_row(base, "skill_lvl_all", *entries["skill_lvl_all"])
        assert len(calls) == len(S.LEVEL_PROBES), calls
    finally:
        fp_mage.model = real


def test_where_the_analytic_price_does_not_apply_the_economy_is_none():
    base = owner_base()
    assert MP.economy(base) is not None
    # the workbook semantics, a switched-off module, no Total MP, a closed-form fight, Icy Soul Rock, a Bishop companion: the carried-plan pricing stays
    assert MP.economy(S._Base(_owner(), naive=True, class_module=fp_mage)) is None
    MP.ENABLED = False
    try:
        assert MP.economy(S._Base(_owner(), class_module=fp_mage)) is None
    finally:
        MP.ENABLED = True
    assert MP.economy(S._Base(_owner(total_mp=0), class_module=fp_mage)) is None
    assert MP.economy(S._Base(_owner(timeline_mode="Average"), class_module=fp_mage)) is None
    icy = S._Base(_owner(artifacts=[dict(key="icy_soul_rock", star=1)], typed_includes_artifacts=False), class_module=fp_mage)
    assert MP.economy(icy) is None
    bishop = S._Base(_owner(companion_choice="Bishop", companion_level=4, timeline_summon=10), class_module=fp_mage)
    assert bishop.model.content.timeline.bishop and MP.economy(bishop) is None
    inputs = make_inputs(hero, "Chapter Boss", "late", False, timeline_mode="Timeline", total_mp=12000)
    assert MP.economy(S._Base(inputs, class_module=hero)) is None                                     # no Element Amplification


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
