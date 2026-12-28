"""Offline skill threshold probe. Speeds are effective multipliers per update."""
from itertools import repeat


def fire_ms(threshold, speeds, first_credit_ms, carry=0., step=100):
    if threshold <= 0:
        return 0
    elapsed = carry
    for index, speed in enumerate(speeds):
        elapsed += step * speed
        if elapsed >= threshold:
            return first_credit_ms + index * step
    return None


if __name__ == "__main__":
    assert fire_ms(600, [1.] * 6, 100) == 600
    assert fire_ms(600, [1.4999] * 4, 100) is None
    assert fire_ms(600, [1., 1., 2., 2.], 0) == 300
    assert fire_ms(600, [1.] * 5, 100, carry=100) == 500
    for speed in (1., 1.4999, 1.5, 1.573):
        print(speed, [fire_ms(600, repeat(speed, 6), phase) for phase in (0, 100)])
