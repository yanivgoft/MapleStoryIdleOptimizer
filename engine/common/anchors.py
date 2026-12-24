"""The ANCHORING SWEEP: every attack cast tried at the start of the strongest windows of its OWN value curve, each judged on its own by the full model (owner decision, 2026-12-23).

The climbs rank their candidates by a cheap estimate, evaluate the first few and end when none improves; the scheduler's chains average the value over the drift of a basic attack.  Neither sees a move that
is worth its own full-model evaluation only because of WHERE one hit lands: Breakthrough 40-2 (FP Mage, Blaze Wizard), the second Meteor Shower cast at 37.8 s lands its three impacts at 38.9 - 39.05 s, inside
the player's own 0.7 s Poison Breath stun, just before the companion's 2.1 s stun (39.38 - 41.5 s) and the second Hexagon stack (40 s): one impact is worth ~93 there and ~231 at 40.0 - 41.0 s.  Cast at 38.9 s
its first impact lands at 40.09 s: +1.14 % of the boss branch, +0.8 % of the objective, nothing else moves - and no stage of the search ever evaluated it.

For every placeable attack skill and every cast ``sweep`` does, with nothing named (the value curve is the model's own ``impact_weight`` at the hits of that cast, whatever makes a moment worth more: a knockdown,
the player's AND the companion's stuns, a Hexagon step, an Old Music Box rise, Ring of Cycles, Charm, a buff's coverage ...):

1. the strongest WINDOWS of the curve ``V_j(start)`` (the objective gain of cast ``j`` started at ``start``: the sum over its scored hits, ``schedule.Skill.value``), chosen by ABSOLUTE value - the cells whose
   value is within ``PLATEAU_TOL`` of a peak, the best ``TOP_WINDOWS`` peaks - not by the steepness of a rising edge, between the cooldown limits of the neighbouring casts;
2. in each window the cast start that puts the FIRST hit just inside it (``MARGIN_MS`` after the window's start: the cast start is the anchor minus the skill's own hit delay, the hit pattern is the model's), and,
   when several hits must fit with slack (three Ifrit hits, 4 s apart, in a 10 s knockdown window), the MIDDLE of the feasible range;
3. every such (skill, cast, anchor) is a floor of the hold (a plain floor, the cast starts at the first free moment after it; and, when the rotation lands it more than ``EXACT_MS`` late, a floor that is WAITED for:
   ``timeline.ANCHOR_EXACT_REASON``), judged by the FULL model on its own: accepted when the weighted objective rises.  A cast that cannot fit simply is not chosen;
4. CASCADE REPAIR: a move that shifts another skill's hits across a window edge (Meteor moved by -0.17 s, Ifrit's floor then falls into a 0.62 s flame sweep, its start moves +0.45 s and a hit crosses the window's
   end) is retried TOGETHER with that skill one / two slots (a slot = the basic attack) earlier / later and the pair judged;
5. coordinate descent: sweep over the skills (the largest own-value potential first) until no skill improves or ``ANCHOR_BUILDS`` full-model builds are spent.

Only accepted improvements change the plan: the result is never below the plan it starts from.  Total DPS decides nothing.
"""
from . import placement as P, schedule as S
from .pipeline import _estimate
from .timeline import ANCHOR_REASON, ANCHOR_EXACT_REASON, FIELD_REASON

TOP_WINDOWS = 3          # strongest windows tried per cast
PLATEAU_TOL = 0.03       # a window = the contiguous start cells whose value is within this share of its peak
SEPARATION_MS = 1500     # two windows of one cast are at least this far apart
MARGIN_MS = 100          # the first hit lands this far inside the window
MIN_DELTA = 1e-3         # a window is only worth a build when the cast's own hits promise this much of the objective more there than where they are now
MIN_MOVE_MS = 150        # a candidate that would move the cast by less is no move
EXACT_MS = 150           # the rotation lands a floor later than this after it: the waited-for floor is tried too
RECENTER_MS = 500        # a cast whose own value is on a plateau but closer than this to its edge is moved to the middle of the plateau when that costs (almost) nothing
RECENTER_TOL = 5e-4      # ... less than this share of the objective (the sweep never returns less than it was given)
MIN_COOLDOWN_MS = 2500   # a skill cast on cooldown more often than this is not anchored (its casts are not placements)
MAX_CASTS = 6            # ... nor one with more casts than this in the fight
SLOTS = (-1, 1, -2, 2)   # the repaired skill's moves, in basic attacks
REPAIRS = 2              # skills repaired together with one failed move
FIELD_DELTAS = (300, 600, 900, 1200, 1500)      # the field scan's offsets of a cast time, each earlier and later (the rotation snaps them to its own slots: duplicates are not judged)


