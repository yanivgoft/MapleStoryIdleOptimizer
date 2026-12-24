#!/usr/bin/env python3
"""The pure memos of the movement / Ignite code (2026-12-24) change no number: ``Motion.target`` (wave_memo.motion_id / target_store), the single-pass ``Motion.overlaps`` and the memoised
``persistent.wall_ticks`` return exactly what the plain computations return.

* ``Motion.target``: memoised == ``_target`` (the plain scan) at a grid of instants (ints and floats, before / after the boss, inside the stun windows) of a real Breakthrough motion; two equal motions
  built separately share one id and one store; a different ``moves`` tuple is another motion; the table stays inside its bounds and an evicted motion only costs a recomputation.
* ``Motion.overlaps``: the single-pass version == the original ``any(live and inside(position))`` reference (re-implemented here from the unchanged ``live`` / ``position``) over random centres, widths and
  facings, in the pack phase and after it.
* ``wall_ticks``: for every call a real Breakthrough build makes (attempts, end, motion) - several plans and a repeat - the memoised result == the plain ``_wall_ticks`` (ticks and the arrivals
  appended to the caller's dict, in the same order), a hit returns a copy the caller may change, and the store is bounded.

    python3 tests/golden/test_motion_memo.py
(also pytest-collectable)
"""
import dataclasses
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.classes import fp_mage  # noqa: E402
from engine.common import movement, persistent, wave_memo  # noqa: E402


def owner_inputs(**over):
    d = {k: v for k, v in json.load(open(HERE / "fp_mage_owner_breakthrough_40_2_inputs.json")).items() if v is not None}
    d.update(timeline_hold=(), timeline_potion=None, _probe=True, _no_sweet_spot=True, typed_includes_artifacts=False)
    d.update(over)
    return d


def motion_of(**over):
    m = fp_mage.model(owner_inputs(**over))
    motion = m.content.timeline.motion
    assert motion is not None and motion.waves
    return m, motion


def plain_overlaps(self, at, center, front, back=None, facing=1):
    """The ``Motion.overlaps`` of before 2026-12-24, verbatim, on the unchanged ``live`` / ``position``."""
    back = front if back is None else back

    def inside(x):
        return -back <= (x - center) * facing <= front
    if self.tracks_pack(at):
        return any(self.live(t, at) and inside(self.position(t, at)) for t in self.tracks)
    return inside(self.target(at))


def test_target_memo_equals_the_scan():
    wave_memo.clear()
    _, motion = motion_of()
    instants = list(range(0, 62000, 137)) + [x + .5 for x in range(0, 62000, 1511)] + [motion.split, motion.split - 1, motion.split + 1, 19000, 19100]
    for at in instants:
        assert motion.target(at) == motion._target(at), at
    for at in instants:                                      # the second pass reads the memo
        assert motion.target(at) == motion._target(at), at
    assert 0 < wave_memo.targets() <= wave_memo.MAX_TARGETS


def test_equal_motions_share_one_store_and_moves_make_another():
    wave_memo.clear()
    _, a = motion_of()
    _, b = motion_of()
    assert a is not b and a == b and a.geometry == b.geometry
    moved = dataclasses.replace(a, moves=((5000, 400, 0, 300),))
    assert moved.geometry != a.geometry
    for at in range(0, 60000, 997):
        assert moved.target(at) == moved._target(at)
        assert a.target(at) == a._target(at)


def test_the_tables_are_bounded_and_an_evicted_motion_recomputes():
    wave_memo.clear()
    _, a = motion_of()
    first = [a.target(at) for at in range(0, 30000, 211)]
    keep = (wave_memo.MAX_MOTIONS, wave_memo.MAX_TARGETS)
    try:
        wave_memo.MAX_MOTIONS = 2
        for k in range(5):
            dataclasses.replace(a, moves=((1000 + k, 100, 0, 10),)).target(7000)
        assert len(wave_memo._IDS) <= 2
        assert [a.target(at) for at in range(0, 30000, 211)] == first        # evicted or not, the answers are the same
        wave_memo.MAX_MOTIONS, wave_memo.MAX_TARGETS = keep[0], 50
        for at in range(0, 5000, 7):
            a.target(at)
        assert wave_memo.targets() <= 50 + 1
    finally:
        wave_memo.MAX_MOTIONS, wave_memo.MAX_TARGETS = keep
        wave_memo.clear()


def test_single_pass_overlaps_equals_the_reference():
    _, motion = motion_of()
    rnd = random.Random(7)
    for _ in range(6000):
        at = rnd.choice([rnd.randrange(0, 70000), rnd.randrange(19000, 21000), motion.split - 1, motion.split])
        center = rnd.choice([rnd.uniform(-500, 6000), float(rnd.randrange(0, 6000)), motion.target(rnd.randrange(0, 40000))])
        front = rnd.choice([100, 500, 1400, 5500])
        back = rnd.choice([None, 100, 1200])
        facing = rnd.choice([1, -1])
        assert motion.overlaps(at, center, front, back, facing) == plain_overlaps(motion, at, center, front, back, facing), (at, center, front, back, facing)


