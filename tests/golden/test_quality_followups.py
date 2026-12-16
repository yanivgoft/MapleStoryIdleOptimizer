"""Review follow-ups (section C): boss spawn from the content (not inferred), user-facing notes instead of silent ignores, Peach data / model integrity,
Ctx construction, half-up millisecond rounding."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from factor_mode import pin   # noqa: E402

FACTOR_MODE = pin("extended")
from engine import artifacts as art_mod            # noqa: E402
from engine.classes import fp_mage, hero            # noqa: E402
from engine.common import content as content_mod, peach as peach_mod, timeline    # noqa: E402
from engine import typed_artifacts                  # noqa: E402

DATA = json.loads((ROOT / "web/src/lib/bossBuffs.json").read_text())


class BossSpawn(unittest.TestCase):
    def test_follows_content_and_chapter_not_fight_length(self):
        for chapter, expected in ((1, 20), (2, 20), (3, 19), (28, 19), (39, 19), (60, 19)):
            c = content_mod.Content("Breakthrough", f"{chapter}-5", 0, "Equal")
            self.assertEqual(c.boss_appear, expected, chapter)
        for walk in (1, 7.5, 20):        # a measured walk lengthens the fight; the scheduled spawn stays
            self.assertEqual(content_mod.Content("Breakthrough", "40-1", 0, "Equal", walk=walk).boss_appear, 19)
        self.assertEqual(content_mod.Content("Hero Dungeon", "10", 0, "Equal").boss_appear, 30)
        for ct in ("World Boss", "Chapter Boss", "EXP Dungeon", "Chapter Hunt", "PvP"):
            self.assertEqual(content_mod.Content(ct, "10", 0, "Equal").boss_appear, 0, ct)

    def test_models_share_the_one_value(self):
        for ct, stage in (("Breakthrough", "40-1"), ("Breakthrough", "2-3"), ("Hero Dungeon", "10"), ("World Boss", "20")):
            m = hero.model(dict(hero.defaults(ct), level=200, chapter_stage=stage))
            self.assertEqual(m.art_ctx.boss_appear, m.content.boss_appear, ct)

    def test_ctx_copy_keeps_every_field(self):
        c = art_mod.Ctx("Breakthrough", "breakthrough", 39, 0, True, aps=1.5, startup=.2, crit_rate=50, attack_speed=10, horn_uptime=.3,
                        icy_mp="Below 50%", bdi=25.0, boss_appear=19)
        copy = typed_artifacts._copy_ctx(c, 70)
        for field in art_mod.Ctx.__slots__:
            self.assertEqual(getattr(copy, field), 70 if field == "crit_rate" else getattr(c, field), field)


class Notes(unittest.TestCase):
    def notes(self, module, content, **kwargs):
        p = dict(module.defaults(content), level=200, timeline_mode="Timeline", **kwargs)
        return module.compute(p).get("notes", [])

    def test_walk_in_chapters_without_a_rush_boss(self):
        self.assertTrue(any("walk" in n.lower() for n in self.notes(fp_mage, "Breakthrough", chapter_stage="2-3", rush_walk=5)))
        self.assertFalse(self.notes(fp_mage, "Breakthrough", chapter_stage="28-9", rush_walk=5))

    def test_first_knockdown_beyond_the_fight(self):
        self.assertTrue(any("knockdown" in n for n in self.notes(fp_mage, "World Boss", first_down=75)))
        self.assertFalse(self.notes(fp_mage, "World Boss", first_down=30))
        self.assertEqual(content_mod.ko_windows(75, 0), content_mod.ko_windows(75, None))       # 0 and blank both mean "not entered"

    def test_peach_without_a_boss_record_says_so(self):
        art = [dict(key="peach_tree", star=7)]
        self.assertTrue(any("Peach Tree" in n for n in self.notes(fp_mage, "Breakthrough", chapter_stage="2-3", artifacts=art)))
        self.assertFalse(self.notes(fp_mage, "Chapter Boss", chapter_stage="31", artifacts=art))
        self.assertNotIn("notes", fp_mage.compute(dict(fp_mage.defaults("Chapter Boss"), level=200, timeline_mode="Average")))


class PeachIntegrity(unittest.TestCase):
    def test_at_most_one_toughness_root_per_profile(self):
        # ``peach.toughness`` is exact only then (a refresh overrides the previous cast of the same root)
        for name, profile in DATA["profiles"].items():
            roots = {b["root"] for b in profile["buffs"] if b["state"] in peach_mod.TOUGHNESS and b["initial"] is not None and not b["condition"]}
            self.assertLessEqual(len(roots), 1, name)

    def test_world_boss_golem_schedule_is_authoritative(self):
        p = dict(fp_mage.defaults("World Boss"), level=200, timeline_mode="Timeline", artifacts=[dict(key="peach_tree", star=7)])
        trace = fp_mage.compute(p)["timeline"]["peach"]
        self.assertIn("defense_saved_ms", trace)                  # only the Golem writes it
        self.assertLessEqual(sum(pr for _, pr in trace["dispels"]), 1 + 1e-9)
        end = fp_mage.compute(p)["timeline"]["end_ms"]
        self.assertAlmostEqual(trace["extra_ms"], sum(pr * min(5000, end - t) for t, pr in trace["dispels"]))

    def test_data_types(self):
        for profile in DATA["profiles"].values():
            for b in profile["buffs"]:
                for key in ("initial", "maximum", "cooldown"):
                    self.assertTrue(b[key] is None or isinstance(b[key], int), key)
                self.assertTrue(all(isinstance(t, int) for t in b["ticks"]))
        self.assertIn("_generated", DATA)

    def test_csv_header_has_unique_columns(self):
        with (ROOT / "data/boss-buffs.csv").open() as f:
            header = next(csv.reader(f))
        self.assertEqual(len(header), len(set(header)))


class Rounding(unittest.TestCase):
    def test_half_up_like_math_round(self):
        self.assertEqual([timeline.ms(x) for x in (0.5, 1.5, 2.5, 3.4999, 1000.5)], [1, 2, 3, 3, 1001])
        self.assertEqual(round(2.5), 2)                           # (the Python builtin this replaces)


if __name__ == "__main__":
    unittest.main()
