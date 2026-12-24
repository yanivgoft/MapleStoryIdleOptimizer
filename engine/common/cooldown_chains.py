"""What a SHORTER cooldown is worth, read off the plan the character already has (owner design, 2026-12-24: "we just need a smarter model for cooldowns").

A Stat values probe of Skill Cooldown Decrease used to play the baseline PLAN at the changed stat: a plan's floors do not hold every cast, so a cast that is ready earlier MOVES earlier, the skills around
it follow and an attack leaves its stun window (owner profile, Breakthrough 40-2: -1.49 %); the fix that followed took the better of that probe and the baseline schedule replayed (a patch: the number
was the better of two plays).  This module is the model.  It does not play the changed character through a placement search (most values give the same plan); it asks, SKILL BY SKILL, with every other
cast left where the baseline plan has it:

1. THE BASELINE CHAIN IS ALWAYS KEPT.  A skill's casts in the plan are a cooldown-spaced chain; a shorter cooldown keeps every chain that was feasible feasible.  A change of the chain counts only when
   the model itself plays it better than the plan's own chain at the same cooldown, so the value of a skill's change is never below 0 and never depends on how good the plan was.
2. WHAT THE SHORTER COOLDOWN OPENS (``proposals``).  Cast 0 stays where it is (its start was never bound by a cooldown); every later cast may start earlier than the plan has it by at most what k shorter
   cooldowns give, or be skipped ("fewer casts in better windows": two knockdown windows can beat three casts allowed by the frame) - mode "retime"; or every cast stays (and may move the same way) and up
   to ``EXTRAS`` MORE casts are added anywhere the other casts leave room - mode "extra" ("does the shorter cooldown allow ONE MORE cast inside the fight frame, and is it worth it?").  ``anchored_chain``
   is the cooldown-spaced dynamic programme of ``schedule.chain`` over exactly these options; a proposal is the best chain at the new cooldown when it differs from the best chain at the old one (same
   options, same free moments, same curves: whatever both can do cancels, so only what the cooldown adds is proposed).
3. THE CURVES ARE THE PLACEMENT'S OWN.  The value of a cast started at a moment is the sum of its scored hits on the model's per-impact weight curves (``schedule.Skill.value``: stun / knockdown windows
   of the boss, the pack and the companion, Hexagon / Charm / Infinity windows ...) NET of the basic attacks its animation replaces (``pipeline.opportunity``: "the basic attacks fill the blanks"),
   averaged over the one-basic-attack drift of a floor (``Skill.expected``), read from ONE probe build of the baseline plan, with the baseline's own branch totals as reference, so the unit is the weighted
   relative growth of the Stat values rows.  A cast needs room for its drift (a cast may start one basic attack after its floor and must not run into the next pinned cast).
4. SKILLS THAT ARE ONE SKILL.  A row the probe cannot see (``FIELD_ROWS``: FP Mage's Mist Eruption fires up to 20 s after a Poison Mist / Flame Haze cast) belongs to the casts of the skills behind it: its
   timed hits are attached to the last such cast before them, so a Poison Mist cast is valued with the eruption it makes wherever it moves.
5. BUFFS.  A self-buff whose effect is in the weights (Attack, Final Damage ...) is a chain too, valued by the model's own window machinery (``pipeline.window_gain``: every scored impact the window covers,
   re-weighted with the buff's effect spans where the window puts them, the companion's snapshot included): a shorter cooldown can recast the buff earlier or once more, and the value is the extra coverage of
   the damage that is already placed, net of the basic attacks the cast replaces.  Windows never overlap (a recast inside a window adds nothing: the spacing is the longer of cooldown and window).
6. THE CURVES PROPOSE, THE MODEL DISPOSES.  The curves see a skill's own hits only: a stun, a poison stack a fire hit eats, the state a rotation rule reads are invisible to them (a Creeping Toxin cast moved
   to a window the curves like: +1.4 % estimated, -0.46 % played; Hero's extra Puncture: +0.1 / -2.4 %).  So the estimate only RANKS the proposals and decides which are worth a build; the number of a
   proposal is the model's own, ONE build: the baseline plan with that skill's chain changed and every other cast pinned (``Chains.entries``) minus the same schedule without the change (the replay at the new
   cooldown), and it counts only when positive.  The stunning skills of the Chapter Breakthrough (their value is the stun they land) are only ever proposed an extra cast; Attack Speed buffs (the rotation,
   not the weights, feel them) are not proposed at all.
7. THE CLOSED FORM.  What the model computes from the cooldown WITHOUT the timeline (a buff's time-averaged uptime, the Mist Eruption of the pack phase, FP Mage's stack ramps ...) is read from the same
   replay: the baseline schedule at the new cooldown, every cast pinned at its baseline start, so nothing on the timeline can move.  A closed-form change below 0 is the model's inconsistency
   (rate-based averages next to a schedule that is not played at that rate; the Basic Attack row of a class whose skills fill the action budget at +15 s), not a loss of the player, and is left out.

Nothing here names a skill or a class.  ``Chains.of(base)`` is built once per character (one probe build); ``proposals(cdr)`` is the cheap part (dynamic programmes, no build); the model builds are
``_Base.cooldown_block``'s (the replay + at most ``MAX_VERIFY`` proposals).
"""
import copy
from math import ceil

