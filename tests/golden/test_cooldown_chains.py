#!/usr/bin/env python3
"""ENGINE-ONLY: the Skill Cooldown Decrease row read off the plan (owner, 2026-12-24: 'we just need a smarter model for cooldowns'; KNOWN_GAPS "Cooldown Decrease read off the plan").

    python3 tests/golden/test_cooldown_chains.py        (also pytest-collectable; about a minute: the matrix cells and the owner profiles run in worker processes)

* the dynamic programme (``cooldown_chains.anchored_chain``, pure data): the plan's own chain is always available (a shorter cooldown never lowers the optimum, any skip / extra layout), ONE MORE cast
  appears only where the fight frame allows it (and where it is worth it), FEWER casts in better windows (a World Boss with three casts allowed and two knockdown windows), a skill that cannot use the
  shorter cooldown is not changed;
* a linked pair (FP Mage: the Mist Eruption belongs to the Poison Mist / Flame Haze casts that make it): the eruption's timed hits are part of that skill's value curve, a cast is valued with them;
* a buff: a shorter cooldown can recast a buff earlier / once more (Infinity on the owner profile) and the model plays it: the verified gain is positive;
* the row (matrix of 5 classes x Breakthrough 32-2 / World Boss / Weapon Dungeon, Skill Cooldown Decrease +1 / +2 / +4 / +8): >= 100 by construction, = 1 + closed form + the verified chain changes, no
  more than ``1 + MAX_VERIFY (+ 1)`` model builds beyond the closed-form replay, every proposed chain respects the new cooldown and the fight frame, the milestone table never steps down;
* the owner's profile (profile (4), Breakthrough 40-2 and its World Boss): every Skill Cooldown Decrease value >= 100, the table monotone, the +1 s row not below the closed form.
"""
import functools
import importlib
import json
import os
import random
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
from engine.common import cooldown_chains as CC  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

CDR = "skill_cooldown_decrease"
CLASSES = ("fp_mage", "hero", "bishop", "bowmaster", "night_lord")
CONTENTS = (("Breakthrough", "32-2"), ("World Boss", None), ("Weapon Dungeon", None))
DELTAS = (1, 2, 4, 8)
TOL = 1e-9
BREAKTHROUGH = HERE / "fp_mage_owner_breakthrough_40_2_inputs.json"
WORLD_BOSS = HERE / "fp_mage_owner_world_boss_inputs.json"


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the dynamic programme on data
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
def chain_ok(cells, spacing):
    return all(b - a >= spacing for a, b in zip(cells, cells[1:]))


