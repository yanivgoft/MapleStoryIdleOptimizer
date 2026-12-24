#!/usr/bin/env python3
"""ENGINE-ONLY: Stat values rows of a stat that can only HELP never read below 100 (owner, 2026-12-24: 'Cooldown Decrease cannot be negative, it has to be a bug on our end: decreasing cooldown
can only benefit us, as we could always delay casting back to the previous value').

    python3 tests/golden/test_never_worse_rows.py        (also pytest-collectable; about 1 minute: the matrix cells and the owner table run in worker processes)

The cause (KNOWN_GAPS "Stat rows that can only help"): the probe of such a row played the baseline PLAN at the changed stat, and a plan's floors do not hold every cast - a cast that is ready
earlier moves earlier and what was cast around it follows (owner profile, Breakthrough 40-2: Skill Cooldown Decrease -1.49 %).  The row is now the better, by the weighted objective, of that probe
and of the BASELINE SCHEDULE REPLAYED (``placement.replay_pinned``: every cast and basic attack pinned at its baseline start; ``_Base.never_worse_block``).

* the pinned replay IS the baseline at unchanged inputs, bit for bit, in every class and content of the matrix (the property the lower bound stands on);
* the matrix - fp_mage, hero, bishop, bowmaster, night_lord x Breakthrough 32-2 / 40-2, World Boss, Chapter Boss, Weapon Dungeon, Total MP entered, Blaze Wizard Lv10 - never reads below 100 for Skill
  Cooldown Decrease, Buff Duration, Max MP (flat and %) and Skill Level, and each never-worse row (Skill Cooldown Decrease excepted: since 2026-12-24 its row is the chains a shorter cooldown allows,
  ``_Base.cooldown_block``, ``test_cooldown_chains.py``; ``never_worse_block`` still serves it for a total at or below the baseline's and for content without a cast timeline) equals the best of its
  candidates computed by hand;
* Companion Summoning Time: the same candidates, but the companion model's own window arithmetic (the mean status multiplier over the window dilutes between two whole casts) makes the raw value
  zig-zag by tenths of a percent, which no schedule of the player can undo: the cells it shows in are listed in ``COMPANION_WINDOW_DIPS``;
* the selection itself (stubbed candidates): the better WEIGHTED ratio wins whatever the dollar totals say, ties keep the probe, a total below the baseline's keeps the probe;
(the owner profile's own table: ``test_never_worse_owner.py``.)
"""
import importlib
import os
import sys
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import sensitivity as S  # noqa: E402
from engine.common import placement as P  # noqa: E402
from engine.common.timeline import PIN_REASON, PIN_TAG  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

CLASSES = ("fp_mage", "hero", "bishop", "bowmaster", "night_lord")
CONTENTS = (("Breakthrough", "32-2"), ("Breakthrough", "40-2"), ("World Boss", None), ("Chapter Boss", None), ("Weapon Dungeon", None))
CDR, BDI, SUMMON, MP_PCT, MP_FLAT, LEVEL = "skill_cooldown_decrease", "buff_duration_increase_pct", "companion_summon_time_increase_pct", "mp_pct_equips", "mp_flat", "skill_lvl_all"
TOL = 1e-9
# Companion Summoning Time cells whose raw row is below 100 in both candidates: the companion model scores its damage with the MEAN status multiplier over its window, which falls between two whole
# casts (bishop: Blaze Wizard Lv10's window at +1 %).  Nothing the player does moves it; the cubes read the running maximum of the curve instead (engine/smoothing.py RECORDS).
COMPANION_WINDOW_DIPS = {("bishop", "Breakthrough", "40-2"), ("bishop", "World Boss", None),
                         ("fp_mage", "World Boss", None)}          # (2026-12-24, constant potion rule: -0.0146 % in both candidates - the plan the new rule finds puts the companion's window between two casts)


def _inputs(cid, content, stage):
    m = importlib.import_module(f"engine.classes.{cid}")
    return m, make_inputs(m, content, "late", True, level=200, timeline_mode="Timeline", total_mp=20000, **({"chapter_stage": stage} if stage else {}))


def _entries(base):
    return {k: (lab, kind) for k, lab, kind in S.stat_entries(base.spec, True)}


