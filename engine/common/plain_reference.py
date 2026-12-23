"""What following the shown cast plan buys over casting everything on cooldown (owner, 2026-12-23): ``result["timeline"]["plan_vs_plain"]``.

The plan of a timed fight (``timeline_hold``: casts held to where their impacts are worth more, a companion summon time, the PvP cast order; engine/common/placement.py) is scored by
the time-weighted growth of the boss and the normal-monster DPS over the PLAIN rotation (every skill cast the moment it is ready).  The app shows the two growths side by side
("Compared with casting everything on cooldown: Boss +X %, Normal monsters +Y %"), never their dollar blend ``total_dps``.

``plan_vs_plain = {"boss_pct": ..., "normal_pct": ...}``: the relative change, in percent, of the plan's boss-only and normal-only DPS (``boss_dps`` / ``normal_dps`` of the result,
companion included) over the same character's plain rotation (``timeline_hold=()``: one extra model evaluation, memoised per character).  A side whose plain DPS is 0 reads ``None``.
The field is absent when the fight has no timeline (Average mode, Chapter Hunt), when the plan is empty, and when it equals the plain rotation.

Only ``ModelBase.compute_result`` (the plain ``compute`` of every class) calls this: Sensitivity, Cubes, Equipment compare and the placement searches never pay the evaluation.
"""
from . import factors
from .memokey import builder_id, inputs_json

_CACHE = {}
_CACHE_SIZE = 64
EPS = 1e-9          # a plan whose two relative changes are both below this (percent) is the plain rotation


def plain_branches(build, inputs):
    """``(boss, normal)`` DPS (companion included) of the plain rotation of ``inputs``: the same character with ``timeline_hold=()``.  Memoised per (class, inputs)."""
    from .placement import branch_totals
    plain = dict(inputs, timeline_hold=(), _no_sweet_spot=True)           # (the MP sweet-spot simulation is not needed to read the two totals)
    key = (builder_id(build), factors.legacy_clamp_enabled(), inputs_json(plain))
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = branch_totals(build(plain))
    return _CACHE[key]


def plan_vs_plain(plan, plain):
    """``{"boss_pct", "normal_pct"}`` of the plan's ``(boss, normal)`` DPS over the plain rotation's, or None when the two are the same."""
    def pct(new, base):
        return (new / base - 1) * 100 if base > 0 else None
    out = dict(boss_pct=pct(plan[0], plain[0]), normal_pct=pct(plan[1], plain[1]))
    return None if all(v is None or abs(v) < EPS for v in out.values()) else out


def attach(build, inputs, model, result):
    """``result`` with ``timeline.plan_vs_plain`` when ``model`` (an evaluated ``build(inputs)``) plays a non-empty plan; ``result`` itself otherwise."""
    timeline = result.get("timeline")
    if not timeline or not (model.raw_inputs.get("timeline_hold") or ()):
        return result
    found = plan_vs_plain((result["boss_dps"], result["normal_dps"]), plain_branches(build, inputs))
    if found is None:
        return result
    return dict(result, timeline=dict(timeline, plan_vs_plain=found))
