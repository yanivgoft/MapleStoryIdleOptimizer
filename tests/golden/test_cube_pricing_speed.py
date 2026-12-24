#!/usr/bin/env python3
"""ENGINE-ONLY: the bit-identical speed-ups of the Cubes pricing (2026-12-24, owner: "cube pricing still takes very long"; KNOWN_GAPS "Cube pricing speed").

  (a) ``ModelBase.dps_triple()`` IS the ``(total_dps, boss_dps, normal_dps)`` of ``result()`` - the operands and their order are the same, so ``_Base.block`` (which now reads the triple and no
      longer builds the whole result, in Breakthrough two Codex replays of the clear) returns the very numbers it returned before - for every class, with and without a companion / artifacts;
  (b) ``run_iter(stat_keys=...)``: a partial stats table holds, row for row, the very rows of the full table (the rows are independent: ``stat_row``), in table order, with its own plan;
  (c) ``cubes.lines_rate_keys``: the stat rows the lines-mode pricing needs.  The rate of a stat WITH a model curve is never read: poisoning those table entries (NaN) changes no row of a full sheet in
      any class, and a pricing built from the needed rows alone gives the rows of the pricing built from every row;
  (d) the process memo of ``LineRunner`` model runs (``line_pricing._RUNS``): memoised == unmemoised bit for bit, a second runner of the same character repeats nothing, another character / another Max
      MP % total of an MP run never shares an entry, the memo is bounded.

    python3 tests/golden/test_cube_pricing_speed.py        (also pytest-collectable)
"""
import math
import sys
import time
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import engine  # noqa: E402
from engine import cubes, sens_specs, sensitivity  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def _module(cid):
    return import_module(f"engine.classes.{cid}")


def _inputs(cid, content="Chapter Boss", comp=True, **over):
    d = make_inputs(_module(cid), content, "late", comp, **{"timeline_mode": "Timeline", **over})
    d["typed_includes_artifacts"] = False
    d["total_mp"] = 12000
    return d


# ---- (a) dps_triple ----------------------------------------------------------------------------------------------------------------------------------------------
def test_a_dps_triple_is_the_triple_of_result_in_every_class_and_content():
    checked = 0
    for cid in engine.CLASSES:
        module = _module(cid)
        for content, comp in (("Chapter Boss", True), ("World Boss", False), ("Breakthrough", True), ("Chapter Hunt", True), ("Weapon Dungeon", False)):
            if cid not in ("fp_mage", "hero", "bishop") and content != "Chapter Boss":
                continue                                   # (every class x a boss fight, three classes x every kind of content incl. Breakthrough's replay)
            m = module.model(_inputs(cid, content, comp))
            r = m.result()
            assert m.dps_triple() == (r["total_dps"], r["boss_dps"], r["normal_dps"]), (cid, content)
            checked += 1
    assert checked >= 16


def test_a_the_owner_characters_too():
    import json
    for name in ("breakthrough_40_2", "chapter_boss", "world_boss"):
        d = {k: v for k, v in json.load(open(HERE / f"fp_mage_owner_{name}_inputs.json")).items() if v is not None}
        d["typed_includes_artifacts"] = True
        m = fp_mage.model(d)
        r = m.result()
        assert m.dps_triple() == (r["total_dps"], r["boss_dps"], r["normal_dps"]), name


def test_a_block_returns_what_it_returned_before():
    """``_Base.block`` = the triple of ``model(block inputs).result()`` and (with ``detail``) the stun signature of its ``timeline``, for probes that keep the baseline's potion."""
    base = sensitivity._Base(_inputs("fp_mage", "Breakthrough", True, chapter_stage="39-2"), class_module=fp_mage)
    for overrides, sens in (({"crit_rate": 80.0}, None), ({"boss_damage": 60.0}, {}), ({"def_pen": 61.0, "attack_pct": 3000.0}, None)):
        res = fp_mage.model(base._block_inputs(overrides, sens)).result()
        detail = {}
        got = base.block(overrides, sens, detail=detail)
        assert got == (res["total_dps"], res["boss_dps"], res["normal_dps"])
        assert detail["stuns"] == sensitivity.stun_signature(res.get("timeline"))
        assert base.block(overrides, sens) == got