def plain_tracks(motion, times, spawn, end):
    """``wave_memo.tracks`` of before 2026-12-24: every monster's row, sorted."""
    waves, pairs, key = motion.track_layout
    out = {}
    for at in sorted(set(times) | {spawn, end}):
        xs = tuple(w[1] if w[0] == "static" else motion.wave_position(w, at) for w in waves)
        out[at] = sorted([(xs[i], slot) for i, slot, born in pairs if born <= at])
    return out


def test_wave_sorted_tracks_equal_the_full_sort():
    wave_memo.clear()
    _, motion = motion_of()
    rnd = random.Random(11)
    times = {rnd.randrange(0, 61000) for _ in range(1500)} | set(range(18000, 24000, 25))
    assert wave_memo.tracks(motion, times, 19000, 60000) == plain_tracks(motion, times, 19000, 60000)
    assert wave_memo.tracks(motion, times, 19000, 60000) == plain_tracks(motion, times, 19000, 60000)       # (the second call reads the store)


def test_tracks_with_two_waves_on_one_x_keep_the_full_sort():
    wave_memo.clear()
    # two moving waves that cross at 5000 ms (same x there), a static one on the same x as the first at time 0, slots interleaved
    motion = movement.Motion(5000, 100000, 0, 0, waves=((0, 8000, 1000), (0, 3000, -1000)), pack_stops=()).populate(
        [(0, 8000, 2, 0), (0, 3000, 2, 0), (2000, 5500, 3, 0), (0, 8000, 1, 0)])
    times = {0, 1, 500, 2000, 2500, 4999, 5000, 5001, 7000}
    got, want = wave_memo.tracks(motion, times, 0, 9000), plain_tracks(motion, times, 0, 9000)
    assert got == want
    crossings = [at for at in got if len({x for x, _ in got[at]}) < len(got[at])]
    assert crossings, "the case never has two monsters on one x: it tests nothing"


def captured_wall_calls(plans):
    calls = []
    original = persistent._wall_ticks

    def spy(attempts, end, arrivals=None, motion=None):
        calls.append((list(attempts), end, motion))
        return original(attempts, end, arrivals, motion)
    persistent._wall_ticks = spy
    try:
        for plan in plans:
            fp_mage.model(owner_inputs(timeline_hold=plan))
    finally:
        persistent._wall_ticks = original
    return calls


def test_wall_ticks_memo_equals_the_computation():
    persistent._WALLS.clear()
    wave_memo.clear()
    from engine.common.timeline import PLAYERS
    ids = [row["id"] for row in PLAYERS["fp_mage"] if not row["basic"]][:3]
    plans = [(), ((ids[0], 0, 9000, "t"),), ((ids[1], 0, 7000, "t"), (ids[0], 0, 12000, "t")), ()]
    calls = captured_wall_calls(plans)
    assert len(calls) >= len(plans) - 1                      # (the repeated plan is a memo hit: it does not reach the computation)
    for attempts, end, motion in calls:
        expected_arrivals = defaultdict(list)
        expected = persistent._wall_ticks(attempts, end, expected_arrivals, motion)
        persistent.wall_ticks(attempts, end, None, motion)       # (a first caller that wants no arrivals must not leave an entry that later callers with arrivals would read as empty)
        for _ in range(2):                                     # the miss, then the hit
            got_arrivals = defaultdict(list)
            got = persistent.wall_ticks(attempts, end, got_arrivals, motion)
            assert dict(got) == dict(expected) and list(got) == list(expected)
            assert {k: list(v) for k, v in got_arrivals.items()} == {k: list(v) for k, v in expected_arrivals.items()}
            assert list(got_arrivals) == list(expected_arrivals)
            got[-1] = 1.0                                        # a caller may change what it got: the store must not notice
            got_arrivals[-1].append(1.0)
    assert persistent.wall_ticks(attempts, end, None, motion) == {k: v for k, v in expected.items()}
    seen = len(persistent._WALLS)
    assert 0 < seen <= persistent.MAX_WALLS


def test_wall_ticks_store_is_bounded():
    persistent._WALLS.clear()
    keep = persistent.MAX_WALLS
    try:
        persistent.MAX_WALLS = 3
        for k in range(10):
            persistent.wall_ticks([(0, .5), (100 * k + 1, .5)], 9000)
        assert len(persistent._WALLS) == 3
    finally:
        persistent.MAX_WALLS = keep
        persistent._WALLS.clear()


if __name__ == "__main__":
    import time
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_")):
        t = time.time()
        fn()
        print(f"{name}: ok ({time.time() - t:.0f}s)")
    print("ALL OK")
