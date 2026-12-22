"""The placement PIPELINE: ATTACKS FIRST, BUFFS SECOND, then POLISH (owner decision, 2026-12-22).

The climb of ``placement`` mixes the attack delays and the buff delays in ONE ranking, and its greedy first-improvement rule cannot see a pair of moves that only pay together (a Meteor moved
into a knockdown window loses 0.3 % alone because the flame sweep in progress at Ifrit's floor now ends 0.45 s later and Ifrit's last hit slips out of the same window; the buffs that make the window
worth it are a different delay).  The pipeline builds the plan the way a player would plan it:

S1 / S2  ATTACKS.  Every placeable skill gets its cast chain from the value curves of the windows we do not control (knockdown windows, Old Music Box windows, the 5 s after Ring of Cycles starts,
         Hexagon stacks, Charm, ... - the model's own ``impact_weight``), with the player's self-buffs LEFT OUT of the weights ("windows only": the buffs follow).  The chain of ``schedule.chain`` is a cooldown-
         spaced dynamic programme over the NET value of a cast - its own scored hits minus the basic attacks the same time would have been (the basic attack fills every blank) - so a cast opportunity
         is SKIPPED when a stronger timing exists (2 Meteors that land in the two World Boss knockdown windows instead of 3) or when it does not pay at all; every cast slides to the MIDDLE of the plateau
         of equal value it sits on (Ifrit's hits every 4 s in a 10 s window: the first hit one second inside, not 0.2 s).  ``schedule.plan_chains`` puts the chains on one action timeline (the more valuable
         cast keeps its slot), the rotation (cooldowns, animation locks, MP, potion) realises it through floors on every scheduled cast, the full model evaluates it.
S3       BUFFS.  Each self-buff gets its cast chain by a dynamic programme over the value of its window on the DAMAGE ALREADY PLACED: the window's gain = every scored impact it would cover, re-weighted by
         the model's own weight function with the buff's effect spans where the window puts them (``window_gain``), plus the companion's snapshot at its summon; the cooldown chain decides the number of
         casts (a cast whose window is worth less than the basic attacks it replaces is dropped: ``skip`` floors).  The buffs are placed one after the other, each against the windows the previous ones now have
         (the full model confirms).
S4       POLISH.  Bounded local moves: every cast of every skill and buff +-1 / +-2 basic attacks ("slots"), ranked by the re-valued exact rotation (``_Search.gain`` + ``effect_gain``), the best few
         evaluated with the full model, accepted only when the objective rises.  A move whose cascade pushes another skill's hits across a window edge is tried TOGETHER with that skill one slot
         earlier / later (the pair is judged as one candidate).

The result is never below the plan it started from (``improve`` keeps the better of the input state and every stage).  Nothing here names a skill or a class.
"""
import copy
from bisect import bisect_left
from math import ceil

from . import placement as P, schedule as S
from .timeline import ORDER, MARGIN_REASON

CENTER = 5e-3             # a cast slides to the middle of the plateau whose value is within this share of its own
NODE_MS = 400             # grid of the buff chain's start moments
POLISH_SLOTS = (-2, -1, 1, 2)     # moves, in basic attacks
POLISH_CHUNK = 4          # candidates the full model sees before it looks for a winner among them
MARGIN_MS = 500          # a valuable hit is kept at least this far (inside) from the edge of its window when that costs less than MARGIN_TOL
MARGIN_TOL = 2e-3        # ... of the objective
MARGIN_TOTAL = 6e-3      # ... and all the margin moves together less than this
BURST_HITS = 8           # a cast with more scored hits than this is a damage-over-time skill: no margin to keep
MARGIN_BUILDS = 6        # full-model evaluations of the margin moves
BUFF_SHIFT_MS = 200      # a buff cast that moves less than this with a move (the cascade) is not re-weighted by the estimate
LOCAL_TOP = 12           # polish moves ranked by their robust estimate and repaired (the full model sees at most POLISH_BUILDS of them)
ROBUST_MS = 120          # a move is ranked by its worst estimate with the floor this much earlier / later
REPAIR_MIN = 1e-3         # a cascade that costs another skill this share of the objective is repaired
STAGE_BUILDS = 6          # full-model evaluations the attack and buff stages may spend between them on alternatives
MARGINS = True           # the margin moves close the pipeline
SECOND_ROUND = True       # the scheduler's proposals on the true curves after the buffs are placed
SKIP_REASON = "not cast: a stronger timing exists"


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# S1 / S2: attacks on the value curves of the windows (self-buffs left out)
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def neutral(search):
    """A shallow copy of ``search`` whose value curves leave out the player's self-buffs: the attacks are placed in the windows we do not control, the buffs follow."""
    t = search.t
    ids = {a["id"] for a in search.buffs()}
    keys = [k for k in t.effects if k[1] in ids]
    saved = {k: t.effects[k] for k in keys}
    for k in keys:
        t.effects[k] = []
    try:
        curves = P._Curves(search.model, search.ref)
        for key in curves.probe["rows"]:
            curves.curve(key)
    finally:
        t.effects.update(saved)
    out = copy.copy(search)
    out.curves = curves
    return out


