"""Offline comparisons for recorded runs. No web inputs or fitted multipliers."""
from collections import defaultdict
from importlib import import_module

from . import CLASSES
from . import sensitivity


def world_ranking(job, preset, level, independent=False):
    """Compare the app table to full builds, separating attribution from rank."""
    if job not in CLASSES or preset.get("content_type") != "World Boss" or level < 1:
        raise ValueError("Use a World Boss preset and a positive companion level")
    module = import_module("engine.classes." + job)
    inputs = dict(module.defaults("World Boss"), **preset)
    inputs.pop("companion_levels", None)
    inputs.update(companion_level=level, _no_sweet_spot=True)
    if independent:
        for key in ("timeline_hold", "timeline_summon", "timeline_potion"):
            inputs.pop(key, None)
    base = sensitivity._Base(inputs, class_module=module)
    if not base.model.content.timeline:
        raise ValueError("Timeline required")
    table = sensitivity.companion_table(base, level)
    plan = inputs if independent else base.inputs
    def run(name):
        return module.model(dict(plan, companion_choice=name, companion_level=0 if name == "None" else level))
    neutral = run("None").total_dps
    rows = []
    for entry in table["rows"]:
        name = entry["name"]
        model = run(name)
        cr = model.companion_result
        own = cr["own_boss_dps"]
        rows.append(dict(name=name, table_rank=entry["rank_position"],
                         gain_pct=100*(model.total_dps/neutral-1),
                         own_pct=100*own/neutral,
                         support_pct=100*(model.companion_dps-own)/neutral,
                         rotation_pct=100*(model.player_dps/neutral-1),
                         summon_s=cr["s"], total_dps=model.total_dps))
    rows.sort(key=lambda row: -row["total_dps"])
    return rows


def cast_report(model, observed):
    """Compare visible activation windows, keeping obscured portions unscored.

    Observations use skill IDs and inclusive [earliest, latest] battle ms.
    A complete count is only available when explicitly supplied.
    """
    info = model.event_info
    starts = defaultdict(list)
    for skill, start, _ in info["player_events"]:
        starts[skill].append(start)
    names = {a["id"]: a["name"] for a in model.content.timeline.actions}
    rows = []
    for skill in sorted(set(starts) | {int(k) for k in observed}):
        evidence = observed.get(str(skill), {})
        actual = evidence.get("count")
        sim = starts[skill]
        windows = evidence.get("windows", [])
        matched = match_windows(sim, windows)
        rows.append(dict(skill=skill, name=names.get(skill), starts_ms=sim, predicted=len(sim),
                         observed=actual, difference=None if actual is None else len(sim)-actual,
                         visible=matched))
    return rows


def match_windows(times, windows):
    """Match ordered, disjoint observations once. Unobserved casts incur no penalty."""
    result = []
    end = -1
    for lo, hi in windows:
        if not end < lo <= hi:
            raise ValueError("Use ordered, disjoint, nonnegative millisecond windows")
        end = hi
        result.append(dict(window_ms=[lo, hi], matched_ms=next((t for t in times if lo <= t <= hi), None)))
    return result


def control_report(model, observations):
    """Compare battle times. Keep ordinary stuns separate from scripted KO."""
    info = model.event_info
    downs = [[round(a*1000), round(b*1000)] for a,b in info["down_windows"]]
    stuns = info["stun_events"]
    times = [a for a,_ in downs]
    return dict(down_ms=downs, stun_events=stuns,
                down_periods_ms=[b-a for a,b in zip(times, times[1:])],
                down_starts=match_windows(times, observations.get("down_starts", [])),
                down_ends=match_windows([b for _,b in downs], observations.get("down_ends", [])),
                stuns={actor: match_windows([at for who,at,_,_ in stuns if who == actor], windows)
                       for actor,windows in observations.get("stuns", {}).items()})


def mana_report(model, observations):
    """Separate first-use offset from spacing and from post-pulse threshold tests."""
    clock, info = model.content.timeline, model.event_info
    times = [at for at,_ in info["potions"]]
    windows = observations.get("potions", [])
    matched = match_windows(times, windows)
    ordinal = None
    if windows and observations.get("all_potions") and len(times) == len(windows):
        ordinal = [round(at-(a+b)/2) for at,(a,b) in zip(times, windows)]
    bishop = info.get("bishop", {})
    pulses = []
    for index,mp in enumerate(observations.get("pulse_mp", [])):
        if not clock.bishop or index >= bishop["pulses"] or not clock.capacity:
            raise ValueError("Pulse observations require a matching Bishop window and known total MP")
        if mp is not None and not 0 <= mp <= clock.capacity:
            raise ValueError("Displayed MP outside the preset pool")
        at = clock.bishop[0] + (index+1)*2000
        pulses.append(dict(at_ms=at, observed_mp=mp, simulated_mp=clock.mp_at(at),
                           observed_gate=None if mp is None else 2*mp >= clock.capacity,
                           simulated_gate=at in bishop["boosts_ms"]))
    return dict(potions_ms=times, observed_windows=matched, offset_ms=ordinal,
                spacing_ms=[b-a for a,b in zip(times,times[1:])], pulses=pulses,
                spent=info["mp_spent"])
