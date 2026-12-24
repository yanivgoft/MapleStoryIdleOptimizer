#!/usr/bin/env python3
"""The cheap probe of ``typed_artifacts.strip`` (2026-12-24) is BIT-IDENTICAL to the old probe.

``strip`` needs the effect rows of a few equipped artifacts (Sealed Bottle, Sayram's Necklace, Flaming Lava, Icy Soul Rock) and nothing else of its probe model.  It used to build the plain model on the
partially stripped inputs, which ran a FULL potion + placement search (and, for Breakthrough, the goal weights) that the final model then repeated on the fully stripped inputs: half of a
Breakthrough compute.  Those rows are plan free (``typed_artifacts.PLAN_FREE_ROWS``), so the probe is now built without the search, and without any probe at all when Arwen's Glass Shoes is the only
stripped artifact.  This test pins the claim: for a matrix of classes x timed contents x artifact sets,

* ``strip(...)`` returns the very same stripped inputs and info with ``typed_artifacts.CHEAP_PROBE`` on and off (``==`` on every float), and
* the finished ``compute`` result (Total / boss / normal DPS, every row, the artifact block) is equal,

and the probe of Chapter Hunt (Icy Soul Rock's stacks come from the potion dependent steady-state simulation) and of any row that is not listed as plan free keeps the old path.

    python3 tests/golden/test_strip_probe.py
(also pytest-collectable)
"""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import snapshot_common as SC  # noqa: E402
from engine import typed_artifacts as TA  # noqa: E402

FLAG = TA.FLAG
CASES = (
    # (class, content, artifact keys): the searches of these contents are short enough to run both probes
    ("fp_mage", "Weapon Dungeon", ("sealed_bottle", "arwens_glass_shoes", "hexagon_necklace")),
    ("fp_mage", "Weapon Dungeon", ("sayrams_necklace", "flaming_lava", "book_of_ancient")),
    ("fp_mage", "Weapon Dungeon", ("arwens_glass_shoes",)),
    ("fp_mage", "EXP Dungeon", ("icy_soul_rock", "sealed_bottle")),
    ("fp_mage", "Chapter Hunt", ("icy_soul_rock", "arwens_glass_shoes", "sayrams_necklace")),
    ("fp_mage", "PvP", ("sealed_bottle", "flaming_lava")),
    ("hero", "Weapon Dungeon", ("sealed_bottle", "sayrams_necklace", "ring_of_cycles")),
    ("bishop", "Equipment Dungeon", ("sealed_bottle", "hexagon_necklace", "arwens_glass_shoes")),
    ("night_lord", "Hero Dungeon", ("flaming_lava", "sealed_bottle", "chalice")),
)


def inputs_of(cid, content, keys):
    module = importlib.import_module(f"engine.classes.{cid}")
    d = SC.make_inputs(module, content, "late", True, artifacts=[SC.slot(k) for k in keys], companion_summon_time_increase_pct=12.0)
    d["timeline_mode"] = "Timeline"
    d["total_mp"] = d.get("total_mp") or 20000
    d[FLAG] = True
    return module, d


def stripped(module, d, cheap):
    TA.CHEAP_PROBE = cheap
    try:
        out, info = TA.strip(module, dict(d))
    finally:
        TA.CHEAP_PROBE = True
    return out, info


def computed(module, d, cheap):
    TA.CHEAP_PROBE = cheap
    try:
        return module.compute(dict(d))
    finally:
        TA.CHEAP_PROBE = True


def test_strip_matrix():
    for cid, content, keys in CASES:
        module, d = inputs_of(cid, content, keys)
        new, old = stripped(module, d, True), stripped(module, d, False)
        assert new == old, (cid, content, keys)
        assert new[1]["typed"], (cid, content, keys, "nothing was stripped: the case tests nothing")


def test_compute_matrix():
    for cid, content, keys in CASES[:4] + CASES[5:]:
        module, d = inputs_of(cid, content, keys)
        new, old = computed(module, d, True), computed(module, d, False)
        for k in ("total_dps", "boss_dps", "normal_dps", "player_dps", "skills", "artifacts", "companion", "timeline"):
            assert new.get(k) == old.get(k), (cid, content, keys, k)


def test_cheap_probe_inputs():
    """The plain-model probe stays where the rows are not plan free."""
    d = dict(content_type="Chapter Hunt", artifacts=[])
    assert TA.probe_inputs(d, {"icy_soul_rock"}, False) == d                   # continuous content: the potion decides the stacks
    d = dict(content_type="World Boss")
    assert TA.probe_inputs(d, {"candle_boss_damage"}, False) == d              # a row that is not listed as plan free
    assert TA.probe_inputs(d, {"sealed_bottle_final_damage"}, True) == d       # a non-exempt crit-rate artifact needs the real ctx
    cheap = TA.probe_inputs(d, {"sealed_bottle_final_damage"}, False)
    assert cheap["timeline_hold"] == () and cheap["timeline_potion"] is None and cheap["_no_sweet_spot"]
    kept = dict(content_type="World Boss", timeline_hold=(("a", 0, 5, "x"),), timeline_potion=40)
    probe = TA.probe_inputs(kept, {"sealed_bottle_final_damage"}, False)
    assert probe["timeline_hold"] == kept["timeline_hold"] and probe["timeline_potion"] == 40


if __name__ == "__main__":
    import time
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_")):
        t = time.time()
        fn()
        print(f"{name}: ok ({time.time() - t:.0f}s)")
    print("ALL OK")
