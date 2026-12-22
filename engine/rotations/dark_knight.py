"""Beholder projectile lifetime and Revenge state lockout."""
from ..data.timeline_rules import SOURCES


class Eye:
    @staticmethod
    def options(level, inputs):
        return {34061 if level >= 110 else 32030}

    def __init__(self, level, *_):
        self.spawn = -20000
        self.ready = 0
        self.ticks, self.revenge = [], []

    def live(self, at):
        return self.spawn <= at < self.spawn + 20000

    def allows(self, row, at):
        return self.live(at)

    def observe(self, cast):
        if cast.skill == 32020:
            self.spawn = cast.start + 500
            self.ticks.extend(range(self.spawn + 1000, self.spawn + 20001, 1000))
        elif cast.basic or cast.skill in SOURCES:
            for at in cast.events:
                if self.live(at) and at >= self.ready:
                    self.revenge.append(at)
                    self.ready = at + 5000


def samples(clock, rates):
    from . import both
    eye = Eye(0)
    for cast in clock.casts:
        eye.observe(cast)
    return {key: both(rates[key], ((at, 1.) for at in times))
            for key, times in (("EVIL_EYE_OF_DOMINANT", eye.ticks),
                               ("REVENGE_OF_THE_EVIL_EYE", eye.revenge)) if key in rates}