# ---- (b) a partial stats table ------------------------------------------------------------------------------------------------------------------------------------
def test_b_a_partial_stats_table_holds_the_rows_of_the_full_one():
    inp = _inputs("fp_mage", "Chapter Boss", True)
    keys = {"damage", "crit_damage", "skill_damage", "basic_attack_damage"}
    full = {k: v for k, v in sensitivity.run(fp_mage, dict(inp), which=["stats"])["stats"].items()}
    part = sensitivity.run_iter(fp_mage, dict(inp), which=["stats"], stat_keys=keys)
    events = list(part)
    plan = events[0][2]
    assert [i["key"] for i in plan["items"]["stats"]] == [r["key"] for r in full["rows"] if r["key"] in keys] and plan["total"] == len(keys)
    result = sensitivity.assemble(events)
    assert result["baseline_total"] == sensitivity.run(fp_mage, dict(inp), which=["stats"])["baseline_total"]
    rows = result["stats"]["rows"]
    assert [r["key"] for r in rows] == [r["key"] for r in full["rows"] if r["key"] in keys]            # table order
    by_key = {r["key"]: r for r in full["rows"]}
    for r in rows:
        assert r == by_key[r["key"]], r["key"]                                                           # the very row (every field, every bit)
    assert {k: v for k, v in result["stats"].items() if k != "rows"} == {k: v for k, v in full.items() if k != "rows"}
    # no keys = the full table, as before
    assert sensitivity.plan(fp_mage, dict(inp), ["stats"])["total"] == len(full["rows"])


# ---- (c) the rows the pricing needs ---------------------------------------------------------------------------------------------------------------------------------
def _gear_rows():
    """Four rows (a slot with its own special line each) over the cheap-to-evaluate stats: every stat of those slots' roll pools is enumerated, so every priced stat is read."""
    out = cubes.default_gear()
    pick = {("head", "Potential"): "epic", ("ring2", "Bonus Potential"): "unique", ("earrings", "Potential"): "epic", ("pocket", "Bonus Potential"): "unique"}
    rows = []
    for g in out:
        if (g["slot"], g["potential_type"]) in pick:
            rows.append(dict(g, rarity=pick[(g["slot"], g["potential_type"])]))
        else:
            rows.append(g)
    return rows, {i for i, g in enumerate(rows) if (g["slot"], g["potential_type"]) in pick}


def _mapping(cid, feature):
    sys.path.insert(0, str(HERE.parents[1]))
    from api import features
    return features._map(cid, feature)


def test_c_the_rate_of_a_stat_with_a_curve_is_never_read():
    gear, only = _gear_rows()
    audited = 0
    for cid in engine.CLASSES:
        inp = _inputs(cid, "World Boss", False, timeline_mode="Average")
        module = _module(cid)
        mapping, sub = _mapping(cid, "cubes"), _mapping(cid, "cubes_sub_stat_pct")
        keys = cubes.lines_rate_keys(module, inp, mapping, sub)
        sure = cubes.certain_curve_stats(module, inp, mapping)
        assert keys and sure
        sens = sensitivity.run(module, dict(inp), which=["stats"])
        assert keys <= {r["key"] for r in sens["stats"]["rows"]}
        plain = cubes.pricing_from_sensitivity(sens, dict(inp), module, stat_to_key=mapping, sub_stat_pct_lines=sub)
        assert plain.line_curves is not None
        poisoned = cubes.pricing_from_sensitivity(sens, dict(inp), module, stat_to_key=mapping, sub_stat_pct_lines=sub)
        for stat in sure:
            poisoned.dps_per_unit[stat] = math.nan                          # (read anywhere = a NaN in the row)
        a = cubes.recommend(gear, plain, only=only, sort=False, max_cubes=120, milestones=[5, 120], include_curve=True)
        b = cubes.recommend(gear, poisoned, only=only, sort=False, max_cubes=120, milestones=[5, 120], include_curve=True)
        assert a == b, cid
        # ... and a pricing from the NEEDED rows alone is the pricing of the whole table
        light = dict(sens, stats=dict(sens["stats"], rows=[r for r in sens["stats"]["rows"] if r["key"] in keys]))
        c = cubes.recommend(gear, cubes.pricing_from_sensitivity(light, dict(inp), module, stat_to_key=mapping, sub_stat_pct_lines=sub), only=only, sort=False, max_cubes=120, milestones=[5, 120], include_curve=True)
        assert a == c, cid
        audited += 1
    assert audited == len(engine.CLASSES)


