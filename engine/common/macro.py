"""The MACRO structure of a placement plan (2026-12-24, owner: "the changes will never really be the big ones; the point of the plan is the MACRO structure - Meteor #1 / #2 inside the two companion stun windows, cast
Ifrit with about 31 s left; moving 0.5 s inside a window means nothing; as long as we reach these bigger conclusions correctly, it is a smart move").

``signature(model)`` records, for every non-basic cast of an evaluated probe model (``_probe`` build: ``model.probe`` carries the windows), WHICH WINDOW it lands in - read from the model's own structure (the lists the
value curves and ``impact_weight`` are made of), not from skill names:

* the boss is on the field or not (``probe["split"]``);
* the knockdown (KO) window, the companion's / the player's stun windows of the boss and of the pack (``probe["windows"]`` / ``stuns`` / ``pack_stuns``: the n-th event of each actor);
* the buffs covering the moment (``probe["effects"]``: which skill, which of its spans; only with ``BUFF_COVERAGE = "exact"``, a buff's own CAST is always placed), Horn Flute's window, the Old Music Box's windows, Charm's 5 s windows, Hexagon's 20 s steps, Candle's and Ring of Cycles'
  start-up boundaries;
* when none of the windows applies (no KO, no stun, no buff, no horn / charm / box window) a COARSE time-left bucket (``TIME_BUCKET_MS``): "Ifrit with about 31 s left".

The moment of an attack is its first scored impact, of a buff its cast.  A plan's signature is the sorted list ``(skill, n-th cast of the skill, window)``: the same skill count, the same window, slack inside a window ignored.
Two characters whose signatures of the same plan are equal have the same macro structure; the warm start (``placement._warm``) reuses a plan only then, and its repair may only move casts to places with the same window
(``Gate``).  ``jsonable`` / ``same`` make the signature part of a signed plan hint (JSON lists).
"""
import json

TIME_BUCKET_MS = 5000          # the time-left bucket of a cast that lands in no window
BUFF_COVERAGE = "off"          # "off": only the buff CASTS count; "exact": the buff spans that cover a cast are part of its window too.  OFF in production: a cast at the edge of a self-buff flips in and out with every change of speed, and "exact"
                               # sent changes to the full search whose forced warm loss was 0.1 - 0.7 % (measured, docs/performance_2026-12-24.md)
HEXAGON_STEP_MS = 20000        # Hexagon Necklace: one more stack every 20 s, at most 3 (engine/artifacts.py)
CHARM_PERIOD_MS = 10000        # Charm of the Undead: 5 s on, 5 s off from 10 s (engine/common/timed_artifacts.py)
CANDLE_EDGES = (20000, 40000)  # Candle's windows (placement._reason's boundary of the same name)
RING_START_MS = 5000           # Ring of Cycles' start-up (placement._reason)


def _intervals(probe):
    """The model's named interval lists as ``[(kind, id, start, stop)]``: knockdown windows, the boss's and the pack's stun events (the n-th event of each actor), buff spans (the n-th span of each skill)."""
    out = []
    for i, (lo, hi) in enumerate(probe["windows"]):
        out.append(("ko", (i,), 1000 * lo, 1000 * hi))
    for name, events in (("boss", probe["stuns"]), ("pack", probe.get("pack_stuns", ()))):
        seen = {}
        for actor, start, length, _chance in events:
            k = seen[actor] = seen.get(actor, -1) + 1
            out.append(("stun", (name, str(actor), k), start, start + length))
    for (stat, skill), spans in sorted(probe["effects"].items(), key=lambda kv: (str(kv[0][1]), str(kv[0][0]))):
        for k, (start, stop, _value) in enumerate(spans):
            out.append(("buff", (skill, stat, k), start, stop))
    return out


