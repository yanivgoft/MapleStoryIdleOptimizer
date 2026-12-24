"""WARM START of the placement search (PROTOTYPE, 2026-12-24, default OFF: ``ENABLED`` / env ``MSI_WARM_START=1``).

The owner's use is a loop: change ONE small stat, look at the result, change another.  Every ``compute`` then runs the whole placement search again from the plain rotation although the plan it ends
with is almost the previous one.  ``engine.common.placement.choose_hold`` can instead start from the plan of the NEIGHBOUR character - the same character but for a few numbers - judge it with the full model
(one build), repair it with a short local climb (``placement.WARM_REPAIR_BUILDS`` builds of the pipeline's local moves + ``WARM_ANCHOR_BUILDS`` of the anchoring sweep) and keep it when it still fits; otherwise
the full search runs as before.  This module only REMEMBERS: it holds the plans of finished searches (bounded) and answers "which remembered character is the neighbour of this one".

* NEIGHBOUR = same class and the same STRUCTURE: every input that is not a plain number (content, stage, companion choice and level, equipped artifacts and their stars, timeline mode, hidden inputs) is equal and
  every numeric input is within ``MAX_CHANGE`` (relative) of the remembered one (``distance``).  A different level / Total MP / chapter-stage is another character.
* TIMING RULE (``placement._warm``): the remembered plan, played at the new character, must make exactly the casts it made at the remembered one (a light build of the bare timeline): a change that moves the
  timing (attack speed, cooldown decrease, buff duration, skill levels, MP ...) is another problem and runs the full search.
* FIT RULE (``placement._warm``): the remembered plan's objective gain over the plain rotation, re-measured at the new character with the full model, must reach ``FIT`` of the gain it had; the repair climb
  then only accepts improvements (never below the plan it starts from).
* BOUND: ``MAX_PLANS`` characters (oldest dropped first); a plan is a short tuple of hold entries.  Thread safety: one lock around the table.
* Nothing here changes a number unless ``ENABLED``: ``remember`` / ``lookup`` return immediately when it is off.
"""
import os
import threading
from collections import OrderedDict

from .memokey import NON_MODEL_KEYS, builder_id

ENABLED = os.environ.get("MSI_WARM_START", "") not in ("", "0", "false", "no")
MAX_PLANS = 64          # remembered characters (one plan + a few numbers each: a few kB)
MAX_CHANGE = 0.30       # a numeric input may differ by this share of the larger magnitude (or this much, below magnitude 1)
FIT = 0.97              # the remembered plan must keep this share of its old gain over the plain rotation
TIMING_RULE = True      # the remembered plan must make the same casts here (False only in the measurement of what the rule saves: tests/perf/warm_matrix.py)

_PLANS = OrderedDict()
_LOCK = threading.Lock()
STATS = {"remembered": 0, "hits": 0, "misses": 0, "far": 0}


def _numeric(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def split(inputs):
    """``(structure key, {numeric input: value})`` of a character: the structure = everything that is not a plain number (and not a plan / what-if key)."""
    skip = NON_MODEL_KEYS | {"timeline_hold", "timeline_potion", "timeline_seed", "timeline_summon", "timeline_shield", "artifact_effect_scale", "_goal"}
    structure, numbers = [], {}
    for k in sorted(inputs):
        if k in skip:
            continue
        v = inputs[k]
        if _numeric(v) and k not in ("level", "total_mp") and not k.startswith("_"):
            numbers[k] = float(v)
        else:
            structure.append((k, repr(v)))
    return tuple(structure), numbers


def distance(a, b):
    """The largest relative change between two numeric dicts (a key missing on one side reads 0)."""
    worst = 0.0
    for k in set(a) | set(b):
        x, y = a.get(k, 0.0), b.get(k, 0.0)
        scale = max(abs(x), abs(y), 1.0)
        worst = max(worst, abs(x - y) / scale)
    return worst


def remember(build, inputs, plan, potion, gain, schedule=None):
    """Keep the plan the search found for this character, its objective gain over the plain rotation (the fit rule's yardstick) and the cast schedule it makes (``placement._casts_of``: the plan is only reused
    where it makes the same casts)."""
    if not ENABLED or not plan:
        return
    structure, numbers = split(inputs)
    with _LOCK:
        _PLANS[(builder_id(build), structure)] = dict(plan=tuple(plan), potion=potion, gain=gain, numbers=numbers, schedule=schedule)
        _PLANS.move_to_end((builder_id(build), structure))
        while len(_PLANS) > MAX_PLANS:
            _PLANS.popitem(last=False)
        STATS["remembered"] += 1


def lookup(build, inputs):
    """The remembered neighbour of ``inputs`` (a dict with ``plan`` / ``potion`` / ``gain`` / ``numbers`` / ``distance``) or None."""
    if not ENABLED:
        return None
    structure, numbers = split(inputs)
    with _LOCK:
        entry = _PLANS.get((builder_id(build), structure))
        if entry is None:
            STATS["misses"] += 1
            return None
        d = distance(entry["numbers"], numbers)
        if d > MAX_CHANGE:
            STATS["far"] += 1
            return None
        STATS["hits"] += 1
        return dict(entry, distance=d)


def clear():
    with _LOCK:
        _PLANS.clear()
        for k in STATS:
            STATS[k] = 0
