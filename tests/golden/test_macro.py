#!/usr/bin/env python3
"""The MACRO signature of a plan (engine/common/macro.py, 2026-12-24; owner: "moving 0.5 s inside a window means nothing; as long as we reach the bigger conclusions correctly ...").

Synthetic models (the structure ``signature`` reads: the probe's windows / stuns / buff spans / timers, the timeline's casts), so every rule is pinned in isolation:

* a cast is placed by the WINDOW it lands in (first impact; a buff by its cast): KO window, the n-th stun event of an actor (boss / pack), the buff spans that cover it, Horn Flute / Old Music Box / Charm /
  Hexagon steps / Candle / Ring of Cycles, the boss on the field - and, when none of the windows applies, a coarse time-left bucket;
* slack inside a window is ignored (the same signature), a move into another window (or a bucket edge) changes it, an extra / missing cast changes it, casts after the fight's end do not count;
* ``BUFF_COVERAGE = "off"`` leaves the self-buff spans out of the windows (their casts still count);
* the signature survives the JSON round trip of a signed hint (``jsonable`` / ``same``), ``diff`` names what moved, ``Gate`` refuses a plan whose signature is not the reference (scored 0, delegating the rest).

    python3 tests/golden/test_macro.py
(also pytest-collectable)
"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.common import macro  # noqa: E402

END = 60000


def model(casts, split=19000, windows=(), stuns=(), pack_stuns=(), effects=None, horn=None, timers=(), equipped=(), box=None):
    """``casts`` = [(skill, start, first impact or None, basic)]."""
    cs = [NS(skill=s, start=t, events=((e,) if e is not None else ()), basic=b) for s, t, e, b in casts]
    probe = dict(split=split, end=END, windows=list(windows), stuns=list(stuns), pack_stuns=list(pack_stuns), effects=dict(effects or {}), horn=horn, timers=tuple(timers), equipped=set(equipped))
    return NS(content=NS(timeline=NS(casts=cs)), probe=probe, art_pre=NS(music_box=box))


def sig(**kw):
    return macro.signature(model(**kw))


def cast_window(m, skill, n=0):
    return next(e[2] for e in macro.signature(m) if e[0] == skill and e[1] == n)


STUN = ("Companion", 20000, 2100, 1.0)


def test_slack_inside_a_window_is_ignored_a_move_into_another_window_is_not():
    a = sig(casts=[(1, 20000, 20300, False)], stuns=[STUN])
    b = sig(casts=[(1, 21000, 21500, False)], stuns=[STUN])               # 1.2 s later, still inside the 2.1 s stun
    c = sig(casts=[(1, 22500, 22800, False)], stuns=[STUN])               # after the stun
    assert a == b
    assert a != c
    d = macro.diff(c, macro.jsonable(a))
    assert len(d) == 1 and d[0][0] == 1 and d[0][1] == 0


def test_boss_on_the_field_ko_and_the_nth_stun_of_an_actor():
    m = model(casts=[(1, 4000, 4100, False), (2, 25000, 25100, False), (3, 40000, 40100, False)], windows=[(24.0, 26.0)], stuns=[("Companion", 3000, 2000, 1.0), ("Companion", 24500, 2000, 1.0)])
    assert cast_window(m, 1)[0] is False and cast_window(m, 2)[0] is True
    assert cast_window(m, 1)[2] == (("boss", "Companion", 0),)                          # the first Companion stun
    assert cast_window(m, 2)[1] == ((0,),) and cast_window(m, 2)[2] == (("boss", "Companion", 1),)          # KO window 0 and the second Companion stun
    assert cast_window(m, 3)[1:3] == ((), ())


def test_time_left_bucket_only_for_a_cast_in_no_window():
    near = sig(casts=[(1, 28500, 29000, False)])
    same = sig(casts=[(1, 28000, 28800, False)])                       # 31.0 s and 31.2 s left: one 5 s bucket ("Ifrit with about 31 s left")
    far = sig(casts=[(1, 21000, 22000, False)])                        # 38 s left
    assert near == same and near != far
    boxed = sig(casts=[(1, 28500, 29000, False)], stuns=[("Companion", 28000, 3000, 1.0)])
    assert boxed[0][2][-1] is None                                     # in a window: no bucket


def test_buff_spans_cover_unless_coverage_is_off():
    effects = {("Attack", 9000): [(1000, 12000, 30)]}
    inside = model(casts=[(1, 5000, 5100, False)], effects=effects)
    outside = model(casts=[(1, 14000, 14100, False)], effects=effects)
    keep = macro.BUFF_COVERAGE
    try:
        macro.BUFF_COVERAGE = "exact"
        assert macro.signature(inside) != macro.signature(outside) and cast_window(inside, 1)[3] != ()
        macro.BUFF_COVERAGE = "off"
        assert cast_window(inside, 1)[3] == () and macro.signature(inside)[0][2][3] == ()
        assert [e[0] for e in macro.signature(inside)] == [1]
    finally:
        macro.BUFF_COVERAGE = keep


def test_timers_horn_box_hexagon_charm():
    box = NS(starts=[10000, 50000], duration=25000)
    m = model(casts=[(1, 21000, 21100, False), (2, 33000, 33100, False), (3, 52000, 52100, False)], horn=(30000, 40000), timers=("hexagon", "charm"), box=box, equipped=("candle", "ring_of_cycles"))
    w1, w2, w3 = cast_window(m, 1), cast_window(m, 2), cast_window(m, 3)
    assert ("hexagon", 1) in w1[5] and ("hexagon", 1) in w2[5] and ("hexagon", 2) in w3[5]             # a step every 20 s
    assert ("box", 0) in w1[4] and ("box", 0) in w2[4] and ("box", 1) in w3[4]
    assert ("horn",) in w2[4] and ("horn",) not in w1[4]
    assert ("charm", 2) in w1[4] and ("charm", 3) not in w1[4]
    assert ("candle", 1) in w1[5] and ("candle", 1) in w2[5] and ("candle", 2) in w3[5]
    assert w1[5][-1] == ("ring", False)


def test_cast_counts_and_the_fights_end():
    one = sig(casts=[(1, 20000, 20300, False), (2, 30000, 30300, False)])
    two = sig(casts=[(1, 20000, 20300, False), (2, 30000, 30300, False), (2, 45000, 45300, False)])
    late = sig(casts=[(1, 20000, 20300, False), (2, 30000, 30300, False), (2, 61000, 61300, False)])
    assert one != two and one == late                                  # an extra cast in the fight changes it, one after the end does not exist
    assert sig(casts=[(1, 20000, 20300, False), (9, 500, 600, True)]) == sig(casts=[(1, 20000, 20300, False)])    # basic attacks are not placed


def test_json_round_trip_and_diff():
    a = sig(casts=[(1, 20000, 20300, False), (2, 30000, None, False)], stuns=[STUN], timers=("hexagon",))
    stored = macro.jsonable(a)
    assert macro.same(a, stored) and macro.same(a, __import__("json").loads(__import__("json").dumps(stored)))
    b = sig(casts=[(1, 20000, 20300, False)], stuns=[STUN], timers=("hexagon",))
    assert not macro.same(b, stored)
    assert [d[:2] for d in macro.diff(b, stored)] == [(2, 0)]
    assert macro.same(None, stored) is False and macro.signature(NS(content=NS(timeline=None), probe=None)) is None


def test_gate_refuses_a_plan_that_changes_the_structure_and_delegates_the_rest():
    good = model(casts=[(1, 20000, 20300, False)], stuns=[STUN])
    bad = model(casts=[(1, 30000, 30300, False)], stuns=[STUN])
    ref = macro.signature(good)
    models = {"keep": good, "move": bad}
    for m in models.values():
        m.pb_total, m.pn_total, m.companion_result, m.normal_weight, m.monster_type = 5.0, 7.0, None, 0.5, "boss"
    gate = macro.Gate(lambda plan: models[plan], ref)
    kept, refused = gate("keep"), gate("move")
    assert kept is good and (kept.pb_total, kept.pn_total) == (5.0, 7.0)
    assert (refused.pb_total, refused.pn_total, refused.companion_result) == (0.0, 0.0, None) and refused.normal_weight == 0.5 and refused.probe is bad.probe
    assert gate.rejected == 1
    gate("move")
    assert gate.rejected == 2


if __name__ == "__main__":
    import time
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_")):
        t = time.time()
        fn()
        print(f"{name}: ok ({time.time() - t:.0f}s)")
    print("ALL OK")
