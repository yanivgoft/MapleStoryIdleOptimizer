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
"""
import threading
from collections import OrderedDict

MAX_STORES = 32
MAX_ROWS = 24000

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


def rows():
    """Instants remembered over all geometries (tests)."""
    with _LOCK:
        return sum(map(len, _STORES.values()))


def tracks(motion, times, spawn, end):
    """``{instant: sorted [(x, slot)] of the monsters born by then}`` for every instant of ``times`` plus ``spawn`` and ``end`` - exactly the rows ``rush_replay.positions`` always built from ``Motion.position``."""
    waves, pairs, key = motion.track_layout
    store = store_for(key)
    position = motion.wave_position
    out = {}
    for at in sorted(set(times) | {spawn, end}):
        xs = store.get(at)
        if xs is None:
            xs = store[at] = tuple(w[1] if w[0] == "static" else position(w, at) for w in waves)
        out[at] = sorted([(xs[i], slot) for i, slot, born in pairs if born <= at])
    return out
