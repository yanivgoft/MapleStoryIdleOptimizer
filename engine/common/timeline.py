"""Finite encounters. All internal times and cooldowns are integer milliseconds."""
import json
from ..data import companion_rules as ally, timeline_rules as player
from ..data.dashes import DASHES
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from .fight import eff_cooldown
from .factors import SkillLevels, input_level
from .damage import actions_per_second
from .skill_clock import SkillClock, STEP, boundary, active_delay
from ..data.timeline_rules import (INFINITY, MAGE_ATTACK, START_DELAY, SYNC_QUEUE, SOURCES, COOLDOWN_OVERRIDES, LONG_MEDITATION, INFINITY_FULL_VALUE, INFINITY_RAMP_RATIO,
                                    STATE_SCORED, HIT_EFFECTS, IMMUNE_ONLY, MASTERED_BUFFS, ATTACK_QUEUES, WEAKNESS_LEVELS, NO_FD_SNAPSHOT, ALLY_SLOT_OF, MAELSTROM)  # noqa: F401  (re-exported)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "web/src/lib"
PLAYERS = json.loads((DATA / "playerCasts.json").read_text())
ALLIES = json.loads((DATA / "companionCasts.json").read_text())


def ms(value):
    """Milliseconds from a float, rounding HALF UP like the web's ``Math.round`` (Python's ``round`` is banker's: 0.5 -> 0, 2.5 -> 2)."""
    return math.floor(value + 0.5)


POTION_COOLDOWN_MS = 12000        # an MP potion restores to full MP; it can be used again after 12 s (the rotation checks once per second)
# THE CONSTANT MP POTION RULE (owner, 2026-12-24: "you take your first potion when you go below where you're doing max damage ... everything after that we just take the 12 sec cooldown for the potion,
# that's it"; no search, no input): ``trigger_for`` below is the whole rule.
POTION_TRIGGER_ICY = 70           # Icy Soul Rock equipped: its crit damage stacks follow the pool, the first potion at 70 %
POTION_TRIGGER_BASE = 10          # a class with no MP-related gain: 10 %, or the dearest cast rounded UP to the next 10 % of Total MP when that is more (a skill is never unaffordable when the trigger fires)
POTION_STEP = 10                  # the trigger is a multiple of 10 %
FACTORS = json.loads((DATA / "mpFactors.json").read_text())
EFFECTS = {int(k): v for k, v in json.loads((DATA / "timedEffects.json").read_text()).items()}


@dataclass(frozen=True)
class Cast:
    skill: int
    start: int
    release: int
    events: tuple
    cost: int
    basic: bool
    amped: bool = False          # cost already includes Element Amplification
    variant: str | None = None   # selected damage row for a state-dependent replacement
    move_at: int | None = None


