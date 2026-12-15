"""Peach Tree Herb Pouch, artifact 516. Time is in battle milliseconds."""
from bisect import bisect_left, bisect_right
import json
from functools import lru_cache

from .impact import landed_time, octopunch_followup
from .timeline import DATA, SOURCES, SYNC_QUEUE


@lru_cache(maxsize=1)
def table():
    return json.loads((DATA / "bossBuffs.json").read_text())


def encounter(content):
    mode = content.content_type
    if mode == "Breakthrough":
        key = f"{content.chapter:g}-{content.stage:g}"
    elif mode == "Chapter Boss":
        key = f"{content.chapter:g}"
    else:
        key = f"{content.stage:g}"
    ident = table()["encounters"].get(mode, {}).get(key)
    return table()["profiles"].get(ident)


# Direct GetDamageR rows plus Flame Haze's stationary explosion. One
# opportunity per modeled attack event. Do not roll on summon placement.
DIRECT = {
    12020, 13020, 13030, 14020, 14030, 14040, 22020, 23020, 24020, 24030, 24040,
    33020, 34020, 34021, 34040, 42030, 43020, 44030, 52030, 53020, 54030, 54040,
    64020, 72020, 74020, 74021, 82020, 83030, 84020, 84021, 92020, 93020, 94020,
    94030, 103020, 103030, 104020, 104030, 113020, 114020, 114030, 122020, 122040,
    123020, 124020, 124030, 124040, 132020, 134040, 142020, 143020, 144020,
    152020, 153020, 153030, 163030, 163031, 163040, 164030, 164040, 164070,
}


def opportunities(timeline, split, end):
    for cast in timeline.casts:
        skill = cast.skill
        if not cast.basic and skill not in DIRECT:
            continue
        keys = SOURCES.get(skill, "basic").split()
        for event in cast.events:
            for key in keys if skill in (24020, 143020) else keys[:1]:
                at = landed_time(key, skill, event, split, end)
                if at is None:
                    continue
                if skill in SYNC_QUEUE:
                    at = timeline.queue_time(skill, event)
                if split <= at < end:
                    yield at
                    if skill == 114020:
                        extra = octopunch_followup(at, split, end)
                        if extra is not None:
                            yield extra


def first_windows(profile, split):
    """Earliest and latest nominal first cast. Branch selection is unknown."""
    for buff in profile["buffs"]:
        if buff["root"] != buff["skill"] or buff["condition"] or not buff["initial"]:
            continue
        tick = int((buff["ticks"] or [0])[0])
        start = split + int(buff["initial"]) + tick
        latest = split + int(buff["maximum"] or buff["initial"]) + tick
        yield start, latest, int(buff["duration"] or 0)


def dispel_times(hits, windows):
    """Probability mass of the first qualifying attempt, once per boss wave.

    Integrate a uniform initial cooldown range. Simultaneous states from the
    same cast share one roll. Model the earliest direct buff cast only.
    """
    if not windows:
        return []
    early, late, duration = min(windows, key=lambda w: (w[0], -w[2]))
    total = late - early + 1
    remaining = early
    result = []
    for hit in hits:
        lo, hi = max(remaining, hit - duration + 1), min(late, hit)
        if lo <= hi:
            result.append((hit, (hi - lo + 1) / total))
        remaining = max(remaining, hit + 1)
        if remaining > late:
            break
    return result


class Peach:
    def __init__(self, profile, star, hits, split, end, baseline):
        self.hits = sorted(hits)
        self.amount = table()["ranks"][star]
        self.split = split
        self.baseline = baseline
        windows = list(first_windows(profile, split))
        self.dispels = dispel_times(self.hits, windows)
        self.trace = dict(star=star, amount=self.amount, boss=profile["name"],
                          buffs=[b["state"] for b in profile["buffs"]],
                          attempts=len(self.hits), dispels=self.dispels,
                          unresolved=bool(profile["buffs"] and not windows),
                          extra_ms=sum(p * min(5000, end - at) for at, p in self.dispels))

    def regular(self, at):
        if at < self.split:
            return self.baseline
        # OnAttack follows damage. OnTryAttack precedes it. Expiry is exclusive.
        n = bisect_left(self.hits, at) - bisect_right(self.hits, at - 5000)
        return self.amount * (1 - .8 ** n)

    def value(self, at):
        extra = sum(p for start, p in self.dispels if start <= at < start + 5000)
        return self.regular(at) + self.amount * extra


def equipped_peach(model, split, end):
    star = model.art_effects.equipped.get("peach_tree")
    if star is None:
        return None
    profile = encounter(model.content)
    if profile is None:
        return None
    hits = opportunities(model.content.timeline, split, end)
    return Peach(profile, star, hits, split, end, model.art_effects.rows["peach_enemy_dmg_taken"])
