"""Value-window placement of attack casts (owner, 2026-12-17; generalises the phase-aware boss-arrival hold of 2026-12-16).

The rotation (``timeline.rotate``) casts every skill as early as it can.  A real player delays a cast to where its impacts are worth the most: right after a stun lands on the boss (Status
Effect Damage), inside a Boss KO window, once the boss has arrived, at a higher Hexagon / Charm stack, inside a buff / Candle / Horn Flute window ...  The model scores every impact itself
(``event_damage.project``: ``impact_weight``), so the search uses that very scoring:

1. ``project`` exposes its own per-impact weight function and each row's samples (``model.probe``, only for ``_probe`` builds).  The value of one impact of a row = (its share of Total DPS
   per unit of weight) x ``impact_weight(at, row)``; scanned on a 100 ms grid it gives the VALUE CURVE of every placeable skill's rows, and the rising edges of that curve (refined to the
   millisecond) are the value-window boundaries to aim at.  Nothing is named here: stun windows, KO windows, the boss arrival, Hexagon / Charm / Candle / Horn / Rainbow / Ring / MP / buff
   windows all appear because they move the model's own weight.
2. Candidates = (skill, cast number, earliest start): the cast of a non-basic, non-buff attack skill waits for a boundary (its first impact lands on it).  Stage 1 ranks them cheaply (the
   skill's shifted impacts re-valued on the curve, its later casts pushed by the cooldown, impacts past the fight end dropped); the best ones - and the boss-arrival rule of 2026-12-16 for every skill
   cast before the boss, whose benefit often lies in the casts it frees - go to stage 2: the EXACT rotation under that floor (``rotate_with_potion``: cooldowns, animation locks, MP, potions) with
   every skill's moved hits re-valued.  The best few are then evaluated with the FULL model (``build``) and the best delay is kept only when Total DPS rises - exactly the model's own number, no
   side formula.  Repeat to a fixed point (bounded number of passes and full-model evaluations), re-deriving the following casts each time (the delayed cooldown shifts that skill's later casts
   and everything queued behind it - ``rotate``'s ``holds``).
3. The result is a tuple of ``(skill id, cast number, earliest start ms, reason)`` - the internal input ``timeline_hold``; Sensitivity blocks and cube pricing reuse it, so every row
   compares the same placement.  A bare skill id (the 2026-12-16 form) still means "the first cast waits for the boss".

The search only ever accepts improvements: the result is never below the plain rotation.  Average mode (no timeline) holds nothing.
"""
from bisect import bisect_right

from .timeline import timeline_on, EFFECTS, INFINITY, hold_floors, rotate_with_potion

GRID_MS = 100            # resolution of the value curve scan
MAX_PASSES = 6           # accepted delays (each pass accepts at most one)
EVAL_PER_PASS = 3        # full-model evaluations of the best-ranked candidates per pass
MAX_BUILDS = 8           # full-model evaluations in total (the cost bound of one search: ~0.1 s each in the slowest class)
STAGE1_KEEP = 10         # candidates (by their own rows' estimate) whose whole rotation is re-derived exactly
LEGACY_FLOOR = -5e-3     # the boss-arrival rule is tried even when its own-rows estimate is not positive, unless it is clearly harmful (below this share)
MIN_PROXY = 2e-4         # a candidate whose estimated gain is below this share of Total DPS is not worth a model run
MIN_GAIN = 1e-4          # a delay is kept only when Total DPS rises by at least this share (a neutral shuffle is noise, not a plan)
MAX_EDGES = 24           # strongest rising edges per skill
EDGE_STEP = 0.003        # relative rise of the value curve that counts as a boundary

NOT_PLACED = ("PvP", "Chapter Hunt")     # PvP: a duel the opponent can end early (is waiting allowed / wise?) - an owner question, not applied; Chapter Hunt: continuous, no timeline

_CACHE = {}
_CACHE_SIZE = 256


def choose_hold(build, inputs):
    """Placement entries for these inputs.  ``build(inputs)`` -> an evaluated model (with ``total_dps`` and ``content.timeline``).  Memoised per (class, inputs)."""
    if not timeline_on(inputs.get("timeline_mode")) or inputs.get("content_type") in NOT_PLACED:
        return ()
    import json
    key = (getattr(build, "__module__", ""), getattr(build, "__qualname__", repr(build)), json.dumps(inputs, sort_keys=True, default=str))
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = _choose(build, inputs)
    return _CACHE[key]


def placeable(timeline):
    """Actions the search may delay: attacking non-basic skills without a self-buff effect (buffs are always cast first, at the start)."""
    return [a for a in timeline.actions if a["attack"] and not a["basic"] and a["id"] not in EFFECTS]


