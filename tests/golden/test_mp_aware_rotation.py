#!/usr/bin/env python3
"""ENGINE-ONLY: the MP cost of a stat is priced on the real costs, the plan search is unchanged (owner, 2026-12-24).

    python3 tests/golden/test_mp_aware_rotation.py        (also pytest-collectable; about a minute: the owner profile is built at two Total MP in worker processes)

Owner, 2026-12-24: 'a good plan will make sure only BASIC attacks lose the buff (Element Amplification), so the cost of less MP margin is more basic attacks that do not get the boost ... I would guess the same
issue goes into attack speed gains as well'.  KNOWN_GAPS "MP-aware rotation" has the measurements.  What this pins:

* the MP-aware DEFERRAL rule of ``timeline.rotate`` (a cooldown attack skill that would land below the Element Amplification line is held for a potion that is due soon, basic attacks fill the gap) works as designed
  on data - and is OFF in production: it never raised the placement objective on the matrix, so the production rotation of the owner profile is the one the potion rule gives, pinned by digest;
* ``pin_slack``: a basic attack may run a share of its length past a pinned cast instead of idling for it (the carried plan of a probe idled for ~0.6 s at a pin, three quarters of what a skill level
  'lost' to its MP cost); 0 = the old rotation exactly;
* the Stat values rows of the owner's Chapter Boss at 18,456 Total MP: 4th job / All Skills / Max MP / Buff Duration probes are also played with the pins loosened (never below the strict probe), Attack Speed
  carries the pool a faster caster drains (``mp_pressure``); unlimited MP is bit-identical to the old stack.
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
ROTATION_BOSS_DPS = 2.7401862614128384e17
AMP = (35, 10, 27.33)
BASIC = dict(id=1, cd=0, duration=600, events=[0], attack=True, basic=True, cost=40)
SKILL = dict(id=2, cd=20000, duration=800, events=[100], attack=True, basic=False, cost=100)


def rotate(rows, enabled, **kw):
    """``timeline.rotate`` with the deferral rule switched on / off, a 1,000-MP pool with a potion (restores to full, first poll at 1 s)."""
    old = T.MP_DEFER
    T.MP_DEFER = enabled
    try:
        args = dict(capacity=1000, potion=1000, threshold=100, amp=AMP)
        args.update(kw)
        return T.rotate(rows, 5000, 0, **args)
    finally:
        T.MP_DEFER = old


def start_of(casts, skill):
    return next(c.start for c in casts if c.skill == skill)


def test_the_deferral_holds_a_skill_below_the_line_for_the_potion():
    """420 / 1000 MP: the skill (110 MP at / above the line) would land at 310 = below 35 %, the potion is polled at 1 s: basic attacks fill the gap, the skill follows the potion at a full pool."""
    off = rotate([SKILL, BASIC], False, initial=420)
    assert start_of(off, 2) == 0 and not off[0].basic                                     # greedy: the skill at once, its hit below the line
    on = rotate([SKILL, BASIC], True, initial=420)
    assert on[0].basic and on[1].basic and start_of(on, 2) >= 1000                        # two basic attacks (0 - 1200 ms), the potion drunk at 1,000, then the skill
    uses = []
    rotate([SKILL, BASIC], True, initial=420, uses=uses)
    assert uses and uses[0][0] == 1000
    skill = next(c for c in on if c.skill == 2)
    assert skill.amped and skill.cost == 110                                               # cast at a full pool: Element Amplification's cost AND its Final Damage
    assert len(on) == len(off)                                                             # the gap is filled, nothing idles


def test_a_planned_cast_is_the_plans_own_decision():
    """A cast with a hold floor was placed by the search (judged by the full model, Element Amplification included): the rule leaves it alone."""
    planned = rotate([SKILL, BASIC], True, initial=420, holds={2: (1,)})
    assert start_of(planned, 2) < 1000
    free = rotate([SKILL, BASIC], True, initial=420, holds={2: (0,)})                      # (a zero floor is no floor)
    assert start_of(free, 2) >= 1000


def test_the_deferral_has_a_horizon_and_needs_a_pool_that_pays_the_filler():
    # waiting w costs w / cooldown of a cast, the line is worth fd / (100 + fd) = 21.5 % of it: a 2 s cooldown accepts 0.43 s, the potion is 1 s away
    short = dict(SKILL, cd=2000)
    assert T.mp_defer_horizon(short, AMP) < 1000 < T.mp_defer_horizon(SKILL, AMP)
    assert start_of(rotate([short, BASIC], True, initial=420), 2) == 0
    # the pool must pay the basic attacks that fill the wait: here it cannot (2 x 60 > 100), the cheaper skill is cast
    poor = dict(BASIC, cost=60)
    assert start_of(rotate([dict(SKILL, cost=50), poor], True, initial=100), 2) == 0
    # buffs, basic attacks and classes without Element Amplification never wait
    buff = dict(SKILL, attack=False)
    assert T.mp_defer_horizon(buff, AMP) == 0 and T.mp_defer_horizon(BASIC, AMP) == 0 and T.mp_defer_horizon(SKILL, (35, 10)) == 0
    assert start_of(rotate([buff, BASIC], True, initial=420), 2) == 0
    assert rotate([SKILL, BASIC], True, initial=420, amp=None)[0].skill == 2


def test_the_rule_is_off_in_production_and_off_means_the_old_rotation():
    assert T.MP_DEFER is False and T.PIN_SLACK == 0.0
    a = T.rotate([SKILL, BASIC], 20000, 0, capacity=1000, potion=1000, threshold=100, amp=AMP, initial=420)
    b = T.rotate([SKILL, BASIC], 20000, 0, capacity=1000, potion=1000, threshold=100, amp=AMP, initial=420, pin_slack=0.0)
    assert a == b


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
    """A worker process: the owner's Chapter Boss at Total MP ``mp``; ``old`` = the release's pricing (no loosened probe, no MP term in the Attack Speed stack)."""
    mp, old = args
    S.PROBE_PIN_SLACK = 0.0 if old else S.PROBE_PIN_SLACK
    mp_pressure.ENABLED = not old
    base = S._Base(dict(_owner(), total_mp=mp), class_module=fp_mage)
    entries = {k: (label, kind) for k, label, kind in S.stat_entries(base.spec, True)}
    keys = ("skill_lvl_4th", "skill_lvl_all", "attack_speed", "buff_duration_increase_pct", "mp_flat", "mp_pct_equips")
    return {k: S.stat_row(base, k, *entries[k]) for k in keys}


def test_the_owner_rows_price_the_mp_cost_on_the_real_costs():
    jobs = [(18456, False), (18456, True), (99999999, False), (99999999, True)]
    with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
        new, old, big_new, big_old = list(pool.map(_rows, jobs))
    units = lambda rows, k: rows[k]["units_per_1pct"]
    # unlimited MP: nothing reads the pool, every row is bit-identical to the old pricing
    for key in new:
        assert json.dumps(big_new[key], sort_keys=True, default=str) == json.dumps(big_old[key], sort_keys=True, default=str), key
    # the owner's pool (the Element Amplification sweet spot of the constant rule is 18,928: 2.5 % above his pool): the release priced 8.27 / 3.34 units per 1 % with the searched potion; with the constant rule the
    # strict probe reads 9.47 / 3.56 and the loosened one 7.20 / 3.18 (the same character without an MP limit: 3.86 / 2.29)
    assert 9.2 < units(old, "skill_lvl_4th") < 9.7 and 3.4 < units(old, "skill_lvl_all") < 3.7, (units(old, "skill_lvl_4th"), units(old, "skill_lvl_all"))
    assert 7.0 < units(new, "skill_lvl_4th") < 7.4 and 3.0 < units(new, "skill_lvl_all") < 3.35, (units(new, "skill_lvl_4th"), units(new, "skill_lvl_all"))
    for key in ("skill_lvl_4th", "skill_lvl_all"):
        assert units(new, key) < units(old, key)                                           # a loosened probe is never below the strict one: never a smaller value ...
        assert units(new, key) > units(big_new, key) * 1.05                                # ... and the real MP cost is still there: a level is worth less than without an MP limit
    # Max MP / Buff Duration: the same two candidates, never below the strict probe (a row read as units per 1 %: smaller = worth more)
    for key in ("mp_flat", "mp_pct_equips", "buff_duration_increase_pct"):
        assert 0 < units(new, key) <= units(old, key) * (1 + 1e-12), (key, units(new, key), units(old, key))
    # Attack Speed: a faster caster drains the pool, so a point is worth less at the owner's MP than the stack alone says (and than at 99,999,999)
    assert units(new, "attack_speed") > units(old, "attack_speed") * 1.05 and units(old, "attack_speed") > 5.0
    assert abs(units(big_new, "attack_speed") / units(new, "attack_speed") - 1) > 0.05
    assert 6.8 < units(new, "attack_speed") < 7.3, units(new, "attack_speed")


def test_the_attack_speed_mp_term_exists_only_where_the_pool_matters():
    base = S._Base(_owner(), class_module=fp_mage)
    timeline = base.model.content.timeline
    info = mp_pressure.slopes(timeline, base.model.result()["skills"][0]["key"])
    assert info and 0 < info["f"] < 0.3
    for key, (phi, slope) in info["rows"].items():
        assert 0 <= phi <= 1 and slope >= 0 and mp_pressure.eps(info, key) <= 0, key
    assert any(slope > 0 for _, slope in info["rows"].values())
    assert mp_pressure.eps(None, "x") == 0.0 and mp_pressure.eps(info, "no such row") == 0.0
    # no Element Amplification (every other class), no Total MP, no cast timeline: None - the stack is what it was
    from engine.classes import hero
    inputs = make_inputs(hero, "Chapter Boss", "late", False, timeline_mode="Timeline", total_mp=12000)
    hero_base = S._Base(inputs, class_module=hero)
    assert mp_pressure.slopes(hero_base.model.content.timeline, hero_base.model.result()["skills"][0]["key"]) is None
    unlimited = S._Base(dict(_owner(), total_mp=0), class_module=fp_mage)
    assert mp_pressure.slopes(unlimited.model.content.timeline, "x") is None


def _cheap_base(total_mp=12000, **over):
    inputs = make_inputs(fp_mage, "Weapon Dungeon", "late", False, level=122, skill_lvl_4th=153, skill_lvl_all=55, timeline_mode="Timeline", total_mp=total_mp, **over)
    return S._Base(inputs, class_module=fp_mage)


def test_the_loosened_candidate_is_only_for_a_move_up_of_a_rotation_stat():
    """The typed state is the baseline (never loosened: a 'no change' run must read 1.0), a probe BELOW the baseline cannot replay the plan of one with more (the never-worse rule); a skill level / Max MP /
    Buff Duration probe above it is the better of the strict and the loosened one."""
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
    fns = (test_the_deferral_holds_a_skill_below_the_line_for_the_potion, test_a_planned_cast_is_the_plans_own_decision, test_the_deferral_has_a_horizon_and_needs_a_pool_that_pays_the_filler,
           test_the_rule_is_off_in_production_and_off_means_the_old_rotation, test_pin_slack_lets_a_basic_attack_run_slightly_past_a_pin, test_the_loosened_candidate_is_only_for_a_move_up_of_a_rotation_stat,
           test_average_mode_and_a_closed_form_fight_read_the_old_numbers, test_the_production_rotation_of_the_owner_profile_is_the_constant_rules, test_the_attack_speed_mp_term_exists_only_where_the_pool_matters,
           test_the_owner_rows_price_the_mp_cost_on_the_real_costs)
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}")
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
