"""The MP cost of casting faster, for the analytic Attack Speed stack (2026-12-24; owner: 'I would guess the same issue goes into attack speed gains as well').

A faster caster casts more attacks per second and every cast costs the same MP, so the pool runs lower before the next potion: more attacks land below the line of Element Amplification (the mages'
+27 % Final Damage while MP is at / above 35 %), and below it MP Eater's +7 % Attack Speed is gone too.  Owner's principle: 'a good plan makes only BASIC attacks lose the buff, so the cost of less MP margin
is more basic attacks that do not get the boost' - which is exactly what the pool does at his MP (18,456 against a sweet spot of 22,510: one potion cycle ends 2.9 s below the line, 4 of 93 basic attacks).

``engine/smoothing.py`` prices Attack Speed ANALYTICALLY: the slope of each branch is the stack ``sum share_r x eps_r`` over the rows of the typed plan, with every ``eps_r`` read off the closed-form model
(``timeline_mode`` Average: no MP at all) and the basic attack's own from the plan's time budget.  That stack never sees the pool.  ``slopes`` below adds the missing term, for the classes with the rule and a
Total MP entered: the share ``phi_r`` of row r's attack casts whose first hit lands below the line, read off the PLAIN rotation (no holds: a pinned plan would turn every shift of the cast grid into an idle gap, the
noise this term is meant to leave out) at the typed Attack Speed and at +2 .. +16 effective points, the least-squares slope ``dphi_r / dx``; a row's DPS moves by ``- f dphi / (1 - f phi)`` per point
(``f = fd / (1 + fd)``, the share of a cast's damage Element Amplification gives).  Smooth by construction (a line through nine counts, not one step), no placement search, ~10 ms.
"""
from . import timeline as TL

PROBE_POINTS = (0, 2, 4, 6, 8, 10, 12, 14, 16)        # effective Attack Speed points above the typed total the plain rotation is read at
ENABLED = True                                        # False = the stack without the MP term (measurements)


def _phi(timeline, casts, balances, attack_rows):
    """{row key: share of the row's attack casts whose first hit lands below Element Amplification's line}"""
    from bisect import bisect_right
    times = [b[0] for b in balances]
    line = timeline.amp[0] * timeline.capacity

    def pool(at):
        i = bisect_right(times, at) - 1
        return balances[i][1] if i >= 0 else timeline.capacity
    below, total = {}, {}
    for c in casts:
        keys = attack_rows.get(c.skill)
        if not keys or not c.events or c.start >= timeline.duration:
            continue
        low = 100 * pool(c.events[0]) < line
        for key in keys:
            total[key] = total.get(key, 0) + 1
            below[key] = below.get(key, 0) + (1 if low else 0)
    return {key: below.get(key, 0) / n for key, n in total.items()}


def slopes(timeline, basic_key, points=PROBE_POINTS):
    """``{"f": f, "rows": {row key: (phi at the typed plan, dphi per Attack Speed point)}}`` of the typed plan's ``timeline`` (``timeline.Timeline``), or None when the rule does not apply (no Element
    Amplification, no Total MP, no potion rotation): the stack is then what it was."""
    if not ENABLED or not timeline.capacity or not timeline.amp or len(timeline.amp) < 3 or not timeline.amp[2]:
        return None
    attack_rows = {}
    for a in timeline.actions:
        if a["basic"]:
            attack_rows[a["id"]] = (basic_key,)
        elif a["id"] in TL.SOURCES:
            attack_rows[a["id"]] = tuple(TL.SOURCES[a["id"]].split())
    if not attack_rows:
        return None
    fd = timeline.amp[2]
    f = fd / (100 + fd)
    phi0 = _phi(timeline, timeline.casts, timeline.balances, attack_rows)          # the plan itself
    series = []
    for d in points:
        casts, _uses, balances, _thr = TL.rotate_with_potion(timeline.job, timeline.actions, timeline.duration, timeline.speed + d, timeline.capacity, timeline._regen, timeline.bdi, timeline.icy,
                                                             timeline.amp, timeline.eater, None, bishop=timeline.bishop, haste=timeline.haste, agile=timeline.agile, threshold=timeline.potion_threshold)
        series.append((d, _phi(timeline, casts, balances or [], attack_rows)))
    n = len(series)
    mx = sum(d for d, _ in series) / n
    sxx = sum((d - mx) ** 2 for d, _ in series)
    rows = {}
    for key in {k for _, phi in series for k in phi} | set(phi0):
        ys = [phi.get(key, 0.0) for _, phi in series]
        my = sum(ys) / n
        slope = max(0.0, sum((d - mx) * (y - my) for (d, _), y in zip(series, ys)) / sxx) if sxx else 0.0        # (more speed never lowers the share: a falling fit is the grid's noise)
        rows[key] = (phi0.get(key, 0.0), slope)
    return dict(f=f, rows=rows)


def eps(slope_info, key):
    """The relative DPS growth per Attack Speed point of row ``key`` that the pool takes back (<= 0 where more speed drains the pool; a row is only ever hurt by it)."""
    if not slope_info or key not in slope_info["rows"]:
        return 0.0
    phi, dphi = slope_info["rows"][key]
    f = slope_info["f"]
    return -f * dphi / (1.0 - f * phi)