class Programme(unittest.TestCase):
    def test_a_shorter_cooldown_never_lowers_the_optimum(self):
        """The plan's chain is feasible at every shorter cooldown: the best chain of any option layout is monotone in the spacing (random curves, slots, extras, skip / no skip)."""
        rng = random.Random(7)
        for case in range(60):
            G = rng.randint(60, 140)
            V = [rng.choice((0.0, 0.0, rng.random(), 3 * rng.random())) for _ in range(G)]
            free = [rng.random() < 0.9 for _ in range(G)]
            sp = rng.randint(15, 40)
            cells, at = [], rng.randint(0, 10)
            while at < G and len(cells) < 4:
                cells.append(at)
                at += sp + rng.randint(0, 12)
            for g in cells:
                free[g] = True
                V[g] = max(V[g], 0.01)
            skip = rng.random() < 0.5
            extras = rng.randint(0, 2)
            old = None
            for spacing in (sp, sp - 3, sp - 8, sp - 13):
                reach = max(0, sp - spacing)
                slots = [(cells[0], cells[0])] + [(max(0, b - k * reach - 1), b) for k, b in enumerate(cells[1:], 1)]
                value, chain = CC.anchored_chain(V, free, spacing, slots, extras, None, skip)
                self.assertTrue(chain_ok(chain, spacing), (case, spacing, chain))
                self.assertTrue(all(free[g] for g in chain))
                if skip:
                    self.assertAlmostEqual(value, sum(V[g] for g in chain), places=9)
                if old is not None and skip:
                    self.assertGreaterEqual(value, old - 1e-9, (case, spacing))
                if skip:
                    old = value

    def test_one_more_cast_only_where_the_fight_frame_allows_it(self):
        G = 45                                           # a 4.5 s frame on a 100 ms grid, the plan's only cast at cell 10, cooldown 40 cells
        V = [1.0] * G
        free = [True] * G
        slots = [(10, 10)]
        old = CC.anchored_chain(V, free, 40, slots, 1, None, False)
        self.assertEqual(old[1], [10])                   # 10 + 40 = 50 does not fit in the frame, nothing before the cast fits either
        new = CC.anchored_chain(V, free, 30, slots, 1, None, False)
        self.assertEqual(len(new[1]), 2)                 # 10 + 30 = 40 does
        self.assertGreaterEqual(new[1][1] - new[1][0], 30)
        self.assertGreater(new[0], old[0])
        # ... and only if it is worth it: a cast there that is worth nothing (or less than the basic attacks it replaces) is not made
        V2 = list(V)
        for g in range(35, G):
            V2[g] = -0.5
        self.assertEqual(CC.anchored_chain(V2, free, 30, slots, 1, None, False)[1], [10])

    def test_fewer_casts_in_better_windows(self):
        """World Boss shape: three casts fit the frame (cooldown 30 cells) but only two moments are worth a cast (two knockdown windows; a cast anywhere else is worth less than the basic attacks it
        replaces).  At the old cooldown no window is reachable; at 20 cells the plan's second and third cast move into the windows and nothing is cast for the first slot: two casts, not three."""
        G = 80
        V = [-0.3] * G
        for g in range(20, 26):
            V[g] = 10.0                                  # first knockdown window
        for g in range(50, 56):
            V[g] = 10.0                                  # second one
        free = [True] * G
        cells = [0, 30, 60]                              # the plan: three casts on cooldown 30
        old = CC.anchored_chain(V, free, 30, [(0, 0), (29, 30), (59, 60)], 0, None, True)
        new = CC.anchored_chain(V, free, 20, [(0, 0), (19, 30), (39, 60)], 0, None, True)
        self.assertEqual(old, (0.0, []))                 # nothing the old cooldown can reach is worth a cast
        self.assertEqual(new[1], [20, 50])               # the first cast of each window ...
        self.assertAlmostEqual(new[0], 20.0, places=6)
        self.assertLess(len(new[1]), len(cells))

    def test_a_skill_that_cannot_use_the_shorter_cooldown_is_unchanged(self):
        G = 100
        V = [1.0] * G
        free = [True] * G
        cells = [0, 50]
        slots = [(0, 0), (49, 50)]
        a = CC.anchored_chain(V, free, 50, slots, 0, None, True)
        b = CC.anchored_chain(V, free, 49, [(0, 0), (48, 50)], 0, None, True)
        self.assertEqual(a[1], cells)
        self.assertEqual(a[0], b[0])                     # a flat curve: the earlier moment is worth the same, the earliest of equal values wins - no gain to count

    def test_the_extras_never_replace_the_plans_casts(self):
        """With every baseline slot mandatory, an extra cast cannot stand in for a baseline cast that was moved far away (the retiming of the plan stays local)."""
        G = 120
        V = [1.0] * G
        V[100] = 50.0
        free = [True] * G
        cells = [0, 40]
        chain = CC.anchored_chain(V, free, 35, [(0, 0), (30, 40)], 1, None, False)[1]
        self.assertEqual(sum(1 for g in chain if g <= 40), 2)       # both baseline casts stay in their ranges
        self.assertIn(100, chain)                                   # the extra goes where it is worth most


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the model: matrix cells and the owner profiles, in worker processes
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _rows(base, deltas):
    module = base.module
    orig = module.model
    box = {"n": 0}

    @functools.wraps(orig)
    def counting(*a, **k):
        box["n"] += 1
        return orig(*a, **k)
    module.model = counting
    try:
        cur = S._num(base.inputs.get(CDR))
        base.chains()                                              # (the probe build of the plan: once per character)
        out = {}
        for d in deltas:
            before = box["n"]
            detail = {}
            total, boss, normal = base.cooldown_block(CDR, cur + d, {}, detail=detail)
            accepted, seen = 0.0, set()
            for p in detail["parts"]:
                if p["verified"] > 0 and p["skill"] is not None and p["skill"] not in seen:
                    seen.add(p["skill"])
                    accepted += p["verified"]
            cb, cn = detail["closed_form"]
            out[d] = dict(pct=100 * base.weighted_ratio(boss, normal), closed=(1 - base.w) * cb + base.w * cn, accepted=accepted, builds=box["n"] - before, parts=len(detail["parts"]))
        return out
    finally:
        module.model = orig


