#!/usr/bin/env python3
"""The accuracy / time table of the WARM START prototype (engine/common/warm.py, ``placement._warm``; docs/performance_2026-12-24.md).

For every (class, content) a base character is computed once (full search; the warm table remembers its plan), then for every small stat change

  * WARM: ``compute`` of the changed character with the warm start ON, starting from the base's remembered plan, and
  * FULL: ``compute`` of the same changed character with every memo cleared and the warm start OFF (the search from the plain rotation, what the app does today),

each timed in CPU seconds of this process.  The accuracy cost of a warm result is its weighted relative growth over the FULL result,
``(1 - w) boss_warm / boss_full + w normal_warm / normal_full - 1`` in % (negative = the warm plan is worse; ``w`` = the content's normal-monster weight): the same blend as the placement objective.

    python3 tests/perf/warm_matrix.py [--classes fp_mage hero ...] [--contents "World Boss" ...] [--changes boss_damage:1.10 ...] [--out table.json]

Python 3.11, PYTHONHASHSEED=0.  CPU time stays comparable when the machine is loaded; the wall clock does not.
"""
import argparse
import importlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "golden"))

OWNER_FILES = {"Breakthrough": "breakthrough_40_2", "Chapter Boss": "chapter_boss", "World Boss": "world_boss"}
DEFAULT_CHANGES = ("boss_damage:1.05", "boss_damage:1.10", "boss_damage:1.25", "final_damage:1.10", "attack_speed:1.10", "attack_speed:1.25", "skill_cooldown_decrease:+2",
                   "buff_duration_increase_pct:+10", "skill_lvl_4th:+20", "skill_lvl_all:+10", "companion_summon_time_increase_pct:+10")


def base_inputs(cls, content):
    import factor_mode
    factor_mode.pin("extended")
    import snapshot_common as SC
    module = importlib.import_module(f"engine.classes.{cls}")
    if cls == "fp_mage" and content in OWNER_FILES:
        d = {k: v for k, v in json.load(open(REPO / "tests" / "golden" / f"fp_mage_owner_{OWNER_FILES[content]}_inputs.json")).items() if v is not None}
    else:
        d = SC.make_inputs(module, content, "late", True)
        d["timeline_mode"] = "Timeline"
        d["total_mp"] = 12000
    d["typed_includes_artifacts"] = True
    return module, d


def weighted_growth(warm, full):
    w = (full.get("weights") or {}).get("normal")
    if w is None:
        w = (full.get("derived") or {}).get("normal_weight", 0.0)
    b = warm["boss_dps"] / full["boss_dps"] if full["boss_dps"] else 1.0
    n = warm["normal_dps"] / full["normal_dps"] if full["normal_dps"] else 1.0
    return 100 * ((1 - w) * b + w * n - 1)


def clear_memos():
    from engine.common import goals, placement, potion
    placement._CACHE.clear()
    placement._CLIMBS.clear()
    potion._CACHE.clear()
    goals._CACHE.clear()


