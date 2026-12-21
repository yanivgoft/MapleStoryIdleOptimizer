"""Explicit Old Music Box placement pass, after the ordinary rotation search."""
from . import placement as P


def targets(box, end):
    """First possible, central and fully active times of each rising window."""
    for start in box.starts:
        for at in sorted({start - box.spread, start, start + box.spread}):
            if 0 < at < end:
                yield at


def attack_plans(search, entries, at, reason):
    for action in P.movable(search.t.actions):
        skill = action["id"]
        casts = search.casts_of.get(skill, ())

        # Move the last cast whose first hit precedes the target. Do not
        # remove a different cast's floor, or change the skill order.
        for j in reversed(range(len(casts))):
            cast = casts[j]
            lead = (search.lead(skill, j, cast) if skill in search.owned
                    else (cast.events[0] - cast.start if cast.events else 0))
            floor = at - lead
            if floor <= casts[j].start:
                continue
            yield P.merge(entries, (skill, j, floor, reason))
            break


def burst(search, at, reason):
    """Delay all eligible attacks together. The rotation still fills time
    with basics and resolves actual action locks, cooldowns and MP costs.
    """
    return tuple((a["id"], 0, at, reason) for a in P.movable(search.t.actions)
                 if search.casts_of.get(a["id"]) and search.casts_of[a["id"]][0].start < at)


def overlaps(model):
    """Other effect starts during Music Box, plus names for shared starts.
    Keep the likeliest Peach timing within each five-second cluster.
    """
    box = model.art_pre.music_box
    info = model.event_info
    end = info["end_ms"]
    intervals = [(round(a * 1000), round(b * 1000), "knockdown") for a, b in info["down_windows"]]
    if model.art_pre.hex_v:
        intervals.extend((at, end, "Hexagon Necklace") for at in (20000, 40000, 60000))
    chosen = []
    for at, chance in sorted(info.get("peach", {}).get("dispels", ()), key=lambda r: -r[1]):
        if chance and all(abs(at - t) >= 5000 for t in chosen):
            chosen.append(at)
            intervals.append((at, at + 5000, "Peach Weakness"))
    boundaries = set(targets(box, end))
    boundaries.update(a for a, _, _ in intervals if 0 < a < end and box.mean + box.delta(a) > 1e-9)
    return {at: ", ".join(dict.fromkeys(name for a, b, name in intervals if a <= at < b))
            for at in sorted(boundaries)}


