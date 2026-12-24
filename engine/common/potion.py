"""The first MP-potion moment, chosen by the model's own weighted objective (2026-12-17 by Total DPS; since 2026-12-23 by the weighted relative growth of the boss and normal branches - Total DPS, the dollar blend, is never a decision input).

The potion restores the pool to full (12 s cooldown) and the player decides WHEN to drink: in the rotation this is a threshold (MP %, 10 % steps from the class floor to 100 %:
"drink as soon as the pool is at or below it").  The old rule picked the threshold funding the most MP worth of casts - a proxy that ignores which casts land where (Element
Amplification's Final Damage, MP Eater procs, buffs up at the right time), so a tiny cost change flipped the choice and Total DPS jumped about 1 % either way (FP Mage Chapter Boss:
skill level 161 .. 181 read 19.06 / 19.03 / 19.09 / 19.28 / 19.22 / 18.95 / 19.18 e9).  Like the placement search (``placement.choose_hold``) the choice is now made with the full model:
every DISTINCT candidate rotation is built and the best objective wins, a tie keeps the LOWEST threshold (drink as late as possible).

* Candidates that give the identical rotation for the damage (same casts and the same moments at / above the MP thresholds the model reads: always the case when the pool never runs low) are built once; unlimited MP and content without a
  timeline have nothing to choose.  The candidates are enumerated from a light build that stops right after the ``Timeline`` exists (``TimelineOnly``), not a full model.
* Fixed-length content: the candidate rotations are the timeline's own (``Timeline.potion_variants``).  Chapter Hunt: the steady-state simulation's funded / amplified shares
  (``timeline.steady_potion_variants``).
* The result is the hidden engine input ``timeline_potion`` (int MP %), carried through ``sensitivity._Base`` so every block / probe of a table compares the same potion timing as its
  baseline; a probe that changes the rotation (Total MP, skill levels, cast speed, cooldowns: ``sensitivity.RECHOOSE_KEYS``) chooses again, but keeps the baseline's choice while its
  candidate rotations are the baseline's (``signature``: only the damage moved).
"""
from .memokey import builder_id, inputs_json
from .timeline import timeline_on, potion_candidates

_CACHE = {}
_CACHE_SIZE = 256
CHOICE_IGNORES = frozenset(("timeline_potion", "_timeline_only", "_no_sweet_spot", "_plan_hint"))        # inputs the choice does not read (the memo key leaves them out)
BUILDS = 0                      # full model builds made by the choice (tests: cache reuse)
ESTIMATES = 0                   # cheap ranking builds (``_short_list``)


class TimelineOnly(Exception):
    """Raised by ``ModelBase.read_content`` for a build asked for ``_timeline_only``: carries the ``Timeline`` (None for untimed content), nothing else of the model is built."""

    def __init__(self, timeline):
        super().__init__("timeline only")
        self.timeline = timeline


def _build(build, inputs, threshold=None, light=False):
    """The model (or, ``light``, the bare timeline) for ``inputs`` at one potion threshold; the hold is the inputs' own (``()`` when absent: the potion is chosen BEFORE the placement)."""
    global BUILDS
    extra = dict(timeline_potion=threshold, timeline_hold=inputs.get("timeline_hold", ()), _no_sweet_spot=True)
    if light:
        try:
            build(dict(inputs, _timeline_only=True, **extra))
        except TimelineOnly as stop:
            return stop.timeline
        raise RuntimeError("a _timeline_only build must stop in read_content")
    BUILDS += 1
    return build(dict(inputs, **extra))


def _variants(build, inputs):
    """``(job, {threshold: rotation key}, probe model or None)`` of the candidate rotations of ``inputs``, or None when there is nothing to choose (no timeline, no MP limit)."""
    t = _build(build, inputs, light=True)
    if t is not None:
        return (t.job, t.potion_variants(), None) if t.capacity else None
    # continuous content (Chapter Hunt): a plain model supplies the steady-state simulation's input
    probe = _build(build, inputs)
    steady = probe.steady_data()
    if steady is None:
        return None
    from .timeline import steady_potion_variants
    job = probe.DATA.__name__.split(".")[-1]
    return job, steady_potion_variants(job, dict(probe.raw_inputs, total_mp=probe.raw_inputs["total_mp"] + probe.sens.get("mp_extra", 0)), "icy_soul_rock" in probe.eq), probe