def hp_steps(trace, start, stop, interval):
    """Hold the last observed HP until the next check on this operation's clock."""
    changes = {start: 100}
    for at, pct in trace:
        tick = start + max(0, (at - start + interval - 1) // interval) * interval
        if tick < stop:
            changes[tick] = pct
    edges = sorted(changes) + [stop]
    return [(a, b, changes[a]) for a, b in zip(edges, edges[1:]) if a < b]


def bishop_haste(bishop):
    start, stop, _ = bishop[:3]
    trace = bishop[3] if len(bishop) > 3 else ()
    return [(a, b, 2 * (hp // 10)) for a, b, hp in hp_steps(trace, start + 100, stop, 200)]


def speed_at(base, windows, time):
    for start, end, bonus in windows:
        if start <= time < end:
            base = 100 * (actions_per_second(base, bonus) - 1)
    return max(0, min(150, base))




def synced_impact(skill, at, speed, boundaries=(), *, tick_clock=False):
    """Integrate queued operation progress across speed changes."""
    return queued_time(SYNC_QUEUE[skill], at, speed, boundaries, tick_clock=tick_clock)


def queued_time(remaining, at, speed, boundaries=(), *, tick_clock=False):
    """Finish a speed-scaled operation, including non-cast passive children."""
    if tick_clock:
        # Active skill dispatch precedes UpdateOperationQueue in the same tick.
        progress = 0.
        while remaining > progress:
            progress += STEP * (1 + speed(at) / 100)
            if progress < remaining:
                at += STEP
        return at
    from math import ceil
    for change in boundaries:
        if change <= at:
            continue
        scale = 1 + speed(at) / 100
        if remaining <= (change - at) * scale:
            break
        remaining -= (change - at) * scale
        at = change
    return at + ceil(remaining / (1 + speed(at) / 100) - 1e-9)


PIN_SLACK = 0.0               # share of a basic attack's length that a basic may run past a PINNED cast (``Pin`` / ``Strict`` floors) instead of idling for it: 0 = never (the plan search and every plan evaluation); the Sensitivity probes of a carried plan use ``sensitivity.PROBE_PIN_SLACK`` through the block-only input ``timeline_pin_slack``


def apply_cooldown_draw(ready, at, groups, reduction):
    """Average the two possible ready times, redirecting a ready skill's draw."""
    active = [g for g in groups if ready.get(g, 0) > at]
    for group in active:
        # Cap each possible outcome before weighting. Never bank unused time.
        ready[group] -= round(min(reduction, ready[group] - at) / len(active))


def rotate(actions, end, speed, start=0, capacity=0, recovery=0, interval=1000, bdi=0, initial=None,
           potion=0, threshold=80, uses=None, icy=False, balances=None, amp=None, eater=0.0, holds=None, agile=None, bishop=None, boosts=None, initial_speed=None, haste=(), pin_slack=None, *, tick_clock=False, resolve_child=None):
    """Priority rotation. tick_clock enables the offline animation audit for this replay. A zero capacity means unlimited. Recovery precedes a tied cast.
    ``amp`` = (MP %, cost increase %, Final Damage %): while the current MP is at / above that share every skill costs more (the mages' Element Amplification) and, with the Final Damage given, an attack
    only gets it if the pool is still at / above the share when its first hit lands (after its cost);
    ``threshold`` (MP %) = the FIRST potion trigger (``trigger_for``): the pool is refilled at the first once-per-second poll with the pool at / below it, and from then on at every poll the 12 s cooldown allows
    while the pool is not full;
    ``eater`` = the share of maximum MP an attacking cast recovers on average (the mages' MP Eater: chance x amount);
    ``agile`` = (MP %, Attack Speed %): while the current MP is at / above that share the cast speed gets the bonus (MP Eater's mastery; always with unlimited MP)."""
    time = start
    animation = SkillClock() if tick_clock else None

    def basic_length(action, pace):
        if animation:
            finish, _ = animation.animate(action.get("animation_id", action["id"]), time, action["duration"], (),
                                          lambda t: speed_at(pace, windows.values(), t), preview=True)
            return finish - time
        return max(1, int(action["duration"] / (1 + speed_at(pace, windows.values(), time) / 100) + .5))

    mp = capacity if initial is None else min(initial, capacity)
    if balances is not None:
        balances.append((start, mp))
    ice_tick = 2000 if capacity and icy else end + 1
    drunk = False              # the FIRST potion waits for the pool to fall to ``threshold`` %; every later one is drunk as soon as its 12 s cooldown is over and the pool is not full
    interval = max(1, interval)
    tick = interval if capacity and recovery else end + 1
    check = 1000 if capacity and potion else end + 1
    ready, windows, casts = {}, {}, []
    states = {}
    from ..rotations import state_for
    gate = state_for(actions)
    holds, made = holds or {}, {}              # holds: {cooldown group: (earliest start of its 1st cast, 2nd cast, ...)} (value-window placement, engine/common/placement.py)
    # Priority and hold groups are fixed throughout a replay. Only their
    # ready times and number of completed casts vary at each decision.
    priority = tuple((row, group, holds.get(group), row.get("requires_state"))
                     for row in actions for group in (row.get("group", row["id"]),))
    for index, span in enumerate(haste):
        windows[("support", index)] = span
    if initial_speed:
        windows["ally"] = initial_speed
    pin_slack = PIN_SLACK if pin_slack is None else pin_slack
    pulse = bishop[0] + 2000 if bishop else end + 1
    if bishop and pulse >= bishop[1]:
        pulse = end + 1
    if bishop and bishop[2] >= 3:
        for index, span in enumerate(bishop_haste(bishop)):
            windows[806480, index] = span
    while True:
        if animation:
            time = boundary(time, start)
        # Resource clocks continue independently through animation locks. Recovery
        # precedes potion polling, which precedes casting on an exact tie.
        while (clock := min(tick, ice_tick, pulse, check)) <= time and clock < end:
            if clock == tick:
                mp = min(capacity, mp + recovery)
                tick += interval
            elif clock == ice_tick:
                mp = min(capacity, mp + capacity / 100)
                ice_tick += 2000
            elif clock == pulse:
                # 806460 restores 30 per thousand, then tests the target.
                mp = min(capacity, mp + capacity * .03)
                if boosts is not None and mp * 2 >= capacity:
                    boosts.append(clock)
                pulse += 2000
                if pulse >= bishop[1]:
                    pulse = end + 1
            elif mp < capacity and (drunk or 100 * mp <= capacity * threshold):
                restored = min(potion, capacity - mp)
                if uses is not None:
                    uses.append((check, restored))
                mp += restored
                drunk = True
                check += POTION_COOLDOWN_MS
            else:
                check += 1000
            if balances is not None and balances[-1][1] != mp:
                balances.append((clock, mp))
        if time >= end:
            break
        wake = min(end, check, ice_tick, pulse)
        deferred = None
        for row, group, floors, required in priority:
            at = ready.get(group, 0)
            waits = False
            if required is not None:
                begin, expiry = states.get(required, (0, 0))
                if time >= expiry:
                    continue
                at = max(at, begin)
            if floors:
                done = made.get(group, 0)
                if done < len(floors) and floors[done] > at:
                    at = floors[done]
                    waits = isinstance(floors[done], Strict)
            if animation:
                at = boundary(at, start)
            if time < at:
                if at < wake:
                    wake = at
                if waits:
                    if isinstance(floors[done], Pin):
                        deferred = at if deferred is None else min(deferred, at)       # a pinned cast (``Pin``): only a BASIC attack that would run PAST it waits (one that ends exactly at it fits), a lower-priority skill that is ready now still casts
                        continue
                    if at - time <= max((basic_length(r, speed) for r in actions if not r["cd"]), default=0) * (1 - pin_slack):
                        time = wake              # a replayed cast time: wait for it instead of starting a basic attack that would run past it
                        break
                continue
            if "gate" in row and not gate.allows(row, time):
                continue
            cost = row.get("cost", 0)
            amped = bool(amp and capacity and 100 * mp >= amp[0] * capacity)
            if amped and cost:
                # GetReqMp 0xb471c70 calls StatUtil.MultStat (0xb6e7dfc).
                # The tuple uses percent, the operation uses per thousand.
                cost = cost * (1000 + round(amp[1] * 10)) // 1000
            if capacity and cost > mp:
                if recovery and cost <= capacity:
                    wake = min(wake, tick)
                continue
            if deferred is not None and not row["cd"]:
                # a pinned cast (``Pin``) is due within the length of this basic attack: wait for it if the basic would run PAST it (one that ends exactly at it fits); the length is the one the cast below computes
                after = min(capacity, mp - cost + (eater * capacity if eater and row.get("attack") else 0)) if capacity else 0
                pace = 100 * (actions_per_second(speed, agile[1]) - 1) if agile and (not capacity or 100 * after >= agile[0] * capacity) else speed
                if deferred - time < basic_length(row, pace) * (1 - pin_slack):
                    time = wake
                    break
            if capacity:
                mp -= cost
                if eater and row.get("attack"):
                    mp = min(capacity, mp + eater * capacity)
                if balances is not None and (cost or eater):
                    balances.append((time, mp))
            now = speed
            if agile and (not capacity or 100 * mp >= agile[0] * capacity):
                now = 100 * (actions_per_second(speed, agile[1]) - 1)
            if animation:
                def rate(t):
                    return speed_at(now, windows.values(), t)

                offsets = row["events"]
                if "move_offset" in row:
                    offsets = [row["move_offset"], *offsets]
                release, events = animation.animate(row.get("animation_id", row["id"]), time,
                                                     row["duration"], offsets, rate)
                move = None
                if "move_offset" in row and events:
                    move, events = events[0], events[1:]
                if "chain_cast" in row:
                    every, offset, duration = row["chain_cast"]
                    if (made.get(group, 0) + 1) % every == 0 and release - STEP < end:
                        child_id = resolve_child(gate, time) if resolve_child else (row["id"], "child")
                        release, child = animation.animate(child_id, release - STEP,
                                                           duration, (offset,), rate, linked=True)
                        events += child
                events = tuple(t for t in events if t < end)
            else:
                scale = 1 + speed_at(now, windows.values(), time) / 100
                release = time + max(1, int(row["duration"] / scale + .5))
                events = tuple(t for offset in row["events"] if (t := time + int(offset / scale + .5)) < end)
                if "chain_cast" in row:
                    every, offset, duration = row["chain_cast"]
                    if (made.get(group, 0) + 1) % every == 0 and release < end:
                        # The child follows the parent animation and has no MP charge.
                        child_scale = 1 + speed_at(now, windows.values(), release) / 100
                        contact = release + int(offset / child_scale + .5)
                        if contact < end:
                            events += (contact,)
                        release += max(1, int(duration / child_scale + .5))
                move = time + int(row["move_offset"] / scale + .5) if "move_offset" in row else None
            variant = None
            if "variants" in row:
                state, alternatives = row["variants"]
                begin, expiry = states.get(state, (0, 0))
                variant = alternatives[int(begin <= time < expiry)]
            casts.append(Cast(row["id"], time, release, events, cost, row.get("basic", not row["cd"]),
                              amped, variant, move if move is not None and move < end else None))
            if gate:
                gate.observe(casts[-1])
            ready[group] = time + (row["first_cd"] if "first_cd" in row and not made.get(group) else row["cd"])
            made[group] = made.get(group, 0) + 1
            if "cooldown_draw" in row:
                every, targets, reduction = row["cooldown_draw"]
                if made[group] % every == 0:
                    apply_cooldown_draw(ready, time, targets, reduction)
            if events and "grants_state" in row:
                delay, duration = row["grants_state"]
                edges = sorted({edge for a, b, _ in windows.values() for edge in (a, b)})
                begin = queued_time(delay, events[0], lambda at: speed_at(now, windows.values(), at), edges, tick_clock=tick_clock)
                states[row["id"]] = (begin, begin + ms(duration * (1 + bdi / 100)))
            buff = EFFECTS.get(row["id"], {}).get("AttackSpeed")
            if buff and events:
                windows[group] = (events[0], events[0] + ms(buff[1] * (1 + bdi / 100)), buff[0])
            time = release
            break
        else:
            time = wake
    return tuple(casts)


TIMELINE_MODES = ("Timeline", "Buffs first", "Table order")      # "Buffs first" / "Table order" are the pre-2026-12-16 names: both now mean "Timeline"


def timeline_on(mode):
    return mode in TIMELINE_MODES


@lru_cache(maxsize=None)
def class_cooldowns(job, level):
    """Base cooldown (s, before Skill Cooldown Decrease) of every cast-driven skill as the class model resolves it at ``level``, keyed by skill id.  The cast table holds the
    unmastered cooldown; the class data holds the level-gated reductions (Rush -30 % at 100, Phoenix 60 -> 36 s at 104 ...), and the rotation must cast with the same ones the
    averaged rows use.  Built once per (class, level) from a throw-away Average-mode model."""
    from importlib import import_module
    module = import_module(f"engine.classes.{job}")
    model = module.model(dict(module.defaults("Chapter Boss"), level=level, skill_cooldown_decrease=0, timeline_mode="Average"))
    out = {}
    for skill, keys in SOURCES.items():
        for key in keys.split():
            row = getattr(model, "skills", {}).get(key)
            if row and row.get("cooldown"):
                out[skill] = row["cooldown"]
                break
    return out


LEVEL_FIELDS = ("skill_lvl_1st", "skill_lvl_2nd", "skill_lvl_3rd", "skill_lvl_4th", "skill_lvl_all")


def cost_levels(inputs):
    """The skill levels the MP ECONOMY (every skill's MP cost, MP Eater's recovery) is read at when a Sensitivity block FREEZES them - ``_sens["mp_cost_levels"]`` (``engine/sensitivity.py``
    ``_Base._block_inputs``: a skill-level what-if of a character whose MP cost is priced analytically, ``engine/common/mp_pressure.py``; owner, 2026-12-24: 'a level is valued by its damage, and
    the MP it costs is priced on its own') - else None: the costs follow the same levels as the damage, as in the game."""
    return (inputs.get("_sens") or {}).get("mp_cost_levels")


def economy_levels(inputs):
    """The five ``skill_lvl_*`` values the MP cost / MP Eater lookups read: the frozen ones of ``cost_levels`` when a block set them, else the inputs' own."""
    return cost_levels(inputs) or tuple(inputs.get(k) or 0 for k in LEVEL_FIELDS)


def cast_cost(row, level, levels):
    """The MP cost of one cast of the cast-table ``row`` at character ``level`` and the five skill levels ``levels`` (``LEVEL_FIELDS`` order): the MP cost scales with the SAME effective skill level the damage
    uses (tier base 60 / 90 / 120 / (character level - 100) x 3 plus the tier and all-skill bonuses), ``row['mp'] * FACTORS[learned - 1] // 1000``; a fixed cost does not scale."""
    learned = int(input_level(row["job"], level, *levels))
    return row["mp"] if row["fixed"] else row["mp"] * FACTORS[max(0, min(999, learned - 1))] // 1000


def mp_rules(job, inputs):
    """``(amp, eater, agile)`` of the class at this character level: ``amp`` = (MP %, cost increase %, Final Damage %) or None (Element Amplification), ``eater`` = share of maximum MP one attacking cast
    recovers on average (MP Eater: chance x amount), ``agile`` = (MP %, Attack Speed %) of MP Eater's mastery or None - all from the mage's ``MP_RULES`` class data, None / 0 for the other classes."""
    from importlib import import_module
    rules = getattr(import_module(f"engine.data.{job}"), "MP_RULES", None)
    if not rules:
        return None, 0.0, None
    level = inputs["level"]
    amp = rules["amp"]
    levels = SkillLevels(level, *(inputs.get("skill_lvl_" + tier) or 0 for tier in ("1st", "2nd", "3rd", "4th", "all")))
    amp_rule = (amp["threshold"], amp["cost_pct"], levels.coeff_pct(amp["base"], amp["fidx"], True, amp["job_step"])) if level >= amp["unlock"] else None
    eater = rules["eater"]
    fraction = 0.0
    if level >= eater["unlock"]:
        # MP Eater's recovery is part of the MP economy: read at the frozen levels of a skill-level what-if (``economy_levels``), like the costs
        economy = levels if cost_levels(inputs) is None else SkillLevels(level, *economy_levels(inputs))
        fraction = eater["chance"] / 100 * economy.coeff_pct(eater["base"], eater["fidx"], True, eater["job_step"]) / 100
    agile = (eater["agile"]["threshold"], eater["agile"]["attack_speed"]) if eater.get("agile") and level >= eater["agile"]["unlock"] else None      # the +7 % mastery has its own level (49)
    return amp_rule, fraction, agile


BISHOP_PULSE_MARK = 50        # the Bishop COMPANION's pulse (``rotate(bishop=)``: +8 % Final Damage while the leader's MP is at / above 50 % at its 2 s pulse, and 3 % of the pool restored)


def bishop_pulse_active(bishop):
    """Does ``rotate`` get a Bishop pulse from this ``_bishop`` plan = ``(start, stop, level[, hp trace])`` (``support.support_plan``: the companion is Bishop and summoned)?  The very condition of ``rotate``:
    the first pulse comes 2 s after the summon and must be inside the companion's window."""
    return bool(bishop) and bishop[0] + 2000 < bishop[1]


def mp_gain_marks(job, inputs):
    """The MP % marks the character's gains depend on at this character level (the pool "at or above" the mark keeps the gain): Element Amplification's and MP Eater's Attack Speed mastery (the mages'
    ``MP_RULES``, resolved by ``mp_rules`` with their unlock levels), the other ``while MP >= x %`` gains a class data module lists as ``MP_GAINS`` = ``((unlock level, MP %), ...)`` (Blaze Wizard:
    Controlled Burn's Attack Speed, Liberated Magic's Final Damage; the model counts them inside the typed stats, so only the potion rule reads them) and - whatever the class - the Bishop
    COMPANION's pulse mark (``BISHOP_PULSE_MARK``) while the model builds that pulse (``inputs["_bishop"]``, ``bishop_pulse_active``; owner, 2026-12-25)."""
    from importlib import import_module
    amp, _eater, agile = mp_rules(job, inputs)
    marks = [rule[0] for rule in (amp, agile) if rule]
    level = inputs["level"]
    marks += [mark for unlock, mark in getattr(import_module(f"engine.data.{job}"), "MP_GAINS", ()) if level >= unlock]
    if bishop_pulse_active(inputs.get("_bishop")):
        marks.append(BISHOP_PULSE_MARK)
    return tuple(marks)


def trigger_for(marks, actions, capacity, icy=False):
    """``(first-potion trigger in MP %, reason)`` of THE CONSTANT MP POTION RULE (owner, 2026-12-24; KNOWN_GAPS "Constant MP potion rule 2026-12-24"), a function of the character and nothing else:

    * Icy Soul Rock equipped -> ``POTION_TRIGGER_ICY`` (70 %), ``"icy_soul_rock"``;
    * else a character with an MP-related gain (``mp_gain_marks``: the class's, and the Bishop companion's pulse while the model builds it) -> its HIGHEST mark rounded UP to the next 10 % ABOVE it
      (35 -> 40, 50 -> 60), ``"mp_gain"``: the first potion comes when the pool leaves the range where the character does its maximum damage;
    * else ``POTION_TRIGGER_BASE`` (10 %), or - when the dearest cast of the rotation (``actions``: the model's own MP cost at the character's levels, as the cast table prints it) costs more than 10 % of
      Total MP - that cost as a share of Total MP rounded UP to the next 10 % (``"max_cost"``, else ``"base"``), so the skill is never unaffordable when the trigger fires.

    Every later potion is drunk as soon as the 12 s cooldown is over (``rotate``).  Unlimited MP (``capacity`` 0) has no potion: ``(None, None)``.  The potion is never searched for: the mid-2026-12 search
    (a full model run per threshold) is gone."""
    if not capacity:
        return None, None
    if icy:
        return POTION_TRIGGER_ICY, "icy_soul_rock"
    if marks:
        return min(100, (int(max(marks) // POTION_STEP) + 1) * POTION_STEP), "mp_gain"          # (the next multiple of 10 ABOVE the mark: 35 -> 40, 45 -> 50, 50 -> 60 - a pool exactly at the mark still has the gain)
    cost = max((a.get("cost", 0) for a in actions), default=0)
    if 100 * cost > POTION_TRIGGER_BASE * capacity:
        return min(100, math.ceil(100 * cost / (POTION_STEP * capacity) - 1e-9) * POTION_STEP), "max_cost"          # (the cost as a share of Total MP, rounded up to the next 10 %)
    return POTION_TRIGGER_BASE, "base"


def potion_rule(job, inputs, actions=None):
    """``trigger_for`` of a character: ``(trigger, reason)`` from the class data and the inputs (Total MP with the Sensitivity ``mp_extra``, the equipped artifacts with the ``eq`` what-if of a block, the
    cast costs from ``player_actions`` unless the caller already has them)."""
    from ..artifacts import resolve_slots
    sens = inputs.get("_sens") or {}
    capacity = (inputs.get("total_mp") or 0) + (sens.get("mp_extra", 0) if inputs.get("total_mp") else 0)
    if not capacity:
        return None, None
    slots = sens["eq"] if "eq" in sens else resolve_slots(inputs.get("artifacts"))
    return trigger_for(mp_gain_marks(job, inputs), tuple(player_actions(job, inputs)) if actions is None else actions, capacity, "icy_soul_rock" in slots)


def potion_trigger(job, inputs, actions=None):
    """The first MP-potion trigger (MP %) of a character, ``None`` for unlimited MP: the single entry point of THE CONSTANT MP POTION RULE (``trigger_for``)."""
    return potion_rule(job, inputs, actions)[0]


def rotate_with_potion(job, actions, end, speed, capacity, recovery, bdi, icy, amp=None, eater=0.0, holds=None, agile=None, threshold=None, bishop=None, boosts=None, haste=(), pin_slack=None, *, tick_clock=False, resolve_child=None):
    """The rotation with the MP potion (owner, 2026-12-24): the pool is refilled to full at the first poll with the pool at / below ``threshold`` % - the first-potion trigger of ``trigger_for``, which every
    caller derives from the character and hands down - and again at every poll the 12 s cooldown allows while the pool is not full.  Unlimited MP (capacity 0): no potion, no threshold needed.
    Returns ``(casts, potion uses, MP balances, threshold %)``."""
    if not capacity:
        uses, balances = [], None
        if boosts is not None:
            boosts.clear()
        casts = rotate(actions, end, speed, capacity=capacity, icy=icy, balances=balances, potion=capacity, threshold=0, uses=uses,
                       recovery=recovery, interval=1000, bdi=bdi, amp=amp, eater=eater, holds=holds, agile=agile, bishop=bishop, boosts=boosts, haste=haste, pin_slack=pin_slack, tick_clock=tick_clock, resolve_child=resolve_child)
        return casts, uses, balances, 0
    if threshold is None:
        raise ValueError("a first-potion trigger is required with a Total MP (timeline.trigger_for)")
    if boosts is not None:
        boosts.clear()
    uses, balances = [], []
    casts = rotate(actions, end, speed, capacity=capacity, icy=icy, balances=balances, potion=capacity, threshold=threshold, uses=uses,
                   recovery=recovery, interval=1000, bdi=bdi, amp=amp, eater=eater, holds=holds, agile=agile, bishop=bishop, boosts=boosts, haste=haste, pin_slack=pin_slack, tick_clock=tick_clock, resolve_child=resolve_child)
    return casts, uses, balances, threshold


def events_per_cast(job, key):
    """Animation events (attacks that can roll a proc) one cast of the damage row ``key`` makes: Swift Fire 3, Rapid Fire 7 (Corsair; owner, 2026-12-16: every animation event is an attack)."""
    for row in PLAYERS[job]:
        if not row["basic"] and key in SOURCES.get(row["id"], "").split():
            return max(1, len(row["events"]))
    return 1


def player_actions(job, inputs, boss_ms=0, *, target_updates_later=False):
    level = inputs["level"]
    mastered = class_cooldowns(job, int(level))
    from ..rotations import RULES
    rule = RULES.get(job)
    gated = rule.options(level, inputs) if rule else ()
    if gated:
        from .content import compute_monster_type
        if compute_monster_type(inputs.get("content_type")) == "normal":
            boss_ms = float("inf")
    kit = [s for s in PLAYERS[job] if s["unlock"] <= level and (s["basic"] or not s["optional"] or s["id"] in player.REQUIRES_STATE or s["id"] in gated)]
    basic = next((s for s in reversed(kit) if s["basic"]), None)
    # Always cast the self buffs first (user, 2026-12-16: no table-order rotation), preserving table order within each tier.
    kit.sort(key=lambda s: not (EFFECTS.get(s["id"], {}).keys() - {"Weakness"}))
    economy = economy_levels(inputs)
    for row in [s for s in kit if not s["basic"]] + ([basic] if basic else []):
        # MP cost scales with the SAME effective skill level the damage uses - except inside a skill-level what-if of the Sensitivity layer, which freezes the cost level at the baseline's (``economy_levels``)
        cost = cast_cost(row, level, economy)
        cd = ms(1000 * mastered[row["id"]]) if row["id"] in mastered else row["cd"]
        if row["id"] in COOLDOWN_OVERRIDES and level >= COOLDOWN_OVERRIDES[row["id"]][0]:
            cd = COOLDOWN_OVERRIDES[row["id"]][1]
        if cd:
            cd = ms(1000 * eff_cooldown(cd / 1000, "", 0, inputs.get("skill_cooldown_decrease") or 0))
        if row["id"] in player.CHAIN_CAST:
            row = dict(row, chain_cast=player.CHAIN_CAST[row["id"]])
        draw = player.COOLDOWN_DRAW.get(row["id"])
        if draw and level >= draw[0]:
            row = dict(row, cooldown_draw=draw[1:])
        first = player.FIRST_COOLDOWN_REDUCTION.get(row["id"])
        if first and level >= first[0]:
            row = dict(row, first_cd=min(cd, max(first[1], cd - first[2])))
        if row["id"] in gated:
            extra = rule.gate_args(inputs, target_updates_later) if hasattr(rule, "gate_args") else ()
            row = dict(row, gate=(rule, level, inputs.get("skill_cooldown_decrease") or 0,
                                  boss_ms, inputs.get("max_enemies_hit"), *extra))
        if row["id"] in player.STATE_VARIANTS:
            row = dict(row, variants=player.STATE_VARIANTS[row["id"]])
        if row["id"] in player.REQUIRES_STATE:
            row = dict(row, requires_state=player.REQUIRES_STATE[row["id"]])
        if row["id"] in player.GRANTS_STATE:
            delay, spec = player.GRANTS_STATE[row["id"]]
            unlock, multiplier = spec["duration_mastery"]
            duration = spec["duration"] * (multiplier if level >= unlock else 1)
            row = dict(row, grants_state=(delay, duration * 1000))
        mastery = player.MASTERY_ANIMATION.get(row["id"])
        if mastery and level >= mastery[0]:
            alt = next(a for a in PLAYERS[job] if a["id"] == mastery[1])
            row = dict(row, duration=alt["duration"], events=alt["events"], animation_id=alt["id"])
        if row["id"] in DASHES and row["events"]:
            row = dict(row, move_offset=row["events"][0])
        if row["id"] in player.DAMAGE_EVENTS:
            row = dict(row, events=player.DAMAGE_EVENTS[row["id"]])
        yield dict(row, cost=cost, cd=cd, attack=bool(row["basic"] or row["id"] in SOURCES))


MUSIC_SUMMON = "music_summon"  # internal hold entry (tag, 0, battle milliseconds): the companion's summon moment of the plan - set by the Old Music Box passes and, for any companion, by ``placement._summon_pass``
ORDER = "order"          # a ``timeline_hold`` entry ``("order", (skill ids...))``: the priority order of the non-buff attack skills (engine/common/placement.py, PvP)


def order_of(entries):
    """The priority order (a tuple of skill ids) of an ``("order", ids)`` entry of ``timeline_hold``, or None."""
    for entry in entries or ():
        if isinstance(entry, (tuple, list)) and entry and entry[0] == ORDER:
            return tuple(entry[1])
    return None


def movable(actions):
    """The rows whose priority the order search may change: attacking non-basic skills that are not self-buffs (buffs stay first, the basic attack last)."""
    return [a for a in actions if a["attack"] and not a["basic"] and not (EFFECTS.get(a["id"], {}).keys() - {"Weakness"})]


def apply_order(actions, order):
    """``actions`` with the movable rows' priorities permuted into ``order`` (they keep the slots they occupy: the identity order is the table order).  Ids of ``order`` that are not movable rows are ignored,
    movable rows it does not name follow in their old order."""
    if not order:
        return tuple(actions)
    rows = movable(actions)
    by_id = {a["id"]: a for a in rows}
    seq = [by_id[i] for i in dict.fromkeys(order) if i in by_id]
    seq += [a for a in rows if a["id"] not in {x["id"] for x in seq}]
    slots = iter(seq)
    return tuple(next(slots) if any(a is r for r in rows) else a for a in actions)


class Strict(int):
    """A hold floor that is WAITED for: the rotation idles up to a basic attack's length before it rather than start a basic attack that would run past the floor.  The floors of an EXACT REPLAY (every
    non-basic cast of another plan at its start, ``placement.replay_exact``) are strict: a caster that is faster than the plan's own can always do what the slower one does - cast at the same
    times - but the greedy rotation fills a gap of a few ms with a whole basic attack (Breakthrough, attack speed 71: the opening skill released 5 ms before its floor, a 549 ms basic attack
    took the gap and every later cast, the boss's first stun with them, moved half a second: -39 % of the boss branch)."""


class Pin(Strict):
    """A floor that holds a cast where the plan has it while ANOTHER skill is moved (``placement.pinned``, owner 2026-12-23: 'moving Meteor could just put a basic attack in that slot').  Like ``Strict`` it is
    waited for instead of starting a basic attack that would run past it, but it never blocks a lower-priority skill that is ready now: the pin of a high-priority skill whose cast came later than a lower-priority
    one's in the plan (Magic Guard at 0.74 s, Infinity at 0.37 s) must not delay that one."""


PIN_REASON = "kept at its time while another skill moves"
PIN_TAG = "pin"                  # 5th element of an entry: a Pin floor that keeps the entry's own reason (a held cast keeps the text of why it was held)
FIELD_REASON = "its field fires where the monsters and the boss stand"       # the field scan (engine/common/anchors.py): a plain floor
STRICT_REASON = "replay exact"
MARGIN_REASON = "keeps its hits clear of a window edge"         # the margin moves of the placement pipeline (engine/common/pipeline.py): a floor that is waited for too, so that a cast can start a fraction of a basic attack earlier
ANCHOR_REASON = "its first hit lands at the start of its strongest window"             # the anchoring sweep (engine/common/anchors.py): a plain floor ...
ANCHOR_EXACT_REASON = "its hits land inside its strongest window"                         # ... and a floor that is waited for
STRICT_REASONS = (STRICT_REASON, MARGIN_REASON, ANCHOR_EXACT_REASON, PIN_REASON)


def hold_floors(actions, entries, boss_ms=0):
    """``{cooldown group: (earliest start of its 1st, 2nd, ... cast)}`` from the internal input ``timeline_hold`` (engine/common/placement.py): a tuple of ``(skill id, cast number, earliest
    start ms[, reason])`` entries; a bare skill id (the first, boss-arrival-only placement) means 'the first cast waits for the boss'.  A missing cast number has no floor."""
    group_of = {a["id"]: a.get("group", a["id"]) for a in actions}
    floors, strict, pins = {}, set(), set()
    for entry in entries or ():
        if isinstance(entry, (tuple, list)) and entry and entry[0] == ORDER:
            continue
        skill, number, at = tuple(entry[:3]) if isinstance(entry, (tuple, list)) else (entry, 0, boss_ms)
        if skill not in group_of or not at:
            continue
        row = floors.setdefault(group_of[skill], {})
        if int(at) >= row.get(number, 0):
            if isinstance(entry, (tuple, list)) and len(entry) > 4 and entry[4] == PIN_TAG:
                strict.add((group_of[skill], number))
                pins.add((group_of[skill], number))
            elif isinstance(entry, (tuple, list)) and len(entry) > 3 and entry[3] in STRICT_REASONS:
                strict.add((group_of[skill], number))
                (pins.add if entry[3] == PIN_REASON else pins.discard)((group_of[skill], number))
            else:
                strict.discard((group_of[skill], number))
                pins.discard((group_of[skill], number))
        row[number] = max(row.get(number, 0), int(at))
    return {group: tuple((Pin if (group, i) in pins else Strict)(row.get(i, 0)) if (group, i) in strict else row.get(i, 0) for i in range(max(row) + 1)) for group, row in floors.items()}


class Timeline:
    def sweet_spots(self):
        """The Total MP above which MORE MP adds no DPS (owner, 2026-12-16), found by bisection on the rotation (each candidate is simulated with the constant potion rule at ITS Total MP, ``trigger_for``):
        ``full`` = the least MP that funds every cast the unlimited-MP rotation makes (classes without the Element Amplification rule); ``amp`` = the mages: the least MP that keeps every attack cast at / above
        Element Amplification's threshold; ``icy`` = with Icy Soul Rock equipped, the least MP that keeps every costed cast at / above 75 %.  None = does not apply, or out of reach."""
        reference = len(rotate(self.actions, self.duration, self.speed, bdi=self.bdi, holds=self.holds, bishop=self.bishop, haste=self.haste, agile=self.agile, tick_clock=self.tick_clock))
        attack_ids = {a["id"] for a in self.actions if a["attack"]}

        def run(capacity):
            trigger = trigger_for(self.mp_marks, self.actions, capacity, self.icy_equipped)[0]
            casts, _, balances, _ = rotate_with_potion(self.job, self.actions, self.duration, self.speed, capacity, self._regen, self.bdi, self.icy_equipped, self.amp, self.eater, self.holds, threshold=trigger, bishop=self.bishop, haste=self.haste, agile=self.agile, pin_slack=self.pin_slack, tick_clock=self.tick_clock)
            return casts, balances

        def mp_before(balances, time):
            level = balances[0][1] if balances else 0
            for at, value in balances:
                if at >= time:
                    break
                level = value
            return level

        def funded(casts, balances, capacity):
            return len(casts) >= reference

        def amped(casts, balances, capacity):
            # (the pool when the first hit LANDS, after the cast's cost - the moment the damage model reads Element Amplification at, ``event_damage.amp_factor`` - not the pool the cast started with: with the
            # constant potion rule a cast can start at 36 % and its own cost takes the hit below 35 %)
            return funded(casts, balances, capacity) and all(c.amped and (not c.events or 100 * mp_before(balances, c.events[0] + 1) >= self.amp[0] * capacity)
                                                              for c in casts if c.skill in attack_ids or c.basic)

        def high(casts, balances, capacity):
            return funded(casts, balances, capacity) and all(100 * mp_before(balances, c.start) >= 75 * capacity for c in casts if c.cost)

        def search(ok):
            lo, hi = 1, max(2000, int(sum(a["cost"] for a in self.actions)))
            for _ in range(24):                                  # double until the condition holds (or give up: out of reach)
                casts, balances = run(hi)
                if ok(casts, balances, hi):
                    break
                lo, hi = hi, hi * 2
            else:
                return None
            while hi - lo > max(1, hi // 100):
                mid = (lo + hi) // 2
                casts, balances = run(mid)
                if ok(casts, balances, mid):
                    hi = mid
                else:
                    lo = mid
            return hi
        out = {"full": None, "amp": None, "icy": None}
        if self.amp:
            out["amp"] = search(amped)
        else:
            out["full"] = search(funded)
        if self.icy_equipped:
            out["icy"] = search(high)
        return out

    def __init__(self, job, inputs, duration, boss_ms=0, *, tick_clock=False, child_ids=None, ally_ids=None):
        self.ally_ids = ally_ids
        self.child_ids = child_ids
        self.tick_clock = tick_clock
        # Fresh solo camp encounters register the hero before camp creatures.
        # Only direct reservations made during the player's tick can use this.
        self.target_updates_later = tick_clock and inputs.get("content_type") in (
            "Enhancement Dungeon", "Equipment Dungeon", "EXP Dungeon",
            "Weapon Dungeon", "Breakthrough")
        self.job = job
        self.duration = ms(duration * 1000)
        self.manual_summon = self.summon = inputs.get("timeline_summon") or 0
        self.summon_owner = inputs.get("companion_choice")
        sens = inputs.get("_sens") or {}
        self.speed = (inputs.get("attack_speed") or 0) + sens.get("attack_speed_extra", 0)
        self.bdi = (inputs.get("buff_duration_increase_pct") or 0) + sens.get("bdi_extra", 0)
        self.actions = apply_order(tuple(player_actions(job, inputs, boss_ms, target_updates_later=self.target_updates_later)), order_of(inputs.get("timeline_hold")))
        self.shield_ms = ms((inputs.get("timeline_shield") or 0) * 1000)
        # Total MP as the preset page shows it (MP% already inside); 0 = not entered = unlimited.  Stat sweeps add to it through ``_sens["mp_extra"]``.
        self.capacity = (inputs.get("total_mp") or 0) + (sens.get("mp_extra", 0) if inputs.get("total_mp") else 0)
        from ..artifacts import resolve_slots
        slots = sens["eq"] if "eq" in sens else resolve_slots(inputs.get("artifacts"))
        if not self.summon:         # the summon moment of the plan (``placement._summon_pass``; with the Old Music Box ``music_placement.summon``): honoured with or without the box since 2026-12-23
            self.summon = next((e[2] / 1000 for e in inputs.get("timeline_hold") or ()
                                if isinstance(e, (tuple, list)) and len(e) == 3 and e[0] == MUSIC_SUMMON), 0)
        self.bishop = inputs.get("_bishop")
        if self.bishop and inputs.get("_bishop_hp"):
            self.bishop = (*self.bishop[:3], inputs["_bishop_hp"])
        self.support_start = inputs.get("_support_start")
        self.support_skill, self.haste = inputs.get("_support_haste", (None, ()))
        self.icy = bool(self.capacity and "icy_soul_rock" in slots)
        self.icy_equipped = "icy_soul_rock" in slots
        from ..artifacts import sv
        self.icy_crit = bool(self.icy_equipped and sv("icy_soul_rock_crit_damage", slots["icy_soul_rock"]))     # its stack windows only matter while a stack is worth Critical Damage at this star
        self._regen = inputs.get("mp_regen") or 0
        self.amp, self.eater, self.agile = mp_rules(job, inputs)             # (the Element Amplification Final Damage only matters once a Total MP is entered: ``amp_rule`` in event_damage)
        # phase-aware placement (engine/common/placement.py): the held skills' first cast waits for the boss
        self.holds = hold_floors(self.actions, inputs.get("timeline_hold"), boss_ms)
        self.pin_slack = inputs.get("timeline_pin_slack") or None            # Sensitivity probes only (``_Base.slack_block``): a basic attack may run this share of its length past a pinned cast
        self.mp_marks = mp_gain_marks(job, inputs)
        self.potion_threshold, self.potion_reason = trigger_for(self.mp_marks, self.actions, self.capacity, self.icy_equipped)       # THE CONSTANT MP POTION RULE: a function of the character (None = unlimited MP); every re-derivation of the rotation (placement, MP term) hands the same trigger down
        self.boosts = []
        children = iter(child_ids) if child_ids is not None else None
        self.casts, self.potions, balances, _ = rotate_with_potion(
            job, self.actions, self.duration, self.speed, self.capacity, inputs.get("mp_regen") or 0, self.bdi, self.icy, self.amp, self.eater, self.holds, bishop=self.bishop, haste=self.haste, agile=self.agile,
            threshold=self.potion_threshold, boosts=self.boosts, pin_slack=self.pin_slack, tick_clock=self.tick_clock,
            resolve_child=(lambda *_: next(children)) if children is not None else None)
        self.balances = balances or []
        levels = SkillLevels(inputs["level"], *(inputs.get("skill_lvl_" + tier) or 0
                                                for tier in ("1st", "2nd", "3rd", "4th", "all")))
        self.effect_specs = {}
        self.full_values = {}
        self.infinity_step = levels.coeff_pct(10, 21, True, 4)
        for a in self.actions:
            skill = a["id"]
            if skill in STATE_SCORED or (skill in HIT_EFFECTS and inputs["level"] < HIT_EFFECTS[skill][0]):
                continue
            if skill in IMMUNE_ONLY:
                from .content import boss_stun_factor
                if boss_stun_factor(inputs.get("content_type")):
                    continue
            for stat, (value, length) in EFFECTS.get(skill, {}).items():
                if skill in WEAKNESS_LEVELS:
                    graph, step = WEAKNESS_LEVELS[skill]
                    value = levels.coeff_pct(value * 10, graph, True, step)
                if skill in MASTERED_BUFFS:
                    step, threshold, growth = MASTERED_BUFFS[skill]
                    value = levels.coeff_pct(value * 10, 21, True, step)
                    if inputs["level"] >= threshold:
                        length = length * (1000 + growth) // 1000
                if skill in MAGE_ATTACK:
                    value = levels.coeff_pct(value * 10, 21, True, MAGE_ATTACK[skill])
                    if MAGE_ATTACK[skill] == 2 and inputs["level"] >= LONG_MEDITATION[0]:
                        length = LONG_MEDITATION[1]
                if skill in INFINITY:
                    value = levels.coeff_pct(150, 21, True, 4)
                    # The class ledger uses a constant average for this ramp.
                    self.full_values[skill] = (levels.coeff_pct(INFINITY_FULL_VALUE[job], 21, True, 4)
                                               if job in INFINITY_FULL_VALUE else value * INFINITY_RAMP_RATIO)
                else:
                    self.full_values[skill] = value
                self.effect_specs.setdefault(skill, {})[stat] = (value, length)
        self.effects = {}
        for cast in self.casts:
            if not cast.events:
                continue
            for stat, (amount, length) in self.effect_specs.get(cast.skill, {}).items():
                if stat != "Weakness":
                    length = ms(length * (1 + self.bdi / 100))
                delay = START_DELAY.get(cast.skill, 0)
                start = cast.events[0] + (active_delay(delay, True) if tick_clock and delay else delay)
                if cast.skill in HIT_EFFECTS and HIT_EFFECTS[cast.skill][1]:
                    from .impact import landed_time, tick_landed_time
                    hit = tick_landed_time if tick_clock else landed_time
                    start = hit(HIT_EFFECTS[cast.skill][1], cast.skill, cast.events[0], boss_ms, self.duration)
                    if start is None:
                        continue
                self.effects.setdefault((stat, cast.skill), []).append((start, start + length, amount))

        if self.haste:
            self.effects["AttackSpeed", self.support_skill] = list(self.haste)
        if self.boosts:
            # Same state refreshes. active() yields it once during overlaps.
            self.effects["FinalDamage", 806460] = [(t, t + 5000, 8) for t in self.boosts]
        if self.bishop and self.bishop[2] >= 3:
            self.effects["AttackSpeed", 806480] = bishop_haste(self.bishop)
        self.speed_changes = sorted({time for (stat, _), spans in self.effects.items()
                                     if stat == "AttackSpeed" for start, end, _ in spans for time in (start, end)})
        for (stat, skill), spans in self.effects.items():
            if stat == "Attack" and skill in ATTACK_QUEUES:
                delay, scaled = ATTACK_QUEUES[skill]
                for i, (start, end, value) in enumerate(spans):
                    hit = (queued_time(delay, start, lambda at: self.snapshot(at)[0], self.speed_changes,
                                       tick_clock=tick_clock) if scaled else start + active_delay(delay, tick_clock))
                    spans[i] = (hit, hit + end - start, value)
            if stat == "Weakness" and skill in SYNC_QUEUE:
                for i, (start, end, value) in enumerate(spans):
                    hit = self.queue_time(skill, start)
                    spans[i] = (hit, hit + end - start, value)

    def queue_time(self, skill, at):
        return synced_impact(skill, at, lambda t: self.snapshot(t)[0], self.speed_changes, tick_clock=self.tick_clock)

    def active(self, time):
        for (stat, skill), spans in self.effects.items():
            for start, end, value in spans:
                if start <= time < end:
                    if skill in INFINITY:
                        value += self.infinity_step * min(10, (time - start) // 1000)
                    yield stat, skill, value
                    break

    def mp_at(self, time):
        """The MP at ``time`` (the maximum without an MP limit)."""
        from bisect import bisect_right
        if not self.capacity or not self.balances or self.balances[0][0] > time:
            return self.capacity
        return self.balances[bisect_right([b[0] for b in self.balances], time) - 1][1]

    def snapshot(self, time):
        speed, attack, final = self.speed, 0, 1
        if self.agile and (not self.capacity or 100 * self.mp_at(time) >= self.agile[0] * self.capacity):
            speed = 100 * (actions_per_second(speed, self.agile[1]) - 1)         # MP Eater's mastery: the speed bonus while MP is at / above its threshold
        for stat, _, value in self.active(time):
            if stat == "AttackSpeed":
                speed = 100 * (actions_per_second(speed, value) - 1)
            elif stat == "Attack":
                attack += value
            elif stat == "FinalDamage":
                final *= 1 + value / 100
        return max(0, min(speed, 150)), attack, final


@lru_cache(maxsize=1024)
def ally_rotation(choice, level, speed, duration, *, tick_clock=False, child_ids=None):
    if child_ids is None:
        return _ally_rotation(choice, level, speed, duration, tick_clock)
    # The kit may be requested beyond the scored summon window.
    children = iter(child_ids)
    return _ally_rotation(choice, level, speed, duration, tick_clock,
                          lambda *_: next(children, ally.FINISHER_IDS[0]))


def _ally_rotation(choice, level, speed, duration, tick_clock, resolve_child=None):
    """Do not cache a replay that consumes conditional choices."""
    kit = [s for s in ALLIES[choice] if s["unlock"] <= level]
    kit.sort(key=lambda s: not s["cd"])
    kit = [dict(a, chain_cast=ally.FINISHER_CHAIN) if tick_clock and a["id"] == ally.FINISHER
           else dict(a, **ally.ALLY_EVENTS.get(a["id"], {})) for a in kit]
    unlock, bonus = ally.SELF_HASTE.get(choice, (0, 0))
    if bonus and level >= unlock:
        speed = 100 * (actions_per_second(speed, bonus) - 1)
    haste = ally.INITIAL_HASTE.get(choice)
    casts = rotate(kit, duration, speed, start=300, initial_speed=haste, tick_clock=tick_clock, resolve_child=resolve_child)
    if choice == ally.DISPELLER:
        # 810410 GetDamageR.DelayMs starts after the speed-scaled tick.
        return tuple(replace(c, events=tuple(t + 200 for t in c.events if t + 200 < duration))
                     if c.skill == ally.DELAYED_BASIC else c for c in casts)
    return tuple(replace(c, events=tuple(hit for at in c.events
                                         if (hit := synced_impact(c.skill, at, lambda _: speed, tick_clock=tick_clock)) < duration))
                 if c.skill in SYNC_QUEUE else c for c in casts)       # (a tuple: the result is cached and shared)


def schedule_rows(timeline, rows, choice, level, summon, duration, root):
    """The companion table uses slots 10/20/30/40 for basic and actions 1/2/3."""
    from .ally_impact import scheduled
    speed, _, _ = timeline.snapshot(ms(summon * 1000))
    ids = getattr(timeline, "ally_ids", None)
    casts = ally_rotation(choice, level, round(speed, 6), ms(duration * 1000),
                          tick_clock=getattr(timeline, "tick_clock", False), child_ids=ids)
    ticks = {i: [] for i in range(4)}
    finishers = []
    arrows = []
    debuffs = []
    offsets = {i: [] for i in range(4)}
    for c in casts:
        if c.events:
            slot = c.skill % 100 // 10 - 1
            offsets[slot].append(c.events[0] / 1000)
            ticks[slot].extend(t / 1000 for t in c.events)
            if c.skill == ally.FINISHER:
                finishers.extend(t / 1000 for t in c.events[1:])
            if c.skill in ally.DASH_ARROWS:
                # Dash at 100, stat at 300, damage at 600/700/800.
                debuffs.extend(t / 1000 for t in c.events[1:2])
                arrows.extend(t / 1000 for t in c.events[2:])
    result = []
    for row in rows:
        if choice == ally.HEALER and getattr(timeline, "bishop", None) and row["id"] == "p2":
            # 806460 targets one friend. Its parent operation supplies the
            # target for the FD buff. No second self operation as in 806480.
            continue
        if (choice, row["id"]) == ally.SHIELD_WATCH:
            # 802470 watches the five-second shield. Assume it is not broken early.
            row = dict(row, dur=5, impacts=[t / 1000 for t in range(10000, ms(duration * 1000), 10000)])
        key = root(row)
        slot = ALLY_SLOT_OF.get(key)
        if key[:2] in ("a1", "a2", "a3"):
            slot = int(key[1])
        if slot is not None and (row["kind"] == "basic" or row["cd"] < 1e9):
            row = dict(row, impacts=offsets[slot])
            if (choice, key) == ally.FINISHER_ROW:
                if row["id"] == "a3_fin":
                    if ids is not None:
                        for i, at in enumerate(finishers):
                            special = i < len(ids) and ids[i] == ally.FINISHER_IDS[1]
                            result.append(dict(row, impacts=[at], stun=int(special), stun_p=1.))
                        continue
                    row = dict(row, impacts=finishers, stun=1, stun_p=ally.FINISHER_STUN_CHANCE)
                else:
                    row = dict(row, stun=0)
            if (choice, row["id"]) == ally.FOLLOW_ROW:
                result.append(dict(row, lines=3))
                row = dict(row, id="octopunch_follow", lines=2, impacts=[t + .2 for t in offsets[slot]], atk=0)
            if (choice, key) == ally.REPEAT_ROW:
                # 805430 repeats operation 1 three times, with three lines each.
                row = dict(row, impacts=[t + 1 for t in ticks[slot]], atk=1)
            if (choice, key) in ally.DASH_ROWS:
                row = (dict(row, impacts=arrows, lines=1, atk=1) if row["kind"] == "hit"
                       else dict(row, impacts=debuffs))
            if (choice, key) in ally.CHANNEL_ROWS and row["kind"] == "hit":
                row = dict(row, impacts=ticks[slot], lines=1, atk=1, activation_times=offsets[slot])
            if (choice, key) == ally.DOUBLE_ROW:
                if row["kind"] == "hit":
                    result.append(scheduled(dict(row, pct=1550, lines=1, atk=1), getattr(timeline, "motion", None), summon))
                    row = dict(row, id="pinpoint_second", pct=3450, lines=1, atk=1, action=0)
        if choice == ally.HEALER and len(getattr(timeline, "bishop", None) or ()) > 3 and key in ("a1", "p4_cd"):
            row = dict(row, hp_trace=timeline.bishop[3])
        result.append(scheduled(row, getattr(timeline, "motion", None), summon))
    return result

# (SOURCES: engine/data/timeline_rules.py)


def timed_stuns(timeline, entries):
    """Expand mapped cast stuns into single impacts. Keep proc and periodic rules intact."""
    sources = {key: a["id"] for a in timeline.actions for key in SOURCES.get(a["id"], "").split()}
    for e in entries:
        skill = sources.get(timeline.stuns.get(e["id"]))
        if not skill or e.get("typ") == "periodic":
            yield e
        else:
            for c in timeline.casts:
                if c.skill == skill and c.events:
                    # The attached stun targets the damage operation's victim.
                    # Content resistance is applied downstream, once per hit.
                    duration = player.VARIANT_STUN_SECONDS.get(getattr(c, "variant", None), e["dur"])
                    yield dict(e, t0=c.events[0] / 1000, cd=1e9, dur=duration)


def snapshot_multiplier(timeline, at, original, charm, extra, linked_buffs=None, state_factor=None):
    """Remove expired known buffs from the class's full-buff snapshot. Keep passive and artifact fields."""
    active = {skill: value for _, skill, value in timeline.active(at)}
    divisor = 1
    # Mage hit units already include Element Amplification. The inherited
    # FinalDamage stat only includes it when the leader qualifies at summon.
    if timeline.amp and timeline.capacity:
        threshold, _, bonus = timeline.amp
        if 100 * timeline.mp_at(at) < threshold * timeline.capacity:
            divisor *= 1 + bonus / 100
    for skill, buff in (linked_buffs or {}).items():
        # Attack starts at full strength in avgbuff_snap, Final Damage at average in unit.
        if buff.attack or buff.final:
            live = buff.active(at)
            if not live:
                extra -= buff.attack
            divisor *= (100 + buff.final * buff.uptime) / (100 + buff.final * live)
    for row in timeline.actions:
        skill = row["id"]
        if linked_buffs and skill in linked_buffs and (linked_buffs[skill].attack or linked_buffs[skill].final):
            continue
        if skill in INFINITY:
            divisor *= (100 + timeline.full_values[skill]) / (100 + active.get(skill, 0))
            continue
        if skill in active or skill in STATE_SCORED:
            continue
        effects = EFFECTS.get(skill, {})
        if "Attack" in effects:
            extra -= timeline.full_values[skill]
        if "FinalDamage" in effects and skill not in NO_FD_SNAPSHOT:
            divisor *= 1 + effects["FinalDamage"][0] / 100
    if getattr(timeline, "music_box", None):
        extra += timeline.music_box.delta(at)
    value = original(charm, extra) / divisor
    return value * state_factor(at) if state_factor else value


STEADY_WINDOW_S = 600       # long enough that the full pool the character starts with is a small part of the MP it spends
STEADY_KEYS = ("level", "total_mp", "mp_regen", "attack_speed", "buff_duration_increase_pct", "skill_cooldown_decrease", "skill_lvl_1st", "skill_lvl_2nd", "skill_lvl_3rd", "skill_lvl_4th", "skill_lvl_all")


def _steady_key(inputs):
    """The memo key of the steady-state runs: ``STEADY_KEYS`` plus the frozen MP-economy levels of a skill-level what-if priced as if the MP were unlimited (``cost_levels``; None = the inputs' own levels)."""
    return tuple((k, inputs.get(k) or 0) for k in STEADY_KEYS) + (("_cost_levels", cost_levels(inputs)),)


def _steady_run(job, inputs, capacity, window_s, icy=False):
    actions = tuple(player_actions(job, inputs))
    speed = inputs.get("attack_speed") or 0
    bdi = inputs.get("buff_duration_increase_pct") or 0
    amp, eater, agile = mp_rules(job, inputs)
    end = window_s * 1000
    reference = rotate(actions, end, speed, bdi=bdi, agile=agile)
    casts, _, balances, _ = rotate_with_potion(job, actions, end, speed, capacity, inputs.get("mp_regen") or 0, bdi, icy, amp, eater, agile=agile,
                                               threshold=trigger_for(mp_gain_marks(job, inputs), actions, capacity, icy)[0])           # (the constant potion rule at THIS Total MP: the sweet-spot search varies it)
    from collections import Counter
    ref, got = Counter(c.skill for c in reference), Counter(c.skill for c in casts)
    funded = {skill: min(1.0, got.get(skill, 0) / n) for skill, n in ref.items() if n}
    attacks = [c for c in casts if c.basic or c.skill in SOURCES]
    amped = (sum(1 for c in attacks if c.amped) / len(attacks)) if (attacks and amp) else 1.0
    basics = [a["id"] for a in actions if a["basic"]]
    return dict(funded=funded, amped=amped, amp_fd=(amp[2] if amp else 0.0), has_amp=bool(amp), basic_id=(basics[-1] if basics else None),
                icy_stacks=_icy_average(balances, capacity, end) if icy and balances else None)


def _icy_average(balances, capacity, end):
    """Icy Soul Rock's crit-damage stacks (``timed_artifacts.icy_windows``: 0 below 50 % MP, 1 from 50 %, 2 from 75 %) averaged over the second half of the steady-state window
    (the character starts with a full pool, which is not the steady state)."""
    from .timed_artifacts import icy_windows
    changes = icy_windows(balances, capacity, end)
    start = end // 2
    total, stacks, last = 0, 0, start
    for at, value in changes:
        if at <= start:
            stacks = value
            continue
        total += stacks * (at - last)
        stacks, last = value, at
    total += stacks * (end - last)
    return total / (end - start)


@lru_cache(maxsize=256)
def _steady_cached(job, key):
    inputs = dict(key)
    if inputs.get("_cost_levels"):
        inputs["_sens"] = {"mp_cost_levels": inputs["_cost_levels"]}
    return _steady_run(job, inputs, inputs.get("total_mp") or 0, STEADY_WINDOW_S, icy=bool(inputs.get("_icy")))


def steady_mp(job, inputs, icy=False):
    """Continuous content (Chapter Hunt): the share of each cast the character can pay for in steady state (``funded`` {skill id: 0..1}), and the share of attacks cast while
    Element Amplification is active (``amped``) - from a long simulation of the same rotation with the same MP rules (``icy``: with Icy Soul Rock's MP recovery,
    and ``icy_stacks`` = its time-averaged crit-damage stacks).  None while no Total MP is entered.  The potion follows the constant rule (``trigger_for``)."""
    if not inputs.get("total_mp"):
        return None
    return _steady_cached(job, _steady_key(inputs) + (("_icy", int(bool(icy))),))


@lru_cache(maxsize=64)
def _steady_sweet_cached(job, key):
    inputs = dict(key)
    window = 240

    def ok(capacity):
        run = _steady_run(job, inputs, capacity, window)
        return min(run["funded"].values(), default=1.0) >= 0.999 and run["amped"] >= 0.999
    first = _steady_run(job, inputs, 10 ** 9, window)
    lo, hi = 1, 2000
    for _ in range(24):
        if ok(hi):
            break
        lo, hi = hi, hi * 2
    else:
        return None
    while hi - lo > max(1, hi // 100):
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    return dict(full=None if first["has_amp"] else hi, amp=hi if first["has_amp"] else None, icy=None)


def steady_sweet_spot(job, inputs):
    """Chapter Hunt's MP sweet spot: the least Total MP that pays for every cast of the unlimited rotation in steady state (mages: and keeps every attack at / above Element
    Amplification's threshold).  Icy Soul Rock is not evaluated for continuous content."""
    return _steady_sweet_cached(job, tuple((k, inputs.get(k) or 0) for k in STEADY_KEYS))