def _by_hand(base, key):
    """The best weighted ratio of the candidates of a never-worse row, computed here from the building blocks (probe, replay, the probe with loosened pins, baseline)."""
    lab, kind = _entries(base)[key]
    cur = S._num(base.inputs.get(key))
    new = S._new_value(kind, cur)
    sens = S._stat_sens(base, key, cur, new)
    kw = dict(rebuild=key in base.spec.status_rebuild_keys, full_search=key in base.spec.companion_full_search_keys)
    found = [base.block_rel({key: new}, sens, **kw),
             base.replay_block({key: new}, sens, pin_companion=key not in S.OWN_COMPANION_KEYS, extras=key in S.SCHEDULE_BLIND_KEYS)]
    loose = base.slack_block({key: new}, sens, None)          # the third candidate (2026-12-24, KNOWN_GAPS "MP-aware rotation"): the same probe with the carried plan's pins loosened
    if loose is not None:
        found.append(loose)
    if key in S.SCHEDULE_BLIND_KEYS:
        found.append((base.total, base.boss_only, base.normal_only))
    return 100 * max(base.weighted_ratio(t[1], t[2]) for t in found)


def cell(args):
    """One matrix cell (a worker process): the identity of the replay, the five rows and the by-hand values of the never-worse ones."""
    cid, content, stage = args
    m, d = _inputs(cid, content, stage)
    base = S._Base(d, class_module=m)
    out = dict(cell=(cid, content, stage), identity={})
    for extras in (False, True):
        t, b, n = base.replay_block({}, None, extras=extras)
        out["identity"][extras] = (t == base.total, b == base.boss_only, n == base.normal_only)
    entries = _entries(base)
    out["rows"] = {key: S.stat_row(base, key, *entries[key])["pct_gain"] for key in (CDR, BDI, SUMMON, MP_PCT, MP_FLAT, LEVEL)}
    out["by_hand"] = {key: _by_hand(base, key) for key in S.NEVER_WORSE_KEYS if key != CDR}          # (the Skill Cooldown Decrease row is the chains of ``cooldown_block``: tests/golden/test_cooldown_chains.py)
    return out


_MATRIX = None


def matrix():
    global _MATRIX
    if _MATRIX is None:
        cells = [(c, ct, st) for c in CLASSES for ct, st in CONTENTS]
        cells.sort(key=lambda x: x[0] != "fp_mage")                               # (the slow class first)
        with ProcessPoolExecutor(max_workers=min(10, os.cpu_count() or 2)) as pool:
            _MATRIX = {r["cell"]: r for r in pool.map(cell, cells)}
    return _MATRIX


class Replay(unittest.TestCase):
    def test_the_pinned_replay_is_the_baseline_at_unchanged_inputs(self):
        """Bit for bit: total, boss-only and normal-only DPS, both forms of the replay (no extra cast / extra casts allowed), in every cell."""
        for key, r in matrix().items():
            for extras, same in r["identity"].items():
                self.assertEqual(same, (True, True, True), (key, extras))

    def test_the_replay_pins_every_cast_and_the_basic_attacks_too(self):
        m, d = _inputs("bowmaster", "Breakthrough", "32-2")
        base = S._Base(d, class_module=m)
        t, end = base.model.content.timeline, base.model.event_info["end_ms"]
        group = {a["id"]: a.get("group", a["id"]) for a in t.actions}
        tags = P.plan_tags(base.model)
        for extras in (True, False):
            entries = P.replay_pinned(base.model, extras)
            pins = [e for e in entries if len(e) == 5 and e[3] == PIN_REASON and e[4] == PIN_TAG]
            self.assertTrue(all(e in entries for e in tags))
            want = sorted((c.skill, int(c.start)) for c in t.casts if c.start < end and c.start > 0)
            real = sorted((e[0], e[2]) for e in pins if e[2] < P.NEVER_MS)
            self.assertEqual(real, want)
            basics = {c.skill for c in t.casts if c.basic}
            ceilings = [e for e in pins if e[2] >= P.NEVER_MS]
            self.assertEqual(bool(ceilings), not extras)                     # one 'never' pin after the last cast of every NON-basic cooldown group, only in the exact form
            self.assertTrue(all(group[e[0]] not in {group[b] for b in basics} for e in ceilings))
        self.assertTrue(P.replay_pinned(base.model, False) != P.replay_pinned(base.model, True))