def opportunity(search, G):
    """(value of one basic attack started at each grid moment, length of a basic attack) or None: what a cast's animation time would have been without it."""
    basic = next((a for a in search.t.actions if a["basic"]), None)
    if basic is None or basic["id"] not in search.owned or not search.casts_of.get(basic["id"]):
        return None
    skill = S.Skill(search, basic)
    return skill.value(search, 0, G), skill.dur


def attack_entries(search, entries):
    """The ``timeline_hold`` entries of the attack schedule from the plan ``entries`` of the model behind ``search``, or None when no skill has a cast worth placing."""
    ns = neutral(search)
    G = ns.end // P.GRID_MS + 2
    slack = S.filler_ms(ns)
    skills = [s for s in S.scheduled_skills(ns, opportunity(ns, G)) if max(s.value(ns, 0, G)) > 0]
    if not skills:
        return None
    plan = S.plan_chains(ns, skills, S.blocked(ns, G), slack, center=CENTER, keep_count=False)
    plan = {skill: starts for skill, starts in plan.items() if starts}
    if not plan:
        return None
    placed = [s for s in skills if s.id in plan]
    return S.entries_for(ns, entries, placed, plan)


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# S3: buffs on the damage that is already placed
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def hit_list(search):
    """Every scored impact of the model as ``(at, row key, unit)`` sorted by time (``unit`` = what one unit of weight of that impact is worth to the objective), and the times alone."""
    c = search.curves
    out = []
    for key, (_, samples, _) in c.probe["rows"].items():
        ub, un = c.unit[key]
        for at, _ in samples:
            unit = (ub if at >= c.split else 0.0) + (un if (not c.split or at < c.split) else 0.0)
            if unit:
                out.append((at, key, unit))
    out.sort()
    return out, [h[0] for h in out]


def _template(search, skill):
    """``{effect key: (lead ms from the cast start, length ms, value)}`` of the buff's first cast."""
    t = search.t
    first = search.casts_of[skill][0].start
    return {k: (spans[0][0] - first, spans[0][1] - spans[0][0], spans[0][2]) for k, spans in t.effects.items() if k[1] == skill and spans}


