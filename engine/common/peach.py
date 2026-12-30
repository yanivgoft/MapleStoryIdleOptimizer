"""Peach Tree Herb Pouch, artifact 516. Time is in battle milliseconds."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import product
from math import prod
import json
from functools import lru_cache

from .impact import contact_clock, boss_followup
from .timeline import DATA, SOURCES, SYNC_QUEUE
from ..data.timeline_rules import MULTI_ROW_SOURCES


@lru_cache(maxsize=1)
def table():
    return json.loads((DATA / "bossBuffs.json").read_text())


def encounter_key(content):
    """The table key of this content's boss encounter ('28-9', '31', stage number)."""
    mode = content.content_type
    if mode == "Breakthrough":
        return f"{content.chapter:g}-{content.stage:g}"
    return f"{content.chapter:g}" if mode == "Chapter Boss" else f"{content.stage:g}"


def encounter(content):
    mode = content.content_type
    key = encounter_key(content)
    ident = table()["encounters"].get(mode, {}).get(key)
    profile = table()["profiles"].get(ident)
    shield = getattr(getattr(content, "timeline", None), "shield_ms", 0)
    cycles = getattr(getattr(content, "timeline", None), "shield_durations", ()) if profile else ()
    if profile and cycles:
        return dict(profile, buffs=[dict(b, cycles=cycles) if b["state"] == "Shield" else b
                                    for b in profile["buffs"]])
    if profile and shield and any(b["state"] == "Shield" for b in profile["buffs"]):
        return dict(profile, buffs=[dict(b, duration=shield) if b["state"] == "Shield" else b
                                    for b in profile["buffs"]])
    return profile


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
    direct_hit = contact_clock(timeline)
    for cast in timeline.casts:
        skill = cast.skill
        if not cast.basic and skill not in DIRECT:
            continue
        keys = SOURCES.get(skill, "basic").split()
        for event in cast.events:
            for key in keys if skill in MULTI_ROW_SOURCES else keys[:1]:
                at = direct_hit(key, skill, event, split, end, getattr(timeline, "motion", None))
                if at is None:
                    continue
                if skill in SYNC_QUEUE:
                    at = timeline.queue_time(skill, event)
                if split <= at < end:
                    yield at
                    extra = boss_followup(skill, at, split, end, getattr(timeline, "target_updates_later", False))
                    if extra is not None:
                        yield extra


# One-stack Toughness from State and ModStatR, in damage fractions.  ``toughness()`` below is exact only for ONE Toughness root per profile (a refresh overrides the
# preceding cast of the same root); ``tests/golden/test_boss_buffs.py`` pins that every mapped profile satisfies it.
TOUGHNESS = {"Toughness": .15, "RockSpirit_Toughness": .15, "SnowFro_ToughnessUp": .05}


def casts(buffs, split, end):
    """Offsets relative to one shared initial cooldown roll for this skill."""
    cooldown = int(buffs[0]["cooldown"])
    for n, offset in enumerate(range(0, end - split, cooldown)):
        for b in buffs:
            # Lilynouch switches operations after the first cast, then clears
            # the switch on the second. Thanatos assumes the buff branch.
            if b["root"] == 9107330 and b["skill"] != 9107331 + n % 2:
                continue
            start = offset + int((b["ticks"] or [0])[0])
            cycles = b.get("cycles", ())
            duration = cycles[n] if n < len(cycles) else b["duration"]
            yield start, start + duration, b["state"]


def skill_cases(buffs, hits, split, end):
    """Partition initial start times wherever an attack enters or leaves a buff."""
    first = buffs[0]
    low = split + int(first["initial"])
    stop = split + int(first["maximum"] or first["initial"]) + 1
    windows = sorted(w for w in casts(buffs, split, end) if low + w[0] < end)
    cuts = {low, stop}
    for start, expiry, _ in windows:
        for hit in hits[bisect_left(hits, low + start):bisect_left(hits, stop + expiry)]:
            for cut in (hit - start + 1, hit - expiry + 1):
                if low < cut < stop:
                    cuts.add(cut)
    bounds = sorted(cuts)
    for lo, hi in zip(bounds, bounds[1:]):
        candidates = []
        for start, expiry, state in windows:
            i = bisect_left(hits, lo + start)
            if i < len(hits) and hits[i] < lo + expiry:
                candidates.append((hits[i], state, start))
        yield (hi - lo) / (stop - low), candidates, (lo, hi, windows)


def battle_cases(profile, hits, split, end, with_rolls=False):
    """Choose a defensive state only among buffs present on the first hit."""
    groups = defaultdict(list)
    for b in profile["buffs"]:
        if b["initial"] and not b["condition"]:
            groups[b["root"]].append(b)
    for rolls in product(*(skill_cases(group, hits, split, end) for group in groups.values())):
        options = [item for _, candidates, _ in rolls for item in candidates]
        hit = min((t for t, _, _ in options), default=None)
        active = {state for t, state, _ in options if t == hit}
        preferred = active.intersection({*TOUGHNESS, "DefenceUp"})
        targets = sorted(preferred or active)
        intervals = []
        for _, _, (lo, hi, windows) in rolls:
            for start, expiry, state in windows:
                if state not in TOUGHNESS:
                    continue
                # A fresh cast restores the buff even after a successful dispel.
                removed = hit if state in targets and lo + start <= hit < lo + expiry else None
                intervals.append((lo, hi, start, expiry, TOUGHNESS[state], removed))
        case = prod(p for p, _, _ in rolls), hit, targets, intervals
        yield (*case, rolls) if with_rolls else case


