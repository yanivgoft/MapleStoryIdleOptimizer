#!/usr/bin/env python3
"""ENGINE-ONLY: the incremental stat values (2026-12-21): ``engine.sensitivity.run_iter`` yields the rows as they are calculated and ``run`` is that stream in table order.

Pinned: the stream's tables are bit-identical to ``run`` (any order of the rows), the event order / counters / plan, the cheap rows come first (heavy probes last), the baseline is
built once, a closed stream stops, a part is complete only with its ``part`` event, ranking fields are None until then, ``replay_events`` rebuilds the same result, the plan is
known before anything is built, and the stream costs what the plain call costs.

    python3 tests/golden/test_sensitivity_stream.py        (also pytest-collectable)
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import sensitivity as S  # noqa: E402
from engine.classes import bishop, dawn_warrior, fp_mage, hero  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def inputs(module, content="Chapter Boss", **over):
    return make_inputs(module, content, "late", True, **over)


def timed(module, content="Chapter Boss", **over):
    """The app's default (the timed rotation, Total MP entered): the rows with probes (levels, Max MP, Attack Speed) exist."""
    return inputs(module, content, timeline_mode="Timeline", total_mp=12000, **over)


def dump(x):
    return json.dumps(x, sort_keys=False)


def events(module, d, which=None, **kw):
    return list(S.run_iter(module, d, which, **kw))


# ---- the stream equals the plain call ------------------------------------------------------------------------------------------------------
def test_stream_is_bit_identical_to_run_in_both_orders():
    for module, content in ((fp_mage, "World Boss"), (hero, "Breakthrough"), (dawn_warrior, "Chapter Boss"), (bishop, "Chapter Hunt")):
        d = inputs(module, content)
        plain = S.run(module, d)
        cheap = S.assemble(events(module, d, cheap_first=True))
        table = S.assemble(events(module, d, cheap_first=False))
        assert dump(plain) == dump(cheap) == dump(table), (module.CLASS_ID, content)


def test_timed_probe_rows_are_identical_whatever_the_order():
    d = timed(hero)
    plain = S.run(hero, d, which=["stats", "artifacts"])
    assert dump(plain) == dump(S.assemble(events(hero, d, ["stats", "artifacts"], cheap_first=True)))
    keys = [r["key"] for r in plain["stats"]["rows"]]
    assert "attack_speed" in keys and "mp_flat" in keys and "skill_lvl_4th" in keys


def test_parts_selection_and_options_follow_run():
    d = dict(inputs(fp_mage, "World Boss"), artifact_stars={"charm_of_the_undead": 0})
    for which in (["cdr"], ["companions", "summon_time"], ["artifacts"], "stats"):
        assert dump(S.run(fp_mage, d, which=which, companion_level=5)) == dump(S.assemble(events(fp_mage, d, which, companion_level=5)))
    assert S.run(fp_mage, d, which=[]) == S.assemble(events(fp_mage, d, []))      # (nothing asked: the header only)


