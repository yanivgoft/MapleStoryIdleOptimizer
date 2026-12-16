"""Finite encounters. All internal times and cooldowns are integer milliseconds."""
import json
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from .fight import eff_cooldown
from .factors import SkillLevels
from .damage import actions_per_second

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "web/src/lib"
PLAYERS = json.loads((DATA / "playerCasts.json").read_text())
ALLIES = json.loads((DATA / "companionCasts.json").read_text())
POTIONS = json.loads((ROOT / "engine/data/mp_potion.json").read_text())
FACTORS = json.loads((DATA / "mpFactors.json").read_text())
EFFECTS = {int(k): v for k, v in json.loads((DATA / "timedEffects.json").read_text()).items()}


INFINITY = {44050, 54050, 64050}
MAGE_ATTACK = {41030: 1, 51030: 1, 61030: 1, 42040: 2, 52040: 2, 62030: 2}
START_DELAY = {skill: 200 for skill in (*MAGE_ATTACK, 24050, 32040, 64040)}
START_DELAY.update({skill: 1500 for skill in INFINITY})


@dataclass(frozen=True)
class Cast:
    skill: int
    start: int
    release: int
    events: tuple
    cost: int
    basic: bool


def speed_at(base, windows, time):
    for start, end, bonus in windows:
        if start <= time < end:
            base = 100 * (actions_per_second(base, bonus) - 1)
    return max(0, min(150, base))


SYNC_QUEUE = {14030: 1000, 163040: 300, 815420: 200}


def synced_impact(skill, at, speed, boundaries=()):
    """Integrate queued operation progress across speed changes."""
    from math import ceil
    remaining = SYNC_QUEUE[skill]
    for change in boundaries:
        if change <= at:
            continue
        scale = 1 + speed(at) / 100
        if remaining <= (change - at) * scale:
            break
        remaining -= (change - at) * scale
        at = change
    return at + ceil(remaining / (1 + speed(at) / 100) - 1e-9)


def rotate(actions, end, speed, start=0, capacity=0, recovery=0, interval=1000, bdi=0, initial=None,
           potion=0, threshold=80, uses=None, icy=False, balances=None):
    """Priority rotation. A zero capacity means unlimited. Recovery precedes a tied cast."""
    time = start
    mp = capacity if initial is None else min(initial, capacity)
    if balances is not None:
        balances.append((start, mp))
    ice_tick = 2000 if capacity and icy else end + 1
    interval = max(1, interval)
    tick = interval if capacity and recovery else end + 1
    check = 1000 if capacity and potion else end + 1
    ready, windows, casts = {}, {}, []
    while True:
        # Resource clocks continue independently through animation locks. Recovery
        # precedes potion polling, which precedes casting on an exact tie.
        while min(tick, ice_tick, check) <= min(time, end - 1):
            clock = min(tick, ice_tick, check)
            if clock == tick:
                mp = min(capacity, mp + recovery)
                tick += interval
            elif clock == ice_tick:
                mp = min(capacity, mp + capacity / 100)
                ice_tick += 2000
            elif mp < capacity and 100 * mp <= capacity * threshold:
                restored = min(potion, capacity - mp)
                if uses is not None:
                    uses.append((check, restored))
                mp += restored
                check += 12000
            else:
                check += 1000
            if balances is not None and balances[-1][1] != mp:
                balances.append((clock, mp))
        if time >= end:
            break
        wake = min(end, check, ice_tick)
        for row in actions:
            group = row.get("group", row["id"])
            at = ready.get(group, 0)
            if time < at:
                wake = min(wake, at)
                continue
            cost = row.get("cost", 0)
            if capacity and cost > mp:
                if recovery and cost <= capacity:
                    wake = min(wake, tick)
                continue
            if capacity:
                mp -= cost
                if balances is not None and cost:
                    balances.append((time, mp))
            scale = 1 + speed_at(speed, windows.values(), time) / 100
            release = time + max(1, int(row["duration"] / scale + .5))
            events = tuple(t for offset in row["events"] if (t := time + int(offset / scale + .5)) < end)
            casts.append(Cast(row["id"], time, release, events, cost, not row["cd"]))
            ready[group] = time + row["cd"]
            buff = EFFECTS.get(row["id"], {}).get("AttackSpeed")
            if buff and events:
                windows[group] = (events[0], events[0] + round(buff[1] * (1 + bdi / 100)), buff[0])
            time = release
            break
        else:
            time = wake
    return tuple(casts)


