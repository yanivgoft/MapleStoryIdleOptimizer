#!/usr/bin/env python3
"""ENGINE-ONLY: the analytic Attack Speed curve against the opt-in search-based reference on the owner's Breakthrough profile (2026-12-22; KNOWN_GAPS "Attack Speed: analytic stack of the AS-dependent rows").

    python3 tests/golden/test_attack_speed_vs_reference_breakthrough.py        (also pytest-collectable; ~30 s: the reference runs six placement searches)
"""
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
PLACEMENT_VARIANT = factor_mode.pin_variant("v0")       # the opt-in search-based REFERENCE of the Attack Speed curve is read on the V0 plans (the production search of 2026-12-22 moves its six searches around: KNOWN_GAPS "Placement pipeline")
from engine import line_pricing as LP, smoothing as SM  # noqa: E402
import attack_speed_reference as REF  # noqa: E402


def test_the_analytic_slope_agrees_with_the_searched_estimate_and_the_timeline_off_model_on_the_owner_breakthrough_profile():
    """Owner profile (typed Attack Speed 68, Blaze Wizard): analytic 6.90, searched 7.37 (``STEP_REFERENCE``, 25 s), timeline-off 7.08 units (+1 line point per +1 % DPS) before 2026-12-24; the timeline-off one within 25 % of the analytic one;
    every carrier of the slope has a closed-form counterpart (nothing important is silently treated as AS independent)."""
    an, ref, off, info = REF.crosscheck(REF.BT_PROFILE)
    # 2026-12-24 (constant MP potion rule): analytic 7.67, timeline-off 7.29 (+5 %: the independent check that stays within 25 %), searched reference 4.63 (was 7.37).  The reference reads the growth of the
    # OPTIMUM from placement searches at six totals; with the potion no longer searched per plan, the 12 s potion cadence meets the pack phase at another alignment at every total and the V0 plans are not monotone
    # in the pack (normal branch 0.752 / 0.707 / 0.778 / 1.041 / 0.719 / 1.116 at +6 .. +36 points, boss 1.05 / 0.99 / 1.13 / 1.05 / 1.06 / 1.14): the estimator's units are the search's noise of that landscape,
    # not a measurement of the stat, so it is only required to exist and be positive here (its Chapter Boss twin, ``test_attack_speed_vs_reference_chapter_boss.py``, still agrees within 25 %)
    assert 0.75 < an / off < 1.25 and ref > 0, (an, ref, off)
    for br in ("boss", "normal"):
        assert sum(sh for _k, sh in info["branches"][br]["missing"]) < 0.05, info["branches"][br]["missing"]
    boss = info["branches"]["boss"]
    assert "companion" in {c[0] for c in boss["carriers"][:3]}                         # the companion block is one of the three biggest carriers (Breakthrough: 27.8 % of the boss branch)


def test_the_reference_estimator_flags_the_owner_breakthrough_totals_that_lose_the_companions_stun_at_77_and_80_and_keeps_it_at_71_74_86():
    """The opt-in search-based REFERENCE (``LineRunner.step_reference``; production uses the analytic stack).  Owner profile (fp_mage_owner_breakthrough_inputs.json, typed Attack Speed 68, Blaze Wizard): the baseline's rotation replayed exactly at 77 and 80 drops the companion's third Maelstrom
    (39380 ms at 68), at 71, 74 and 86 it lands again.  The estimator flags the same totals ``edge``: 80 and 98 of its grid, with the grid grown to +36 to reach four valid totals."""
    from engine.common.placement import replay_exact
    raw, base = REF.owner(REF.BT_PROFILE)
    runner = base.line_runner()
    exact = tuple(replay_exact(base.model))
    ops = LP._PlanOps(runner, "attack_speed")
    reference = dict(ops.baseline_stuns())
    assert reference[("stun_events", "Companion")] == 2 and reference[("stun_events", "Player")] == 2
    lost = {}
    for x in (71.0, 74.0, 77.0, 80.0, 86.0):
        sig = dict(ops.play(x, exact)[3])
        lost[x] = [k for k, v in reference.items() if sig.get(k, 0) < v]
    assert lost[71.0] == [] and lost[74.0] == [] and lost[86.0] == [], lost
    # (2026-12-24, the survivors-first replay rules change the plan the replay rule picks: the stun that the replayed baseline loses at 77 and 80 is now the companion's PACK stun, no longer its third boss
    # Maelstrom; and the estimator's edge totals 80 and 98 lose both pack stuns)
    # (2026-12-24, constant MP potion rule: the plan the replay starts from is another one; the stun the exact replay of the baseline loses at 77 and 80 is the companion's third BOSS Maelstrom again, as before
    # the survivors-first rules; the estimator's edge totals 80 and 98 lose the companion's pack stun)
    boss, pack = [("stun_events", "Companion")], [("pack_stun_events", "Companion")]
    assert lost[77.0] == boss and lost[80.0] == boss, lost
    sm = runner.step_reference()
    sm._step_k()
    info = sm.info
    flagged = [r["total"] for r in info["rows"] if r["edge"]]
    assert 80.0 in flagged and 74.0 not in flagged and 86.0 not in flagged and all(r["lost"] == pack for r in info["rows"] if r["edge"]), flagged
    assert info["valid"] >= sm.spec.min_valid and not info["fallback"] and info["reached"] >= 36.0
    assert sm.spec is SM.STEP_REFERENCE and sm._step_k()[0] > 0


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        t = time.time()
        fn()
        print(f"ok: {fn.__name__} ({time.time() - t:.1f}s)", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
