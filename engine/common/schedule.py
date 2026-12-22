"""Per-skill scheduler: the owner's idea of 2026-12-17, "each skill should try to optimise for itself, and then the basic attacks fill the blanks".

The greedy rotation of ``timeline.rotate`` casts every ready skill at the first free moment; the climb of ``placement`` delays ONE cast of that rotation at a time, so the slot a held skill
frees is taken by the next ready skill of the priority list (Flame Haze takes Meteor's place) and the delay is judged together with that side effect.  This module builds the plan the
other way round, as a SCHEDULE, and is one more start of the placement search (``placement._choose`` runs ``improve`` after the climbs, from the best plan they found):

1. every cast of every placeable skill (the non-basic, non-buff attack skills of ``placement.placeable``) gets its own VALUE CURVE V_s(t): the objective gain of one cast started at t, the
   sum of the skill's own scored hits (its rows, their offsets from the cast, DoT ticks and delayed eruptions included) read on the model's own per-impact weight curves
   (``placement._Curves``, i.e. ``event_damage.impact_weight``: stun / knockdown windows, boss on the field, Infinity / Hexagon / Charm / buff windows ...).  A cast is started by the
   rotation at the first free moment after its floor, up to one basic attack later, so the curve is averaged over that drift (``Skill.expected``) and consecutive casts of a skill are one
   cooldown plus half a basic attack apart;
2. each skill's best chain of casts is a cooldown-spaced dynamic programme over that curve (``chain``: cast k+1 at least one effective cooldown after cast k, any number of casts but at
   least as many as the plain rotation scores, the earliest of equal values wins);
3. the skills are placed on ONE action timeline in the order of the value their best chain holds; a skill whose best slot is taken by a more valuable cast takes its next best free slot
   (the programme runs again on the still-free start moments); casts that must not move (self-buffs, whose windows ``placement.buff_candidates`` places, and the stunning skills of the
   Chapter Breakthrough, whose value is the stun window they create and was fixed by the stun-alignment stage) are blocks of the timeline, not choices;
4. the schedule becomes a PLAN the engine can run: a floor for every scheduled cast (``timeline_hold`` entries ``(skill id, cast number, start ms, reason)``), so that no skill takes a
   moment that was not planned for it (the other skills stay PINNED where the plan has them: that is what the one-hold-at-a-time climb could not do); the rotation itself (cooldowns,
   animation locks, MP, potions: ``timeline.rotate_with_potion``) realises the plan and the basic attack fills every gap - a plan the game could not cast is not possible;
5. ``proposals`` = the whole schedule and each skill alone against the others' current casts (every proposal that realises a rotation the plan does not already have; none that drops a cast of a
   skill it places or squeezes a new cast into the last half second of the fight - an edge of the model, not a plan).  The estimate of a proposal (its rows only: the rows they trigger - Ignite,
   Meteor procs, Elemental Drain, poison stacks - are not in it) only ORDERS them; the FULL model judges: the best of the first round's ``SCHED_KEEP``, then the first that improves, a plan is
   adopted only when the weighted objective rises (so the search is never below the climbs alone), and the next round re-reads the curves from the model that plan produced (its stun windows,
   effect windows and end of the fight moved).  At most ``placement.SCHED_BUILDS`` full-model evaluations.

Nothing here names a skill or a class.  Not scheduled: PvP (its cast order is searched instead), Average mode and Chapter Hunt (no timeline), skills whose cooldown is shorter than
``MIN_COOLDOWN_MS``, skills that share a cooldown group with another, the self-buffs and the stunning skills (above).
"""
from math import ceil

from .timeline import ORDER
from . import placement as P

SCHED_KEEP = 6            # schedules (by their estimate, distinct realised rotations) offered to the full model per round: the estimate is the skills' OWN scored rows only (the rows they trigger -
                          # Ignite, Meteor procs, Elemental Drain ... - are not in it), so it ranks the proposals but is not trusted to drop them
SCHED_FLOOR = -3e-2       # a proposal whose estimate is below this share of the objective is not worth a model run
SCHED_ROUNDS = 3          # a round re-reads the value curves from the model the previous round produced (its stun windows, effect windows and end of fight moved)
TIE = 1e-5                # of a skill's best value per cast: an earlier moment wins ties (a delay must PAY)
END_MARGIN_MS = 500       # a plan may not ADD a cast whose first scored hit lands in the last half second of the fight (a hit a few milliseconds before the end is an edge of the model, not a plan:
                          # Paladin Weapon Dungeon read +6.5 % from one Sanctuary hit 1 ms before the end; the model's own timing margins are ~0.2 s)
