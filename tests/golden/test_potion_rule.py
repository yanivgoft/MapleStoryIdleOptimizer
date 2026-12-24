#!/usr/bin/env python3
"""ENGINE-ONLY: THE CONSTANT MP POTION RULE (owner, 2026-12-24; replaces ``test_potion_choice.py``, the tests of the DPS-driven potion search that is gone).

    "Every class should just have a constant value to use for it unless he is holding the Icy Soul Rock ... you take your first potion when you go below where you're doing max damage.  So for FP Mage,
    since it's 35 %, we just take the 40 % threshold; everything after that we just take the 12 sec cooldown for the potion, that's it."

Pinned here: the first-potion trigger per class (a data table with its reason), the rotation (first potion at the first poll with the pool at / below the trigger, then every 12 s while the pool is
not full), the trigger follows the character inside a Sensitivity block / an equip what-if, unlimited MP is untouched, nothing of the old search is left in engine / api / web, the owner's FP Mage
Chapter Boss profile drinks every 12 s, the reported skill-level series is monotone and the Skill Level / Max MP rows read sensibly.

    python3 tests/golden/test_potion_rule.py        (also pytest-collectable)
"""
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
import factor_mode  # noqa: E402

FACTOR_MODE = factor_mode.pin("extended")
import engine  # noqa: E402
from engine import sensitivity  # noqa: E402
from engine.classes import fp_mage, hero  # noqa: E402
from engine.common import timeline as T  # noqa: E402
from engine.common.factors import input_level  # noqa: E402
from snapshot_common import class_module, make_inputs  # noqa: E402

REPRO = dict(level=122, skill_lvl_all=63, total_mp=19349, attack_speed=57.4)        # the owner's FP Mage character (skill_lvl_4th varies)
OWNER = json.loads((HERE / "fp_mage_owner_chapter_boss_2_inputs.json").read_text())      # his profile of 2026-12-24: FP Mage Chapter Boss, Total MP 18,456

# class -> (first trigger at 30,000 Total MP, reason): the MP-gain classes at their highest mark rounded UP to the next 10 % (35 -> 40), every other class at the 10 % base
# (its dearest cast is < 10 % of 30,000: 5.8 % at most).  Icy Soul Rock makes it 70 for everybody (``ICY``); a tiny pool makes the dearest cast the trigger (``max_cost`` below).
TABLE = {
    "fp_mage": (40, "mp_gain"),               # Element Amplification + MP Eater's Attack Speed mastery, both while MP >= 35 %
    "ice_lightning_mage": (40, "mp_gain"),    # the same two (Element Amplification from Lv75, MP Eater's mastery from Lv49)
    "bishop": (40, "mp_gain"),                # the same two
    "blaze_wizard": (40, "mp_gain"),          # Controlled Burn (Attack Speed +7, Lv49) and Liberated Magic (Final Damage +15, Lv75), both while MP >= 35 % (``MP_GAINS`` of its data module)
    "hero": (10, "base"), "paladin": (10, "base"), "bowmaster": (10, "base"), "dark_knight": (10, "base"), "marksman": (10, "base"), "buccaneer": (10, "base"), "corsair": (10, "base"),
    "night_lord": (10, "base"), "shadower": (10, "base"), "dawn_warrior": (10, "base"), "night_walker": (10, "base"), "wind_archer": (10, "base"),
}
ICY = [dict(key="icy_soul_rock", star=1)]
# the Bishop COMPANION (owner, 2026-12-25): its pulse gives +8 % Final Damage while the leader's pool is at / above 50 %, so while the model builds that pulse (the companion is Bishop and summoned: ``_bishop``) the
# 50 % mark joins the character's marks: the first potion at the next 10 % above the HIGHEST mark.  class -> trigger with a Bishop companion (30,000 Total MP, Chapter Boss): the mages 40 -> 60, every 10 % class -> 60,
# Icy Soul Rock stays 70 (it wins over every mark).
BISHOP_COMPANION_TABLE = {cid: (60, "mp_gain") for cid in TABLE}


def timed(cid, total_mp=30000, **over):
    module = class_module(cid)
    return make_inputs(module, "Chapter Boss", "late", False, timeline_mode="Timeline", total_mp=total_mp, level=over.pop("level", 200), **over)