class Rows(unittest.TestCase):
    def test_the_never_worse_rows_never_read_below_100_in_the_matrix(self):
        for key, r in matrix().items():
            for stat in (CDR, BDI, MP_PCT, MP_FLAT, LEVEL):
                self.assertGreaterEqual(r["rows"][stat], 100 - TOL, (key, stat, r["rows"][stat]))
            if key not in COMPANION_WINDOW_DIPS:
                self.assertGreaterEqual(r["rows"][SUMMON], 100 - TOL, (key, SUMMON, r["rows"][SUMMON]))

    def test_the_documented_companion_window_dips_are_the_only_ones(self):
        """A stale entry fails: the cell must still show the dip (otherwise drop it from ``COMPANION_WINDOW_DIPS``)."""
        for key in COMPANION_WINDOW_DIPS:
            self.assertLess(matrix()[key]["rows"][SUMMON], 100 - TOL, key)

    def test_a_never_worse_row_is_the_best_of_its_candidates(self):
        for key, r in matrix().items():
            for stat in S.NEVER_WORSE_KEYS:
                if stat != CDR:                      # (Skill Cooldown Decrease: the chains the shorter cooldown allows, ``_Base.cooldown_block``; its parts are checked in test_cooldown_chains.py)
                    self.assertAlmostEqual(r["rows"][stat], r["by_hand"][stat], delta=1e-9, msg=(key, stat))

    def _stub(self, w_cell=("bowmaster", "Breakthrough", "32-2")):
        m, d = _inputs(*w_cell)
        base = S._Base(d, class_module=m)
        self.assertTrue(0 < base.w < 1)
        return base

    def test_the_weighted_ratio_decides_not_the_dollar_total(self):
        """Stubbed candidates: the probe has the larger Total (dollars) and the smaller time-weighted growth - the replay wins; a tie keeps the probe; the baseline is the floor of a CDR row."""
        base = self._stub()
        b0, n0 = base.boss_only, base.normal_only
        probe = (1e30, b0 * 1.00, n0 * 1.10)                    # weighted growth 1 + 0.10 w, a huge dollar total
        replay = (1.0, b0 * 1.20, n0 * 1.00)                    # weighted growth 1 + 0.20 (1 - w), a tiny dollar total
        base.block_rel = lambda *a, **k: probe
        base.replay_block = lambda *a, **k: replay
        key = BDI
        cur = S._num(base.inputs.get(key))
        for w in (0.2, 0.5, 0.9):
            base.w = w
            want = replay if (1 - w) * 0.20 > w * 0.10 else probe
            detail = {}
            self.assertEqual(base.never_worse_block(key, {key: cur + 1}, {}, detail=detail), want)
            self.assertEqual(detail["won"], "replay" if want is replay else "probe")
        base.w = 0.5
        base.block_rel = lambda *a, **k: probe
        base.replay_block = lambda *a, **k: (3.0, b0 * 1.00, n0 * 1.10)                  # the same weighted growth as the probe: the probe stays
        self.assertEqual(base.never_worse_block(key, {key: cur + 1}, {}), probe)
        # a cooldown row: both candidates below the baseline - the baseline (one's own run, nothing changed) is the best
        low = (1.0, b0 * 0.97, n0 * 0.99)
        base.block_rel = lambda *a, **k: low
        base.replay_block = lambda *a, **k: (2.0, b0 * 0.98, n0 * 1.0)
        detail = {}
        got = base.never_worse_block(CDR, {CDR: S._num(base.inputs.get(CDR)) + 1}, {}, detail=detail)
        self.assertEqual((got, detail["won"]), ((base.total, base.boss_only, base.normal_only), "baseline"))
        self.assertEqual(base.weighted_ratio(got[1], got[2]), 1.0)
        # ... and when the replay beats the baseline the row is the replay's own value, not 100
        base.replay_block = lambda *a, **k: (2.0, b0 * 1.004, n0 * 1.002)
        self.assertEqual(base.never_worse_block(CDR, {CDR: S._num(base.inputs.get(CDR)) + 1}, {}), (2.0, b0 * 1.004, n0 * 1.002))
        # a total BELOW the baseline's own: the player has less, the probe stays whatever the replay says
        base.replay_block = lambda *a, **k: self.fail("a lower total must not be replayed")
        self.assertEqual(base.never_worse_block(CDR, {CDR: S._num(base.inputs.get(CDR)) - 0.5}, {}), low)

    def test_a_chapter_hunt_style_fight_without_a_timeline_keeps_the_probe(self):
        m, d = _inputs("hero", "Chapter Hunt", None)
        base = S._Base(dict(d, timeline_mode="Average"), class_module=m)
        self.assertFalse(getattr(base.model.content, "timeline", None))
        calls = []
        base.replay_block = lambda *a, **k: calls.append(1)
        key = CDR
        sens = S._stat_sens(base, key, 0, 1)
        self.assertEqual(base.never_worse_block(key, {key: 1}, sens), base.block_rel({key: 1}, sens))
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
