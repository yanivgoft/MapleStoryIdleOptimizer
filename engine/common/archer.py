"""Bowmaster direct hits, timed quiver shots and their passive children."""
from .impact import retained
from ..data import timeline_rules

from collections import defaultdict

from .damage import q_roll
from .impact import landed_time
from .passive import activations


def quiver(t, end):
    # 72030 is an OnTimer with no immediate trigger. Re-evaluate haste
    # when scheduling each next shot, not in the middle of its timer.
    at = 0
    while at < end:
        speed = t.snapshot(at)[0]
        at += round(1000 - 400 * speed / 150)
        if at >= end:
            break
        gap = t.motion.distance(at) if t.motion else 0
        yield at, at + int(gap / 10)


def bow_hits(model, t, ticks, split, end):
    rows = defaultdict(list)
    attacks = [(at, model.skills["PHOENIX"]["targets"]) for at in ticks["PHOENIX"]]
    for c in t.casts:
        key = "ARROW_STREAM" if c.basic else timeline_rules.ARROW_TRIGGERS.get(c.skill)
        if key:
            for event in c.events:
                at = landed_time(key, c.skill, event, split, end, t.motion)
                if at is not None:
                    attacks.append((at, model.bow_basic_targets if c.basic else model.skills[key]["targets"]))
    attacks.sort()
    arrows = list(quiver(t, end))
    for normal in (False, True):
        def include(at):
            return at < end and (not split or (at < split) == normal)

        def targets(n, at):
            return model.fight.cap_targets(n) if at < split or normal else 1

        # 73041 and 72030 deal Dot damage. Only 70275 opts into Quiver hits.
        for release, hit in arrows:
            if release < split <= hit or not retained(t.motion, release, hit):
                continue
            if include(hit):
                rows["QUIVER_CARTRIDGE", normal].append((hit, 1.))
            if include(hit + 300) and not hit < split <= hit + 300 and retained(t.motion, release, hit + 300):
                rows["ENCHANTED_QUIVER_DRAIN", normal].append((hit + 300, .3))
        direct = [(at, targets(n, at)) for at, n in attacks]
        if "FLASH_MIRAGE" in model.bow_rates:
            rules = model.skills["FLASH_MIRAGE"]
            attempts = ((at, q_roll(.2 * (1 + t.snapshot(at)[0] / 100), n)) for at, n in direct)
            for at, mass in activations(attempts, round(rules["cooldown"] * 1000)):
                if not mass:
                    continue
                count = max(1, targets(rules["targets"], at))
                # 73020 primary and ExcludeTarget area have separate delays.
                if include(at + 500) and not at < split <= at + 500:
                    rows["FLASH_MIRAGE", normal].append((at + 500, mass / count))
                    rows["FINAL_ATTACK_BOW", normal].append((at + 500, mass * .25))
                if count > 1:
                    gap = t.motion.distance(at + 100) if t.motion else 0
                    hit = at + 600 + int(gap / 10)
                    if include(hit) and not at < split <= hit:
                        rows["FLASH_MIRAGE", normal].append((hit, mass * (count - 1) / count))
                        rows["FINAL_ATTACK_BOW", normal].append((hit, mass * .25 * (count - 1)))
        rows["FINAL_ATTACK_BOW", normal].extend((at, .25 * n) for at, n in direct if include(at))
    return rows
