"""Persistent player effects. All times are battle milliseconds."""
from .movement import in_area
from .impact import retained
import threading
from collections import OrderedDict, defaultdict

from .impact import haze_contact
from ..data import timeline_rules as rules
from ..data import fp_mage as D


def periodic_hits(start, interval, duration, end, delay=0):
    """First tick after a complete interval. Queued damage may outlive its source."""
    for fire in range(start + interval, start + duration + 1, interval):
        hit = fire + delay
        if hit >= end:
            break
        yield hit


def persistent_hits(model, actions, events, split, end):
    """Group casts by projectile ID before trimming the oldest active instance."""
    timeline = getattr(getattr(model, "content", None), "timeline", None)
    motion = getattr(timeline, "motion", None)
    anchors = None
    if getattr(motion, "rush_ticks", False) and hasattr(model, "drain_rate"):
        anchors = model.rush_fields = defaultdict(list)
    groups = defaultdict(list)
    for key in getattr(model, "periodic_counts", {}):
        if key in actions and key != "CREEPING_TOXIN":
            group = "mist" if key in D.MIST_ROWS else key
            for at in events[actions[key]["id"]]:
                if key == "FLAME_HAZE_DOT":
                    at = haze_contact(motion, at, end)
                    if at is None:
                        continue
                groups[group].append((at, key))
    result = defaultdict(list)
    deployments = getattr(getattr(model, "DATA", None), "DEPLOYMENTS", {})
    for group, launches in groups.items():
        launches.sort()
        cap = 2 if group == "mist" and model.unlocked("FLAME_HAZE_FOG") else 1
        if group in deployments:
            startup, delay, gate = deployments[group]
            if isinstance(delay, tuple):
                threshold, before, after = delay
                delay = after if model.level >= threshold else before
            cap = 2 if gate and model.level >= gate else 1
            launches = [(at + startup, key) for at, key in launches]
        else:
            delay = D.IFRIT_TICK_DELAY_MS if group == "IFRIT" else rules.PERSISTENT_DELAY_MS.get(group, 0)
        per_m = getattr(getattr(model, "DATA", None), "DEPLOYMENT_QUEUE_MS_PER_M", {}).get(group, 0)
        for i, (start, key) in enumerate(launches):
            skill = model.skills[key]
            interval = round(skill["icd"] * 1000)
            duration = round(skill["window"] * 1000)
            if key == "FLAME_HAZE_DOT":
                # 54041 selects the duration by target at contact.
                duration = D.FLAME_HAZE_DOT_MS["normal" if start < split or getattr(model, "monster_type", "") in ("normal", "pvp") else "boss"]      # (PvP: the opponent is not a boss, the class model's own 10 s window)
                if start < split:
                    duration = min(duration, split - start - 1)
            if i + cap < len(launches):
                duration = min(duration, launches[i + cap][0] - start - 1)
            # Child 54021 fires once at 19.8 s, then reserves damage for
            # 500 ms. A target selected before the wave change is gone.
            eruption = D.MIST_ERUPTION
            if group == "mist" and model.unlocked(eruption["row"]) and duration >= eruption["fire_ms"] and getattr(model, "monster_type", "") != "pvp":      # (PvP: no explosions, the class model's own rule)
                fire = start + eruption["fire_ms"]
                reserve = eruption["reserve_ms"]
                if (fire + reserve < end and not fire < split <= fire + reserve
                        and in_area(motion, actions[key]["id"], start, fire) and retained(motion, fire, fire+reserve)):
                    result[eruption["row"]].append(fire + reserve)
            if key == rules.TURRET:
                # 73040 stays at its creation point. 73041 reserves 100 ms/m.
                for fire in periodic_hits(start, interval, duration, end):
                    # Even stationary fields use the turret radius. The
                    # player's basic attack reach cannot shorten this shot.
                    if hasattr(motion, "turret_contact"):
                        hit = motion.turret_contact(start, fire)
                    else:
                        hit = fire + (int(motion.distance(fire) / 10) if motion else 0)
                    if hit is not None and hit < end and not fire < split <= hit:
                        result[key].append(hit)
                continue
            for fire in periodic_hits(start, interval, duration, end):
                # Moving crew positions are unknown. Approximate the projectile
                # origin with the player at fire time, never at arrival.
                hit = fire + delay
                if per_m and motion is not None:
                    hit += int(motion.distance(fire) * per_m / 1000)
                if hit >= end:
                    continue
                if key != "FLAME_HAZE_DOT" and not in_area(motion, actions[key]["id"], start, fire):
                    continue
                if delay and not retained(motion, fire, hit):
                    continue
                if key == rules.TARGET_BOUND_DOT and (start < split <= hit or not retained(motion, start, hit)):
                    continue
                if delay and fire < split <= hit:
                    continue
                if anchors is not None and group == "mist":
                    anchors[key, hit].append(start)
                result[key].append(hit)
    return result


_WALLS = OrderedDict()
_LOCK = threading.Lock()      # guards the stores below (the API computes in worker threads); a read is one dict ``get``
MAX_WALLS = 160          # remembered results (a result is a few hundred (instant, probability) pairs: ~30 kB; ~5 MB in all)
MEMO = True              # False = ``wall_ticks`` is computed every time (tests compare the two)


