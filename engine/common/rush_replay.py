"""Breakthrough normal waves. Battle milliseconds and horizontal millimetres."""
from collections import defaultdict, deque
from .damage import q_roll
from .skill_clock import STEP
from dataclasses import dataclass, replace

from ..data.rush_hp import STAGES, PATTERNS, AREAS, RUN_SPEED, BOSS_HP
from ..data.rush_hp import RUN_BUFFS, RUN_PASSIVES, WALK_LOCKS
from .factors import operation_value
from .mist import Mist
from .content import boss_stun_factor
from .chalice import Clock, ratio
from bisect import bisect_left
from heapq import heappush, heappop
from ..data.dashes import AREAS as FIELDS

SPAWN = 19000
END = 20000


@dataclass(frozen=True)
class Attack:
    at: int | None
    key: str
    damage: float
    cap: int
    area: tuple | None
    boss_damage: float = 0
    reserved: tuple = ()
    release: int | None = None
    per_metre: int = 0
    fixed: int = 0
    original: int | None = None
    field_start: int | None = None
    mark: tuple | None = None  # delay and damage relative to this primary
    observation: int | None = None  # ordinal within (scheduled impact, source)


def population(motion, stage):
    pattern, *values = STAGES[stage]
    hp = []
    for target in motion.slots:
        hp.append(values[int(PATTERNS[pattern][target.born // 1000])])
    return hp


def positions(motion, times):
    """Share tracks between counterfactuals. A faster wave can pass a slower one.  The rows are those of ``Motion.position`` per slot, sorted (``wave_memo.tracks`` remembers the wave positions
    of a geometry across replays: the same numbers, computed once)."""
    from .wave_memo import tracks
    return tracks(motion, times, SPAWN, END)


def movement_windows(model):
    """Fractional changes from base speed. Locked casts cancel all walking."""
    t = model.content.timeline
    bonus = sum(operation_value(value, model.sl.input_level(step), graph)
                for level, step, value, graph in RUN_PASSIVES[t.job] if model.level >= level) / 1000
    windows = [(0, 60000, bonus)] if bonus else []
    for skill, amount in RUN_BUFFS.items():
        windows.extend((a, b, amount) for a, b, _ in t.effects.get(("AttackSpeed", skill), ()))
    for cast in t.casts:
        if cast.skill not in WALK_LOCKS:
            continue
        start, end = cast.start, cast.release
        if getattr(t, "tick_clock", False):
            # Skill completion precedes the transform update. The next
            # reservation waits for the following tick, walking does not.
            end -= STEP
            if end <= start:
                continue
        # Cancel the base speed and each overlapping bonus for this cast.
        cancel = [(max(a, start), min(b, end), -p) for a, b, p in windows
                  if p > 0 and a < end and start < b]
        windows.append((start, end, -1))
        windows.extend(cancel)
    return windows


def walk(x, goal, start, end, motion, haste):
    """Travel toward the next impact position, reserving dash intervals."""
    def advance(a, b):
        boosted = sum(max(0, min(b, stop) - max(a, begin)) * p for begin, stop, p in haste)
        budget = RUN_SPEED * max(0, b - a + boosted) / 1000
        return max(x - budget, min(goal, x + budget))

    for at, duration, _, delta in motion.moves:
        a, b = max(start, at), min(end, at + duration)
        if b > a:
            x = advance(start, a) + delta * (b - a) / duration
            x = max(motion.bounds[0], min(x, motion.bounds[1]))
            start = b
    return advance(start, end)


def simulate(hp, tracks, wall, attacks, basic, extra=0, motion=None, haste=(), triggers=(), boss_hp=0, observed=None, bound=(), mist_spec=None, chalice=None, poison=None, scale=(1., 1.), jumpers=frozenset(), venom=None, pocket=None, weakness=None):
    """``scale`` = (normal, boss): every damage amount that reaches a normal monster / the boss is multiplied by it at the sink (``deal`` and the three boss decrements); (1, 1) is the plain replay.  The goal progress
    of ``goals.py`` is the inverse of the scale at which the baseline just reaches a goal."""
    nscale, bscale = scale
    boss_log = []                      # (ms, kind) of every damage line that reached the boss: the first contact and the count per kind are outcomes of the replay
    boss_left = boss_hp
    boss_death = None
    failed = False
    exit_at = motion.rush_exit_ms() if boss_hp and getattr(motion, "rush_ticks", False) else None
    remaining = list(hp)
    deaths = [None] * len(hp)
    escaped = set()
    totals = defaultdict(lambda: [0, 0, 0., 0.])
    last = origin = 0
    at_spawn = None
    by_time = defaultdict(list)
    launches = defaultdict(list)
    if pocket:
        from ..rotations.shadower import LanePocket
        pocket = LanePocket(pocket)
    selections = defaultdict(list)
    for hit in attacks:
        if observed is not None:
            counts = observed.setdefault((hit.at, hit.key), [])
            hit = replace(hit, observation=len(counts))
            counts.append(0)
        start = pocket.selection_time(hit.key, hit.at) if pocket else None
        if start is not None and start < hit.at:
            selections[start].append(replace(hit, release=start))
        elif hit.release is None:
            by_time[hit.at].append(hit)
        else:
            launches[hit.release].append(hit)
    rolls = defaultdict(list)
    locked = defaultdict(deque)
    shifted = {(h.at, h.key): [] for h in attacks if h.per_metre}
    for at, source, p, cooldown, effect in triggers:
        if (at, source) in shifted:
            shifted[at, source].append((source, p, cooldown, effect))
        else:
            rolls[at].append((source, p, cooldown, effect))
    # Repeated identical launches each have their own trigger attempt.
    # Project one rule per effect onto each new contact group.
    for pair, attempts in shifted.items():
        shifted[pair] = {rule[3].key: rule for rule in attempts}.values()
    clock = sorted(tracks)
    known = set(clock)

    def schedule(time):
        if time not in known:
            heappush(clock, time)
            known.add(time)

    for start in selections:
        schedule(start)
    cutoff = max(tracks, default=0)
    if venom:
        from .venom import LaneVenom
        venom = LaneVenom(*venom)
        venom.stop = min(cutoff, venom.stop)
        if venom.marking:
            period = venom.marking[0]
            for timer in range(period, venom.stop, period):
                schedule(timer)
    marks = set()

    def mark_hit(primary, slot):
        pair = primary.key, slot
        if pair not in marks:
            marks.add(pair)
            return
        marks.remove(pair)
        delay, ratio_to_primary = primary.mark
        arrival = at + delay
        if arrival >= cutoff:
            return
        schedule(arrival)
        by_time[arrival].append(Attack(arrival, primary.key, primary.damage * ratio_to_primary,
                                      1, None, primary.boss_damage * ratio_to_primary, ((slot, 1.),)))

    lane = None
    if poison is not None:
        from .poison import LanePoison, LIFE
        lane = LanePoison(poison)
        for seed in poison.seed_times:
            if seed < min(END, LIFE, motion.split, cutoff):
                schedule(seed)

    if weakness:
        rules, projected = weakness
        debuffs = {}

    def deal(slot, amount, share=1.):
        amount *= nscale
        if local_weakness:
            # The attack was priced at its nominal arrival. Re-evaluate the
            # victim at actual contact, then apply the child to this slot only.
            states = debuffs.get(slot)
            actual = 0.
            if states:
                for expiry, bonus in states.values():
                    if at < expiry:
                        actual += bonus
            if actual or base_pct != expected:
                amount *= (base_pct + actual) / expected
            if rule:
                bonus, duration, cap = rule
                if states is None:
                    states = debuffs[slot] = {}
                old_end, old = states.get(hit.key, (0, 0.))
                states[hit.key] = (at + duration, min(cap * bonus, bonus + (old if at < old_end else 0.)))
        if venom:
            amount *= venom.multiplier(hit.key, at, slot)
        if local and hit.key not in ("COMPANION", "ELEMENTAL_DRAIN"):
            amount *= lane.ratio(slot, at)
        useful = min(remaining[slot], amount)
        row[1] += share
        row[2] += useful
        row[3] += amount
        remaining[slot] -= useful
        if not remaining[slot]:
            deaths[slot] = at

    mist = Mist(*mist_spec) if mist_spec else None
    if mist:
        for start in mist.starts:
            if start < cutoff:
                schedule(start)
    while clock:
        at = heappop(clock)
        local = lane is not None and at < min(END, LIFE, motion.split)
        if mist and at > cutoff:
            break
        positions_at = tracks.get(at)
        if positions_at is None:
            positions_at = sorted((motion.position(t, at), t.slot) for t in motion.slots if t.born <= at)
        for x, i in positions_at:
            if x <= wall and remaining[i] > 0:
                escaped.add(i)
        if boss_left and at >= motion.split and (at >= exit_at if exit_at is not None else motion.target(at) <= wall):
            failed = True
        if venom and venom.marking and 0 < at < venom.stop and at % venom.marking[0] == 0:
            live = [(x, i) for x, i in positions_at if remaining[i] > 0 and i not in escaped]
            if boss_left and not failed and at >= motion.split:
                live.append((motion.target(at), -1))
                live.sort()
            center = walk(origin, live[0][0], last, at, motion, haste) if motion and live else origin
            venom.mark([i for x, i in live if abs(x - center) <= venom.marking[2]])
        if at == SPAWN:
            at_spawn = sum(v == 0 for v in remaining)
        if mist and at in mist.starts:
            live = [x for x, i in positions_at if remaining[i] > 0 and i not in escaped]
            if boss_left and at >= motion.split and not failed:
                goal = motion.target(at)
            elif live:
                goal = min(live[-1], live[0] + mist.radius)
            else:
                goal = origin
            origin = walk(origin, goal, last, at, motion, haste)
            last = at
            for _ in range(mist.starts.count(at)):
                mist.place(at, origin, schedule)
        if mist and at in mist.pending:
            live = [(x, i) for x, i in positions_at if remaining[i] > 0 and i not in escaped]
            boss_x = motion.target(at) if boss_left and at >= motion.split and not failed else None
            for arrival, targets in mist.fire(at, live, boss_x):
                if not targets or arrival >= cutoff:
                    continue
                normal = mist.damage(arrival, False) if any(i >= 0 for i in targets) else 0
                boss_value = mist.damage(arrival, True) if -1 in targets else 0
                by_time[arrival].append(Attack(arrival, mist.key, normal, len(targets), None,
                                               boss_value, tuple((i, 1.) for i in targets)))
                schedule(arrival)
        contacts = defaultdict(list)
        boss_contacts = [] if venom or pocket else None
        cursors = defaultdict(int)
        # Resolve direct contacts before same-frame triggered damage.
        def impacts():
            # Select before same-tick projectile contacts. Damage is priced at fire.
            yield from selections.get(at, ())
            yield from by_time[at]
            yield from launches[at]
            for source, p, cooldown, effect in rolls[at]:
                idx = cursors[source, effect.key]
                cursors[source, effect.key] += 1
                victims = contacts[source][idx] if idx < len(contacts[source]) else ()
                count = len(victims)
                if cooldown is None:
                    # Independent rolls, no shared lock. Preserve the original
                    # victims so a kill before impact cannot redirect the hit.
                    if count and effect.at < END:
                        proc = replace(effect, reserved=tuple((i, p) for i in victims))
                        schedule(effect.at)
                        by_time[effect.at].append(proc)
                    continue
                queue = locked[effect.key]
                while queue and queue[0][0] <= at:
                    queue.popleft()
                chance = q_roll(p, count) * max(0, 1 - sum(v for _, v in queue))
                if not chance:
                    continue
                queue.append((at + cooldown, chance))
                if effect.at is None or effect.at >= END:
                    continue
                proc = Attack(effect.at, effect.key, effect.damage * chance, effect.cap, effect.area)
                if effect.key in bound:
                    # Conditional first success in priority order. A dead
                    # trigger target still consumed its share of cooldown.
                    total = q_roll(p, count)
                    shares = tuple((i, p * (1-p)**j / total) for j, i in enumerate(victims))
                    proc = replace(proc, reserved=shares)
                if effect.at == at:
                    yield proc
                else:
                    schedule(effect.at)
                    by_time[effect.at].append(proc)

            if pocket:
                for source in pocket.sources:
                    for victims in contacts.get(source, ()):
                        pocket.contact(at, len(victims))
                for source in boss_contacts:
                    if source in pocket.sources:
                        pocket.contact(at, 1)
            if venom:
                for source in boss_contacts:
                    contacts[source].append((-1,))
                for key, damage, victims in venom.contacts(at, contacts, schedule):
                    boss_value = venom.boss_damage(key, at) if venom.boss_damage and at >= motion.split else 0.
                    yield Attack(at, key, damage, 1, None, boss_value, reserved=victims)

        measurements = []
        for hit in impacts():
            local_weakness = weakness and hit.key != "COMPANION" and at < SPAWN
            if local_weakness:
                nominal = hit.at if hit.original is None else hit.original
                base_pct, expected = projected.get((hit.key, nominal), (100, 100))
                rule = rules.get(hit.key)
            if pocket and hit.key == pocket.finisher_key and at in pocket.finishers:
                factor = pocket.finisher_ratio(at)
                hit = replace(hit, damage=hit.damage * factor, boss_damage=hit.boss_damage * factor)
            primary = hit  # delayed hits get their own Chalice adjustment
            if chalice and hit.release is None:
                proc, effects, summon = chalice
                ally = hit.key == "COMPANION"
                probability = proc.chance(summon if ally else at)
                hit = replace(hit, damage=hit.damage * ratio(effects, False, probability, ally),
                              boss_damage=hit.boss_damage * ratio(effects, True, probability, ally))
            selecting = hit.release is not None and pocket and pocket.selection_time(hit.key, hit.at) == at
            if venom and hit.boss_damage and not selecting:
                hit = replace(hit, boss_damage=hit.boss_damage * venom.multiplier(hit.key, at, -1))
            launching = hit.release is not None
            if not launching:
                if hit.observation is not None:
                    # One launch can split into several arrival groups. Keep its
                    # ordinal even when another launch lands at the same time.
                    nominal = hit.at if hit.original is None else hit.original
                    measurements.append((nominal, hit.key, hit.observation, len(contacts[hit.key])))
                contacts[hit.key].append(())
            cap = hit.cap + (extra if hit.key == basic else 0)
            row = totals[hit.key]
            if hit.damage and hit.original is None:
                row[0] += 1
            live = [(x, i) for x, i in positions_at if remaining[i] > 0 and i not in escaped]
            if hit.reserved:
                landed = []
                for i, share in hit.reserved:
                    if i == -1:
                        if boss_left and not failed:
                            boss_left = max(0, boss_left - hit.boss_damage * bscale * share)
                            direct = pocket and (hit.key, at) in pocket.spends
                            boss_log.append((at, "attack" if direct else "field"))
                            if not boss_left:
                                boss_death = at
                        continue
                    if remaining[i] <= 0 or i in escaped:
                        continue
                    if primary.mark:
                        mark_hit(primary, i)
                    landed.append(i)
                    deal(i, hit.damage * share, share)
                contacts[hit.key][-1] = tuple(landed)
                continue
            if hit.field_start is not None and mist:
                # A persistent tick cannot move the player or recenter its field.
                field = next((f for f in mist.fields if f.start == hit.field_start), None)
                if field is None:
                    continue
                live = [(x, i) for x, i in live if field.contains(x)]
                if hit.boss_damage and boss_left and not failed and field.contains(motion.target(at)):
                    boss_left = max(0, boss_left - hit.boss_damage * bscale)
                    boss_log.append((at, "field"))
                    if not boss_left:
                        boss_death = at
                    cap -= 1
                contacts[hit.key][-1] = tuple(i for _, i in live[:max(0, cap)])
                for i in contacts[hit.key][-1]:
                    deal(i, hit.damage)
                continue
            # SURVIVORS FIRST (owner, 2026-12-24): after the boss spawns the player keeps the strategy he had on the pack - aim at the leader (the monster closest to the exit), step into the pack for a
            # two-sided area - and an ordinary attack reaches the boss only when its area covers him: the first boss contact is an OUTCOME of how fast the normals ahead of him die.  A STUN skill
            # is the exception: the player appears at the boss, hits him and the normals around him, and is back at once (no walking, ``origin`` unchanged).  Companions never walk: they hit the line.
            boss_live = boss_left > 0 and hit.boss_damage > 0 and not failed
            if selecting and boss_live and at < motion.split:
                boss_live = False
            anchor = motion.target(at) if boss_live else None
            jump = boss_live and hit.key in jumpers
            if not jump:
                goal = live[0][0] if live else (anchor if boss_live else origin)
                if live and hit.area:
                    front, rear = hit.area
                    if rear and front == rear:
                        goal += min(rear, live[-1][0] - goal)
                if motion and hit.key != "COMPANION":
                    origin = walk(origin, goal, last, at, motion, haste)
                    last = at
                elif not motion and at < SPAWN and hit.area:
                    origin = goal
            if cap <= 0 or (not live and not boss_live):
                continue
            if jump:
                # the instant jump: the boss plus the normals around him (the nearest first) when the skill's area is known, the boss alone when it is not
                boss_left = max(0, boss_left - hit.boss_damage * bscale)
                if venom or pocket:
                    boss_contacts.append(hit.key)
                boss_log.append((at, "stun"))
                if not boss_left:
                    boss_death = at
                if hit.area and hit.damage and cap > 1:
                    front, rear = hit.area
                    toward = [(x, i) for x, i in live if anchor - front - 1e-8 <= x <= anchor + rear + 1e-8]       # facing the exit (lower x)
                    away = [(x, i) for x, i in live if anchor - rear - 1e-8 <= x <= anchor + front + 1e-8]
                    around = sorted(toward if len(toward) >= len(away) else away, key=lambda v: (abs(v[0] - anchor), v[0]))[:cap - 1]
                    contacts[hit.key][-1] = tuple(i for _, i in around)
                    for _, i in around:
                        deal(i, hit.damage)
                continue
            if hit.area:
                front, rear = hit.area
                lead = live[0][0] if live else anchor
                if motion and lead < origin:
                    front, rear = rear, front
                live = [(x, i) for x, i in live if origin - rear - 1e-8 <= x <= origin + front + 1e-8]
            if selecting:
                if boss_live and origin - rear <= anchor <= origin + front:
                    live = sorted(live + [(anchor, -1)])
                shares = pocket.shares(hit.key, hit.at)
                victims = tuple((i, p) for (_, i), p in zip(live, shares) if p > 0)
                if victims:
                    by_time[hit.at].append(replace(primary, release=None, reserved=victims,
                                                   original=hit.at))
                    schedule(hit.at)
                continue
            if pocket and (hit.key, at) in pocket.spends:
                shares = pocket.shares(hit.key, at)
                if boss_live and origin - rear <= anchor <= origin + front:
                    live = sorted(live + [(anchor, -1)])
                for (_, slot), share in zip(live, shares):
                    if share <= 0:
                        break
                    if slot == -1:
                        boss_left = max(0., boss_left - hit.boss_damage * share * bscale)
                        boss_log.append((at, "attack"))
                        if not boss_left:
                            boss_death = at
                    else:
                        deal(slot, hit.damage * share, share)
                continue
            if launching:
                groups = defaultdict(list)
                for x, i in live[:cap]:
                    arrival = hit.at
                    if hit.per_metre:
                        arrival = at + hit.fixed + int(abs(x-origin) * hit.per_metre / 1000)
                    if at <= arrival < END:
                        groups[arrival].append((i, 1.))
                for arrival, victims in groups.items():
                    child = replace(hit, at=arrival, release=None, reserved=tuple(victims), original=hit.at)
                    if arrival == at:
                        launches[at].append(child)
                    else:
                        schedule(arrival)
                        by_time[arrival].append(child)
                    for source, p, cooldown, effect in shifted.get((hit.at, hit.key), ()):
                        when = None if effect.at is None else arrival + effect.at - hit.at
                        rolls[arrival].append((source, p, cooldown, replace(effect, at=when)))
                continue
            if boss_live:
                # the boss is one more unit of the line, ordered by position: he takes a slot of the cap only when his place in the line is within it.  He is in reach when a known area covers him
                # (a symmetric or one-sided area as the player faces it), and - an area that is not known - only when no normal is ahead of him
                if hit.area:
                    boss_in = origin - rear - 1e-8 <= anchor <= origin + front + 1e-8
                else:
                    boss_in = not live or live[0][0] >= anchor
                if boss_in:
                    place = bisect_left([x for x, _ in live], anchor)
                    if place < cap:
                        if primary.mark:
                            mark_hit(primary, -1)
                        boss_left = max(0, boss_left - hit.boss_damage * bscale)
                        if venom or pocket:
                            boss_contacts.append(hit.key)
                        boss_log.append((at, "ally" if hit.key == "COMPANION" else "attack"))
                        if not boss_left:
                            boss_death = at
                        cap -= 1
            if not hit.damage:
                continue
            contacts[hit.key][-1] = tuple(i for _, i in live[:cap])
            for _, i in live[:cap]:
                if primary.mark:
                    mark_hit(primary, i)
                deal(i, hit.damage)
        if local:
            # Same-frame damage reads pre-hit stacks. Apply successful contacts
            # before seeding empty targets on a coincident Poison Region tick.
            for key, groups in contacts.items():
                if key in lane.sources:
                    for group in groups:
                        for slot in group:
                            lane.apply(slot)
            if at in poison.seed_times:
                for _, slot in positions_at:
                    if remaining[slot] > 0 and slot not in escaped:
                        lane.apply(slot, seed=True)
        if chalice:
            chalice[0].kills.extend(at for _, i in positions_at if deaths[i] == at)
        if mist:
            fallen = [x for x, i in positions_at if deaths[i] == at]
            if boss_death == at:
                fallen.append(motion.target(at))
            if fallen:
                mist.deaths(at, fallen, schedule)
        if observed is not None:
            for nominal, key, ordinal, index in measurements:
                observed[nominal, key][ordinal] += len(contacts[key][index])
    outcome = {}
    if boss_hp:
        cleared = boss_death is not None and not any(remaining) and not failed
        outcome = dict(boss_fraction=1 - boss_left / boss_hp, boss_death_ms=boss_death,
                       cleared=cleared, clear_ms=max(boss_death, *deaths) if cleared else None,
                       killed=len(hp) - deaths.count(None), escaped=len(escaped),
                       normal_fraction=1 - sum(remaining) / sum(hp),
                       boss_first_ms=boss_log[0][0] if boss_log else None,
                       boss_hits={kind: sum(k == kind for _, k in boss_log) for kind in ("attack", "stun", "ally", "field")})
    return dict(outcome=outcome, killed=sum(v == 0 for v in remaining), escaped=len(escaped),
                killed_at_spawn=at_spawn, removed_fraction=1 - sum(remaining) / sum(hp),
                deaths_ms=deaths, escaped_slots=sorted(escaped), rows=dict(totals))


CLEAR_TIE_MS = 250     # owner decision 2026-12-24: plans that clear within this many ms of the earliest clear are tied and the weighted objective decides.  One basic attack lasts about 0.6 s, so the margin is a choice


def fastest_clear(plans, evaluate, weight=None):
    """Prefer fast clears. If only one objective is met, improve the other.  ``weight`` = the character's normal-monster goal weight (``goals.py``): when NO plan clears and neither goal is met, the plans are
    ranked by the need-weighted goal progress ``sum_k w_k min(1.2, p_k)`` (owner 2026-12-23; the progresses come from the lazy ``r["progress"]()`` of ``evaluate``'s results) instead of the fixed-order
    tuple; ``None`` (or results without progress) keeps the tuple."""
    winner = plans[0]
    results = [(plan, evaluate(plan)) for plan in dict.fromkeys(plans)]
    clears = [(plan, r) for plan, r in results if r and r["cleared"]]
    if clears:
        # Clears within CLEAR_TIE_MS of the earliest one are a TIE (owner 2026-12-24: a few milliseconds are noise in an expected-damage replay, "a clear is not a probability"); the weighted
        # objective decides among them (the lazy ``r["objective"]()`` of ``evaluate``'s results; the earlier candidate keeps an equal objective).  A clearly faster clear still wins; results without
        # an objective keep the plain earliest clear.
        earliest = min(r["clear_ms"] for _, r in clears)
        tied = [(plan, r) for plan, r in clears if r["clear_ms"] <= earliest + CLEAR_TIE_MS]
        if len(tied) > 1 and all(callable(r.get("objective")) for _, r in tied):
            scores = [r["objective"]() for _, r in tied]
            return tied[max(range(len(tied)), key=lambda i: (scores[i], -i))][0]
        return min(tied, key=lambda pair: pair[1]["clear_ms"])[0]
    first = results[0][1]
    if not first:
        return winner
    if first["boss_death_ms"] is not None:
        # All eligible candidates kill the boss. Rank by normals, without
        # granting an advantage for overkill on an already dead boss.
        winners = [(plan, r) for plan, r in results if r and r["boss_death_ms"] is not None]
        return max(winners, key=lambda item: (item[1]["killed"], -item[1]["escaped"],
                                               item[1]["normal_fraction"]))[0]
    if first["normal_fraction"] == 1 and not first["escaped"]:
        winners = [(plan, r) for plan, r in results if r and r["normal_fraction"] == 1 and not r["escaped"]]
        return max(winners, key=lambda item: item[1]["boss_fraction"])[0]
    # Neither objective is met. Avoid trading pack survival for boss damage
    # (or vice versa) just because one candidate scores higher on weighted DPS.
    def progress(r):
        return r["killed"], -r["escaped"], r["normal_fraction"], r["boss_fraction"]
    if weight is not None and all(r and "progress" in r for _, r in results):
        from .goals import need_weighted_progress
        scored = [(plan, r, r["progress"]()) for plan, r in results]
        if all(p is not None for _, _, p in scored):
            scores = [need_weighted_progress(weight, *p) for _, _, p in scored]
            if max(scores) - min(scores) > 1e-9:          # (all plans equally far - a stage out of reach of every one of them - the fixed-order tuple below decides, as before)
                return scored[max(range(len(scored)), key=lambda i: (scores[i], -i))][0]          # (the earlier candidate keeps a tie)
    if all(k in first for k in ("killed", "escaped", "normal_fraction", "boss_fraction")):
        eligible = [(plan, r) for plan, r in results if r and
                    all(a >= b for a, b in zip(progress(r), progress(first)))]
        return max(eligible, key=lambda item: progress(item[1]))[0]
    return winner


def compact_opener(run):
    """Try the class opener at this preset's speed, then restore normal priority."""
    plain = run(())
    order = getattr(plain, "RUSH_OPENER", ())
    if not order:
        return ()
    available = tuple(dict.fromkeys(c.skill for c in plain.content.timeline.casts if not c.basic))
    if not set(order).issubset(available):
        return ()
    floors = []
    earliest = 0
    for index, skill in enumerate(order):
        if earliest:
            floors.append((skill, 0, earliest, "opening sequence"))
        # Block competing first casts only while measuring this prefix.
        pending = tuple(s for s in available if s not in order[:index + 1])
        trial = tuple(floors) + tuple((s, 0, 10000) for s in pending)
        casts = run(trial).content.timeline.casts
        if tuple(c.skill for c in casts[:index + 1]) != order[:index + 1]:
            return ()
        earliest = casts[index].start + 1
    plan = tuple(floors) + tuple((s, 0, earliest, "opening sequence") for s in pending)
    casts = run(plan).content.timeline.casts
    return plan if tuple(c.skill for c in casts[:len(order)]) == order else ()


def opener_with_holds(run, opening, plan):
    """Preserve later optimized floors without delaying any setup cast."""
    if not opening or not plan:
        return ()
    order = run(()).RUSH_OPENER
    merged = list(opening)
    floors = {e[0]: e[2] for e in opening}
    for entry in plan:
        if not isinstance(entry, (tuple, list)) or len(entry) < 3 or not isinstance(entry[0], int):
            continue
        skill, number, at = entry[:3]
        if number or (skill not in order and at > floors.get(skill, 0)):
            merged.append(tuple(entry))
    candidate = tuple(merged)
    casts = run(candidate).content.timeline.casts
    return candidate if tuple(c.skill for c in casts[:len(order)]) == order else ()


def choose_clear(build, inputs, plans):
    """Replay only finalists."""
    from .goals import RANK_P_MIN, RANK_TOL, coerce, progress
    from .placement import objective
    goal = coerce(inputs.get("_goal"))
    plain = []

    def reference():
        """Branch totals of the plain rotation at the caller's inputs: the one reference every plan is scored against (``placement.objective``)."""
        if not plain:
            from .placement import branch_totals
            params = dict(inputs, timeline_hold=(), _no_sweet_spot=True)
            params.pop("_probe", None)
            plain.append(branch_totals(build(params)))
        return plain[0]

    def evaluate(plan):
        params = dict(inputs, timeline_hold=plan, _no_sweet_spot=True)
        params.pop("_probe", None)
        model = build(params)
        if hasattr(model, "pack_samples"):
            out = report(model, outcome_only=True)
            if out is not None:
                out["objective"] = lambda: objective(model, reference())               # (lazy: only the plans that clear within CLEAR_TIE_MS of each other are scored by it)
                if goal is not None:
                    out["progress"] = lambda: progress(model, RANK_TOL, RANK_P_MIN)       # (lazy: only a field of plans that clear nothing is ranked by it)
            return out

    return fastest_clear(plans, evaluate, None if goal is None else goal.weight)


def report(model, outcome_only=False, clock_only=False, scale=(1., 1.)):
    stage = model.content.chapter, model.content.stage
    motion = model.content.timeline.motion
    if stage not in STAGES or not motion or not motion.bounds or len(motion.slots) != 57:
        return None
    hp = population(motion, stage)
    basic = model.DATA.DPS_ROW_ORDER[0]
    # the player's own stun SKILLS (the engine's stun machinery: ``timeline.stuns`` id -> row key, only the ones that are cast - a periodic stun proc is not a skill the player can jump with): the rows whose
    # boss-phase impacts are the instant jump to the boss
    stuns = getattr(model.content.timeline, "stuns", None) or {}
    stun_keys = (frozenset(e["key"] for e in getattr(model.DATA, "PLAYER_STUN", ()) if e.get("typ") == "cast" and e["id"] in stuns)
                 if boss_stun_factor(model.content_type, model.content.resist_ignore) > 0 else frozenset())
    attacks, missing, fallback, triggers = [], [], [], []
    conditional = {}
    venom_spec = getattr(model, "pack_venom", None)
    venom_units, boss_venom_units = {}, {}
    pocket, spend_mass = getattr(model, "pack_spends", (None, {}))
    forecasts = getattr(model, "pack_marks", {})
    releases = {pair: deque(values) for pair, values in model.pack_launches.items()}
    actions = {a["id"]: a["name"] for a in model.content.timeline.actions}
    mist_spec = getattr(model, "pack_mist", None)
    eruption = Mist.key if mist_spec else None
    for key, (_, normal) in getattr(model, "_rush_rows", model.event_rows).items():
        if key == eruption:
            continue
        if normal <= 0:
            continue
        skill, hits = model.pack_samples.get(key, (None, ()))
        weight = sum(w for at, w in hits)
        cap = model.row_targets.get(key, 0)
        priced = model.fight.cap_targets(cap)
        if not weight or not priced:
            missing.append(model.DATA.SKILL_NAMES[key])
            continue
        # Reverse the ledger's target multiplication and phase averaging.
        # Preserve the impact weights, including partial proc probability.
        unit = normal * motion.split / (1000 * priced * weight)
        if venom_spec and key in ("VENOM", "TOXIC_VENOM", "MARK_OF_ASSASSIN"):
            venom_units[key] = unit
            continue
        area = AREAS.get(skill)
        if key in getattr(model, "periodic_counts", {}):
            area = FIELDS.get(skill, ())[:2] or None
        if pocket and any((key, at) in spend_mass for at, _ in hits):
            area = (4000, 4000)
        if not area:
            fallback.append(key)
        if key in model.pack_conditional:
            conditional[key] = unit, int(cap), area
        if key in model.pack_triggers:
            for at, source, p, cooldown, arrival, w, _ in model.pack_triggers[key]:
                if at < END:
                    triggers.append((at, source, p, cooldown, Attack(arrival, key, unit*w, int(cap), area)))
            continue
        for at, w in hits:
            if 0 <= at < END and w > 0:
                mark = forecasts.get((key, at))
                if mark is False:
                    continue
                queue = releases.get((key, at))
                release, fixed, delay = queue.popleft() if queue else (None, 0, 0)
                w /= spend_mass.get((key, at), 1.)
                attacks.append(Attack(at, key, unit * w, int(cap), area,
                                      release=release, per_metre=delay, fixed=fixed, mark=mark))
    ally = "COMPANION"
    for at, value, limit, _ in getattr(model, "pack_ally", ()):
        if 0 <= at < END:
            attacks.append(Attack(at, ally, value, limit, None))
    if getattr(model, "pack_ally", None):
        fallback.append(ally)
    times = {h.at for h in attacks} | {h.release for h in attacks if h.release is not None}
    for at, _, _, _, hit in triggers:
        times.add(at)
        if hit.at is not None and hit.at < END:
            times.add(hit.at)
    end = min(60000, model.event_info["end_ms"])
    duration = model.fight_duration - motion.split / 1000
    for key, (samples, (boss, _)) in getattr(model, "_rush_impacts", model.impact_samples).items():
        if key == eruption or boss <= 0:
            continue
        impacts = [(at, w) for at, w in samples if at >= motion.split and w > 0]
        if not impacts:
            continue
        unit = boss * duration / sum(w for _, w in impacts)
        if key in venom_units:
            boss_venom_units[key] = unit
            continue
        skill = model.pack_samples.get(key, (None,))[0]
        area = AREAS.get(skill)
        if key in getattr(model, "periodic_counts", {}):
            area = FIELDS.get(skill, ())[:2] or None
        cap = max(1, int(model.row_targets.get(key, 1)))
        _, _, _, b, n = model.ledger.pairs.get(key, (0, 0, False, 0, 0))
        splash = unit * n / (b * model.fight.cap_targets(cap)) if b else 0          # (the normals' share of a boss-phase impact: survivors are hit first, so a row whose area is unknown takes the first ``cap`` of the line too)
        for at, w in impacts:
            mark = forecasts.get((key, at))
            if at < end and mark is not False:
                if (key, at) in spend_mass:
                    w /= spend_mass[key, at]
                    area = (4000, 4000)
                attacks.append(Attack(at, key, splash*w, cap, area, unit*w, mark=mark))
    # The companion keeps hitting the line in the boss phase too (owner, 2026-12-24): each of its contacts carries the damage per normal target AND the boss damage, matched by (time, row) from
    # the two phase ledgers of the companion model; the boss is hit only when no normal is ahead of him (its attack area is not known)
    sides = defaultdict(list)
    for at, value, limit, row in getattr(model, "boss_ally_n", ()):
        sides[at, row].append((value, limit))
    for at, value, _, row in getattr(model, "boss_ally", ()):
        if motion.split <= at < end:
            normal, limit = sides[at, row].pop(0) if sides[at, row] else (0, 1)
            attacks.append(Attack(at, ally, normal, limit, None, value))
    for (at, row), rest in sides.items():
        for normal, limit in rest:
            if motion.split <= at < end:
                attacks.append(Attack(at, ally, normal, limit, None))
    if mist_spec and getattr(model, "rush_fields", None):
        anchors = {k: deque(v) for k, v in model.rush_fields.items()}
        for index, hit in enumerate(attacks):
            starts = anchors.get((hit.key, hit.at))
            if starts:
                attacks[index] = replace(hit, field_start=starts.popleft())
    lane_venom = None
    if venom_units:
        sources, chance, lifetime, toxic, stop, weight_at, marking = venom_spec
        if "VENOM" not in venom_units:
            chance = 0.
        if "MARK_OF_ASSASSIN" not in venom_units:
            marking = None
        def venom_damage(key, at):
            return venom_units.get(key, 0.) * weight_at(at, key)
        def boss_venom_damage(key, at):
            return boss_venom_units.get(key, 0.) * weight_at(at, key)
        # Remove the always-on portion already priced in each branch.
        weakness, boss_weakness = {}, {}
        if model.venom_weakness:
            base = 100 + model.normal_damage + model.art_normal_damage + model.monster_dmg_bonus + model.art_enemy_taken
            boss_base = 100 + model.boss_damage + model.art_boss_damage + model.monster_dmg_bonus + model.art_enemy_taken
            boss_weakness[None] = model.venom_weakness / boss_base
            weakness[None] = model.venom_weakness / base
            for key, skill in model.skills.items():
                if skill.get("mastery_boss"):
                    boss_weakness[key] = model.venom_weakness / (boss_base + skill["mastery_boss"])
                if skill.get("mastery_normal"):
                    weakness[key] = model.venom_weakness / (base + skill["mastery_normal"])
        lane_venom = (sources, chance, lifetime, toxic if "TOXIC_VENOM" in venom_units else 0.,
                      end, venom_damage, marking, weakness, boss_venom_damage, boss_weakness)
    tracks = positions(motion, times | {h.at for h in attacks} | {end})
    opening = {at: rows for at, rows in tracks.items() if at <= END}
    windows = movement_windows(model)
    def run(extra):
        def replay(frames, hits, observed=None):
            chalice = None
            if model.art_effects.chalice_full:
                summon = round((model.companion_result or {}).get("s", 0) * 1000)
                chalice = Clock(model.fight.bdi), model.art_effects, summon
            result = simulate(hp, frames, motion.bounds[0], hits, basic, extra, motion,
                            windows, triggers, BOSS_HP[stage], observed, model.pack_bound, mist_spec, chalice,
                            getattr(model, "pack_poison", None), scale, stun_keys, lane_venom, pocket, getattr(model, "pack_weakness", None))
            return chalice[0] if clock_only else result
        hits = attacks
        frames = tracks
        if conditional:
            from .passive import revised_hits
            observed = {}
            replay(opening, [h for h in attacks if h.at < END], observed)
            hits = [h for h in attacks if h.key not in conditional or h.boss_damage]
            for key, samples in revised_hits(model, observed):
                if key not in conditional:
                    continue
                unit, cap, area = conditional[key]
                hits.extend(Attack(at, key, unit*w, cap, area) for at, w in samples if w and at < END)
            added = {h.at for h in hits} - tracks.keys()
            if added:
                frames = tracks | positions(motion, added)
        if clock_only:
            return replay(frames, hits)
        if outcome_only:
            return replay(frames, hits)["outcome"]
        result = replay({at: v for at, v in frames.items() if at <= END}, [h for h in hits if h.at < END])
        result["outcome"] = replay(frames, hits)["outcome"]
        return result
    if outcome_only or clock_only:
        return run(0)
    current, plus = run(0), run(1)
    basic_hits = current["rows"].get(basic, [0, 0])[1]
    rows = []
    for key, (events, hits, useful, raw) in current.pop("rows").items():
        if not events:
            continue
        if key == ally:
            name = model.companion_choice + " (companion)"
        elif key == basic:
            name = actions.get(model.pack_samples.get(key, (None,))[0], model.DATA.SKILL_NAMES[key])
        else:
            name = model.DATA.SKILL_NAMES[key]
        rows.append(dict(key=key, name=name, events=events, hits=hits, mean_targets=hits / events,
                         useful_damage=useful, raw_damage=raw, hp_fraction=useful / sum(hp),
                         area_known=key not in fallback))
    return dict(**current, spawned=len(hp), rows=rows, omitted=missing,
                basic_hits=basic_hits, spawn_ms=SPAWN,
                plus_one=dict(outcome=plus["outcome"], killed=plus["killed"], killed_at_spawn=plus["killed_at_spawn"],
                              escaped=plus["escaped"], basic_hits=plus["rows"].get(basic, [0, 0])[1],
                              removed_fraction=plus["removed_fraction"]))
