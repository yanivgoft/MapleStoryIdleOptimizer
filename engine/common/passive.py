"""Expected successful activations on a discrete attack timeline."""
from ..data import timeline_rules as rules

from collections import deque

from .damage import q_roll
from .skill_clock import active_delay
from .impact import landed_time, boss_followup, retained


def contact_reader(observed):
    """Read each source operation once per passive, including zero-victim misses."""
    indices = {}

    def read(at, key, fallback):
        pair = at, key
        counts = observed.get(pair)
        if counts is None:
            return fallback
        if isinstance(counts, int):
            return counts
        index = indices.get(pair, 0)
        indices[pair] = index + 1
        return counts[index] if index < len(counts) else 0

    return read


def activations(attempts, cooldown):
    active = deque()
    blocked = 0.0
    for at, chance in attempts:  # chronological, including simultaneous rolls
        while active and active[0][0] <= at:
            blocked -= active.popleft()[1]
        # Successes inside one cooldown are mutually exclusive.
        success = chance * max(0, min(1, 1 - blocked))
        active.append((at + cooldown, success))
        blocked += success
        yield at, success


def meteor(model, actions, events, split, base, end, weight, *, ticks, direct_hit=landed_time, boss_samples=None, arrivals=None, pack=None, triggers=None):
    data = model.DATA
    chance = data.METEOR_PROC_CHANCE / 100
    return final_attack(actions, events, split, base, end, weight,
                        ["BASIC_ATTACK", *data.TRIGGERS_METEOR, "IFRIT"],
                        lambda key, branch: model.q_roll(chance, key, branch),
                        model.meteor_proc_rate, round(1000 * data.METEOR_PROC_ICD),
                        "METEOR_PROC", rules.METEOR_PROC, boss_samples=boss_samples, arrivals=arrivals, pack=pack, triggers=triggers,
                        # 54061 is ordinary damage. Use queued arrivals, never the summon cast.
                        direct_hit=direct_hit, contacts_by_source={"IFRIT": ticks.get("IFRIT", ())},
                        motion=getattr(getattr(getattr(model, "content", None), "timeline", None), "motion", None))


def final_attack(actions, events, split, base, end, weight, sources, probability,
                 rates, cooldown, row, skill, octopunch_boss=False, boss_samples=None, arrivals=None, motion=None, eligible=None, pack=None, triggers=None, contacts_by_source=None, direct_hit=landed_time, target_updates_later=False):
    """Replace the class rate while retaining its per-hit damage and target cap."""
    def contacts(key):
        if contacts_by_source is not None and key in contacts_by_source:
            yield from contacts_by_source[key]
            return
        skill_id = actions[key]["id"]
        for event in events[skill_id]:
            at = direct_hit(key, skill_id, event, split, end, motion)
            if at is not None:
                yield at

    hits = sorted((at, key) for key in sources if key in actions for at in contacts(key)
                  if eligible is None or eligible(at))
    scales, counts = [], {}
    # Without a wave transition the same launches are evaluated against
    # two target counts. Only probabilities and rates differ by branch.
    shared = not split and not octopunch_boss
    if shared:
        launches = [(at, key, landed_time(row, skill, at, split, end, motion))
                    for at, key in hits if at < end]
        factors = None
    for branch in ("boss", "normal"):
        # Carry the same cooldown across the wave transition. Without a
        # transition the ledger evaluates two independent target scenarios.
        candidates = hits
        if octopunch_boss and branch == "boss":
            # The second operation gets its own first-hit check, with the same ICD.
            extra = [(follow, key) for at, key in hits
                     if (follow := boss_followup(actions[key]["id"], at, split, end, target_updates_later)) is not None]
            candidates = sorted(hits + extra)
        if shared:
            chances = {key: probability(key, branch) for key in dict.fromkeys(k for _, k, _ in launches)}
            rolls = activations(((at, chances[key]) for at, key, _ in launches), cooldown)
            # A missed projectile still consumed its roll and cooldown.
            samples = [(hit, p) for (_, _, hit), (_, p) in zip(launches, rolls) if hit is not None]
        else:
            attempts = ((at, probability(key, "normal" if at < split else branch))
                        for at, key in candidates if at < end and (branch == "boss" or not split or at < split))
            rolls = activations(attempts, cooldown)
            samples = [(hit, p) for at, p in rolls if branch == "normal" or at >= split
                       if (hit := landed_time(row, skill, at, split, end, motion)) is not None]
        if arrivals is not None:
            arrivals[branch] = samples
        counts[branch] = sum(p for _, p in samples)
        duration = base - split if branch == "boss" else (split or base)
        expected = rates[branch] * duration / 1000
        if shared and expected:
            if factors is None:
                factors = [weight(at) for at, _ in samples]
            weighted = [(at, p * factor) for (at, p), factor in zip(samples, factors)]
        else:
            weighted = [(at, p * weight(at)) for at, p in samples] if expected else []
        if pack is not None and branch == "normal":
            pack.extend(weighted)
            if triggers is not None and expected:
                for at, key in candidates:
                    if at < split:
                        hit = landed_time(row, skill, at, split, end, motion)
                        triggers.append((at, key, probability(key, "boss"), cooldown,
                                         hit, weight(hit) if hit is not None else 0, skill))
        if boss_samples is not None and branch == "boss":
            boss_samples.extend(weighted)
        scales.append(sum(w for _, w in weighted) / expected if expected else 0)
    return (*scales, counts)