def window_gain(search, hits, ats, skill, template, starts, off):
    """Gain of the objective of the buff's windows at cast ``starts``, over no window of that buff: every impact the windows cover, re-weighted by the model's own weight function (``off`` = the weights
    without the buff, by hit index), plus the companion's snapshot at its summon (a buff that is not up yet when it arrives costs the companion's own damage that share)."""
    t, c = search.t, search.curves
    weight = c.probe["weight"]
    saved = {k: t.effects[k] for k in template}
    spans = {k: [(s + lead, s + lead + length, value) for s in starts] for k, (lead, length, value) in template.items()}
    lo = min(sp[0][0] for sp in spans.values())
    hi = max(sp[-1][1] for sp in spans.values())
    total = 0.0
    try:
        t.effects.update(spans)
        for i in range(bisect_left(ats, lo), bisect_left(ats, hi)):
            at, key, unit = hits[i]
            total += unit * (weight(at, key) - off[i])
        cr = search.model.companion_result
        if cr and cr.get("own_boss_dps") is not None and c.probe["rows"]:
            at, key = round(1000 * cr["s"]), next(iter(c.probe["rows"]))
            if any(s0 <= at < s1 for sp in spans.values() for s0, s1, _ in sp):
                t.effects.update({k: [] for k in template})
                before = weight(at, key)
                t.effects.update(spans)
                ratio = weight(at, key) / before if before else 1.0
                nw = P.branch_weight(search.model)
                total += (((1 - nw) * cr["own_boss_dps"] / search.ref[0] if search.ref[0] else 0.0) + (nw * cr["own_norm_dps"] / search.ref[1] if search.ref[1] else 0.0)) * (ratio - 1)
    finally:
        t.effects.update(saved)
    return total


def best_chain(values, free, spacing, center):
    """Best cooldown-spaced chain over the node ``values`` (net of the opportunity cost): ``[node index of each cast]``.  Any number of casts (a node needs a positive value), ties go to the earlier
    node, every cast then slides to the middle of the contiguous free nodes whose value is within ``center`` of its own (``None``: it stays on the first one)."""
    NEG = float("-inf")
    N = len(values)
    f, arg = [NEG] * N, [None] * N
    pm, pa = [NEG] * N, [None] * N          # prefix maxima of f and where they are
    cur, cura = NEG, None
    for i in range(N):
        if free[i] and values[i] > 0:
            prev = pm[i - spacing] if i - spacing >= 0 else NEG
            if prev > 0:
                f[i], arg[i] = prev + values[i], pa[i - spacing]
            else:
                f[i] = values[i]
        if f[i] > cur:
            cur, cura = f[i], i
        pm[i], pa[i] = cur, cura
    if cura is None:
        return []
    out, i = [], cura
    while i is not None:
        out.append(i)
        i = arg[i]
    out.reverse()
    for order in () if center is None else (range(len(out)), reversed(range(len(out)))):             # (left to right, then right to left: a neighbour that slid first frees room for the other)
        for j in order:
            i = out[j]
            keep = values[i] * (1 - center)
            low = out[j - 1] + spacing if j else 0
            high = out[j + 1] - spacing if j + 1 < len(out) else N - 1
            a = b = i
            while a - 1 >= low and free[a - 1] and values[a - 1] >= keep:
                a -= 1
            while b + 1 <= high and free[b + 1] and values[b + 1] >= keep:
                b += 1
            out[j] = (a + b) // 2
    return out


def _label(search, start, template):
    """What the buff window that starts at cast ``start`` covers best: the knockdown / stun window it overlaps most, else 'the placed hits'."""
    lo = min(start + lead for lead, _, _ in template.values())
    hi = max(start + lead + length for lead, length, _ in template.values())
    best, name = 0, None
    for a, b, label in search.value_windows():
        overlap = min(hi, b) - max(lo, a)
        if overlap > best:
            best, name = overlap, label
    return name or "placed hits"


def weighted_buffs(search):
    """The self-buffs whose value is in the model's weights (Attack / Final Damage ...): a buff of Attack Speed alone (Nimble Feet) speeds up the casts themselves, which the rotation sees and the weights do not -
    it stays where the rotation puts it."""
    t = search.t
    return [a for a in search.buffs() if search.casts_of.get(a["id"]) and any(k[1] == a["id"] and k[0] != "AttackSpeed" for k in t.effects)]