def _structure(base, deltas):
    """Every proposed chain at each delta respects the new cooldown, the cast count and the fight frame (nothing is built)."""
    ch = base.chains()
    bad = []
    cur = S._num(base.inputs.get(CDR))
    for d in deltas:
        for p in ch.proposals(cur + d):
            old, new = p["cooldown"]
            starts = p["new"]
            step = CC.PL.NODE_MS if p.get("buff") else CC.GRID
            spacing = max(new, 0) if not p.get("buff") else new
            if any(b - a < spacing - 2 * step for a, b in zip(starts, starts[1:])):
                bad.append(("spacing", d, p["skill"], p["kind"], starts, new))
            if len(starts) > len(p["old"]) + CC.EXTRAS or (p["kind"] == "extra" and len(starts) < len(p["old"])):
                bad.append(("count", d, p["skill"], p["kind"], len(starts), len(p["old"])))
            if any(x >= ch.end for x in starts):
                bad.append(("frame", d, p["skill"], p["kind"], starts, ch.end))
            if starts == p["old"]:
                bad.append(("unchanged", d, p["skill"], p["kind"]))
    return bad


def cell(args):
    """One matrix cell (a worker process): the row at each delta, the table, the structure of every proposal."""
    cid, content, stage = args
    m = importlib.import_module(f"engine.classes.{cid}")
    d = make_inputs(m, content, "late", True, level=200, timeline_mode="Timeline", total_mp=20000, **({"chapter_stage": stage} if stage else {}))
    base = S._Base(d, class_module=m)
    out = dict(cell=(cid, content, stage), rows=_rows(base, DELTAS), structure=_structure(base, DELTAS))
    table = S.cdr_table(base)
    out["table"] = [r["pct_gain_weighted"] for r in table["rows"]]
    out["current"] = table["current_cdr"]
    return out


def owner(args):
    path, deltas = args
    m = importlib.import_module("engine.classes.fp_mage")
    base = S._Base(json.loads(Path(path).read_text()), class_module=m)
    out = dict(path=path, rows=_rows(base, deltas), structure=_structure(base, deltas))
    table = S.cdr_table(base)
    out["table"] = [r["pct_gain_weighted"] for r in table["rows"]]
    detail = {}
    cur = S._num(base.inputs.get(CDR))
    base.cooldown_block(CDR, cur + 4, {}, detail=detail)
    out["parts4"] = [(p["skill"], p["kind"], p["verified"], bool(p.get("buff"))) for p in detail["parts"]]
    row = S.stat_row(base, CDR, *{k: (lab, kind) for k, lab, kind in S.stat_entries(base.spec, True)}[CDR])
    out["stat_row"] = row["pct_gain"]
    return out


_MATRIX = None
_OWNER = None


def matrix():
    global _MATRIX
    if _MATRIX is None:
        cells = [(c, ct, st) for c in CLASSES for ct, st in CONTENTS]
        cells.sort(key=lambda x: x[0] != "fp_mage")
        with ProcessPoolExecutor(max_workers=min(10, os.cpu_count() or 2)) as pool:
            _MATRIX = {r["cell"]: r for r in pool.map(cell, cells)}
    return _MATRIX


def owners():
    global _OWNER
    if _OWNER is None:
        with ProcessPoolExecutor(max_workers=2) as pool:
            _OWNER = dict(zip(("bt", "wb"), pool.map(owner, [(str(BREAKTHROUGH), (1, 2, 4, 8)), (str(WORLD_BOSS), (1, 2, 4, 8))])))
    return _OWNER