def targeted_passive(row, skill, targets, cap, chance, icd, boss_rate, normal_rate, octopunch_boss=False):
    def roll(source, branch):
        return q_roll(chance, min(targets[source], cap) if branch == "normal" else 1)
    return dict(row=row, skill=skill, cooldown=round(1000 * icd),
                sources=targets, probability=roll, octopunch_boss=octopunch_boss, rates=dict(boss=boss_rate, normal=normal_rate))


def trifling_hits(t, split, end, cooldown):
    """142050 queues a self cast. Its child selects the target at release."""
    ready = 0
    for cast in t.casts:
        if cast.basic or cast.start < ready:
            continue
        ready = cast.start + cooldown
        release = cast.start + active_delay(500, getattr(t, "tick_clock", False))
        if release >= end:
            break
        at = landed_time("TRIFLING_WIND", rules.TRIFLING_WIND, release, split, end, t.motion)
        if at is not None:
            yield at


def storm_hits(starts, attacks, rules, cooldown):
    """Condition the inner ICD on a successful storm, then mix the outcomes."""
    duration = round(1000 * rules["duration"])
    for start, mass in activations(((t, rules["trigger_chance"]) for t in starts), cooldown):
        if not mass:
            continue
        rolls = ((at, chance) for at, chance in attacks if start <= at < start + duration)
        for at, p in activations(rolls, round(1000 * rules["icd"])):
            if p:
                yield at, mass * p


def storm_bringer(model, t, split, base, end, weight, samples, pack=None, contacts=None):
    read = contact_reader(contacts)
    chance, cooldown, targets, basic = model.storm_roll
    from ..data.timeline_rules import SOURCES
    attacks = []
    starts = []
    for c in t.casts:
        if not c.basic:
            starts.append(c.start)
        key = SOURCES.get(c.skill, "BASIC").split()[0]
        if not c.basic and key not in targets:
            continue
        for event in c.events:
            for source in ((key, "PINPOINT_PIERCE_ARROW2") if c.skill == rules.PINPOINT else (key,)):
                at = landed_time(source, c.skill, event, split, end, t.motion)
                if at is not None:
                    n = basic if c.basic else targets[key]
                    if contacts is not None and at < split:
                        name = model.DATA.DPS_ROW_ORDER[0] if c.basic else source
                        n = read(at, name, n)
                    attacks.append((at, n))
    attacks.sort(key=lambda hit: hit[0])  # Preserve source order on ties.
    scales, counts = [], {}
    for branch in ("boss", "normal"):
        attempts = [(at, q_roll(chance, n) if branch == "normal" or at < split else chance)
                    for at, n in attacks]
        rolls = storm_hits(starts, attempts, model.DATA.STORM_BRINGER_RULES, cooldown)
        hits = sorted((hit, p) for at, p in rolls
                      if (hit := landed_time("STORM_BRINGER", rules.STORM_BRINGER, at, split, end, t.motion)) is not None
                      and (not split or (hit >= split) == (branch == "boss")))
        counts[branch] = sum(p for _, p in hits)
        weighted = [(at, p * weight(at)) for at, p in hits]
        if branch == "boss":
            samples.extend(weighted)
        elif pack is not None:
            pack.extend(weighted)
        duration = (base - split) if branch == "boss" else (split or base)
        expected = model.sb_rate[branch] * duration / 1000
        scales.append(sum(w for _, w in weighted) / expected if expected else 0.)
    return (*scales, counts)


ORBITAL_START_MS = 1200
ORBITAL_PERIOD_MS = 30000


def orbital_window(at, duration):
    """152080 fires immediately, then every 30 s. Grant after queue + reserve."""
    return at >= ORBITAL_START_MS and (at - ORBITAL_START_MS) % ORBITAL_PERIOD_MS < duration


