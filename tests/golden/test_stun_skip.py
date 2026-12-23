#!/usr/bin/env python3
"""``stun_skip`` in the timed stun vector (``src/companion_python_model.py``: ``stun_vector``): a companion skill that "marks the target; the next cast stuns" (Marksman's
third skill: ``stun_skip=1``) does not stun with its first ``stun_skip`` casts.  The vector the Status Effect Damage engine reads must follow that, in both of its code paths
(timed impacts and the periodic fallback), and skipping more casts must remove exactly one cast's stun each.

The kit rows are module data: the test edits the Marksman row in place and restores it.

    PYTHONHASHSEED=0 python3 tests/golden/test_stun_skip.py        (also pytest-collectable)
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")

import companion_kits as K  # noqa: E402
from engine.classes import hero  # noqa: E402

BINS = 45


def a3():
    return next(r for r in K.ROWS if r["comp"] == "Marksman" and r["id"] == "a3")


def vector(mode):
    p = dict(hero.defaults("Breakthrough"), level=200, chapter_stage="39-2", companion_choice="Marksman", companion_level=12, timeline_mode=mode)
    return hero._Model(p).companion_result["stun_vector"](BINS)


class StunSkip(unittest.TestCase):
    def setUp(self):
        self.row = a3()
        self.saved = (self.row["stun_skip"], self.row["stun"])

    def tearDown(self):
        self.row["stun_skip"], self.row["stun"] = self.saved

    def run_skip(self, mode, skip):
        self.row["stun_skip"] = skip
        return vector(mode)

    def test_the_kit_row_is_the_one_the_test_edits(self):
        self.assertEqual((self.row["stun_skip"], self.row["stun"]), (1, 2))

    def test_each_skipped_cast_removes_exactly_one_cast_of_stun(self):
        for mode in ("Timeline", "Average"):
            totals = [sum(self.run_skip(mode, k)) for k in (0, 1, 2, 3)]
            steps = [a - b for a, b in zip(totals, totals[1:])]
            self.assertTrue(all(s > 0 for s in steps), (mode, totals))
            for s in steps:
                self.assertAlmostEqual(s, steps[0], places=9, msg=(mode, totals))          # one cast = the same stun every time
            self.assertLessEqual(steps[0], 2.0 + 1e-9)                                     # never more than the skill's stun length

    def test_timed_impacts_the_skipped_cast_is_removed_where_it_landed(self):
        """Timeline: the vectors with skip k and k+1 differ only in the seconds of the k-th cast, and later casts differ later.

        Since e0331e0 (the offline integer boss clock, docs/combat/breakthrough.md "Offline movement timing") a removed stun also moves the boss's walk by a 16 mm step, so a LATER projectile can land a
        few milliseconds off (skip 1 -> 2: 12 ms of the last cast's stun cross from second 33 to second 34).  The invariant is therefore stated on the CUMULATIVE stun (skipping a cast never adds stun
        before any time) and the bins that carry the removed cast are the ones that differ by more than one clock tick (TICK = the 100 ms AI gate); stun that moves is net zero."""
        TICK = 0.1
        v = [self.run_skip("Timeline", k) for k in (0, 1, 2, 3)]
        windows = []
        for a, b in zip(v, v[1:]):
            moved = [i for i, (x, y) in enumerate(zip(a, b)) if abs(x - y) > TICK]
            cumulative_a, cumulative_b = 0.0, 0.0
            for x, y in zip(a, b):
                cumulative_a, cumulative_b = cumulative_a + x, cumulative_b + y
                self.assertGreaterEqual(cumulative_a, cumulative_b - 1e-9, "skipping a cast never adds stun before any time")
            self.assertTrue(moved and all(x >= y - TICK for x, y in zip(a, b)), "skipping a cast never adds stun (beyond one clock tick of a shifted later impact)")
            self.assertLessEqual(moved[-1] - moved[0], 2, "a 2 s stun touches at most 3 one-second bins")
            self.assertEqual(moved, list(range(moved[0], moved[-1] + 1)))
            small = [(x - y) for x, y in zip(a, b) if 1e-12 < abs(x - y) <= TICK]
            self.assertTrue(all(abs(d) <= TICK for d in small))                                    # a shifted impact moves at most one tick of stun ...
            self.assertAlmostEqual(sum(a) - sum(b), sum(x - y for x, y in zip(a, b) if abs(x - y) > TICK), places=9)      # ... and the total is exactly the removed cast's stun
            windows.append(moved)
        self.assertTrue(all(w1[-1] < w2[0] for w1, w2 in zip(windows, windows[1:])), windows)

    def test_skipping_every_cast_equals_a_skill_without_stun(self):
        for mode in ("Timeline", "Average"):
            all_skipped = self.run_skip(mode, 99)
            self.row["stun_skip"] = 1
            self.row["stun"] = 0
            without = vector(mode)
            self.row["stun"] = self.saved[1]
            self.assertEqual(all_skipped, without, mode)


if __name__ == "__main__":
    unittest.main()
