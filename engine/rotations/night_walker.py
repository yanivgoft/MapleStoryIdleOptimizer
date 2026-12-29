"""Dark Elemental mark ticks and servant copies from actual buff windows."""
from ..common.impact import landed_time
from ..data.night_walker import MARK, DAMAGE_SKILLS


def ticks(rolls, limit):
    # Per-target distribution of active applications at each one-second
    # tick. Attribute a capped stack to its most recent successful roll.
    recent = []
    for at, p in rolls:
        recent = [(t, q) for t, q in recent if t + 5000 > at]
        dist = [1.] + [0.] * (limit - 1)
        for _, q in recent:
            dist = [v * (1-q) + (dist[i-1] * q if i else 0.) for i,v in enumerate(dist)]
        yield at, p * sum(dist)
        recent.append((at, p))


def samples(model, clock, split, end, targets, duration, *, shared=None):
    from . import both
    copies, rolls = [], [[], []]
    dark = servant = 0
    cap = max(1, model.fight.max_enemies_hit)
    lv, mult = MARK["chance_normal_mult"]
    chance = MARK["chance"] / 100
    for c in clock.casts:
        for event in c.events:
            if c.skill == 131030:
                dark = event + round(model.de_window * 1000)
            if c.skill == 133020:
                servant = event + round(duration * 1000)
            key = "QUINTUPLE_STAR" if c.basic else {132020:"SHADOW_SPARK", 134040:"SHADOW_STITCH"}.get(c.skill)
            if not key:
                continue
            at = landed_time(key, c.skill, event, split, end, clock.motion)
            if at is None:
                continue
            if c.basic and event < servant:
                copies.append((at, 1.))
            if at < dark:
                n = targets if c.basic else DAMAGE_SKILLS[key]["targets"]
                if at >= split:
                    rolls[0].append((at, chance))
                if not split or at < split:
                    rolls[1].append((at, chance * (mult if model.level >= lv else 1) * min(n, cap) / cap))
    hits = []
    for i, branch in enumerate(rolls):
        if shared:
            hits.append([(at, mass * (cap if i else 1))
                         for at, mass in shared(sorted(branch), model.mark_max, (split if i else 0) or end)])
            continue
        hits.append([(at+delay, p * (cap if i else 1)) for at,p in ticks(sorted(branch), model.mark_max)
                     for delay in range(1000, 5001, 1000)])
    return {"SHADOW_DOUBLE": both(model.qs_per_second * model.sd_up, copies),
            "MARK_OF_DARKNESS": ((model.marks["boss_ticks"], model.marks["norm_ticks"]), hits)}