from . import placement as P, schedule as S, pipeline as PL
from .timeline import player_actions, apply_order, order_of, PIN_REASON, PIN_TAG

GRID = P.GRID_MS
EXTRAS = 2                  # casts a skill may gain at most (the second one only where the first is feasible too)
NEG = float("-inf")
NEVER = P.NEVER_MS
MIN_GAIN = 1e-9             # a chain change worth less than this share of the objective is no change


def anchored_chain(V, free, spacing, slots, extras, Vx=None, skip=True):
    """Best cooldown-spaced chain of casts on the grid: ``(value, [cell of each cast])``.

    ``V[g]`` = value of a cast started at cell ``g`` (only positive ones are used), ``free[g]`` = a cast may start there, ``spacing`` = cells between two casts (>= 1).  ``slots`` = ``[(lo, hi)]``:
    the allowed start cells of the BASELINE casts, in time order - each is used at most once, in order, and may be skipped (cast fewer times);  ``extras`` = how many MORE casts may start at any free cell
    (``Vx`` their value curve, default ``V``).  ``skip`` False: every baseline slot must be used (the chain is the plan's casts, each moved within its range, plus the extras).  Dynamic programme over (baseline
    slots consumed, extras used, last cell) with prefix maxima, like ``schedule.chain``; ties go to the earlier chain."""
    G = len(V)
    K = len(slots)
    Vx = V if Vx is None else Vx
    states = [(k, e) for k in range(K + 1) for e in range(extras + 1)]
    F = {s: [NEG] * G for s in states}
    PM = {s: [NEG] * G for s in states}
    PA = {s: [None] * G for s in states}                         # the cell where PM is reached
    back = {s: [None] * G for s in states}                       # F[s][g] -> (previous state, previous cell) | None (first cast)
    for g in range(G):
        if free[g] and (not skip or V[g] > 0 or Vx[g] > 0):
            gp = g - spacing
            for j, (lo, hi) in enumerate(slots):
                if not lo <= g <= hi or (skip and V[g] <= 0):
                    continue
                for e in range(extras + 1):
                    best, where = (0.0, None) if (e == 0 and (skip or j == 0)) else (NEG, None)          # the empty chain starts only without extras
                    if gp >= 0:
                        for k0 in (range(j + 1) if skip else (j,)):
                            v = PM[(k0, e)][gp]
                            if v > best:
                                best, where = v, ((k0, e), PA[(k0, e)][gp])
                    if best > NEG:
                        cand = best + V[g] * (1 + 1e-9 * (1 - g / G))
                        if cand > F[(j + 1, e)][g]:
                            F[(j + 1, e)][g], back[(j + 1, e)][g] = cand, where
            if Vx[g] > 0:
                for e in range(extras):
                    for k in range(K + 1):
                        best, where = (0.0, None) if (k == 0 and e == 0) else (NEG, None)
                        if gp >= 0:
                            v = PM[(k, e)][gp]
                            if v > best:
                                best, where = v, ((k, e), PA[(k, e)][gp])
                        if best > NEG:
                            cand = best + Vx[g] * (1 + 1e-9 * (1 - g / G))
                            if cand > F[(k, e + 1)][g]:
                                F[(k, e + 1)][g], back[(k, e + 1)][g] = cand, where
        for s in states:
            prev = PM[s][g - 1] if g else NEG
            if F[s][g] > prev:                                   # (strictly: the earliest cell of equal values)
                PM[s][g], PA[s][g] = F[s][g], g
            else:
                PM[s][g], PA[s][g] = prev, (PA[s][g - 1] if g else None)
    best, end = (0.0 if skip else NEG), None
    for s in states:
        if not skip and s[0] != K:
            continue
        if (PM[s][G - 1] > best * (1 + 1e-12) + 1e-300) if skip else (PM[s][G - 1] > best):
            best, end = PM[s][G - 1], (s, PA[s][G - 1])
    if end is None:
        return 0.0, []
    out = []
    state, cell = end
    while cell is not None:
        out.append(cell)
        state, cell = back[state][cell] or (None, None)
    out.reverse()
    return sum(V[g] for g in out), out