def timed(fn, *args):
    from engine.common import placement
    placement.STATS.update(builds=0, chips=0, summons=0, pinned=0, warm=0, warm_fallback=0)
    c0 = time.process_time()
    out = fn(*args)
    return out, time.process_time() - c0, placement.STATS["builds"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--classes", nargs="+", default=["fp_mage"])
    ap.add_argument("--contents", nargs="+", default=["Chapter Boss"])
    ap.add_argument("--changes", nargs="+", default=list(DEFAULT_CHANGES))
    ap.add_argument("--out")
    ap.add_argument("--ungated", action="store_true", help="also run the warm start with the macro gate of the repair OFF (what the gate costs)")
    ap.add_argument("--buff-coverage", choices=("exact", "off"), help="engine/common/macro.py BUFF_COVERAGE for this run (default: the engine's)")
    ap.add_argument("--fit", type=float, help="engine/common/warm.py FIT for this run (default: the engine's)")
    a = ap.parse_args()
    from engine import plan_hint
    from engine.common import macro, warm
    if a.buff_coverage:
        macro.BUFF_COVERAGE = a.buff_coverage
    if a.fit is not None:
        warm.FIT = a.fit
    warm.CHEAP_CONTENTS = ()                  # the matrix measures the warm start itself, also on the contents the production gate keeps cold (``warm.CHEAP_CONTENTS``)
    print(f"macro.BUFF_COVERAGE={macro.BUFF_COVERAGE} warm.FIT={warm.FIT} MAX_CHANGE={warm.MAX_CHANGE}", flush=True)
    rows = []
    for cls in a.classes:
        for content in a.contents:
            module, base = base_inputs(cls, content)
            warm.ENABLED = True
            warm.clear()
            clear_memos()
            out_base, t_base, b_base = timed(module.compute, base)
            saved = dict(warm._PLANS)
            print(f"[{cls} / {content}] base {t_base:.1f} s CPU, {b_base} builds; remembered {len(saved)} plan(s)", flush=True)
            for change in a.changes:
                stat, amount = change.split(":")
                if stat not in base or not isinstance(base[stat], (int, float)):
                    continue
                # "stat:1.10" multiplies, "stat:+3" adds (a stat that is 0 at the base: cooldown decrease)
                changed = dict(base, **{stat: base[stat] + float(amount[1:]) if amount.startswith("+") else base[stat] * float(amount)})
                warm.ENABLED = True
                warm._PLANS.clear()
                warm._PLANS.update(saved)
                hits0 = warm.STATS["hits"]
                warm.LAST.clear()
                out_warm, t_warm, b_warm = timed(module.compute, changed)
                decision = dict(warm.LAST)
                used = warm.STATS["hits"] > hits0
                state_warm = plan_hint.state_of(module, changed)           # (a memo hit: the plan this compute played) its macro signature, to compare with the full search's
                from engine.common import placement
                fell_back = placement.STATS.get("warm_fallback", 0)
                forced = None
                if fell_back:
                    # the fit rule sent this case back to the full search: what would the warm plan have cost in accuracy had it been kept (both rules off)?  (accuracy only: the caches are warm by now)
                    keep_fit, keep_macro = warm.FIT, warm.MACRO_RULE
                    clear_memos()
                    warm._PLANS.clear()
                    warm._PLANS.update(saved)
                    warm.ENABLED, warm.FIT, warm.MACRO_RULE = True, 0.0, False
                    forced, t_forced, b_forced = timed(module.compute, changed)
                    warm.FIT, warm.MACRO_RULE = keep_fit, keep_macro
                warm.ENABLED = False
                clear_memos()
                out_full, t_full, b_full = timed(module.compute, changed)
                state_full = plan_hint.state_of(module, changed)
                missed = macro.diff(state_warm["macro"], state_full["macro"]) if state_warm and state_full else None
                row = dict(cls=cls, content=content, change=change, warm_cpu=t_warm, full_cpu=t_full, warm_builds=b_warm, full_builds=b_full, warm_used=used,
                           growth_pct=weighted_growth(out_warm, out_full), boss_pct=100 * (out_warm["boss_dps"] / out_full["boss_dps"] - 1) if out_full["boss_dps"] else 0.0,
                           normal_pct=100 * (out_warm["normal_dps"] / out_full["normal_dps"] - 1) if out_full["normal_dps"] else 0.0,
                           fallback_total=fell_back, decision={k: v for k, v in decision.items()},
                           macro_missed=None if missed is None else len(missed), macro_missed_diff=None if missed is None else missed[:4],
                           macro_casts=None if not state_full else len(state_full["macro"]))
                if a.ungated:
                    warm._PLANS.clear()
                    warm._PLANS.update(saved)
                    clear_memos()
                    warm.ENABLED, warm.GATE = True, False
                    ungated, t_ung, _b = timed(module.compute, changed)
                    warm.GATE = True
                    warm.ENABLED = False
                    row.update(ungated_growth_pct=weighted_growth(ungated, out_full), ungated_cpu=t_ung)
                if forced is not None:
                    row.update(forced_growth_pct=weighted_growth(forced, out_full), forced_cpu=t_forced, forced_builds=b_forced)
                g0, g1 = out_base.get("goals"), out_full.get("goals")
                if g0 and g1:                                              # Breakthrough: how far the goal weights move with the change (what reusing the base character's weights would cost)
                    row.update(weight_base=g0["normal_weight"], weight_changed=g1["normal_weight"], p_normal_base=g0["normal_progress"], p_normal_changed=g1["normal_progress"],
                               p_boss_base=g0["boss_progress"], p_boss_changed=g1["boss_progress"])
                rows.append(row)
                if a.out:
                    json.dump(rows, open(a.out, "w"), indent=1)            # (written after every case: a long run can be read while it goes on)
                print("  %-18s warm %5.1f s (%3d builds) full %5.1f s (%3d builds)  saved %3.0f %%  warm vs full %+6.2f %% (boss %+6.2f normal %+6.2f)  %s" % (
                    change, t_warm, b_warm, t_full, b_full, 100 * (1 - t_warm / t_full) if t_full else 0, row["growth_pct"], row["boss_pct"], row["normal_pct"],
                    ("warm" if used and not fell_back else "FELL BACK to the full search (a forced warm plan would be %+.2f %% vs full)" % row["forced_growth_pct"] if used else "no neighbour")), flush=True)
    if a.out:
        json.dump(rows, open(a.out, "w"), indent=1)
    if rows:
        growth = [r["growth_pct"] for r in rows]
        print("cases %d: warm vs full mean %+.3f %% worst %+.3f %%; CPU warm %.0f s full %.0f s (%.0f %%)" % (
            len(rows), sum(growth) / len(growth), min(growth), sum(r["warm_cpu"] for r in rows), sum(r["full_cpu"] for r in rows),
            100 * sum(r["warm_cpu"] for r in rows) / max(1e-9, sum(r["full_cpu"] for r in rows))))


if __name__ == "__main__":
    main()
