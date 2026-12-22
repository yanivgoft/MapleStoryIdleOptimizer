"""Offline comparisons for recorded runs. No web inputs or fitted multipliers."""
from collections import defaultdict
from importlib import import_module

from . import CLASSES
from . import sensitivity


def world_ranking(job, preset, level, independent=False):
    """Compare fixed player plans or replan player actions per companion.

    Companion skill execution stays automatic in both modes."""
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


def damage_report(model, observed=None):
    """All percentages use the same denominator, including companion support."""
    observed = observed or {}
    rows = {s["key"]: s["dps"] for s in model.result()["skills"] if s["unlocked"]}
    own = model.companion_result["own_boss_dps"] if model.companion_result else 0
    rows["COMPANION_DIRECT"] = own
    rows["COMPANION_SUPPORT"] = model.companion_dps - own
    return {key: dict(predicted_pct=100*dps/model.total_dps, recorded_pct=observed.get(key))
            for key,dps in rows.items()}


def meter_report(model, readings, unit):
    """Reprice player and Bishop support through each cutoff, in meter units.

    Direct companion damage is bounded by zero and the whole measured-in-model
    contribution during the summon. Do not infer its distribution from the HUD.
    """
    from .common.companion import run
    if model.content_type != "World Boss" or model.companion_choice != "Bishop" or unit <= 0:
        raise ValueError("Use a World Boss Bishop run and a positive meter unit")
    host, cr = model.comp_host, model.companion_result
    window = host["damage_window"]
    start, stop = cr["s"], cr["s"] + cr["W"]
    duration = model.event_info["end_ms"]/1000
    own = cr["own_boss_dps"] * duration
    result = []
    previous, meter = -1, 0
    prior_player = 0
    for at, value in readings:
        if not (0 <= at <= duration and previous < at and value >= meter):
            raise ValueError("Supply increasing times in seconds and cumulative damage")

        def partial(a,b):
            return window(a,min(b,at)) if a < at else 0

        r = run(dict(host, damage_window=partial), model.companion_choice, model.companion_level,
                model.summon_time_inc, pin=(start,cr["E"]))
        contribution = (r["comp_boss_dps"] - r["own_boss_dps"]) * duration
        projected = (window(0,at) + contribution)/unit
        lo = projected + (own/unit if at >= min(duration,stop) else 0)
        hi = projected + (own/unit if at > start else 0)
        # A single direct-damage budget spans the summon. Subtracting two
        # independently bounded cumulative readings could invent negative hits.
        edge = min(duration, stop)
        delta = projected - prior_player
        interval = dict(recorded=value-meter,
                        low=delta + (own/unit if previous <= start and at >= edge else 0),
                        high=delta + (own/unit if previous < edge and at > start else 0))
        result.append(dict(seconds=at, recorded=value, low=lo, high=hi, interval=interval))
        previous, meter, prior_player = at, value, projected
    return result


def artifact_report(model, observations):
    """Compare music activation timing, retaining probabilities for Peach."""
    info = model.event_info
    out = {}
    if "music_box" in info:
        music = model.art_pre.music_box
        starts = list(music.starts)
        out["music_box"] = dict(info["music_box"], nominal_ms=starts, spread_ms=music.spread,
                                visible=match_windows(starts, observations.get("music_box", [])))
    if "peach" in info:
        trace = info["peach"]
        dispels = trace["dispels"]
        intervals = observations.get("peach", [])
        match_windows([], intervals)
        out["peach"] = dict(targets=trace["targets"], extra_ms=trace["extra_ms"],
                            dispels=dispels, observed=[dict(window_ms=[a,b], expected_count=sum(
                                p for at,p in dispels if a <= at <= b)) for a,b in intervals])
    return out


def validate(record):
    job = record["job"]
    if job not in CLASSES:
        raise ValueError("Unknown class")
    module = import_module("engine.classes." + job)
    preset = record["inputs"]
    model = module.model(dict(module.defaults(preset["content_type"]), **preset))
    if not model.content.timeline or model.content_type != "World Boss":
        raise ValueError("Use timed World Boss")
    obs = record.get("observations", {})
    result = dict(casts=cast_report(model, obs.get("casts", {})), control=control_report(model, obs),
                  mana=mana_report(model, obs), damage=damage_report(model, obs.get("shares")),
                  artifacts=artifact_report(model, obs))
    if "meter" in obs:
        result["meter"] = meter_report(model, obs["meter"], obs["meter_unit"])
    if "comparison_level" in record:
        result["ranking"] = world_ranking(job, preset, record["comparison_level"], record.get("independent", False))
    return result


if __name__ == "__main__":
    import json
    import sys
    json.dump(validate(json.load(sys.stdin)), sys.stdout, indent=2, allow_nan=False)
    print()
