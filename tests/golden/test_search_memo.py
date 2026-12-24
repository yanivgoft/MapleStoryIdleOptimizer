#!/usr/bin/env python3
"""The search-side memos of 2026-12-24 change no number: ``_Curves.at`` (no builtin min / max), ``_Search.gain`` (a single skill's move starts from the remembered removal of its present hits) and
``anchors.candidates`` (remembered on the search: the sweep asks again after every failed candidate, 20 of 23 calls of a Chapter Boss compute).

* ``at`` == the old ``c[min(len(c) - 1, max(0, (ms + GRID_MS // 2) // GRID_MS))]`` at random / negative / past-the-end instants;
* ``gain`` == the verbatim old implementation (re-implemented here) over random one-skill and several-skill moves, unchanged moves, skills with no casts - ``==`` on the float;
* ``candidates``: asked twice (plain and chain form) it returns equal lists, a fresh computation (``_candidates``) equals the remembered one, the caller owns the returned list, and a changed tuning constant is
  another key.

    python3 tests/golden/test_search_memo.py
(also pytest-collectable)
"""
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.classes import fp_mage  # noqa: E402
from engine.common import anchors, placement, schedule  # noqa: E402


def search_of_owner(content="chapter_boss"):
    d = {k: v for k, v in json.load(open(HERE / f"fp_mage_owner_{content}_inputs.json")).items() if v is not None}
    d.update(typed_includes_artifacts=False, timeline_potion=None, timeline_hold=(), _probe=True, _no_sweet_spot=True)
    base = fp_mage.model(d)
    assert getattr(base, "probe", None)
    return base, placement._Search(base, placement.branch_totals(base))


def old_gain(self, new_starts):
    """``_Search.gain`` of before 2026-12-24, verbatim."""
    c, total = self.curves, 0.0
    for skill, starts in new_starts.items():
        old = [x.start for x in self.casts_of.get(skill, ())]
        if starts[:len(old)] == old and len(starts) == len(old):
            continue
        owned = self.owned.get(skill, ())
        for j, offsets in enumerate(owned):
            total -= sum(c.at(key, old[j] + off) for key, off in offsets)
        for j, start in enumerate(starts):
            if owned:
                for key, off in owned[j] if j < len(owned) else owned[-1]:
                    if start + off < self.end:
                        total += c.at(key, start + off)
    return total


def test_curve_lookup_equals_the_min_max_form():
    _, search = search_of_owner()
    c = search.curves
    key = next(iter(c.unit))
    rnd = random.Random(3)
    grid = c.curve(key)
    for ms in [rnd.randrange(-5000, 90000) for _ in range(5000)] + [-1, 0, 1, 49, 50, 51, 10 ** 7, len(grid) * placement.GRID_MS]:
        want = grid[min(len(grid) - 1, max(0, (ms + placement.GRID_MS // 2) // placement.GRID_MS))]
        assert c.at(key, ms) == want, ms


def test_gain_equals_the_old_implementation():
    _, search = search_of_owner()
    rnd = random.Random(5)
    skills = list(search.owned)
    assert skills
    for _ in range(1500):
        picked = rnd.sample(skills, rnd.choice([1, 1, 1, 2, 3]) if len(skills) >= 3 else 1)
        move = {}
        for skill in picked:
            old = [x.start for x in search.casts_of.get(skill, ())]
            how = rnd.choice(["same", "shift", "shift", "extra", "drop"])
            if how == "same":
                starts = list(old)
            elif how == "shift":
                starts = [max(0, s + rnd.randrange(-3000, 6000)) for s in old]
            elif how == "extra":
                starts = old + [rnd.randrange(0, search.end)]
            else:
                starts = old[:-1] if old else [rnd.randrange(0, search.end)]
            move[skill] = starts
        assert search.gain(move) == old_gain(search, move), move
    assert search.gain({"no such skill": [1000, 5000]}) == old_gain(search, {"no such skill": [1000, 5000]})
    assert search.gain({}) == old_gain(search, {}) == 0.0


def test_candidates_are_remembered_on_the_search_and_equal_a_fresh_computation():
    base, search = search_of_owner()
    G = search.end // placement.GRID_MS + 2
    checked = 0
    for a in placement.placeable(search.t):
        casts = search.casts_of.get(a["id"], ())
        if a["id"] not in search.owned or not casts:
            continue
        skill = schedule.Skill(search, a)
        for j, cast in enumerate(casts):
            if j >= len(search.owned[a["id"]]):
                continue
            for chain in (False, True):
                first = anchors.candidates(search, skill, j, cast, G, chain)
                again = anchors.candidates(search, schedule.Skill(search, a), j, cast, G, chain)          # (another Skill object: the answer is the search's)
                assert first == again == anchors._candidates(search, schedule.Skill(search, a), j, cast, G, chain)
                first.append("caller's own list")
                assert anchors.candidates(search, skill, j, cast, G, chain) == again
                checked += 1
    assert checked >= 4
    keep = anchors.TOP_WINDOWS
    try:
        anchors.TOP_WINDOWS = keep + 1                         # a tuning change is another key, never a stale answer
        before = len(search.memo)
        a = next(x for x in placement.placeable(search.t) if x["id"] in search.owned and search.casts_of.get(x["id"]))
        anchors.candidates(search, schedule.Skill(search, a), 0, search.casts_of[a["id"]][0], G, False)
        assert len(search.memo) == before + 1
    finally:
        anchors.TOP_WINDOWS = keep


if __name__ == "__main__":
    import time
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_")):
        t = time.time()
        fn()
        print(f"{name}: ok ({time.time() - t:.0f}s)")
    print("ALL OK")
