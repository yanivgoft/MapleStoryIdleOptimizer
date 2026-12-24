#!/usr/bin/env python3
"""ENGINE-ONLY: the owner's own Stat values table has no negative row (owner, 2026-12-24: Skill Cooldown Decrease read -1.49 % in Chapter Breakthrough 40-2; 'decreasing cooldown can only benefit us').

    python3 tests/golden/test_never_worse_owner.py        (also pytest-collectable; about a minute: the rows run in seven worker processes)

* profile (4), Breakthrough 40-2 (level 122, Blaze Wizard Lv4, Total MP 19,349): EVERY Stat values row is >= 100 (Skill Cooldown Decrease -1.4899 % -> +0.1208 %);
* the same profile's World Boss (``fp_mage_owner_world_boss_inputs.json``, Wind Archer Lv5, Total MP 18,602): the rows that move the rotation are >= 100 (Skill Cooldown Decrease -0.2206 % -> 0);
  Companion Summoning Time is the companion model's own window arithmetic (``test_never_worse_rows.COMPANION_WINDOW_DIPS``: -0.0545 % there) and is not asserted.
The matrix over classes and contents, the identity of the replay and the selection rule: ``test_never_worse_rows.py``.
"""
import importlib
import json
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

BREAKTHROUGH = HERE / "fp_mage_owner_breakthrough_40_2_inputs.json"
WORLD_BOSS = HERE / "fp_mage_owner_world_boss_inputs.json"
TOL = 1e-9
WORKERS = 5                    # worker processes of the Breakthrough table (each builds the character once: the placement search is most of a worker's time)
ROTATION_ROWS = ("skill_cooldown_decrease", "buff_duration_increase_pct", "mp_flat", "mp_pct_equips", "skill_lvl_1st", "skill_lvl_2nd", "skill_lvl_3rd", "skill_lvl_4th", "skill_lvl_all")


def rows_of(args):
    """A worker process: the Stat values rows ``keys`` of the profile file ``path`` -> {key: pct_gain}."""
    path, keys = args
    base = S._Base(json.loads(Path(path).read_text()), class_module=importlib.import_module("engine.classes.fp_mage"))
    entries = {k: (lab, kind) for k, lab, kind in S.stat_entries(base.spec, True)}
    return {key: S.stat_row(base, key, *entries[key])["pct_gain"] for key in keys}


def table_keys():
    return [k for k, _lab, _kind in S.stat_entries(S.sens_specs.get("fp_mage"), True)]


def chunks(keys, n):
    """``keys`` split into ``n`` lists of about the same estimated work (the stream's own cost estimate, heaviest row first onto the lightest list)."""
    out = [[] for _ in range(n)]
    load = [0.0] * n
    for key in sorted(keys, key=lambda k: -S._stat_cost(k, True)):
        i = load.index(min(load))
        out[i].append(key)
        load[i] += S._stat_cost(key, True)
    return out


class OwnerTables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        keys = table_keys()
        parts = chunks(keys, WORKERS)
        wb_parts = chunks([k for k in keys if k in ROTATION_ROWS], 2)
        jobs = [(str(WORLD_BOSS), part) for part in wb_parts] + [(str(BREAKTHROUGH), part) for part in parts]
        with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
            done = list(pool.map(rows_of, jobs))
        cls.wb = {k: v for rows in done[:2] for k, v in rows.items()}
        cls.bt = {k: v for rows in done[2:] for k, v in rows.items()}
        cls.keys = keys

    def test_breakthrough_40_2_has_no_row_below_100(self):
        self.assertEqual(sorted(self.bt), sorted(self.keys))
        for key, pct in self.bt.items():
            self.assertGreaterEqual(pct, 100 - TOL, (key, pct))

    def test_world_boss_rotation_rows_are_at_least_100(self):
        self.assertEqual(sorted(self.wb), sorted(k for k in self.keys if k in ROTATION_ROWS))
        for key, pct in self.wb.items():
            self.assertGreaterEqual(pct, 100 - TOL, (key, pct))


if __name__ == "__main__":
    unittest.main()
