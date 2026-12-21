"""Transfer World Boss plans between companions without transferring their stats."""


def replay(build, inputs, levels, source):
    """Reuse cast floors, summon and potion threshold, then rebuild every
    recipient from the original preset so MP, haste and impacts stay local."""
    name = inputs["companion_choice"]
    if inputs["content_type"] != "World Boss" or not source.content.timeline:
        raise ValueError("A timed World Boss rotation is required")
    settings = dict(timeline_hold=source.raw_inputs.get("timeline_hold", ()),
                    timeline_potion=source.content.timeline.potion_arg,
                    timeline_summon=source.companion_result["s"], _no_sweet_spot=True)
    from .common.timeline import PLAYERS
    names = {a["id"]: a["name"] for a in PLAYERS[source.content.timeline.job]}
    results = {}
    for target, level in levels.items():
        if not level or target == "None":
            continue
        m = source if target == name else build(dict(inputs, **settings, companion_choice=target,
                                                      companion_level=level))
        cr = m.companion_result
        casts = [[names[c.skill], c.start / 1000] for c in m.content.timeline.casts
                 if not c.basic and c.skill in names and c.start < m.event_info["end_ms"]]
        results[target] = dict(total_dps=m.total_dps, companion_dps=m.companion_dps, casts=casts,
                               boss_dps=cr["comp_boss_dps"], normal_dps=cr["comp_norm_dps"],
                               summon_time_s=cr["s"], potion=settings["timeline_potion"])
    return results
