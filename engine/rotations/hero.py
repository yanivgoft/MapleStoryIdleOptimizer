"""Combo Attack 12030 and Combo Synergy 13050."""
from ..data.timeline_rules import SOURCES


def chance(level):
    return .5 if level >= 75 else .4


class Combo:
    @staticmethod
    def options(level, inputs):
        return {14020}

    def __init__(self, level, cdr, split, targets):
        self.p = chance(level)
        self.split = split
        self.targets = min(6, targets or 6)
        self.limit = 8 if level >= 118 else 7 if level >= 110 else 5
        self.count = self.expiry = 0

    def allows(self, row, at):
        return at < self.expiry and self.count >= 5

    def observe(self, cast):
        # Deterministic estimate of first readiness. Enhanced Blow checks
        # five stacks without spending them. Lines do not roll separately.
        if cast.basic or cast.skill in SOURCES:
            for at in cast.events:
                if at >= self.expiry:
                    self.count = 0
                n = self.targets if at < self.split else 1
                self.count = min(self.limit, self.count + n * self.p)
                self.expiry = at + 10000
