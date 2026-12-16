#!/usr/bin/env python3
"""ENGINE-ONLY: the timed rotation casts with the class's MASTERED cooldowns (found by the PR review, 2026-12-16).

The cast table carries the unmastered cooldown; the class data carries the level-gated reductions (Rush x0.7 from Lv100, Phoenix 60 -> 36 s, Bahamut 80 -> 56 s at Lv138 ...).  The timed
rotation used the table value only, so those skills were cast too rarely (Bishop World Boss lost a Bahamut cast: -7.5 % of the total).  ``timeline.class_cooldowns`` now resolves
them from the class model; this test pins known values and the invariants.

    python3 tests/golden/test_timeline_cooldowns.py        (also pytest-collectable)
"""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import engine  # noqa: E402
from engine.common import timeline as T  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

KNOWN = [  # (class, level, skill id, expected base cooldown in s)
    ("bishop", 137, 64060, 80.0), ("bishop", 138, 64060, 56.0), ("bishop", 138, 64030, 16.1),
    ("hero", 89, 13030, 22.0), ("hero", 90, 13030, 15.4), ("hero", 138, 13020, 11.2),
    ("bowmaster", 103, 73030, 60.0), ("bowmaster", 104, 73030, 36.0),
    ("marksman", 138, 83020, 36.0), ("buccaneer", 134, 114020, 11.2), ("buccaneer", 133, 114020, 16.0),
    ("night_lord", 138, 94020, 7.0), ("shadower", 100, 103040, 31.5), ("dawn_warrior", 100, 163030, 18.2),
]


def actions(job, level, **over):
    mod = importlib.import_module(f"engine.classes.{job}")
    inputs = make_inputs(mod, "Chapter Boss", "late", False, level=level, skill_cooldown_decrease=0, timeline_mode="Buffs first", **over)
    return {a["id"]: a for a in T.player_actions(job, inputs)}


def test_known_mastered_cooldowns():
    for job, level, skill, seconds in KNOWN:
        got = actions(job, level)[skill]["cd"] / 1000
        assert abs(got - seconds) < 0.06, (job, level, skill, got, seconds)


def test_mastery_never_lengthens_and_matches_the_class_rows_at_every_level():
    for job in engine.published_classes():
        mod = importlib.import_module(f"engine.classes.{job}")
        for level in (30, 60, 90, 100, 104, 120, 134, 138, 160, 200):
            acts = actions(job, level)
            model = mod.model(make_inputs(mod, "Chapter Boss", "late", False, level=level, skill_cooldown_decrease=0))
            for skill, keys in T.SOURCES.items():
                if skill not in acts or not acts[skill]["cd"]:
                    continue
                table = next(s for s in T.PLAYERS[job] if s["id"] == skill)["cd"] / 1000
                assert acts[skill]["cd"] / 1000 <= table + 1e-9, (job, level, skill)
                for key in keys.split():
                    row = model.skills.get(key)
                    if row and row.get("cooldown"):
                        assert abs(acts[skill]["cd"] / 1000 - row["cooldown"]) < 0.06, (job, level, skill, key)
                        break


def test_bahamut_is_cast_twice_in_a_world_boss_at_138():
    from engine.classes import bishop
    result = bishop.compute(make_inputs(bishop, "World Boss", "late", False, level=138, timeline_mode="Buffs first"))
    assert result["timeline"]["casts"][64060] == 2        # 80 s unmastered would allow only one cast in 75 s


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