class _Curves:
    """Value curves of one probed model: ``(row, at) -> share of Total DPS one impact of that row at that moment is worth``."""

    def __init__(self, model):
        probe = self.probe = model.probe
        self.split, self.end = probe["split"], probe["end"]
        nw = 0.0 if model.monster_type == "pvp" else model.normal_weight
        self.unit = {}                      # row key -> (boss unit, normal unit): the row's DPS per unit of impact weight, blended by the branch weight
        for key, (_, samples, (boss, normal)) in probe["rows"].items():
            sb = sum(w for at, w in samples if at >= self.split)
            sn = sum(w for at, w in samples if not self.split or at < self.split)
            self.unit[key] = ((1 - nw) * boss / sb if sb else 0.0, nw * normal / sn if sn else 0.0)
        self.grid = {}

    def value(self, at, key):
        ub, un = self.unit[key]
        w = self.probe["weight"](at, key)
        return w * ((ub if at >= self.split else 0.0) + (un if (not self.split or at < self.split) else 0.0))

    def curve(self, key):
        if key not in self.grid:
            self.grid[key] = [self.value(i * GRID_MS, key) for i in range(self.end // GRID_MS + 2)]
        return self.grid[key]

    def at(self, key, ms):
        c = self.curve(key)
        return c[min(len(c) - 1, max(0, (ms + GRID_MS // 2) // GRID_MS))]

    def edges(self, keys, lo, hi):
        """Rising edges (ms, relative step) of the curves of ``keys`` in [lo, hi], strongest first, each refined to the millisecond."""
        found = {}
        for key in keys:
            c = self.curve(key)
            for i in range(max(1, lo // GRID_MS), min(len(c), hi // GRID_MS + 2)):
                before, after = c[i - 1], c[i]
                if after > before * (1 + EDGE_STEP) + 1e-300:
                    step = (after - before) / max(after, 1e-300)
                    a, b = (i - 1) * GRID_MS, i * GRID_MS               # the first millisecond where the value is above the middle of the step
                    half = (before + after) / 2
                    while b - a > 1:
                        mid = (a + b) // 2
                        if self.value(mid, key) > half:
                            b = mid
                        else:
                            a = mid
                    if found.get(b, 0) < step:
                        found[b] = step
        return sorted(found.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_EDGES]


def _reason(probe, at):
    """What the boundary at ``at`` (ms) is, from the model's own windows: the boss arrival, a stun, a knockdown, a buff / Infinity stack coming up, a Hexagon / Charm / Candle timer."""
    names = []
    if probe["split"] and abs(at - probe["split"]) <= 1:
        names.append("boss arrival")
    for actor, start, length, chance in probe["stuns"]:
        if abs(at - start) <= 2:
            names.append(f"{actor.lower()} stun")
    for lo, hi in probe["windows"]:
        if abs(at - 1000 * lo) <= 2:
            names.append("knockdown window")
    for (stat, skill), spans in probe["effects"].items():
        for start, stop, _ in spans:
            if abs(at - start) <= 2:
                names.append(f"{probe['names'].get(skill, skill)} up")
            elif skill in INFINITY and start < at < stop and abs((at - start) % 1000) <= 2:
                names.append("Infinity stack")
    horn = probe.get("horn")
    if horn and abs(at - horn[0]) <= 2:
        names.append("Horn Flute window")
    timers = probe["timers"]
    if "hexagon" in timers and at and at % 20000 <= 2:
        names.append("Hexagon stack")
    if "charm" in timers and at >= 10000 and at % 10000 <= 2:
        names.append("Charm window")
    if "candle" in probe["equipped"] and abs(at - 20000) <= 2:
        names.append("Candle window")
    if "ring_of_cycles" in probe["equipped"] and abs(at - 5000) <= 2:
        names.append("Ring of Cycles")
    return " + ".join(dict.fromkeys(names)) or "higher-value window"


class _Search:
    """One probed model: its value curves, the samples of every attack row grouped by the cast that made them, and the two-stage estimate of a candidate placement."""

    def __init__(self, model):
        self.model = model
        self.t = model.content.timeline
        self.curves = _Curves(model)
        self.end = self.curves.end
        self.total = model.total_dps or 1.0
        rows_of = {}
        for key, (skill, samples, _) in self.curves.probe["rows"].items():
            rows_of.setdefault(skill, []).append((key, samples))
        casts_of = {}
        for c in self.t.casts:
            if c.start < self.end:
                casts_of.setdefault(c.skill, []).append(c)
        self.rows_of, self.casts_of = rows_of, casts_of
        self.owned = {}                     # skill -> per cast: the (row, impact time) pairs it made (a hit belongs to the last cast that began before it: DoT ticks follow their cast)
        for skill, rows in rows_of.items():
            starts = [c.start for c in casts_of.get(skill, ())]
            if not starts:
                continue
            owned = [[] for _ in starts]
            for key, samples in rows:
                for at, _ in samples:
                    j = max(0, bisect_right(starts, at) - 1)
                    owned[j].append((key, at - starts[j]))
            self.owned[skill] = owned

    def gain(self, new_starts):
        """Estimated change of Total DPS (a share) when the casts of ``new_starts`` = {skill: start of its 1st, 2nd, ... cast} move: the hits of a cast keep their offsets from it (the 1st cast's
        offsets for an extra cast), a cast that no longer happens before the fight's end loses its hits, the extra casts of a skill that now fits one more add theirs."""
        c, total = self.curves, 0.0
        for skill, starts in new_starts.items():
            old = [x.start for x in self.casts_of.get(skill, ())]
            if starts[:len(old)] == old and len(starts) == len(old):
                continue
            owned = self.owned.get(skill, ())
            for j, offsets in enumerate(owned):
                total -= sum(c.at(key, old[j] + off) for key, off in offsets)
            for j, start in enumerate(starts):
                if owned:
                    for key, off in owned[j] if j < len(owned) else owned[-1]:
                        if start + off < self.end:
                            total += c.at(key, start + off)
        return total / self.total

    def lead(self, skill, number, cast):
        """Milliseconds from the start of cast ``number`` to its first scored impact (animation + the skill's own landing delay)."""
        offsets = [off for _, off in self.owned[skill][number]]
        return min(offsets) if offsets else ((cast.events[0] - cast.start) if cast.events else 0)

    def rotation(self, entries):
        """The exact rotation under ``entries`` (cheap: nothing is scored) as {skill: starts of its casts before the fight's end}."""
        t = self.t
        casts = rotate_with_potion(t.job, t.actions, t.duration, t.speed, t.capacity, t._regen, t.bdi, t.icy, t.amp, t.eater, hold_floors(t.actions, entries), agile=t.agile, threshold=t.potion_arg)[0]
        out = {skill: [] for skill in self.owned}
        for c in casts:
            if c.start < self.end and c.skill in out:
                out[c.skill].append(c.start)
        return out

    def candidates(self, entries, skip=()):
        """Ranked ``(estimated gain, entry)`` list.  Stage 1 values every (skill, cast, boundary) by the rigid shift of that skill's own casts (the cooldown pushes its later casts); the best
        few, and the boss-arrival placement of every skill cast before the boss (the 2026-12-16 rule, whose benefit often lies in the casts it frees), go to stage 2: the exact rotation
        under the entry, every skill's moved hits re-valued on the curves."""
        t, curves = self.t, self.curves
        found = []
        for a in placeable(t):
            casts = self.casts_of.get(a["id"], ())
            if a["id"] not in self.owned or not casts:
                continue
            keys = [k for k, _ in self.rows_of[a["id"]]]
            starts = [c.start for c in casts]
            for k, cast in enumerate(casts):
                lead = self.lead(a["id"], k, cast)
                lo = cast.start + lead + 1
                for edge, _ in curves.edges(keys, lo, self.end):
                    floor = edge - lead
                    if floor <= cast.start:
                        continue
                    new, prev = list(starts), None
                    for j in range(k, len(starts)):             # the cooldown pushes the later casts
                        new[j] = max(starts[j], floor if j == k else prev + a["cd"])
                        prev = new[j]
                        if j > k and new[j] == starts[j]:
                            break
                    estimate = self.gain({a["id"]: new})
                    if estimate >= MIN_PROXY:
                        found.append((estimate, (a["id"], k, floor, _reason(curves.probe, edge))))
        found.sort(key=lambda x: (-round(x[0], 4), x[1][0], x[1][1], -x[1][2]))      # equal estimates (a plateau of the curve): the later start first
        pool = [entry for _, entry in found[:STAGE1_KEEP]]
        split = curves.split
        legacy = []
        if split:
            for a in placeable(t):
                casts = self.casts_of.get(a["id"], ())
                if casts and casts[0].start < split and a["id"] in self.owned:
                    lead = self.lead(a["id"], 0, casts[0])
                    for floor in (split - lead, split):                  # (the impacts on the boss / the whole cast on the boss: the 2026-12-16 rule)
                        entry = (a["id"], 0, floor, "boss arrival")
                        if floor > casts[0].start:
                            legacy.append(entry)
        out, best_legacy, seen = [], {}, set()
        for entry in dict.fromkeys(pool + legacy):
            rotation = self.rotation(merge(entries, entry))
            signature = tuple((k, tuple(v)) for k, v in rotation.items())
            if signature in seen:                                        # the same rotation as a candidate already valued (another floor that lands on the same casts)
                continue
            seen.add(signature)
            estimate = self.gain(rotation)
            if entry in legacy:                                          # the boss-arrival rule is kept as a candidate whatever the estimate says (its benefit often lies in what it frees)
                if entry[0] not in best_legacy or estimate > best_legacy[entry[0]][0]:
                    best_legacy[entry[0]] = (estimate, entry)
            if estimate >= MIN_PROXY:
                out.append((estimate, entry))
        for estimate, entry in best_legacy.values():
            if LEGACY_FLOOR <= estimate < MIN_PROXY and entry not in skip:          # (forced tries are not repeated in a later pass)
                out.append((MIN_PROXY, entry))
        out.sort(key=lambda x: (-round(x[0], 4), x[1][0], x[1][1], -x[1][2]))
        return out


def merge(entries, entry):
    """``entries`` with ``entry`` replacing any entry of the same (skill, cast)."""
    return tuple(e for e in entries if (e[0], e[1]) != (entry[0], entry[1])) + (entry,)


def _choose(build, inputs, trace=None):
    def run(entries):
        return build(dict(inputs, timeline_hold=entries, _probe=True))
    entries = ()
    base = run(entries)
    if base.content.timeline is None or not getattr(base, "probe", None):
        return ()
    best = base.total_dps
    builds, tried = 0, set()
    for _ in range(MAX_PASSES):
        winner = None
        for gain, entry in _Search(base).candidates(entries, tried)[:EVAL_PER_PASS]:
            if builds >= MAX_BUILDS:
                break
            builds += 1
            tried.add((entry, tuple(entries)))
            trial = merge(entries, entry)
            model = run(trial)
            if trace is not None:
                trace.append((entry, gain, model.total_dps / best - 1))
            if model.total_dps > best * (1 + MIN_GAIN) and (winner is None or model.total_dps > winner[1].total_dps):
                winner = (trial, model)
        if winner is None:
            break
        entries, base = winner
        best = base.total_dps
    return tuple(entries)


def describe(model, entries):
    """The ``timeline["placement"]`` notes of a finished model: one record per held cast - the skill, which cast, where the plain rotation would have cast it, where it is cast now, when its first
    impact lands, and why that moment is worth more (the search's boundary label + the windows the impact falls in).  Times are milliseconds; no DPS figure."""
    from .timeline import rotate_with_potion, PLAYERS
    t = model.content.timeline
    info = model.event_info
    names = {s["id"]: s["name"] for s in PLAYERS[model.DATA.__name__.split(".")[-1]]}
    plain = rotate_with_potion(t.job, t.actions, t.duration, t.speed, t.capacity, t._regen, t.bdi, t.icy, t.amp, t.eater, agile=t.agile, threshold=t.potion_arg)[0]
    out = []
    for entry in entries:
        if not isinstance(entry, (tuple, list)) or len(entry) < 4:
            continue
        skill, number, floor, reason = entry[:4]
        casts = [c for c in t.casts if c.skill == skill and c.start < info["end_ms"]]
        if number >= len(casts):
            continue
        cast = casts[number]
        before = [c for c in plain if c.skill == skill]
        impact = cast.events[0] if cast.events else cast.start
        where = []
        if info["boss_ms"] and impact >= info["boss_ms"]:
            where.append("boss on the field")
        for actor, start, length, chance in info["stun_events"]:
            if start <= impact < start + length:
                where.append(f"{actor.lower()} stun")
        for lo, hi in info["down_windows"]:
            if 1000 * lo <= impact < 1000 * hi:
                where.append("knockdown window")
        why = ", ".join(dict.fromkeys(where + [reason if reason and reason != "higher-value window" else "worth more at that moment"]))
        name = names.get(skill, str(skill))
        sec = lambda v: f"{v / 1000:.1f}"
        out.append(dict(skill=skill, name=name, cast=number + 1, natural_ms=before[number].start if number < len(before) else None, start_ms=cast.start, impact_ms=impact, reason=why,
                        note=f"{name} (cast {number + 1}) is held until {sec(cast.start)} s" + (f" (plain rotation: {sec(before[number].start)} s)" if number < len(before) else "") + (f": {why}" if why else "")))
    return out
