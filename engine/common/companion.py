"""Companion plumbing shared by every class: the neutral 'stub' host used to probe a companion's stun windows, and the choice/level
normalisation.  The companion's own rules and kits stay in ``src/companion_python_model.py`` / ``src/companion_kits.py`` (single
source of truth, imported through the ``engine._src`` shim)."""
from dataclasses import dataclass
from .. import _src  # noqa: F401  (puts src/ on sys.path)
import companion_kits as ck  # noqa: E402
import companion_python_model as cpm  # noqa: E402
import status_timeline as stl  # noqa: E402
from ..data import artifacts_extra as AX  # noqa: E402
from . import content as content_mod
from .factors import legacy_clamp_enabled
from ..data.companion_rules import DISPELLER, DISPEL_PROC, HEALER
from ..data.timeline_rules import MAELSTROM, ATTACK_QUEUES  # noqa: E402
from .damage import defense_reduction, crit_probability  # noqa: E402

COMPANIONS_ORDER = list(ck.COMPANIONS_ORDER)
COMPANION_CHOICES = ["None"] + COMPANIONS_ORDER
GROWTH_SUMMON = True          # the summon-time choice of a blended fight is scored by the time-weighted growth, not by the dollar blend of the two phases (owner, 2026-12-23); False = the old score (measurement)
EARLIEST_SUMMON = 6.0         # a companion can be summoned 6 s into a fight at the earliest (user, 2026-12-14; the workbooks assumed 7 s)


@dataclass(frozen=True)
class LinkedBuff:
    starts: tuple
    duration: int
    uptime: float
    basic: float
    skill_damage: float
    attack: float
    final: float
    crit_rate: float = 0.
    crit_damage: float = 0.

    def active(self, at):
        return any(start <= at < start + self.duration for start in self.starts)


def linked_buff(host, skill, duration, uptime, *, basic=0., skill_damage=0., attack=0., final=0.,
                crit_rate=0., crit_damage=0., delay_ms=0):
    """Replace the leader unit's average contribution at each candidate summon."""
    timeline = host.get("timeline")
    if not timeline or legacy_clamp_enabled():
        return
    if skill in ATTACK_QUEUES:
        starts = tuple(a + delay_ms for a, _, _ in timeline.effects.get(("Attack", skill), ()))
    else:
        starts = tuple(c.events[0] + delay_ms for c in timeline.casts if c.skill == skill and c.events)
    host.setdefault("linked_buffs", {})[skill] = LinkedBuff(
        starts, round(duration * 1000), uptime, basic, skill_damage, attack, final, crit_rate, crit_damage)


def linked_attack(player_level, companion_level):
    """Legendary Supporter graph 12, in integer thousandths before scaling."""
    ratio = int(cpm.LEVEL_MULT[min(10, max(1, companion_level)) - 1] * 10)
    return ratio * min(100, max(0, int(player_level))) // 100 / 1000


def defense_ratio(defense, penetration, extra_penetration, defense_debuff):
    """Compare boosted and unboosted damage using the same defense resolution as player hits."""
    if defense <= 0 or not (extra_penetration or defense_debuff):
        return 1.0
    reduced = defense * (1 - min(0.95, defense_debuff / 100))
    combined = 100 - (100 - penetration) * (1 - extra_penetration / 100)
    return defense_reduction(reduced, combined) / defense_reduction(defense, penetration)


def duration_host(host):
    """Keep the player clock fixed but let each duration pick its own summon."""
    from copy import copy
    clock = copy(host.get("timeline"))
    if clock is None:
        return host
    clock.summon = getattr(clock, "manual_summon", clock.summon)
    clock.bishop = clock.support_start = None
    return dict(host, timeline=clock)


