"""Evaluate conditional animation outcomes for a fixed offline World Boss plan."""
from dataclasses import dataclass
from functools import partial
from math import fsum, isclose

from .timeline import Timeline
from ..rotations.shadower import player_paths


@dataclass(frozen=True)
class Outcome:
    probability: float
    children: tuple
    dps: float


def _build(module, inputs, ids=None):
    # Isolate replay configuration from API inputs and from ordinary model caches.
    class Replay(module._Model):
        timeline_factory = staticmethod(partial(Timeline, tick_clock=True, child_ids=ids))

    return Replay(inputs)


def score_player(inputs):
    """Score the same holds on each path. Never select a plan knowing its rolls."""
    from ..classes import shadower
    if inputs.get("content_type") != "World Boss":
        raise ValueError("This comparison requires a fixed World Boss duration")
    args = dict(inputs, timeline_mode="Timeline", _no_sweet_spot=True)
    args.setdefault("timeline_hold", ())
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
        results.append(Outcome(p, ids, model.total_dps))
    if not isclose(fsum(r.probability for r in results), 1., abs_tol=1e-12):
        raise ValueError("Incomplete finisher probability mass")
    return fsum(r.probability * r.dps for r in results), tuple(results)
