"""Stage-specific approximations shared by the player and companion."""
from .factors import legacy_clamp_enabled


def apply(content, job, level, inp):
    from ..data.stage_geometry import REACH, CAPS, STAGES, RUSHES
    from .timeline import PLAYERS
    manual = inp.raw("max_enemies_hit")
    if manual is None:
        # Keep caller-owned inputs unchanged, including sensitivity and replay builds.
        inp.d = dict(inp.d, max_enemies_hit=999)
    if legacy_clamp_enabled():
        return
    basic = next((a["id"] for a in reversed(PLAYERS[job]) if a["basic"] and a["unlock"] <= level), None)
    if basic not in REACH:
        return
    mode = content.content_type
    stage = (content.chapter, content.stage)
    if mode == "Breakthrough":
        if stage not in RUSHES:
            return
        idx, gap, speed, wall = RUSHES[stage]
        # Approximate SizeMm as diameter. Resolve positive approach time in
        # whole seconds, retaining the observed late-chapter fight endpoint.
        delay = max(0, gap - REACH[basic]) / speed
        content.boss_appear = 19 + (max(1, round(delay)) if delay else 0)
        if content.chapter < 39:
            content.fight_duration = wall
        content.notes.append(f"Rush boss spawns at 19s. Estimated basic attack reach at {content.boss_appear}s, "
                             f"end before stuns at {content.fight_duration:g}s.")
    else:
        dungeon = {"EXP Dungeon": 1001, "Equipment Dungeon": 1002, "Hero Dungeon": 1004}.get(mode)
        idx = STAGES.get(stage if mode == "Chapter Hunt" else (dungeon, content.stage))
    if idx is not None and manual is None:
        cap = max(1, CAPS[basic][idx])
        inp.d["max_enemies_hit"] = cap
        content.notes.append(f"Estimated maximum of {cap} normal targets from spawn positions and basic attack range.")
