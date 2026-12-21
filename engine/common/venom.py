"""Per-target nonrefreshable Venom and attacks against poisoned targets."""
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


def venom_hits(model, t, ticks, split, end):
    rules = model.DATA.VENOM
    chance = next(p for level, p in rules["chance"] if model.level >= level)
    attacks = [(at, model.skills["DARK_FLARE"]["targets"]) for at in ticks["DARK_FLARE"]]
    for c in t.casts:
        if not c.basic and c.skill not in (92020, 93020, 94020, 94030, 103020, 104020, 104030):
            continue
        key = SOURCES.get(c.skill, "basic").split()[0]
        n = model.venom_basic_targets if c.basic else model.skills[key]["targets"]
        for event in c.events:
            at = landed_time(key, c.skill, event, split, end, t.motion)
            if at is not None:
                attacks.append((at, n))
    attacks.sort()
    boss = [(at, 1) for at, _ in attacks if at >= split]
    pack = [(at, model.fight.cap_targets(n)) for at, n in attacks if not split or at < split]
    toxic = model.DATA.TOXIC_VENOM["chance"]
    return (target_hits(boss, chance, rules["lifetime_ms"], end, toxic),
            target_hits(pack, chance, rules["lifetime_ms"], split or end, toxic))