def windows(V, lo, hi):
    """``[(peak, start cell, end cell)]`` of the strongest windows of the start-value curve ``V`` between the cells ``lo`` and ``hi``: peaks by absolute value, each with the contiguous cells within
    ``PLATEAU_TOL`` of it, at least ``SEPARATION_MS`` apart, at most ``TOP_WINDOWS``."""
    step = P.GRID_MS
    sep = max(1, SEPARATION_MS // step)
    taken = set()
    out = []
    order = sorted(range(max(0, lo), min(len(V) - 1, hi) + 1), key=lambda g: (-V[g], g))
    for g in order:
        if V[g] <= 0 or len(out) >= TOP_WINDOWS:
            break
        if g in taken:
            continue
        keep = V[g] * (1 - PLATEAU_TOL)
        a = b = g
        while a - 1 >= lo and V[a - 1] >= keep:
            a -= 1
        while b + 1 <= hi and b + 1 < len(V) and V[b + 1] >= keep:
            b += 1
        out.append((V[g], a, b))
        taken.update(range(a - sep, b + sep + 1))
    return out


def candidates(search, skill, j, cast, G, chain=False):
    """``[(own gain, cast start ms, label, chain)]`` for cast ``j`` of ``skill`` (a ``schedule.Skill``): the start of every strong window of its own value curve and, in a wide one, its middle; the own gain is the
    objective gain the cast's own hits promise there over where they are now (``MIN_DELTA`` and up).  ``chain`` (the second sweep) adds the moves PAST the cooldown limit of the next cast - it is pushed by the
    cooldown - and the start that puts the next cast at the start / in the middle of ITS strongest window (flagged ``chain`` in the last element)."""
    # a pure function of the probed model and the module's tuning: the sweep asks again after every candidate that failed (the base model is unchanged: 20 of 23 calls of a Chapter Boss compute),
    # so the answer is remembered on the search itself (it lives as long as the search does: ``placement.search_of`` keeps four)
    memo_key = ("candidates", skill.id, j, chain, TOP_WINDOWS, PLATEAU_TOL, SEPARATION_MS, MARGIN_MS, MIN_DELTA, MIN_MOVE_MS, RECENTER_MS, MIN_COOLDOWN_MS, G)
    found = search.memo.get(memo_key)
    if found is None:
        found = search.memo[memo_key] = _candidates(search, skill, j, cast, G, chain)
    return list(found)


def _candidates(search, skill, j, cast, G, chain):
    V = skill.value(search, j, G)
    casts = search.casts_of[skill.id]
    lo = (casts[j - 1].start + skill.cd) // P.GRID_MS if j else 0
    end = (search.end - 500 - skill.lead) // P.GRID_MS
    hi = hi0 = ((casts[j + 1].start - skill.cd) // P.GRID_MS if j + 1 < len(casts) else end)
    cell = min(len(V) - 1, cast.start // P.GRID_MS)
    here = V[cell]
    if chain and j + 1 < len(casts):
        # THE CHAIN (2026-12-23): a cast moved past ``hi`` pushes the later casts of its skill by the cooldown - Meteor Shower's first cast in the first Blaze stun (6 s) puts the second at 39.1 s, inside the last
        # Blaze stun.  Beyond ``hi`` the curve is the gain of the whole chain (``_Search.gain`` of the rigid push), the later casts' hits included.
        V = list(V)
        for g in range(hi + 1, min(end, len(V) - 1) + 1):
            starts = [x.start for x in casts]
            starts[j] = g * P.GRID_MS
            for k in range(j + 1, len(starts)):
                starts[k] = max(starts[k], starts[k - 1] + skill.cd)
            V[g] = here + search.gain({skill.id: starts})
        hi = min(end, len(V) - 1)
    out = []
    for peak, a, b in windows(V, lo, hi):
        if peak - here < MIN_DELTA:
            if a <= cell <= b and (b - a) * P.GRID_MS >= 4 * P.GRID_MS and min(cell - a, b - cell) * P.GRID_MS < RECENTER_MS and abs((a + b) // 2 * P.GRID_MS - cast.start) >= MIN_MOVE_MS:
                out.append((0.0, ((a + b) // 2) * P.GRID_MS, "its hits in the middle of its window", False))          # (on the plateau, but at its edge: a jitter of a tenth of a second loses a hit)
            continue
        picks = [(a + max(1, MARGIN_MS // P.GRID_MS), "its first hit at the start of its strongest window")]
        if (b - a) * P.GRID_MS >= 3 * MARGIN_MS + 2 * P.GRID_MS:
            picks.insert(0, ((a + b) // 2, "its hits in the middle of its strongest window"))
        for g, label in picks:
            at = g * P.GRID_MS
            if abs(at - cast.start) >= MIN_MOVE_MS and at + skill.lead < search.end - P.GRID_MS * 5 and V[g] - here >= MIN_DELTA / 2:
                out.append((V[g] - here, at, label, g > hi0))
    # BACK-PROPAGATION along the cooldown chain: the cast after this one at the start of ITS strongest window sets this cast ``cooldown`` earlier (Meteor Shower's second cast at 39.0 s in the last Blaze stun asks
    # for the first at 6.0 s, in the first one): the plateau of this cast's own chain curve starts later (6.8 s) and puts the second one off its window
    if chain and j + 1 < len(casts):
        nxt = skill.value(search, j + 1, G)
        later = casts[j + 1]
        there = nxt[min(len(nxt) - 1, later.start // P.GRID_MS)]
        for peak, a, b in windows(nxt, 0, min(end, len(nxt) - 1)):
            if peak - there < MIN_DELTA:
                continue
            picks = [(a + max(1, MARGIN_MS // P.GRID_MS), "its next cast at the start of its strongest window")]
            if (b - a) * P.GRID_MS >= 3 * MARGIN_MS + 2 * P.GRID_MS:
                picks.insert(0, ((a + b) // 2, "its next cast in the middle of its strongest window"))
            for g, label in picks:
                at_next = g * P.GRID_MS
                at = at_next - skill.cd
                if at // P.GRID_MS < lo or at < 1 or abs(at - cast.start) < MIN_MOVE_MS or at + skill.lead >= search.end - P.GRID_MS * 5:
                    continue
                starts = [x.start for x in casts]
                starts[j] = at
                starts[j + 1] = max(at_next, at + skill.cd)
                for k in range(j + 2, len(starts)):
                    starts[k] = max(starts[k], starts[k - 1] + skill.cd)
                gain = search.gain({skill.id: starts})
                if gain >= MIN_DELTA:
                    out.append((gain, at, label, True))
    return out


def _sig(casts, end):
    return tuple((c.skill, c.start) for c in casts if c.start < end)


def _jobs(search, tried, fails=None, recenter=False, chain=False):
    """Every (own gain, skill id, cast number, anchor ms, label) worth a full-model build, largest promised gain first, then the recentering moves (gain 0).  Stunning skills are not moved by their own hits (their value is the stun they land,
    which only the full model sees; the stun alignment placed them); a skill cast on cooldown is not anchored."""
    G = search.end // P.GRID_MS + 2
    stun = set(search.stun_skills())
    jobs = []
    for a in P.placeable(search.t):
        casts = search.casts_of.get(a["id"], ())
        if a["id"] in stun or a["id"] in P.FROZEN or a["id"] not in search.owned or a["cd"] < MIN_COOLDOWN_MS or not 0 < len(casts) <= MAX_CASTS:
            continue
        skill = S.Skill(search, a)
        for j, cast in enumerate(casts):
            if j >= len(search.owned[a["id"]]):
                continue
            for gain, at, label, is_chain in candidates(search, skill, j, cast, G, chain):
                if (a["id"], j, at) not in tried and (gain == 0.0) == recenter:
                    jobs.append((gain, a["id"], j, at, label, is_chain))
    fails = fails or {}
    # a skill whose anchors keep failing is one whose own hits do not tell its value (a damage-over-time skill cut off by the fight's end, a poison stack the next skill needs ...): its promise counts for less
    jobs.sort(key=lambda x: (-round(x[0] / (1 + fails.get(x[1], 0)), 6), x[1], x[2], x[3]))
    return jobs                      # (the recentering moves all promise 0: skill, cast order)


def sweep(run, ref, entries, base, best, trace=None, builds=None, pinned=False):
    """The anchoring sweep from the plan ``entries`` (evaluated model ``base``, objective ``best``): returns ``(entries, model, objective)``, never below the plan it starts from.  Coordinate descent: the
    candidate (skill, cast, anchor) with the largest promised gain is judged first by the full model; the first that raises the objective is adopted and the candidates are read again from the new plan; the
    sweep ends when none does or the builds are spent.  ``pinned`` = the CLOSING sweep (2026-12-23, ``placement._pinned``; the first sweep is unchanged): every move holds the other casts where they are (``_Search.moved``), the
    candidates include the moves along the cooldown chain, and the field scan closes it."""
    state = [entries, base, best]
    start = tuple(state)
    budget = [(P.PIN_BUILDS if pinned else P.ANCHOR_BUILDS) if builds is None else builds]
    reserve = 0 if pinned else min(budget[0], P.RECENTER_BUILDS)
    tried = set()
    fails = {}
    for recenter in ((False,) if pinned else (False, True)):                  # the moves that promise a gain first, the recentering moves with the builds they have reserved
        while budget[0] > (0 if recenter else reserve):
            search = P.search_of(state[1], ref)
            jobs = _jobs(search, tried, fails, recenter, pinned)
            if not jobs:
                break
            gain, skill_id, j, at, label, is_chain = jobs[0]
            tried.add((skill_id, j, at))
            spent = budget[0]
            if not _judge_anchor(run, ref, state, search, skill_id, j, at, label, gain, budget, trace, pinned, is_chain):
                fails[skill_id] = fails.get(skill_id, 0) + spent - budget[0]
    got = tuple(state) if state[2] >= start[2] else start        # (a recentering that cost a hair is only kept with the gains that paid for it)
    return field_scan(run, ref, got, trace) if pinned else got


def field_skills(model):
    """The skills whose casts make a row that only a full build sees: ``{row: skill ids}`` of the class's ``FIELD_ROWS`` that this model has (``event_info["expected_rows"]``: no scored impacts, so no value curve)."""
    rows = getattr(model, "FIELD_ROWS", {})
    present = set(model.event_info.get("expected_rows", ())) if getattr(model, "event_info", None) else set()
    return {row: ids for row, ids in rows.items() if row in present}


def field_scan(run, ref, state, trace=None, builds=None):
    """The FIELD SCAN (2026-12-23): a row the probe cannot see - FP Mage's Mist Eruption fires 19.8 s after a Poison Mist / Flame Haze cast at the monsters (and the boss) standing in its field then, so the cast
    time that is worth most is a knife edge against the boss's walk and its stun windows - has no value on the curves.  Every cast of the skills behind such a row is moved ``FIELD_DELTAS`` earlier and later (the
    PINNED move: every other cast stays where it is), each move alone and pinned, the ones that give another rotation are judged by the FULL model, smallest offset first, at most ``FIELD_BUILDS`` builds; the best that raises the objective is
    adopted.  Returns ``(entries, model, objective)``, never below the plan it was given."""
    entries, base, best = state
    sources = {skill for ids in field_skills(base).values() for skill in ids} - set(P.FROZEN)
    if not sources:
        return state
    budget = P.FIELD_BUILDS if builds is None else builds
    search = P.search_of(base, ref)
    current = _sig(search.t.casts, search.end)
    seen = {current}
    names = search.curves.probe["names"]
    jobs = []
    for skill in sorted(sources):
        for j, cast in enumerate(search.casts_of.get(skill, ())):
            for delta in FIELD_DELTAS:
                for sign in (-1, 1):
                    floor = cast.start + sign * delta
                    if 1 <= floor < search.end - P.GRID_MS:
                        jobs.append((delta, skill, j, floor))
    jobs.sort()
    winner = None
    for delta, skill, j, floor in jobs:
        if budget <= 0:
            break
        entry = (skill, j, floor, FIELD_REASON)
        for plan in ((P.merge(entries, entry), search.moved(entries, entry, "anchors")) if P.pins_on("anchors") else (P.merge(entries, entry),)):
            sig = _sig(search.casts_under(plan), search.end)
            if sig in seen or budget <= 0:
                continue
            seen.add(sig)
            budget -= 1
            model = run(plan)
            score = P.objective(model, ref)
            if trace is not None:
                trace.append(((f"field scan {names.get(skill, skill)} cast {j + 1} {floor - search.casts_of[skill][j].start:+d} ms",), 0.0, score / best - 1, P.branch_change(model, base)))
            if score > best * (1 + P.MIN_GAIN) and (winner is None or score > winner[2]):
                winner = (plan, model, score)
    return winner if winner is not None else state


def _judge_anchor(run, ref, state, search, skill_id, j, at, label, gain, budget, trace, pinned=False, is_chain=False):
    """Cast ``j`` of ``skill_id`` anchored at ``at`` (a plain floor, then a waited-for one when the rotation lands the first late), then the cascade repairs of the move: the first plan that raises the
    objective is adopted (``state`` = [entries, model, objective]).  The SECOND sweep (``pinned``) judges the PINNED move - every other cast stays where it is, the slot the move frees takes a basic attack - and,
    for a move along the cooldown chain, the move alone as well; the better of the two forms that raises the objective is adopted."""
    entries, base, best = state
    current = _sig(search.t.casts, search.end)
    name = search.curves.probe["names"].get(skill_id, skill_id)
    seen = {current}

    def judge(plan, text, est):
        budget[0] -= 1
        model = run(plan)
        score = P.objective(model, ref)
        if trace is not None:
            trace.append(((text,), est, score / best - 1, P.branch_change(model, base)))
        if score > best * (1 + P.MIN_GAIN) or (gain == 0.0 and score >= best * (1 - RECENTER_TOL) and _sig(model.content.timeline.casts, search.end) != current):
            return plan, model, score
        return None

    plain_lands = None
    for reason in (ANCHOR_REASON, ANCHOR_EXACT_REASON):
        if budget[0] <= 0:
            return False
        entry = (skill_id, j, at, reason)
        trial = P.merge(entries, entry)
        moved = search.casts_under(trial)
        landed = [c.start for c in moved if c.skill == skill_id and c.start < search.end]
        lands = landed[j] if j < len(landed) else None
        if reason == ANCHOR_REASON:
            plain_lands = lands
        if reason == ANCHOR_EXACT_REASON and plain_lands is not None and abs(plain_lands - at) <= EXACT_MS:
            continue                        # (the plain floor already lands it)
        if pinned:
            forms = [(search.moved(entries, entry, "anchors"), f"anchor {name} cast {j + 1}, others pinned: {label}")]
            if is_chain:
                forms.append((trial, f"anchor {name} cast {j + 1}: {label}"))
        else:
            sig = _sig(moved, search.end)
            if sig in seen:
                continue                    # (the same rotation as one already judged)
            seen.add(sig)
            forms = [(trial, f"anchor {name} cast {j + 1}: {label}")]
        winners = []
        for plan, text in forms:
            if budget[0] <= 0:
                break
            if pinned:
                psig = _sig(search.casts_under(plan), search.end)
                if psig in seen:
                    continue                # (the same rotation as one already judged)
                seen.add(psig)
            got = judge(plan, text, gain)
            if got:
                winners.append(got)
        if winners:
            state[:] = list(max(winners, key=lambda w: w[2]))
            return True
        if pinned:
            continue
        # cascade repair: the move shifted other skills' hits - the worst-hit ones a slot or two earlier / later together with it, the pair judged
        for est, pair, why in _anchor_repairs(search, entries, skill_id, moved, trial):
            psig = _sig(search.casts_under(pair), search.end)
            if budget[0] <= 0:
                return False
            if psig in seen:
                continue
            seen.add(psig)
            got = judge(pair, f"anchor {name} cast {j + 1} + {why}", est)
            if got:
                state[:] = list(got)
                return True
    return False


def _anchor_repairs(search, entries, skill, moved, trial):
    """The pairs (the move + one other skill moved a slot or two) of the skills whose hits the move costs most, best estimate first: ``[(estimate, entries, label)]``."""
    slot = S.filler_ms(search) or 600
    after = search.rotation(None, moved)
    movable = {a["id"] for a in P.placeable(search.t)}
    hurt = []
    for other, starts in after.items():
        if other == skill or other not in movable:
            continue
        before = [c.start for c in search.casts_of.get(other, ())]
        if starts[:len(before)] == before:
            continue
        loss = search.gain({other: starts})
        number = next((j for j, (x, y) in enumerate(zip(starts, before)) if x != y), None)
        if loss < -5e-4 and number is not None:
            hurt.append((loss, other, number, starts[number]))
    hurt.sort()
    out = []
    names = search.curves.probe["names"]
    for loss, other, number, start in hurt[:REPAIRS]:
        best = None
        for d in SLOTS:
            pair = P.merge(trial, (other, number, start + d * slot, "anchor: cascade repair"))
            casts = search.casts_under(pair)
            est = _estimate(search, casts, pair)
            if best is None or est > best[0]:
                best = (est, pair, f"{names.get(other, other)} {d:+d} slot")
        if best is not None:
            out.append(best)
    out.sort(key=lambda x: -x[0])
    return out
