"""Independent checks against the decoded Shadow Partner operations."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import factor_mode
FACTOR_MODE = factor_mode.pin("extended")
from engine.classes import night_lord, shadower
from engine.common.shadow_partner import project_partner, KEY


def build(job, level, content="World Boss", **overrides):
    args = dict(job.defaults(content), level=level, attack_speed=98.6, timeline_mode="Timeline",
                timeline_hold=(), _no_sweet_spot=True)
    args.update(overrides)
    return job._Model(args)


class PartnerTests(unittest.TestCase):
    def test_target_count_delay_phase_and_cutoff(self):
        rules = SimpleNamespace(PARTNER_SOURCES=("basic",), SHADOW_PARTNER=night_lord._Model.DATA.SHADOW_PARTNER)
        model = SimpleNamespace(DATA=rules, partner_rates=(1., 1.), row_targets={"basic": 6},
                                fight=SimpleNamespace(cap_targets=lambda n: min(3, n)))
        # Two attacks on three enemies, regardless of line count or damage
        # weight. A cast just before boss spawn cannot transfer its proc.
        samples = {"basic": ([(500, 7), (500, 9), (600, 1), (1100, 4), (1500, 1)], None)}
        triggers = []
        _, (boss, pack) = project_partner(model, samples, {}, None, 1100, 2000, triggers, lambda at: 1.)
        self.assertEqual(pack, [(1000, .75)] * 2)
        self.assertEqual(boss, [(1600, .25)])
        self.assertEqual(len(triggers), 2)

    def test_unlock_and_no_global_damage_multiplier(self):
        for job in (night_lord, shadower):
            self.assertEqual(build(job, 59).event_rows[KEY], (0., 0.))
            for level in (60, 67, 68, 99, 100, 122):
                m = build(job, level)
                self.assertEqual(m.shadow_partner_mult, 1.)
                self.assertGreater(m.event_rows[KEY][0], 0.)
                self.assertIn(KEY, m.event_info["expected_procs"])
                self.assertNotIn(KEY, m.event_info["expected_rows"])

    def test_maple_hero_only_changes_the_partner_row_when_its_modifier_changes(self):
        args = dict(companion_choice="Blaze Wizard", companion_level=8)
        full = build(night_lord, 122, **args)
        with patch.dict(full.DATA.MAPLE_TARGETS, {KEY: 0}):
            plain = build(night_lord, 122, **args)
        self.assertAlmostEqual(full.event_rows[KEY][0] / plain.event_rows[KEY][0], 3.15)
        for k in full.event_rows.keys() - {KEY}:
            self.assertEqual(full.event_rows[k], plain.event_rows[k])
        # Support uplift depends on player damage. Compare the companion's own hits.
        self.assertEqual(full.companion_result["own_boss_dps"], plain.companion_result["own_boss_dps"])
        self.assertGreater(full.companion_dps, 0.)

    def test_replay_rolls_independently_and_does_not_retarget(self):
        from engine.common.rush_replay import Attack, simulate
        tracks = {500: [(0, 0), (10, 1), (20, 2)], 1000: [(10, 1), (20, 2), (30, 3)]}
        hits = [Attack(500, "source", 1, 3, None)]
        rolls = [(500, "source", .25, None, Attack(1000, KEY, 40, 1, None))]
        result = simulate([1, 11, 11, 1], tracks, -1, hits, "source", triggers=rolls)
        self.assertEqual(result["deaths_ms"], [500, 1000, 1000, None])

    def test_shadower_maple_and_pocket(self):
        for content in ("Breakthrough", "Equipment Dungeon", "Enhancement Dungeon"):
            m = build(shadower, 122, content)
            self.assertGreater(m.event_info["expected_procs"][KEY]["boss"], 0.)
            unit = m.hit_damage(2 * m.coeff_pct(840, 21, True, 3), False, 50 / 15)
            self.assertAlmostEqual(m.ledger.pair(KEY)[0] / (unit * m.partner_rates[0]),
                                   m.boss_mult(0) * m.timing_factors(KEY)[0])

    def test_partner_coeff_and_mastery(self):
        for level in (67, 68, 99, 100, 122):
            m = build(night_lord, level)
            base = m.coeff_pct(840, 21, True, 3)
            multiplier = m.maple_mult(KEY) if level >= 100 else 1.
            unit = m.hit_damage(base, False, multiplier, 100 if level >= 68 else 0, 0)
            self.assertAlmostEqual(m.ledger.pair(KEY)[0] / (unit * m.partner_rates[0]),
                                   m.boss_mult(0) * m.timing_factors(KEY)[0])


if __name__ == "__main__":
    unittest.main()