def toughness(case, at):
    """Fraction of damage prevented, averaging possible starts within this case."""
    # All mapped encounters have at most one Toughness source. Refreshes
    # override the preceding cast, so count each possible start only once.
    covered = loss = 0
    for lo, hi, start, expiry, rate, removed in reversed(case):
        if removed is not None and at >= removed:
            continue
        left = max(lo, at - expiry + 1, covered)
        right = min(hi, at - start + 1)
        if left < right:
            loss += rate * (right - left) / (hi - lo)
            covered = right
    return loss


class Peach:
    def __init__(self, profile, star, hits, split, end, baseline, mean_baseline=None):
        from ..artifacts import effect_scale
        self.hits = sorted(hits)
        self.amount = table()["ranks"][star]
        self.split = split
        self.baseline = baseline
        # hidden ``artifact_effect_scale`` (engine/rng_variance.py): 1.0 = the model's mean; only the REGULAR roll is scaled, never the dispel; ``mean_baseline`` = the
        # row without the scale (the normal-monster phase keeps its mean)
        self.scale = effect_scale("peach_tree")
        self.mean_baseline = baseline if mean_baseline is None else mean_baseline
        self.cases = list(battle_cases(profile, self.hits, split, end))
        times = defaultdict(float)
        targets = set()
        for probability, hit, states, _ in self.cases:
            if hit is not None:
                times[hit] += probability
                targets.update(states)
        self.dispels = sorted(times.items())
        self.trace = dict(star=star, amount=self.amount, boss=profile["name"],
                          buffs=[b["state"] for b in profile["buffs"]],
                          attempts=len(self.hits), dispels=self.dispels,
                          targets=sorted(targets),
                          extra_ms=sum(p * min(5000, end - at) for at, p in self.dispels))

    def adopt_schedule(self, dispels, extra_ms, **trace):
        """World Boss only: the Golem's shared-cast schedule (``world_boss.Golem``) is the AUTHORITATIVE dispel model there and replaces the generic per-skill
        ``battle_cases`` result computed above (which never sees the Golem's single cast driving both buffs).  ``cases`` is kept for the generic consumers
        (``boss_mitigation`` / ``Lava``), which read no dispel time on World Boss (it has no Toughness and Lava takes its ``world`` branch)."""
        self.dispels = dispels
        self.trace.update(dispels=dispels, extra_ms=extra_ms, **trace)

    def regular(self, at):
        if at < self.split:
            return self.mean_baseline
        # OnAttack follows damage. OnTryAttack precedes it. Expiry is exclusive.
        n = bisect_left(self.hits, at) - bisect_right(self.hits, at - 5000)
        if self.scale != 1.0:
            return self.amount * min(1.0, self.scale * (1 - .8 ** n))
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
    return Peach(profile, star, hits, split, end, model.art_effects.rows["peach_enemy_dmg_taken"], model.art_effects.mean_rows["peach_enemy_dmg_taken"])


def boss_mitigation(model, peach, split, end):
    """Expected incoming hit multiplier, including correlated dispel timing."""
    profile = encounter(model.content)
    if not profile or not any(b["state"] in TOUGHNESS for b in profile["buffs"]):
        return None
    cases = peach.cases if peach else list(battle_cases(profile, [], split, end))

    def factor(at, weakness):
        # The caller already includes the mean Weakness. Weight the prevented
        # damage by the Weakness actually active in each timing case.
        extra = peach.amount if peach else 0
        base = 100 + weakness - (peach.value(at) - peach.regular(at) if peach else 0)
        loss = sum(p * toughness(intervals, at) *
                   (base + (extra if hit is not None and hit <= at < hit + 5000 else 0))
                   for p, hit, _, intervals in cases)
        return 1 - loss / (100 + weakness)

    return factor


@lru_cache(maxsize=512)
def silver_stacks(n):
    """Mean of min(5, Binomial(n, .15)) for the preceding five seconds."""
    from math import comb
    return 5 - sum((5 - k) * comb(n, k) * .15 ** k * .85 ** (n - k)
                   for k in range(min(n + 1, 5)))


def equipped_silver(model, peach, split, end):
    from ..artifacts import sv, effect_scale
    star = model.art_effects.equipped.get("silver_pendant")
    if star is None or encounter(model.content) is None:
        return None
    hits = peach.hits if peach else sorted(opportunities(model.content.timeline, split, end))
    scale = effect_scale("silver_pendant")          # hidden ``artifact_effect_scale`` (engine/rng_variance.py): 1.0 = the model's mean
    amount = sv("silver_pendant_enemy_dmg_taken", star) * scale
    baseline = model.art_effects.mean_rows["silver_enemy_dmg_taken"]        # (the row carries the scale: the normal-monster phase keeps its mean)

    def value(at):
        if at < split:
            return baseline
        n = bisect_left(hits, at) - bisect_right(hits, at - 5000)
        return amount * silver_stacks(n)

    return value