def bat_contacts(model, t, split, end, contacts=None):
    """Time the first bat contact. The ledger includes subsequent bounces."""
    from .impact import cosmic_contact
    read = contact_reader(contacts)
    chance, basic_targets, cooldown = model.bat_roll
    sources = {rules.SPARK: ("SHADOW_SPARK", "SHADOW_SPARK_EXPLOSION"),
               rules.STITCH: ("SHADOW_STITCH",)}
    attacks, omen = [], []
    for c in t.casts:
        for event in c.events:
            if c.skill == rules.OMEN and model.omen_clock:
                interval, burst = model.omen_clock
                omen.extend(range(event + interval, event + 5001, interval))
                omen.extend(event + i * 100 for i in range(burst))
            for key in (("QUINTUPLE_STAR",) if c.basic else sources.get(c.skill, ())):
                at = landed_time(key, c.skill, event, split, end, t.motion)
                if at is not None:
                    n = basic_targets if c.basic else model.DATA.DAMAGE_SKILLS[key]["targets"]
                    n = model.fight.cap_targets(n)
                    if contacts is not None and at < split:
                        n = read(at, key, n)
                    attacks.append((at, n))
    attacks.sort(key=lambda hit: hit[0])  # Preserve source order on ties.
    result = {}
    for branch in ("boss", "normal"):
        rolls = ((at, q_roll(chance, n) if at < split or branch == "normal" else chance)
                 for at, n in attacks)
        launches = [(at + 1000, p) for at, p in activations(rolls, cooldown) if p]
        launches.extend((at, 1.) for at in omen)
        hits = []
        for at, mass in launches:
            if at >= end:
                continue
            hit = cosmic_contact(t.motion, at, 6500, 99999999) if t.motion else at
            if hit is not None and hit < end and (not split or (branch == "boss") == (hit >= split)):
                hits.append((hit, mass))
        result[branch] = sorted(hits)
    return result


def judgments(t, end):
    """24070 counts activated basics, not lines. 24071 reserves 200 ms."""
    starts, hits = [], []
    for cast in [c for c in t.casts if c.basic][9::10]:
        start = cast.start + active_delay(500, getattr(t, "tick_clock", False))
        if start >= end:
            break
        starts.append(start)
        speed = t.snapshot(start)[0]
        fire = start + round(1000 - 400 * speed / 150)
        # Skill 24071 reserves one enemy for 200 ms. A new target
        # cannot inherit that damage or cancel the earlier buff grant.
        if (fire + 200 < end and not fire < getattr(t.motion, "split", 0) <= fire + 200
                and retained(t.motion, fire, fire + 200)):
            hits.append(fire + 200)
    return starts, hits


def rage_hits(clock, level, split, end, *, target_updates_later=None):
    """One two-line Rage hit per funded activation, independent of boss follow-up lines."""
    from ..data import buccaneer as data
    if target_updates_later is None:
        target_updates_later = getattr(clock, "target_updates_later", False)
    tick = getattr(clock, "tick_clock", False)
    reserve = active_delay(data.RAGE_RESERVE_MS, tick and target_updates_later)
    hits = []
    for cast in clock.casts:
        if cast.skill != data.RAGE_TRIGGER:
            continue
        release = cast.start + active_delay(data.RAGE_QUEUE_MS, tick)
        hit = release + reserve
        if hit < end and not release < split <= hit:
            hits.append(hit)
    return (), tuple(hits)


def serpent_windows(clock, level, split, end, duration, boss_factor):
    """SerpentMark overrides itself on the same target. It cannot follow a phase change."""
    _, arrivals = rage_hits(clock, level, split, end)
    spans = []
    for at in arrivals:
        stop = min(split, at + duration) if at < split else min(end, at + round(duration * boss_factor))
        if spans and at < spans[-1][1]:
            spans[-1] = (spans[-1][0], max(stop, spans[-1][1]))
        elif at < stop:
            spans.append((at, stop))
    return tuple(spans)

def revised_hits(model, contacts):
    """Reprice conditional normal branches using prior replay contact counts."""
    from .feather import feather
    t = model.content.timeline
    split = t.motion.split
    base = round(model.fight_duration * 1000)
    end = model.event_info["end_ms"]
    bats = None
    for key, (ticks, weights) in model.pack_conditional.items():
        def weight(at):
            return weights.get(at, 1.)
        pack = []
        if key == "TRIUMPH_FEATHER":
            feather(model, t, ticks, split, base, end, weight, [], pack, contacts)
        elif key == "STORM_BRINGER":
            storm_bringer(model, t, split, base, end, weight, [], pack, contacts)
        else:
            if bats is None:
                bats = bat_contacts(model, t, split, end, contacts)["normal"]
            pack = [(at, p * weight(at)) for at, p in bats]
        yield key, pack


def counter_rate(model, chance, cooldown):
    """Expected counters/s when only an incoming contact rate is available."""
    from math import exp, fsum
    from .factors import legacy_clamp_enabled
    rate = model.incoming_hit_rate * chance
    if legacy_clamp_enabled() or not rate:
        return rate
    if (model.content.timeline is not None and model.boss_plan
            and model.raw_inputs.get("incoming_hit_rate") is None
            and not model.content.boss_appear):
        # event_damage prices the individual landed contacts and their lock.
        return rate
    duration = model.fight_duration
    if duration <= 0:
        return rate / (1 + rate * cooldown)
    # Approximate unknown contacts by a Poisson process. The nth success
    # has n waiting times plus n-1 fixed locks. Sum its CDF over possible n.
    expected = 0.
    for n in range(1, int(duration / cooldown) + 2):
        x = rate * (duration - (n - 1) * cooldown)
        if x <= 0:
            break
        terms = [exp(-x)]
        for i in range(1, n):
            terms.append(terms[-1] * x / i)
        expected += max(0., 1 - fsum(terms))
    return expected / duration
