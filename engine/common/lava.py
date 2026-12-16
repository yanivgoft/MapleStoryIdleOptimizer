"""Flaming Lava 9051300–9051370. Each condition is a separate Final Damage modifier."""
from bisect import bisect_left, bisect_right
from math import prod

from .passive import activations
from .peach import battle_cases, encounter, opportunities, TOUGHNESS


def live_states(roll, at, dispel, removed):
    """Integrate over shared initial delays. A recast can restore a removed state."""
    _, _, (lo, hi, windows) = roll
    cuts = {lo, hi}
    for start, expiry, _ in windows:
        cuts.update(x for x in (at - start + 1, at - expiry + 1) if lo < x < hi)
    bounds = sorted(cuts)
    no_buff = total = 0.
    for left, right in zip(bounds, bounds[1:]):
        active = {state for start, expiry, state in windows
                  if left + start <= at < left + expiry
                  and not (removed is not None and state == removed and left + start <= dispel <= at)}
        weight = (right - left) / (hi - lo)
        defense = 1 - max((TOUGHNESS.get(state, 0) for state in active), default=0)
        total += weight * defense
        if not active:
            no_buff += weight
    return total, no_buff


def state_factor(rolls, at, hit, targets, buff):
    # Chapter 31's sole state is Shield, handled separately. The other
    # encounters have independent root clocks and one Toughness source.
    choices = targets if hit is not None and at >= hit else [None]
    result = 0.
    for removed in choices:
        factors = [live_states(r, at, hit, removed) for r in rolls]
        full = prod(v for v, _ in factors)
        empty = prod(p for _, p in factors)
        result += full + buff * (full - empty)
    return result / len(choices)


class Lava:
    def __init__(self, model, peach, split, end, poison, reset, stuns, events):
        self.peach = peach
        self.reset = reset
        self.poison = poison
        self.stuns = stuns
        self.split = split
        self.debuff = model.art_effects.rows["flaming_lava"] / 100
        self.buff = self.debuff / 2
        self.shield = self.debuff * 7.5
        self.silver = "silver_pendant" in model.art_effects.equipped
        self.hits = sorted(opportunities(model.content.timeline, split, end))
        self.dots = [(at, at + duration) for skill, duration in
                     ((54040, 20000), (94030, 5000), (104030, 5000))
                     for at in events[skill] if at >= split]
        timeline = model.content.timeline
        for event in events[14030]:
            at = timeline.queue_time(14030, event)
            if at is not None and at >= split:
                self.dots.append((at, at + 10000))
        job = model.DATA.__name__.split(".")[-1]
        self.ice_chance = 0.
        if job == "ice_lightning_mage" and model.level >= 72:
            self.ice_chance = .5 if model.level >= 82 else .25
        self.venom = []
        if model.level >= {"night_lord": 74, "shadower": 72}.get(job, float("inf")):
            chance = .6 if model.level >= 98 else .5
            # Venom cannot refresh until the previous ten-second state expires.
            self.venom = list(activations(((at, chance) for at in self.hits), 10000))
        self.shield_ms = model.content.timeline.shield_ms
        profile = encounter(model.content)
        self.shield_only = any(b["state"] == "Shield" for b in profile["buffs"])
        self.fixed_shield = "ShieldNotBuff" in profile["other"]
        self.cases = list(battle_cases(profile, peach.hits if peach else [], split, end, with_rolls=True))
        self.world = model.content_type == "World Boss"


    def no_debuff(self, at, skill_weakness):
        if skill_weakness or any(start < at < stop for start, stop in self.dots):
            return 0.
        none = 1.
        if self.ice_chance:
            n = bisect_left(self.hits, at) - bisect_right(self.hits, at - 7000)
            none *= (1 - self.ice_chance) ** n
        if self.venom:
            none *= max(0, 1 - sum(p for t, p in self.venom if at - 10000 < t < at))
        if self.reset:
            none *= 1 - self.reset.probability(at)
        if self.poison:
            none *= self.poison.empty[bisect_left(self.poison.clock, at)]
        for _, start, duration, chance in self.stuns:
            if start < at < start + duration:
                none *= 1 - chance
        for equipped, miss, duration in ((self.peach, .8, 5000), (self.silver, .85, 30000)):
            if equipped:
                none *= miss ** (bisect_left(self.hits, at) - bisect_right(self.hits, at - duration))
        return none

    def shield_active(self, at, hit):
        if not self.shield_ms:
            return False
        if self.shield_only:
            start = at - self.split - 26000
            if start < 0:
                return False
            elapsed = start % 25000
            return elapsed < self.shield_ms and not (hit is not None and at - elapsed <= hit <= at)
        if self.fixed_shield:
            start = at - self.split - 29300
            return start >= 0 and start % 24000 < self.shield_ms
        return False

    def factor(self, at, weakness, skill_weakness, guaranteed=False):
        if at < self.split:
            return 1.
        # Every modeled Weakness carries a Debuff tag. Only the zero-Weakness
        # outcomes can lose the ledger's assumed always-on Lava debuff bonus.
        none = 0 if guaranteed else self.no_debuff(at, skill_weakness)
        penalty = 100 * none * self.debuff / (1 + self.debuff)
        if self.world:
            return 1 - penalty / (100 + weakness)
        extra = self.peach.amount if self.peach else 0
        regular = weakness - (self.peach.value(at) - self.peach.regular(at) if self.peach else 0)
        result = 0.
        for probability, hit, targets, _, rolls in self.cases:
            states = 1 if self.shield_only else state_factor(rolls, at, hit, targets, self.buff)
            if self.shield_active(at, hit):
                states *= 1 + self.shield
            linked = hit is not None and hit <= at < hit + 5000
            result += probability * states * (100 + regular + (extra if linked else -penalty))
        return result / (100 + weakness)