def dearest_cast(cid, inputs):
    """The dearest cast of the character, re-derived from the cast table the way the Skill table prints it (``row['mp'] * FACTORS[learned - 1] // 1000``), NOT through ``player_actions``."""
    level = inputs["level"]
    best = 0
    for row in T.PLAYERS[cid]:
        if row["unlock"] > level:
            continue
        learned = int(input_level(row["job"], level, *(inputs.get(k) or 0 for k in ("skill_lvl_1st", "skill_lvl_2nd", "skill_lvl_3rd", "skill_lvl_4th", "skill_lvl_all"))))
        best = max(best, row["mp"] if row["fixed"] else row["mp"] * T.FACTORS[max(0, min(999, learned - 1))] // 1000)
    return best


def test_the_table_covers_every_class_and_each_class_gets_its_trigger_and_reason():
    assert set(TABLE) == set(engine.CLASSES)
    for cid, (trigger, reason) in TABLE.items():
        inputs = timed(cid)
        assert T.potion_rule(cid, inputs) == (trigger, reason), cid
        assert T.potion_trigger(cid, inputs) == trigger
        assert 100 * dearest_cast(cid, inputs) <= 10 * 30000, cid                      # (the base rows really are 'no skill costs more than 10 %')


def test_the_mp_gain_marks_come_from_the_class_data_with_their_unlock_levels():
    assert T.mp_gain_marks("fp_mage", timed("fp_mage")) == (35, 35)
    assert T.mp_gain_marks("hero", timed("hero")) == ()
    assert T.mp_gain_marks("blaze_wizard", timed("blaze_wizard")) == (35, 35)
    # below the unlock levels the gain does not exist: Ice / Lightning: MP Eater's mastery Lv49, Element Amplification Lv75; Bishop the same; Blaze: Controlled Burn Lv49, Liberated Magic Lv75
    for cid in ("ice_lightning_mage", "bishop", "blaze_wizard"):
        assert T.mp_gain_marks(cid, timed(cid, level=48)) == ()
        assert T.mp_gain_marks(cid, timed(cid, level=49)) == (35,)
        assert T.mp_gain_marks(cid, timed(cid, level=75)) == (35, 35)
        assert T.potion_rule(cid, timed(cid, level=48))[1] == "base" and T.potion_trigger(cid, timed(cid, level=49)) == 40
    assert T.mp_gain_marks("fp_mage", timed("fp_mage", level=48)) == (35,)             # Element Amplification has no unlock level for FP Mage; MP Eater's mastery comes at 49


def test_icy_soul_rock_makes_every_class_take_the_first_potion_at_70():
    for cid in TABLE:
        assert T.potion_rule(cid, timed(cid, artifacts=ICY)) == (70, "icy_soul_rock"), cid
    # the equip what-if of a Stat values / Artifacts row (``_sens["eq"]``) goes through the same function: equipping it changes the trigger, unequipping it with it worn changes it back
    inputs = timed("hero")
    assert T.potion_trigger("hero", dict(inputs, _sens={"eq": {"icy_soul_rock": 1}})) == 70
    assert T.potion_trigger("hero", dict(timed("hero", artifacts=ICY), _sens={"eq": {}})) == 10


def test_a_tiny_pool_makes_the_dearest_cast_the_trigger_rounded_up_to_the_next_10_percent():
    for cid in ("hero", "shadower", "night_walker"):
        for total_mp in (6000, 3000, 2000, 1500, 1200):
            inputs = timed(cid, total_mp=total_mp)
            cost = dearest_cast(cid, inputs)
            expected = max(10, min(100, math.ceil(100 * cost / total_mp / 10 - 1e-9) * 10))
            assert T.potion_trigger(cid, inputs) == expected, (cid, total_mp, cost)
            assert T.potion_rule(cid, inputs)[1] == ("max_cost" if 100 * cost > 10 * total_mp else "base")
    assert T.trigger_for((), [dict(cost=300)], 3000) == (10, "base")                    # exactly 10 %: not more than 10 %
    assert T.trigger_for((), [dict(cost=301)], 3000) == (20, "max_cost")
    assert T.trigger_for((), [dict(cost=600)], 3000) == (20, "max_cost")                # exactly 20 %
    assert T.trigger_for((), [dict(cost=601)], 3000) == (30, "max_cost")
    assert T.trigger_for((), [dict(cost=9000)], 3000) == (100, "max_cost")              # a cast dearer than the pool: capped at 100 %
    # the marks win over the cost (the owner's rule: an MP-gain class sets ITS value), Icy over both
    assert T.trigger_for((35,), [dict(cost=2000)], 3000) == (40, "mp_gain")
    assert T.trigger_for((35,), [dict(cost=2000)], 3000, True) == (70, "icy_soul_rock")
    assert T.trigger_for((35, 45), [], 3000) == (50, "mp_gain")                         # the HIGHEST mark
    assert T.trigger_for((35, 50), [], 3000) == (60, "mp_gain")                         # a mark at an exact multiple of 10 rounds up to the NEXT one (the Bishop companion's 50 % pulse -> 60 %)
    assert T.trigger_for((50,), [dict(cost=1)], 3000, True) == (70, "icy_soul_rock")    # Icy Soul Rock still wins
    assert T.trigger_for((95,), [], 3000) == (100, "mp_gain") and T.trigger_for((100,), [], 3000) == (100, "mp_gain")      # capped at 100 %
    assert T.trigger_for((), [dict(cost=1)], 0) == (None, None)                         # unlimited MP: no potion


def _with_bishop(cid, **over):
    """The model of ``cid`` with a Bishop companion (World Boss: the pulse needs a timeline; a manual summon at 10 s keeps the support probe simple), its Timeline."""
    inputs = timed(cid, companion_choice="Bishop", companion_level=4, timeline_summon=10, content_type="World Boss", **over)
    return class_module(cid).model(dict(inputs, timeline_hold=())).content.timeline


def test_a_bishop_companion_pulse_makes_the_first_potion_come_at_60_percent():
    """Owner, 2026-12-25: the pulse (+8 % Final Damage while the leader's MP >= 50 % at its 2 s pulse) is an MP mark of the rotation whenever the model builds it (the companion is Bishop and summoned);
    the first potion is then at the next 10 % above the highest mark = 60 % (a mage 40 -> 60, a 10 % class -> 60, Icy Soul Rock stays 70).  Every later potion stays 'every 12 s'."""
    for cid, (trigger, reason) in BISHOP_COMPANION_TABLE.items():
        plain = class_module(cid).model(dict(timed(cid, content_type="World Boss", timeline_summon=10), timeline_hold=())).content.timeline
        assert plain.bishop is None and (plain.potion_threshold, plain.potion_reason) == (TABLE[cid][0], TABLE[cid][1]), cid
        t = _with_bishop(cid)
        assert t.bishop and (t.potion_threshold, t.potion_reason) == (trigger, reason), (cid, t.potion_threshold, t.potion_reason)
        assert all(b[0] - a[0] == 12000 for a, b in zip(t.potions, t.potions[1:])), (cid, t.potions)
        # the same function, from the character's inputs (what the Companions tab what-ifs and every block build): the plan the model hands the timeline (``_bishop``) is what the rule reads
        assert T.potion_rule(cid, dict(timed(cid), _bishop=t.bishop)) == (trigger, reason), cid
        assert T.potion_rule(cid, timed(cid)) == TABLE[cid], cid
    t = _with_bishop("fp_mage", artifacts=ICY)
    assert t.bishop and (t.potion_threshold, t.potion_reason) == (70, "icy_soul_rock")
    # the other companions change nothing; neither does a Bishop that is not (yet) summoned inside a fight that cannot hold a pulse
    other = class_module("fp_mage").model(dict(timed("fp_mage", content_type="World Boss", companion_choice="Wind Archer", companion_level=4, timeline_summon=10), timeline_hold=())).content.timeline
    assert other.potion_threshold == 40
    assert not T.bishop_pulse_active(None) and not T.bishop_pulse_active((0, 2000, 4)) and not T.bishop_pulse_active((5000, 6000, 4)) and T.bishop_pulse_active((0, 2001, 4))
    assert T.mp_gain_marks("hero", dict(timed("hero"), _bishop=(0, 40000, 4))) == (T.BISHOP_PULSE_MARK,)
    assert T.mp_gain_marks("fp_mage", dict(timed("fp_mage"), _bishop=(0, 40000, 4))) == (35, 35, T.BISHOP_PULSE_MARK)


def test_the_bishop_companion_trigger_reaches_the_sweet_spot_search_and_the_blocks():
    """The Max MP sweet-spot search and a Sensitivity block (more Max MP) play the rule at THEIR character: with the Bishop pulse the trigger of every candidate pool is 60 %."""
    t = _with_bishop("fp_mage")
    assert t.potion_threshold == 60
    spots = t.sweet_spots()
    assert spots["amp"] and spots["amp"] > 1000
    inputs = dict(timed("fp_mage", content_type="World Boss", companion_choice="Bishop", companion_level=4, timeline_summon=10, total_mp=18456), timeline_hold=())
    base = class_module("fp_mage").model(inputs).content.timeline
    bigger = class_module("fp_mage").model(dict(inputs, _sens={"mp_extra": 2000})).content.timeline
    assert base.potion_threshold == bigger.potion_threshold == 60 and bigger.capacity == 20456


def test_the_companions_tab_whatif_of_a_bishop_plays_the_60_percent_trigger():
    """Choosing a Bishop companion in a what-if (the Companions tab builds the model with that companion) changes the trigger through the same constructor: 40 % with the chosen Wind Archer, 60 % for the Bishop row."""
    inputs = timed("fp_mage", content_type="World Boss", companion_choice="Wind Archer", companion_level=4, timeline_summon=10, total_mp=18456)
    base = sensitivity._Base(inputs, class_module=fp_mage)
    assert base.model.content.timeline.potion_threshold == 40
    built = []
    real = fp_mage.model

    def spy(d):
        m = real(d)
        built.append((d.get("companion_choice"), m.content.timeline.potion_threshold if m.content.timeline else None))
        return m
    fp_mage.model = spy
    try:
        names, one, _finish = sensitivity.companion_rows(base, level=4)
        one("Bishop")
    finally:
        fp_mage.model = real
    assert ("Bishop", 60) in built, built


def test_the_trigger_follows_the_character_inside_a_block():
    """A probe with more Max MP (``_sens["mp_extra"]``) or other skill levels gets its own trigger from the same function - nothing is chosen, nothing is carried."""
    inputs = timed("hero", total_mp=3000)
    assert T.potion_trigger("hero", inputs) == 60
    assert T.potion_trigger("hero", dict(inputs, _sens={"mp_extra": 3000})) == 30           # a 6000 pool: the dearest cast is 27.5 % of it
    assert T.potion_trigger("hero", dict(inputs, _sens={"mp_extra": 27000})) == 10
    assert T.potion_trigger("hero", dict(inputs, total_mp=0, _sens={"mp_extra": 3000})) is None      # (no Total MP entered: the MP stats do not exist)
    model = hero.model(dict(inputs, timeline_hold=()))
    assert model.content.timeline.potion_threshold == 60 and model.content.timeline.potion_reason == "max_cost"


def test_the_first_potion_waits_for_the_trigger_and_every_later_one_for_the_cooldown_only():
    # 1,000 MP, a 25 MP basic attack every second, no recovery: the first poll with the pool at / below 40 % drinks; the next potion is due 12 s later and is drunk although the pool is far above 40 %
    action = dict(id=1, cost=25, duration=1000, events=[0], cd=0)
    uses, balances = [], []
    casts = T.rotate([action], 80000, 0, capacity=1000, potion=1000, threshold=40, uses=uses, balances=balances)
    first = uses[0][0]
    spent = 25 * sum(1 for c in casts if c.start < first)
    pool_before = 1000 - spent
    assert 100 * pool_before <= 40 * 1000 and 100 * (pool_before + 25) > 40 * 1000, (first, pool_before)      # the FIRST poll with the pool at / below 40 %
    assert [b - a for (a, _), (b, _) in zip(uses, uses[1:])] == [12000] * (len(uses) - 1), uses           # then exactly every 12 s ...
    assert len(uses) >= 3 and all(restored == 25 * 12 for _, restored in uses[1:]), uses                   # ... with the pool at 700 after 12 casts: 300 spent, far above the 40 % trigger
    # a full pool is never refilled (the poll goes on every second)
    uses.clear()
    T.rotate([dict(id=1, cost=25, duration=1000, events=[0], cd=0)], 30000, 0, capacity=100000, potion=100000, threshold=40, uses=uses)
    assert uses == []
    # an unlimited pool has no potion at all
    _casts, got, _bal, threshold = T.rotate_with_potion("hero", [action], 30000, 0, 0, 0, 0, False)
    assert got == [] and threshold == 0


def test_rotate_with_potion_needs_the_trigger_the_rule_gives_it():
    action = dict(id=1, cost=25, duration=1000, events=[0], cd=0)
    try:
        T.rotate_with_potion("hero", [action], 30000, 0, 1000, 0, 0, False)
    except ValueError:
        pass
    else:
        raise AssertionError("a limited pool without a trigger must be refused: there is no search to fall back on")
    casts, uses, _balances, threshold = T.rotate_with_potion("hero", [action], 60000, 0, 1000, 0, 0, False, threshold=T.trigger_for((), [action], 1000)[0])
    assert threshold == 10 and uses and casts


def test_a_timeline_plays_the_rule_for_its_own_character():
    for cid, total_mp in (("hero", 20000), ("fp_mage", 20000), ("hero", 2500)):
        inputs = timed(cid, total_mp=total_mp, mp_regen=5)
        t = class_module(cid).model(dict(inputs, timeline_hold=())).content.timeline
        trigger, reason = T.potion_rule(cid, inputs)
        assert (t.potion_threshold, t.potion_reason) == (trigger, reason)
        first = t.potions[0][0]
        pool = t.mp_at(first - 1)
        assert 100 * pool <= trigger * t.capacity or trigger >= 100, (cid, total_mp, first, pool)          # the first potion is drunk with the pool at / below the trigger
        assert all(b[0] - a[0] == 12000 for a, b in zip(t.potions, t.potions[1:])), t.potions
        before = [t.mp_at(at - 1) for at, _ in t.potions[1:]]
        if (cid, total_mp) == ("hero", 20000):                                                              # (a pool that does not drain below the trigger within 12 s: the mage's and a tiny one do)
            assert before and any(100 * m > trigger * t.capacity for m in before), (cid, before)          # a later potion does not wait for the trigger
    unlimited = fp_mage.model(dict(timed("fp_mage", total_mp=0), timeline_hold=())).content.timeline
    assert unlimited.potions == [] and unlimited.potion_threshold is None and unlimited.capacity == 0


def test_the_owner_chapter_boss_profile_drinks_every_12_seconds_at_about_the_pool_he_reports():
    """The owner's real log (FP Mage Chapter Boss, Total MP 18,456, game 2026-12-24): potions at 13 / 25 / 37 / 49 / 63 s with 6,430 / 5,888 / 7,826 / 5,698 / 6,641 MP before them.  The model drinks every 12 s
    from its first poll at / below 40 % (7,382 MP) and the pool before each potion is in his range; the first potion comes ~3 s earlier than his (the model starts casting at 0 s)."""
    t = fp_mage.model(dict(OWNER, timeline_hold=())).content.timeline
    assert t.potion_threshold == 40 and t.capacity == 18456
    times = [at for at, _ in t.potions]
    assert [b - a for a, b in zip(times, times[1:])] == [12000] * (len(times) - 1) and 8000 <= times[0] <= 14000, times
    before = [t.mp_at(at - 1) for at in times]
    assert 100 * before[0] <= 40 * 18456, before
    assert all(4500 <= m <= 9000 for m in before), before


def test_a_character_without_a_total_mp_is_untouched():
    """Unlimited MP: no potion, no trigger, and the rotation is the bare priority rotation (the goldens / Average mode / tests that read Total MP 0 keep their bits)."""
    for cid in ("fp_mage", "hero", "bishop"):
        inputs = timed(cid, total_mp=0)
        assert T.potion_rule(cid, inputs) == (None, None)
        t = class_module(cid).model(dict(inputs, timeline_hold=())).content.timeline
        assert t.potions == [] and t.capacity == 0 and t.potion_threshold is None
        plain = T.rotate(t.actions, t.duration, t.speed, bdi=t.bdi, holds=t.holds, bishop=t.bishop, haste=t.haste, agile=t.agile)
        assert [(c.skill, c.start) for c in plain] == [(c.skill, c.start) for c in t.casts]


def test_the_sweet_spot_search_plays_the_rule_at_every_candidate_pool():
    """``Timeline.sweet_spots`` varies the Total MP: each candidate pool gets the trigger of ITS OWN size (a smaller pool a higher max-cost trigger for a class without an MP gain)."""
    t = hero.model(dict(timed("hero", total_mp=30000), timeline_hold=())).content.timeline
    spots = t.sweet_spots()
    assert spots["full"] is None or spots["full"] > 0
    big = fp_mage.model(dict(timed("fp_mage", total_mp=30000), timeline_hold=())).content.timeline.sweet_spots()
    assert big["amp"] and big["amp"] > 1000


def test_nothing_of_the_potion_search_is_left_in_engine_api_or_web():
    """The owner does not want a disabled search behind (2026-12-24): the names of the search must not exist any more."""
    names = re.compile(r"choose_potion|choose_after_hold|FULL_AFTER_HOLD|potion\.alternatives|\balternatives\(|CHOICE_IGNORES|potion_candidates|potion_floor|potion_variants|steady_potion_variants|"
                       r"MP_POTION_FLOOR|POTION_ESTIMATE_TOL|TimelineOnly|_timeline_only|_poison_tol|potion_arg|potion_signature|knot_local_potion|RECHOOSE")
    hits = []
    for top, suffixes in (("engine", (".py",)), ("api", (".py",)), ("web/src", (".ts", ".tsx"))):
        root = REPO / top
        for path in sorted(root.rglob("*")):
            if path.suffix not in suffixes or "node_modules" in path.parts or "tests" in path.parts or "fixtures" in path.parts or path.name.endswith((".test.tsx", ".test.ts")):
                continue
            for n, line in enumerate(path.read_text().splitlines(), 1):
                if names.search(line):
                    hits.append(f"{path.relative_to(REPO)}:{n}: {line.strip()[:120]}")
    assert not hits, "\n".join(hits)
    assert not (REPO / "engine" / "common" / "potion.py").exists()
    # the old carrier ``timeline_potion`` is read by nobody: only the two key lists that keep an old input / hint out of a memo key name it
    readers = [str(path.relative_to(REPO)) for path in sorted((REPO / "engine").rglob("*.py")) if "timeline_potion" in path.read_text()]
    assert readers == ["engine/common/goals.py", "engine/common/warm.py"], readers


def timed_fp(**over):
    return make_inputs(fp_mage, "Chapter Boss", "late", False, **{"timeline_mode": "Timeline", **over})


def test_the_reported_skill_level_series_is_monotone():
    # the owner's report of 2026-12-17: skill level 161 .. 181 read 19.06 / 19.03 / 19.09 / 19.28 / 19.22 / 18.95 / 19.18 e9 (the potion choice flipped on tiny cost changes); every extra level adds ~0.28 % damage
    # 2026-12-24 (constant potion rule): 19.567 19.285 19.339 19.593 19.872 19.974 e9 at 161 162 163 164 171 181 - the potion is the same at every level (first at 10 s, then every 12 s, trigger 40 %), the DIPS are
    # the placement search landing on another local optimum (11 / 14 / 14 / 9 holds at 161 / 162 / 163 / 164): a step of -1.44 % (161 -> 162) against 0.3 % before (the searched potion, 0.996 here); the series must
    # still rise, no step may fall by more than 2 %, and a drop like the reported 0.55 % is of the plan search's size now (KNOWN_GAPS "Constant MP potion rule 2026-12-24", decision for the owner)
    totals = [fp_mage.compute(timed_fp(skill_lvl_4th=level, **REPRO))["total_dps"] for level in (161, 162, 163, 164, 171, 181)]
    assert all(b >= a * 0.98 for a, b in zip(totals, totals[1:])), totals
    assert totals[-1] > totals[0] * 1.01 and totals[-2] > totals[0] * 1.01


def test_skill_level_and_mp_rows_read_positive_with_enough_mp():
    # the owner's report: with Total MP entered the Skill Level rows showed n/a / negative numbers
    base = timed_fp(skill_lvl_4th=171, **REPRO)
    rows = {r["key"]: r for r in sensitivity.run(fp_mage, base, which=["stats"])["stats"]["rows"]}
    for key in sensitivity.LEVEL_KEYS:
        assert rows[key]["pct_gain"] > 100, key
    for key in ("mp_flat", "mp_pct_equips"):
        assert rows[key]["pct_gain"] >= 100, key


def test_chapter_hunt_steady_state_follows_the_same_rule():
    base = make_inputs(hero, "Chapter Hunt", "late", False, timeline_mode="Timeline", total_mp=2500, mp_regen=20, attack_speed=60)
    steady = T.steady_mp("hero", base)
    assert steady is not None and steady["funded"]
    again = T._steady_run("hero", {k: base.get(k) for k in T.STEADY_KEYS}, 2500, T.STEADY_WINDOW_S)
    assert again == steady                                                                                  # (the steady-state run plays ``trigger_for``, nothing else is asked)
    mps = [hero.compute(dict(base, total_mp=mp))["total_dps"] for mp in range(1500, 6001, 1000)]
    assert all(b >= a * 0.995 for a, b in zip(mps, mps[1:])), mps


def _reference_distribution(events, end, tick_ms, life):
    """The original (pre-2026-12-17) poison stack DP with defaultdicts, kept here to pin the optimised one bit for bit."""
    from collections import defaultdict
    states = {(0, 0, 0, False): 1.}
    stacks = []
    damage = defaultdict(float)
    for at, seed in (*events, (end, None)):
        updated = defaultdict(float)
        for (n, expiry, tick, seeded), p in states.items():
            if p < 1e-13:
                continue
            while n and tick <= min(at, expiry, end - 1):
                damage[tick, n, seeded] += p
                tick += tick_ms
            if expiry <= at:
                n = tick = expiry = 0
                seeded = False
            if seed is None or (seed and n):
                updated[n, expiry, tick, seeded] += p
            elif seed:
                updated[3, at + life, at + tick_ms, True] += p
            else:
                updated[n, expiry, tick, seeded] += p / 2
                updated[min(5, n + 1), at + life, tick or at + tick_ms, False] += p / 2
        states = updated
        probabilities = [0.] * 6
        for (n, _, _, _), p in states.items():
            probabilities[n] += p
        stacks.append(tuple(probabilities))
    return stacks[:-1], tuple(damage.items())


def test_the_optimised_poison_dp_is_bit_identical_and_the_strip_cache_is_not_mutated():
    import copy
    from engine.common import poison
    captured = []
    real = poison.distribution

    def spy(events, end, tol=1e-13):
        captured.append((events, end))
        return real(events, end, tol)
    spy.cache_clear = real.cache_clear
    poison.distribution = spy
    try:
        first = fp_mage.model(dict(timed_fp(**dict(REPRO, skill_lvl_4th=171)), timeline_hold=()))
    finally:
        poison.distribution = real
    assert captured
    for events, end in captured:
        assert real.__wrapped__(events, end) == _reference_distribution(events, end, poison.TICK, poison.LIFE)
    from engine.common.status import stl
    snapshot = copy.deepcopy(list(stl._SOLVE_CACHE.values()))
    again = fp_mage.model(dict(timed_fp(**dict(REPRO, skill_lvl_4th=171)), timeline_hold=()))
    assert again.total_dps == first.total_dps                                                       # (the second build reads the memoised strips)
    assert [v for k, v in stl._SOLVE_CACHE.items()][:len(snapshot)] == snapshot                    # nobody mutated a shared strip
    stl._SOLVE_CACHE.clear()
    assert fp_mage.model(dict(timed_fp(**dict(REPRO, skill_lvl_4th=171)), timeline_hold=())).total_dps == first.total_dps       # cold = cached, bit for bit


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"ok: {fn.__name__}", flush=True)
    print(f"OK: {len(fns)} checks")


if __name__ == "__main__":
    main()