# ---- events: order, plan, counters ---------------------------------------------------------------------------------------------------------
def test_event_order_plan_counters_and_part_events():
    d = timed(hero)
    ev = events(hero, d, ["stats", "artifacts", "companions"])
    kinds = [k for _p, k, _x in ev]
    assert kinds[0] == "plan" and kinds[1] == "base" and kinds[-1] == "done"
    plan = ev[0][2]
    assert plan["parts"] == ["stats", "artifacts", "companions"]
    assert plan["total"] == sum(len(v) for v in plan["items"].values()) == kinds.count("row")
    assert all(set(i) == {"key", "label", "cost"} and i["cost"] > 0 for v in plan["items"].values() for i in v)
    assert plan["cost"] == sum(i["cost"] for v in plan["items"].values() for i in v)
    rows = [(p, x) for p, k, x in ev if k == "row"]
    assert [x["done"] for _p, x in rows] == list(range(1, len(rows) + 1))
    assert all(x["total"] == plan["total"] and x["cost_total"] == plan["cost"] for _p, x in rows)
    assert all(a["cost_done"] < b["cost_done"] for (_p, a), (_q, b) in zip(rows, rows[1:])) and abs(rows[-1][1]["cost_done"] - plan["cost"]) < 1e-9
    assert all(rows[i][1]["t"] <= rows[i + 1][1]["t"] for i in range(len(rows) - 1))
    for part, x in rows:                                     # a row says where it belongs and which one it is
        item = plan["items"][part][x["index"]]
        assert x["key"] == item["key"] == x["row"].get("key", x["row"].get("name"))
    # a part event follows the LAST row of its part and carries the part as run() returns it; the header is the base event
    plain = S.run(hero, d, which=["stats", "artifacts", "companions"])
    for i, (part, kind, x) in enumerate(ev):
        if kind != "part":
            continue
        assert dump(x["data"]) == dump(plain[part])
        assert ev[i - 1][1] == "row" and ev[i - 1][0] == part
        assert not any(p == part and k == "row" for p, k, _x in ev[i + 1:])
    assert [p for p, k, _x in ev if k == "part"].count("stats") == 1
    base = ev[1][2]
    assert {k: v for k, v in base.items() if k != "t"} == {k: v for k, v in plain.items() if k not in ("stats", "artifacts", "companions")}
    assert ev[-1][2]["done"] == plan["total"] == ev[-1][2]["total"]


def test_streamed_rows_are_the_final_rows_except_the_ranking_fields():
    d = inputs(fp_mage, "World Boss")
    ev = events(fp_mage, d, ["stats", "artifacts", "companions", "summon_time", "cdr"])
    plain = S.run(fp_mage, d)
    for part, kind, x in ev:
        if kind != "row":
            continue
        final = plain[part]["rows"][x["index"]]
        row = x["row"]
        if part in ("artifacts", "companions"):
            assert row["rank_position"] is None                  # known only when the part is complete
            row, final = {k: v for k, v in row.items() if k != "rank_position"}, {k: v for k, v in final.items() if k != "rank_position"}
        assert dump(row) == dump(final), (part, x["key"])


def test_cheap_rows_first_and_the_heavy_probes_last():
    d = timed(fp_mage)
    ev = events(fp_mage, d, ["stats", "artifacts"])
    plan = ev[0][2]
    costs = [plan["items"][p][x["index"]]["cost"] for p, k, x in ev if k == "row"]
    assert costs == sorted(costs), "rows are not in order of their estimated work"
    order = [x["key"] for p, k, x in ev if k == "row" and p == "stats"]
    assert order[-1] == "mp_flat"                                # the re-chosen probes (Attack Speed is no heavy probe any more: the analytic stack, two closed-form runs)
    assert order.index("flat_attack") < order.index("skill_cooldown_decrease") < order.index("skill_lvl_4th") < order.index("mp_flat")
    assert order.index("attack_speed") < order.index("skill_cooldown_decrease")
    firsts = [p for p, k, _x in ev if k == "row"][:10]
    assert set(firsts) == {"stats"}                              # the high-value rows of the page arrive first
    # the final tables keep today's order
    final = S.assemble(ev)
    assert [r["key"] for r in final["stats"]["rows"]][0] == "flat_int"
    assert [r["key"] for r in final["stats"]["rows"]] == [i["key"] for i in plan["items"]["stats"]]


def test_the_plan_is_known_before_anything_is_built_and_the_baseline_is_built_once():
    d = inputs(hero, "World Boss")
    built = []
    real = S._Base

    class Counting(real):
        def __init__(self, *a, **k):
            built.append(1)
            super().__init__(*a, **k)
    S._Base = Counting
    try:
        gen = S.run_iter(hero, d, ["stats"])
        first = next(gen)
        assert first[1] == "plan" and not built                # (nothing built yet: the UI can show the plan while the baseline is prepared)
        rest = list(gen)
    finally:
        S._Base = real
    assert len(built) == 1 and rest[-1][1] == "done"
    assert S.plan(hero, d, ["stats"]) == first[2]


