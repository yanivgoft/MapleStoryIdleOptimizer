"""Chapter Breakthrough: the boss / normal-monster time weights from GOAL PROGRESS (owner decision 2026-12-23: 'our math should do it on its own'; no Boss/Normal Emphasis input).

The player's goal in a Chapter Breakthrough is to CLEAR: kill every normal monster of the pack (none may escape: one escape fails the run) and kill the boss.  The model asks the replay
(``rush_replay``, the HP and movement tables are given inputs) how far the character's BASELINE is from each of the two goals, and weighs the two branches by what is still missing.

Definitions (everything below is fixed; nothing is tuned):

* GOAL.  Normal goal = every monster of the stage's pack dies before it reaches the wall; boss goal = the boss dies before it reaches the wall (the replay's own rules: ``simulate``).
* NEEDED DAMAGE (X for the normals, Y for the boss, as DPS over the time the encounter gives each: remaining HP / remaining time).  The replay resolves the geometry, the arrival clocks of the
  57 monsters and the boss and every skill's own timing, so X / Y are not written as a formula but MEASURED on it: ``m*`` = the smallest multiplier of the baseline's damage on that branch
  (every amount that reaches a normal monster, or the boss: ``simulate(scale=...)``, the other branch untouched) at which the goal is reached.  X = m*_normal x the baseline's normal damage rate
  during the pack phase, Y = m*_boss x its boss damage rate during the boss phase.
* PROGRESS ``p_k = achieved_k / goal_k = 1 / m*_k``: 90 % = the baseline does 90 % of the damage the goal needs (the replay needs 1 / 0.9 times its damage to clear), 130 % = it needs only 1 / 1.3.
  Uncapped by the remaining HP (a goal reached with room to spare reads above 100 %: that is why the progress is a damage RATIO and not the HP share removed, which stops at 100 %).
  ``progress`` returns it up to ``MARGIN`` (1.2) - more is worth nothing - and down to ``P_MIN`` (0.05).  Bisection on the log scale, relative tolerance ``P_TOL`` (1 %), ~10 replays of 12 ms.
* RESIDUAL.  Every goal is extended by 20 % for our own error margins: ``MARGIN`` = 1.2; progress beyond 120 % is worth nothing.
* WEIGHTS (owner, resolved reading): ``weight_k`` is proportional to the distance left to 120 % of the goal, ``(1.2 - p_k)+``; the goal further away gets the larger weight.  Owner's example: 90 % normal
  / 75 % boss -> distances 30 : 45 -> 40 % normal / 60 % boss; a goal at 100 % keeps weight 20; at >= 120 % its weight is 0.  ``normal_weight = (1.2 - p_n)+ / ((1.2 - p_n)+ + (1.2 - p_b)+)``.
  Both goals at >= 120 % (nothing matters): EQUAL weights.  The result is kept inside ``[FLOOR, 1 - FLOOR]`` (2 %): a branch with weight exactly 0 would turn the model's Breakthrough into a single-branch
  content (the status engine reads ``normal_weight == 0``, the app shows one figure) - a goal that is met by 120 % still counts 2 %.
* THE BASELINE (no circularity): the weights are computed ONCE per character from the PLAIN rotation (no placement: it is ranked by the weights; the MP potion is the constant rule, ``timeline.trigger_for``), by a
  build with EQUAL weights, memoised per character (``memokey``: the plan keys are not part of the character), and then every consumer - placement, Stat values, artifacts, companions, cubes,
  equipment - reads that one number as ``Content.normal_weight`` (the engine input ``_goal`` carries it to every model built from the character).  'At the current setup', documented in the app.
* FALLBACK: stages without replay data (chapter < 20, a stage the HP tables lack, no motion) and Average mode (no timeline) use EQUAL weights and say so in ``result["notes"]``.
* ONLY the production engine: ``factors.legacy_clamp_enabled()`` (the workbook goldens) keeps the dropdown, and Hero Dungeon keeps it as well.
"""
from collections import namedtuple

