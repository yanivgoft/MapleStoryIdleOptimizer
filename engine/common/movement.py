"""Estimated horizontal target distance at release, independent of cast clocks."""
from dataclasses import dataclass, replace
from functools import cached_property
from ..data.dashes import DASHES, AREAS
from ..data.lanes import INDEX, LAYOUTS

from .factors import legacy_clamp_enabled
from ..data.movement import CENTERS, GAPS, RUSH, WAVES
from ..data.stage_geometry import REACH, RUSHES

MEMO = True        # the memoised ``Motion.target`` (engine/common/wave_memo.py); False = the plain scan every time (tests compare the two)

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
class Target:
    slot: int
    born: int
    x: int
    speed: float = 0
    cooldown: int = 0
    removed: int | None = None
    camp: int = 0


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
    slots: tuple = ()
    farming: bool = False
    rush_ticks: bool = False

    @cached_property
    def track_layout(self):
        """The distinct waves of the slots and the memo key of their positions (``engine/common/wave_memo.py``): computed once per motion."""
        from .wave_memo import layout
        return layout(self)

    @cached_property
    def boss_clock(self):
        from .rush_clock import RushClock
        return RushClock(self.speed, self.stops)

    def populate(self, camps):
        speeds = {(start, x): v for start, x, v in self.waves}
        slots = []
        for camp, (start, x, count, cooldown) in enumerate(camps):
            if self.split and start >= self.split:
                continue
            for _ in range(count):
                slots.append(Target(len(slots), start, x, speeds.get((start, x), 0), cooldown, camp=camp))
        return replace(self, slots=tuple(slots))

    def remove(self, slot, at):
        """Replay an observed death. No synthetic kill clock in default runs."""
        victim = next(t for t in self.slots if t.slot == slot and self.live(t, at))
        slots = tuple(replace(t, removed=at) if t is victim else t for t in self.slots)
        if victim.cooldown and self.farming:
            # CampInfo.UpdateCampExpired expires a default camp only at zero
            # survivors. Relative cooldown runs from elimination of the camp.
            group = [t for t in slots if t.camp == victim.camp and t.born == victim.born]
            if all(t.removed is not None and t.removed <= at for t in group):
                slots += tuple(replace(t, born=at + victim.cooldown, removed=None) for t in group)
        return replace(self, slots=slots)

    def position(self, target, at):
        return self.wave_position((target.born, target.x, target.speed), at) if target.speed else target.x

    def live(self, target, at):
        if at < target.born or (target.removed is not None and at >= target.removed):
            return False
        if self.split and at >= self.split:
            return False
        return not (target.speed and self.bounds and self.position(target, at) <= self.bounds[0])

    @cached_property
    def tracks(self):
        # Colocated slots have identical geometry until one dies. Preserve
        # the first identity, splitting tracks again on a recorded removal.
        unique = {}
        for t in self.slots:
            unique.setdefault((t.born, t.x, t.speed, t.removed), t)
        return tuple(unique.values())

    def closest(self, at, origin=None):
        if self.split and at >= self.split:
            return None
        x = self.player(at) if origin is None else origin
        result, distance = None, float("inf")
        for t in self.tracks:
            if at < t.born or (t.removed is not None and at >= t.removed):
                continue
            pos = self.position(t, at)
            if t.speed and self.bounds and pos <= self.bounds[0]:
                continue
            if abs(pos-x) < distance:
                result, distance = t, abs(pos-x)
        return result

    def turret_contact(self, start, fire):
        """Arrow Platter fires from its placement point, even after recoil."""
        origin = self.player(start)
        pack = self.tracks_pack(fire)
        target = self.closest(fire, origin) if pack else None
        if pack and target is None:
            return None
        x = self.position(target, fire) if target else self.target(fire)
        gap = abs(x-origin)
        if gap > 7000:
            return None
        hit = fire + int(gap/10)
        return hit if not target or self.live(target, hit) else None

    def overlaps(self, at, center, front, back=None, facing=1):
        """Horizontal contact at a fixed world position, allowing new arrivals."""
        back = front if back is None else back
        def inside(x):
            return -back <= (x-center)*facing <= front
        if self.tracks_pack(at):
            # (``live`` and ``position`` inlined: one wave position per monster instead of two; the same tests in the same order, so the same answer)
            if self.split and at >= self.split:
                return False
            bounds = self.bounds
            wall = bounds[0] if bounds else None
            for t in self.tracks:
                if at < t.born or (t.removed is not None and at >= t.removed):
                    continue
                if t.speed:
                    x = self.wave_position((t.born, t.x, t.speed), at)
                    if bounds and x <= wall:
                        continue
                else:
                    x = t.x
                if inside(x):
                    return True
            return False
        return inside(self.target(at))

    def tracks_pack(self, at):
        return bool(self.slots) and (self.farming or at < self.split)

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
            if cast.skill not in DASHES:
                continue
            at = getattr(cast, "move_at", None)
            if at is None:
                if not cast.events:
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

    def rush_exit_ms(self):
        """Estimated wall check assuming survival. Same stops as target()."""
        if not self.bounds or self.speed <= 0:
            return None
        if self.rush_ticks:
            return self.boss_clock.exit_ms(self.boss - self.bounds[0])
        crossing = 19000 + 1000 * (self.boss - self.bounds[0]) / self.speed
        # pauses() has already split overlaps into disjoint intervals.
        for start, end, probability in self.stops:
            if start >= crossing:
                break
            moving = 1 - probability
            if moving and crossing - start <= moving * (end - start):
                return start + (crossing - start) / moving
            crossing += (end - start) * probability
        return crossing

    @cached_property
    def geometry(self):
        """The id every motion equal to this one shares (``wave_memo.motion_id``): the key of the memoised ``target``."""
        from .wave_memo import motion_id
        return motion_id(self)

    def target(self, at):
        """The position the player aims at (the scan of ``_target``), remembered per motion and instant (``wave_memo``: a pure function of the frozen fields; ``MEMO`` = False switches it off)."""
        if not MEMO:
            return self._target(at)
        from .wave_memo import target_store
        store = target_store(self.geometry)
        value = store.get(at)
        if value is None:
            value = store[at] = self._target(at)
        return value

    def _target(self, at):
        if self.tracks_pack(at):
            target = self.closest(at)
            if target is not None:
                return self.position(target, at)
        if at >= self.split:
            if self.rush_ticks:
                return self.boss - self.boss_clock.distance(at)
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
        layout = INDEX.get((ch, stage, 1))
        bounds, _, camps = LAYOUTS[layout] if layout is not None else (None, None, ())
        return Motion(reach, split, reach, CENTERS[key], RUSHES[key][2], WAVES[RUSH[key]],
                      tuple(pauses(stuns, 19000)), tuple(pauses(pack_stuns, 0)), bounds or (), rush_ticks=True).populate(camps)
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
                  bounds=bounds or (), farming=boss is None).populate(camps)


def in_area(motion, skill, start, at):
    """Use field-space tests only for known moving lanes."""
    if not getattr(motion, "waves", ()) or skill not in AREAS:
        return True
    front, back, offset, speed, follow = AREAS[skill]
    origin = motion.player(at if follow else start)
    if follow or (not offset and not speed and front == back):
        return motion.overlaps(at, origin, front, back)
    sign = 1 if motion.target(start) >= origin else -1
    center = origin + sign * (offset + speed * (at-start)/1000)
    return motion.overlaps(at, center, front, back, sign)
