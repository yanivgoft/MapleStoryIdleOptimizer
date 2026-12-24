"""WARM START of the placement search: the plan of a NEIGHBOUR character as the start (2026-12-24, default OFF in process; ON through a SIGNED PLAN HINT of the API).

The owner's use is a loop: change ONE small stat, look at the result, change another.  Every ``compute`` then runs the whole placement search again from the plain rotation although the plan it ends with has the same
MACRO structure as the previous one (owner: "the point of the plan is the macro structure - Meteor #1 / #2 inside the two companion stun windows, cast Ifrit with about 31 s left").  ``placement._warm`` starts from the
neighbour's plan instead: it judges it with the full model (one build), keeps it only when its macro structure is unchanged (``engine/common/macro.py``) and it still scores close to the gain it had, and repairs it with a
short climb that may only move casts inside their windows.

A neighbour comes from ONE of two places and never from both:

* a PLAN STATE carried by the request - the hidden engine input ``_plan_hint`` (the API puts the payload of a hint it verified there: api/hint.py, ``MSI_POOL_SECRET``).  ``compute`` is then a pure function of
  (inputs, hint): the same inputs and the same hint give the same plan on any instance, an invalid / foreign hint is never given to the engine, and without a hint nothing changes.  A state whose character is EXACTLY
  the request (same structure, same numbers) pins its plan - this is how Stat values / cubes / equipment price the plan of the DISPLAYED compute;
* the in-process store (``ENABLED`` / env ``MSI_WARM_START=1``: a measurement / test switch, default OFF), which makes a result depend on the history of the process.

State = ``dict(v, plan, gain, macro, structure, numbers)`` (JSON data): the hold entries, their objective gain over the plain rotation at that character, their macro signature,
the id of the character's structure (everything that is not a plain number, hashed) and its numbers.  A state issued before 2026-12-24 also carries ``potion`` (the threshold of the searched potion): it is still
ACCEPTED, its potion is ignored (the MP potion is the constant rule of ``timeline.trigger_for`` now; ``VERSION`` and the structure id are unchanged).

* NEIGHBOUR = same structure (class module, content, stage, companion choice and level, artifacts and stars, level, Total MP, hidden inputs) and every number within ``MAX_CHANGE`` (relative) of the state's.
* MACRO RULE (``placement._warm``): the plan, evaluated at the new character, must have the state's macro signature; FIT RULE: its objective gain must reach ``FIT`` of the state's gain.
* CHEAP CONTENTS (``CHEAP_CONTENTS``): the four dungeons whose whole search is a few seconds never start warm (``cheap``; the exact-character pin still applies).
* BOUND: ``MAX_PLANS`` states in process; a state is a short list.  Thread safety: one lock around the table.
* Nothing here changes a number unless a state is supplied or ``ENABLED``.
"""
import hashlib
import os
import threading
from collections import OrderedDict

from .memokey import NON_MODEL_KEYS, builder_id

VERSION = 1
ENABLED = os.environ.get("MSI_WARM_START", "") not in ("", "0", "false", "no")
MAX_PLANS = 64          # states remembered in process (the measurement switch)
MAX_CHANGE = 0.9        # a numeric input may differ by this share of the larger magnitude (floor ``MIN_SCALE``) - up to a factor of 10: the macro rule and the fit rule decide, this only keeps absurd neighbours out
MIN_SCALE = 25.0        # the floor of that magnitude: a stat that is 0 (Cooldown Decrease, Summoning Time) may grow by up to 22 points and still be a neighbour (0 -> 10 points would be a "100 % change" and is not)
FIT = 0.99              # the plan must keep this share of its old gain over the plain rotation (a stale plan guard: the gain also moves with the character itself, so it is a weak predictor of accuracy - docs/performance_2026-12-24.md)
# CHEAP CONTENTS (owner decision 2026-12-24; the criterion is MEASURED: ``tests/perf/content_cost.py``, docs/performance_2026-12-24.md "Cheap contents"): a content whose whole cold compute is a few seconds gains nothing
# worth its risk from a warm start.  Line = cold compute <= 4 s CPU.  Cold / repeated (full search) / warm CPU seconds of the late-game FP Mage sample: Weapon Dungeon 1.4 / 0.6 / 0.3, EXP Dungeon 1.5 / 0.9 / 0.4, Equipment Dungeon
# 3.0 / 1.4 / 0.6, Enhancement Dungeon 2.8 / 1.2 / 0.5 (owner profile, Total MP 30 000: 2.7 - 4.0 s cold, 77 - 111 builds, repeated 1.4 - 1.9 s); the warm start saves 0.3 - 0.8 s there, it carried the worst loss of the accuracy
# matrix (Weapon Dungeon Cooldown Decrease +2: -4.4 %) and a change it REFUSES (attack speed +10 %) pays the failed attempt on top of the search.  Hero Dungeon (4.7 s sample / 6.8 - 7.1 s owner profile; warm saves 1.7 - 2 s) and
# the long contents (Chapter Boss 18.5 s, World Boss 16.3 s, Breakthrough 15.1 s) keep it.  For a cheap content a hint that is not EXACTLY the request's character is dropped in ``placement.choose_hold`` (the answer is
# bit-identical to a request without a hint); an exact hint still pins its plan.  ``()`` switches the gate off (tests, measurements).
CHEAP_CONTENTS = ("Weapon Dungeon", "EXP Dungeon", "Equipment Dungeon", "Enhancement Dungeon")
MACRO_RULE = True       # the plan must have the state's macro signature (False only in the measurement of what the rule saves: tests/perf/warm_matrix.py)
GATE = True             # the repair climb may only make moves that keep the macro signature (False only in the measurement of what the gate costs)
LAST = {}               # what the last ``placement._warm`` decided (measurement: tests/perf/warm_matrix.py): macro_ok, macro_diff, fit_ratio, rejected