def test_mp_rows_follow_total_mp_and_the_plan_counts_them():
    with_mp = S.plan(hero, timed(hero), ["stats"])
    without = S.plan(hero, inputs(hero, "Chapter Boss", total_mp=0), ["stats"])
    assert [i["key"] for i in with_mp["items"]["stats"]][-2:] == ["mp_flat", "mp_pct_equips"]
    assert with_mp["total"] == without["total"] + 2


def test_errors_before_the_first_event_and_after_the_plan():
    try:
        next(S.run_iter(hero, inputs(hero), ["nope"]))
    except ValueError as exc:
        assert "unknown part" in str(exc)
    else:
        raise AssertionError("an unknown part must raise")
    real = S._Base

    def boom(*a, **k):
        raise RuntimeError("boom")
    S._Base = boom
    try:
        gen = S.run_iter(hero, inputs(hero), ["stats"])
        assert next(gen)[1] == "plan"                          # the plan does not need the model
        try:
            next(gen)
        except RuntimeError:
            pass
        else:
            raise AssertionError("the failure must surface")
    finally:
        S._Base = real


def test_a_closed_stream_stops_after_the_row_in_progress():
    d = inputs(hero, "World Boss")
    calls = []
    real = S.stat_row

    def counting(base, key, label, kind):
        calls.append(key)
        return real(base, key, label, kind)
    S.stat_row = counting
    try:
        gen = S.run_iter(hero, d, ["stats"])
        for part, kind, _x in gen:
            if kind == "row":
                break
        gen.close()
    finally:
        S.stat_row = real
    assert len(calls) == 1
    assert list(gen) == []


def test_replay_of_a_finished_result_is_a_short_stream_of_the_same_tables():
    d = inputs(fp_mage, "World Boss")
    result = S.run(fp_mage, d, which=["stats", "companions", "cdr"])
    ev = list(S.replay_events(fp_mage, d, ["stats", "companions", "cdr"], result))
    assert [k for _p, k, _x in ev] == ["plan", "base", "part", "part", "part", "done"]
    assert dump(S.assemble(ev)) == dump(result)
    assert ev[0][2] == S.plan(fp_mage, d, ["stats", "companions", "cdr"])
    assert ev[-1][2]["done"] == ev[-1][2]["total"] == ev[0][2]["total"]


def test_the_level_and_attack_speed_rows_skip_the_single_step_that_the_probes_replace():
    d = timed(hero)
    base = S._Base(d, class_module=hero)
    blocks = []
    real = base.block

    def counting(*a, **k):
        blocks.append(1)
        return real(*a, **k)
    base.block = counting
    entry = {k: (lab, kind) for k, lab, kind in S.stat_entries(base.spec, True)}
    S.stat_row(base, "skill_lvl_4th", *entry["skill_lvl_4th"])
    assert len(blocks) == 2 * len(S.LEVEL_PROBES)              # (the +1 level step was computed and thrown away before 2026-12-21; since 2026-12-24 every probe is also played with the carried plan's pins loosened, ``_Base.slack_block``)
    blocks.clear()
    slack, S.PROBE_PIN_SLACK = S.PROBE_PIN_SLACK, 0.0
    try:
        S.stat_row(base, "skill_lvl_4th", *entry["skill_lvl_4th"])
    finally:
        S.PROBE_PIN_SLACK = slack
    assert len(blocks) == len(S.LEVEL_PROBES)
    blocks.clear()
    S.stat_row(base, "flat_attack", *entry["flat_attack"])
    assert len(blocks) == 1


# ---- cost ---------------------------------------------------------------------------------------------------------------------------------
def test_the_stream_costs_what_the_plain_call_costs():
    d = inputs(hero, "Breakthrough")
    S.run(hero, d, which=["stats", "artifacts"])                # (warm the memoised choices so both measure the same work)

    def plain():
        t = time.perf_counter()
        S.run(hero, d, which=["stats", "artifacts"])
        return time.perf_counter() - t

    def stream():
        t = time.perf_counter()
        for _ in S.run_iter(hero, d, ["stats", "artifacts"]):
            pass
        return time.perf_counter() - t
    a, b = [], []
    for _ in range(3):
        a.append(plain())
        b.append(stream())
    assert min(b) <= min(a) * 1.05 + 0.05, (a, b)


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
