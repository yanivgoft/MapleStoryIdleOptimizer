#!/usr/bin/env python3
"""ENGINE-ONLY: the MP cost of a stat is priced on the real costs, the plan search is unchanged (owner, 2026-12-24).

    python3 tests/golden/test_mp_aware_rotation.py        (also pytest-collectable; about a minute: the owner profile is built at two Total MP in worker processes)

Owner, 2026-12-24: 'a good plan will make sure only BASIC attacks lose the buff (Element Amplification), so the cost of less MP margin is more basic attacks that do not get the boost ... I would guess the same
issue goes into attack speed gains as well'.  KNOWN_GAPS "MP-aware rotation" has the measurements.  What this pins:

* the production rotation of the owner profile is the one the constant potion rule gives, pinned by digest (the MP-aware DEFERRAL rule of ``timeline.rotate`` - a cooldown attack skill below the line waits for a
  potion that is due soon - was deleted on 2026-12-25: it never raised the placement objective on the matrix; KNOWN_GAPS "MP-aware rotation");
* ``pin_slack``: a basic attack may run a share of its length past a pinned cast instead of idling for it (the carried plan of a probe idled for ~0.6 s at a pin, three quarters of what a skill level
  'lost' to its MP cost); 0 = the old rotation exactly;
* the carried-plan pricing that every character WITHOUT the analytic MP price keeps (``mp_pressure.ENABLED`` off here = the 2026-12-24 rows): the Stat values rows of the owner's Chapter Boss at 18,456 Total MP, the
  strict probe and the one also played with the pins loosened (never below the strict one); the analytic price of 2026-12-25 that replaces them for the owner's character is pinned in ``test_mp_pressure.py``.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
from engine import sensitivity as S  # noqa: E402
from engine.classes import fp_mage  # noqa: E402
from engine.common import mp_pressure, timeline as T  # noqa: E402
from snapshot_common import make_inputs  # noqa: E402

CHAPTER_BOSS = HERE / "fp_mage_owner_chapter_boss_2_inputs.json"
ROTATION_DIGEST = "db7ea20fccc7b2f1"            # sha256[:16] of the owner's Chapter Boss production rotation (skill, start, release, amped of every cast) under the constant MP potion rule (2026-12-24; the release of that morning: bedb2b823e36a657, potion 100 %)
ROTATION_BOSS_DPS = 2.7451007038990528e17  # Same casts and potion rule, audited fire and poison contacts.
AMP = (35, 10, 27.33)
BASIC = dict(id=1, cd=0, duration=600, events=[0], attack=True, basic=True, cost=40)
SKILL = dict(id=2, cd=20000, duration=800, events=[100], attack=True, basic=False, cost=100)


def test_the_rule_is_gone_and_slack_zero_is_the_old_rotation():
    """The deferral rule (``MP_DEFER`` / ``mp_defer_horizon`` / ``filler_ok``) was deleted (owner, 2026-12-25): nothing of it is left in the module, and ``pin_slack`` 0 is the old rotation exactly."""
    assert not any(hasattr(T, name) for name in ("MP_DEFER", "mp_defer_horizon", "filler_ok")) and T.PIN_SLACK == 0.0
    a = T.rotate([SKILL, BASIC], 20000, 0, capacity=1000, potion=1000, threshold=100, amp=AMP, initial=420)
    b = T.rotate([SKILL, BASIC], 20000, 0, capacity=1000, potion=1000, threshold=100, amp=AMP, initial=420, pin_slack=0.0)
    assert a == b
    assert a[0].skill == 2 and a[0].start == 0                                              # a skill below the line is cast at once (greedy): nothing holds it for the potion


def test_pin_slack_lets_a_basic_attack_run_slightly_past_a_pin():
    """A pinned cast 520 ms away and a 550 ms basic attack: the old rotation idles 520 ms for the pin; with slack 0.25 the basic attack (30 ms past the pin) is cast and the skill follows at 550.  A gap
    shorter than 75 % of a basic attack is still waited for."""
    basic = dict(id=1, cd=0, duration=550, events=[0], attack=True, basic=True)
    skill = dict(id=2, cd=10000, duration=300, events=[0], attack=True, basic=False)
    pin = lambda at: {2: (T.Pin(at),)}
    strict = T.rotate([skill, basic], 5000, 0, holds=pin(520))
    loose = T.rotate([skill, basic], 5000, 0, holds=pin(520), pin_slack=0.25)
    assert [c.start for c in strict[:1]] == [520] and strict[0].skill == 2
    assert [(c.skill, c.start) for c in loose[:2]] == [(1, 0), (2, 550)]
    near = T.rotate([skill, basic], 5000, 0, holds=pin(300), pin_slack=0.25)
    assert near[0].skill == 2 and near[0].start == 300                                    # 300 ms < 412 ms: still waited for
    plain = T.rotate([skill, basic], 5000, 0, holds={2: (T.Strict(520),)}, pin_slack=0.25)
    assert [(c.skill, c.start) for c in plain[:2]] == [(1, 0), (2, 550)]                  # a strict (replay) floor too
    assert T.rotate([skill, basic], 5000, 0, holds=pin(520), pin_slack=0.0) == strict


def _owner():
    return dict(json.loads(CHAPTER_BOSS.read_text()))


def test_the_production_rotation_of_the_owner_profile_is_the_constant_rules():
    """Deferral rule off, slack 0: the production rotation of the owner's Chapter Boss is the constant potion rule's (first potion at 40 %, then every 12 s; 26 holds)."""
    import hashlib
    base = S._Base(_owner(), class_module=fp_mage)
    t = base.model.content.timeline
    blob = json.dumps([(c.skill, c.start, c.release, c.amped) for c in t.casts])
    assert hashlib.sha256(blob.encode()).hexdigest()[:16] == ROTATION_DIGEST, "the production rotation of the owner's Chapter Boss moved"
    assert abs(base.model.result()["boss_dps"] / ROTATION_BOSS_DPS - 1) < 1e-9
    assert t.potion_threshold == 40 and len(base.inputs["timeline_hold"]) == 26
    assert t.pin_slack is None                                                             # the baseline is never played with the loosened pins


def _rows(args):
    """A worker process: the owner's Chapter Boss at Total MP ``mp``; ``mode`` = "strict" (no loosened probe, no analytic price: the release's carried-plan rows), "loose" (the loosened probe too: the rows of
    2026-12-24) or "analytic" (the price of 2026-12-25)."""
    mp, mode = args
    S.PROBE_PIN_SLACK = 0.0 if mode == "strict" else S.PROBE_PIN_SLACK
    mp_pressure.ENABLED = mode == "analytic"
    base = S._Base(dict(_owner(), total_mp=mp), class_module=fp_mage)
    entries = {k: (label, kind) for k, label, kind in S.stat_entries(base.spec, True)}
    keys = ("skill_lvl_4th", "skill_lvl_all", "attack_speed", "buff_duration_increase_pct", "mp_flat", "mp_pct_equips")
    return {k: S.stat_row(base, k, *entries[k]) for k in keys}


def test_the_carried_plan_rows_of_the_owner_are_what_they_were_for_the_characters_without_the_analytic_price():
    jobs = [(18456, "strict"), (18456, "loose"), (18456, "analytic"), (99999999, "analytic"), (99999999, "loose")]
    with ProcessPoolExecutor(max_workers=3) as pool:
        strict, loose, analytic, big_analytic, big_loose = list(pool.map(_rows, jobs))
    units = lambda rows, k: rows[k]["units_per_1pct"]
    # the owner's pool (the Element Amplification sweet spot of the constant rule is 18,928: 2.5 % above his pool): the release priced 8.27 / 3.34 units per 1 % with the searched potion; with the constant rule the
    # strict probe reads 9.47 / 3.56 and the loosened one 7.20 / 3.18 (the same character without an MP limit: 3.86 / 2.29)
    assert 9.2 < units(strict, "skill_lvl_4th") < 9.7 and 3.4 < units(strict, "skill_lvl_all") < 3.7, (units(strict, "skill_lvl_4th"), units(strict, "skill_lvl_all"))
    assert 7.0 < units(loose, "skill_lvl_4th") < 7.4 and 3.0 < units(loose, "skill_lvl_all") < 3.35, (units(loose, "skill_lvl_4th"), units(loose, "skill_lvl_all"))
    for key in ("skill_lvl_4th", "skill_lvl_all"):
        assert units(loose, key) < units(strict, key)                                      # a loosened probe is never below the strict one: never a smaller value ...
        assert units(loose, key) > units(big_loose, key) * 1.05                            # ... and the real MP cost is still there: a level is worth less than without an MP limit
    # Max MP / Buff Duration: the same two candidates, never below the strict probe (a row read as units per 1 %: smaller = worth more)
    for key in ("mp_flat", "mp_pct_equips", "buff_duration_increase_pct"):
        assert 0 < units(loose, key) <= units(strict, key) * (1 + 1e-12), (key, units(loose, key), units(strict, key))
    # the analytic price of 2026-12-25 (test_mp_pressure.py has the tables): between the unlimited rows and the carried-plan rows, smooth; Buff Duration is a carried-plan probe in both (not an MP row)
    assert 5.0 < units(analytic, "skill_lvl_4th") < 6.8 and 2.6 < units(analytic, "skill_lvl_all") < 3.3 and 6.8 < units(analytic, "attack_speed") < 8.5
    assert units(analytic, "buff_duration_increase_pct") == units(loose, "buff_duration_increase_pct")
    # unlimited MP: nothing reads the pool, every row of the analytic price is the old row bit for bit (the Max MP % row aside: a 1e-12 float residue of a model run at 100,001,000 MP read 7.6e9 units, now None)
    for key in ("skill_lvl_4th", "skill_lvl_all", "attack_speed", "buff_duration_increase_pct", "mp_flat"):
        row = dict(big_analytic[key])
        free = row.pop("dps_gain_mp_free", None)                                   # (the additive field of the level rows: the damage-only gain, which IS the row's gain at unlimited MP)
        assert free is None or free == row["dps_gain"], key
        assert json.dumps(row, sort_keys=True, default=str) == json.dumps(big_loose[key], sort_keys=True, default=str), key
    assert big_analytic["mp_pct_equips"]["units_per_1pct"] is None or big_analytic["mp_pct_equips"]["units_per_1pct"] > 1e6


def test_the_attack_speed_mp_term_exists_only_where_the_pool_matters():
    base = S._Base(_owner(), class_module=fp_mage)
    economy = mp_pressure.economy(base)
    assert economy is not None and 0 < economy.f < 0.3
    rows = {s["key"] for s in base.model.result()["skills"]}
    eps = economy.speed_eps(rows, 8.0, 1.035)
    for branch in eps.values():
        assert all(v <= 0 for v in branch.values())
    assert eps["boss"]["BASIC_ATTACK"] < 0 and "COMPANION" not in eps["boss"]
    # no Element Amplification (every other class), no Total MP, no cast timeline: no economy - the stack is what it was
    from engine.classes import hero
    inputs = make_inputs(hero, "Chapter Boss", "late", False, timeline_mode="Timeline", total_mp=12000)
    assert mp_pressure.economy(S._Base(inputs, class_module=hero)) is None
    assert mp_pressure.economy(S._Base(dict(_owner(), total_mp=0), class_module=fp_mage)) is None


def _cheap_base(total_mp=12000, **over):
    inputs = make_inputs(fp_mage, "Weapon Dungeon", "late", False, level=122, skill_lvl_4th=153, skill_lvl_all=55, timeline_mode="Timeline", total_mp=total_mp, **over)
    return S._Base(inputs, class_module=fp_mage)


def test_the_loosened_candidate_is_only_for_a_move_up_of_a_rotation_stat():
    """The typed state is the baseline (never loosened: a 'no change' run must read 1.0), a probe BELOW the baseline cannot replay the plan of one with more (the never-worse rule); a skill level / Max MP /
    Buff Duration probe above it is the better of the strict and the loosened one."""
    mp_pressure.ENABLED = False                      # the carried-plan machinery (the analytic price of 2026-12-25 has no pins to loosen: its own test is below)
    try:
        _check_the_loosened_candidate()
    finally:
        mp_pressure.ENABLED = True
    priced = _cheap_base()
    assert mp_pressure.economy(priced) is not None
    calls = []
    priced.slack_block = lambda *a, **k: calls.append(a[0])
    cur = priced.inputs["skill_lvl_4th"]
    priced.block_or_loose({"skill_lvl_4th": cur + 10}, {})
    priced.block_or_loose(None, {"mp_extra": 500.0})
    assert not calls, "a skill level / Max MP what-up of a priced character reads the frozen-economy damage and the analytic MP price: no loosened candidate"
    priced.block_or_loose({"buff_duration_increase_pct": priced.inputs["buff_duration_increase_pct"] + 10}, {})
    assert calls, "Buff Duration is not an MP row: its probe keeps the loosened candidate"


def _check_the_loosened_candidate():
    base = _cheap_base()
    calls = []
    real = base.slack_block
    base.slack_block = lambda *a, **k: (calls.append(a[0]), real(*a, **k))[1]
    cur = base.inputs["skill_lvl_4th"]
    assert base.block_or_loose(None, {}) == base.block(None, {})
    assert base.block_or_loose({"skill_lvl_4th": cur}, {}) == base.block({"skill_lvl_4th": cur}, {})
    assert base.block_or_loose({"skill_lvl_4th": cur - 10}, {}) == base.block({"skill_lvl_4th": cur - 10}, {})
    assert base.block_or_loose({}, {"mp_extra": 0.0}) == base.block({}, {"mp_extra": 0.0})
    assert not calls, calls
    up = base.block_or_loose({"skill_lvl_4th": cur + 10}, {})
    assert calls and up[1] >= base.block({"skill_lvl_4th": cur + 10}, {})[1] - 1e-9
    naive = S._Base(dict(base.inputs), naive=True, class_module=fp_mage)
    assert naive.slack_block({"skill_lvl_4th": cur + 10}, {}) is None                       # the workbook semantics


def test_average_mode_and_a_closed_form_fight_read_the_old_numbers():
    """Without a cast timeline (Average mode) the loosened candidate and the MP term do not exist: every level row and the Attack Speed row are the old bits."""
    def rows(inputs, old):
        S.PROBE_PIN_SLACK = 0.0 if old else 0.25
        mp_pressure.ENABLED = not old
        try:
            base = S._Base(inputs, class_module=fp_mage)
            entries = {k: (label, kind) for k, label, kind in S.stat_entries(base.spec, True)}
            return {k: S.stat_row(base, k, *entries[k]) for k in ("skill_lvl_4th", "skill_lvl_all", "attack_speed", "mp_flat")}
        finally:
            S.PROBE_PIN_SLACK, mp_pressure.ENABLED = 0.25, True
    for ct, mode, mp in (("Chapter Boss", "Average", 12000), ("Weapon Dungeon", "Timeline", 0), ("Chapter Hunt", "Timeline", 12000)):
        inputs = make_inputs(fp_mage, ct, "late", False, level=122, skill_lvl_4th=153, skill_lvl_all=55, timeline_mode=mode, total_mp=mp)
        assert json.dumps(rows(inputs, False), sort_keys=True, default=str) == json.dumps(rows(inputs, True), sort_keys=True, default=str), (ct, mode, mp)


def main():
    fns = (test_the_rule_is_gone_and_slack_zero_is_the_old_rotation, test_pin_slack_lets_a_basic_attack_run_slightly_past_a_pin, test_the_loosened_candidate_is_only_for_a_move_up_of_a_rotation_stat,
           test_average_mode_and_a_closed_form_fight_read_the_old_numbers, test_the_production_rotation_of_the_owner_profile_is_the_constant_rules, test_the_attack_speed_mp_term_exists_only_where_the_pool_matters,
           test_the_carried_plan_rows_of_the_owner_are_what_they_were_for_the_characters_without_the_analytic_price)
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}")
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
