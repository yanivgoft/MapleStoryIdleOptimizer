"""Evaluate conditional animation outcomes for a fixed offline World Boss plan."""
from dataclasses import dataclass
from functools import partial
from math import fsum, isclose

from .timeline import Timeline
from ..rotations.shadower import player_paths, companion_paths


@dataclass(frozen=True)
class Outcome:
    probability: float
    children: tuple | None
    dps: float
    ally_children: tuple = ()


def _build(module, inputs, ids=None, ally_ids=None):
    # Isolate replay configuration from API inputs and from ordinary model caches.
    class Replay(module._Model):
        timeline_factory = staticmethod(partial(Timeline, tick_clock=True, child_ids=ids, ally_ids=ally_ids))

    return Replay(inputs)


def score_player(inputs, *, reuse=True):
    """Score the same holds on each path. Never select a plan knowing its rolls."""
    from ..classes import shadower
    if inputs.get("content_type") != "World Boss":
        raise ValueError("This comparison requires a fixed World Boss duration")
    args = dict(inputs, timeline_mode="Timeline", _no_sweet_spot=True)
    args.setdefault("timeline_hold", ())
    base = _build(shadower, args)
    if base.companion_result and base.companion_choice != "None":
        args["timeline_summon"] = base.companion_result["s"]
        base = _build(shadower, args)
    t = base.content.timeline
    paths = player_paths(t.actions, t.duration, t.speed, capacity=t.capacity, recovery=t._regen,
                         bdi=t.bdi, icy=t.icy, potion=t.capacity, threshold=t.potion_threshold,
                         amp=t.amp, eater=t.eater, holds=t.holds, agile=t.agile,
                         bishop=t.bishop, haste=t.haste, pin_slack=t.pin_slack)
    results = []
    for p, ids, casts in paths:
        model = _build(shadower, args, ids)
        if casts != model.content.timeline.casts:
            raise ValueError("The scored plan differs from the branch replay")
        results.extend(_ally_scores(shadower, args, model, p, ids, reuse))
    if not isclose(fsum(r.probability for r in results), 1., abs_tol=1e-12):
        raise ValueError("Incomplete finisher probability mass")
    return fsum(r.probability * r.dps for r in results), tuple(results)


def _ally_scores(module, args, model, probability, ids, reuse):
    from ..data.companion_rules import DISPELLER
    if model.companion_choice != DISPELLER or model.companion_level < 4:
        yield Outcome(probability, ids, model.total_dps)
        return
    cr = model.companion_result
    start, length = round(1000 * cr["s"]), round(1000 * cr["W"])
    speed = round(model.content.timeline.snapshot(start)[0], 6)
    # Both child rows have identical damage. Only a stun-immune target
    # allows reuse across different child IDs with identical cast schedules.
    from .content import boss_stun_factor
    equivalent = reuse and not boss_stun_factor(args["content_type"])
    scored = {}
    for p, children, casts in companion_paths(model.companion_level, speed, length):
        if not equivalent or casts not in scored:
            scored[casts] = _build(module, args, ids, children).total_dps
        yield Outcome(probability * p, ids, scored[casts], children)


def score_companion(module, inputs, *, reuse=True):
    """Evaluate a Shadower companion on any player's fixed World Boss plan."""
    from ..data.companion_rules import DISPELLER
    from ..classes import shadower
    if inputs.get("content_type") != "World Boss" or inputs.get("companion_choice") != DISPELLER:
        raise ValueError("Expected a World Boss plan with a Shadower companion")
    if inputs.get("companion_level", 0) < 1:
        raise ValueError("A companion must be unlocked")
    if module is shadower:
        return score_player(inputs, reuse=reuse)
    args = dict(inputs, timeline_mode="Timeline", _no_sweet_spot=True)
    args.setdefault("timeline_hold", ())
    model = _build(module, args)
    args["timeline_summon"] = model.companion_result["s"]
    rows = tuple(_ally_scores(module, args, model, 1., None, reuse))
    return fsum(row.probability * row.dps for row in rows), rows


def rank_plans(module, inputs, plans, *, reuse=True):
    """Rank a shortlist by expected DPS, keeping each plan fixed across rolls."""
    from ..classes import shadower
    results = []
    for plan in plans:
        args = dict(inputs, timeline_hold=tuple(plan))
        if module is shadower:
            dps, _ = score_player(args, reuse=reuse)
        else:
            dps, _ = score_companion(module, args, reuse=reuse)
        results.append((dps, args["timeline_hold"]))
    return sorted(results, key=lambda row: row[0], reverse=True)
