#!/usr/bin/env python3
"""Owner decision (2026-12-17, restated 2026-12-19): Ring of Cycles and Bottle of Emotion are scored LINEARLY ("how much per +1 point"): equal increments across an interior
milestone (crit rate 118 -> 119 -> 120, attack speed 64 -> 65 -> 66), no artificial spike on the last point before a game step."""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import artifacts as art_mod  # noqa: E402
from engine import sensitivity as S  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402


def _ring_basic_attack_damage(crit):
    m = importlib.import_module("engine.classes.fp_mage")
    d = make_inputs(m, "World Boss", "late", False, level=140, timeline_mode="Average", crit_rate=crit,
                    artifacts=[dict(key="ring_of_cycles", star=0)])
    return m.compute(d)["artifacts"]["rows"]["roc_basic_attack_damage"]


def test_ring_of_cycles_is_linear_between_milestones():
    a, b, c = (_ring_basic_attack_damage(x) for x in (118, 119, 120))
    assert abs((b - a) - (c - b)) < 1e-9 and b > a, (a, b, c)
    for lo in (101, 105, 110, 150):                            # continuous from 100 % (no 10 % steps)
        assert _ring_basic_attack_damage(lo + 1) > _ring_basic_attack_damage(lo), lo


def test_bottle_of_emotion_is_linear_per_point_up_to_its_cap():
    a, b, c = (S._bottle_fd(0, x) for x in (64, 65, 66))
    assert abs((b - a) - (c - b)) < 1e-9 and b > a, (a, b, c)
    assert S._bottle_fd(0, 60) == 0 and S._bottle_fd(0, 59) == 0
    cap = art_mod.sv("bottle_of_emotion_final_damage_cap", 0)
    assert S._bottle_fd(0, 1000) == cap


def main():
    test_ring_of_cycles_is_linear_between_milestones()
    test_bottle_of_emotion_is_linear_per_point_up_to_its_cap()
    print("ok: test_ring_of_cycles_is_linear_between_milestones\nok: test_bottle_of_emotion_is_linear_per_point_up_to_its_cap\nOK: 2 checks")


if __name__ == "__main__":
    main()
