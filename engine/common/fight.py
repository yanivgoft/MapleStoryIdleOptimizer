"""Cooldown / duration / exact-cast helpers shared by every class (identical in the FP-Mage, Hero and Shadower verify scripts).

The pure functions take every dependency as an argument; ``Fight`` binds them to one fight (content + Cooldown Decrease + Buff
Duration + PvP length) so a class model can call ``fight.eff_cooldown(cd)`` without threading five parameters through.
"""
import math


def ticks(window, icd):
    """Whole ticks only: a summon / DoT cannot land a fractional hit (mirrors the workbook's INT(window/ICD+1e-9))."""
    return math.floor(window / icd + 1e-9)


def capped_window(window, monster_type, pvp_len):
    """PvP fights last ``pvp_len`` seconds, so a longer summon / DoT window can only tick that long."""
    return min(window, pvp_len) if monster_type == "pvp" else window


def eff_cooldown(cooldown, monster_type, pvp_len, cdr, exempt=False):
    """Apply flat reduction after skill and percentage modifiers, in milliseconds."""
    if monster_type == "pvp":
        return pvp_len
    if exempt or cdr <= 0 or cooldown <= 4:
        return max(0.1, cooldown)
    ms = round(cooldown * 1000)
    flat = round(cdr * 1000)
    full = min(flat, max(0, ms - 7000))
    return max(4000, ms - full - (flat - full) // 2) / 1000


def eff_duration(duration, buff_duration_increase_pct):
    return duration * (1 + buff_duration_increase_pct / 100)


def exact_casts(cooldown, d):
    """Exact number of casts inside a fixed fight of ``d`` seconds: one at t=0, then one every effective cooldown as long as it
    starts before the fight ends."""
    return math.floor(d / cooldown) + 1


def exact_total_hits(cooldown, hits_per_cast, icd, window, d):
    """Exact total tick/hit count across a fixed-duration fight: every cast except the last gets a full window of ticks; the last
    cast's window is truncated to the fight time remaining.  Collapses to casts*hits_per_cast for non-DoT rows (icd falsy)."""
    casts = exact_casts(cooldown, d)
    remaining_after_last = max(0.0, d - (casts - 1) * cooldown)
    if icd:
        full_window_ticks = ticks(window, icd)
        last_cast_ticks = ticks(min(window, remaining_after_last), icd)
    else:
        full_window_ticks = 1
        last_cast_ticks = 1
    return hits_per_cast * ((casts - 1) * full_window_ticks + last_cast_ticks)


def exact_buff_uptime(cooldown, buff_duration, d, casts=None):
    """Exact total buff-active seconds across a fixed fight (same last-cast truncation as exact_total_hits).  ``casts`` = an
    externally decided cast count (the Status/KO timeline engine's), None = the averaged model's own."""
    casts = exact_casts(cooldown, d) if casts is None else casts
    remaining_after_last = max(0.0, d - (casts - 1) * cooldown)
    last_uptime = min(buff_duration, remaining_after_last)
    return (casts - 1) * min(buff_duration, cooldown) + last_uptime


def ramp_avg_gain_pct(duration, per_stack_pct, max_stacks, interval=1.0):
    """Average over ``duration`` s of the compounded gain ``((1 + p)^n - 1) x 100`` of a buff with n stacks (one more every ``interval`` s from t = 0, at most ``max_stacks``)."""
    if duration <= 0:
        return 0.0
    f = 1 + per_stack_pct / 100
    n = min(int(duration // interval), max_stacks)          # whole stacks gained within the window
    total = interval * sum(f ** k for k in range(n)) + (duration - n * interval) * f ** n        # stacks 0..n-1 for one interval each, then n stacks for the rest
    return (total / duration - 1) * 100


def stack_ramp_avg(duration, rate, max_stacks, per_stack_pct=None, stochastic=True, step=0.5, g=None):
    """Time average over a fight of ``duration`` s of a buff that gains stacks at ``rate`` per second from t = 0 up to ``max_stacks`` and never loses one inside the fight (the stacks
    refresh together, they arrive faster than they expire: Arcane Aim, Concentration; user 2026-12-06).  ``stochastic``: stacks arrive as a Poisson process (a chance per attack:
    Arcane Aim), else regularly (skill activations: Concentration).  The value averaged: the compounded factor ``(1 + p/100)^n`` when ``per_stack_pct`` is given, else the stack
    count n itself; ``g`` (a function of the stack count) overrides both.  ``duration`` <= 0: the value at ``max_stacks`` (continuous hunting); no ``rate``: at 0 stacks."""
    if g is None:
        g = (lambda n: (1 + per_stack_pct / 100) ** n) if per_stack_pct is not None else (lambda n: float(n))
    if duration <= 0 or rate <= 0:
        return g(max_stacks) if duration <= 0 else g(0)
    steps = max(1, int(round(duration / step)))
    dt = duration / steps
    total = 0.0
    for i in range(steps):
        t = (i + 0.5) * dt
        if stochastic:
            mu = rate * t
            p, cum, val = math.exp(-mu), 0.0, 0.0
            for k in range(max_stacks):          # P(N = k) for k < max_stacks, the rest sits at max_stacks
                val += p * g(k)
                cum += p
                p *= mu / (k + 1)
            val += (1.0 - cum) * g(max_stacks)
        else:
            val = g(min(max_stacks, rate * t))
        total += val
    return total / steps


def refresh_stack_avg(rate, duration, max_stacks, g=None):
    """Long-run time average of g(n) for stacks that REFRESH TOGETHER: every event (rate per second, Poisson) adds a stack (up to ``max_stacks``) and restarts the single timer
    of the whole pile; when ``duration`` s pass without an event the pile is gone.  A pile reaches state j with probability p^(j-1), p = 1 - exp(-rate x duration) (the next event comes
    in time), and spends p/rate seconds per visit in state j (the mean of min(gap, duration)); between piles it waits 1/rate at 0 stacks.  p -> 1 (events much faster than the
    duration): always the maximum.  Used for short stacks (Frost 5 s, Shadow Momentum 2 s) where a gap can drop the pile; ``g`` defaults to the stack count."""
    if g is None:
        g = float
    if rate <= 0:
        return g(0)
    p = 1.0 - math.exp(-rate * duration)
    num, den = g(0) / rate, 1.0 / rate
    w = p / rate                                   # p^0 x p / rate: state 1
    for j in range(1, max_stacks):
        num += g(j) * w
        den += w
        w *= p
    if 1.0 - p < 1e-12:
        return g(max_stacks)
    tail = w / (1.0 - p)                           # states max_stacks, max_stacks + 1, ...: p^(M-1) p / rate summed over the geometric tail
    return (num + g(max_stacks) * tail) / (den + tail)


class Fight:
    """Bound view of one fight: content timing + the two modifiers that scale cooldowns and buff durations."""

    __slots__ = ("monster_type", "fight_duration", "fixed_duration_active", "pvp_len", "cdr", "bdi", "normal_weight",
                 "max_enemies_hit", "startup_time", "cd_extra_pct")

    def __init__(self, content, pvp_len, cdr, bdi, max_enemies_hit):
        self.monster_type = content.monster_type
        self.fight_duration = content.fight_duration
        self.fixed_duration_active = content.fixed_duration_active
        self.normal_weight = content.normal_weight
        self.pvp_len = pvp_len
        self.cdr = cdr
        self.bdi = bdi
        self.max_enemies_hit = max_enemies_hit
        # Buff-casting startup delay (seconds before the first damage-skill cast); set by the class model once the action rate is known
        self.startup_time = 0.0
        # Extra % cooldown decrease applied multiplicatively AFTER the 0.1 s floor, to every row's effective cooldown (Soul Contract, Chapter Hunt only)
        self.cd_extra_pct = 0.0

    @property
    def single_cast_pvp(self):
        """The AVERAGED PvP model: one cast of every cooldown skill at t = 0 in a fight of ``pvp_len`` s.  False in timed PvP (``Content.make_timed_pvp``: an ordinary fixed-length fight)."""
        return self.monster_type == "pvp" and not self.fixed_duration_active

    # ---- thin bindings of the pure functions ----
    def capped_window(self, window):
        return capped_window(window, self.monster_type, self.pvp_len)

    def eff_cooldown(self, cooldown, costs_action=None, exempt=False):
        # `costs_action` is kept for call-site compatibility with the verify scripts (CDR no longer depends on it)
        if self.cd_extra_pct and not exempt:
            cooldown *= 1 - self.cd_extra_pct / 100
        # averaged PvP: every cooldown skill is cast once (the fight length stands in for the cooldown); timed PvP is a fixed-length fight with the ordinary cooldowns
        return eff_cooldown(cooldown, "" if getattr(self, "fixed_duration_active", False) else self.monster_type, self.pvp_len, self.cdr, exempt)

    def eff_duration(self, duration):
        return eff_duration(duration, self.bdi)

    def exact_casts(self, cooldown, duration=None):
        return exact_casts(cooldown, self.fight_duration if duration is None else duration)

    def exact_total_hits(self, cooldown, hits_per_cast, icd, window, duration=None):
        return exact_total_hits(cooldown, hits_per_cast, icd, window, self.fight_duration if duration is None else duration)

    def exact_buff_uptime(self, cooldown, buff_duration, casts=None):
        return exact_buff_uptime(cooldown, buff_duration, self.fight_duration, casts)

    def buff_uptime(self, cooldown, duration, costs_action=True, casts=None):
        """Uptime fraction (0..1) of a cast buff: exact in fixed-duration fights, one cast at t=0 in PvP, steady-state ratio capped
        at 100% otherwise."""
        eff_cd = self.eff_cooldown(cooldown, costs_action)
        if self.fixed_duration_active:
            return self.exact_buff_uptime(eff_cd, self.eff_duration(duration), casts) / self.fight_duration
        if self.monster_type == "pvp":
            return min(self.eff_duration(duration), self.pvp_len) / self.pvp_len
        return min(1.0, self.eff_duration(duration) / eff_cd)

    def ramp_avg_gain_pct(self, per_stack_pct, max_stacks, interval=1.0):
        """Average Final Damage % of a buff that gains one stack worth ``per_stack_pct`` every ``interval`` s from the start of the battle up to ``max_stacks`` (Dark Knight's Final
        Pact, Blaze Wizard's Phoenix Run).  Every stack is its own Final Damage factor, so the stacks COMPOUND ((1 + p)^n - 1; user, 2026-11-26: "another 4.8 % every 3 s, that is
        compounding per FD rules", like Arcane Aim).  Timed fights and PvP: the exact average over the fight; continuous hunting: the buff is at its maximum."""
        if self.fixed_duration_active:
            return ramp_avg_gain_pct(self.fight_duration, per_stack_pct, max_stacks, interval)
        if self.monster_type == "pvp":
            return ramp_avg_gain_pct(self.pvp_len, per_stack_pct, max_stacks, interval)
        return ((1 + per_stack_pct / 100) ** max_stacks - 1) * 100

    def stack_ramp_avg(self, rate, max_stacks, per_stack_pct=None, stochastic=True, g=None):
        """Average of a stacking buff's compounded factor (``per_stack_pct``) or stack count over this fight, starting from zero stacks at the start of a TIMED fight / PvP (see the module
        function); continuous hunting (no fixed fight): the maximum."""
        if self.fixed_duration_active:
            d = self.fight_duration
        elif self.monster_type == "pvp":
            d = self.pvp_len
        else:
            d = 0.0
        return stack_ramp_avg(d, rate, max_stacks, per_stack_pct, stochastic, g=g)

    # ---- damage skills under the buff-casting startup delay ----
    def non_buff_casts(self, cooldown):
        """CastsInFight of a non-buff (damage) skill, reduced by the buff-casting startup delay."""
        if self.startup_time >= self.fight_duration:
            return 0
        return self.exact_casts(cooldown, max(0.0, self.fight_duration - self.startup_time))

    def non_buff_total_hits(self, cooldown, hits_per_cast, icd, window):
        if self.startup_time >= self.fight_duration:
            return 0.0
        return self.exact_total_hits(cooldown, hits_per_cast, icd, window, max(0.0, self.fight_duration - self.startup_time))

    # ---- enemy count ----
    def cap_targets(self, targets):
        """A skill that could hit more targets than are in range only hits what is there (capped before the Breakthrough blend)."""
        return min(targets, self.max_enemies_hit)