def buff_entries(search, entries, sweeps=1):
    """``entries`` with the buffs' cast chains placed on the damage of the model behind ``search`` (``None`` when nothing moves)."""
    t = search.t
    buffs = weighted_buffs(search)
    if not buffs:
        return None
    hits, ats = hit_list(search)
    G = search.end // P.GRID_MS + 2
    opp = opportunity(search, G)
    weight = search.curves.probe["weight"]
    attack_cells = []
    buff_ids = {a["id"] for a in buffs}
    for c in search.t.casts:
        if c.start < search.end and not c.basic and c.skill not in buff_ids:
            attack_cells.append((c.start, c.release))
    saved_all = dict(t.effects)
    chains, templates = {}, {}
    try:
        for sweep in range(sweeps):
            for a in buffs:
                skill = a["id"]
                template = templates.get(skill) or templates.setdefault(skill, _template(search, skill))
                if not template:
                    continue
                first = min(c.start for c in search.casts_of[skill])
                nodes = list(range(first, search.end - 500, NODE_MS))
                dur = max(c.release - c.start for c in search.casts_of[skill])
                saved = {k: t.effects[k] for k in template}
                t.effects.update({k: [] for k in template})
                off = [weight(at, key) for at, key, _ in hits]
                t.effects.update(saved)
                values, free = [], []
                for s in nodes:
                    gain = window_gain(search, hits, ats, skill, template, [s], off)
                    if opp is not None:
                        filler, length = opp
                        gain -= (dur / length if length else 0.0) * filler[min(len(filler) - 1, s // P.GRID_MS)]
                    values.append(gain)
                    free.append(not any(a0 < s + dur and s < b0 for a0, b0 in attack_cells))
                chain = [nodes[i] for i in best_chain(values, free, max(1, ceil(a["cd"] / NODE_MS)), CENTER)]
                chains[skill] = chain
                # the next buff is judged against this one where it now stands
                spans = {k: [(s + lead, s + lead + length, value) for s in chain] for k, (lead, length, value) in template.items()}
                t.effects.update(spans)
    finally:
        t.effects.clear()
        t.effects.update(saved_all)
    new = tuple(e for e in entries if isinstance(e, (tuple, list)) and e and (e[0] == ORDER or e[0] not in chains))
    for skill, chain in chains.items():
        template = templates[skill]
        for j, s in enumerate(chain):
            new = new + ((skill, j, s, f"{search.curves.probe['names'].get(skill, skill)} covers the {_label(search, s, template)}"),)
    if new == tuple(entries):
        return None
    # a cast the chain leaves out must not happen by itself at its natural moment
    casts = search.casts_under(new)
    for skill, chain in chains.items():
        if any(k[1] == skill and k[0] == "AttackSpeed" for k in t.effects):
            continue                         # (a buff that also speeds up the casts is never dropped: that value is not in the weights)
        made = [c for c in casts if c.skill == skill and c.start < search.end]
        for j in range(len(chain), len(made)):
            new = new + ((skill, j, search.t.duration + 1000, SKIP_REASON),)
    return new


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# S4: polish
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _estimate(search, casts, new_entries):
    """Estimated change of the objective of the exact rotation ``casts`` (attacks re-valued on the curves, every buff whose casts moved by ``BUFF_SHIFT_MS`` or more re-weighted) over the plan of ``search``'s
    model.  A buff that merely follows the cascade by a few milliseconds is left as it is: re-weighting its windows is the expensive part."""
    est = search.gain(search.rotation(None, casts))
    for a in search.buffs():
        old = [c.start for c in search.casts_of[a["id"]]]
        new = [c.start for c in casts if c.skill == a["id"] and c.start < search.end]
        if len(new) >= len(old) and any(abs(x - y) >= BUFF_SHIFT_MS for x, y in zip(new, old)):
            est += search.effect_gain(a["id"], new[:len(old)])
    return est


def _robust(search, entries, skill, number, floor, est):
    """``est`` made as robust as the plan it makes: the worst of the estimates with the floor ``ROBUST_MS`` earlier and later (a move that only pays on the very edge of a window - a hit 10 ms inside it - is
    ranked below one that pays in the middle of the range: owner, 2026-12-22, "prefer the middle of a feasible range over its first improving point")."""
    for d in (-ROBUST_MS, ROBUST_MS):
        shifted = P.merge(entries, (skill, number, floor + d, "polish"))
        est = min(est, _estimate(search, search.casts_under(shifted), shifted))
    return est


def local_moves(search, entries, tried):
    """``[(estimate, entries, label)]`` of the polish moves, best estimate first: every cast of every non-basic skill and buff moved by POLISH_SLOTS basic attacks; the best ``LOCAL_TOP`` are ranked by their
    ROBUST estimate and each of those that costs another skill its hits (a cascade across a window edge) also comes with the best one-slot move of that skill."""
    t = search.t
    slot = S.filler_ms(search) or 600
    current = tuple((c.skill, c.start) for c in t.casts if c.start < search.end)
    names = search.curves.probe["names"]
    seen = {current}
    found = []
    for a in t.actions:
        if a["basic"] or not a["cd"]:
            continue
        casts = [c for c in t.casts if c.skill == a["id"] and c.start < search.end]
        for j, c in enumerate(casts):
            for d in POLISH_SLOTS:
                floor = c.start + d * slot
                if floor < 1 or floor >= search.end - P.GRID_MS:
                    continue
                new = P.merge(entries, (a["id"], j, floor, "polish"))
                if new in tried:
                    continue
                moved = search.casts_under(new)
                sig = tuple((x.skill, x.start) for x in moved if x.start < search.end)
                if sig in seen:
                    continue
                seen.add(sig)
                label = f"{names.get(a['id'], a['id'])} cast {j + 1} {'earlier' if d < 0 else 'later'} by {abs(d)}"
                found.append((_estimate(search, moved, new), new, label, (a["id"], j, floor, moved)))
    found.sort(key=lambda x: (-round(x[0], 4), x[2]))
    out = []
    for est, new, label, (skill, number, floor, moved) in found[:LOCAL_TOP]:
        est = _robust(search, entries, skill, number, floor, est)
        out.append((est, new, label))
        out.extend(_repairs(search, entries, skill, moved, new, slot, est, seen))
    out.extend((est, new, label) for est, new, label, _ in found[LOCAL_TOP:])
    out.sort(key=lambda x: (-round(x[0], 4), x[2]))
    return out


def _repairs(search, entries, skill, moved, new, slot, est, seen):
    after = search.rotation(None, moved)
    out = []
    movable = {a["id"] for a in P.placeable(search.t)}
    for other, starts in after.items():
        if other == skill or other not in movable:
            continue
        before = [c.start for c in search.casts_of.get(other, ())]
        if starts[:len(before)] == before:
            continue
        loss = search.gain({other: starts})
        if loss > -REPAIR_MIN:
            continue
        number = next((j for j, (x, y) in enumerate(zip(starts, before)) if x != y), None)
        if number is None:
            continue
        best = None
        for d in (-1, 1, -2, 2):
            pair = P.merge(new, (other, number, starts[number] + d * slot, "polish: cascade repair"))
            casts = search.casts_under(pair)
            sig = tuple((x.skill, x.start) for x in casts if x.start < search.end)
            if sig in seen:
                continue
            e = _estimate(search, casts, pair)
            if best is None or e > best[0]:
                best = (e, pair, sig)
        if best is not None and best[0] > est:
            seen.add(best[2])
            out.append((best[0], best[1], f"cascade repair of {search.curves.probe['names'].get(other, other)}"))
    return out


def polish(run, ref, entries, base, best, trace=None, builds=None):
    """Bounded local search over ``local_moves``: the candidates are evaluated with the full model ``POLISH_CHUNK`` at a time in the order of their estimate until a chunk has a winner (the best of it is
    adopted and the moves are generated again from the new plan) or the builds are spent."""
    builds = P.POLISH_BUILDS if builds is None else builds
    tried, spent = set(), 0
    while spent < builds:
        search = P.search_of(base, ref)
        moves = local_moves(search, entries, tried)
        winner = None
        for lo in range(0, len(moves), POLISH_CHUNK):
            for est, new, label in moves[lo:lo + POLISH_CHUNK]:
                if spent >= builds:
                    break
                spent += 1
                tried.add(new)
                model = run(new)
                score = P.objective(model, ref)
                if trace is not None:
                    trace.append(((label,), est, score / best - 1, model.total_dps / base.total_dps - 1))
                if score > best * (1 + P.MIN_GAIN) and (winner is None or score > winner[2]):
                    winner = (new, model, score)
            if winner is not None or spent >= builds:
                break
        if winner is None:
            break
        entries, base, best = winner
    return entries, base, best


# margins: the middle of the feasible range, not its edge
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def edge_distance(search, key, at, direction):
    """Milliseconds from a scored hit at ``at`` to the nearest cliff of its row's value curve in ``direction`` (+1 later, -1 earlier): the first moment, in steps of 50 ms, where the value of a hit there is
    below 90 % of this one's.  ``MARGIN_MS`` when there is none within it."""
    c = search.curves
    v = c.at(key, at)
    if v <= 0:
        return MARGIN_MS
    for d in range(50, MARGIN_MS + 1, 50):
        if c.at(key, at + direction * d) < 0.9 * v:
            return d - 50
    return MARGIN_MS


def margin_moves(search, entries):
    """``[(entry, name)]``: for every attack cast whose valuable hits sit closer than ``MARGIN_MS`` to a cliff of the value curve (a hit 0.1 s inside a knockdown window: a timing jitter of a tenth of a second
    loses it), the same cast moved away from it, as far as it takes to leave ``MARGIN_MS`` (a floor can only let a cast start EARLIER when nothing else holds it: the rotation decides what is possible)."""
    t, c = search.t, search.curves
    out = []
    for a in P.placeable(t):
        owned = search.owned.get(a["id"], ())
        casts = [x for x in t.casts if x.skill == a["id"] and x.start < search.end]
        for j, cast in enumerate(casts):
            if j >= len(owned) or not owned[j] or len(owned[j]) > BURST_HITS:
                continue                                    # (a damage-over-time skill has no hit to keep clear of an edge: its ticks spread over the window)
            weights = {(key, off): c.at(key, cast.start + off) for key, off in owned[j]}
            top = max(weights.values(), default=0.0)
            shift = 0
            for (key, off), v in weights.items():
                if v < 0.1 * top:
                    continue
                for direction in (1, -1):
                    d = edge_distance(search, key, cast.start + off, direction)
                    if d < MARGIN_MS and not shift:
                        shift = (MARGIN_MS - d) * -direction
            if shift:
                out.append((sum(weights.values()), (a["id"], j, cast.start + shift, MARGIN_REASON), search.curves.probe["names"].get(a["id"], a["id"])))
    out.sort(key=lambda x: (-round(x[0], 6), x[1][0], x[1][1]))                   # (the most valuable casts first: the builds are few)
    return [(entry, name) for _, entry, name in out]


def margins(run, ref, entries, base, best, trace=None, builds=None):
    """Move casts away from the edge of their window (``margin_moves``) when the full model says that costs less than ``MARGIN_TOL`` of the objective each (``MARGIN_TOTAL`` together): the plan is then as
    good as the edge-hugging one to a fifth of a percent and survives a timing jitter (owner, 2026-12-22: "prefer the middle of a feasible range over its first improving point")."""
    builds = MARGIN_BUILDS if builds is None else builds
    floor = best * (1 - MARGIN_TOTAL)
    spent = 0
    for entry, name in margin_moves(P.search_of(base, ref), entries):
        if spent >= builds:
            break
        trial = P.merge(entries, entry)
        if trial == tuple(entries):
            continue
        search = P.search_of(base, ref)
        moved = tuple((c.skill, c.start) for c in search.casts_under(trial) if c.start < search.end)
        if moved == tuple((c.skill, c.start) for c in base.content.timeline.casts if c.start < search.end):
            continue
        spent += 1
        model = run(trial)
        score = P.objective(model, ref)
        if trace is not None:
            trace.append(((f"margin {name}",), 0.0, score / best - 1, model.total_dps / base.total_dps - 1))
        if score >= best * (1 - MARGIN_TOL) and score >= floor:
            entries, base, best = trial, model, score
    return entries, base, best



# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def buffs_one_by_one(run, ref, search, entries, model, score, trace, full):
    """The buffs of the plan ``full`` (``buff_entries``) that raise the objective when placed ALONE on top of ``entries`` (the all-at-once plan was not better): the full model judges each of them."""
    for a in weighted_buffs(search):
        mine = tuple(e for e in full if e[0] == a["id"] and e not in entries)
        if not mine:
            continue
        trial = tuple(e for e in entries if e[0] != a["id"]) + mine
        got = run(trial)
        value = P.objective(got, ref)
        if trace is not None:
            trace.append(((f"buff {a['id']} alone",), 0.0, value / score - 1, got.total_dps / model.total_dps - 1))
        if value > score * (1 + P.MIN_GAIN):
            entries, model, score = trial, got, value
    return entries, model, score


LAST = {}                 # the objective after each stage of the last ``improve`` (measurements and tests read it)


def improve(run, ref, state, trace=None, guard=None):
    """The pipeline from ``state`` = (entries, base model, objective, tried, proven): attacks, buffs, attacks again on the buffs' windows (the scheduler's true curves), polish, climb; the better of the
    state and the pipeline's result (never below the start by the objective).  ``guard`` (a share, e.g. 0.02): a result is only kept when its Total DPS is not below the start's by more than that - the
    objective is a blend of RELATIVE growths, Total DPS the dollar blend, and in blended content (Breakthrough, Hero Dungeon) a plan can raise the one while it halves the other (the pack phase)."""
    start = state
    entries, base, best = state[:3]
    stages = []
    LAST.clear()
    LAST["start"] = best
    # S1 / S2: the attack schedule, realised and evaluated by the full model
    new = attack_entries(P.search_of(base, ref), entries)
    if new is not None and new != tuple(entries):
        model = run(new)
        score = P.objective(model, ref)
        if trace is not None:
            trace.append((("attacks",), 0.0, score / best - 1, model.total_dps / base.total_dps - 1))
        stages.append((new, model, score))
        LAST["attacks"] = score
        # S3: the buffs on the damage that is now placed (all at once; when that is not better, one at a time)
        buffed = buff_entries(P.search_of(model, ref), new)
        if buffed is not None:
            after = run(buffed)
            after_score = P.objective(after, ref)
            if trace is not None:
                trace.append((("buffs",), 0.0, after_score / score - 1, after.total_dps / model.total_dps - 1))
            if after_score > score * (1 + P.MIN_GAIN):
                stages.append((buffed, after, after_score))
            else:
                alone = buffs_one_by_one(run, ref, P.search_of(model, ref), new, model, score, trace, buffed)
                stages.append(alone if alone[2] > score else (buffed, after, after_score))
        entries, base, best = max(stages, key=lambda s: s[2])
        LAST["buffs"] = best
        # S1': the attacks again, now on the true curves (the buffs where S3 put them): the scheduler's own proposals, judged by the full model
        if SECOND_ROUND:
            from . import schedule
            entries, base, best, _, _ = schedule.improve(run, ref, (entries, base, best, set(), {}), trace, builds=P.SECOND_BUILDS, center=CENTER)
            stages.append((entries, base, best))
            LAST["second"] = best
        # S4: polish, then the margins
        entries, base, best = polish(run, ref, entries, base, best, trace)
        stages.append((entries, base, best))
        LAST["polish"] = best
        if MARGINS:
            entries, base, best = margins(run, ref, entries, base, best, trace)
            stages.append((entries, base, best))
            LAST["margins"] = best
        if P.CLOSING_CLIMB:
            entries, base, best, _, _ = P._climb(run, ref, (entries, base, best, set(), {}), P.MAX_PASSES, P.CLOSING_CLIMB, trace)
            stages.append((entries, base, best))
            LAST["climb"] = best
    floor = start[1].total_dps * (1 - guard) if guard is not None else 0.0
    top = max((s for s in stages if s[1].total_dps >= floor), key=lambda s: s[2], default=None)
    if top is not None and top[2] > start[2] * (1 + P.MIN_GAIN):
        return top[0], top[1], top[2], start[3], start[4]
    return start