def signature(build, inputs):
    """What the candidate rotations of ``inputs`` look like to the choice (``Timeline.potion_variants`` keys per threshold), or None when there is nothing to choose.  Two inputs with
    the same signature differ only in damage: the best threshold is the same (a probe may reuse the baseline's)."""
    if not timeline_on(inputs.get("timeline_mode")) or not inputs.get("total_mp"):
        return None
    found = _variants(build, inputs)
    return None if found is None else tuple(sorted(found[1].items()))


def choose_potion(build, inputs, near=None):
    """First-potion threshold (MP %) for these inputs, or None when there is nothing to choose (no timeline, unlimited MP: the fallback rule of ``timeline.rotate_with_potion``
    then applies).  ``build(inputs)`` -> an evaluated model (ranked by the placement objective, not by Total DPS).  Memoised per (class, inputs); a ``timeline_hold`` in the inputs is kept (the potion is chosen for that
    placement), without one the hold is ``()``.  ``near`` (a threshold, usually the baseline's choice) = the LOCAL search for bulk pricing (cube / exact-curve probes): start at the
    candidate rotation of that threshold and climb to a neighbouring one while the objective rises - about half the model builds of the full search, a local optimum (measured:
    the full optimum in 80 - 96 % of the probes, KNOWN_GAPS "Potion timing chosen by DPS"). """
    if not timeline_on(inputs.get("timeline_mode")) or not inputs.get("total_mp"):
        return None
    from .goals import attach
    inputs = attach(build, inputs)         # Breakthrough: ranked by the objective with the character's goal weights, whoever asks
    # (canonical: engine/common/memokey.py - the same character asked for by another tab / endpoint hits.  The choice never reads the caller's ``timeline_potion`` / ``_timeline_only`` (``_choose`` drops both) nor
    # its ``_no_sweet_spot`` (every build of the search sets it itself, ``_build`` / ``_short_list``), so calls that differ only in those are one search: 28 of the 262 builds of a Breakthrough compute were such repeats, 2026-12-24;
    # an EMPTY hold is the same as none: ``_build`` hands ``inputs.get("timeline_hold", ())`` to every build, so the plain rotation's choice of the model and of ``plain_reference`` is one search)
    key = (builder_id(build), inputs_json({k: v for k, v in inputs.items() if k not in CHOICE_IGNORES and not (k == "timeline_hold" and not v)}), near)
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = _choose(build, inputs, near)
    return _CACHE[key]


def alternatives(build, inputs, chosen, limit=2):
    """The other candidate rotations a plan is worth a chip search under (``placement._chip``): the LOWEST threshold's and the neighbours of ``chosen``'s (the next higher one first), distinct rotations only,
    each named by its lowest threshold, at most ``limit``.  ``inputs`` carry the plan (``timeline_hold``); [] when there is nothing to choose."""
    inputs = {k: v for k, v in inputs.items() if k not in ("timeline_potion", "_timeline_only")}
    if not timeline_on(inputs.get("timeline_mode")) or not inputs.get("total_mp"):
        return []
    found = _variants(build, inputs)
    if found is None:
        return []
    order = _groups(found[0], found[1])
    cur = next((i for i, g in enumerate(order) if chosen in g), None)
    if cur is None:
        return []
    picks = [0] if cur else []
    picks += [i for i in (cur + 1, cur - 1) if 0 <= i < len(order) and i not in picks]
    return [order[i][0] for i in picks if i != cur][:limit]


FULL_AFTER_HOLD = True          # the potion is chosen again after a placement hold with the FULL search (2026-12-17, with the scheduler: its plans make the potion landscape bimodal and the local search around the first choice stranded at the wrong peak; +4 % search time)


def choose_after_hold(build, inputs):
    """The first-potion threshold for ``inputs`` that carry a placement hold: the held skills change the rotation, so it is chosen again - around the first choice (local) unless ``FULL_AFTER_HOLD``."""
    return choose_potion(build, inputs, near=None if FULL_AFTER_HOLD else inputs.get("timeline_potion"))


