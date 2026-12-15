"""Finite encounters. All internal times and cooldowns are integer milliseconds."""
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .fight import eff_cooldown
from .damage import actions_per_second

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "web/src/lib"
PLAYERS = json.loads((DATA / "playerCasts.json").read_text())
ALLIES = json.loads((DATA / "companionCasts.json").read_text())
FACTORS = json.loads((DATA / "mpFactors.json").read_text())
EFFECTS = {int(k): v for k, v in json.loads((ROOT / "engine/data/timed_effects.json").read_text()).items()}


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


def rotate(actions, end, speed, start=0, capacity=0, recovery=0, interval=1000, bdi=0, initial=None):
    """Priority rotation. A zero capacity means unlimited. Recovery precedes a tied cast."""
    time = start
    mp = capacity if initial is None else min(initial, capacity)
    tick = max(1, interval)
    ready, windows, casts = {}, {}, []
    while time < end:
        if capacity and recovery and time >= tick:
            count = 1 + (time - tick) // interval
            mp = min(capacity, mp + count * recovery)
            tick += count * interval
        wake = end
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
    kit.sort(key=lambda s: not (EFFECTS.get(s["id"], {}).keys() - {"Weakness"}))
    for row in [s for s in kit if not s["basic"]] + ([basic] if basic else []):
        tier = ("", "1st", "2nd", "3rd", "4th")[row["job"]]
        learned = int(inputs.get("timeline_skill_level") or 1)
        learned += int(inputs.get("skill_lvl_all") or 0) + int(inputs.get("skill_lvl_" + tier) or 0)
        cost = row["mp"] if row["fixed"] else row["mp"] * FACTORS[max(0, min(999, learned-1))] // 1000
        cd = 24500 if row["id"] == 53020 and level >= 90 else row["cd"]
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
        self.capacity = inputs.get("timeline_mp") or 0
        self.casts = rotate(self.actions, self.duration, self.speed, capacity=self.capacity,
                            recovery=inputs.get("timeline_recovery") or 0,
                            interval=max(100, round(1000 * (inputs.get("timeline_tick") or 1))), bdi=self.bdi)
        self.effects = {}
        for cast in self.casts:
            if not cast.events:
                continue
            for stat, (amount, length) in EFFECTS.get(cast.skill, {}).items():
                if stat != "Weakness":
                    length = round(length * (1 + self.bdi / 100))
                start = cast.events[0]
                self.effects.setdefault((stat, cast.skill), []).append((start, start + length, amount))

    def active(self, time):
        for (stat, skill), spans in self.effects.items():
            for start, end, value in spans:
                if start <= time < end:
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
