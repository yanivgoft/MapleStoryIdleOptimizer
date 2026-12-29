"""Bishop 63050 grants 63051 and can launch a separate 63052 volley."""
from ..data import timeline_rules as rules

from collections import defaultdict

from .damage import q_roll
from .impact import landed_time
from .passive import activations, contact_reader


def rolls(attacks, rules, split):
    """Expected individual target hits. Equal target slots share a distribution."""
    first, second, cooldown, duration, volley = rules
    if volley:
        for at, chance in activations(((at, q_roll(first, n)) for at, n in attacks), cooldown):
            if chance:
                yield at + 400, chance, True
    # Track one target per distinct source cap, assuming stable nested packs.
    # The grant clock crosses the phase boundary, the target lock does not.
    lower = 0
    for slot in sorted({n for _, n in attacks if n > 0}):
        width = slot - lower
        lower = slot
        states = {(0, 0, 0, 0, 0): 1.}
        for at, n in attacks:
            start_chance = q_roll(first, n)
            updated = defaultdict(float)
            hits = 0.
            for (ready, start, stop, locked, previous), mass in states.items():
                if locked <= at:
                    locked = 0
                if stop <= at:
                    start = stop = 0
                if previous <= at:
                    previous = 0
                active = at < previous or start <= at < stop
                fire = second if slot <= n and active and not locked else 0.
                hits += mass * fire
                grant = start_chance if ready <= at else 0.
                for block, prob in ((locked, 1 - fire), (at + 1000, fire)):
                    if not prob:
                        continue
                    if at < split <= block:
                        block = split
                    if grant:
                        # The old grant can expire during the 400 ms reservation.
                        begin = at + 400
                        updated[at + cooldown, begin, begin + duration, block, min(stop, begin)] += mass * prob * grant
                    if grant < 1:
                        updated[ready if ready > at else 0, start, stop, block, previous] += mass * prob * (1 - grant)
            states = updated
            if hits:
                yield at, hits * width, False


def feather(model, t, ticks, split, base, end, weight, samples, pack=None, live=None):
    contacts = [(at, "BAHAMUT") for at in ticks["BAHAMUT"]]
    for c in t.casts:
        key = "BIG_BANG" if c.basic else rules.FEATHER_TRIGGERS.get(c.skill)
        if not key:
            continue
        for event in c.events:
            at = landed_time(key, c.skill, event, split, end, t.motion)
            if at is not None and c.skill == rules.GENESIS:
                at = t.queue_time(c.skill, at)
            if at is not None and at < end:
                contacts.append((at, key))
    contacts.sort()
    counts, scales = {}, []
    for branch in ("boss", "normal"):
        normal = branch == "normal"
        width = model.enemies_hit("TRIUMPH_FEATHER") if normal else 1
        attacks = [(at, model.enemies_hit(key) if at < split or normal else 1)
                   for at, key in contacts if not normal or not split or at < split]
        if normal and live is not None:
            read = contact_reader(live)
            attacks = [(at, read(at, key, model.enemies_hit(key)))
                       for at, key in contacts if at < split]
        weighted = []
        counts[branch] = 0.
        for release, p, volley in rolls(attacks, model.feather_rules, split):
            if release >= end:
                continue
            hit = landed_time("TRIUMPH_FEATHER", rules.FEATHER_VOLLEY if volley else rules.FEATHER_SINGLE,
                              release, split, end, t.motion)
            if hit is None or (split and (hit < split) != normal):
                continue
            mass = p * (width if volley else 1)
            counts[branch] += mass
            weighted.append((hit, mass * weight(hit)))
        if not normal:
            samples.extend(sorted(weighted))
        elif pack is not None:
            pack.extend(weighted)
        duration = (split or base) if normal else base - split
        expected = model.triumph_feather[branch + "_rate"] * width * duration / 1000
        scales.append(sum(w for _, w in weighted) / expected if expected else 0.)
    return (*scales, counts)