def wall_ticks(attempts, end, arrivals_by_time=None, motion=None):
    """Expected Ignite ticks by time, including replacement by the third newer wall.

    The result is a pure function of the attempts (instant, chance), the fight end and the motion's geometry (where the monsters stand when a tick lands): remembered per (attempts, end, motion id)
    - the search builds the same plan again and a damage-only change of the character leaves every timing alone (a repeat of 29 % in a cold Breakthrough compute, ~100 % after a small stat change).  A hit
    returns a copy of the stored ticks and appends the stored arrivals to ``arrivals_by_time`` exactly as the computation does (bounded: ``MAX_WALLS`` results, the oldest dropped first)."""
    if not MEMO:
        return _wall_ticks(attempts, end, arrivals_by_time, motion)
    key = (tuple(attempts), end, motion.geometry if getattr(motion, "waves", ()) else None, bool(getattr(motion, "waves", ())))
    got = _WALLS.get(key)
    if got is None or (arrivals_by_time is not None and got[1] is None):          # (a result stored for a caller without ``arrivals_by_time`` has no arrivals to give)
        arrivals = defaultdict(list) if arrivals_by_time is not None else None
        ticks = _wall_ticks(attempts, end, arrivals, motion)
        got = (ticks, None if arrivals is None else {at: tuple(v) for at, v in arrivals.items()})
        with _LOCK:
            _WALLS[key] = got
            _WALLS.move_to_end(key)
            while len(_WALLS) > MAX_WALLS:
                _WALLS.popitem(last=False)
    ticks, arrivals = got
    if arrivals_by_time is not None and arrivals:
        for at, values in arrivals.items():
            arrivals_by_time[at].extend(values)
    return defaultdict(float, ticks)


def _wall_ticks(attempts, end, arrivals_by_time=None, motion=None):
    from bisect import bisect_left, bisect_right
    from .passive import activations
    icd, tick_ms, lifetime = round(D.IGNITE_ICD * 1000), D.IGNITE_TICK_MS, D.IGNITE_DURATION_MS
    times = [t for t, _ in attempts]
    ready = [bisect_left(times, t + icd) for t in times]
    ticks = defaultdict(float)
    for i, (start, placed) in enumerate(activations(attempts, icd)):
        if not placed or start + tick_ms >= end:
            continue
        # Given this success, propagate probability to each subsequent
        # possible success. A miss leaves the wall eligible at the next hit.
        stop = bisect_right(times, min(end - 1, start + lifetime))
        first = ready[i]
        arrivals = defaultdict(float, {first: placed})
        for _ in range(D.IGNITE_WALLS):
            following = defaultdict(float)
            successes = []
            available = 0.
            for j in range(first, stop):
                available += arrivals.get(j, 0.)
                chance = available * attempts[j][1]
                available -= chance
                following[ready[j]] += chance
                successes.append((times[j], chance))
            arrivals = following
        remaining = placed
        idx = 0
        center = None
        for at in periodic_hits(start, tick_ms, lifetime, end):
            while idx < len(successes) and successes[idx][0] <= at:
                remaining -= successes[idx][1]
                idx += 1
            if getattr(motion, "waves", ()):
                if center is None:
                    center = motion.target(start)             # (the wall's position is the target of the placing hit: the same at every tick)
                if not motion.overlaps(at, center, 500):
                    continue
            if remaining > 1e-12:
                ticks[at] += remaining
                if arrivals_by_time is not None:
                    # Damage adds across walls. A trigger can fire only once.
                    arrivals_by_time[at].append(remaining)
    return ticks


def fire_hits(actions, events, ticks, split, end, motion=None):
    from .impact import landed_time

    fire = [(at, "IFRIT") for at in ticks.get("IFRIT", ())]
    for key in ("BASIC_ATTACK", "METEOR_SHOWER_BURST", "FLAME_HAZE_BURST"):
        if key not in actions:
            continue
        skill = actions[key]["id"]
        if skill not in D.FIRE_SOURCE_SKILLS:
            continue
        for event in events[skill]:
            at = landed_time(key, skill, event, split, end, motion)
            if at is not None:
                fire.append((at, key))
    return sorted(fire)


def ignite_clock(model, actions, events, ticks, split, end):
    timeline = getattr(getattr(model, "content", None), "timeline", None)
    fire = fire_hits(actions, events, ticks, split, end, getattr(timeline, "motion", None))
    attempts = [(at, model.q_roll(model.DATA.IGNITE_CHANCE, key,
                                 "normal" if at < split or model.monster_type == "normal" else "boss"))
                for at, key in fire]
    arrivals = defaultdict(list)
    return wall_ticks(attempts, end, arrivals, getattr(timeline, "motion", None)), arrivals


def ignite(model, walls, split, base, weight, samples):
    counts = dict(normal=0., boss=0.)
    normal = 0.
    for at, probability in sorted(walls.items()):
        if at < split or model.monster_type == "normal":
            counts["normal"] += probability
            normal += probability * weight(at)
        else:
            counts["boss"] += probability
            samples.append((at, probability * weight(at)))

    def scale(value, branch, duration):
        expected = model.ignite_ticks_per_s[branch] * duration / 1000
        return value / expected if expected else 0.

    return scale(sum(w for _, w in samples), "boss", base - split), scale(normal, "normal", split or base), counts