from . import factors
from .memokey import builder_id, inputs_json

MARGIN = 1.2         # every goal is extended by 20 %; progress beyond it is worth nothing
P_MIN = 0.05         # the lowest progress read (a goal even 20x the damage does not reach)
P_TOL = 0.01         # relative tolerance of the bisection
FLOOR = 0.02         # a branch keeps at least this weight (module docstring)
EQUAL = 0.5

# engine inputs that belong to the PLAN being searched or to a what-if, not to the character: never part of the memo key (every underscore-prefixed input - ``_sens`` hooks, ``_probe``, ``_support_*``,
# ``_bishop`` ... - plus these; ``timeline_potion`` is the carrier of the removed potion search: an old input / hint may still send it, nothing reads it)
PLAN_KEYS = frozenset(("timeline_hold", "timeline_potion", "timeline_seed", "timeline_summon", "timeline_shield", "artifact_effect_scale"))


def character_of(inputs):
    """``inputs`` without the plan / what-if keys: the character the weights belong to.  The Boss / Normal Emphasis does not belong to a Breakthrough character (it is ignored there)."""
    out = {k: v for k, v in inputs.items() if k not in PLAN_KEYS and not k.startswith("_")}
    if out.get("content_type") == "Breakthrough":
        out.pop("boss_normal_weight_choice", None)
    return out


# (normal weight, normal progress, boss progress, why the weights are not derived: None when they are)
Goal = namedtuple("Goal", "weight p_normal p_boss reason")
BASELINE = Goal(EQUAL, None, None, "baseline")        # what the baseline build itself carries (it must not derive its own weights)

_CACHE = {}
_CACHE_SIZE = 256
STATS = {"derived": 0, "replays": 0}                  # tests: the weights are computed once per character, never per candidate plan


def coerce(goal):
    """A ``Goal`` from what an input dict may carry (a ``Goal``, or its JSON list after a round trip), None stays None."""
    return goal if goal is None or isinstance(goal, Goal) else Goal(*goal)


def applies(inputs):
    """Whether the Breakthrough weights come from the goals for these inputs: the production engine and Breakthrough (the finale trial has already become a Chapter Boss)."""
    return inputs.get("content_type") == "Breakthrough" and not factors.legacy_clamp_enabled()


def raw_weight(p_normal, p_boss):
    """The owner's weight before the numerical floor: ``(1.2 - p_n)+ / ((1.2 - p_n)+ + (1.2 - p_b)+)`` - 0 for a normal goal at >= 120 %, 1 for a boss goal at >= 120 %, EQUAL when both are."""
    n, b = max(0.0, MARGIN - p_normal), max(0.0, MARGIN - p_boss)
    return EQUAL if n + b <= 0 else n / (n + b)


def weight_of(p_normal, p_boss):
    """The normal-monster time weight of the two goal progresses (module docstring): ``raw_weight`` kept inside ``[FLOOR, 1 - FLOOR]``."""
    return min(1 - FLOOR, max(FLOOR, raw_weight(p_normal, p_boss)))


def need_weighted_progress(weight, p_normal, p_boss):
    """``sum_k w_k min(1.2, p_k)`` with the frozen weights: the score of a plan that clears nothing (``rush_replay.fastest_clear``)."""
    return weight * min(MARGIN, p_normal) + (1 - weight) * min(MARGIN, p_boss)


def _reached(model, which, p, spawned):
    from .rush_replay import report
    STATS["replays"] += 1
    out = report(model, outcome_only=True, scale=(1 / p, 1.) if which == "normal" else (1., 1 / p))
    if out is None:
        return None
    if which == "normal":
        return out["killed"] == spawned and not out["escaped"]
    return out["boss_death_ms"] is not None


RANK_TOL = 0.005     # the tolerance when plans are RANKED by their progress (``rush_replay.fastest_clear``): finer than the weights' 1 %
RANK_P_MIN = 0.001   # ... and the lowest progress read there: a stage far out of reach still tells two plans apart (the weights' P_MIN would read both 0.05)