class Matrix(unittest.TestCase):
    def test_every_value_is_at_least_100_and_is_its_parts(self):
        for key, r in matrix().items():
            for d, row in r["rows"].items():
                self.assertGreaterEqual(row["pct"], 100 - TOL, (key, d))
                # the row IS 1 + the closed-form part (a negative one left out) + the verified chain changes that pay
                want = 100 * (1 + max(0.0, row["closed"]) + row["accepted"])
                self.assertAlmostEqual(row["pct"], want, delta=1e-6, msg=(key, d, row))

    def test_builds_are_few(self):
        """The closed-form replay, at most ``MAX_VERIFY`` verified chain changes (+ the joint one when switched on): never the 4-8 builds of a probe with a potion search per value."""
        bound = 1 + S.MAX_VERIFY + (1 if S.JOINT else 0)
        for key, r in matrix().items():
            for d, row in r["rows"].items():
                self.assertLessEqual(row["builds"], bound, (key, d, row))

    def test_the_proposals_respect_the_cooldown_the_cast_count_and_the_fight_frame(self):
        for key, r in matrix().items():
            self.assertEqual(r["structure"], [], key)

    def test_the_milestone_table_never_steps_down(self):
        for key, r in matrix().items():
            above = [v for cdr, v in zip(S.CDR_SWEEP_VALUES, r["table"]) if cdr > r["current"]]
            self.assertTrue(all(b >= a - 1e-9 for a, b in zip(above, above[1:])), (key, r["table"]))
            self.assertTrue(all(v >= -1e-9 for v in above), (key, above))

    def test_the_value_does_not_fall_between_the_rows_it_shares_a_plan_with(self):
        """A bigger delta can verify a different set of chain changes, so the rows are not guaranteed to be ordered - but the closed-form part grows with the cooldown decrease."""
        for key, r in matrix().items():
            pcts = [r["rows"][d]["pct"] for d in DELTAS]
            self.assertGreaterEqual(pcts[-1], pcts[0] - 1e-9, (key, pcts))


class Owner(unittest.TestCase):
    def test_the_owner_profile_reads_at_least_100_everywhere(self):
        for name, r in owners().items():
            for d, row in r["rows"].items():
                self.assertGreaterEqual(row["pct"], 100 - TOL, (name, d))
            self.assertEqual(r["structure"], [], name)
            above = [v for v in r["table"]]
            self.assertTrue(all(b >= a - 1e-9 for a, b in zip(above, above[1:])), (name, above))
            self.assertGreaterEqual(r["stat_row"], 100 - TOL, name)

    def test_the_owner_profiles_stat_row_is_the_closed_form_where_no_chain_pays(self):
        bt = owners()["bt"]
        self.assertAlmostEqual(bt["stat_row"], bt["rows"][1]["pct"], delta=1e-9)
        self.assertGreaterEqual(bt["rows"][1]["pct"], 100 + 100 * bt["rows"][1]["closed"] - 1e-9)

    def test_a_buff_recast_is_priced_and_verified(self):
        """Breakthrough 40-2, +4 s: Infinity (a Final Damage buff, 30 s cooldown, 15 s window) can be recast earlier / once more; the model plays it and it pays."""
        parts = owners()["bt"]["parts4"]
        buffs = [p for p in parts if p[3]]
        self.assertTrue(buffs, parts)
        self.assertTrue(any(v > 0 for _, _, v, _ in buffs), buffs)


class Linked(unittest.TestCase):
    def test_a_poison_mist_cast_is_valued_with_the_mist_eruption_it_makes(self):
        m = importlib.import_module("engine.classes.fp_mage")
        base = S._Base(json.loads(WORLD_BOSS.read_text()), class_module=m)
        ch = base.chains()
        self.assertIsNotNone(ch)
        self.assertEqual(ch.linked, ["MIST_ERUPTION"])
        owned = [(sid, [k for k, _ in ch.template(sid)]) for sid in (53020, 54040)]
        self.assertTrue(any("MIST_ERUPTION" in rows for _, rows in owned), owned)
        sid = next(s for s, rows in owned if "MIST_ERUPTION" in rows)
        # the eruption's part of the cast's value: the same template without the linked rows is worth less (the eruption lands in a window worth something)
        full = ch.template(sid)
        mine = [x for x in full if x[0] != "MIST_ERUPTION"]
        c = ch.search.curves
        g = (ch.search.casts_of[sid][0].start) // CC.GRID
        value = lambda tpl: sum(c.at(k, g * CC.GRID + off) for k, off in tpl if g * CC.GRID + off < ch.end)
        self.assertGreater(value(full), value(mine))


if __name__ == "__main__":
    unittest.main()
