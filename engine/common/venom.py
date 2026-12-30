"""Per-target nonrefreshable Venom and attacks against poisoned targets."""
from ..data import timeline_rules

from collections import defaultdict

from .impact import landed_time
from .passive import activations
from .persistent import periodic_hits
from ..data.timeline_rules import SOURCES


def target_hits(attacks, chance, lifetime, end, toxic):
    # One representative per distinct target cap. Assume the same front
    # targets remain in range until phase change. Collapse tied damage ticks.
    poison, extra = defaultdict(float), defaultdict(float)
    lower = 0
    for slot in sorted({n for _, n in attacks if n > 0}):
        width = slot - lower
        lower = slot
        attempts = ((at, chance) for at, n in attacks if n >= slot)
        for at, mass in activations(attempts, lifetime):
            # mass = chance * P(unpoisoned before this contact). Assume
            # Toxic Venom checks the previous state on the applying hit.
            extra[at] += width * toxic * max(0., 1 - mass / chance)
            for hit in periodic_hits(at, 1000, lifetime, end):
                poison[hit] += width * mass
    return {"VENOM": sorted(poison.items()), "TOXIC_VENOM": sorted(extra.items())}


def marked_contacts(attacks, period, cap, split):
    """92040 marks on a battle timer. 92041 consumes once per struck target."""
    prior = marked = 0
    for at, count in attacks:
        cycle = at // period
        if not cycle or cycle * period < split:
            continue
        if cycle != prior:
            marked = 0
            prior = cycle
        reached = min(count, cap)
        if reached > marked:
            yield at, reached - marked
            marked = reached


def venom_hits(model, t, ticks, split, end, direct_hit=landed_time):
    rules = model.DATA.VENOM
    chance = next(p for level, p in rules["chance"] if model.level >= level)
    attacks = [(at, model.skills["DARK_FLARE"]["targets"]) for at in ticks["DARK_FLARE"]]
    for c in t.casts:
        if not c.basic and c.skill not in timeline_rules.VENOM_TRIGGERS:
            continue
        key = SOURCES.get(c.skill, "basic").split()[0]
        n = model.venom_basic_targets if c.basic else model.skills[key]["targets"]
        for event in c.events:
            at = direct_hit(key, c.skill, event, split, end, t.motion)
            if at is not None:
                attacks.append((at, n))
    attacks.sort()
    boss = [(at, 1) for at, _ in attacks if at >= split]
    pack = [(at, model.fight.cap_targets(n)) for at, n in attacks if not split or at < split]
    toxic = model.DATA.TOXIC_VENOM["chance"]
    results = []
    for contacts, cap, start, stop in ((boss, 1, split, end), (pack, model.fight.max_enemies_hit, 0, split or end)):
        hits = (target_hits(contacts, chance, rules["lifetime_ms"], stop, toxic)
                if hasattr(model, "venom_rate") else {})
        if hasattr(model, "assassin_rate"):
            skill = model.skills["MARK_OF_ASSASSIN"]
            width = min(cap, skill["targets"])
            marks = marked_contacts(contacts, round(skill["cooldown"] * 1000), width, start)
            hits["MARK_OF_ASSASSIN"] = [(at, n / width) for at, n in marks] if width else []
        results.append(hits)
    return results


class LaneVenom:
    """Exact marginal poison occupancy for each normal monster's contact history."""

    def __init__(self, sources, chance, lifetime, toxic, stop, damage, marking=None, weakness=None, boss_damage=None, boss_weakness=None):
        from collections import deque
        self.sources, self.chance, self.lifetime = sources, chance, lifetime
        self.toxic, self.stop, self.damage = toxic, stop, damage
        self.marking = marking
        self.weakness = weakness or {}
        self.boss_damage = boss_damage
        self.boss_weakness = boss_weakness or {}
        self.marked = {}
        self.active = defaultdict(deque)
        self.ticks = defaultdict(lambda: defaultdict(float))

    def occupied(self, at, slot):
        active = self.active[slot]
        while active and active[0][0] <= at:
            active.popleft()
        return min(1., sum(p for _, p in active))

    def multiplier(self, key, at, slot):
        # Poison ticks and Toxic Venom already condition on an active application.
        fractions = self.boss_weakness if slot == -1 else self.weakness
        if key in ("VENOM", "TOXIC_VENOM") or not fractions or at >= self.stop:
            return 1.
        fraction = fractions.get(key, fractions[None])
        return 1 - fraction * (1 - self.occupied(at, slot))

    def mark(self, slots):
        # Uniform draw without replacement. Only marginal inclusion matters
        # for expected damage, and the first eligible hit consumes the mark.
        probability = min(1., self.marking[1] / len(slots)) if slots else 0.
        self.marked = dict.fromkeys(slots, probability)

    def contacts(self, at, contacts, schedule):
        """Yield one reserved group per effect. Rolls on different victims are independent."""
        if at >= self.stop:
            return
        extra = defaultdict(float)
        marked = {}
        for key in self.sources:
            for victims in contacts.get(key, ()):
                for slot in victims:
                    if slot in self.marked:
                        marked[slot] = self.marked.pop(slot)
                    if not self.chance:
                        continue
                    busy = self.occupied(at, slot)
                    active = self.active[slot]
                    if busy and self.toxic:
                        extra[slot] += busy * self.toxic
                    mass = (1 - busy) * self.chance
                    if mass:
                        active.append((at + self.lifetime, mass))
                        for tick in periodic_hits(at, 1000, self.lifetime, self.stop):
                            if tick not in self.ticks:
                                schedule(tick)
                            self.ticks[tick][slot] += mass
        for row, victims in (("VENOM", self.ticks.pop(at, None)), ("TOXIC_VENOM", extra),
                             ("MARK_OF_ASSASSIN", marked)):
            if victims:
                yield row, self.damage(row, at), tuple(victims.items())