def progress_of(model, which, spawned=57, tol=P_TOL, p_min=P_MIN):
    """Progress of ONE goal ('normal' / 'boss') of an evaluated model (non-probe build of a Breakthrough stage with replay data): ``p`` in ``[P_MIN, MARGIN]``, None without replay data."""
    first = _reached(model, which, 1.0, spawned)
    if first is None:
        return None
    if first:
        lo, hi = 1.0, MARGIN                      # reached with its own damage: how much more is it worth?
        if _reached(model, which, MARGIN, spawned):
            return MARGIN
    else:
        lo, hi = p_min, 1.0
        if not _reached(model, which, p_min, spawned):
            return p_min
    # invariant: reached at lo (scaled by 1 / lo), not reached at hi
    while hi / lo > 1 + tol:
        mid = (lo * hi) ** 0.5
        if _reached(model, which, mid, spawned):
            lo = mid
        else:
            hi = mid
    return (lo * hi) ** 0.5


def progress(model, tol=P_TOL, p_min=P_MIN):
    """``(p_normal, p_boss)`` of an evaluated model, or None when the replay has no data for its stage."""
    motion = getattr(model.content.timeline, "motion", None) if getattr(model.content, "timeline", None) else None
    if not hasattr(model, "pack_samples") or not motion:
        return None
    spawned = len(motion.slots)
    n = progress_of(model, "normal", spawned, tol, p_min)
    if n is None:
        return None
    b = progress_of(model, "boss", spawned, tol, p_min)
    return None if b is None else (n, b)


def resolve(build, inputs):
    """The ``Goal`` of a character - ``inputs`` without their plan keys, memoised: computed once, whatever plan is being searched - or None when the content keeps the emphasis dropdown
    (not Breakthrough, or the frozen workbooks' legacy mode).  ``build`` = the class's model builder."""
    if not applies(inputs):
        return None
    key = (builder_id(build), inputs_json(character_of(inputs)))
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = _derive(build, inputs)
    return _CACHE[key]


def _derive(build, inputs):
    from .timeline import timeline_on
    STATS["derived"] += 1
    if not timeline_on(inputs.get("timeline_mode")):
        return Goal(EQUAL, None, None, "the timeline is off, so there is no replay")
    model = build(dict(character_of(inputs), timeline_hold=(), _no_sweet_spot=True, _goal=BASELINE))
    got = progress(model)
    if got is None:
        return Goal(EQUAL, None, None, f"the replay has no data for stage {int(model.content.chapter)}-{int(model.content.stage)}")
    return Goal(weight_of(*got), got[0], got[1], None)


def attach(build, inputs):
    """``inputs`` carrying the character's ``_goal`` (resolved when absent) and without the ignored Emphasis: what every search entry point (the model, ``placement.choose_hold``,
    the Sensitivity base) starts from, so that they all read - and memoise on - the same weights.  ``inputs`` itself when the content keeps the dropdown or already carries a goal."""
    if "_goal" in inputs:
        return inputs
    goal = resolve(build, inputs)
    return inputs if goal is None else dict(inputs, _goal=goal, boss_normal_weight_choice=None)


def note(goal):
    """The ``result["notes"]`` line of a goal that is NOT derived (None when it is, or for the baseline build)."""
    if goal is None or goal.reason in (None, BASELINE.reason):
        return None
    return f"Breakthrough boss / normal weights: Equal (50 % / 50 %), {goal.reason}."


def report(goal):
    """The additive ``result["goals"]`` block: the two progresses (in %, None without replay data) and the weights the model counts with."""
    return dict(normal_progress=None if goal.p_normal is None else 100 * goal.p_normal, boss_progress=None if goal.p_boss is None else 100 * goal.p_boss,
                normal_weight=goal.weight, boss_weight=1 - goal.weight, source="replay" if goal.reason is None else "equal", margin=100 * MARGIN,
                reason=None if goal.reason in (None, BASELINE.reason) else goal.reason)