def _groups(job, variants):
    groups = {}
    for threshold in potion_candidates(job):         # ascending: the first member of a group is its lowest threshold
        groups.setdefault(variants[threshold], []).append(threshold)
    return sorted(groups.values())                   # candidate rotations, by their lowest threshold


class _Score:
    """The score of a potion candidate: the weighted relative growth of the two branches over the FIRST model it is asked about (``placement.objective`` with that model's branch totals as the reference):
    Total DPS, the dollar blend of the two branches, decides nothing (owner, 2026-12-23).  Candidates of one choice share one reference, so the ranking is the ranking by ``(1 - w) boss / boss0 + w normal / normal0``."""

    def __init__(self):
        self.ref = None

    def __call__(self, model):
        from .placement import objective, branch_totals
        if self.ref is None:
            self.ref = branch_totals(model)
        return objective(model, self.ref)


ESTIMATE_BAND = 1e-4         # a candidate whose cheap estimate is within this share of the best is always built exactly (the estimate ranks candidates to within ~1e-5 of each other: measured pair error 7.7e-6)
ESTIMATE_MIN = 1             # the best estimate is always built exactly


def _short_list(build, inputs, job, order):
    """Indices of the candidate rotations to build exactly.  A class whose model is expensive (``POTION_ESTIMATE_TOL`` in its data module: FP Mage, where the poison DP is most of a
    ~0.1 s build) first ranks ALL candidates with a CHEAP build (the poison DP drops states below that probability: ~4x faster, its Total DPS up to 8 % off but the ranking the
    same) and builds exactly only the best two distinct estimates and anything within ``ESTIMATE_BAND`` of the best.  Measured on 129 FP Mage choices (World Boss / Chapter Boss / Breakthrough,
    4,000 .. 20,000 Total MP, every Stat values probe) the exact winner was the best estimate in 126 and the second in 3; ``test_potion_choice`` pins the agreement.  Every other class
    (or <= 3 candidates) builds all of them."""
    from importlib import import_module
    tol = getattr(import_module(f"engine.data.{job}"), "POTION_ESTIMATE_TOL", None)
    if not tol or len(order) <= 3:      # (with 3 candidates the estimates cost as much as building them)
        return list(range(len(order)))
    global ESTIMATES
    est = []
    score = _Score()
    for g in order:
        ESTIMATES += 1
        est.append(score(build(dict(inputs, timeline_potion=g[0], timeline_hold=inputs.get("timeline_hold", ()), _no_sweet_spot=True, _poison_tol=tol))))
    # candidates whose estimates are bit-identical are one rotation as far as the damage goes (651 such pairs measured, none with different exact totals): build the lowest only
    first = {}
    for i, value in enumerate(est):
        first.setdefault(value, i)
    reps = sorted(first.values())
    top = max(est)
    ranked = sorted(reps, key=lambda i: (-est[i], i))
    keep = set(ranked[:ESTIMATE_MIN]) | {i for i in reps if est[i] >= top * (1 - ESTIMATE_BAND)}
    return sorted(keep)


def _choose(build, inputs, near=None):
    inputs = {k: v for k, v in inputs.items() if k not in ("timeline_potion", "_timeline_only")}
    found = _variants(build, inputs)
    if found is None:
        return None
    job, variants, _ = found
    order = _groups(job, variants)
    if len(order) == 1:
        return order[0][0]
    totals = {}
    score = _Score()

    def total(i):
        if i not in totals:
            totals[i] = score(_build(build, inputs, order[i][0]))
        return totals[i]
    if near is None:                                 # the full search: every distinct rotation, ties keep the lowest threshold
        pool = _short_list(build, inputs, job, order)
        best = pool[0]
        for i in pool[1:]:
            if total(i) > total(best) * (1 + 1e-9):
                best = i
        return order[best][0]
    cur = max((i for i, g in enumerate(order) if g[0] <= near), default=0)       # the rotation `near` drinks as
    improved = True
    while improved:
        improved = False
        for i in (cur - 1, cur + 1):
            if 0 <= i < len(order) and total(i) > total(cur) * (1 + 1e-9):
                cur, improved = i, True
                break
    return order[cur][0]
