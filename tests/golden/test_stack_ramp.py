#!/usr/bin/env python3
"""ENGINE-ONLY: the ramp-up of stacking buffs that refresh together (Arcane Aim of FP / IL Mage and Bishop, Bowmaster's Concentration; user, 2026-12-06).

The stacks arrive faster than they expire and never fall off inside a fight, so a TIMED fight / PvP starts at 0 stacks and reaches the maximum; continuous hunting is at the maximum.
``engine.common.fight.stack_ramp_avg`` is the time average of the compounded factor / the stack count; Arcane Aim's per-branch ratio to its maximum is ``ModelBase.arcane_aim_ramp``
(applied through ``timing_factors``); Concentration's average stacks feed its Crit Damage.

    python3 tests/golden/test_stack_ramp.py        (also pytest-collectable)
"""
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine.common.fight import stack_ramp_avg  # noqa: E402


def test_limits():
    assert stack_ramp_avg(0, 1.0, 5, 3.0) == 1.03 ** 5            # no timed fight: the maximum
    assert stack_ramp_avg(70, 1e6, 5, 3.0) == 1.03 ** 5 or math.isclose(stack_ramp_avg(70, 1e6, 5, 3.0), 1.03 ** 5, rel_tol=1e-9)
    assert stack_ramp_avg(70, 0.0, 5, 3.0) == 1.0                   # nothing ever stacks
    assert math.isclose(stack_ramp_avg(70, 1e6, 10, None, False), 10, rel_tol=1e-6)


def test_deterministic_ramp_is_the_closed_form():
    # one stack per second, max 10, 70 s: average count = (sum_{t} min(10, t)) / 70 over the continuous ramp = (10 x 10 / 2 + 60 x 10) / 70
    assert math.isclose(stack_ramp_avg(70, 1.0, 10, None, False, step=0.01), (50 + 600) / 70, rel_tol=1e-4)


def test_poisson_ramp_matches_a_simulation():
    rng = random.Random(7)
    rate, duration, top, p = 0.33, 70, 5, 4.35
    sims = 4000
    acc = 0.0
    for _ in range(sims):
        t, n, cur, total = 0.0, 0, 0, 0.0
        times = []
        while True:
            t += rng.expovariate(rate)
            if t >= duration:
                break
            times.append(t)
        # integrate (1 + p)^min(top, n(t)) over [0, duration]
        prev = 0.0
        for k, tk in enumerate(times):
            total += (1 + p / 100) ** min(top, k) * (tk - prev)
            prev = tk
        total += (1 + p / 100) ** min(top, len(times)) * (duration - prev)
        acc += total / duration
    assert math.isclose(stack_ramp_avg(duration, rate, top, p), acc / sims, rel_tol=2e-3)


def test_arcane_aim_ramp_in_the_classes():
    import importlib
    for cid in ("fp_mage", "ice_lightning_mage", "bishop"):
        m = importlib.import_module(f"engine.classes.{cid}")
        base = dict(level=150, flat_attack=200000, attack_pct=300, timeline_mode="Average")
        hunt = m.model(dict(m.defaults("Chapter Hunt"), **base))
        boss = m.model(dict(m.defaults("Chapter Boss"), **base))
        bt = m.model(dict(m.defaults("Breakthrough"), **base))
        assert hunt.ramp_b == hunt.ramp_n == 1.0, cid                         # continuous hunting: always at the maximum
        assert 0.9 < boss.ramp_b < 1.0 and boss.ramp_b == boss.ramp_n, cid       # one boss: ~15 s to 5 stacks
        assert bt.ramp_b < bt.ramp_n < 1.0 and bt.ramp_b < boss.ramp_b, cid     # a pack fills the stacks faster; the shorter fight costs more


def test_concentration_ramp():
    from engine.classes import bowmaster
    base = dict(level=150, flat_attack=200000, attack_pct=300, crit_rate=80, crit_damage=150, timeline_mode="Average")
    hunt = bowmaster.model(dict(bowmaster.defaults("Chapter Hunt"), **base))
    boss = bowmaster.model(dict(bowmaster.defaults("Chapter Boss"), **base))
    assert boss.crit_damage_bonus < hunt.crit_damage_bonus < boss.crit_damage_bonus + 6      # a few Crit Damage points lost to the ramp, not the whole buff


def test_refresh_together_stationary_matches_a_simulation():
    from engine.common.fight import refresh_stack_avg
    rng = random.Random(11)

    def sim(rate, duration, top, events=300000):
        n, time, acc = 0, 0.0, 0.0
        for _ in range(events):
            gap = rng.expovariate(rate)
            if n > 0:
                dt = min(gap, duration)
                acc += n * dt
                time += dt
                if gap > duration:          # the pile timed out, then nothing until the next event
                    n = 0
                    time += gap - duration
            else:
                time += gap
            n = min(top, n + 1)
        return acc / time
    for rate, duration, top in ((0.5, 2, 5), (0.45, 5, 5), (2.0, 2, 5)):
        assert math.isclose(refresh_stack_avg(rate, duration, top), sim(rate, duration, top), rel_tol=5e-3), (rate, duration)
    assert refresh_stack_avg(0.0, 5, 5) == 0.0
    assert math.isclose(refresh_stack_avg(50.0, 5, 5), 5.0, rel_tol=1e-9)                        # events much faster than the duration: always the maximum
    up = refresh_stack_avg(0.5, 2, 5, g=lambda n: 1.0 if n >= 1 else 0.0)
    assert 0.4 < up < 0.8 and up > refresh_stack_avg(0.5, 2, 5) / 5          # the share of time with any stack (Shadow Momentum's Attack mastery)


def test_hero_combo_ramp():
    from engine.classes import hero
    base = dict(level=150, flat_attack=200000, attack_pct=300, timeline_mode="Average")
    hunt = hero.model(dict(hero.defaults("Chapter Hunt"), **base))
    boss = hero.model(dict(hero.defaults("Chapter Boss"), **base))
    assert hunt.combo_stacks == 8 and hunt.combo_excess == 3                       # continuous hunting: the maximum (8 stacks from Lv118)
    assert 5.5 < boss.combo_stacks < 8 and boss.combo_excess < hunt.combo_excess
    assert boss.def_pen_eff < hunt.def_pen_eff or boss.def_pen_eff < 100


def test_fp_poison_ilm_frost_nw_momentum():
    from engine.classes import fp_mage, ice_lightning_mage, night_walker
    base = dict(level=150, flat_attack=200000, attack_pct=300, timeline_mode="Average")
    fb = fp_mage.model(dict(fp_mage.defaults("Chapter Boss"), **base))
    fh = fp_mage.model(dict(fp_mage.defaults("Chapter Hunt"), **base))
    assert fh.poison_stacks_avg == 5 and 3.5 < fb.poison_stacks_avg < 5                                  # packs keep the maximum, one boss ramps
    assert fb.ramp_rows["ELEMENTAL_DRAIN"][0] < fb.ramp_rows["POISON_BREATH"][0] < 1.0                     # the Elemental Drain row ticks once per stack
    assert fb.ramp_rows["BASIC_ATTACK"] == fb.ramp_rows["POISON_BREATH"]
    ilm = ice_lightning_mage.model(dict(ice_lightning_mage.defaults("Chapter Boss"), **base))
    assert 2.5 < ilm.frost_stacks_avg < 5 and ilm.damage_bonus < 45                                       # a 5 s pile that a gap can drop: well below 5 stacks
    nw = night_walker.model(dict(night_walker.defaults("Chapter Boss"), **base))
    assert 0 < nw.momentum_stacks < 5


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
