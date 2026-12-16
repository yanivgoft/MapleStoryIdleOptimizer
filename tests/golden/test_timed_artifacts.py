import csv
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.timed_artifacts import Candle
from engine.classes import fp_mage


class TimedArtifactTests(unittest.TestCase):
    def test_decoded_rank_values(self):
        from engine.artifacts import sv
        with (Path(__file__).resolve().parents[2] / "data/artifact-ranks.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 356)
        self.assertEqual(len({r["item"] for r in rows}), 32)
        for r in rows:
            value = sv(r["coefficient"], int(r["star"]))
            self.assertAlmostEqual(float(r["decoded"]), value, msg=str(r))
            self.assertAlmostEqual(float(r["optimizer"]), value, msg=str(r))

    def test_timer_boundaries(self):
        from engine.common.timed_artifacts import timer_factor
        pre = SimpleNamespace(hex_v=20, hex_avg=10, charm_val=20, charm_avg=8, a0=10)
        for at, stacks, charm in [(9999, 0, 0), (10000, 0, 20), (15000, 0, 0),
                                  (19999, 0, 0), (20000, 1, 20), (40000, 2, 20),
                                  (60000, 3, 20), (85000, 3, 0)]:
            self.assertAlmostEqual(timer_factor(pre, at, 30), (100 + stacks * 20) / 110 * (140 + charm) / 148)

    def test_icy_recovery_can_fund_a_cast_during_a_wait(self):
        from engine.common.timeline import rotate
        row = dict(id=123, cost=10, cd=5000, duration=100, events=[0])
        balances = []
        casts = rotate([row], 6000, 0, capacity=500, initial=0, icy=True, balances=balances)
        self.assertEqual([c.start for c in casts], [4000])
        self.assertEqual(balances, [(0, 0), (2000, 5), (4000, 10), (4000, 0)])
        self.assertFalse(rotate([row], 6000, 0, capacity=500, initial=0))

    def test_mp_poll_and_grace_period(self):
        from engine.common.timed_artifacts import icy_windows
        balances = [(0, 1000), (300, 500), (410, 499), (790, 750)]
        self.assertEqual(icy_windows(balances, 1000, 1000), [(0, 0), (200, 2), (500, 1), (700, 0), (800, 2)])

    def test_crit_windows_and_band_override(self):
        from engine.common.timed_artifacts import CriticalWindows
        p = dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                 crit_rate=95, crit_damage=100, total_mp=5000, icy_mp="Estimated average",
                 artifacts=[dict(key="icy_soul_rock", star=0), dict(key="rainbow_snail_shell", star=0)])
        m = fp_mage._Model(p)
        c = CriticalWindows(m, p, 75000)
        self.assertEqual(m.event_info["icy_stacks"][1], (200, 2))
        self.assertAlmostEqual(c.factor(200, True) / c.factor(0, True), 260 / 220)
        manual = dict(p, icy_mp="Below 50%")
        fixed = fp_mage._Model(manual)
        self.assertNotIn("icy_stacks", fixed.event_info)
        c = CriticalWindows(fixed, manual, 75000)
        self.assertAlmostEqual(c.factor(14999, True) / c.factor(15000, True), 220 / 195)

    def test_ring_polls_and_rainbow_expiry(self):
        from engine.common.timed_artifacts import CriticalWindows
        def clock(rate, shell=False):
            gear = [dict(key="ring_of_cycles", star=0)]
            if shell:
                gear.append(dict(key="rainbow_snail_shell", star=0))
            p = dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                     crit_rate=rate, crit_damage=100, basic_attack_damage=0, skill_damage=0, artifacts=gear)
            return CriticalWindows(fp_mage._Model(p), p, 75000)
        for rate, ratio in [(100, 1), (109.9, 1.0594), (110, 1.06), (220, 1.60)]:      # continuous from 100 % (owner 2026-12-16)
            c = clock(rate)
            self.assertAlmostEqual(c.factor(5000, True, True) / c.factor(4999, True, True), ratio)
            self.assertAlmostEqual(c.factor(5000, True) / c.factor(4999, True), 1.4)
        c = clock(95, True)
        self.assertAlmostEqual(c.factor(14999, True) / c.factor(15000, True), 1.4 * 220 / 200)

    def test_watch_increases_only_after_three_seconds(self):
        from engine.common.companion import cpm
        for at, n in [(0, 0), (2.999, 0), (3, 1), (29.999, 9), (30, 10), (50, 10)]:
            self.assertAlmostEqual(cpm._watch_factor(at, 10, 3, 4), 1.04 ** n)

    def test_timed_watch_all_companions(self):
        from engine.common.companion import COMPANIONS_ORDER, run
        m = fp_mage._Model(dict(fp_mage.defaults("Breakthrough"), chapter_stage="39-2", level=200,
                                companion_choice="Blaze Wizard", companion_level=10, timeline_mode="Buffs first",
                                flat_attack=50000, flat_int=5000, artifacts=[dict(key="shiny_watch", star=0)]))
        for name in COMPANIONS_ORDER:
            def damage(per):
                host = dict(m.comp_host, watch_per=per)
                return run(host, name, 10, 40, pin=(6, 0))["own_boss_dps"]
            self.assertGreater(damage(4), damage(0), name)

    def test_horn_activation_and_cleanup(self):
        from engine.common.timed_artifacts import HornFlute
        model = SimpleNamespace(content_type="Chapter Boss",
                                art_effects=SimpleNamespace(horn_full=20, rows={"horn_flute": 6}))
        horn = HornFlute(model, dict(s=6, W=30.05), 70000)
        for at, bonus in ((5999, 0), (6000, 10), (6099, 10), (6100, 20), (36199, 20), (36200, 0)):
            self.assertAlmostEqual(horn.factor(at), (100 + bonus) / 106)
        self.assertAlmostEqual(HornFlute(model, {}, 70000).factor(6000), 100 / 106)

    def test_candle_windows(self):
        art = SimpleNamespace(equipped={"candle": 0},
                              rows={"candle_final_damage": 4, "candle_boss_damage": 10})
        c = Candle(SimpleNamespace(art_effects=art))
        self.assertAlmostEqual(c.factor(19999, 210), 108 / 104 * 200 / 210)
        self.assertAlmostEqual(c.factor(20000, 210), 108 / 104 * 230 / 210)
        self.assertAlmostEqual(c.factor(39999, None), 108 / 104)
        self.assertAlmostEqual(c.factor(40000, 210), 100 / 104 * 200 / 210)

    def test_frozen_orb_penalty_is_outside_the_boss_bucket(self):
        from engine.classes import ice_lightning_mage as il
        m = il._Model(dict(il.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                           boss_damage=100, artifacts=[dict(key="candle", star=7)]))
        self.assertAlmostEqual(Candle(m).boss_bucket(m, "FROZEN_ORB"),
                               100 + m.boss_damage + m.monster_dmg_bonus + m.art_boss_damage)

    def test_mastery_and_weakness_overlap(self):
        m = fp_mage._Model(dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Buffs first",
                                flat_attack=50000, flat_int=5000, boss_damage=100,
                                artifacts=[dict(key="candle", star=7), dict(key="peach_tree", star=7)]))
        c = Candle(m)
        self.assertAlmostEqual(c.final, 19.2)
        self.assertAlmostEqual(c.boss, 72)
        for key in ("BASIC_ATTACK", "IFRIT", "IGNITE", "MIST_ERUPTION"):
            self.assertAlmostEqual(c.boss_bucket(m, key), 100 + m.boss_damage + m.skills[key]["mastery_boss"])
        self.assertAlmostEqual(m.event_info["peach"]["world"]["remove_defense"], m.player_dps)


if __name__ == "__main__":
    unittest.main()
