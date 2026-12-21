#!/usr/bin/env python3
"""ENGINE-ONLY: the pieces the shared character pool (api/pool.py, 2026-12-21, KNOWN_GAPS "Shared character pool") stands on.

* the memo keys of the baseline searches ignore what no class model reads (``engine/common/memokey.py``): a source scan fails when a model starts reading one of ``NON_MODEL_KEYS``, and a
  character that was searched once is not searched again when another tab asks with other extras, with ``mp_pct_potentials`` = 0.0, or through ``compute`` instead of ``sensitivity``;
* the stats rows of a character are a function of (character, Max MP % lines) ONLY: the artifact stars / potential lines / companion levels / summon-time lines other tabs add leave every
  row bit-identical, a Max MP % total moves exactly the two MP rows - the API pool (``api/pool.py``) shares one build between every tab on this;
* ``sensitivity.baseline_plan`` is what a ``_Base`` plays, and a ``_Base`` built from that plan (the hint of another server instance, JSON round trip included) is the same model bit for bit.

    python3 tests/golden/test_pool_memo.py        (also pytest-collectable)
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import sensitivity  # noqa: E402
from engine.classes import fp_mage, hero, bishop  # noqa: E402
from engine.common import placement, potion  # noqa: E402
from engine.common.memokey import NON_MODEL_KEYS, builder_id, inputs_json  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

MODEL_LAYER = ["engine/classes", "engine/common", "engine/data", "engine/typed_artifacts.py", "engine/artifacts.py", "engine/rng_variance.py", "engine/_src.py"]
EXTRAS = dict(artifact_stars={"book_of_ancient": 3, "ring_of_cycles": 1, "pigs_ribbon": "Not Unlocked"}, companion_levels={"Blaze Wizard": 3, "Hero": 0}, companion_potential_lines_pct=12.0,
              artifact_lines={"book_of_ancient": {"star": 5, "lines": [("Legendary", "Damage %"), ("Epic", "Critical Rate %")]}})


def timed(module, content="Chapter Boss", **over):
    return make_inputs(module, content, "late", True, **{"timeline_mode": "Timeline", "total_mp": 9000, "mp_regen": 20, **over})


def counting(monkeypatch_target):
    """Count the real searches (``_choose`` of potion.py / placement.py): returns (counter dict, restore function)."""
    counts = {"potion": 0, "placement": 0}
    real_p, real_h = potion._choose, placement._choose

    def p(*a, **k):
        counts["potion"] += 1
        return real_p(*a, **k)

    def h(*a, **k):
        counts["placement"] += 1
        return real_h(*a, **k)
    potion._choose, placement._choose = p, h

    def restore():
        potion._choose, placement._choose = real_p, real_h
    return counts, restore


def test_no_class_model_reads_a_key_the_memo_ignores():
    pattern = re.compile("|".join(sorted(NON_MODEL_KEYS)))
    hits = []
    for rel in MODEL_LAYER:
        root = REPO / rel
        for path in ([root] if root.is_file() else sorted(root.rglob("*.py"))):
            if path.name == "memokey.py":
                continue
            for n, text in enumerate(path.read_text().splitlines(), 1):
                code = text.split("#", 1)[0]
                if pattern.search(code):
                    hits.append(f"{path.relative_to(REPO)}:{n}: {text.strip()}")
    assert not hits, "a model-layer module reads a key the baseline memo ignores (engine/common/memokey.py NON_MODEL_KEYS):\n" + "\n".join(hits)


def test_memo_key_ignores_the_tab_extras_and_names_the_builder_once():
    base = timed(hero)
    assert inputs_json(base) == inputs_json(dict(base, mp_pct_potentials=0.0, **EXTRAS))
    assert inputs_json(base) != inputs_json(dict(base, flat_attack=base["flat_attack"] + 1))
    assert builder_id(hero.model) == builder_id(type(hero.model(dict(base, timeline_potion=None, timeline_hold=()))))
    assert builder_id(hero.model) != builder_id(lambda inputs: None)


def test_a_character_searched_once_is_not_searched_again_by_another_tab():
    for module in (hero, bishop):
        base = timed(module, flat_attack=1234567 + len(module.__name__))                      # (a character no other test has memoised)
        counts, restore = counting(None)
        try:
            module.compute(base)                                                              # compute = the class's _Model (type(self) as the builder)
            first = dict(counts)
            assert first["potion"] >= 1
            sensitivity._Base(dict(base, artifact_stars=EXTRAS["artifact_stars"], mp_pct_potentials=0.0), class_module=module)          # the Stat values / Cubes build
            sensitivity._Base(dict(base, **EXTRAS), class_module=module)
            sensitivity._Base(dict(base), class_module=module)                                 # Equipment compare / potentials
            assert counts == first, (module.__name__, first, counts)
        finally:
            restore()


def test_the_stats_rows_do_not_depend_on_the_extras_of_the_other_tabs():
    for module, content in ((hero, "Breakthrough"), (bishop, "Chapter Boss"), (fp_mage, "World Boss")):
        base = timed(module, content) if module is not fp_mage else make_inputs(module, content, "late", True)
        plain = sensitivity.run(module, dict(base), which=["stats"])["stats"]
        rich = sensitivity.run(module, dict(base, **EXTRAS), which=["stats", "artifacts", "companions", "summon_time"])["stats"]
        assert json.dumps(plain, sort_keys=True) == json.dumps(rich, sort_keys=True), module.__name__
        assert json.dumps(plain, sort_keys=True) == json.dumps(sensitivity.run(module, dict(base, mp_pct_potentials=0.0), which=["stats"])["stats"], sort_keys=True)


def test_a_max_mp_total_moves_exactly_the_two_mp_rows():
    base = timed(hero, "Chapter Boss", flat_attack=777001, total_mp=2200, mp_regen=5)          # (a pool that runs low: the MP rows are worth something)
    plain = {r["key"]: r for r in sensitivity.run(hero, dict(base), which=["stats"])["stats"]["rows"]}
    with_mp = {r["key"]: r for r in sensitivity.run(hero, dict(base, mp_pct_potentials=15.0), which=["stats"])["stats"]["rows"]}
    moved = {k for k in plain if plain[k] != with_mp[k]}
    assert moved <= {"mp_flat", "mp_pct_equips"} and moved, moved


def test_the_baseline_plan_is_what_a_base_plays_and_rebuilds_the_same_model_from_a_json_round_trip():
    for module, content in ((hero, "Breakthrough"), (bishop, "Chapter Boss")):
        base = timed(module, content, flat_attack=4242)
        a = sensitivity._Base(dict(base), class_module=module)
        potion_ms, hold = sensitivity.baseline_plan(module, base)
        assert (potion_ms, hold) == (a.inputs["timeline_potion"], a.inputs["timeline_hold"])
        wire = json.loads(json.dumps({"potion": potion_ms, "hold": hold}))                      # what the signed hint carries
        tup = lambda x: tuple(tup(v) for v in x) if isinstance(x, list) else x                  # noqa: E731 (api.hint.tuplify)
        assert tup(wire["hold"]) == hold
        counts, restore = counting(None)
        try:
            b = sensitivity._Base(dict(base, timeline_potion=wire["potion"], timeline_hold=tup(wire["hold"])), class_module=module)
        finally:
            restore()
        assert counts == {"potion": 0, "placement": 0}                                          # nothing is searched
        assert (b.total, b.boss_only, b.normal_only) == (a.total, a.boss_only, a.normal_only)
        assert json.dumps(sensitivity.stat_table(b), sort_keys=True) == json.dumps(sensitivity.stat_table(a), sort_keys=True)


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
