"""Persistent player effects. All times are battle milliseconds."""
from collections import defaultdict


def periodic_hits(start, interval, duration, end, delay=0):
    """First tick after a complete interval. Queued damage may outlive its source."""
    for fire in range(start + interval, start + duration + 1, interval):
        hit = fire + delay
        if hit >= end:
            break
        yield hit


def persistent_hits(model, actions, events, split, end):
    """Group casts by projectile ID before trimming the oldest active instance."""
    groups = defaultdict(list)
    for key in getattr(model, "periodic_counts", {}):
        if key in actions:
            group = "mist" if key in ("POISON_MIST_DOT", "FLAME_HAZE_FOG") else key
            groups[group].extend((at, key) for at in events[actions[key]["id"]])
    result = defaultdict(list)
    for group, launches in groups.items():
        launches.sort()
        cap = 2 if group == "mist" and model.unlocked("FLAME_HAZE_FOG") else 1
        for i, (start, key) in enumerate(launches):
            skill = model.skills[key]
            interval = round(skill["icd"] * 1000)
            duration = round(skill["window"] * 1000)
            if key == "FLAME_HAZE_DOT":
                # 54041 selects the duration by target at contact.
                duration = 10000 if start < split or model.monster_type == "normal" else 20000
                if start < split:
                    duration = min(duration, split - start - 1)
            if i + cap < len(launches):
                duration = min(duration, launches[i + cap][0] - start - 1)
            delay = 1000 if key == "IFRIT" else 0
            for hit in periodic_hits(start, interval, duration, end, delay):
                if delay and hit - delay < split <= hit:
                    continue
                result[key].append(hit)
    return result
