"""Per-skill clock diagnostics for fixed plans. All diagnostics stay outside scoring."""
from collections import Counter
from importlib import import_module
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import CLASSES
from engine.common.finisher_score import _build


def coverage(spans, end):
    total = last = 0
    for start, stop, _ in sorted(spans):
        total += max(0, min(stop, end) - max(start, last))
        last = max(last, stop)
    return total


def metrics(model):
    t = model.content.timeline
    end = min(t.duration, model.event_info["end_ms"])
    casts = Counter(c.skill for c in t.casts if c.start < end)
    events = Counter()
    for c in t.casts:
        events[c.skill] += sum(at < end for at in c.events)
    effects = {f"{skill}.{stat}": 100 * coverage(spans, end) / end
               for (stat, skill), spans in t.effects.items()}
    if hasattr(model, "serpent_scale_avg"):
        effects["AssaultMode"] = 100 * model.uptime
    # Projection builds both hypothetical branches even in single-target content.
    used = {"normal": model.normal_weight > 0, "boss": model.normal_weight < 1}
    rolls = {f"{key}.{branch}": value
             for key, counts in model.event_info.get("expected_procs", {}).items()
             for branch, value in counts.items() if used.get(branch, True)}
    return dict(casts=casts, events=events, uptime_pp=effects, procs=rolls)


def fixture(job, content):
    module = import_module("engine.classes." + job)
    args = dict(module.defaults(content), level=150, attack_speed=57.3,
                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True)
    return module, args


def models(job, content):
    module, args = fixture(job, content)
    return module._Model(args), _build(module, args)


def cutoffs(job, content, pair=None):
    live, tick = pair or models(job, content)
    clocks = (live, tick)
    counts = [metrics(m) for m in clocks]
    for action in live.content.timeline.actions:
        if action.get("basic", not action["cd"]):
            continue
        skill = action["id"]
        casts, events = ([row[kind][skill] for row in counts] for kind in ("casts", "events"))
        if casts[0] == casts[1] and events[0] == events[1]:
            continue
        kind = ("events-only" if casts[0] == casts[1] else
                "casts-only" if events[0] == events[1] else "both")
        margins = []
        for m in clocks:
            clock = m.content.timeline
            end = min(clock.duration, m.event_info["end_ms"])
            margins.append(min((end - c.start for c in clock.casts
                                if c.skill == skill and c.start < end), default="-"))
        yield skill, kind, *casts, *events, *margins


def compare(job, content):
    live, tick = map(metrics, models(job, content))
    for kind, rows in live.items():
        for key in sorted(rows.keys() | tick[kind].keys()):
            a, b = rows.get(key, 0), tick[kind].get(key, 0)
            if abs(b - a) > 1e-6:
                yield kind, key, a, b, b - a


def impacts(job, content):
    """Remove only the surplus start or activation. No replacement attacks."""
    from dataclasses import replace
    from unittest.mock import patch
    from engine.common import timeline

    module, args = fixture(job, content)
    pair = models(job, content)
    live, tick = pair
    for skill, kind, ca, cb, ea, eb, *_ in cutoffs(job, content, pair):
        use_tick = (cb > ca) if ca != cb else (eb > ea)
        baseline = pair[use_tick]
        clock = baseline.content.timeline
        end = min(clock.duration, baseline.event_info["end_ms"])
        assert max(abs(cb - ca), abs(eb - ea)) == 1
        target = next(c for c in reversed(clock.casts) if c.skill == skill and c.start < end)
        assert sum(at < end for at in target.events) == abs(eb - ea)
        original = timeline.rotate_with_potion

        def omit(*a, **kw):
            casts, *rest = original(*a, **kw)
            if a[0] == job and target in casts:
                casts = list(casts)
                index = casts.index(target)
                if ca == cb:
                    casts[index] = replace(target, events=())
                else:
                    casts.pop(index)
            return casts, *rest

        with patch.object(timeline, "rotate_with_potion", omit):
            other = _build(module, args) if use_tick else module._Model(args)
        assert target not in other.content.timeline.casts
        assert other.event_info["end_ms"] == baseline.event_info["end_ms"]
        yield (skill, kind, "tick" if use_tick else "continuous",
               100 * (baseline.total_dps - other.total_dps) / baseline.total_dps,
               100 * (tick.total_dps / live.total_dps - 1))