PIN_STUN = True           # the stunning skills keep the places the stun stage gave them
MIN_COOLDOWN_MS = 2500    # skills with a shorter cooldown are cast on cooldown (their casts are not placed)


def _cells(ms, step=P.GRID_MS):
    return max(1, ceil(ms / step))


class Skill:
    """One placeable skill of the base model: its casts, cooldown, animation length and the value of one cast started at every grid moment."""

    def __init__(self, search, action, opportunity=None):
        self.id = action["id"]
        self.cd = action["cd"]
        self.group = action.get("group", action["id"])
        self.casts = search.casts_of.get(self.id, [])
        self.owned = search.owned.get(self.id, [])
        self.dur = max((c.release - c.start for c in self.casts), default=0)
        # casts the plain rotation of this model makes that still score a hit before the fight ends: a schedule keeps at least that many (a skill is scheduled, not dropped)
        lead = min((off for offsets in self.owned for _, off in offsets), default=0)
        self.lead = lead
        self.n_min = sum(1 for c in self.casts if c.start + lead < search.end)
        # NET value (the attacks -> buffs -> polish pipeline, ``engine/common/pipeline.py``): ``opportunity`` = (value of one basic attack started at each grid moment, length of a basic attack): a cast takes
        # ``dur / basic length`` basic attacks' worth of time, which the basic attack would have filled ("the basic attacks fill the blanks"); a cast is only worth it where it pays more than that
        self.opportunity = opportunity
        self._values = {}

    def value(self, search, j, G):
        """``V[g]`` = gain of the objective of cast number ``j`` started at ``g * GRID_MS`` (its scored hits keep their offsets from the cast; hits past the fight's end are lost)."""
        j = min(j, len(self.owned) - 1)
        if j not in self._values:
            c, end, step = search.curves, search.end, P.GRID_MS
            hist = {}
            for key, off in self.owned[j]:
                k = (off + step // 2) // step
                hist[(key, k)] = hist.get((key, k), 0) + 1
            V = [0.0] * G
            for (key, k), w in hist.items():
                curve = c.curve(key)
                n = len(curve)
                last = min(G, ceil((end - k * step) / step))         # the hit is scored when it lands before the end of the fight
                for g in range(last):
                    idx = g + k
                    V[g] += w * curve[idx if idx < n else n - 1]
            if self.opportunity is not None:
                filler, length = self.opportunity
                share = self.dur / length if length else 0.0
                V = [v - share * filler[min(g, len(filler) - 1)] for g, v in enumerate(V)]
            self._values[j] = V
        return self._values[j]

    def expected(self, search, j, G, w):
        """``value`` averaged over the ``w`` grid cells a cast can drift to: the rotation starts a floor's cast at the first free moment at or after it, and the filler's animation makes that up to one
        basic attack later (the plan is realised by the engine, not placed on a ruler)."""
        key = (j, w)
        if key not in self._values:
            V = self.value(search, j, G)
            acc = [0.0]
            for v in V:
                acc.append(acc[-1] + v)
            self._values[key] = [(acc[min(G, g + w + 1)] - acc[g]) / (min(G, g + w + 1) - g) for g in range(G)]
        return self._values[key]


def chain(skill, search, G, free, slack=0, n_min=0, center=0.0):
    """Best cooldown-spaced chain of casts of ``skill`` over the start moments that are ``free`` (a list of booleans per grid cell): ``(value, [grid index of each cast])``.
    Dynamic programme over (casts so far, last start): f[j][g] = V_j[g] + max_{g' <= g - cd} f[j-1][g'], so the chain may have any length (at least ``n_min`` casts when that is feasible: a skill
    is scheduled, not dropped); ties go to the earlier moment.  ``center`` > 0: every cast then slides to the MIDDLE of the plateau it sits on - the contiguous free moments, between its neighbours' cooldown
    limits, whose value is within that share of the cast's own (2026-12-22: Ifrit hits every 4 s and a knockdown window is 10 s: three hits fit with 2 s of slack, aim the first hit one second into the window,
    not 0.2 s inside the edge: the first moment of a plateau is where a cascade of a tenth of a second drops a hit out)."""
    w = slack // P.GRID_MS
    cdg = _cells(skill.cd + slack // 2)
    maxk = min(len(skill.owned) + 1, max(1, G // cdg + 1))
    NEG = float("-inf")
    best_total, best_end = 0.0, None
    best_long, long_end = 0.0, None            # the best chain of at least ``n_min`` casts
    prev = None                              # (prefix maxima of f[j-1], where they are)
    back = []
    for j in range(maxk):
        V = skill.expected(search, j, G, w) if w else skill.value(search, j, G)
        f = [NEG] * G
        arg = [None] * G
        if prev is None:
            for g in range(G):
                if free[g] and V[g] > 0:
                    f[g] = V[g] * (1 + TIE * (1 - g / G))
        else:
            pm, pa = prev
            for g in range(cdg, G):
                if free[g] and V[g] > 0 and pm[g - cdg] > NEG:
                    f[g] = pm[g - cdg] + V[g] * (1 + TIE * (1 - g / G))
                    arg[g] = pa[g - cdg]
        pm, pa, cur, cura = [NEG] * G, [None] * G, NEG, None
        for g in range(G):
            if f[g] > cur:                   # (strictly: the earliest moment of equal values)
                cur, cura = f[g], g
            pm[g], pa[g] = cur, cura
        back.append(arg)
        prev = (pm, pa)
        if cura is not None and cur > best_total:
            best_total, best_end = cur, (j, cura)
        if cura is not None and j + 1 >= n_min and cur > best_long:
            best_long, long_end = cur, (j, cura)
    if long_end is not None:
        best_total, best_end = best_long, long_end
    if best_end is None:
        return 0.0, []
    j, g = best_end
    out = []
    while j >= 0 and g is not None:
        out.append(g)
        g = back[j][g]
        j -= 1
    out = out[::-1]
    if center:
        for order in (range(len(out)), reversed(range(len(out)))):         # (left to right, then right to left: a neighbour that slid first frees room for the other)
            for j in order:
                g = out[j]
                V = skill.expected(search, j, G, w) if w else skill.value(search, j, G)
                keep = V[g] * (1 - center)
                low = out[j - 1] + cdg if j else 0
                high = out[j + 1] - cdg if j + 1 < len(out) else G - 1
                a = b = g
                while a - 1 >= low and free[a - 1] and V[a - 1] >= keep:
                    a -= 1
                while b + 1 <= high and free[b + 1] and V[b + 1] >= keep:
                    b += 1
                out[j] = (a + b) // 2
    return best_total, out


def pinned_skills(search):
    """Skills whose casts are blocks of the timeline, not choices: the self-buffs (their windows are placed by ``buff_candidates``) and the player's own stunning skills (their value is the stun
    window they create, which only the full model sees; ``stun_candidates`` aligned them)."""
    out = {a["id"] for a in search.t.actions if a["id"] in P.EFFECTS}
    if PIN_STUN:
        out |= set(search.stun_skills())
    return out


def scheduled_skills(search, opportunity=None):
    """The skills this module places: placeable, with scored hits, a real cooldown, alone in their cooldown group, not pinned.  ``opportunity`` = (basic attack values, basic attack length): net values."""
    t = search.t
    pinned = pinned_skills(search)
    alone = {}
    for a in t.actions:
        alone[a.get("group", a["id"])] = alone.get(a.get("group", a["id"]), 0) + 1
    return [Skill(search, a, opportunity) for a in P.placeable(t)
            if a["id"] in search.owned and a["id"] not in pinned and a["cd"] >= MIN_COOLDOWN_MS and search.casts_of.get(a["id"]) and alone[a.get("group", a["id"])] == 1]


def filler_ms(search):
    """The length of one basic attack of the base model (the grain the rotation starts a floor's cast with)."""
    lengths = [c.release - c.start for c in search.t.casts if c.basic and c.start < search.end]
    return max(lengths) if lengths else 0


def plan_chains(search, skills, free, slack, center=0.0, keep_count=True):
    """``{skill id: [start ms of each cast]}``: the skills' best chains placed on one action timeline in the order of the value they hold; a cast whose best moment is taken moves to the next free one.
    ``keep_count`` False = a skill may be cast fewer times than the plain rotation does (the pipeline skips a cast for a stronger timing); ``center``: see ``chain``."""
    step = P.GRID_MS
    G = search.end // step + 2
    busy = list(free)
    floor = lambda s: s.n_min if keep_count else 0
    ranked = sorted(skills, key=lambda s: (-chain(s, search, G, _mask(busy, s, slack, G), slack, floor(s), center)[0], s.id))
    plan = {}
    for s in ranked:
        value, cells = chain(s, search, G, _mask(busy, s, slack, G), slack, floor(s), center)
        plan[s.id] = [g * step for g in cells]
        for g in cells:
            for x in range(g, min(len(busy), g + _cells(s.dur))):
                busy[x] = True
    return plan


def _mask(busy, skill, slack, G):
    """``ok[g]`` = a cast of ``skill`` started at cell ``g`` overlaps no busy cell (its animation)."""
    d = _cells(skill.dur)
    ok = [True] * G
    run = 0
    for g in range(G - 1, -1, -1):
        run = run + 1 if not busy[g] else 0
        ok[g] = run >= d
    return ok


def blocked(search, G):
    """Boolean per grid cell: taken by a cast that is not a choice (the pinned skills' animations)."""
    busy = [False] * (G + 64)
    pinned = pinned_skills(search)
    for c in search.t.casts:
        if c.start < search.end and c.skill in pinned:
            for g in range(c.start // P.GRID_MS, min(len(busy), ceil(c.release / P.GRID_MS))):
                busy[g] = True
    return busy


def pins(search, skills):
    """``{(skill id, cast number): start ms}`` of the casts of ``skills`` in the base model's rotation (the plan as it is)."""
    out = {}
    ids = {s.id for s in skills}
    for skill in ids:
        for j, c in enumerate(search.casts_of.get(skill, ())):
            out[(skill, j)] = c.start
    return out


def _why(probe, at):
    """Why the first scored hit at ``at`` ms is worth landing there: the windows it lands in (a stun of the companion / the player / the pack, a knockdown window), else the boundary it starts at."""
    inside = [f"{actor.lower()} stun" for actor, start, length, chance in list(probe["stuns"]) + list(probe.get("pack_stuns", ())) if start < at < start + length]
    inside += ["knockdown window" for lo, hi in probe["windows"] if 1000 * lo <= at < 1000 * hi]
    if inside:
        return "its hits land in the " + " + ".join(dict.fromkeys(inside))
    return P._reason(probe, at)


def entries_for(search, entries, skills, plan, only=None):
    """The ``timeline_hold`` entries of a plan: the entries of the base plan that are not about ``skills`` stay, every skill of ``skills`` is pinned at its place in the base model's rotation (so that
    no skill takes a moment the plan did not give it), and the skills of ``plan`` (all of them, or just ``only``) get their scheduled starts instead."""
    ids = {s.id: s for s in skills}
    new = tuple(e for e in entries if isinstance(e, (tuple, list)) and e and (e[0] == ORDER or e[0] not in ids))
    chosen = {s: starts for s, starts in plan.items() if only is None or s == only}
    placed = pins(search, skills)
    probe = search.curves.probe
    for skill in sorted(ids):
        if skill in chosen:
            for j, at in enumerate(chosen[skill]):
                new = new + ((skill, j, at, _why(probe, at + ids[skill].lead)),)
        else:
            for (s, j), at in sorted(placed.items()):
                if s == skill:
                    new = new + ((s, j, at, "kept where the plan puts it"),)
    return new


def _signature(casts, end):
    return tuple((c.skill, c.start) for c in casts if c.start < end)


def chain_value(skill, search, G, slack, starts):
    """The value (on the averaged curves of ``chain``) of casts started at ``starts`` ms."""
    w = slack // P.GRID_MS
    total = 0.0
    for j, at in enumerate(starts):
        V = skill.expected(search, j, G, w) if w else skill.value(search, j, G)
        total += V[min(G - 1, at // P.GRID_MS)]
    return total


def one_skill_plan(search, skills, skill, free, slack, G, center=0.0):
    """Skill ``skill`` alone re-optimised against the others' CURRENT casts (they stay where they are): ``[start ms of each cast]``."""
    busy = list(free)
    step = P.GRID_MS
    for other in skills:
        if other.id == skill.id:
            continue
        for c in search.casts_of.get(other.id, ()):
            for g in range(c.start // step, min(len(busy), ceil(c.release / step))):
                busy[g] = True
    value, cells = chain(skill, search, G, _mask(busy, skill, slack, G), slack, skill.n_min, center)
    return [g * step for g in cells]


def proposals(search, entries, center=0.0):
    """``[(label, entries, estimated gain of the objective, realised cast list, intended gain)]`` of the schedules of the base model of ``search``, best estimate first, one per distinct realised rotation:
    the whole schedule (every skill re-optimised on one timeline) and each skill alone against the others' current casts."""
    G = search.end // P.GRID_MS + 2
    slack = filler_ms(search)
    skills = scheduled_skills(search)
    if not skills:
        return []
    free = blocked(search, G)
    base_sig = _signature(search.t.casts, search.end)
    plans = [("schedule", plan_chains(search, skills, free, slack, center))]
    for s in skills:
        plans.append((f"skill {s.id}", {s.id: one_skill_plan(search, skills, s, free, slack, G, center)}))
    count = lambda casts: {sk.id: sum(1 for c in casts if c.skill == sk.id and c.start + sk.lead < search.end) for sk in skills}      # (a cast counts when its first scored hit lands before the fight's end)
    edge = lambda casts: {sk.id: sum(1 for c in casts if c.skill == sk.id and search.end - END_MARGIN_MS <= c.start + sk.lead < search.end) for sk in skills}
    base_count, base_edge = {sk.id: sk.n_min for sk in skills}, edge(search.t.casts)
    out, seen = [], {base_sig}
    for label, plan in plans:
        only = next(iter(plan)) if len(plan) == 1 else None
        new = entries_for(search, entries, skills, plan, only=only)
        casts = search.casts_under(new)
        sig = _signature(casts, search.end)
        if sig in seen:
            continue
        seen.add(sig)
        if any(n < base_count[skill] for skill, n in count(casts).items() if skill in plan):
            continue                         # a skill is scheduled, not dropped: a plan that casts a skill it places less often than the rotation does (its hits land after the fight, or the next cast never comes)
                                             # is not offered (a skill it merely pushes - its last cast slips past the end of the fight - is left to the full model)
        if any(n > base_edge[skill] for skill, n in edge(casts).items() if skill in plan):
            continue                         # (no cast squeezed into the last half second of the fight)
        intended = sum(chain_value(sk, search, G, slack, plan[sk.id]) - chain_value(sk, search, G, slack, [c.start for c in sk.casts]) for sk in skills if sk.id in plan)
        out.append((label, new, search.gain(search.rotation(None, casts)), casts, intended))
    out.sort(key=lambda x: -round(x[4] if RANK_INTENDED else x[2], 4))
    return out


FIRST = True
RANK_INTENDED = True   # proposals are tried in the order of the gain their chains were designed for (the realised rotation's estimate is the second key)
LATER_KEEP = 2     # proposals tried per round after the first
BEST_ROUNDS = 1    # the first rounds take the best proposal of the round, not the first that improves


def improve(run, ref, state, trace=None, builds=None, first=None, center=0.0):
    """The scheduler's turn after the climbs: from the best plan so far, propose schedules (``proposals``), evaluate the best ``SCHED_KEEP`` with the full model, adopt the best that raises the
    objective (and look again from the new plan: its stun windows, effect windows and end of the fight may have moved), at most ``builds`` full-model evaluations.  Returns the state."""
    entries, base, best, tried, proven = state
    builds = P.SCHED_BUILDS if builds is None else builds
    first = FIRST if first is None else first
    spent = 0
    for rnd in range(SCHED_ROUNDS):
        search = P.search_of(base, ref)
        winner = None
        first_now = first and rnd >= BEST_ROUNDS
        for label, new, estimate, _, _ in [p for p in proposals(search, entries, center) if p[2] >= SCHED_FLOOR][:SCHED_KEEP if rnd == 0 else LATER_KEEP]:
            if spent >= builds:
                break
            spent += 1
            model = run(new)
            score = P.objective(model, ref)
            if trace is not None:
                trace.append(((label,), estimate, score / best - 1, model.total_dps / base.total_dps - 1))
            if score > best * (1 + P.MIN_GAIN) and (winner is None or score > winner[2]):
                winner = (new, model, score)
                if first_now:
                    break
        if winner is None:
            break
        entries, base, best = winner
    return entries, base, best, tried, proven