def improve(run, ref, state, trace):
    entries, base, best = state[:3]
    box = base.art_pre.music_box
    if not box or not box.starts or not box.bonus:
        return entries, base
    # A skill already held for a later KO must still get to try the opening.
    search = P.search_of(run(()), ref)
    # Different release floors often land on exactly the same action tick.
    seen = set()
    incumbent = tuple((c.skill, c.start) for c in base.content.timeline.casts)

    pending = {}

    def propose(candidate, label):
        starts = {}
        for c in search.casts_under(candidate):
            starts.setdefault(c.skill, []).append(c.start)
        signature = tuple((skill, tuple(times)) for skill, times in starts.items())
        if signature not in pending:
            # Missing attacks lose all their hits, including the final cast.
            estimate = search.gain({k: starts.get(k, []) for k in search.casts_of})
            pending[signature] = estimate, candidate, label

    def flush(limit):
        for _, plan, reason in sorted(pending.values(), key=lambda row: -row[0]):
            if len(seen) >= limit:
                break
            evaluate(plan, reason)
        pending.clear()

    def evaluate(candidate, label):
        nonlocal entries, base, best
        if len(seen) >= P.MUSIC_BUILDS:
            return
        signature = tuple((c.skill, c.start) for c in search.casts_under(candidate))
        if signature == incumbent or signature in seen:
            return
        seen.add(signature)
        model = run(candidate)
        score = P.objective(model, ref)
        if trace is not None:
            trace.append(((label,), 0., score / best - 1, model.total_dps / base.total_dps - 1))
        if score > best * (1 + P.MIN_GAIN):
            entries, base, best = candidate, model, score

    windows = overlaps(state[1])
    times = list(targets(box, search.end))
    for at in times:
        if at > box.starts[0] + box.spread:
            break
        label = f"opening burst for Old Music Box at {at / 1000:g} s"
        opening = burst(search, at, label)
        if len(opening) > 1:
            propose(opening, label)
    for at in times:
        label = f"Old Music Box at {at / 1000:g} s" + (f" with {windows[at]}" if windows.get(at) else "")
        for candidate in attack_plans(search, state[0], at, label):
            propose(candidate, label)
        if at > box.starts[0] + box.spread:
            group = state[0]
            for candidate in attack_plans(search, (), at, "coordinated burst for " + label):
                group = P.merge(group, candidate[-1])
            if group != state[0]:
                propose(group, label)
    # Reserve a quarter for overlaps, filling spare slots from the first pass.
    first = pending.copy()
    flush(P.MUSIC_BUILDS * 3 // 4)
    # Compare combined windows against the best schedule found so far.
    # Rebuild each candidate: delaying a hit can also change Peach itself.
    combined = P.search_of(base, ref)
    anchor = entries
    groups = []
    for at, effects in overlaps(base).items():
        if at in times or not effects:
            continue
        label = f"Old Music Box with {effects} at {at / 1000:g} s"
        plans = list(attack_plans(combined, anchor, at, label))
        group = anchor
        for candidate in plans:
            group = P.merge(group, candidate[-1])
        if plans:
            groups.append((label, [group] + plans))
    # Round robin gives each window a chance before individual refinements.
    for i in range(max((len(plans) for _, plans in groups), default=0)):
        for label, plans in groups:
            if i < len(plans):
                propose(plans[i], label)
    flush(P.MUSIC_BUILDS)
    pending.update(first)
    flush(P.MUSIC_BUILDS)
    return entries, base


def summon(run, ref, entries, base, trace):
    """Compare full builds so snapshot gains pay for lost time and effects."""
    from .companion import EARLIEST_SUMMON
    from .timeline import MUSIC_SUMMON
    t = base.content.timeline
    if t.summon or not base.companion_result or base.companion_choice == "None" or base.companion_level < 1:
        return entries
    box = base.art_pre.music_box
    best, winner = P.objective(base, ref), entries
    current = round(base.companion_result["s"] * 1000)
    earliest = round(EARLIEST_SUMMON * 1000)
    moments = [*targets(box, t.duration), *overlaps(base)]
    # A leader buff can come online after the Music Box rise. Try its
    # actual start while the box is live, within the same build budget.
    buffs = (getattr(base, "comp_host", None) or {}).get("linked_buffs", {})
    moments.extend(sorted({at for buff in buffs.values() for at in buff.starts
                           if earliest <= at < t.duration and box.mean + box.delta(at) > 1e-9}))
    feasible = dict.fromkeys(max(earliest, at) for at in moments)
    feasible.pop(current, None)
    best_at = current

    def candidates():
        times = list(feasible)
        # Reserve two probes for the winning window after testing the rises
        # and major overlaps. Fall back to later starts if probes are invalid.
        limit = max(0, P.MUSIC_SUMMON_BUILDS - 2)
        yield from times[:limit]
        center = best_at
        for offset in (1000, 2000):
            at = center + offset
            if (earliest <= at < t.duration and at != current and at not in feasible
                    and box.mean + box.delta(at) > 1e-9):
                yield at
        yield from times[limit:]

    from itertools import islice
    for at in islice(candidates(), P.MUSIC_SUMMON_BUILDS):
        candidate = entries + ((MUSIC_SUMMON, 0, at),)
        m = run(candidate)
        score = P.objective(m, ref)
        if trace is not None:
            trace.append((("Old Music Box summon", at), 0., score / best - 1, m.total_dps / base.total_dps - 1))
        if score > best * (1 + P.MIN_GAIN):
            best, winner, best_at = score, candidate, at
    return winner


def contacts(run, ref, entries, base, trace):
    """Compare the uptime plan with skipping one voluntary trigger at a time."""
    from .music_box import Applications
    if not base.boss_plan or isinstance(base.raw_inputs.get("_music_box_trace"), Applications):
        return entries, base
    best = P.objective(base, ref)
    tried = set()
    for _ in range(P.MUSIC_CONTACT_BUILDS):
        options = sorted({at for at, _ in base.boss_plan.take} - tried)
        if not options:
            break
        at = options[0]
        tried.add(at)
        candidate = entries + (("music_avoid", 0, at),)
        model = run(candidate)
        score = P.objective(model, ref)
        if trace is not None:
            trace.append((("Old Music Box avoid", at), 0., score / best - 1,
                          model.total_dps / base.total_dps - 1))
        if score > best * (1 + P.MIN_GAIN):
            best, entries, base = score, candidate, model
    return entries, base