def retime(V, Vx, free, cells, cd_ms, old_ms, step, extras=0, skip=True):
    """The best chain at cooldown ``cd_ms`` (``anchored_chain``) when the plan's casts are at ``cells`` (grid of ``step`` ms) and the cooldown was ``old_ms``: the first cast stays, cast ``k`` may start
    earlier than the plan has it by at most ``k`` times the cooldown gained, or be skipped, up to ``EXTRAS`` more anywhere."""
    reach = max(1, -(-(old_ms - cd_ms) // step)) if cd_ms < old_ms else 0
    slots = [(cells[0], cells[0])] + [(max(0, b - k * reach - 1), b) for k, b in enumerate(cells[1:], 1)]
    return anchored_chain(V, free, max(1, cd_ms // step), slots, extras, Vx, skip)


def _clone_view(search, which):
    """``search`` whose curves count ONE branch only (``which`` = "boss" / "normal"): the value of a hit is its row's share of that branch, by the phase the hit lands in."""
    view = copy.copy(search)
    c = copy.copy(search.curves)
    c.grid = {}
    c.unit = {k: ((ub, 0.0) if which == "boss" else (0.0, un)) for k, (ub, un) in search.curves.unit.items()}
    view.curves = c
    return view


class Chains:
    """The cooldown valuation of one character, from its baseline model: ``base`` = ``engine.sensitivity._Base`` (baseline plan chosen).  Built once; ``None`` from ``Chains.of`` when the content has
    no cast timeline / no scored hits to read."""

    @classmethod
    def of(cls, base):
        if base.naive or not getattr(base.model.content, "timeline", None):
            return None
        from .timeline import timeline_on
        if base.model.content_type in P.NOT_PLACED + P.NO_WAITING or not timeline_on(base.inputs.get("timeline_mode")):
            return None
        probe = base.module.model(dict(base.inputs, _probe=True))             # the one build: the baseline plan with its probe (the value curves)
        if probe.content.timeline is None or not getattr(probe, "probe", None) or not probe.probe["rows"]:
            return None
        return cls(base, probe)

    def __init__(self, base, probe):
        self.base, self.model = base, probe
        self.ref = (base.boss_only, base.normal_only)
        self.search = search = P._Search(probe, self.ref)
        self.t = search.t
        self.end = search.end
        self.G = G = self.end // GRID + 2
        self.hold = tuple(probe.raw_inputs.get("timeline_hold") or ())
        self.boss_ms = round(1000 * probe.content.boss_appear)
        self.slack = S.filler_ms(search)
        self.group_of = {a["id"]: a.get("group", a["id"]) for a in self.t.actions}
        self.linked = self._link_rows()
        self.views = {"all": search, "boss": _clone_view(search, "boss"), "normal": _clone_view(search, "normal")}
        self.opp = {name: PL.opportunity(view, G) for name, view in self.views.items()}
        self.stun = set(search.stun_skills())
        self.cds = {a["id"]: a["cd"] for a in self.t.actions}
        self._templates = {}
        self._skills = {}
        self._buff_data = {}
        self._busy = S.blocked(search, G)

    # ---- the skills behind a row the probe cannot see ------------------------------------------------------------------------------------------
    def _link_rows(self):
        """``FIELD_ROWS`` (``{row: skill ids}``) whose timed hits are attached to the casts of those skills: the hit belongs to the last cast of any of them that began before it (``owned``, the
        same rule as the skills' own rows).  The row gets a value unit like every probed row (its branch DPS per unit of impact weight).  Returns the linked row keys."""
        search, model = self.search, self.model
        rows = getattr(model, "FIELD_ROWS", None) or {}
        samples_of = getattr(model, "impact_samples", {})
        done = []
        c = search.curves
        nw = P.branch_weight(model)
        for row, ids in rows.items():
            if row not in samples_of or row in c.probe["rows"]:
                continue
            samples, (boss, normal) = samples_of[row]
            casts = sorted(((cast.start, sid, j) for sid in ids for j, cast in enumerate(search.casts_of.get(sid, ()))), key=lambda x: x[0])
            if not casts or not samples or not all(sid in search.owned for _, sid, _ in casts):
                continue
            sb = sum(w for at, w in samples if at >= c.split)
            sn = sum(w for at, w in samples if not c.split or at < c.split)
            ub = (1 - nw) * boss / (sb * self.ref[0]) if sb and self.ref[0] else 0.0
            un = nw * normal / (sn * self.ref[1]) if sn and self.ref[1] else 0.0
            if not (ub or un):
                continue
            starts = [x[0] for x in casts]
            from bisect import bisect_right
            c.unit[row] = (ub, un)
            for at, _ in samples:
                i = bisect_right(starts, at) - 1
                if i < 0:
                    continue
                start, sid, j = casts[i]
                search.owned[sid][j].append((row, at - start))
            done.append(row)
        return done

    # ---- the value of one cast of one skill ----------------------------------------------------------------------------------------------------
    def template(self, sid):
        """The hit pattern ``[(row, offset)]`` of a FULL cast of ``sid``: the cast of the plan with the most scored hits (the last one may be cut by the fight's end)."""
        if sid not in self._templates:
            owned = self.search.owned.get(sid) or []
            self._templates[sid] = list(max(owned, key=len)) if owned else []
        return self._templates[sid]

    def skill(self, sid, view="all"):
        """``schedule.Skill`` of ``sid`` on the curves of ``view`` with the full hit pattern for every cast (net values, ``pipeline.opportunity``)."""
        key = (sid, view)
        if key not in self._skills:
            v = self.views[view]
            action = next(a for a in self.t.actions if a["id"] == sid)
            sk = S.Skill(v, action, self.opp[view])
            sk.owned = [self.template(sid)]
            self._skills[key] = sk
        return self._skills[key]

    def curve(self, sid, view="all"):
        """``V[g]``: the net value of a cast of ``sid`` floored at cell ``g``, averaged over the drift of a basic attack."""
        sk = self.skill(sid, view)
        v = self.views[view]
        return sk.expected(v, 0, self.G, self.slack // GRID) if self.slack else sk.value(v, 0, self.G)

    def busy_without(self, sid):
        """Cells the other skills' casts of the plan (and the pinned skills' animations) take: a cast of ``sid`` may not start where its animation would overlap one."""
        busy = list(self._busy)
        for c in self.t.casts:
            if c.start < self.end and not c.basic and c.skill != sid:
                for g in range(ceil(c.start / GRID), min(len(busy), c.release // GRID)):          # (rounded INWARD: two animations that touch do not overlap)
                    busy[g] = True
        return busy

    def actions_at(self, cdr):
        """The timeline's actions at another Skill Cooldown Decrease (the cooldowns of every skill, in the plan's priority order)."""
        d = dict(self.model.raw_inputs, skill_cooldown_decrease=cdr)
        return apply_order(tuple(player_actions(self.t.job, d, self.boss_ms)), order_of(self.hold))

    # ---- one skill's chains ---------------------------------------------------------------------------------------------------------------------------
    def _free(self, sid, sk, cast_cells):
        """``free[g]``: a cast of ``sid`` floored at cell ``g`` can run to its end - with the drift of a basic attack - between the other casts of the plan; the plan's own casts always can."""
        mask = S._mask(self.busy_without(sid), sk, 2 * self.slack, self.G)      # (the cast may start up to one basic attack after its floor: leave room for that too)
        for g in cast_cells:
            mask[g] = True
        return mask

    def _curves(self, sid):
        sk = self.skill(sid)
        lead = sk.lead or min((off for _, off in self.template(sid)), default=0)
        late = (self.end - S.END_MARGIN_MS - lead) // GRID
        V = self.curve(sid)
        return sk, V, [v if g <= late else 0.0 for g, v in enumerate(V)]

    def chain(self, sid, cd_ms, mode):
        """``(value, cells)`` of the best chain of ``sid`` at cooldown ``cd_ms`` among the options of the module docstring.  ``mode`` "retime": the first cast stays, cast ``k`` may start earlier than the plan
        has it by at most what ``k`` shorter cooldowns can give or be skipped, no extra cast; "extra": every cast of the plan is kept (and may move the same way), up to ``EXTRAS`` more casts anywhere."""
        sk, V, Vx = self._curves(sid)
        cast_cells = [c.start // GRID for c in self.search.casts_of[sid]]
        free = self._free(sid, sk, cast_cells)
        if mode == "retime":
            return retime(V, Vx, free, cast_cells, cd_ms, self.cds[sid], GRID)
        return retime(V, Vx, free, cast_cells, cd_ms, self.cds[sid], GRID, extras=EXTRAS, skip=False)

    def skills_to_value(self):
        """The skills whose casts this model moves: placeable attacks with scored hits, alone in their cooldown group.  The stunning skills of the Chapter Breakthrough are in the list (``self.stun``) but only
        ever get an EXTRA cast proposed: their value is the stun they land, which the curves do not see."""
        t, search = self.t, self.search
        alone = {}
        for a in t.actions:
            alone[a.get("group", a["id"])] = alone.get(a.get("group", a["id"]), 0) + 1
        return [a for a in P.placeable(t) if a["id"] in search.owned and search.casts_of.get(a["id"]) and a["id"] not in P.FROZEN
                and alone[a.get("group", a["id"])] == 1 and self.template(a["id"])]

    # ---- the self-buffs ---------------------------------------------------------------------------------------------------------------------------------
    def buffs_to_value(self):
        """The self-buffs whose effect is in the weights (Attack, Final Damage ...; ``pipeline.weighted_buffs``) with a cooldown and casts in the plan."""
        return [a for a in PL.weighted_buffs(self.search) if a["cd"] and a["id"] not in P.FROZEN]

    def buff_data(self, a):
        """``dict(nodes, values, free, cells, length)`` of buff ``a`` on the node grid of ``pipeline`` (``NODE_MS``): ``values[i]`` = the gain of ONE window of the buff started at ``nodes[i]`` over no window of
        that buff - every scored impact it covers re-weighted by the model's own weight function with the other buffs where the plan has them, plus the companion's snapshot - net of the basic attacks the
        cast replaces (``pipeline.buff_entries``' own values); ``free[i]``: no other cast's animation overlaps; ``cells`` = the plan's casts as node indices; ``length`` = the window's length.  None without a window."""
        sid = a["id"]
        if sid in self._buff_data:
            return self._buff_data[sid]
        search, t = self.search, self.t
        template = PL._template(search, sid)
        out = None
        casts = search.casts_of.get(sid)
        if template and casts:
            hits, ats = PL.hit_list(search)
            weight = search.curves.probe["weight"]
            first = min(c.start for c in casts)
            step = PL.NODE_MS
            nodes = list(range(first, search.end - 500, step))
            dur = max(c.release - c.start for c in casts)
            saved = {k: t.effects[k] for k in template}
            t.effects.update({k: [] for k in template})
            try:
                off = [weight(at, key) for at, key, _ in hits]
            finally:
                t.effects.update(saved)
            ids = {b["id"] for b in self.buffs_to_value()}
            attack_cells = [(c.start, c.release) for c in t.casts if c.start < search.end and not c.basic and c.skill not in ids]
            filler, length = self.opp["all"] if self.opp["all"] else (None, 0)
            values, free = [], []
            for s0 in nodes:
                g = PL.window_gain(search, hits, ats, sid, template, [s0], off)
                if filler is not None:
                    g -= (dur / length if length else 0.0) * filler[min(len(filler) - 1, s0 // GRID)]
                values.append(g)
                free.append(not any(a0 < s0 + dur and s0 < b0 for a0, b0 in attack_cells))
            cells = [min(len(nodes) - 1, max(0, round((c.start - first) / step))) for c in casts]
            for i in cells:
                free[i] = True
            out = dict(nodes=nodes, values=values, free=free, cells=cells, length=max(ln for _, ln, _ in template.values()), first=first, step=step)
        self._buff_data[sid] = out
        return out

    def chain_value(self, sid, cells, view="all"):
        v = self.curve(sid, view)
        return sum(v[g] for g in cells)

    def proposals(self, cdr):
        """The chain changes the shorter cooldown (``cdr`` = the new Skill Cooldown Decrease) opens, best estimate first: ``[dict(skill, kind, cooldown, old, new, est, boss, normal, stun)]``
        (``old`` / ``new`` = start ms of the plan's casts / of the proposed chain; ``est`` = the gain on the curves in the weighted unit of the Stat values rows).  Estimates only: nothing is built."""
        actions = {a["id"]: a for a in self.actions_at(cdr)}
        found = []
        for a in self.skills_to_value():
            sid = a["id"]
            old, new = self.cds[sid], actions[sid]["cd"]
            if new >= old:
                continue
            stunning = sid in self.stun
            base_cells = [c.start // GRID for c in self.search.casts_of[sid]]
            exact = {c.start // GRID: c.start for c in self.search.casts_of[sid]}              # (a cast that stays keeps its exact start, not its cell's)
            for kind in ("retime", "extra"):
                if stunning and kind == "retime":
                    continue
                v0, c0 = self.chain(sid, old, kind)
                v1, c1 = self.chain(sid, new, kind)
                if c1 == base_cells or c1 == c0 or (kind == "retime" and len(c1) >= len(base_cells)):
                    continue                                          # ("retime" = fewer casts in better windows: a chain with every cast and some moved is the "extra" mode's)
                gain = {name: self.chain_value(sid, c1, name) - self.chain_value(sid, c0, name) for name in ("boss", "normal")}
                est = gain["boss"] + gain["normal"]
                if est > MIN_GAIN or stunning:
                    found.append(dict(skill=sid, kind=kind, cooldown=(old, new), old=[c.start for c in self.search.casts_of[sid]], new=[exact.get(g, g * GRID) for g in c1], est=est, stun=stunning, **gain))
        for a in self.buffs_to_value():
            sid = a["id"]
            old, new = self.cds[sid], actions[sid]["cd"]
            data = self.buff_data(a)
            if new >= old or data is None:
                continue
            length, step = data["length"], data["step"]
            if max(new, length) >= max(old, length):
                continue                                                   # (the window outlasts the cooldown: a recast inside it adds nothing)
            V = data["values"]
            Vx = list(V)
            cells = data["cells"]
            exact = {n: c.start for n, c in zip(cells, self.search.casts_of[sid])}
            old_eff, new_eff = max(old, length), max(new, length)
            for kind in ("retime", "extra"):
                extras = EXTRAS if kind == "extra" else 0
                v0, c0 = retime(V, Vx, data["free"], cells, old_eff, old_eff, step, extras, kind == "retime")
                v1, c1 = retime(V, Vx, data["free"], cells, new_eff, old_eff, step, extras, kind == "retime")
                if c1 == cells or c1 == c0 or (kind == "retime" and len(c1) >= len(cells)):
                    continue
                est = sum(V[i] for i in c1) - sum(V[i] for i in c0)
                if est > MIN_GAIN:
                    found.append(dict(skill=sid, kind=kind, cooldown=(old, new), old=[c.start for c in self.search.casts_of[sid]], new=[exact.get(i, data["first"] + i * step) for i in c1],
                                      est=est, boss=0.0, normal=0.0, stun=False, buff=True))
        found.sort(key=lambda p: (-round(p["est"], 9), p["skill"], p["kind"]))
        return found

    # ---- a proposal as a plan the model can play -------------------------------------------------------------------------------------------------------
    def entries(self, proposal):
        """``timeline_hold`` entries that play the baseline plan with ONE skill's chain changed (``joint_entries`` of one proposal)."""
        return self.joint_entries([proposal])

    def joint_entries(self, proposals):
        """``timeline_hold`` entries that play the baseline plan with the chains of ``proposals`` (one per skill) changed: every other non-basic cast pinned at its baseline start (``timeline.Pin``: the
        slot a move frees takes a basic attack, never the next ready skill), no cast beyond the baseline's for the skills that stay, each changed skill's casts as floors at the proposed starts (the rotation
        starts each at the first free moment after its floor, cooldown and animations permitting) and no cast of it after the proposed chain."""
        ids = {p["skill"] for p in proposals}
        basics = {a["id"] for a in self.t.actions if a["basic"]}
        out = [e for e in self.base.pinned_replay(False) if not (isinstance(e[0], int) and (e[0] in basics or e[0] in ids))]
        for p in proposals:
            mine = [(p["skill"], j, int(at), "a shorter cooldown allows it") for j, at in enumerate(p["new"])]
            mine.append((p["skill"], len(mine), NEVER, PIN_REASON, PIN_TAG))
            out += mine
        return tuple(out)