def player_actions(job, inputs):
    level = inputs["level"]
    kit = [s for s in PLAYERS[job] if s["unlock"] <= level and (s["basic"] or not s["optional"])]
    basic = next((s for s in reversed(kit) if s["basic"]), None)
    # Open with self buffs, preserving table order within each priority tier.
    if inputs.get("timeline_mode") != "Table order":
        kit.sort(key=lambda s: not (EFFECTS.get(s["id"], {}).keys() - {"Weakness"}))
    for row in [s for s in kit if not s["basic"]] + ([basic] if basic else []):
        tier = ("", "1st", "2nd", "3rd", "4th")[row["job"]]
        learned = int(inputs.get("timeline_skill_level") or 1)
        learned += int(inputs.get("skill_lvl_all") or 0) + int(inputs.get("skill_lvl_" + tier) or 0)
        cost = row["mp"] if row["fixed"] else row["mp"] * FACTORS[max(0, min(999, learned-1))] // 1000
        cd = 24500 if row["id"] == 53020 and level >= 90 else row["cd"]
        if row["id"] in (41030, 51030, 61030) and level >= 21:
            cd = 21000
        if cd:
            cd = round(1000 * eff_cooldown(cd / 1000, "", 0, inputs.get("skill_cooldown_decrease") or 0))
        yield dict(row, cost=cost, cd=cd)