_PLANS = OrderedDict()
_LOCK = threading.Lock()
STATS = {"remembered": 0, "hits": 0, "misses": 0, "far": 0}
_SKIP = NON_MODEL_KEYS | {"timeline_hold", "timeline_potion", "timeline_seed", "timeline_summon", "timeline_shield", "artifact_effect_scale", "_goal", "_plan_hint"}


def cheap(inputs):
    """Whether the content of ``inputs`` is one whose whole search is cheap enough to never start warm (``CHEAP_CONTENTS``)."""
    return inputs.get("content_type") in CHEAP_CONTENTS


def _numeric(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def split(inputs):
    """``(structure key, {numeric input: value})`` of a character: the structure = everything that is not a plain number (and not a plan / what-if key)."""
    structure, numbers = [], {}
    for k in sorted(inputs):
        if k in _SKIP:
            continue
        v = inputs[k]
        if _numeric(v) and k not in ("level", "total_mp") and not k.startswith("_"):
            numbers[k] = float(v)
        else:
            structure.append((k, repr(v)))
    return tuple(structure), numbers


def structure_id(structure):
    """A short stable id of a structure key (what a signed hint is bound to)."""
    return hashlib.sha256(repr(structure).encode()).hexdigest()[:24]


def distance(a, b):
    """The largest relative change between two numeric dicts (a key missing on one side reads 0)."""
    worst = 0.0
    for k in set(a) | set(b):
        x, y = a.get(k, 0.0), b.get(k, 0.0)
        scale = max(abs(x), abs(y), MIN_SCALE)
        worst = max(worst, abs(x - y) / scale)
    return worst


def plain(x):
    """Tuples as lists, recursively: the JSON shape of a plan / signature."""
    return [plain(v) for v in x] if isinstance(x, (list, tuple)) else x


def tuplify_plan(entries):
    """The hold entries of a state back as the tuples the engine's ``timeline_hold`` is made of (an order entry keeps its tuple of ids)."""
    from .timeline import ORDER
    return tuple((ORDER, tuple(e[1])) if e and e[0] == ORDER else tuple(e) for e in entries)


def make_state(inputs, plan, gain, macro):
    """The state of a plan found for ``inputs`` (JSON data)."""
    structure, numbers = split(inputs)
    return dict(v=VERSION, plan=plain(plan), gain=float(gain), macro=plain(macro), structure=structure_id(structure), numbers=numbers)


def _entry_ok(e, order):
    """A hold entry as JSON: ``[skill, n, ms, reason(, "pin")]`` or the cast-order entry ``["order", [skill ids]]``."""
    if not isinstance(e, list) or not e:
        return False
    if e[0] == order:
        return len(e) == 2 and isinstance(e[1], list)
    return len(e) >= 3


def well_formed(state):
    """Is ``state`` shaped like a state (a hint's payload comes from our own signature, this is the last guard against a bad shape)?"""
    from .timeline import ORDER
    try:
        return (isinstance(state, dict) and state.get("v") == VERSION and isinstance(state["plan"], list) and all(_entry_ok(e, ORDER) for e in state["plan"])
                and (state.get("potion") is None or _numeric(state["potion"])) and _numeric(state["gain"]) and state["gain"] > 0 and isinstance(state["macro"], list)
                and isinstance(state["structure"], str) and isinstance(state["numbers"], dict) and all(_numeric(v) for v in state["numbers"].values()))
    except (KeyError, TypeError):
        return False


def neighbour_of(state, inputs):
    """The neighbour dict (``plan`` as tuples, ``gain``, ``macro``, ``distance``; ``exact`` = the very same character) when ``state`` is a state of ``inputs``' structure within ``MAX_CHANGE``, else None."""
    if not well_formed(state):
        return None
    structure, numbers = split(inputs)
    if state["structure"] != structure_id(structure):
        return None
    d = distance(state["numbers"], numbers)
    if d > MAX_CHANGE:
        return None
    return dict(plan=tuplify_plan(state["plan"]), gain=state["gain"], macro=state["macro"], distance=d, exact=d == 0.0)


def remember(build, inputs, state):
    """Keep ``state`` in process (the measurement switch)."""
    if not ENABLED or not state:
        return
    structure, _numbers = split(inputs)
    with _LOCK:
        key = (builder_id(build), structure)
        _PLANS[key] = state
        _PLANS.move_to_end(key)
        while len(_PLANS) > MAX_PLANS:
            _PLANS.popitem(last=False)
        STATS["remembered"] += 1


def lookup(build, inputs):
    """The in-process neighbour of ``inputs`` (see ``neighbour_of``) or None."""
    if not ENABLED:
        return None
    structure, _numbers = split(inputs)
    with _LOCK:
        state = _PLANS.get((builder_id(build), structure))
    if state is None:
        STATS["misses"] += 1
        return None
    got = neighbour_of(state, inputs)
    STATS["hits" if got is not None else "far"] += 1
    return got


def clear():
    with _LOCK:
        _PLANS.clear()
        for k in STATS:
            STATS[k] = 0
