"""Replace averaged artifact terms on timed player hits only."""


class Candle:
    """9051700–9051770. Assume one wave and a shared parent expiry."""

    def __init__(self, model):
        from ..artifacts import sv

        star = model.art_effects.equipped["candle"]
        rows = model.art_effects.rows
        self.final = sv("candle_final_damage", star)
        self.boss = sv("candle_boss_damage", star)
        self.mean_final = rows["candle_final_damage"]
        self.mean_boss = rows["candle_boss_damage"]

    def boss_bucket(self, model, key):
        """Recover each row's additive boss bucket, including skill mastery."""
        if model.monster_type not in ("boss", "breakthrough") or key not in model.ledger.pairs:
            return None
        outside = model.extra_boss * model.timing_factors(key)[0]
        if key == "FROZEN_ORB":
            outside *= model.DATA.FROZEN_ORB_SINGLE_TARGET_FACTOR
        multiplier = model.ledger.pairs[key][3]
        return 100 * multiplier / outside if outside and multiplier else None

    def factor(self, at, bucket):
        result = (100 + (self.final if at < 40000 else 0)) / (100 + self.mean_final)
        if bucket:
            bonus = self.boss if 20000 <= at < 40000 else 0
            result *= (bucket - self.mean_boss + bonus) / bucket
        return result


def timer_factor(pre, at, active_attack):
    """9030100 and 9040200. Replace average Charm and Hexagon at impact."""
    stacks = min(3, at // 20000)
    factor = (100 + pre.hex_v * stacks) / (100 + pre.hex_avg)
    box = getattr(pre, "music_box", None)
    if pre.charm_val or box:
        attack = 100 + pre.a0 + active_attack
        bonus = pre.charm_val if at >= 10000 and at % 10000 < 5000 else 0
        if box:
            bonus += box.delta(at)  # attack already contains the mean
        factor *= (attack + bonus) / (attack + pre.charm_avg)
    return factor


def icy_windows(balances, capacity, end):
    """Stack changes from 200 ms MP polls with 300 ms refreshable lifetimes."""
    from bisect import bisect_right
    times = [t for t, _ in balances]
    changes = [(0, 0)]
    until = [0, 0]
    for at in range(200, end + 200, 200):
        mp = balances[bisect_right(times, at) - 1][1]
        for i, threshold in enumerate((50, 75)):
            if 100 * mp >= threshold * capacity:
                until[i] = at + 300
        for clock in (at, at + 100):
            stacks = sum(t > clock for t in until)
            if clock < end and stacks != changes[-1][1]:
                changes.append((clock, stacks))
    return changes


class CriticalWindows:
    """Replace averaged crit bonuses with their active amounts before capping."""
    def __init__(self, model, inputs, end):
        from ..artifacts import sv
        eff = model.art_effects
        t = model.content.timeline
        self.rate, self.damage = eff.crit_totals
        self.boss = eff.cod_crit
        self.shell = (0, 0)
        self.mean_rate = self.mean_damage = 0.
        self.ring = None
        self.icy = []
        self.per_stack = 0.
        if "rainbow_snail_shell" in eff.equipped:
            star = eff.equipped["rainbow_snail_shell"]
            self.shell = (sv("rainbow_snail_shell_crit_rate", star), sv("rainbow_snail_shell_crit_damage", star))
            self.mean_rate = eff.rows["rainbow_crit_rate"]
            self.mean_damage = eff.rows["rainbow_crit_damage"]
        if "ring_of_cycles" in eff.equipped:
            star = eff.equipped["ring_of_cycles"]
            self.ring = (sv("ring_of_cycles_crit_rate", star), sv("ring_of_cycles_skill_damage", star),
                         sv("ring_of_cycles_basic_attack_damage_per_point", star))
            self.threshold = eff.rows["roc_threshold_cr"] - self.mean_rate
            self.mean_rate += eff.rows["roc_crit_rate"]
            self.source = (model.skill_damage + getattr(model, "gfe_skill_avg", 0),
                           model.basic_attack_damage + sum(getattr(model, k, 0)
                               for k in ("ec_ba_avg", "sd_ba_avg", "gfe_basic_avg")))
            self.mean_source = (eff.rows["roc_skill_damage"], eff.rows["roc_basic_attack_damage"])
        if t.icy:        # the band always follows the simulated MP (owner, 2026-12-17: no manual band)
            self.icy = icy_windows(t.balances, t.capacity, end)
            self.per_stack = sv("icy_soul_rock_crit_damage", eff.equipped["icy_soul_rock"])
            self.mean_damage += eff.rows["icy_soul_rock"]

    def factor(self, at, boss, basic=False):
        from bisect import bisect_right
        from .damage import crit_probability
        rate = self.rate + (self.boss if boss else 0)
        base = 100 + crit_probability(rate) * self.damage
        chance, bonus = self.shell if at < 15000 else (0, 0)
        if self.icy:
            bonus += self.per_stack * self.icy[bisect_right(self.icy, (at, 2)) - 1][1]
        source_factor = 1.
        if self.ring:
            # The five-second poll clears prior ring states first. The only
            # modeled changing threshold input, Rainbow, ends on a poll.
            threshold = round(self.threshold + chance, 9)
            source = 0.
            if at >= 5000:
                crit, skill, per_point = self.ring
                if threshold < 100:
                    chance += crit
                elif not basic:
                    source = skill
                else:      # continuous from 100 % like the averaged model (owner 2026-12-16: the game's 10 % steps are averaged for the per-1 % value)
                    source = min(100, threshold - 100) * per_point
            bucket = 100 + self.source[basic]
            source_factor = (bucket + source) / (bucket + self.mean_source[basic])
        actual = crit_probability(rate - self.mean_rate + chance)
        return source_factor * (100 + actual * (self.damage - self.mean_damage + bonus)) / base


class HornFlute:
    """Player-side summon effect 9051900 and the 200 ms cleanup check 9051901."""
    def __init__(self, model, companion, end):
        self.mean = model.art_effects.rows["horn_flute"]
        self.full = model.art_effects.horn_full
        self.start = round(1000 * companion.get("s", 0))
        length = round(1000 * companion.get("W", 0))
        self.stop = min(end, self.start + 200 * ((length + 199) // 200))
        self.double = model.content_type == "Chapter Boss"

    def factor(self, at):
        actual = 0.
        if self.start <= at < self.stop:
            # The campaign boss-only replacement is queued for 100 ms.
            actual = self.full / 2 if self.double and at < self.start + 100 else self.full
        return (100 + actual) / (100 + self.mean)
