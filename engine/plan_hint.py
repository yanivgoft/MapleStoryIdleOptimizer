"""The plan state of a compute, for the API's signed plan hint (2026-12-24; ``engine/common/warm.py`` has the state, ``api/hint.py`` signs it).

``state_of(class_module, inputs)`` = the state of the plan ``class_module.compute(inputs)`` DISPLAYS: the same strip -> goal weights -> seed potion steps as ``ModelBase.__init__`` (and ``sensitivity._choose_plan``), the memoised
``placement.choose_hold`` (a memo hit right after the compute: no search), then two builds for the plan's gain and macro signature.  None for a content without placement (Chapter Hunt, Average mode, a duel, an empty plan).
"""
from . import typed_artifacts
from .common import content as content_mod, factors, goals, placement, potion
from .common.timeline import timeline_on


def state_of(class_module, inputs):
    inputs = dict(inputs)
    if not timeline_on(inputs.get("timeline_mode")):
        return None
    if content_mod.trial_finale(inputs) and not factors.legacy_clamp_enabled():
        inputs = dict(inputs, content_type="Chapter Boss")
    build = class_module.model
    base, _info = typed_artifacts.strip_if_flagged(class_module, dict(inputs))
    base = dict(base)
    base.pop("_sens", None)
    if inputs.get("content_type") in placement.NOT_PLACED + placement.NO_WAITING:
        return None
    base = goals.attach(build, base)
    if "timeline_potion" not in base:
        base = dict(base, timeline_potion=potion.choose_potion(build, base))
    hold = placement.choose_hold(build, base)
    return placement.plan_state(build, base, hold)
