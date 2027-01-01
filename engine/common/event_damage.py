"""Project the class damage ledger onto funded casts. Passive rows retain expected values."""
from collections import defaultdict
from bisect import bisect_right

from . import content, companion
from .world_boss import Golem, half_hp_clock
from .timed_artifacts import Candle, CriticalWindows, HornFlute, timer_factor
from .poison import ElementalReset, Poison
from .persistent import fire_hits, ignite, ignite_clock, persistent_hits
from .lava import Lava
from .peach import encounter, encounter_key, boss_mitigation, equipped_peach, equipped_silver, opportunities
from .passive import final_attack, meteor
from ..data.fp_mage import MIST_ERUPTION as MIST
from .impact import landed_time, contact_clock, boss_followup, PER_METRE, TARGET_BOUND
from ..data.timeline_rules import SPARK_EXPLOSION, HIT_EFFECTS, WEAKNESS_STACKS, WEAKNESS_PARENTS
from .movement import estimate
from .timeline import SYNC_QUEUE, SOURCES, rotate, ally_rotation, order_of


TRAVEL_EFFECTS = HIT_EFFECTS.keys() & PER_METRE.keys()


def stacked_weakness(arrivals, split, length, amount, cap):
    """Refresh on contact, without carrying normal stacks to the boss."""
    spans = []
    count = 0
    for at in sorted(arrivals):
        if spans and at < spans[-1][1] and not spans[-1][0] < split <= at:
            start, _, value = spans[-1]
            spans[-1] = (start, at, value)
            count = min(cap, count + 1)
        else:
            count = 1
        spans.append((at, min(at + length, split) if at < split else at + length, count * amount))
    return spans


def before_weakness(t, at, skill, split):
    """Only the generating hit sees its own Weakness before the child runs."""
    effects = [(stat, v) for stat, source, v in t.active(at)
               if stat != "Weakness" or source != skill]
    for start, stop, value in t.effects.get(("Weakness", skill), ()):
        if start >= at:
            break
        # A stack refresh cuts the preceding span short. A natural expiry
        # or a phase boundary at this instant must not revive that stack.
        if at < stop or (at == stop and at != split and skill in WEAKNESS_STACKS
                         and at - start < t.effect_specs[skill]["Weakness"][1]):
            effects.append(("Weakness", value))
            break
    return effects


def modifier(effects):
    attack = weakness = 0
    final = 1
    for stat, value in effects:
        if stat == "Attack":
            attack += value
        elif stat == "FinalDamage":
            final *= 1 + value / 100
        elif stat == "Weakness":
            weakness += value
    return (1 + attack / 100) * (1 + weakness / 100) * final


def expected_effects(t, end, stack_baseline=0.):
    # Class hit values already contain average buffs. Replace their estimated
    # contribution with the state at the impact rather than applying them twice.
    for a in t.actions:
        if not a["cd"]:
            continue
        for stat, (value, duration) in t.effect_specs.get(a["id"], {}).items():
            if stat == "Weakness" and a["id"] in WEAKNESS_STACKS:
                yield stat, stack_baseline
                continue
            value = t.full_values[a["id"]]
            if stat != "Weakness":
                duration *= 1 + t.bdi / 100
            uptime = sum(min(duration, end - start, a["cd"]) for start in range(0, end, a["cd"])) / end
            yield stat, value * uptime


def boss_followup_share(data, key):
    """Extra boss-only lines of a skill as a share of its ordinary lines: ``hits=("boss", n_boss, n_other)`` in the class data -> (n_boss - n_other) / n_other, else 0."""
    hits = getattr(data, "DAMAGE_SKILLS", {}).get(key, {}).get("hits")
    if isinstance(hits, tuple) and hits and hits[0] == "boss" and hits[2]:
        return (hits[1] - hits[2]) / hits[2]
    return 0.0