def where(model, at, intervals=None):
    """The window tuple of the moment ``at`` (ms): what the macro structure knows about it."""
    probe = model.probe
    intervals = _intervals(probe) if intervals is None else intervals
    split, end = probe["split"], probe["end"]
    ko, stun, buff = [], [], []
    for kind, ident, start, stop in intervals:
        if kind == "buff" and BUFF_COVERAGE == "off":
            continue
        if kind == "stun":
            inside = start < at < stop
        else:
            inside = start <= at < stop
        if inside:
            (ko if kind == "ko" else stun if kind == "stun" else buff).append(ident)
    extra = []
    horn = probe.get("horn")
    if horn and horn[0] <= at < horn[1]:
        extra.append(("horn",))
    box = getattr(getattr(model, "art_pre", None), "music_box", None)
    if box is not None and getattr(box, "starts", None):
        window = [k for k, s in enumerate(box.starts) if s <= at < s + box.duration]
        if window:
            extra.append(("box", window[0]))
    timers = probe["timers"]
    if "charm" in timers and at >= CHARM_PERIOD_MS and at % CHARM_PERIOD_MS < CHARM_PERIOD_MS // 2:
        extra.append(("charm", at // CHARM_PERIOD_MS))
    steps = []
    if "hexagon" in timers:
        steps.append(("hexagon", min(3, at // HEXAGON_STEP_MS)))
    equipped = probe["equipped"]
    if "candle" in equipped:
        steps.append(("candle", sum(1 for e in CANDLE_EDGES if at >= e)))
    if "ring_of_cycles" in equipped:
        steps.append(("ring", at < RING_START_MS))
    bucket = None if (ko or stun or buff or extra) else max(0, end - at) // TIME_BUCKET_MS
    return (bool(split) and at >= split, tuple(sorted(ko)), tuple(sorted(stun)), tuple(sorted(buff, key=str)), tuple(sorted(extra, key=str)), tuple(steps), bucket)


def signature(model):
    """``((skill, n-th cast of the skill, window), ...)`` of an evaluated probe model (None without a timeline / probe)."""
    t = getattr(getattr(model, "content", None), "timeline", None)
    probe = getattr(model, "probe", None)
    if t is None or not probe:
        return None
    intervals = _intervals(probe)
    end = probe["end"]
    count, out = {}, []
    for c in sorted(t.casts, key=lambda c: c.start):
        if c.basic or c.start >= end:
            continue
        n = count[c.skill] = count.get(c.skill, -1) + 1
        at = c.events[0] if c.events else c.start
        out.append((c.skill, n, where(model, at, intervals)))
    return tuple(sorted(out, key=lambda e: (str(e[0]), e[1])))


def jsonable(sig):
    """The signature as JSON data (lists), for a signed hint."""
    return None if sig is None else json.loads(json.dumps(sig))


def same(sig, stored):
    """Is the signature ``sig`` the stored (JSON) one?"""
    return sig is not None and stored is not None and jsonable(sig) == json.loads(json.dumps(stored))


def diff(sig, stored):
    """``[(skill, n, was, now)]`` of the casts whose window differs (or that appeared / vanished): what a changed macro structure looks like (reports, tests)."""
    now = {(e[0], e[1]): e[2] for e in jsonable(sig) or ()}
    was = {(e[0], e[1]): e[2] for e in stored or ()}
    return [(k[0], k[1], was.get(k), now.get(k)) for k in sorted(set(now) | set(was), key=lambda k: (str(k[0]), k[1])) if was.get(k) != now.get(k)]


class _Rejected:
    """A model whose plan changes the macro structure, as the repair's ``run`` returns it: it scores nothing (every branch total 0), so no local move accepts it."""

    def __init__(self, model):
        self._model = model
        self.pb_total = self.pn_total = 0.0
        self.companion_result = None

    def __getattr__(self, name):
        return getattr(self._model, name)


class Gate:
    """``run`` wrapped for the warm start's repair: a candidate plan whose macro signature is not ``reference`` is a ``_Rejected`` model (the repair climb only adjusts timing inside the windows).
    ``rejected`` counts them (reports)."""

    def __init__(self, run, reference):
        self.run, self.reference, self.rejected = run, reference, 0
        self._seen = {}

    def __call__(self, plan):
        model = self.run(plan)
        key = id(model)
        if key not in self._seen:
            sig = signature(model)
            self._seen[key] = (model, sig == self.reference)
        _model, ok = self._seen[key]
        if ok:
            return model
        self.rejected += 1
        return _Rejected(model)
