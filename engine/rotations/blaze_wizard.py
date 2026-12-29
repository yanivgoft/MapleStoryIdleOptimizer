"""Fires of Creation, paired Lion/Fox cooldown groups."""
from ..data.blaze_wizard import FOX_STRIKE_OFFSETS, FOX_DAMAGE_DELAY_MS, FOX_TRAVEL_MS_PER_M
from ..data.timeline_rules import SOURCES


def fox_contact(motion, release):
    # GetDamageR on both 154072 and 154074 reserves damage independently.
    distance = motion.distance(release) if motion else 0
    return release + FOX_DAMAGE_DELAY_MS + int(distance * FOX_TRAVEL_MS_PER_M / 1000)


class Spirit:
    @staticmethod
    def options(level, inputs):
        return {154020, 154025, 154070, 154075}

    def __init__(self, level, cdr, split, targets):
        self.split = split

    def allows(self, row, at):
        return (row["id"] in (154025, 154075)) == (at >= self.split)

    def observe(self, cast):
        pass


def samples(clock, rates, skills):
    from . import both
    from ..common.movement import in_area
    hits = {key: [] for key in rates}
    for c in clock.casts:
        for key in SOURCES.get(c.skill, "").split():
            if key not in hits:
                continue
            s = skills[key]
            for event in c.events:
                at = event if "icd" in s else clock.queue_time(c.skill, event)
                if "icd" in s:
                    offsets = range(round(1000*s["icd"]), round(1000*s["window"])+1, round(1000*s["icd"]))
                elif c.skill == 154075:
                    contact = fox_contact(clock.motion, at)
                    if key.endswith("_STRIKES"):
                        # Model OnTryAttack at parent contact (154071).
                        hits[key].extend((fox_contact(clock.motion, contact + delay), 1.)
                                         for delay in FOX_STRIKE_OFFSETS)
                    else:
                        hits[key].append((contact, 1.))
                    continue
                else:
                    offsets = (0,)
                hits[key].extend((at + delta, 1.) for delta in offsets
                                 if in_area(clock.motion, c.skill, at, at+delta))
    return {key: both(rates[key], events) for key, events in hits.items()}