class Timeline:
    def __init__(self, job, inputs, duration):
        self.job = job
        self.duration = round(duration * 1000)
        self.summon = inputs.get("timeline_summon") or 0
        sens = inputs.get("_sens") or {}
        self.speed = (inputs.get("attack_speed") or 0) + sens.get("attack_speed_extra", 0)
        self.bdi = (inputs.get("buff_duration_increase_pct") or 0) + sens.get("bdi_extra", 0)
        self.actions = tuple(player_actions(job, inputs))
        self.shield_ms = round((inputs.get("timeline_shield") or 0) * 1000)
        self.capacity = inputs.get("timeline_mp") or 0
        level = min(30, max(0, int(inputs.get("timeline_potion") or 0)))
        step = min(9, max(0, int(inputs.get("timeline_step") or 0)))
        amount = POTIONS[level - 1][step] if level else 0
        self.potions = []
        self.balances = []
        from ..artifacts import resolve_slots
        slots = sens["eq"] if "eq" in sens else resolve_slots(inputs.get("artifacts"))
        self.icy = bool(self.capacity and "icy_soul_rock" in slots)
        self.casts = rotate(self.actions, self.duration, self.speed, capacity=self.capacity,
                            icy=self.icy, balances=self.balances if self.icy else None,
                            potion=amount, threshold=80 if inputs.get("timeline_threshold") is None else inputs["timeline_threshold"], uses=self.potions,
                            recovery=inputs.get("timeline_recovery") or 0,
                            interval=max(100, round(1000 * (inputs.get("timeline_tick") or 1))), bdi=self.bdi)
        levels = SkillLevels(inputs["level"], *(inputs.get("skill_lvl_" + tier) or 0
                                                for tier in ("1st", "2nd", "3rd", "4th", "all")))
        self.effect_specs = {}
        self.full_values = {}
        self.infinity_step = levels.coeff_pct(10, 21, True, 4)
        for a in self.actions:
            skill = a["id"]
            for stat, (value, length) in EFFECTS.get(skill, {}).items():
                if skill in MAGE_ATTACK:
                    value = levels.coeff_pct(value * 10, 21, True, MAGE_ATTACK[skill])
                    if MAGE_ATTACK[skill] == 2 and inputs["level"] >= 44:
                        length = 19500
                if skill in INFINITY:
                    value = levels.coeff_pct(150, 21, True, 4)
                    # The class ledger uses a constant average for this ramp.
                    self.full_values[skill] = (levels.coeff_pct(216.67, 21, True, 4)
                                               if job == "fp_mage" else value * 64 / 45)
                else:
                    self.full_values[skill] = value
                self.effect_specs.setdefault(skill, {})[stat] = (value, length)
        self.effects = {}
        for cast in self.casts:
            if not cast.events:
                continue
            for stat, (amount, length) in self.effect_specs.get(cast.skill, {}).items():
                if stat != "Weakness":
                    length = round(length * (1 + self.bdi / 100))
                start = cast.events[0] + START_DELAY.get(cast.skill, 0)
                self.effects.setdefault((stat, cast.skill), []).append((start, start + length, amount))

        self.speed_changes = sorted({time for (stat, _), spans in self.effects.items()
                                     if stat == "AttackSpeed" for start, end, _ in spans for time in (start, end)})
        for (stat, skill), spans in self.effects.items():
            if stat == "Weakness" and skill in SYNC_QUEUE:
                for i, (start, end, value) in enumerate(spans):
                    hit = self.queue_time(skill, start)
                    spans[i] = (hit, hit + end - start, value)

    def queue_time(self, skill, at):
        return synced_impact(skill, at, lambda t: self.snapshot(t)[0], self.speed_changes)

    def active(self, time):
        for (stat, skill), spans in self.effects.items():
            for start, end, value in spans:
                if start <= time < end:
                    if skill in INFINITY:
                        value += self.infinity_step * min(10, (time - start) // 1000)
                    yield stat, skill, value
                    break

    def snapshot(self, time):
        speed, attack, final = self.speed, 0, 1
        for stat, _, value in self.active(time):
            if stat == "AttackSpeed":
                speed = 100 * (actions_per_second(speed, value) - 1)
            elif stat == "Attack":
                attack += value
            elif stat == "FinalDamage":
                final *= 1 + value / 100
        return max(0, min(speed, 150)), attack, final


@lru_cache(maxsize=1024)
def ally_rotation(choice, level, speed, duration):
    kit = [s for s in ALLIES[choice] if s["unlock"] <= level]
    kit.sort(key=lambda s: not s["cd"])
    casts = rotate(kit, duration, speed, start=300)
    return [replace(c, events=tuple(hit for at in c.events
                                    if (hit := synced_impact(c.skill, at, lambda _: speed)) < duration))
            if c.skill in SYNC_QUEUE else c for c in casts]


def schedule_rows(timeline, rows, choice, level, summon, duration, root):
    """The companion table uses slots 10/20/30/40 for basic and actions 1/2/3."""
    speed, _, _ = timeline.snapshot(round(summon * 1000))
    casts = ally_rotation(choice, level, round(speed, 6), round(duration * 1000))
    offsets = {i: [] for i in range(4)}
    for c in casts:
        if c.events:
            offsets[c.skill % 100 // 10 - 1].append(c.events[0] / 1000)
    result = []
    for row in rows:
        key = root(row)
        slot = {"basic": 0, "vortex": 1, "pinpoint": 2, "song": 3}.get(key)
        if key[:2] in ("a1", "a2", "a3"):
            slot = int(key[1])
        if slot is not None and (row["kind"] == "basic" or row["cd"] < 1e9):
            row = dict(row, impacts=offsets[slot])
        result.append(row)
    return result

# Player damage rows driven directly by a cast. Passive triggers retain their class formulas.
SOURCES = {
    12020: "FLASH_SLASH", 13020: "BEAM_BLADE", 13030: "RUSH", 14030: "PUNCTURE PUNCTURE_WOUND",
    14040: "MAGIC_CRASH", 22020: "CLOSE_COMBAT", 23020: "RUSH", 23040: "NOBLE_DEMAND",
    24020: "DIVINE_MARK_MAIN DIVINE_MARK_DETONATION", 24030: "HEAVENS_HAMMER", 24040: "MAGIC_CRASH",
    33020: "RUSH", 34020: "GUNGNIRS_DESCENT", 34040: "MAGIC_CRASH",
    42030: "THUNDER_BOLT", 43020: "GLACIER_WALL", 43030: "THUNDER_SPHERE", 44020: "FREEZING_BREATH",
    44030: "BLIZZARD", 44040: "FROZEN_ORB", 44060: "ELQUINES",
    52030: "POISON_BREATH", 53020: "POISON_MIST_BURST POISON_MIST_DOT", 53030: "CREEPING_TOXIN",
    54030: "METEOR_SHOWER_BURST", 54040: "FLAME_HAZE_BURST FLAME_HAZE_DOT FLAME_HAZE_FOG", 54060: "IFRIT",
    64020: "ANGEL_RAY ANGEL_RAY_BOSS_PROC", 64030: "GENESIS", 64060: "BAHAMUT",
    72020: "COVERING_FIRE", 73030: "PHOENIX", 73040: "ARROW_PLATTER", 74020: "HURRICANE",
    82020: "COVERING_FIRE", 83020: "FROSTPREY", 83030: "BOLT_BURST", 84020: "SNIPE", 84040: "ARROW_ILLUSION",
    92020: "GUST_CHARM", 93020: "TRIPLE_THROW", 93040: "DARK_FLARE", 94020: "QUAD_STAR",
    94030: "SUDDEN_RAID_BURST SUDDEN_RAID_DOT", 103020: "PHASE_DASH", 103040: "DARK_FLARE",
    104020: "ASSASSINATE", 104030: "SUDDEN_RAID_BURST SUDDEN_RAID_DOT",
    113020: "CORKSCREW_BLOW", 114020: "OCTOPUNCH", 114030: "NAUTILUS_STRIKE",
    122020: "SWIFT_FIRE", 122030: "SCURVY_SUMMONS ALL_ABOARD", 123020: "BLACKBOOT_BILL",
    123030: "SIEGE_BOMBER",
    124020: "BRAIN_SCRAMBLER", 124030: "NAUTILUS_STRIKE", 124040: "RAPID_FIRE",
    124050: "BROADSIDE_BURST BROADSIDE_SUSTAINED", 132020: "SHADOW_SPARK SHADOW_SPARK_EXPLOSION",
    134040: "SHADOW_STITCH", 142020: "SPIRALING_VORTEX", 143020: "PINPOINT_PIERCE_ARROW1 PINPOINT_PIERCE_ARROW2",
    144020: "SONG_OF_HEAVEN", 152020: "FLAME_VORTEX", 153020: "FLAME_TEMPEST", 153030: "CINDER_MAELSTROM",
    162030: "COSMIC_MATTER COSMIC_MATTER_BLAST", 163020: "COSMIC_SHOWER", 163030: "SOL_RUSH SOL_RUSH_ENHANCED",
    163040: "TRUE_SIGHT", 164040: "IMPALING_RAYS IMPALING_RAYS_PIERCE", 164070: "COSMIC_BURST",
}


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
                    yield dict(e, t0=c.events[0] / 1000, cd=1e9)


def snapshot_multiplier(timeline, at, original, charm, extra):
    """Remove expired known buffs from the class's full-buff snapshot. Keep passive and artifact fields."""
    active = {skill: value for _, skill, value in timeline.active(at)}
    divisor = 1
    for row in timeline.actions:
        skill = row["id"]
        if skill in INFINITY:
            divisor *= (100 + timeline.full_values[skill]) / (100 + active.get(skill, 0))
            continue
        if skill in active:
            continue
        effects = EFFECTS.get(skill, {})
        if "Attack" in effects:
            extra -= timeline.full_values[skill]
        if "FinalDamage" in effects and skill != 134030:
            divisor *= 1 + effects["FinalDamage"][0] / 100
    return original(charm, extra) / divisor
