"""Companion-only corrections relative to the averaged leader hit unit. Times in ms."""
from .factors import legacy_clamp_enabled


def clock(host):
    return None if legacy_clamp_enabled() else host.get("timeline")


def sharp_eyes(host, skill):
    """Self operation 4 uses pre-buff power once. Child 5 is already in linked_buffs."""
    buff = host.get("linked_buffs", {}).get(skill)
    if not buff or not buff.crit_damage:
        return
    base = host["cd_total"] - buff.crit_damage * buff.uptime
    def bonus(at):
        for start in reversed(buff.starts):
            if at >= start - 300:  # clear previous state at +400
                if start - 100 <= at < start + buff.duration:
                    return .2 * base
                break
        return 0.
    host["sharp_power"] = bonus
