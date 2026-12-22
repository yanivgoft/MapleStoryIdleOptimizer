"""Compare Music Box plans with the ordinary planner, using identical artifact effects."""
import sys
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine import CLASSES
from engine.common import placement
from engine.common.boss_schedule import plan
from engine.common.content import compute_fight_duration
from snapshot_common import make_inputs


def cases():
    yield "fp_mage", "World Boss", 20, []
    for job in CLASSES:
        yield job, "World Boss", 20, ["peach_tree", "hexagon_necklace"]
        yield job, "Weapon Dungeon", 80, []
    for chapter in range(1, 51):
        end = 1000 * compute_fight_duration("Chapter Boss", chapter)
        if plan(f"Chapter {chapter}", end, True).triggers:
            yield "hero", "Chapter Boss", chapter, []


def compare(job, mode, stage, extras):
    module = import_module("engine.classes." + job)
    inputs = make_inputs(module, mode, "late", True, level=200, attack_speed=57.3,
                         companion_choice="Blaze Wizard", companion_level=4,
                         companion_summon_time_increase_pct=40, timeline_mode="Timeline",
                         world_boss_stage=20, chapter_stage=str(stage), timeline_potion=None,
                         artifacts=[dict(key=k, star=0) for k in ["old_music_box"] + extras])

    def score():
        holds = placement._choose(module.model, inputs)
        return module.model(dict(inputs, timeline_hold=holds))

    with patch.object(placement, "MUSIC_BUILDS", 0), patch.object(placement, "MUSIC_SUMMON_BUILDS", 0):
        previous = score()
    current = score()
    gain = (current.total_dps / previous.total_dps - 1) * 100
    print(job, mode, stage, extras, f"{gain:+.5f}%", previous.companion_result["s"], current.companion_result["s"])
    if gain < -1e-8:
        raise AssertionError(f"Music Box search reduced DPS for {job} in {mode} {stage}")
    return gain


if __name__ == "__main__":
    gains = [compare(*case) for case in cases()]
    print(f"{len(gains)} comparisons passed, {sum(g > 1e-8 for g in gains)} improved")
