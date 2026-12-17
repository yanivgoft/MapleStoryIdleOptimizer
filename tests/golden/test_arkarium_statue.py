#!/usr/bin/env python3
"""Arkarium Statue (game update 2026-12-17): a Unique artifact whose effect lies in content the calculator does not model, so it is a NO-DPS-EFFECT artifact.
Its star values and effect text are not known (MISSING_DATA.md), so it has no star-value table - like Zakum's Stone Piece / Horntail's Scale.

Checked here: it is registered in every table that lists artifacts (labels / rank / no-effect reason / EXTRA_* subset, NOT in the workbook subset the frozen builders are compared
with), equipping it (any star, any slot, 5 slots, typed stats that include the equipped artifacts) changes Total DPS by exactly 0 in EVERY class and content type, its
Sensitivity row is 0 / flagged, and the artifact-potential reference calculator treats it like any other Unique artifact (2 lines, default star 3, no DPS gain).

    python3 tests/golden/test_arkarium_statue.py        # also pytest-collectable
"""
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")

from engine import CLASSES, artifacts as art, potentials, sensitivity  # noqa: E402
from engine.data import artifacts as AD  # noqa: E402
from engine.data import artifacts_extra as AX  # noqa: E402

KEY = "arkarium_statue"
CONTENTS = ("World Boss", "Breakthrough", "Chapter Boss", "PvP")


def mod(cid):
    return importlib.import_module(f"engine.classes.{cid}")


def inputs(cid, content, slots, **over):
    d = mod(cid).defaults()
    d["content_type"] = content
    d["artifacts"] = list(slots)
    d.update(over)
    return d


def test_registered_everywhere():
    assert AD.ARTIFACT_LABELS[KEY] == "Arkarium Statue" and AD.ARTIFACT_RANK[KEY] == "Unique"
    assert KEY in AD.ARTIFACT_NO_DPS_EFFECT and AD.ARTIFACT_NO_DPS_EFFECT[KEY] and KEY in art.NO_DPS_EFFECT
    assert art.effect_kind(KEY) == "no_dps_effect"
    assert not [k for k in AD.ARTIFACT_STAR_VALUES if k.startswith("arkarium")], "no invented star values"
    # the frozen workbooks do not know it (engine-only, like the 2026-11-26 artifacts)
    assert KEY in AX.EXTRA_LABELS and KEY not in AD.WORKBOOK_ARTIFACT_LABELS and KEY not in AD.WORKBOOK_ARTIFACT_RANK
    assert KEY not in AD.WORKBOOK_ARTIFACT_NO_DPS_EFFECT and set(AD.ARTIFACT_NO_DPS_EFFECT) - set(AD.WORKBOOK_ARTIFACT_NO_DPS_EFFECT) == {KEY}
    assert art.max_star(KEY) == 5 and art.default_star(KEY) == 3
    assert len(sensitivity.ARTIFACT_TOGGLES) == len(AD.ARTIFACT_LABELS)
    # typed stats: nothing to strip (no typed counterpart)
    from engine import typed_artifacts as TA
    assert KEY not in TA.STRIPPED_ARTIFACTS


def test_equip_changes_nothing_in_every_class():
    n = 0
    for cid in CLASSES:
        m = mod(cid)
        for content in CONTENTS:
            base = m.compute(inputs(cid, content, []))["total_dps"]
            for star in ("Not Unlocked", 0, 3, 5):
                got = m.compute(inputs(cid, content, [{"key": KEY, "star": star}]))
                assert got["total_dps"] == base, (cid, content, star, base, got["total_dps"])
                assert [e["key"] for e in got["artifacts"]["equipped"]] == [KEY], (cid, content, star)
                n += 1
            # next to four live artifacts it is the fifth slot: the total equals the four-slot total
            live = [{"key": k, "star": 5} for k in ("alliance_badge", "sayrams_necklace", "flaming_lava", "icy_soul_rock")]
            four = m.compute(inputs(cid, content, live))["total_dps"]
            five = m.compute(inputs(cid, content, live + [{"key": KEY, "star": 5}]))
            assert five["total_dps"] == four and len(five["artifacts"]["equipped"]) == 5, (cid, content)
            # the preset-page numbers already contain the equipped artifacts: nothing to strip, the total stays
            typed = m.compute(inputs(cid, content, [{"key": KEY, "star": 3}], typed_includes_artifacts=True))["total_dps"]
            assert typed == m.compute(inputs(cid, content, [], typed_includes_artifacts=True))["total_dps"], (cid, content)
    assert n


def test_sensitivity_row_is_zero_and_flagged():
    for cid in ("fp_mage", "hero", "dawn_warrior"):
        m = mod(cid)
        for equipped in ([], [{"key": KEY, "star": 3}]):
            rows = sensitivity.run(m, inputs(cid, "World Boss", equipped), which="artifacts")["artifacts"]["rows"]
            assert len(rows) == len(AD.ARTIFACT_LABELS)
            row = next(r for r in rows if r["key"] == KEY)
            assert row["no_dps_effect"] and row["reason"] == AD.ARTIFACT_NO_DPS_EFFECT[KEY] and row["rank"] == "Unique"
            assert row["dps_gain"] == 0 and row["pct_gain"] == 100.0, (cid, row)
            assert row["equipped"] == bool(equipped)


def test_potentials_reference_treats_it_like_any_unique():
    assert potentials.num_lines(KEY) == 2 and potentials.default_star(KEY) == 3
    json.dumps(potentials.default_star(KEY))


def test_web_lists_it():
    ts = (REPO / "web/src/lib/artifacts.ts").read_text()
    assert f"{KEY}: {{ live: [] }}" in ts
    values = json.loads((REPO / "web/src/lib/artifact_values.json").read_text())
    assert not [k for k in values if k.startswith("arkarium")]


def main():
    n = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            n += 1
    print(f"OK: Arkarium Statue ({n} checks: registration, zero DPS effect in every class / content / star, Sensitivity row, potentials, web)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
