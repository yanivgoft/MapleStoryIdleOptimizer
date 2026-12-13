#!/usr/bin/env python3
"""ENGINE-ONLY: Hexagon Necklace multiplies the VALUE of the Damage % stat (user, 2026-12-06): the Damage bracket is ``1 + D (1 + x s) / 100``, not ``(1 + D / 100)(1 + x s / 100)``.

Checked on the model's own numbers: ``art_damage`` / the Damage factor of every class module equals the exact identity ``(1 + D (1 + h / 100) / 100) / (1 + D / 100) = 1 + h D / (100 + D) / 100`` for the
fight-average Hexagon value h; no Damage % = no gain; Bishop adds it inside its additive Damage bracket.

    python3 tests/golden/test_hexagon_damage_value.py        (also pytest-collectable)
"""
import importlib
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import CLASSES  # noqa: E402
from engine.artifacts import Pre  # noqa: E402

HEX = [{"key": "hexagon_necklace", "star": 5}]


def inputs(cid, damage, artifacts):
    m = importlib.import_module(f"engine.classes.{cid}")
    return m, dict(m.defaults("Chapter Boss"), level=150, flat_attack=200000, attack_pct=300, damage=damage, artifacts=artifacts, typed_includes_artifacts=False)


def test_pre_rescale_identity():
    class Stub(Pre):
        def __init__(self):
            self.hex_v_raw, self.hex_avg_raw = 30.0, 45.0
    p = Stub()
    for d in (0.0, 50.0, 906.0):
        p.scale_hexagon(d)
        for raw, eff in ((30.0, p.hex_v), (45.0, p.hex_avg)):
            assert math.isclose((1 + d * (1 + raw / 100) / 100) / (1 + d / 100), 1 + eff / 100, rel_tol=1e-12), (d, raw)
    p.scale_hexagon(0.0)
    assert p.hex_v == 0.0 and p.hex_avg == 0.0
    p.scale_hexagon(906.0)           # idempotent: always rescales the raw values
    a = p.hex_avg
    p.scale_hexagon(906.0)
    assert p.hex_avg == a


def test_every_class_uses_the_value_form():
    for cid in CLASSES:
        m, inp = inputs(cid, 400.0, HEX)
        model = m.model(inp)
        pre = model.art_pre
        assert pre.hex_avg_raw > 0
        d = model.damage + (model.damage_bonus if cid == "bishop" else 0.0)
        eff = pre.hex_avg_raw * d / (100 + d)
        assert math.isclose(pre.hex_avg, eff, rel_tol=1e-12), (cid, pre.hex_avg, eff)
        if cid == "bishop":
            assert math.isclose(model.art_damage, pre.hex_avg_raw * d / 100, rel_tol=1e-12)             # additive inside the bracket: D x h
        else:
            joint = getattr(model, "art_joint_damage", None)
            if joint is None:
                joint = model.art_damage
            assert joint >= pre.hex_avg - 1e-9                                                            # (+ enemy damage taken where the class shares that bucket)


def test_no_damage_no_gain():
    for cid in CLASSES:
        if cid in ("bishop", "blaze_wizard", "wind_archer"):
            continue                       # (their own live Damage % - Holy Symbol's Damage Boost, Greater Flame Elemental, Storm Elemental - is in the bucket too)
        m, off = inputs(cid, 0.0, [])
        _m, on = inputs(cid, 0.0, HEX)
        assert math.isclose(m.compute(off)["total_dps"], m.compute(on)["total_dps"], rel_tol=1e-9), cid


def test_gain_grows_with_damage_and_is_below_the_old_value():
    m, off = inputs("fp_mage", 900.0, [])
    _m, on = inputs("fp_mage", 900.0, HEX)
    new_gain = m.compute(on)["total_dps"] / m.compute(off)["total_dps"]
    assert new_gain > 1.2
    # the old separate-factor model would have given (1 + hex_avg_raw / 100) on the Damage bracket's share: the value form is lower at any Damage % > 0
    pre = m.model(on).art_pre
    assert 1 + pre.hex_avg / 100 < 1 + pre.hex_avg_raw / 100


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
