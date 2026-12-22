"""Estimated horizontal target distance at release, independent of cast clocks."""
from dataclasses import dataclass, replace
from ..data.dashes import DASHES
from ..data.lanes import INDEX, LAYOUTS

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

    bounds: tuple = ()
    moves: tuple = ()

    def player(self, at):
        for start, duration, x, delta in reversed(self.moves):
            if start <= at:
                return x + delta * min(1, (at-start)/duration)
        return 0

    def with_casts(self, casts):
        field = self
        if not self.bounds:
            return self
        left, right = self.bounds
        for cast in casts:
            if cast.skill not in DASHES or not cast.events:
                continue
            at = cast.events[0]
            length, duration = DASHES[cast.skill]
            x = field.player(at)
            facing = 1 if field.target(at) >= x else -1
            dest = min(right, max(left, x + facing * length))
            field = replace(field, moves=field.moves + ((at, duration, x, dest-x),))
        return field

    def wave_position(self, wave, at):
        if wave is None:
            return self.reach
        spawn, initial, speed = wave
        elapsed = at - spawn
        for a, b, probability in self.pack_stops:
            elapsed -= max(0, min(at, b) - max(a, spawn)) * probability
        return initial - speed * elapsed / 1000

    def wave_distance(self, wave, at):
        return min(self.reach, abs(self.wave_position(wave, at) - self.player(at)))

    def selected_wave(self, at):
        return min((w for w in self.waves if w[0] <= at),
                   key=lambda w: self.wave_distance(w, at), default=None)

    def target(self, at):
        if at >= self.split:
            elapsed = max(0, at - 19000)
            for a, b, probability in self.stops:
                elapsed -= max(0, min(at, b) - a) * probability
            return self.boss - self.speed * elapsed / 1000
        elif self.waves:
            return self.wave_position(self.selected_wave(at), at)
        return self.normal

    def distance(self, at):
        gap = abs(self.target(at) - self.player(at))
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
        bounds = LAYOUTS[INDEX[ch, stage, 1]][0] if (ch, stage, 1) in INDEX else None
        return Motion(reach, split, reach, CENTERS[key], RUSHES[key][2], WAVES[RUSH[key]],
                      tuple(pauses(stuns, 19000)), tuple(pauses(pack_stuns, 0)), bounds or ())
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
    layout = INDEX.get((ch, stage, 0))
    bounds, signed, camps = LAYOUTS[layout] if layout is not None else (None, None, ())
    if camps:
        normal = min((c[1] for c in camps), key=abs)
    return Motion(reach, split, normal or 0, signed if signed is not None else normal or boss or 0,
                  bounds=bounds or ())
