"""Shared by the Attack Speed reference checks (``test_attack_speed_vs_reference_*.py``) and ``test_smoothed_curves.py``: the owner's FP Mage profiles built once per process and the Stat values
unit of a smoother.  The search-based reference (``LineRunner.step_reference``, ``smoothing.STEP_REFERENCE``) costs ~25 s per profile, which is why each profile has a script of its own (the golden
group runs the scripts in parallel)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from engine import sensitivity, smoothing as SM  # noqa: E402
from engine.classes import fp_mage  # noqa: E402

BT_PROFILE, CB_PROFILE = "fp_mage_owner_breakthrough_inputs.json", "fp_mage_owner_chapter_boss_inputs.json"
_OWNER = {}


def owner(name):
    """(raw inputs, ``sensitivity._Base``) of one of the owner's profiles, built once per process."""
    hit = _OWNER.get(name)
    if hit is None:
        SM.clear_store()
        raw = json.loads((HERE / name).read_text())
        hit = _OWNER[name] = (raw, sensitivity._Base(dict(raw), class_module=fp_mage))
    return hit


def units(sm):
    """The Stat values row's unit ('+1 line point per +1 % DPS') of a smoother, the way ``sensitivity._smoothed_average`` reads it."""
    cur = sm.typed
    step = sensitivity._new_value("dr150", cur) - cur
    probes = sensitivity.ATTACK_SPEED_PROBES
    return 1.0 / (100 * sum((sm.growth(cur, cur + a * step) - 1) / a for a in probes) / len(probes))


def crosscheck(name):
    """``(analytic units, searched reference units, timeline-off units, analytic info)`` of a profile."""
    raw, base = owner(name)
    row = sensitivity.stat_row(base, "attack_speed", "Attack Speed", "dr150")
    ref = units(base.line_runner().step_reference())
    avg = sensitivity._Base(dict(raw, timeline_mode="Average"), class_module=fp_mage)
    off = sensitivity.stat_row(avg, "attack_speed", "Attack Speed", "dr150")["units_per_1pct"]
    return row["units_per_1pct"], ref, off, base.line_runner().smoother("attack_speed").info
