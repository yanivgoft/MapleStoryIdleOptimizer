"""Estimated horizontal target distance at release, independent of cast clocks."""
from dataclasses import dataclass

from .factors import legacy_clamp_enabled
from ..data.movement import CENTERS, GAPS, RUSH, WAVES
from ..data.stage_geometry import REACH, RUSHES

DUNGEONS = {"Weapon Dungeon": 1000, "EXP Dungeon": 1001, "Equipment Dungeon": 1002,
            "Enhancement Dungeon": 1003, "Hero Dungeon": 1004, "World Boss": 3000}


def pauses(events, start):
    """Integrate overlapping pauses once, assuming independent stun rolls."""
    spans = [(max(start, at), at + length, p) for _, at, length, p in events if at + length > start]
    edges = sorted({x for a, b, _ in spans for x in (a, b)})
    for left, right in zip(edges, edges[1:]):
        moving = 1
        for a, b, p in spans:
            if a <= left < b:
                moving *= 1 - p
        if moving < 1:
            yield left, right, 1 - moving


@dataclass(frozen=True)
class Motion:
    reach: int
    split: int
    normal: int
    boss: int
    speed: int = 0
    waves: tuple = ()
    stops: tuple = ()
    pack_stops: tuple = ()

    def wave_distance(self, wave, at):
        if wave is None:
            return self.reach
        spawn, initial, speed = wave
        elapsed = at - spawn
        for a, b, probability in self.pack_stops:
            elapsed -= max(0, min(at, b) - max(a, spawn)) * probability
        return min(self.reach, abs(initial - speed * elapsed / 1000))

    def selected_wave(self, at):
        return min((w for w in self.waves if w[0] <= at),
                   key=lambda w: self.wave_distance(w, at), default=None)

    def distance(self, at):
        if at >= self.split:
            elapsed = max(0, at - 19000)
            for a, b, probability in self.stops:
                elapsed -= max(0, min(at, b) - a) * probability
            gap = abs(self.boss - self.speed * elapsed / 1000)
        elif self.waves:
            return self.wave_distance(self.selected_wave(at), at)
        else:
            gap = self.normal
        # Assume auto movement keeps the selected target within basic range.
        return min(self.reach, gap)


def estimate(content, actions, split, stuns, pack_stuns):
    if legacy_clamp_enabled():
        return None
    reach = next((REACH.get(a["id"]) for a in actions if a["basic"]), None)
    if not reach:
        return None
    mode, ch, stage = content.content_type, content.chapter, content.stage
    if mode == "Breakthrough":
        key = ch, stage
        if key not in RUSHES:
            return None
        return Motion(reach, split, reach, CENTERS[key], RUSHES[key][2], WAVES[RUSH[key]],
                      tuple(pauses(stuns, 19000)), tuple(pauses(pack_stuns, 0)))
    if mode in DUNGEONS:
        ch = DUNGEONS[mode]
    elif mode == "Chapter Boss":
        stage = 0
    elif mode != "Chapter Hunt":
        return None
    normal = GAPS.get((ch, stage, 0))
    boss = GAPS.get((ch, stage, 1))
    if normal is None and boss is None:
        return None
    return Motion(reach, split, normal or 0, boss if boss is not None else normal)
