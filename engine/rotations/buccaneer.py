"""Sea Serpent trigger cooldown, stone generation and Assault Mode."""
from ..data import buccaneer as data
from ..common.fight import eff_cooldown


class Serpent:
    @staticmethod
    def options(level, inputs):
        return {113030} if level >= 66 else set()

    def __init__(self, level, cdr):
        self.level = level
        self.stones = 5 if level >= 68 else 0
        self.next_hit = self.expiry = 0
        base, steps = data.SSB_COOLDOWN
        self.cd = round(1000 * eff_cooldown(base - sum(v for lv, v in steps if level >= lv), "", 0, cdr))
        self.windows, self.stack_times, self.bursts, self.assaults = [], [(0, self.stones)], [], []

    def allows(self, row, at):
        return self.stones >= 5

    def observe(self, cast):
        if not cast.events:
            return
        at = cast.events[0]
        if cast.skill == 113030:
            base, lv, bonus = data.ASSAULT_DURATION
            self.expiry = at + 1000 * (base + (bonus if self.level >= lv else 0))
            self.windows.append((at, self.expiry))
            self.stones = 0
            self.stack_times.append((at, 0))
        elif cast.basic and self.level >= 35 and at >= self.next_hit:
            self.next_hit = at + self.cd
            if at < self.expiry and self.level >= 69:
                self.assaults.append(at + 500)
            else:
                self.bursts.append(at + 400)
                if self.level >= 66 and at >= self.expiry:
                    self.stones = min(5, self.stones + (2 if self.level >= 104 else 1))
                    self.stack_times.append((at, self.stones))

    def active(self, at):
        return any(a <= at < b for a, b in self.windows)


def replay(clock, level):
    from . import state_for
    state = state_for(clock.actions) or Serpent(level, 0)
    for cast in clock.casts:
        state.observe(cast)
    return state
