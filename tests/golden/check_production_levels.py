"""Slow production Timeline sweep. Report every drop above 1.5% for review."""
import sys
from importlib import import_module
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import factor_mode
from engine import CLASSES

FACTOR_MODE = factor_mode.pin("extended")


def sweep():
    for job in CLASSES:
        module = import_module("engine.classes." + job)
        for content in ("Chapter Boss", "World Boss"):
            inputs = dict(module.defaults(content), timeline_mode="Timeline")
            previous = None
            for level in range(1, 131):
                current = module.model(dict(inputs, level=level)).total_dps
                if previous and current < previous * .985:
                    yield job, content, level, round(100 * (current / previous - 1), 3)
                previous = current


# Measured transitions, not a claim that the game loses the same DPS.
# Allow at most 0.01 percentage point drift and flag stale exceptions.
EXPECTED = {
    ("buccaneer", "World Boss", 94): (-1.714, "15 s mode delays rebuilding. Two windows replace three, with nine Bursts instead of ten."),
    ("fp_mage", "Chapter Boss", 21): (-1.686, "Magic Guard fits a fourth cast, moving burst windows."),
    ("fp_mage", "World Boss", 15): (-3.072, "Three Magic Guard casts displace two basic attacks."),
    ("fp_mage", "Chapter Boss", 100): (-1.731, "Basic 54010 replaces 53010 at the same 65 casts."),
    ("fp_mage", "World Boss", 100): (-1.712, "Basic 54010 replaces 53010 at the same 72 casts."),
    ("bishop", "Chapter Boss", 35): (-2.734, "Four casts of 62020 displace three basic attacks."),
    ("bishop", "World Boss", 35): (-3.020, "Five casts of 62020 displace three basic attacks."),
}


def check(rows):
    measured = {(job, mode, level): delta for job, mode, level, delta in rows}
    for key in sorted(set(measured) | set(EXPECTED)):
        expected, reason = EXPECTED.get(key, (None, "unexplained drop"))
        actual = measured.get(key)
        if actual is None or expected is None or abs(actual - expected) > .01:
            raise AssertionError((key, actual, expected, reason))
        print(key, actual, reason)


if __name__ == "__main__":
    check(sweep())
