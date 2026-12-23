#!/usr/bin/env python3
"""The companion's SUMMON TIME choice is scored by the time-weighted growth, not by the dollar blend (owner, 2026-12-23).

The companion model (``src/companion_python_model.py``, shared with the frozen workbooks) picks one of up to three summon candidates.  Its score used to add the two phases' ABSOLUTE
companion damage per second, so in a blended fight (Breakthrough, Hero Dungeon) a pack of 15 monsters outweighed the boss ~6 : 1 and the choice leaned to the normal-monster phase.  The engine
now passes the host key ``growth_summon`` (``engine/common/companion.py`` ``GROWTH_SUMMON``, off in the legacy workbook mode): each phase's companion DPS over the PLAYER's own DPS in that
phase, ``(1-w) comp_boss/player_boss + w comp_normal/player_normal``.  Pinned here: a fight with one branch is bit-identical, the legacy mode and a host without the key keep the old score,
a blended fight whose choice moves gets the better time-weighted growth (and the lower dollar blend), the module stays importable without the engine.

    python3 tests/golden/test_companion_summon_growth.py        (also pytest-collectable)
"""
import importlib
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.common import companion as comp_mod, factors  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

CLASSES = ("hero", "fp_mage", "dawn_warrior")
ONE_BRANCH = ("World Boss", "Chapter Boss", "Chapter Hunt", "EXP Dungeon", "Equipment Dungeon", "Weapon Dungeon", "Enhancement Dungeon", "PvP")
BLENDED = ("Breakthrough", "Hero Dungeon")


def module(cid):
    return importlib.import_module(f"engine.classes.{cid}")


def inputs(m, content, companion, level=5, **over):
    d = make_inputs(m, content, "late", False, level=140, timeline_mode=over.pop("timeline_mode", "Average"), **over)
    d.update(companion_choice=companion, companion_level=level)
    return d


def compute(m, d, growth):
    with patch.object(comp_mod, "GROWTH_SUMMON", growth):
        return m.compute(dict(d))


def test_a_fight_with_one_branch_is_bit_identical():
    """w is 0 or 1: the argmax of the old score is scale-free and the new score is not even computed, so nothing moves (timed and closed-form)."""
    seen = 0
    for cid in CLASSES:
        m = module(cid)
        for content in ONE_BRANCH:
            for comp in ("Bishop", "Blaze Wizard", "Night Walker", "Marksman"):
                for mode in ("Average", "Timeline"):
                    if mode == "Timeline" and (cid != "hero" or comp != "Blaze Wizard"):
                        continue                                                  # (the timed model is slower: one class and companion is enough)
                    d = inputs(m, content, comp, timeline_mode=mode, total_mp=100000)
                    a, b = compute(m, d, False), compute(m, d, True)
                    assert a["weights"] == b["weights"] and a["weights"]["normal"] in (0.0, 1.0), (cid, content)
                    assert a == b, (cid, content, comp, mode)
                    seen += 1
    assert seen >= 100, seen


def test_the_legacy_workbook_mode_and_a_host_without_the_key_keep_the_dollar_score():
    m = module("hero")
    for content in BLENDED:
        for comp in ("Bishop", "Hero", "Marksman"):
            d = inputs(m, content, comp)
            with factors.legacy_clamp(True):
                assert m.model(d).comp_host["growth_summon"] is False
                assert compute(m, d, True) == compute(m, d, False), (content, comp)           # (the workbook goldens: bit-exact whatever the engine switch says)
            with patch.object(comp_mod, "GROWTH_SUMMON", True):
                on = m.model(d)
            assert on.comp_host["growth_summon"] is True
            with patch.object(comp_mod, "GROWTH_SUMMON", False):
                off = m.model(d)
            assert off.comp_host["growth_summon"] is False
            keyless = {k: v for k, v in on.comp_host.items() if k != "growth_summon"}            # a host built by the workbook path: the key does not exist
            plain = lambda r: {k: v for k, v in r.items() if not callable(v)}                      # (the result carries a closure: ``stun_vector``)
            assert plain(comp_mod.run(keyless, comp, 5, on.summon_time_inc)) == plain(comp_mod.run(dict(off.comp_host), comp, 5, off.summon_time_inc)), (content, comp)


def test_a_blended_fight_moves_to_the_better_growth_not_the_better_dollars():
    """Hero Dungeon with Bishop / Night Walker / Corsair: the old score summons at 6 s (covers the normal-monster phase), the new one at 20 s (covers the boss's arrival).  Each candidate
    is replayed pinned: the NEW choice has the better time-weighted growth of the companion over the player, the OLD one the better dollar blend."""
    moved = 0
    for cid, content, comp in (("hero", "Hero Dungeon", "Bishop"), ("hero", "Hero Dungeon", "Night Walker"), ("hero", "Hero Dungeon", "Corsair"), ("fp_mage", "Hero Dungeon", "Marksman")):
        m = module(cid)
        d = inputs(m, content, comp)
        old, new = compute(m, d, False)["companion"], compute(m, d, True)["companion"]
        assert (old["summon_time_s"], old["best_candidate"]) != (new["summon_time_s"], new["best_candidate"]), (cid, comp, old["summon_time_s"], new["summon_time_s"])
        model = m.model(d)
        host, w = model.comp_host, model.comp_host["w"]
        pb, pn = host["player_boss"], host["player_norm"]

        def replay(c):
            r = comp_mod.run(host, comp, 5, model.summon_time_inc, pin=(c["summon_time_s"], c["details"]["E"]))
            return (1 - w) * r["comp_boss_dps"] / pb + w * r["comp_norm_dps"] / pn, r["comp_blend_dps"]
        (g_old, dollars_old), (g_new, dollars_new) = replay(old), replay(new)
        assert g_new > g_old and dollars_old > dollars_new, (cid, comp, g_old, g_new, dollars_old, dollars_new)
        moved += 1
    assert moved == 4


def test_the_module_stays_importable_without_the_engine():
    """``src/companion_python_model.py`` is shared with the verify scripts: it reads the flag from the host dict only and never imports the engine."""
    code = ("import sys; sys.path.insert(0, 'src'); import companion_python_model; "
            "assert not any(n == 'engine' or n.startswith('engine.') for n in sys.modules), 'engine imported'; print('ok')")
    out = subprocess.run([sys.executable, "-I", "-c", code], cwd=HERE.parents[1], capture_output=True, text=True)
    assert out.returncode == 0 and "ok" in out.stdout, out.stderr[-500:]


def main():
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        fn()
        print("ok:", name, flush=True)
    print(f"OK: {len(tests)} checks")


if __name__ == "__main__":
    main()
