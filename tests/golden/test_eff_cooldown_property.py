#!/usr/bin/env python3
"""Property tests of the Skill Cooldown Decrease rule (``engine/common/fight.py::eff_cooldown`` and ``Fight.eff_cooldown``), over a dense grid instead of hand-picked cases.

The rule (owner-confirmed): the percentage cut (Soul Contract, Chapter Hunt only) comes first, then the flat seconds - full seconds above 7 s, half a second per second between
7 s and 4 s, never below 4 s; a cooldown of 4 s or less is not touched by the flat part; ``exempt`` rows (a trigger-rate surrogate such as 1/APS) keep their value and skip the
percentage cut too; PvP fights have one cooldown length (the fight length).  Every result is on the millisecond grid.

    PYTHONHASHSEED=0 python3 tests/golden/test_eff_cooldown_property.py        (also pytest-collectable)
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")

from engine.common.fight import Fight, eff_cooldown  # noqa: E402

COOLDOWNS = [round(x / 10, 1) for x in range(1, 1200, 7)] + [3.99, 4, 4.01, 6.99, 7, 7.01, 10, 24.5, 30, 60, 120, 600]
CDRS = [0, 0.001, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 7, 9.5, 12.25, 20, 60, 600]


def cd(c, cdr, **kw):
    return eff_cooldown(c, kw.pop("monster_type", "boss"), kw.pop("pvp_len", 15), cdr, **kw)


class Monotone(unittest.TestCase):
    def test_more_decrease_never_lengthens(self):
        for c in COOLDOWNS:
            values = [cd(c, d) for d in CDRS]
            self.assertEqual(values, sorted(values, reverse=True), c)

    def test_longer_base_never_shortens(self):
        for d in CDRS:
            values = [cd(c, d) for c in sorted(COOLDOWNS)]
            self.assertEqual(values, sorted(values), d)

    def test_never_above_the_base_cooldown(self):
        for c in COOLDOWNS:
            for d in CDRS:
                self.assertLessEqual(cd(c, d), max(0.1, c) + 1e-12, (c, d))


class Floors(unittest.TestCase):
    def test_four_second_floor_above_four(self):
        for c in COOLDOWNS:
            for d in CDRS:
                if c > 4 and d > 0:
                    self.assertGreaterEqual(cd(c, d), 4, (c, d))

    def test_four_seconds_or_less_is_not_touched_by_the_flat_part(self):
        for c in COOLDOWNS:
            if c <= 4:
                for d in CDRS:
                    self.assertEqual(cd(c, d), max(0.1, c), (c, d))

    def test_point_one_second_floor(self):
        for d in CDRS:
            self.assertEqual(cd(0.01, d), 0.1)
            self.assertEqual(cd(0, d), 0.1)

    def test_no_or_negative_decrease_changes_nothing(self):
        for c in COOLDOWNS:
            for d in (0, -1, -30):
                self.assertEqual(cd(c, d), max(0.1, c), (c, d))

    def test_millisecond_grid(self):
        for c in COOLDOWNS:
            for d in CDRS:
                ms = cd(c, d) * 1000
                self.assertAlmostEqual(ms, round(ms), places=6, msg=(c, d))


class Branches(unittest.TestCase):
    def test_exempt_rows_keep_their_value(self):
        for c in COOLDOWNS:
            for d in CDRS:
                self.assertEqual(cd(c, d, exempt=True), max(0.1, c), (c, d))

    def test_pvp_is_the_fight_length_whatever_the_cooldown(self):
        for c in COOLDOWNS:
            for d in (0, 3, 40):
                self.assertEqual(cd(c, d, monster_type="pvp", pvp_len=15), 15)
                self.assertEqual(cd(c, d, monster_type="pvp", pvp_len=40, exempt=True), 40)

    def test_known_values(self):
        for base, flat, expected in [(10, 2, 8), (9, 3, 6.5), (7, 1, 6.5), (5, 5, 4), (4, 3, 4), (3, 3, 3), (6, .003, 5.999), (24.5, 0, 24.5), (30, 9.5, 20.5),
                                     (8, 1, 7), (8, 2, 6.5), (8, 9, 4)]:
            self.assertEqual(cd(base, flat), expected, (base, flat))


class SoulContract(unittest.TestCase):
    """The Chapter Hunt artifact: a PERCENT cut applied to the base cooldown BEFORE the flat seconds (``Fight.cd_extra_pct``)."""

    @staticmethod
    def fight(pct, cdr=0, monster_type="normal"):
        return SimpleNamespace(cd_extra_pct=pct, cdr=cdr, monster_type=monster_type, pvp_len=15)

    def test_percent_first_then_flat(self):
        f = self.fight(40, cdr=4)
        self.assertEqual(Fight.eff_cooldown(f, 20), 8.0)             # 20 s x 0.6 = 12 s, then 4 full seconds
        self.assertEqual(Fight.eff_cooldown(f, 20), cd(20 * 0.6, 4))
        self.assertAlmostEqual(Fight.eff_cooldown(self.fight(40), 3.0), 1.8)           # the percentage also cuts a cooldown of 4 s or less (the flat part does not)
        self.assertEqual(Fight.eff_cooldown(self.fight(40), 0.1), 0.1)                 # ... down to the 0.1 s floor

    def test_exempt_rows_skip_the_percentage_too(self):
        f = self.fight(40, cdr=4)
        for c in COOLDOWNS:
            self.assertEqual(Fight.eff_cooldown(f, c, exempt=True), max(0.1, c), c)

    def test_monotone_in_the_percentage_and_never_longer(self):
        for c in COOLDOWNS:
            for cdr in (0, 3, 9):
                values = [Fight.eff_cooldown(self.fight(p, cdr), c) for p in (0, 20, 24, 28, 32, 36, 40, 44, 48)]
                self.assertEqual(values, sorted(values, reverse=True), (c, cdr))
                self.assertEqual(values[0], cd(c, cdr))

    def test_zero_percent_is_the_plain_rule(self):
        for c in COOLDOWNS:
            for cdr in CDRS:
                self.assertEqual(Fight.eff_cooldown(self.fight(0, cdr), c), cd(c, cdr))

    def test_pvp_ignores_it(self):
        self.assertEqual(Fight.eff_cooldown(self.fight(40, 3, "pvp"), 10), 15)

    def test_only_equipped_in_chapter_hunt(self):
        from engine.artifacts import sv, soul_contract_pct
        from engine.classes import hero
        for star in range(6):
            eq = {"soul_contract": star}
            self.assertEqual(soul_contract_pct(eq, "Chapter Hunt"), sv("soul_contract_cooldown_decrease_pct", star))
            for ct in ("Chapter Boss", "Breakthrough", "World Boss", "PvP", "EXP Dungeon"):
                self.assertEqual(soul_contract_pct(eq, ct), 0, ct)
        self.assertEqual(soul_contract_pct({}, "Chapter Hunt"), 0)
        for ct, want in (("Chapter Hunt", 40), ("World Boss", 0)):
            m = hero._Model(dict(hero.defaults(ct), level=200, timeline_mode="Average", artifacts=[dict(key="soul_contract", star=5)]))
            self.assertEqual(m.fight.cd_extra_pct, want, ct)
            self.assertEqual(m.fight.eff_cooldown(20), 20 * (1 - want / 100), ct)
            self.assertEqual(m.fight.eff_cooldown(20, exempt=True), 20)

    def test_chapter_hunt_dps_rises_with_the_artifact_and_other_content_does_not_change(self):
        from engine.classes import hero
        def dps(ct, art):
            p = dict(hero.defaults(ct), level=200, timeline_mode="Average", artifacts=[dict(key="soul_contract", star=5)] if art else [])
            return hero.compute(p)["total_dps"]
        self.assertGreater(dps("Chapter Hunt", True), dps("Chapter Hunt", False))
        self.assertEqual(dps("World Boss", True), dps("World Boss", False))


if __name__ == "__main__":
    unittest.main()