def contributions(live, tick):
    """Percentage points of continuous DPS, including companion changes."""
    def rows(m):
        return {**{k: m.monster_blend(*v) for k, v in m.event_rows.items()},
                "companion": m.companion_dps}

    a, b = rows(live), rows(tick)
    delta = {k: 100 * (b.get(k, 0) - a.get(k, 0)) / live.total_dps
             for k in sorted(a.keys() | b.keys())}
    assert abs(sum(delta.values()) - 100 * (tick.total_dps / live.total_dps - 1)) < 1e-7
    return sorted(delta.items(), key=lambda item: -abs(item[1]))


def phase_samples(model, key):
    """Scoring timestamps, not damage lines or individual proc rolls."""
    # Projected attacks store only boss timestamps, but expose both masses.
    counts = model.event_info.get("expected_procs", {}).get(key, {})
    if "normal" in counts and "boss" in counts:
        return counts["normal"], counts["boss"]
    split = model.event_info["boss_ms"]
    end = model.event_info["end_ms"]
    samples = model.impact_samples.get(key, ((), None))[0]
    return (sum(at < split for at, _ in samples),
            sum(split <= at < end for at, _ in samples))


def rage_order(content):
    """Compare both registration orders regardless of the encounter default."""
    from functools import partial
    from unittest.mock import patch
    from engine.common import passive

    job = "buccaneer"
    module, args = fixture(job, content)
    live, tick = models(job, content)
    row = "RAGING_SERPENT_ASSAULT"
    for later in (False, True):
        with patch.object(passive, "rage_hits", partial(passive.rage_hits, target_updates_later=later)):
            m = _build(module, args)
        assert tick.event_info["player_events"] == m.event_info["player_events"]
        yield (100 * (m.total_dps / live.total_dps - 1),
               dict(contributions(live, m))[row])


def final_contacts(job, content, skill, key, speed=57.3):
    """Extend only the schedule to expose an event clipped by the fight end."""
    from engine.common.timeline import Timeline
    from engine.common.impact import landed_time, tick_landed_time
    module, args = fixture(job, content)
    args["attack_speed"] = speed
    for tick, model in enumerate((module._Model(args), _build(module, args))):
        end = model.event_info["end_ms"]
        clock = Timeline(job, args, end / 1000 + 3, tick_clock=bool(tick))
        # These two fixed-duration cases have no split or target travel.
        original = model.content.timeline.casts
        assert [(c.skill, c.start) for c in clock.casts if c.start < end] == [
            (c.skill, c.start) for c in original if c.start < end]
        cast = next(c for c in reversed(clock.casts) if c.skill == skill and c.start < end)
        event = cast.events[0]
        hit = (tick_landed_time if tick else landed_time)(key, skill, event, 0, clock.duration)
        assert (hit < end) == any(at == hit for at, _ in model.impact_samples[key][0])
        yield cast.start, event, hit, end - hit


def summary(job):
    """Deduplicate by skill across encounters and by passive across phases."""
    counts, effects, passives = set(), set(), set()
    for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
        for kind, key, *_ in compare(job, content):
            if kind in ("casts", "events"):
                counts.add(key)
            elif kind == "procs":
                passives.add(key.rsplit(".", 1)[0])
            elif kind == "uptime_pp":
                effects.add(key.split(".", 1)[0])
    return counts, effects, passives


