"""Companion-only corrections relative to the averaged leader hit unit. Times in ms."""
from .factors import legacy_clamp_enabled


def clock(host):
    return None if legacy_clamp_enabled() else host.get("timeline")


def sharp_eyes(host, skill):
    """Self operation 4 uses pre-buff power once. Child 5 is already in linked_buffs."""
    buff = host.get("linked_buffs", {}).get(skill)
    if not buff or not buff.crit_damage:
        return
    base = host["cd_total"] - buff.crit_damage * buff.uptime
    def bonus(at):
        for start in reversed(buff.starts):
            if at >= start - 300:  # clear previous state at +400
                if start - 100 <= at < start + buff.duration:
                    power = host.get("concentration")
                    return .2 * (base + (power(start - 100) if power else 0.))
                break
        return 0.
    host["sharp_power"] = bonus


def enrage(host, duration, uptime, final, power):
    """14050 fires once, then its sticky child 14051 supplies the recurring timer."""
    from .companion import LinkedBuff
    t = clock(host)
    if t and (final or power):
        host.setdefault("linked_buffs", {})[14050] = LinkedBuff(
            tuple(range(300, t.duration, 12000)), round(duration * 1000), uptime,
            0., 0., 0., final, crit_damage=power)


def attacks(t):
    """One opportunity per direct attack event, excluding skill lines and DoT ticks."""
    from ..data.timeline_rules import SOURCES
    from .impact import landed_time
    from ..data.timeline_rules import SYNC_QUEUE
    motion = getattr(t, "motion", None)
    attack_ids = {row["id"] for row in t.actions if row["attack"]}
    times = []
    for cast in t.casts:
        if cast.skill not in attack_ids:
            continue
        key = SOURCES.get(cast.skill, "BASIC").split()[0]
        for event in cast.events:
            at = landed_time(key, cast.skill, event, getattr(motion, "split", 0), t.duration, motion)
            if at is None:
                continue
            if cast.skill in SYNC_QUEUE:
                at = t.queue_time(cast.skill, at)
            if at < t.duration:
                times.append(at)
    return sorted(times)


def proc_window(times, chance, cooldown, duration):
    from bisect import bisect_right
    from .passive import activations
    masses = [p for _, p in activations(((t, chance) for t in times), cooldown)]
    # Partition by the last successful trigger. After its cooldown every
    # later eligible roll must fail, or it would be the last one instead.
    eligible = [bisect_right(times, t + cooldown - 1) for t in times]

    def probability(at):
        end = bisect_right(times, at)
        return min(1., sum(masses[i] * (1 - chance) ** max(0, end - eligible[i])
                           for i in range(bisect_right(times, at - duration), end)))
    return probability


def lord_of_darkness(host, spec, duration, rate, power, avg_rate, avg_power):
    t = clock(host)
    if t and (rate or power):
        from functools import lru_cache
        @lru_cache(maxsize=2)
        def active(motion):
            return proc_window(attacks(t), spec["proc_chance"] / 100, round(spec["cooldown"] * 1000),
                               round(duration * 1000))
        def critical(at, prob, cr, cd):
            p = active(getattr(t, "motion", None))(at)
            cr -= avg_rate
            cd -= avg_power
            return (1 - p) * prob(cr) * cd + p * prob(cr + rate) * (cd + power)
        host["linked_critical"] = critical


def concentration(host, spec, per_stack, average):
    """73070 refreshes the whole pile on a non-basic active skill start."""
    from bisect import bisect_right
    t = clock(host)
    if not t or not per_stack:
        return
    starts, counts = [], []
    duration = round(spec["duration"] * 1000)
    for cast in t.casts:
        if cast.basic:
            continue
        old = counts[-1] if starts and cast.start - starts[-1] < duration else 0
        starts.append(cast.start)
        counts.append(min(spec["stacks"], old + 1))

    def delta(at):
        i = bisect_right(starts, at) - 1
        stacks = counts[i] if i >= 0 and at - starts[i] < duration else 0
        return stacks * per_stack - average
    host["concentration"] = delta


def smokescreen(host, duration, final, power, uptime):
    """The self buff and the child projectile have distinct lifetimes."""
    from .companion import LinkedBuff, linked_buff
    if not clock(host) or not final:
        return
    # avgbuff_snap already includes full Smokescreen FD.
    linked_buff(host, 104040, duration, 1., final=final, delay_ms=1600)
    if power:
        starts = host["linked_buffs"][104040].starts
        host["linked_buffs"][104042] = LinkedBuff(starts, 20000, uptime, 0., 0., 0., 0., crit_damage=power)


def penetration(host, values):
    """Replace the defense multiplier already baked into the leader unit."""
    from .damage import defense_reduction
    from .companion import defense_ratio
    if not clock(host):
        return
    defense = host["defense"]
    baseline = defense_reduction(defense, host["def_pen"])

    def ratio(at, branch, extra, debuff):
        return sum(weight * defense_reduction(defense, pen)
                   * defense_ratio(defense, pen, extra, debuff) / baseline
                   for pen, weight in values(at, branch))
    host["linked_defense"] = ratio


def elemental_penetration(host, skill, base, full, boss=0.):
    buff = host.get("linked_buffs", {}).get(skill)
    if not buff or not (full or boss):
        return

    def values(at, branch):
        remaining = (100 - base) * (1 - full / 100 if buff.active(at) else 1)
        if branch == "b":
            remaining *= 1 - boss / 100
        return [(100 - remaining, 1.)]
    penetration(host, values)


def combo_distribution(times, at, duration, cap, chance):
    """Probability by stack count, with a shared expiry refreshed on success."""
    states = {(0, 0): 1.}
    for t in times:
        if t > at:
            break
        next_states = {}
        for (expiry, count), mass in states.items():
            expired = expiry <= t
            miss = (0, 0) if expired else (expiry, count)
            hit = (t + duration, 1 if expired else min(cap, count + 1))
            next_states[miss] = next_states.get(miss, 0.) + mass * (1 - chance)
            next_states[hit] = next_states.get(hit, 0.) + mass * chance
        states = next_states
    weights = [0.] * (cap + 1)
    for (expiry, count), mass in states.items():
        weights[count if expiry > at else 0] += mass
    return weights


def advanced_combo(host, base, duration, cap):
    from functools import lru_cache
    t = clock(host)
    if not t:
        return
    # Movement is attached after the initial build, during event scoring.
    @lru_cache(maxsize=2)
    def opportunities(motion):
        return attacks(t)

    @lru_cache(maxsize=32)
    def outcomes(at, motion):
        times = opportunities(motion)
        # 12030 rolls 400 per thousand. 13050 adds 100 before mastery 10275.
        weights = combo_distribution(times, at, round(duration * 1000), cap, .5)
        return [(100 - (100 - base) * (1 - count / 100), mass)
                for count, mass in enumerate(weights) if mass]
    penetration(host, lambda at, branch: outcomes(at, getattr(t, "motion", None)))
