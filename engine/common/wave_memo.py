"""Pure memo of the Breakthrough replay's monster tracks (no change of any number).

``rush_replay.positions`` asks, for every instant of a replay, where each of the 57 spawned monsters stands: ``Motion.position`` -> ``Motion.wave_position``.  A model build prices the
Chalice from a replay (``chalice.apply``) and the planner replays every finalist, so a compute asks for the same instants of the same geometry over and over (owner Breakthrough 40-2: 495 replays,
351 k instants, 38.6 k distinct (geometry, instant) pairs = 89 % repeat; the 57 monsters stand on 19 distinct waves).

* A monster's x depends only on its wave ``(born, x, speed)``, the instant and the motion's ``pack_stops``: ``tracks`` evaluates each DISTINCT wave once per instant (19 calls, not 57) with the very
  same ``Motion.wave_position`` and remembers the tuple of wave positions per (waves, pack_stops, instant).  Rows are then ``sorted((x, slot))`` as before: bit-identical to ``Motion.position`` calls.
* Memory is bounded: at most ``MAX_STORES`` geometries and ``MAX_ROWS`` remembered instants over all of them (a row is a tuple of ~20 floats, ~0.8 KB: ~20 MB); the oldest geometries are dropped first, and a
  motion that is dropped takes its layout (a ``cached_property``) with it.
* Thread safety: the registry is guarded by a lock; the per-geometry dict is written without one on purpose - a key is a pure function of its value (same geometry, same instant, same floats), so a racing
  duplicate write stores an identical tuple, a reader sees a complete tuple or none (dict get / set are atomic), and nothing iterates a store while it is written.  A store evicted while a thread still uses it just
  lives on in that thread's local variable.
* Deterministic: the memo never changes a value, only whether it is recomputed; ``tests/golden/test_rush_replay.py`` pins the rows against ``Motion.position`` and the eviction behaviour.

Pure memo of ``Motion.target`` (2026-12-24, ``motion_id`` / ``target_store``): the same idea one level up.  ``Motion.target(at)`` (the position the player aims at, a scan of the live monsters) is a pure function of the motion's
frozen fields and the instant, asked 600 k times by one Breakthrough compute for 116 k distinct (motion, instant) pairs (81 % repeats: ``wall_ticks`` asks for the same activation's start at every tick, the replay and the
impact timing ask for the same instants of every plan).  Motions that are EQUAL by value (a build makes a fresh ``Motion`` of the same stage: dataclass equality, same ``moves`` / ``slots``) share one small integer id
(``motion_id``, interned in a bounded table; an evicted motion simply gets a new id: its stored answers are unreachable and dropped with their store) and one dict {instant: answer}; the answer is the very float the
unmemoised scan returns.  Bounds: at most ``MAX_MOTIONS`` interned motions and ``MAX_TARGETS`` remembered instants over all of them (a dict entry is ~100 bytes: ~8 MB), the oldest motion first; one motion alone is
cleared when it passes the bound by itself.  Same thread-safety argument as above (a key is a pure function of its value; the registries are guarded by one lock).
"""
import threading
from collections import OrderedDict
from itertools import count

MAX_STORES = 32
MAX_ROWS = 24000
MAX_MOTIONS = 128
MAX_TARGETS = 80000

_STORES = OrderedDict()
_LOCK = threading.Lock()


def layout(motion):
    """``(waves, pairs, key)`` of a motion's slots: the distinct waves (a moving slot's ``(born, x, speed)``, a static slot's ``("static", x)``), ``(wave index, slot, born)`` per slot in slot order, and the memo key."""
    waves, index, pairs = [], {}, []
    for t in motion.slots:
        wave = (t.born, t.x, t.speed) if t.speed else ("static", t.x)
        if wave not in index:
            index[wave] = len(waves)
            waves.append(wave)
        pairs.append((index[wave], t.slot, t.born))
    waves = tuple(waves)
    return waves, tuple(pairs), (waves, motion.pack_stops)


def store_for(key):
    """The dict {instant: tuple of wave positions} of one geometry (created on demand, oldest geometries evicted past the bounds)."""
    with _LOCK:
        store = _STORES.get(key)
        if store is None:
            store = _STORES[key] = {}
        else:
            _STORES.move_to_end(key)
        while len(_STORES) > MAX_STORES or (len(_STORES) > 1 and sum(map(len, _STORES.values())) > MAX_ROWS):
            _STORES.popitem(last=False)
        return store


def clear():
    with _LOCK:
        _STORES.clear()
        _IDS.clear()
        _TARGETS.clear()


def rows():
    """Instants remembered over all geometries (tests)."""
    with _LOCK:
        return sum(map(len, _STORES.values()))


_IDS = OrderedDict()               # Motion (by value) -> id
_TARGETS = {}                      # id -> {instant: target}
_COUNTER = count(1)


def motion_id(motion):
    """The id two equal motions share (interned; see the module docstring)."""
    with _LOCK:
        gid = _IDS.get(motion)
        if gid is None:
            gid = _IDS[motion] = next(_COUNTER)
            _TARGETS[gid] = {}
            while len(_IDS) > MAX_MOTIONS or (len(_IDS) > 1 and sum(map(len, _TARGETS.values())) > MAX_TARGETS):
                _old, old = _IDS.popitem(last=False)
                _TARGETS.pop(old, None)
        else:
            _IDS.move_to_end(motion)
        return gid


def target_store(gid):
    """The dict {instant: target} of one motion id (a fresh one when the motion was evicted meanwhile; cleared when it alone passes the bound)."""
    store = _TARGETS.get(gid)
    if store is None:
        return {}
    if len(store) > MAX_TARGETS:
        store.clear()
    return store


def targets():
    """Instants remembered over all motions (tests)."""
    with _LOCK:
        return sum(map(len, _TARGETS.values()))


def _groups(pairs, count):
    """``(members, first)``: per wave the ``(slot, born)`` of its monsters in slot order, and the instant its first monster is born."""
    members = [[] for _ in range(count)]
    for i, slot, born in pairs:
        members[i].append((slot, born))
    for group in members:
        group.sort()
    return members, [min(born for _, born in group) if group else None for group in members]


def tracks(motion, times, spawn, end):
    """``{instant: sorted [(x, slot)] of the monsters born by then}`` for every instant of ``times`` plus ``spawn`` and ``end`` - exactly the rows ``rush_replay.positions`` always built from ``Motion.position``.

    The rows are sorted by ``(x, slot)`` of 57 monsters that stand on at most ~19 waves (one x per wave): when no two live waves stand on the same x (the rule of every instant of a real stage) the order is the
    waves' order by x with each wave's monsters in slot order - the very list the sort of all the pairs gives, from a sort of 19 floats; an instant with two waves on one x keeps the full sort."""
    waves, pairs, key = motion.track_layout
    store = store_for(key)
    position = motion.wave_position
    members, first = _groups(pairs, len(waves))
    waves_with_monsters = [w for w in range(len(waves)) if members[w]]
    out = {}
    for at in sorted(set(times) | {spawn, end}):
        xs = store.get(at)
        if xs is None:
            xs = store[at] = tuple(w[1] if w[0] == "static" else position(w, at) for w in waves)
        live = [w for w in waves_with_monsters if first[w] <= at]
        if len({xs[w] for w in live}) == len(live):
            rows = []
            for w in sorted(live, key=xs.__getitem__):
                x = xs[w]
                rows.extend([(x, slot) for slot, born in members[w] if born <= at])
            out[at] = rows
        else:
            out[at] = sorted([(xs[i], slot) for i, slot, born in pairs if born <= at])
    return out