def run(host, choice, lvl, inc, pin=None):
    """``companion_python_model.run`` (full 3-candidate search) or, with ``pin=(summon time s, boss-phase extension E)``, the pinned single
    candidate of a Sensitivity block."""
    host = dict(host, healer=choice == HEALER, defense_ratio=defense_ratio, crit_probability=crit_probability)
    if host.get("leader_level") and not legacy_clamp_enabled():
        host["linked_attack"] = linked_attack(host["leader_level"], lvl)
    timeline = host.get("timeline")
    if timeline:
        from .timeline import timed_stuns, snapshot_multiplier
        host["pst"] = list(timed_stuns(timeline, host.get("pst") or []))
        if host.get("engine_host"):
            host["snapshot_at"] = lambda s, charm, extra: snapshot_multiplier(
                timeline, round(s * 1000), host["avgbuff_snap"], charm, extra, host.get("linked_buffs"), host.get("snapshot_state_factor"))
    if timeline and choice != "None" and lvl >= 1:
        from .ally_impact import EVENT_PROCS, world_procs
        if host["content"] == "World Boss" and choice in EVENT_PROCS:
            host["world_procs"] = lambda s, d, rows, proc: world_procs(timeline, choice, lvl, s, d, rows, proc)
        from .timeline import schedule_rows
        if choice == DISPELLER and host.get("dispel_gain"):
            gain = host["dispel_gain"]()
            host["shadower_gain"] = {}

        def scheduled(rows, s, d):
            result = schedule_rows(timeline, rows, choice, lvl, s, d, cpm.ck.cast_root)
            if choice == DISPELLER and host.get("golem_cases"):
                from .world_boss import shadower_rolls
                origin = round(s * 1000)
                attacks = sorted(origin + round(t * 1000) for r in result
                                 if lvl >= 2 and (r["kind"] == "basic" or r["id"] in ("a2", "a3", "a3_fin"))
                                 for t in r.get("impacts", ()))
                source = next(r for r in result if r["id"] == "special")
                def removal(at, first, last, removed, entry, mass):
                    gains = host["shadower_gain"]
                    gains[s] = gains.get(s, 0.) + mass * gain(at, first, last, removed, entry)
                callback = removal if "shadower_gain" in host else None
                for at, probability in shadower_rolls(host["golem_cases"], origin, attacks, callback):
                    result.append(dict(source, id=DISPEL_PROC, g_br="boss", pct=5000 * probability, lines=3,
                                       impacts=[(at - origin) / 1000]))
            return result
        host["schedule_rows"] = scheduled
    elif host.get("maelstrom_events") and choice == MAELSTROM["companion"] and host["content"] == MAELSTROM["content"] and host["T"]:
        def schedule(rows, s, duration):
            offsets = host["maelstrom_events"](lvl, duration, s)
            return [dict(r, impacts=offsets) if ck.cast_root(r) == MAELSTROM["cast_root"] else r for r in rows]
        host["schedule_rows"] = schedule
    return cpm.run(host, choice, lvl, inc, pin=pin)


def normalise_companion(choice, level):
    """(choice, level) with the workbook's conventions: a missing / blank choice means "None"; a level that is not a number >= 1
    means "not unlocked" (level 0)."""
    if choice is None or choice == 0:
        choice = "None"
    try:
        lvl = int(float(level))
    except (TypeError, ValueError):
        lvl = 0
    return choice, lvl


def stub_host(content, fight, pvp_len):
    """Neutral host (all player-side values zero / one): only enough for the companion model to report its stun windows."""
    return dict(timeline=content.timeline, mt=content.monster_type, T=content.fight_duration, content=content.content_type, pvp_len=pvp_len, cap=fight.max_enemies_hit,
                tb0=content.boss_appear, boss_stun_fac=content_mod.boss_stun_factor(content.content_type, content.resist_ignore), earliest_summon=EARLIEST_SUMMON,
                w=content.normal_weight, unit=1.0,
                bad=0.0, sd=0.0, aps=1.5, avgbuff=1.0, attack_bucket_avg=0.0, charm_val=0.0, agg_damage_avg=0.0, hex_avg=0.0,
                hex_snap=lambda st: 0.0,
                avgbuff_snap=lambda charm, extra: 1.0, agg_fd_boss_only=0.0, agg_fd_norm_only=0.0, chalice_avg_boss=0.0,
                chalice_avg_norm=0.0,
                chalice_full=0.0, horn_avg=0.0, horn_full=0.0, boss_pct=0.0, norm_pct=0.0, extra_boss=1.0, extra_norm=1.0,
                player_boss=1.0, player_norm=1.0, player_uniform_boss=1.0,
                player_basic_boss=0.5, player_basic_norm=0.5, cr_total=0.0, cd_total=0.0, min_dmg=100.0, max_dmg=100.0, defense=0.0,
                def_pen=0.0, taken_bucket=0.0)


def stun_probe(content, fight, pvp_len, choice, level, summon_time_increase_pct, pin=None):
    """The companion model's stun summary for the chosen companion (None when no companion is active)."""
    if choice != "None" and level >= 1:
        return run(stub_host(content, fight, pvp_len), choice, level, summon_time_increase_pct, pin=pin)
    return None


def read_choice(inp, zero_none=True):
    """The chosen companion and its level from the inputs (validated).  ``zero_none``: the workbook's CompanionsInput has no "None" row, so
    its level reads as not unlocked (0)."""
    choice, c_level = normalise_companion(inp.raw("companion_choice"), inp.raw("companion_level"))
    if choice not in COMPANION_CHOICES:
        raise ValueError(f"unknown companion_choice {choice!r}")
    if zero_none and choice == "None":
        c_level = 0
    return choice, c_level


def stun_windows(content, fight, pvp_len, pst, choice, c_level, summon_time_inc, sens, timing=None):
    """(stun_info, stun_pin): the companion model's summary run on the stub host that carries the player's own stun entries ``pst`` (the timeline
    strip's stun vector reads ``stun_info``).  Sensitivity blocks pin candidate 0 to the summon time the MAIN sheet chose: the block's own stunned
    share / Horn Flute window use ``stun_pin`` (pinned timing), exactly as the workbook's blocks do; without a pin both are the same run."""
    stub = stub_host(content, fight, pvp_len)
    stub["maelstrom_events"] = timing
    stub["pst"] = pst
    chosen = choice if (choice != "None" and c_level >= 1) else "None"
    stun_info = run(stub, chosen, c_level, summon_time_inc)
    _pin = sens.get("comp_pin")
    stun_pin = run(stub, chosen, c_level, summon_time_inc, pin=_pin) if _pin is not None else stun_info
    return stun_info, stun_pin