def project(model, inputs):
    t = model.content.timeline
    direct_hit = contact_clock(t)
    cr = model.companion_result or {}
    base = round(1000 * model.fight_duration)
    end = base + round(1000 * cr.get("E", 0))
    split = round(1000 * model.content.boss_appear)
    windows = content.ko_windows(model.fight_duration, inputs.get("first_down")).get(model.content_type, [])
    if inputs.get("first_down") and model.content_type in ("World Boss", "Enhancement Dungeon") and not windows:
        model.notes.append(f"First boss knockdown at {inputs['first_down']:g} s is not before the fight ends ({model.fight_duration:g} s): no knockdown is scored.")
    status = model.status_effect_damage / 100
    down_ms = tuple((a * 1000, b * 1000) for a, b in windows)
    down_bonus = content.down_multiplier(model.content_type) * (1 + status) if windows else 1.
    stuns = [(actor, round(at * 1000), round(length * 1000), chance)
             for actor, at, length, chance in cr.get("stun_events", ())]
    residual = max(0, cr.get("E", 0) * 1000 - sum(length * chance for _, _, length, chance in stuns))
    periodic = min(1, residual / max(1, end - split))
    # Breakthrough's normal-monster phase: the stuns that land there are discrete windows too (owner, 2026-12-17: a Meteor cast after the opening Maelstrom takes its Status Effect Damage);
    # what the phase's stunned share (stf_n) holds beyond them (periodic stuns) stays an average over the phase
    # Breakthrough's / Hero Dungeon's normal-monster phase / a PvP duel (single target): the stun windows are discrete there too (``pack_stun_events`` of the companion model)
    pack_stuns = [(actor, round(at * 1000), round(length * 1000), chance) for actor, at, length, chance in cr.get("pack_stun_events", ())] if (model.content_type in ("Breakthrough", "Hero Dungeon") and split) or model.monster_type == "pvp" else []
    packs = [(start, length, chance) for _, start, length, chance in pack_stuns]
    pack_share = model.stf_b if model.monster_type == "pvp" else model.stf_n                  # (the share of the phase the stunned fraction covers: what the windows leave over is periodic stuns)
    pack_residual = min(1, max(0, pack_share * (split or end) - sum(length * chance for _, length, chance in packs)) / (split or end)) if packs else 0.0
    pre = model.art_pre
    timed_crit = t.icy or {"rainbow_snail_shell", "ring_of_cycles"}.intersection(model.art_effects.equipped)
    critical = CriticalWindows(model, inputs, end) if timed_crit else None
    timers = pre.charm_val or pre.hex_v or pre.music_box
    horn = HornFlute(model, cr, end) if model.art_effects.horn_full else None
    candle = Candle(model) if "candle" in model.art_effects.equipped else None
    t.motion = estimate(model.content, t.actions, split, stuns, pack_stuns)
    if t.motion:
        t.motion = t.motion.with_casts(t.casts)
    # Rebuild from releases after resolving travel and target retention.
    for skill in TRAVEL_EFFECTS:
        if skill not in t.effect_specs:
            continue
        value, length = t.effect_specs[skill]["Weakness"]
        key = HIT_EFFECTS[skill][1] or SOURCES[skill]
        arrivals = [at for c in t.casts if c.skill == skill for event in c.events
                    if (at := direct_hit(key, skill, event, split, end, t.motion)) is not None]
        cap = WEAKNESS_STACKS.get(skill)
        t.effects["Weakness", skill] = (stacked_weakness(arrivals, split, length, value, cap)
                                       if cap else [(at, at + length, value) for at in arrivals])
    if split:
        # A debuff on a normal target cannot transfer to the newly spawned boss.
        for (stat, _), spans in t.effects.items():
            if stat == "Weakness":
                for index, (start, stop, amount) in enumerate(spans):
                    if start < split < stop:
                        spans[index] = (start, split, amount)
    peach = equipped_peach(model, split, end)
    # content without a boss buff record (early chapters) silently keeps the averaged Peach / Silver estimate (owner 2026-12-16: nobody optimises there)
    silver = equipped_silver(model, peach, split, end)
    mitigation = boss_mitigation(model, peach, split, end)
    reset = None
    if hasattr(model, "ed_pct") and getattr(model.DATA, "ELEMENTAL_RESET", False):
        reset = ElementalReset(model, opportunities(t, 0, end), split)
    golem = Golem(model, peach, end, silver, reset) if model.content_type == "World Boss" else None
    baseline = list(expected_effects(t, base, getattr(model, "stack_baseline", 0.)))
    if peach:
        baseline.append(("Weakness", peach.baseline))
    if silver:
        baseline.append(("Weakness", model.art_effects.rows["silver_enemy_dmg_taken"]))
    if reset:
        baseline.append(("Weakness", reset.amount))
    norm = modifier(baseline)
    events = defaultdict(list)
    variants = defaultdict(list)
    counts = defaultdict(int)
    costs = 0
    for c in t.casts:
        if c.start >= end:
            break
        costs += c.cost
        counts[c.skill] += 1
        for at in c.events:
            if at >= end:
                break
            events[c.skill].append(at)
            if c.variant:
                variants[c.variant].append(at)

    # Element Amplification: its Final Damage (counted in the averaged model) only applies while the MP at that moment is at / above its threshold
    amp_rule = t.amp if t.capacity else None
    amp_times = [b[0] for b in t.balances]

    def amp_factor(at):
        mp = t.balances[bisect_right(amp_times, at) - 1][1] if amp_times and amp_times[0] <= at else t.capacity
        return 1.0 if 100 * mp >= amp_rule[0] * t.capacity else 1 / (1 + amp_rule[2] / 100)

    timed_taken = getattr(model, "timed_taken", None)
    timed_factor = getattr(model, "timed_factor", None)
    # Hero and Dark Knight share a row name but have distinct source IDs.
    parents = {WEAKNESS_PARENTS[s]: s for s in t.effect_specs if s in WEAKNESS_PARENTS}
    lane_weights = None

    def impact_weight(at, *, drain=False, mist_boss=None):
        parent = parents.get(key)
        effects = (before_weakness(t, at, parent, split) if parent is not None
                   else [(k, v) for k, _, v in t.active(at)])
        skill_weakness = (lava is not None or lane_weights is not None) and any(
            k == "Weakness" and v for k, v in effects)
        if lane_weights is not None and at < split:
            skill_end = len(effects)
        if peach:
            effects.append(("Weakness", peach.regular(at) if golem else peach.value(at)))
        if silver:
            effects.append(("Weakness", silver(at)))
        if reset:
            effects.append(("Weakness", reset.value(at)))
        if lane_weights is not None and at < split and (skill_weakness or len(effects) > skill_end):
            other = sum(v for _, v in effects[skill_end:])
            skill_bonus = sum(v for k, v in effects[:skill_end] if k == "Weakness")
            lane_weights[key, at] = (100 + other, 100 + other + skill_bonus)
        weight = modifier(effects) / norm
        if timed_factor:
            weight *= timed_factor(at)
        if amp_rule:
            weight *= amp_factor(at)
        if timers:
            weight *= timer_factor(pre, at, sum(v for k, v in effects if k == "Attack"))
        if poison and not drain:
            weight *= poison.factor(at)
        boss = at >= split if mist_boss is None else mist_boss
        if timed_taken:
            spans, amount, mean = timed_taken
            # The parent hit precedes its debuff. Replace only the mean
            # already present in this branch, preserving other damage terms.
            marked = any(start < at < stop for start, stop in spans)
            skill_weakness |= marked
            if model.monster_type == "pvp":
                weight *= 1 + amount * marked / 100
            else:
                boss_branch = boss and model.monster_type != "normal"
                bonus = (model.boss_damage + model.art_boss_damage if boss_branch
                         else model.normal_damage + model.art_normal_damage)
                weight *= 1 + (amount * marked - mean) / (100 + bonus + model.monster_dmg_bonus)
        if critical:
            weight *= critical.factor(at, boss and model.monster_type != "normal", mist_boss is None and key == basic)
        if horn:
            weight *= horn.factor(at)
        if candle:
            bucket = candle_bucket if mist_boss is None else candle.boss_bucket(model, MIST["row"])
            weight *= candle.factor(at, bucket if boss else None)
        if boss and lava:
            weight *= lava.factor(at, sum(v for k, v in effects if k == "Weakness"), skill_weakness, drain)
        elif boss and mitigation:
            weight *= mitigation(at, sum(v for k, v in effects if k == "Weakness"))
        if mist_boss is not False:
            for start, stop in down_ms:
                if start <= at < stop:
                    return weight * down_bonus
        if boss and model.content_type == "Breakthrough":
            unaffected = 1 - periodic
            for _, start, length, chance in stuns:
                if start < at < start + length:
                    unaffected *= 1 - chance
            weight *= 1 + status * (1 - unaffected)
        elif packs and (not boss or model.monster_type == "pvp"):
            unaffected = 1 - pack_residual
            for start, length, chance in packs:
                if start < at < start + length:
                    unaffected *= 1 - chance
            weight *= 1 + status * (1 - unaffected)
        elif not windows:
            weight *= 1 + status * (model.stf_b if boss else model.stf_n)
        return weight


    def weight_of(at, row):
        """``impact_weight`` of a damage row at ``at`` (the placement search probes the model's own scoring at other times)."""
        nonlocal key, candle_bucket
        key = row
        candle_bucket = candle.boss_bucket(model, row) if candle else None
        return impact_weight(at)

    # Scale only triggered rows by the funded share of offensive activations.
    def attacks(casts):
        return sum(1 for c in casts if c.events and c.events[0] < end and (c.basic or c.skill in SOURCES))

    funded = 1
    if t.capacity:
        reference = rotate(t.actions, end, t.speed, bdi=t.bdi, bishop=t.bishop, haste=t.haste, tick_clock=t.tick_clock)
        funded = min(1, attacks(t.casts) / max(1, attacks(reference)))

    basic = model.DATA.DPS_ROW_ORDER[0]
    actions = {key: a for a in t.actions for key in ([basic] if a["basic"] else SOURCES.get(a["id"], "").split())}
    ticks = persistent_hits(model, actions, events, split, end)
    poison = None
    walls, random_fire = {}, defaultdict(list)
    has_ignite = hasattr(model, "ignite_ticks_per_s") and model.unlocked("IGNITE")
    if has_ignite or hasattr(model, "drain_rate"):
        # Ignite and Creeping Toxin see the same ordinary fire contacts.
        # Only Toxin also listens for fire damage flagged as Dot.
        contacts = fire_hits(actions, events, ticks, split, end, t.motion, direct_hit=direct_hit)
        if has_ignite:
            walls, random_fire = ignite_clock(model, contacts, split, end)
    if hasattr(model, "drain_rate"):
        fire = [at for at, _ in contacts]
        fire.extend(ticks.get("FLAME_HAZE_DOT", ()))
        if model.unlocked("METEOR_PROC"):
            arrivals = {}
            meteor(model, actions, events, split, base, end, lambda at: 1., ticks=ticks, arrivals=arrivals, direct_hit=direct_hit)
            branches = ("normal", "boss") if split else (model.monster_type,)
            for branch in branches:
                for at, chance in arrivals.get(branch, ()):
                    random_fire[at].append(chance)
        poison = Poison(model, events, ticks, split, end, fire, random_fire)
    lava = None
    if model.art_effects.rows["flaming_lava"] and encounter(model.content):
        lava = Lava(model, peach, split, end, poison, reset, stuns, events, ticks.get("DARK_FLARE", ()))
        if golem:
            golem.lava = lava
    rates = model.derived_extra()["basic_attacks_per_second"]
    rows = {}
    unmapped = []
    delayed = []
    procs = {}
    if hasattr(model, "judgment_clock"):
        from .passive import judgments
        judgment_rate, blast_bucket = model.judgment_clock
        grants, detonations = judgments(t, end)
    if hasattr(model, "venom_rate") or hasattr(model, "assassin_rate"):
        from .venom import venom_hits
        venom_boss, venom_normal = venom_hits(model, t, ticks, split, end, direct_hit)
    if getattr(model, "bow_rates", None):
        from .archer import bow_hits
        bow = bow_hits(model, t, ticks, split, end)
    if hasattr(model, "bat_roll"):
        from .passive import bat_contacts
        bats = bat_contacts(model, t, split, end)
    # Only retain additional contacts for a scored Breakthrough replay.
    scored = not model.sens and not inputs.get("_probe")
    replay = model.content_type == "Breakthrough" and (scored or model.art_effects.chalice_full)
    if replay:
        model.pack_poison = poison
        rules = {row: (*t.effect_specs[skill]["Weakness"], WEAKNESS_STACKS.get(skill, 1))
                 for row, skill in parents.items()}
        if rules:
            lane_weights = {}
            model.pack_weakness = rules, lane_weights
        if hasattr(model, "venom_rate") or hasattr(model, "assassin_rate"):
            from ..data.timeline_rules import VENOM_TRIGGERS
            rules = model.DATA.VENOM
            chance = next(p for level, p in rules["chance"] if model.level >= level)
            sources = (basic, "DARK_FLARE", *(SOURCES[s].split()[0] for s in VENOM_TRIGGERS
                                                if s in events))
            marking = None
            if hasattr(model, "assassin_rate"):
                mark = model.skills["MARK_OF_ASSASSIN"]
                marking = (round(mark["cooldown"] * 1000), mark["targets"], model.DATA.MARK_RANGE_MM)
            model.pack_venom = (sources, chance, rules["lifetime_ms"], model.DATA.TOXIC_VENOM["chance"],
                                split, weight_of, marking)
        model.pack_samples = {}
        model.pack_triggers = {}
        model.pack_bound = set()
        model.pack_launches = defaultdict(list)
        model.pack_conditional = {}
    probe_rows = {}
    impact_samples = {}
    passives = getattr(model, "timed_passives", {})
    projected = model.trigger_samples(t, split, end) if hasattr(model, "trigger_samples") else {}
    key = candle_bucket = None
    for key in model.DATA.DPS_ROW_ORDER:
        candle_bucket = candle.boss_bucket(model, key) if candle else None
        value = model.row_dps(key)
        bd, nd = model.ledger.branch_share(key, value) or (0, 0)
        a = actions.get(key)
        samples = []
        pack = [] if replay else None
        triggers = [] if replay else None
        if key == "SHADOW_PARTNER" and hasattr(model, "partner_rates"):
            from .shadow_partner import project_partner
            marks = ((venom_boss["MARK_OF_ASSASSIN"], venom_normal["MARK_OF_ASSASSIN"])
                     if hasattr(model, "assassin_rate") else None)
            projected[key] = project_partner(model, impact_samples, projected, marks, split, end,
                                             triggers, impact_weight)
        if key in projected:
            # Weights count activations or probability mass. The existing
            # ledger already prices the lines and target caps of each activation.
            rates_by_branch, hits = projected[key]
            scales, masses = [], []
            for index, duration in enumerate((base - split, split or base)):
                branch = [(at, mass) for at, mass in hits[index] if at < end and
                          (at >= split if index == 0 else not split or at < split)]
                weighted = [(at, mass * impact_weight(at)) for at, mass in branch]
                if index == 0:
                    samples.extend(weighted)
                elif replay:
                    pack.extend(weighted)
                masses.append(sum(mass for _, mass in branch))
                expected = rates_by_branch[index] * max(1, duration) / 1000
                scales.append(sum(v for _, v in weighted) / expected if expected else 0.)
            boss, normal = scales
            procs[key] = dict(boss=masses[0], normal=masses[1])
        elif key in getattr(model, "timed_attack_rows", {}):
            rate, project_hits = model.timed_attack_rows[key]
            _, arrivals = project_hits(t, model.level, split, end)
            samples.extend((at, impact_weight(at)) for at in arrivals)
            boss_hits = [weight for at, weight in samples if at >= split]
            normal_hits = [weight for at, weight in samples if not split or at < split]
            procs[key] = dict(boss=len(boss_hits), normal=len(normal_hits))
            # Replace the averaged activation rate once. Each event already
            # carries the row's full line count and conditional multipliers.
            boss = sum(boss_hits) * 1000 / (rate * max(1, base - split)) if rate else 0.
            normal = sum(normal_hits) * 1000 / (rate * max(1, split or base)) if rate else 0.
        elif key == MIST["row"] and hasattr(model, "mist_boss_hit"):
            bd = model.mist_boss_hit
            samples.extend((at, impact_weight(at)) for at in ticks[key] if at >= split)
            boss = sum(w for _, w in samples) * 1000 / max(1, base - split)
            if replay and hasattr(model, "mist_units"):
                starts = sorted(at for skill, needs in MIST["normal_kill_casts"]
                                if needs is None or model.unlocked(needs) for at in events[skill])
                def eruption_damage(at, is_boss):
                    return model.mist_units[0 if is_boss else 1] * impact_weight(at, mist_boss=is_boss)
                model.pack_mist = (model.level, starts, eruption_damage)
            # The aggregate DPS ledger retains its estimate. Replay replaces both branches.
            normal = funded if any(at < (split or end) for skill, needs in MIST["normal_kill_casts"]
                                   if needs is None or model.unlocked(needs) for at in events[skill]) else 0.
            if split or model.monster_type == "normal":
                unmapped.append(key)
        elif key == "ELEMENTAL_DRAIN" and poison:
            procs[key] = poison.counts
            hits = [(at, mass * impact_weight(at, drain=True)) for at, mass in poison.drain.items()]
            if replay:
                pack.extend((at, w) for at, w in hits if at < split)
            samples.extend((at, w) for at, w in hits if at >= split)
            rate = model.drain_rate / 1000
            boss = sum(w for _, w in samples) / (rate * max(1, base - split)) if rate else 0.
            normal = sum(w for at, w in hits if not split or at < split) / (rate * (split or base)) if rate else 0.
        elif key == "IGNITE" and hasattr(model, "ignite_ticks_per_s") and model.unlocked(key):
            if replay:
                pack.extend((at, p * impact_weight(at)) for at, p in walls.items() if at < split)
            boss, normal, procs[key] = ignite(model, walls, split, base, impact_weight, samples)
        elif key == "DIVINE_JUDGMENT" and hasattr(model, "judgment_clock"):
            samples.extend((at, impact_weight(at)) for at in detonations if at >= split)
            if replay:
                pack.extend((at, impact_weight(at)) for at in detonations if at < split)
            normals = [impact_weight(at) for at in detonations if not split or at < split]
            procs[key] = dict(boss=len(samples), normal=len(normals))
            boss = sum(w for _, w in samples) * 1000 / (judgment_rate * max(1, base - split))
            normal = sum(normals) * 1000 / (judgment_rate * max(1, split or base))
        elif key in ("VENOM", "TOXIC_VENOM", "MARK_OF_ASSASSIN") and model.unlocked(key):
            if key == "MARK_OF_ASSASSIN":
                rate = model.assassin_rate
            elif key == "VENOM":
                rate = model.venom_rate
            else:
                rate = model.DATA.TOXIC_VENOM["chance"] * model.total_hit_rate
            samples.extend((at, p * impact_weight(at)) for at, p in venom_boss[key])
            procs[key] = dict(boss=sum(p for _, p in venom_boss[key]), normal=sum(p for _, p in venom_normal[key]))
            boss = sum(w for _, w in samples) * 1000 / (rate * max(1, base - split)) if rate else 0.
            if replay:
                pack.extend((at, p * impact_weight(at)) for at, p in venom_normal[key])
            normal = (sum(p * impact_weight(at) for at, p in venom_normal[key]) * 1000 /
                      (rate * (split or base))) if rate else 0.
        elif (key == "SHADOW_SHIFTER" and model.boss_plan and model.unlocked(key)
              and inputs.get("incoming_hit_rate") is None and not split):
            from .passive import activations
            chance = model.DATA.SHADOW_SHIFTER["chance"]
            contacts = model.boss_plan.damage_times()
            rolls = list(activations(((at, chance) for at in contacts if at < end), model.DATA.SHADOW_SHIFTER["icd"] * 1000))
            samples.extend((at, p * impact_weight(at)) for at, p in rolls)
            procs[key] = dict(boss=sum(p for _, p in rolls), normal=0.)
            expected = len(contacts) * chance
            boss = sum(w for _, w in samples) / expected if expected else 0.
            normal = 0.
        elif key in getattr(model, "bow_rates", {}):
            boss_rate, normal_rate = model.bow_rates[key]
            samples.extend(sorted((at, p * impact_weight(at)) for at, p in bow[key, False]))
            procs[key] = dict(boss=sum(p for _, p in bow[key, False]), normal=sum(p for _, p in bow[key, True]))
            boss = sum(w for _, w in samples) * 1000 / (boss_rate * max(1, base - split)) if boss_rate else 0.
            if replay:
                pack.extend((at, p * impact_weight(at)) for at, p in bow[key, True])
            normal = (sum(p * impact_weight(at) for at, p in bow[key, True]) * 1000 /
                      (normal_rate * (split or base))) if normal_rate else 0.
        elif key in ("SHADOW_BAT", "BAT_EXPLOSION") and hasattr(model, "bat_roll") and model.unlocked(key):
            procs[key] = {branch: sum(p for _, p in hits) for branch, hits in bats.items()}
            samples.extend((at, p * impact_weight(at)) for at, p in bats["boss"])
            b = model.bat_rates["boss"] * (base - split) / 1000
            n = model.bat_rates["normal"] * (split or base) / 1000
            boss = sum(w for _, w in samples) / b if b else 0.
            if replay:
                pack.extend((at, p * impact_weight(at)) for at, p in bats["normal"])
            normal = sum(p * impact_weight(at) for at, p in bats["normal"]) / n if n else 0.
        elif key == "TRIUMPH_FEATHER" and getattr(model, "triumph_feather", None):
            from .feather import feather
            boss, normal, procs[key] = feather(model, t, ticks, split, base, end, impact_weight, samples, pack=pack)
        elif key == "STORM_BRINGER" and getattr(model, "sb_up", 0):
            from .passive import storm_bringer
            boss, normal, procs[key] = storm_bringer(model, t, split, base, end, impact_weight, samples, pack=pack)
        elif key == "SONG_SPIRIT_ARROWS" and getattr(model, "song_volley_rate", 0):
            # 144020 op 2 launches 142052 directly on every funded channel tick.
            hits = [(at, impact_weight(at)) for release in events[144020]
                    if (at := landed_time(key, 142052, release, split, end, t.motion)) is not None]
            if replay:
                pack.extend((at, w) for at, w in hits if at < split)
            samples.extend((at, w) for at, w in hits if at >= split)
            normals = [w for at, w in hits if not split or at < split]
            procs[key] = dict(boss=len(samples), normal=len(normals))
            boss = sum(w for _, w in samples) * 1000 / (model.song_volley_rate * max(1, base - split))
            normal = sum(normals) * 1000 / (model.song_volley_rate * max(1, split or base))
        elif key == "TRIFLING_WIND" and getattr(model, "trifling_rate", 0):
            from .passive import trifling_hits
            cooldown = round(model.DATA.TRIFLING_WIND["icd"] * 1000)
            hits = [(at, impact_weight(at)) for at in trifling_hits(t, split, end, cooldown)]
            if replay:
                pack.extend((at, w) for at, w in hits if at < split)
            samples.extend((at, w) for at, w in hits if at >= split)
            normals = [w for at, w in hits if not split or at < split]
            procs[key] = dict(boss=len(samples), normal=len(normals))
            # The ledger already includes arrow count and the repeat-hit ladder.
            boss = sum(w for _, w in samples) * 1000 / (model.trifling_rate * max(1, base - split))
            normal = sum(normals) * 1000 / (model.trifling_rate * max(1, split or base))
        elif key in passives:
            spec = dict(passives[key])
            if spec.get("octopunch_boss"):
                spec["target_updates_later"] = getattr(t, "target_updates_later", False)
            periodic_keys = spec.pop("periodic_sources", ())
            if periodic_keys:
                spec["contacts_by_source"] = {source: ticks.get(source, ()) for source in periodic_keys}
            boss, normal, procs[key] = final_attack(actions, events, split, base, end, impact_weight, boss_samples=samples, triggers=triggers, pack=pack, motion=t.motion, direct_hit=direct_hit, **spec)
        elif key == "METEOR_PROC" and hasattr(model, "meteor_proc_rate") and model.unlocked(key):
            boss, normal, procs[key] = meteor(model, actions, events, split, base, end, impact_weight, ticks=ticks, direct_hit=direct_hit, boss_samples=samples, triggers=triggers, pack=pack)
        else:
            if a is None:
                unmapped.append(key)
                rows[key] = (bd * funded, nd * funded)
                continue
            periodic_count = getattr(model, "periodic_counts", {}).get(key)
            expected = rates * model.fight_duration if key == basic else model.engine_n.get(key)
            if periodic_count is not None:
                expected = periodic_count
            expected = getattr(model, "conditional_cast_counts", {}).get(key, expected)
            if expected is None:
                expected = model.fight.non_buff_casts(a["cd"] / 1000)
            if expected <= 0:
                rows[key] = (bd * funded, nd * funded)
                continue
            if key == "CREEPING_TOXIN" and poison and periodic_count is not None:
                procs[key] = dict(normal=sum(p for at, p in poison.toxin.items() if at < split),
                                  boss=sum(p for at, p in poison.toxin.items() if at >= split))
                samples.extend((at, p * impact_weight(at)) for at, p in poison.toxin.items())
            elif periodic_count is not None:
                samples.extend((hit, impact_weight(hit)) for hit in ticks[key])
            releases = variants[key] if "variants" in a else events[a["id"]]
            weights = getattr(model, "release_weights", {}).get(key)
            marked = getattr(model, "marked_hits", {}).get(key)
            if marked:
                followup, main_share, extra_share, mark_delay = marked
                if replay:
                    model.pack_marks = {}
                marks = set()
            cycle = getattr(model, "basic_hit_cycle", None) if key == basic else None
            for index, event in enumerate(releases if periodic_count is None else ()):
                at = direct_hit(key, a["id"], event, split, end, t.motion)
                if at is not None and a["id"] in SYNC_QUEUE:
                    at = t.queue_time(a["id"], at)
                if at is not None and at < end:
                    value = impact_weight(at)
                    if weights:
                        value *= weights[event]
                    if cycle:
                        # Count releases even when an earlier shot lost its target.
                        value *= cycle[index % len(cycle)]
                    if key == "BLAST" and hasattr(model, "judgment_clock"):
                        active = any(start <= at < start + 5000 for start in grants)
                        value *= (blast_bucket + 30 * active) / (blast_bucket + 30 * model.judgment_uptime)
                    samples.append((at, value * main_share if marked else value))
                    if marked:
                        if replay and value > 0 and at + mark_delay < end:
                            # Replay chooses the victim from live HP, so price a possible
                            # follow-up even when the motion-only forecast has none.
                            ratio = extra_share * impact_weight(at + mark_delay) / (main_share * value)
                            model.pack_marks[key, at] = (mark_delay, ratio)
                        follow = followup(marks, t.motion, event, at, split, end)
                        if follow is not None:
                            samples.append((follow, extra_share * impact_weight(follow)))
                            delayed.append((key, at, follow))
                            if replay:
                                model.pack_marks[key, follow] = False  # omit forecast from HP replay
                    if replay and t.motion is not None and at < split and key != SPARK_EXPLOSION:
                        speed = PER_METRE.get(a["id"], 0)
                        if speed or (at > event and a["id"] in TARGET_BOUND):
                            travel = int(t.motion.distance(event) * speed / 1000) if speed else 0
                            model.pack_launches[key, at].append((event, at - event - travel, speed))
                    if at != event:
                        delayed.append((key, event, at))
            # The ledger contains the aggregate for one cast, including channels.
            # Equal shares approximate the damage of individual animation events.
            denominator = expected * max(1, len(a["events"]))
            boss = sum(w for at, w in samples if at >= split) / denominator
            extra_lines = boss_followup_share(model.DATA, key)           # skills with extra boss-only lines on a second operation (Octopunch: 5 boss lines against 3)
            if extra_lines and model.monster_type in ("boss", "breakthrough"):
                for at, _ in tuple(samples):
                    follow = boss_followup(a["id"], at, split, end, getattr(t, "target_updates_later", False))
                    if follow is not None:
                        samples.append((follow, extra_lines * impact_weight(follow)))
                        boss += samples[-1][1] / denominator
                        delayed.append((key, at, follow))
            normal = sum(w for at, w in samples if not split or at < split) / denominator
            if split:
                boss *= base / max(1, base - split)
                normal *= base / split
        if model.status_on:
            if key in model.DATA.STATUS_PHI_ROWS:
                boss /= model.phi_rows.get(key, 1) or 1
            elif key in model.DATA.STATUS_UNIFORM_ROWS:
                boss /= model.phi_unif or 1
        else:
            boss /= 1 + status * model.stf_b
        # Split-phase averages already include both timer artifacts. Timed
        # hits replace those estimates. Status rows dropped theirs with phi.
        if timers and not model.status_on:
            boss /= model.ph_b
        if timers and key != MIST["row"]:
            normal /= model.ph_n
        normal /= 1 + status * model.stf_n
        rows[key] = golem.score(bd * boss, samples, key == "ELEMENTAL_DRAIN") if golem else bd * boss, nd * normal
        if replay and rows[key][1] > 0:
            normal_hits = pack or [(at, w) for at, w in samples if at < split]
            if normal_hits:
                if key in ("SHADOW_BAT", "BAT_EXPLOSION", "TRIUMPH_FEATHER", "STORM_BRINGER"):
                    model.pack_conditional[key] = (ticks if key == "TRIUMPH_FEATHER" else None,
                                                   {at: impact_weight(at) for at, _ in normal_hits})
                if triggers:
                    if triggers[0][-1] in TARGET_BOUND:
                        model.pack_bound.add(key)
                    model.pack_triggers[key] = triggers
                model.pack_samples[key] = (a["id"] if a else None, normal_hits)
        if samples:
            impact_samples[key] = (samples, rows[key])
        if inputs.get("_probe") and a is not None and samples:
            probe_rows[key] = (a["id"], tuple(samples), rows[key])

    model.event_rows = rows
    model.impact_samples = impact_samples           # {row key: (samples, (boss, normal) DPS of the row)}: the model's own damage per impact (engine/rng_variance.py weights the chance artifacts' windows with it)
    if inputs.get("_probe"):
        from .timeline import PLAYERS
        # A Weakness parent can have a different weight than another row at the same instant.
        groups = {row: row if candle or row in parents else bool(critical and row == basic) for row in probe_rows}
        model.probe = dict(weight=weight_of, weight_groups=groups, rows=probe_rows, split=split, end=end, base=base, windows=windows, stuns=stuns, pack_stuns=pack_stuns, status=status, effects=t.effects,
                           names={s["id"]: s["name"] for s in PLAYERS[model.DATA.__name__.split(".")[-1]]}, equipped=set(model.art_effects.equipped),
                           horn=(horn.start, horn.stop) if horn else None, timers=tuple(n for n, v in (("hexagon", pre.hex_v), ("charm", pre.charm_val)) if v))
    model.pb_total = sum(b for b, _ in rows.values())
    model.pn_total = sum(n for _, n in rows.values())
    model.player_dps = model.monster_blend(model.pb_total, model.pn_total)
    if model.comp_host:
        # The timed rows already include extension hits. Award extra time only to
        # expected-value rows and retain the summon selected for this rotation.
        model.comp_host.update(player_boss=model.pb_total, player_norm=model.pn_total,
                               player_basic_boss=rows[basic][0], player_basic_norm=rows[basic][1],
                               player_uniform_boss=sum(rows[k][0] for k in unmapped))
        if golem:
            damage = golem.damage_window(model.pb_total)
            average = model.comp_host["attack_bucket_avg"]
            fixed = average - sum(v for k, v in baseline if k == "Attack") - pre.charm_avg

            def attack_at(at):
                active = sum(v for k, _, v in t.active(at) if k == "Attack")
                charm = pre.charm_val if at >= 10000 and at % 10000 < 5000 else 0
                return fixed + active + charm + (pre.music_box.delta(at) if pre.music_box else 0)

            # Most trial builds have no Attack support. Construct the
            # second prefix only if a companion grants Attack on a hit.
            attack_prefix = None
            def attack_window(a, b):
                nonlocal attack_prefix
                if attack_prefix is None:
                    attack_prefix = golem.damage_window(model.pb_total, attack_at=attack_at, average=average)
                return attack_prefix(a, b)
            model.comp_host["attack_window"] = attack_window
            model.comp_host.update(golem_cases=golem.cases, damage_window=damage,
                                   dispel_gain=golem.dispel_gain, half_hp=half_hp_clock(model.content.stage, damage, end))
    if model.comp_host and cr:
        # Only reselect on a single phase with no summon-dependent player
        # windows. The companion search itself respects manual summon pins.
        reselect = golem and not horn and not model.sens.get("comp_pin")
        host = model.comp_host
        if replay:
            # This pass pins the selected summon. Keep contacts off the
            # shared host so comparisons cannot append to this replay.
            model.pack_ally = []
            model.boss_ally = []
            model.boss_ally_n = []                      # the NORMAL side of the contacts of the boss phase (survivors are hit first: the same contact carries both damages)
            host = dict(host, pack_ally=model.pack_ally, boss_ally=model.boss_ally, boss_ally_n=model.boss_ally_n)
        model.companion_result = companion.run(host, model.companion_choice, model.companion_level,
                                               model.summon_time_inc, pin=None if reselect else (cr["s"], cr["E"]))
        cr = model.companion_result
        model.companion_dps = model.companion_result["comp_blend_dps"]
    model.total_dps = model.player_dps + model.companion_dps
    info = dict(delayed_hits=delayed, potions=[(time, amount) for time, amount in t.potions if time < end],
                player_events=[(c.skill, c.start, [at for at in c.events if at < end]) for c in t.casts if c.start < end],
                stun_events=stuns, pack_stun_events=[list(e) for e in pack_stuns], end_ms=end, boss_ms=split, mp_spent=costs, casts=dict(counts), down_windows=windows,
                expected_rows=unmapped, basic_rate=counts.get(actions[basic]["id"], 0) * 1000 / end if basic in actions else 0)
    if t.bishop:
        start, stop, level = t.bishop[:3]
        stop = min(stop, end)
        info["bishop"] = dict(haste_ms=[start + 100, stop] if level >= 3 and start + 100 < stop else None,
                              pulses=len(range(start + 2000, stop, 2000)),
                              boosts_ms=[at for at in t.boosts if at < end], unlimited=not t.capacity)
    if model.boss_plan and not model.sens and not inputs.get("_probe"):
        info["boss_contacts"] = model.boss_plan.report()
        if pre.music_box:
            info["music_box"] = dict(duration_ms=pre.music_box.duration,
                                     uptime=pre.music_box.mean / pre.music_box.bonus if pre.music_box.bonus else 0,
                                     replay=bool(inputs.get("_music_box_trace")))
    if not model.sens and not inputs.get("_probe") and not inputs.get("_no_sweet_spot"):       # (not inside a Sensitivity block: the search simulates the rotation ~100 times; not in the placement / potion searches either)
        info["mp_sweet_spot"] = t.sweet_spots()
    held = [e for e in (inputs.get("timeline_hold") or ()) if isinstance(e, (tuple, list)) and len(e) >= 4]
    if held or order_of(inputs.get("timeline_hold")):
        from .placement import describe, describe_order
        model.event_info = info
        if held:
            info["placement"] = describe(model, held)
        if order_of(inputs.get("timeline_hold")):
            info["cast_order"] = describe_order(model, inputs.get("timeline_hold"))
    if peach:
        info["peach"] = peach.trace
        if golem:
            info["peach"]["world"] = golem.report(model.player_dps)
    if golem:
        # The companion host keeps the Golem alive for lazy attack and
        # dispel queries. Those need landed and before_golem, not the
        # per-hit factor cache or the finished Peach report's input.
        golem.weights.clear()
        golem.extra_ratio.clear()
        golem.increment.clear()
    if lava:
        info["lava"] = dict(buff=round(lava.buff * 100, 3), debuff=round(lava.debuff * 100, 3),
                            shield=round(lava.shield * 100, 3), shield_ms=lava.shield_ms,
                            shield_durations_ms=list(lava.shield_durations),
                            shield_kind="removable" if lava.shield_only else "fixed" if lava.fixed_shield else None,
                            world=lava.world)
    if horn and horn.stop > horn.start:
        info["horn_window"] = [horn.start, horn.stop]
    if critical and critical.icy:
        info["icy_stacks"] = critical.icy
    if ticks:
        info["periodic_hits"] = dict(ticks)
    if procs:
        info["expected_procs"] = procs
        info["proc_target"] = model.monster_type
    if cr and model.companion_choice != "None" and model.companion_level >= 1:
        if "music_box" in info:
            from .timeline import MUSIC_SUMMON
            at = round(cr["s"] * 1000)
            selected = any(isinstance(e, (tuple, list)) and len(e) == 3 and e[0] == MUSIC_SUMMON
                           and e[2] == at for e in inputs.get("timeline_hold") or ())
            info["music_box"].update(summon_ms=at, summon_selected=selected,
                                     snapshot_bonus=max(0, pre.music_box.mean + pre.music_box.delta(at)))
        speed, attack, final = t.snapshot(round(cr["s"] * 1000))
        ally = ally_rotation(model.companion_choice, model.companion_level, round(speed, 6), round(cr["W"] * 1000),
                            tick_clock=t.tick_clock, child_ids=t.ally_ids)
        if model.art_effects.watch_per_stack:
            info["watch_stacks"] = [[round((cr["s"] + k * 3) * 1000), k] for k in range(1, 11)
                                    if k * 3 < cr["W"]]
        info.update(snapshot_speed=speed, snapshot_attack_bonus=attack, snapshot_final_factor=final,
                    ally_impacts=[(c.skill, round(cr["s"] * 1000) + c.events[0]) for c in ally if c.events])
    model.event_info = info
    if replay and model.art_effects.chalice_full:
        from .chalice import apply
        apply(model, basic, unmapped)
        if not scored:
            del model.pack_samples
