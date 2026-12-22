"""Sea Serpent trigger cooldown, stone generation and Assault Mode."""
from ..data import buccaneer as data
from ..common.fight import eff_cooldown


class Serpent:
    @staticmethod
    def options(level, inputs):
        return {113030} if level >= 66 else set()

    def __init__(self, level, cdr, *_):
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


def replay(clock, level, cdr=0):
    from . import state_for
    state = state_for(clock.actions) or Serpent(level, cdr)
    for cast in clock.casts:
        state.observe(cast)
    return state


def samples(state, rates, level, clock, split, end):
    from . import both
    from ..common.passive import rage_hits
    from ..common.movement import in_area
    rows = {}
    for key, hits, delay in (("SEA_SERPENT_BURST", state.bursts, 400),
                              ("SERPENT_ASSAULT", state.assaults, 0)):
        if key in rates:
            rows[key] = both(rates[key], ((at, 1.) for at in hits if not at - delay < split <= at))
    key = "RAGING_SERPENT_ASSAULT"
    if key in rates:
        _, rage = rage_hits(clock, level, split, end)
        # One projectile slot. A new creation supersedes its predecessor.
        starts = [hit + 500 for hit in rage if state.active(hit)]
        ticks = [a + tick for a, b in zip(starts, starts[1:] + [end])
                 for tick in range(1000, 5001, 1000) if a + tick < b and in_area(clock.motion, 114090, a, a+tick)]
        rows[key] = both(rates[key], ((at, 1.) for at in ticks))
    return rows