def player_stun_vector(pst, content_type, fight_duration, ignore=0, timeline=None):
    """The timeline strip's share of every second the BOSS is stunned by the player's own skills: the stun-vector of ``status_timeline.pl_stun_vector`` times
    the share of a skill stun that lands on the boss of this content (``content.boss_stun_factor``: 0 in Chapter Boss / Weapon / Enhancement Dungeon / World Boss,
    where only the content's own KO windows stun it)."""
    fac = content_mod.boss_stun_factor(content_type, ignore)
    if timeline is not None and fac:
        from .timeline import timed_stuns
        rows = [dict(e, dur=e["dur"] * fac) for e in timed_stuns(timeline, pst)]
    else:
        rows = [dict(e, t0=0.0, dur=e["dur"] * fac) for e in pst]
    vec = stl.pl_stun_vector(rows, fight_duration, stl.NB_MAX)
    return vec


def horn_window(actx, monster_type, fight_duration, pvp_len, summon_time_inc, stun_pin, choice, c_level):
    """Companion!horn_uptime's timing inputs (s0, w0, d_comp, period, ts_window): the share of the player's boss DAMAGE dealt while the companion
    is out, from the candidate-0 timing of the stub-host run (which already carries the player's own stun in Breakthrough / Hero Dungeon)."""
    d_comp = 30.0 * (1 + summon_time_inc / 100)
    steady = actx.steady
    t_eff = pvp_len if monster_type == "pvp" else fight_duration
    period = max(d_comp, 90.0) if steady else t_eff
    if "s0" in stun_pin:
        s0 = stun_pin["s0"]
        w0 = stun_pin["W0"] if (choice != "None" and c_level >= 1) else 0.0     # the workbook's W_0 is 0 with no companion chosen
        ts_window = stun_pin["W0"]                                            # max(0, min(D, Tend_0 - s0)) either way
    else:                                           # no companion and no player stun: E_0 = 0 and W_0 = 0
        s0 = 0.0 if steady else max(EARLIEST_SUMMON, t_eff - d_comp)
        w0 = 0.0
        ts_window = max(0.0, min(d_comp, t_eff - s0))
    return s0, w0, d_comp, period, ts_window


def host_common(m, pre, eff, basic_b, basic_n):
    """The entries of the companion host every class fills the same way from its model state ``m`` (``pre`` / ``eff`` = the artifact Pre / Effects,
    ``basic_b`` / ``basic_n`` = the basic attack's boss / normal DPS); the class adds its own player-side values (``unit``, ``sd``, ``aps``, ...)."""
    strip = m.e_engine
    return dict(
        timeline=m.content.timeline, mt=m.monster_type, T=m.fight_duration, content=m.content_type, pvp_len=m.pvp_len, cap=m.fight.max_enemies_hit, w=m.normal_weight,
        tb0=m.content.boss_appear, boss_stun_fac=content_mod.boss_stun_factor(m.content_type, m.content.resist_ignore), earliest_summon=EARLIEST_SUMMON,
        engine_host=True, leader_level=m.level, growth_summon=GROWTH_SUMMON and not legacy_clamp_enabled(), bad=m.basic_attack_damage + m.art_basic_attack_damage,
        charm_val=pre.charm_val, hex_avg=pre.hex_avg, hex_snap=lambda st: pre.hex_v * st,
        agg_fd_boss_only=eff.agg_fd_boss_only, agg_fd_norm_only=eff.agg_fd_normal_only,
        chalice_avg_boss=eff.rows["chalice_boss"], chalice_avg_norm=eff.rows["chalice_normal"], chalice_full=eff.chalice_full,
        horn_avg=eff.rows["horn_flute"], horn_full=eff.horn_full,
        watch_per=eff.watch_per_stack, watch_max=AX.SHINY_WATCH_MAX_STACKS, watch_interval=AX.SHINY_WATCH_INTERVAL,       # Shiny Watch's companion ramp (0 = not equipped)
        extra_boss=m.extra_boss, extra_norm=m.extra_norm, player_boss=m.pb_total, player_norm=m.pn_total,
        player_uniform_boss=m.pu_total, player_basic_boss=basic_b, player_basic_norm=basic_n,
        min_dmg=m.min_damage, max_dmg=m.max_damage, defense=m.monster_defense,
        st=dict(on=m.status_on, S=m.status_effect_damage,
                mult=(list(strip["mult"]) + [1.0] * (stl.NB_MAX - strip["nb"])) if m.status_on else None,
                act=(list(strip["act"]) + [0.0] * (stl.NB_MAX - strip["nb"])) if m.status_on else None),
    )