def check_closure():
    """Check the frozen boundary cases without importing this code in production."""
    expected = {
        ("buccaneer", "Equipment Dungeon"): ("NAUTILUS_STRIKE", -11.8752),
        ("buccaneer", "Breakthrough"): ("SERPENT_ASSAULT", -5.3615),
        ("buccaneer", "Enhancement Dungeon"): ("SERPENT_ASSAULT", -3.4656),
        ("buccaneer", "World Boss"): ("RAGING_SERPENT_ASSAULT", -3.0524),
        ("paladin", "Breakthrough"): ("BLAST", -4.5070),
        ("corsair", "Breakthrough"): ("RAPID_FIRE", -3.4443),
    }
    found = {}
    checked = 0
    for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
        for job in CLASSES:
            delta = contributions(*models(job, content))
            checked += 1
            gap = sum(v for _, v in delta)
            if abs(gap) >= 3:
                found[job, content] = delta[0][0], round(gap, 4)
    if checked != 64 or found != expected:
        raise AssertionError((checked, found, expected))
    print(f"{checked} fixed plans, {len(found)} documented differences at or above 3%")


if __name__ == "__main__":
    if "--check-closure" in sys.argv:
        check_closure()
        sys.exit()

    if "--summary" in sys.argv:
        print("job", "casts_or_events", "uptime_sources", "passives", sep="\t")
        for job in CLASSES:
            print(job, *(",".join(sorted(map(str, group))) or "-" for group in summary(job)), sep="\t")
        sys.exit()

    if "--final-contacts" in sys.argv:
        print("skill", "speed", "clock", "start", "event", "hit", "ms_left", sep="\t")
        for case in (("fp_mage", "World Boss", 52030, "POISON_BREATH"),
                     ("buccaneer", "Equipment Dungeon", 114030, "NAUTILUS_STRIKE")):
            for speed in (55, 57, 57.3, 58, 60):
                for name, result in zip(("continuous", "tick"), final_contacts(*case, speed)):
                    print(case[-1], speed, name, *result, sep="\t")
        sys.exit()
    if "--phases" in sys.argv:
        print("job", "source", "measure", "live_pack", "live_boss", "tick_pack", "tick_boss",
              "delta_pp", sep="\t")
        for job in CLASSES:
            live, tick = models(job, "Breakthrough")
            for key, delta in contributions(live, tick):
                a, b = phase_samples(live, key), phase_samples(tick, key)
                if a != b:
                    counts = live.event_info.get("expected_procs", {}).get(key, {})
                    measure = "expected" if "normal" in counts and "boss" in counts else "samples"
                    print(job, key, measure, *a, *b, round(delta, 4), sep="\t")
        sys.exit()
    if "--rows" in sys.argv:
        for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
            for job in CLASSES:
                delta = contributions(*models(job, content))
                print(content, job, round(sum(v for _, v in delta), 4),
                      *(f"{k}={v:.4f}" for k, v in delta[:3]), sep="\t")
            print(content, "Buccaneer (total %, Raging Serpent pp), enemy first / hero first",
                  *(tuple(round(v, 4) for v in pair) for pair in rage_order(content)), sep="\t")
        sys.exit()
    if "--impact" in sys.argv:
        print("content", "job", "skill", "difference", "surplus", "isolated_pct",
              "whole_tick_vs_continuous_pct", sep="\t")
        for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
            for job in CLASSES:
                for skill, kind, source, isolated, whole in impacts(job, content):
                    print(content, job, skill, kind, source, round(isolated, 6), round(whole, 6), sep="\t")
        sys.exit()
    if "--cutoffs" in sys.argv:
        print("content", "job", "skill", "difference", "live_casts", "tick_casts",
              "live_events", "tick_events", "live_last_ms_left", "tick_last_ms_left", sep="\t")
        for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
            for job in CLASSES:
                for row in cutoffs(job, content):
                    print(content, job, *row, sep="\t")
        sys.exit()
    print("content", "job", "metric", "source", "live", "tick", "delta", sep="\t")
    for content in ("World Boss", "Enhancement Dungeon", "Breakthrough", "Equipment Dungeon"):
        for job in CLASSES:
            for kind, key, *values in compare(job, content):
                print(content, job, kind, key, *(round(x, 6) for x in values), sep="\t")
