"""Breakthrough Chalice. Only the first activation is reset for."""
from bisect import bisect_left, bisect_right

from ..data.artifacts import CHALICE_PROC_CHANCE


class Clock:
    def __init__(self, bdi):
        self.duration = round(30000 * (1 + bdi / 100))
        self.kills = []

    def chance(self, at):
        # A kill cannot boost its own hit or a summon already on that frame.
        kills = self.kills
        if len(kills) < 5 or at <= kills[4]:
            return 0.
        if at < kills[4] + self.duration:
            return 1.
        # Later kills refresh even when the guaranteed window is still up.
        first = bisect_right(kills, at - self.duration, 5)
        n = bisect_left(kills, at, first) - first
        return 1 - (1 - CHALICE_PROC_CHANCE) ** n

    def mean(self, start, end):
        if start >= end or len(self.kills) < 5:
            return 0.
        points = {start, end}
        for k in self.kills[4:]:
            for t in (k, k + self.duration):
                if start < t < end:
                    points.add(t)
        times = sorted(points)
        return sum((b-a) * self.chance((a+b)/2) for a, b in zip(times, times[1:])) / (end-start)


def ratio(effects, boss, probability, companion=False):
    """Replace the branch average (or old full summon credit) exactly once."""
    avg = effects.rows["chalice_boss" if boss else "chalice_normal"]
    bucket = effects.agg_fd_boss_only if boss else effects.agg_fd_normal_only
    other = 100 + bucket - avg
    return (other + effects.chalice_full * probability) / (other + (effects.chalice_full if companion else avg))


def apply(model, basic, unmapped):
    """Price timed hits individually and use phase uptime for untimed rows."""
    from .rush_replay import report
    from .companion import run

    clock = report(model, clock_only=True)
    if clock is None:
        return
    split, end = model.event_info["boss_ms"], model.event_info["end_ms"]
    eff = model.art_effects
    # Preserve the original priced attacks for independent +1 replays.
    model._rush_rows, model._rush_impacts = model.event_rows, model.impact_samples
    rows, impacts = {}, {}
    means = clock.mean(split, end), clock.mean(0, split)
    factors = {}

    def factor(at):
        if at not in factors:
            factors[at] = ratio(eff, at >= split, clock.chance(at))
        return factors[at]

    for key, values in model._rush_rows.items():
        samples = model._rush_impacts.get(key, ((),))[0]
        pack = model.pack_samples.get(key, (None, ()))[1]
        adjusted = []
        for i, hits in enumerate((samples, pack)):
            weights = [(at, w) for at, w in hits if (at >= split) == (i == 0)]
            total = sum(w for _, w in weights)
            mult = (sum(w * factor(at) for at, w in weights) / total
                    if total else ratio(eff, i == 0, means[i]))
            adjusted.append(values[i] * mult)
        rows[key] = tuple(adjusted)
        if samples:
            impacts[key] = ([(at, w * factor(at)) for at, w in samples], rows[key])
    model.event_rows, model.impact_samples = rows, impacts
    model.pb_total = sum(b for b, _ in rows.values())
    model.pn_total = sum(n for _, n in rows.values())
    model.player_dps = model.monster_blend(model.pb_total, model.pn_total)
    cr = model.companion_result
    summon = round(cr["s"] * 1000) if cr else None
    if model.comp_host:
        model.comp_host.update(player_boss=model.pb_total, player_norm=model.pn_total,
                               player_basic_boss=rows[basic][0], player_basic_norm=rows[basic][1],
                               player_uniform_boss=sum(rows[k][0] for k in unmapped),
                               chalice_at=clock.chance)
        if cr:
            model.companion_result = run(model.comp_host, model.companion_choice, model.companion_level,
                                         model.summon_time_inc, pin=(cr["s"], cr["E"]))
            model.companion_dps = model.companion_result["comp_blend_dps"]
    model.total_dps = model.player_dps + model.companion_dps
    model.event_info["chalice"] = dict(first_ms=clock.kills[4] if len(clock.kills) >= 5 else None,
                                       duration_ms=clock.duration, normal_uptime=means[1], boss_uptime=means[0],
                                       snapshot=clock.chance(summon) if summon is not None else None)
