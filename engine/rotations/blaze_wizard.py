"""Fires of Creation, paired Lion/Fox cooldown groups."""
from ..data.blaze_wizard import FOX_STRIKE_OFFSETS
from ..data.timeline_rules import SOURCES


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
                elif key.endswith("_STRIKES"):
                    offsets = FOX_STRIKE_OFFSETS
                else:
                    offsets = (0,)
                hits[key].extend((at + delta, 1.) for delta in offsets
                                 if in_area(clock.motion, c.skill, at, at+delta))
    return {key: both(rates[key], events) for key, events in hits.items()}
