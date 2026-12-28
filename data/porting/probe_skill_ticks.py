"""Offline skill threshold probe. Speeds are effective multipliers per update."""
from dataclasses import dataclass
from itertools import repeat


STEP = 100


@dataclass(frozen=True)
class Timing:
    fires: tuple
    completed: int
    next_available: int
    excess: float


def cast(duration, offsets, speeds, *, linked=False, carry=0.):
    """Relative to activation. Only ordinary reservations advance immediately."""
    if duration <= 0:
        raise ValueError("Expected an animated skill")
    elapsed = carry
    pending = iter(offsets)
    threshold = next(pending, None)
    fires = []
    # Begin explicitly checks zero even when elapsed has been seeded.
    while threshold is not None and threshold <= 0:
        fires.append(0)
        threshold = next(pending, None)
    for index, speed in enumerate(speeds, start=int(linked)):
        if speed <= 0:
            continue
        at = STEP * index
        elapsed += STEP * speed
        while threshold is not None and elapsed >= threshold:
            fires.append(at)
            threshold = next(pending, None)
        if elapsed >= duration:
            return Timing(tuple(fires), at, at + STEP, min(duration, elapsed - duration))
    raise ValueError("Speed samples ended before completion")


class Controller:
    """One creature, successful activations and normal completions only."""

    def __init__(self):
        self.carry = {}

    def complete(self, skill, duration, offsets, speeds, *, linked=False):
        timing = cast(duration, offsets, speeds, linked=linked,
                      carry=self.carry.get(skill, 0.))
        self.carry[skill] = timing.excess
        return timing


if __name__ == "__main__":
    assert cast(600, (600,), [1.] * 6) == Timing((500,), 500, 600, 0.)
    assert cast(600, (0, 600), [1.] * 6, linked=True).fires == (0, 600)
    assert cast(700, (600,), [1.4999] * 5).fires == (400,)
    assert cast(600, (400, 600), [1., 1., 2., 2.]).fires == (200, 300)
    for speed in (1., 1.4999, 1.5, 1.573):
        print(speed, cast(1000, (600,), repeat(speed)))

    clock = Controller()
    first = clock.complete(103030, 1000, (600,), repeat(1.573))
    # A different skill must not borrow the previous animation's excess.
    assert clock.complete(104020, 700, (400,), repeat(1.)).fires == (300,)
    assert clock.complete(104021, 700, (400,), repeat(1.), linked=True).fires == (400,)
    second = clock.complete(103030, 1000, (600,), repeat(1.))
    assert second.fires == (400,) and second.next_available == 900
    assert Controller().complete(103030, 1000, (600,), repeat(1.)).fires == (500,)
    assert cast(50, (0, 10), [2.], linked=True, carry=50) == Timing((0, 100), 100, 200, 50)
    clock = Controller()
    series = [clock.complete(103030, 1000, (600,), repeat(1.573)) for _ in range(4)]
    assert [t.fires[0] for t in series] == [300, 300, 300, 200]
    assert [t.next_available for t in series] == [700, 600, 700, 600]
    for index, timing in enumerate(series, 1):
        print("Meso Explosion", index, timing)