def test_c_the_needed_rows_are_few_and_never_the_heavy_ones():
    heavy = {"skill_lvl_1st", "skill_lvl_2nd", "skill_lvl_3rd", "skill_lvl_4th", "skill_lvl_all", "mp_flat", "mp_pct_equips", "skill_cooldown_decrease", "buff_duration_increase_pct",
             "attack_speed", "companion_summon_time_increase_pct"}
    for cid in engine.CLASSES:
        inp = _inputs(cid, "World Boss", False)
        keys = cubes.lines_rate_keys(_module(cid), inp, _mapping(cid, "cubes"), _mapping(cid, "cubes_sub_stat_pct"))
        table = len(sensitivity.stat_entries(sens_specs.get(cid), True))
        assert keys and len(keys) <= 9 and len(keys) < table / 3, (cid, sorted(keys), table)
        assert not (keys & heavy), (cid, sorted(keys & heavy))
    # a class without a spec needs everything (None)
    class NoSpec:
        CLASS_ID = "nope"
    assert cubes.lines_rate_keys(NoSpec, {}) is None


# ---- (d) the process memo of the model runs ------------------------------------------------------------------------------------------------------------------------
def _runner(inp, **kw):
    from engine import line_pricing as LP
    return LP.LineRunner(sensitivity._Base(dict(inp), class_module=fp_mage), **kw)


TOTALS = ({"crit_rate": 95.0}, {"def_pen": 72.5, "int_pct": 410.0}, {"basic_attack_target_increase": 4.0}, {"mp_pct_equips": 41.0}, {"mp_flat": 900.0}, {"skill_lvl_all": 33.0}, {"attack_speed": 40.0}, {})


def test_d_memoised_runs_equal_unmemoised_ones_and_are_shared_between_runners():
    from engine import line_pricing as LP, smoothing
    inp = _inputs("fp_mage", "World Boss", False, mp_pct_potentials=0.0)
    inp["mp_pct_equips"] = 35.0
    saved = LP.RUN_MEMO_SIZE
    try:
        LP.RUN_MEMO_SIZE = 0
        LP.clear_run_memo()
        smoothing.clear_store()
        plain = [_runner(inp, smooth=False).run(t) for t in TOTALS]
        LP.RUN_MEMO_SIZE = 4096
        LP.clear_run_memo()
        a = _runner(inp, smooth=False)
        first = [a.run(t) for t in TOTALS]
        assert first == plain                                                     # (bit for bit)
        runs = a.evaluations
        assert runs >= len(TOTALS) - 1
        b = _runner(inp, smooth=False)                                           # another runner of the SAME character (another pricing / Equipment compare): no model run at all
        assert [b.run(t) for t in TOTALS] == plain
        assert b.memo_hits == b.evaluations == runs and a.memo_hits == 0         # (``evaluations`` counts the runs of the runner's own work, so an answer never depends on the memo's history)
        # a different character never shares: boss damage differs, the answer differs and is computed
        other = _runner(dict(inp, boss_damage=inp["boss_damage"] + 25), smooth=False)
        assert other.run({"crit_rate": 95.0}) != plain[0] and other.evaluations >= 1 and other.memo_hits == 0
        # the Max MP % lines of the gear are part of the key of the MP runs only
        with_lines = dict(inp, mp_pct_potentials=12.0)
        c = _runner(with_lines, smooth=False)
        assert c.run({"crit_rate": 95.0}) == plain[0] and c.memo_hits == c.evaluations == 1       # a non-MP run: the lines are not in its key (the model never reads them)
        got = c.run({"mp_pct_equips": 41.0})
        assert c.evaluations == 2 and c.memo_hits == 1                             # an MP run reads them: its own entry (the total is split into base MP and the lines)
        LP.RUN_MEMO_SIZE = 0
        assert _runner(with_lines, smooth=False).run({"mp_pct_equips": 41.0}) == got      # (and equals the unmemoised run of that character)
        LP.RUN_MEMO_SIZE = 4096
    finally:
        LP.RUN_MEMO_SIZE = saved
        LP.clear_run_memo()


def test_d_the_run_memo_is_bounded():
    from engine import line_pricing as LP
    inp = _inputs("fp_mage", "Chapter Hunt", False, timeline_mode="Average")
    saved = LP.RUN_MEMO_SIZE
    try:
        LP.RUN_MEMO_SIZE = 5
        LP.clear_run_memo()
        r = _runner(inp, smooth=False)
        for i in range(12):
            r.run({"crit_rate": 10.0 + i})
        assert len(LP._RUNS) <= 5
    finally:
        LP.RUN_MEMO_SIZE = saved
        LP.clear_run_memo()


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        t = time.time()
        fn()
        print(f"ok: {fn.__name__} ({time.time() - t:.1f}s)", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
