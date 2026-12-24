#!/usr/bin/env python3
"""Averaged-vs-timed CONVERGENCE: how far the timed model (``timeline_mode="Timeline"``) is from the averaged one (``"Average"``), as a table that is data.

``convergence_tolerance.json`` holds the gap measured today (written by ``gen_convergence_tolerance.py``, with a reason per class x content entry).  The tests fail when a
number moves (read why, then regenerate) and pin the structural facts that explain the gaps: the proc rate X / (1 + ICD x X) is exact for a Poisson attack stream and above it on a
regular grid, the Ring of Cycles' Basic Attack Damage starts at 110 % in the timed model and at 100 % in the averaged one.  The numbers are a record, not a verdict.

    PYTHONHASHSEED=0 python3 tests/golden/test_convergence.py        (also pytest-collectable)
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import convergence_measure as C  # noqa: E402  (pins the factor mode)

DATA = json.loads((Path(__file__).resolve().parent / "convergence_tolerance.json").read_text())
FACTOR_MODE = C.FACTOR_MODE


class Totals(unittest.TestCase):
    def test_table_covers_every_class_and_fixed_length_content(self):
        have = {(e["job"], e["content"]) for e in DATA["totals"]}
        want = {(j, c) for j in C.CLASSES for c in C.CONTENTS}
        self.assertEqual(want - have, set(), "a class / content is missing from convergence_tolerance.json (run gen_convergence_tolerance.py)")
        self.assertEqual(have - want, set())
        for e in DATA["totals"]:
            self.assertTrue(e["reason"].strip(), e)
            self.assertGreater(e["tol"], 0)

    def test_gap_per_class_and_content_stays_where_it_was_measured(self):
        problems = []
        for e in DATA["totals"]:
            ratio, _ = C.total_ratio(e["job"], e["content"], e["level"])
            if abs(ratio - e["ratio"]) > e["tol"]:
                problems.append(f"{e['job']} / {e['content']}: timed/Average {ratio:.4f}, recorded {e['ratio']:.4f} (tol {e['tol']})")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_envelope_of_the_recorded_gaps(self):
        """The recorded gaps are all inside one wide band; a number outside it is a different kind of change (the band is today's min / max, rounded outwards)."""
        # The opener now spends five wave-start stones. Serpent Assault
        # and Nautilus contribute most of this specific phase-weighted gap.
        rows = {(e["job"], e["content"]): e["ratio"] for e in DATA["totals"]}
        self.assertEqual(rows.pop(("buccaneer", "Breakthrough")), 1.5705)          # (1.5220 before the placement pipeline of 2026-12-22, 1.5500 until the replay-chosen Breakthrough plans and the integer boss clock of the Codex branch: -2.66 pp -> 1.5234; 1.5709 with the Breakthrough boss / normal weights at 0.5 on both sides instead of the old default 0.6 normal, 2026-12-24; 1.5705 on the near-goal sample stage 20-2 of the integration, convergence_measure.BREAKTHROUGH_STAGE)
        ratios = list(rows.values())
        self.assertGreater(min(ratios), 0.60)            # (0.65 until 2026-12-24: Shadower Breakthrough read 0.8293 with both models at 0.6 normal and reads 0.6307 with both at the derived / Equal 0.5 - the band is today's min rounded outwards.
        # NOT restored to 0.65 by the near-goal sample of the integration (stage 20-2, Flat ATTACK 7e7: Shadower reads 0.6329): the cause is not the replay's no-clear tie-break but the WEIGHT - with 0.5 / 0.5 the timed model's plan trades
        # normal-branch damage (timed / Average 0.60) for boss damage (0.83); with 0.6 normal it keeps the pack (0.83) and gives up the boss (0.67); the dollar total, which counts the pack ~6x, reads the plan the weighted objective chose)
        self.assertLess(max(ratios), 1.50)             # (1.45 before the value-window placement of 2026-12-17 lifted the timed side: Ice / Lightning Breakthrough 1.41 -> 1.47)

    def test_the_breakthrough_sample_is_near_the_goals_not_hopeless(self):
        """The Breakthrough sample character of every class makes REAL progress on both goals of its stage (>= 10 % of what a clear needs): where it removes ~1e-4 of the boss, the replay's no-clear tie-break chooses the
        plan and the table measures the tie-break, not the gap of the models (``convergence_measure.BREAKTHROUGH_STAGE``).  Measured at 20-2 / Flat ATTACK 7e7: normal 0.29 .. 1.20, boss 0.14 .. 1.20."""
        from engine.common import goals
        weak = []
        for job in C.CLASSES:
            g = goals.resolve(C.module(job).model, C.inputs(job, "Breakthrough", timeline_mode="Timeline"))
            if g is None or g.p_normal is None or min(g.p_normal, g.p_boss) < 0.10:
                weak.append(f"{job}: {g}")
        self.assertEqual(weak, [], "\n".join(weak))

    def test_entries_outside_five_percent_name_the_rows_that_moved(self):
        for e in DATA["totals"]:
            if abs(e["ratio"] - 1) > 0.05:
                self.assertIn("rows that moved most", e["reason"], e)


class ProcRate(unittest.TestCase):
    def test_regular_grid_is_never_below_the_closed_form(self):
        for e in DATA["proc_regular_grid"]["entries"]:
            gap = C.proc_gap_regular(e["chance"], e["rate"], e["icd"])
            self.assertAlmostEqual(gap, e["gap"], delta=0.002, msg=str(e))
            self.assertGreaterEqual(gap, -1e-9, e)                      # the timed rate is never BELOW X / (1 + ICD X)
            if e["icd"] == 0:
                self.assertAlmostEqual(gap, 0, delta=1e-9, msg=str(e))  # no cooldown: exactly chance x attacks

    def test_poisson_stream_agrees_with_the_closed_form(self):
        spec = DATA["proc_poisson"]
        for e in spec["entries"]:
            gap = C.proc_gap_poisson(e["chance"], e["rate"], e["icd"], spec["seconds"], spec["seed"])
            self.assertAlmostEqual(gap, e["gap"], delta=0.002, msg=str(e))
            self.assertLess(abs(gap), spec["max_abs_gap"], e)

    def test_real_profiles(self):
        entries = DATA["proc_real"]
        # These two comparisons include window alignment or a blended target
        # count. Pin the counts as well as the ratio instead of assuming the
        # stationary, branch-specific envelope used by the original profiles.
        special = {("blaze_wizard", "ORBITAL_EXPLOSION"), ("marksman", "BOLT_SURPLUS")}
        original = {"fp_mage", "ice_lightning_mage", "buccaneer", "corsair"}
        self.assertEqual({e["job"] for e in entries}, original | {j for j, _ in special})
        for job, passive in special:
            self.assertEqual({e["content"] for e in entries if (e["job"], e["passive"]) == (job, passive)},
                             set(C.CONTENTS))
        problems = []
        for job, content in sorted({(e["job"], e["content"]) for e in entries}):
            measured = C.proc_real(job, content)
            recorded = {(e["passive"], e["branch"]): e for e in entries if (e["job"], e["content"]) == (job, content)}
            if set(measured) != set(recorded):
                problems.append(f"{job} / {content}: procs {sorted(measured)} != recorded {sorted(recorded)}")
                continue
            for key, (ratio, timed, averaged) in measured.items():
                e = recorded[key]
                if abs(ratio - e["ratio"]) > e["tol"]:
                    problems.append(f"{job} / {content} / {key}: timed/averaged {ratio:.4f}, recorded {e['ratio']:.4f}")
                if (job, key[0]) in special:
                    with self.subTest(job=job, content=content, proc=key):
                        self.assertGreaterEqual(timed, 0)
                        self.assertGreater(averaged, 0)
                        self.assertEqual(round(timed, 3), e["timed"])
                        self.assertEqual(round(averaged, 3), e["averaged"])
                elif not 0.75 <= ratio <= 1.30:
                    problems.append(f"{job} / {content} / {key}: {ratio:.3f} is outside the 0.75 .. 1.30 envelope")
        self.assertEqual(problems, [], "\n".join(problems))


class Poison(unittest.TestCase):
    def test_poison_rows(self):
        problems = []
        for e in DATA["poison"]["entries"]:
            got = C.poison_ratios(e["content"], e["level"])
            for key, want in e["ratios"].items():
                if (got[key] is None) != (want is None) or (want is not None and abs(got[key] - want) > 0.01):
                    problems.append(f"{e['content']} Lv{e['level']} {key}: {got[key]} recorded {want}")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_unlock_gating_below_the_early_unlock_levels(self):
        """Both models gate the poison rows at their real unlock levels (Elemental Drain 50, Creeping Toxin 69; owner 2026-12-16): below it both rows are 0 (no ratio)."""
        by = {(e["content"], e["level"]): e["ratios"] for e in DATA["poison"]["entries"]}
        self.assertIsNone(by[("World Boss", 55)]["CREEPING_TOXIN"])
        self.assertGreater(by[("World Boss", 72)]["CREEPING_TOXIN"], 0.5)


class RingOfCycles(unittest.TestCase):
    def test_gate_difference_is_recorded_and_exact(self):
        for e in DATA["ring_gate"]["entries"]:
            averaged, timed = C.ring_bonus(e["crit_rate"])
            self.assertAlmostEqual(averaged, e["averaged"], places=3, msg=str(e))
            self.assertAlmostEqual(timed, e["timed"], places=3, msg=str(e))
            if e["crit_rate"] >= 110:
                self.assertAlmostEqual(averaged, timed, places=6, msg="from 110 % both models give the same Basic Attack Damage")
            elif e["crit_rate"] > 100:
                self.assertAlmostEqual(averaged, timed, places=6, msg="continuous from 100 % in both models (owner 2026-12-16)")
                self.assertGreater(averaged, 0)

    def test_both_models_cap_at_100_points_over(self):
        averaged, timed = C.ring_bonus(250)
        self.assertAlmostEqual(averaged, C.ring_bonus(200)[0])
        self.assertAlmostEqual(timed, C.ring_bonus(200)[1])


if __name__ == "__main__":
    unittest.main()
