"""The skeleton every class model (``engine/classes/<class>.py`` ``_Model``) shares: the input reader, the content / skill-level prelude and the
small helpers whose text was identical in all twelve classes.  A class sets ``DATA`` to its ``engine/data/<class>.py`` module (unlock levels,
status-engine row sets) and implements ``_build(inp)`` / ``result()``.
"""
from . import companion as comp_mod
from . import content as content_mod
from . import factors
from . import goals
from .. import typed_artifacts
from .. import artifacts as art_mod

MAX_TIMED_FIGHT = 300       # seconds: the longest fight the timeline simulates
MAX_TIMED_PVP = comp_mod.stl.NB_MAX      # seconds: the longest timed PvP duel = the status strip's bins (75, like World Boss); a longer PvP fight stays on the averaged model


class Inputs:
    """Reads like the verify script's ``_in``: a missing / None value is 0 (an empty Excel cell)."""

    def __init__(self, d):
        self.d = d

    def __call__(self, key):
        v = self.d.get(key)
        return 0 if v is None else v

    def raw(self, key):
        return self.d.get(key)


class ModelBase:
    DATA = None          # the class's engine/data module: UNLOCK_LEVEL, STATUS_PHI_ROWS, STATUS_UNIFORM_ROWS

    # how the class composes the artifact Damage% (Hexagon Necklace) with the typed Damage: "factor" = its own multiplicative term, "additive" = one bucket
    # (Bishop); only read by ``typed_artifacts`` (the typed-includes-artifacts convention)
    TYPED_DAMAGE_COMPOSITION = "factor"

    # ramp-up of a stacking buff the damage rows assume at its maximum (Arcane Aim): average factor over the fight / that maximum, per branch (1.0 = already at the maximum)
    ramp_b = 1.0
    ramp_n = 1.0
    ramp_rows = None      # optional {row key: (boss, normal) ramp factor} on top of ramp_b / ramp_n (stack buffs that touch some rows only)

    def __init__(self, inputs):
        # ``typed_includes_artifacts`` (engine default False = the workbooks' convention): the typed stats already contain the equipped artifacts' effects, so derive
        # the character without them first; the pipeline below then adds the effects back live (engine/typed_artifacts.py)
        # Resolve before artifact stripping, potion selection and rotation planning.
        finale = content_mod.trial_finale(inputs) and not factors.legacy_clamp_enabled()
        if finale:
            inputs = dict(inputs, content_type="Chapter Boss")
        self.typed_info = None
        if inputs.get(typed_artifacts.FLAG):
            inputs, self.typed_info = typed_artifacts.strip(type(self), inputs)
        # Chapter Breakthrough: the boss / normal time weights come from the goal progress of the character's baseline (engine/common/goals.py), computed ONCE per character and carried to
        # every build of it (potion, placement, Sensitivity blocks ...) as the engine input ``_goal``; unchanged inputs = the content keeps the emphasis dropdown (Hero Dungeon, the frozen workbooks)
        inputs = goals.attach(type(self), inputs)
        if "timeline_potion" not in inputs and not inputs.get("_sens"):
            from .potion import choose_potion
            inputs = dict(inputs, timeline_potion=choose_potion(type(self), inputs))    # first MP-potion moment, by the placement objective (engine/common/potion.py); None = nothing to choose
        if "timeline_hold" not in inputs and not inputs.get("_sens"):
            from .placement import choose_hold
            hold = choose_hold(type(self), inputs)               # held long-cooldown skills (phase-aware placement); () when the content has no boss phase / no timeline
            inputs = dict(inputs, timeline_hold=hold)
            if hold:
                from .potion import choose_after_hold
                inputs = dict(inputs, timeline_potion=choose_after_hold(type(self), inputs))     # the held skills change the rotation: choose the potion again (around the first choice)
        # Choose the summon on the unassisted clock, then replay it once.
        # Pin the choice so the added casts cannot move their own cause.
        from .timeline import timeline_on
        choice, level = comp_mod.normalise_companion(inputs.get("companion_choice"), inputs.get("companion_level"))
        from .support import changes_rotation, support_plan
        if (changes_rotation(choice, level)
                and timeline_on(inputs.get("timeline_mode")) and not inputs.get("_support_probe")
                and not factors.legacy_clamp_enabled()):
            inputs = dict(inputs, **support_plan(type(self), inputs, choice, level))
        # hidden ``artifact_effect_scale`` ({artifact id: multiplier}, engine/rng_variance.py): the chance artifacts' effect in a run with better / worse luck (absent = the model's mean)
        with art_mod.effect_scales(inputs.get("artifact_effect_scale")):
            self._build(Inputs(inputs))
            if finale:
                self.notes.append(f"{inputs['chapter_stage']} is a Chapter Boss finale. The boss is present from the start.")
            if self.content.timeline:
                from .event_damage import project
                from .shields import estimate
                estimate(self, inputs)
                project(self, inputs)

    # ------------------------------------------------------------------------------------------------------------------
    def artifact_pre(self, eq, ctx):
        from ..artifacts import Pre
        from .music_box import Applications
        trace = self.raw_inputs.get("_music_box_trace")
        from .factors import legacy_clamp_enabled
        self.boss_plan = None
        if not legacy_clamp_enabled():
            from .boss_schedule import encounter, plan
            auto_box = "old_music_box" in eq and not isinstance(trace, Applications)
            self.boss_plan = plan(encounter(self.content), round(ctx.fight_duration * 1000), auto_box)
            if auto_box and self.boss_plan is not None:
                trace = Applications(tuple((at, 1.) for at in self.boss_plan.triggers))
                self.notes.append("Old Music Box uses estimated debuff contacts. "
                                  "Each contact is taken as soon as the cooldown allows.")
        pre = Pre(eq, ctx, trace if isinstance(trace, Applications) else None)
        if self.content.timeline:
            self.content.timeline.music_box = pre.music_box
        return pre

    def unlocked(self, key):
        if key == self.DATA.DPS_ROW_ORDER[0] and getattr(self, "early_basic", None):
            return True
        threshold = self.DATA.UNLOCK_LEVEL.get(key)
        return threshold is None or self.level >= threshold

    def coeff_pct(self, base, fidx, scales, job_step):
        return self.sl.coeff_pct(base, fidx, scales, job_step)

    def gated(self, pairs):
        return factors.level_gated_sum(self.level, pairs)

    def read_content(self, inp, defense=None):
        """The prelude of ``_build``: level, content type, the Sensitivity hook dict (``self.sens``, engine/sensitivity.py, vocabulary in
        engine/common/sens.py: the Sensitivity sheet's block-only terms - baked-in artifact what-ifs, passive-skill deltas, a reused timeline strip,
        a pinned summon time ...; empty without it, every hook is then a no-op), the fight (``Content``: monster type / defense / length / branch
        weight; ``defense`` overrides the Inputs value, e.g. a class whose PvP opponent has the character's own total Defense) and the skill levels.
        Returns the ``Content``."""
        level = self.level = inp.raw("level")
        if level is None:
            raise ValueError("inputs['level'] is required")
        self.content_type = inp.raw("content_type")
        if self.content_type not in content_mod.CONTENT_TYPES:
            raise ValueError(f"unknown content_type {self.content_type!r}")
        self.sens = inp.d.get("_sens") or {}
        self.row_targets = {}
        self.raw_inputs = inp.d
        stage = (inp("world_boss_stage") or 20) if self.content_type == "World Boss" else inp("chapter_stage")
        ct = self.content = content_mod.Content(self.content_type, stage, inp("defense") if defense is None else defense,
                                                inp("boss_normal_weight_choice"), extensions=inp.raw("exp_extensions"), goal=goals.coerce(inp.raw("_goal")))
        if self.content_type in content_mod.INPUT_APPLICABLE_CONTENT_TYPES["max_enemies_hit"]:
            from .geometry import apply
            apply(ct, self.DATA.__name__.split(".")[-1], level, inp)
        self.notes = ct.notes                       # appended to by the timeline projection; ``result()["notes"]`` when non-empty
        if ct.goal is not None and ct.monster_type == "breakthrough" and goals.note(ct.goal):
            self.notes.append(goals.note(ct.goal))
        from .timeline import Timeline, timeline_on
        pvp_len = inp("pvp_fight_length") or content_mod.DEFAULT_PVP_FIGHT_LENGTH
        if ct.content_type == "PvP" and timeline_on(inp("timeline_mode")) and 0 < pvp_len <= MAX_TIMED_PVP:
            ct.make_timed_pvp(pvp_len)             # timed PvP: a fixed-length single-target fight of its own length (before anything reads the fight length)
        self.monster_type = ct.monster_type
        self.normal_weight = ct.normal_weight
        self.monster_defense = ct.monster_defense
        self.fight_duration = ct.fight_duration
        if timeline_on(inp("timeline_mode")) and 0 < ct.fight_duration <= MAX_TIMED_FIGHT:
            ct.timeline = Timeline(self.DATA.__name__.split(".")[-1], inp.d,
                                   ct.fight_duration + (30 if self.content_type == "Breakthrough" else 0), boss_ms=round(1000 * ct.boss_appear))
            from .shields import ShieldTrace
            trace = inp.d.get("_shield_trace")
            if isinstance(trace, ShieldTrace) and self.content_type == "Chapter Boss" and trace.chapter == ct.chapter:
                ct.timeline.shield_durations = trace.durations(ct.timeline.duration)
            ct.timeline.stuns = {e["id"]: e["key"] for e in getattr(self.DATA, "PLAYER_STUN", ())}
        if inp.raw("_timeline_only"):             # the potion choice enumerates its candidates from the bare timeline (engine/common/potion.py)
            from .potion import TimelineOnly
            raise TimelineOnly(ct.timeline)
        self.fixed_duration_active = ct.fixed_duration_active
        self.sl = factors.SkillLevels(level, inp("skill_lvl_1st"), inp("skill_lvl_2nd"), inp("skill_lvl_3rd"), inp("skill_lvl_4th"),
                                      inp("skill_lvl_all"))
        from .early import resolve
        self.early_basic = resolve(self.DATA.__name__.split(".")[-1], level, self.sl)
        return ct

    def basic_targets(self, default):
        return self.early_basic.targets if self.early_basic else default

    def basic_hits(self, default):
        return self.early_basic.hits if self.early_basic else default

    # ---- the companion run ----
    def begin_companion(self, summon_time_inc):
        """No companion result yet; ``summon_time_inc`` = the effective Summoning Time Increase % (Inputs + Arwen's Glass Shoes)."""
        self.companion_result = None
        self.companion_dps = 0.0
        self.comp_host = None
        self.summon_time_inc = summon_time_inc

    def run_companion(self, comp_host, choice, c_level, summon_time_inc, pl_on):
        """The companion model on the finished host: when a companion is chosen (level >= 1) or the player's own stun alone makes the uplift (``pl_on``)."""
        if (choice != "None" and c_level >= 1) or pl_on:
            self.companion_result = comp_mod.run(comp_host, choice if (choice != "None" and c_level >= 1) else "None", c_level, summon_time_inc,
                                                 pin=self.sens.get("comp_pin"))
            self.companion_dps = self.companion_result["comp_blend_dps"]

    # ---- boss / normal branch timing ----
    def mp_sweet_spot(self):
        """The Total MP above which more MP adds no DPS (timed content: from the rotation, Chapter Hunt: from the steady state; None elsewhere / inside Sensitivity blocks)."""
        if self.sens:
            return None
        if self.content.timeline:
            return self.event_info.get("mp_sweet_spot")
        if self.monster_type == "normal" and not self.fight_duration and self.__dict__.get("event_info") is None:
            from .timeline import steady_sweet_spot
            return steady_sweet_spot(self.DATA.__name__.split(".")[-1], self.raw_inputs)
        return None

    def steady_data(self):
        """Chapter Hunt (continuous content, Total MP entered): the 600 s steady-state simulation of the rotation (``timeline.steady_mp``) and the skill id of each DPS row; None
        elsewhere.  Icy Soul Rock changes the simulation (MP recovery), so it is part of the cache key."""
        if self.monster_type != "normal" or self.fight_duration or not self.raw_inputs.get("total_mp"):
            return None
        steady = self.__dict__.get("_mp_steady")
        if steady is None:
            from .timeline import steady_mp, SOURCES
            steady = self._mp_steady = (steady_mp(self.DATA.__name__.split(".")[-1], dict(self.raw_inputs, total_mp=self.raw_inputs["total_mp"] + self.sens.get("mp_extra", 0)),
                                                  icy="icy_soul_rock" in self.eq), {k: sid for sid, keys in SOURCES.items() for k in keys.split()})
        return steady

    def icy_steady_stacks(self):
        """Icy Soul Rock's crit-damage stacks, time-averaged over the Chapter Hunt steady state (0 stacks below 50 % MP, 1 from 50 %, 2 from 75 %; owner, 2026-12-17: the band always
        follows the simulated MP).  None = no simulation (fixed-length content has its own windows: ``timed_artifacts.CriticalWindows``; Average mode keeps the 1.5 estimate)."""
        if "icy_soul_rock" not in self.eq:
            return None
        steady = self.steady_data()
        return None if steady is None or steady[0] is None else steady[0]["icy_stacks"]

    def mp_steady_factor(self, key):
        """Chapter Hunt (continuous content, Total MP entered): the share of this row's casts the character can pay for in steady state, times Element Amplification's Final
        Damage averaged over the attacks cast while its MP condition holds (relative to the always-on value the row already contains).  1.0 everywhere else."""
        steady = self.steady_data()
        if steady is None:
            return 1.0
        data, by_key = steady
        if data is None:
            return 1.0
        factor = data["amped"] + (1 - data["amped"]) / (1 + data["amp_fd"] / 100) if data["amp_fd"] else 1.0
        sid = data["basic_id"] if key == self.DATA.DPS_ROW_ORDER[0] else by_key.get(key)        # the basic attack costs MP too: it is the row the poor character falls back on
        return factor * (data["funded"].get(sid, 1.0) if sid is not None else 1.0)

    def timing_factors(self, key):
        b, n = self._timing_factors(key)
        f = self.mp_steady_factor(key)
        return (b, n) if f == 1.0 else (b * f, n * f)

    def _timing_factors(self, key):
        """(boss-branch, normal-branch) timing factor of a damage row: the engine's phi (rows it casts), phi_unif (uniformly spread rows)
        or, with the engine off, the uniform 1 + Status Effect Damage x stunned share.  Normal branch: always the uniform stun factor."""
        rb, rn = self.ramp_b, self.ramp_n
        if self.ramp_rows and key in self.ramp_rows:
            rb, rn = rb * self.ramp_rows[key][0], rn * self.ramp_rows[key][1]
        fn = (1 + self.status_effect_damage / 100 * self.stf_n) * self.ph_n * rn
        if self.status_on:
            if key in self.DATA.STATUS_PHI_ROWS:
                return self.phi_rows.get(key, 1.0) * rb, fn
            if key in self.DATA.STATUS_UNIFORM_ROWS:
                return self.phi_unif * rb, fn
            return rb, fn
        return (1 + self.status_effect_damage / 100 * self.stf_b) * self.ph_b * rb, fn

    def arcane_aim_ramp(self, per_stack_pct, aps, normal_targets, max_stacks=5, chance=0.25):
        """(boss, normal) average of Arcane Aim's compounded Final Damage over the fight / its value at ``max_stacks`` (the damage rows assume the maximum all the time).  Every attack rolls
        ``chance`` once per enemy hit (boss / PvP: one enemy; normal monsters: ``normal_targets``), the stacks refresh together and are never lost inside the fight (user, 2026-12-06),
        so the buff starts from 0 stacks at the beginning of a timed fight / PvP and reaches the maximum after a few seconds on a pack, ~15 s on one boss.  Continuous hunting: 1.0."""
        if per_stack_pct <= 0 or aps <= 0:
            return 1.0, 1.0
        top = (1 + per_stack_pct / 100) ** max_stacks
        pvp = self.monster_type == "pvp"
        rb = self.fight.stack_ramp_avg(aps * chance, max_stacks, per_stack_pct) / top
        rn = self.fight.stack_ramp_avg(aps * chance * (1 if pvp else max(1, normal_targets)), max_stacks, per_stack_pct) / top
        return rb, rn

    # ---- the result dict ----
    @classmethod
    def compute_result(cls, inputs):
        """What a class module's ``compute`` returns: ``result()`` of the evaluated model and, for a timed fight whose plan holds casts or fixes an order, ``timeline.plan_vs_plain``
        (engine/common/plain_reference.py).  Only this plain ``compute`` pays the one extra plain-rotation evaluation: Sensitivity / cube / equipment paths call ``result()`` themselves."""
        from .plain_reference import attach
        model = cls(inputs)
        return attach(cls, inputs, model, model.result())

    def row_dps(self, key):
        """Blended DPS of one damage row (the class's basic-attack row is a plain attribute, the others live in ``skill_dps``)."""
        raise NotImplementedError

    def derived_extra(self):
        """The class's own entries of ``result()["derived"]`` (they sit between ``cast_rate`` and the stunned shares)."""
        raise NotImplementedError

    def dps_triple(self):
        """``(total_dps, boss_dps, normal_dps)`` EXACTLY as ``result()`` reports them (same operands, same order: bit-identical), without building the rest of the result - the rows, the companion block, the
        artifact report and, in Breakthrough, the Codex replay that ``result()`` attaches to ``event_info`` (two full replays of the clear: 12 % of a cube pricing run, KNOWN_GAPS "Cube pricing speed").  What the
        Sensitivity blocks read (``sensitivity._Base.block``): a block never shows the result, it only compares three numbers."""
        cr = self.companion_result
        return (self.total_dps, self.pb_total + (cr["comp_boss_dps"] if cr is not None else 0.0), self.pn_total + (cr["comp_norm_dps"] if cr is not None else 0.0))

    def result(self):
        D = self.DATA
        total = self.total_dps
        if hasattr(self, "pack_samples") and "rush_replay" not in self.event_info:
            from .rush_replay import report
            replay = report(self)
            if replay:
                self.event_info["rush_replay"] = replay
        rows = []
        for key in D.DPS_ROW_ORDER:
            if self.content.timeline:
                share = self.event_rows[key]
                dps = self.monster_blend(*share)
            else:
                dps = self.row_dps(key)
                share = self.ledger.branch_share(key, dps)
            name = self.early_basic.name if self.early_basic and key == D.DPS_ROW_ORDER[0] else D.SKILL_NAMES[key]
            rows.append(dict(key=key, name=name, dps=dps, share=(dps / total if total else 0.0),
                             boss_dps=(share[0] if share else 0.0), normal_dps=(share[1] if share else 0.0),
                             unlocked=self.unlocked(key)))
        companion = None
        cr = self.companion_result
        if cr is not None:
            w = self.normal_weight
            companion = dict(
                choice=self.companion_choice, level=self.companion_level, dps=self.companion_dps,
                boss_dps=cr["comp_boss_dps"], normal_dps=cr["comp_norm_dps"], share=(self.companion_dps / total if total else 0.0),
                damage=(1 - w) * cr["dmg_b"] + w * cr["dmg_n"], uplift=(1 - w) * cr["upl_b"] + w * cr["upl_n"],
                # DPS split of ``dps``: the companion's own damage and what it does for the player (stun uplift, buff snapshots, boss-phase extension)
                own_dps=(1 - w) * cr["own_boss_dps"] + w * cr["own_norm_dps"], own_boss_dps=cr["own_boss_dps"], own_normal_dps=cr["own_norm_dps"],
                effects_dps=self.companion_dps - ((1 - w) * cr["own_boss_dps"] + w * cr["own_norm_dps"]),
                effects_boss_dps=cr["comp_boss_dps"] - cr["own_boss_dps"], effects_normal_dps=cr["comp_norm_dps"] - cr["own_norm_dps"],
                best_candidate=cr["best"], summon_time_s=cr["s"], window_s=cr["W"],
                details={k: v for k, v in cr.items() if isinstance(v, (int, float, str, bool))},
            )
        boss = self.pb_total + (companion["boss_dps"] if companion else 0.0)
        normal = self.pn_total + (companion["normal_dps"] if companion else 0.0)
        # Shares shown in the app: each phase's own share of its DPS, weighted by the phase's time share (CLAUDE.md bug 9: dollars of the pack phase, which hits many
        # more targets, must not drown the boss phase).  ``share`` stays the dollar share of Total DPS.
        wt = self.normal_weight
        def phase_share(b, n):
            return (1 - wt) * (b / boss if boss else 0.0) + wt * (n / normal if normal else 0.0)
        for row in rows:
            row["phase_share"] = phase_share(row["boss_dps"], row["normal_dps"])
        if companion:
            companion["phase_share"] = phase_share(companion["boss_dps"], companion["normal_dps"])
            companion["own_phase_share"] = phase_share(companion["own_boss_dps"], companion["own_normal_dps"])
            companion["effects_phase_share"] = phase_share(companion["effects_boss_dps"], companion["effects_normal_dps"])
        art = self.art_effects.report()
        if self.typed_info is not None and (self.typed_info["base"] or self.typed_info["notes"]):
            art["typed"] = dict(includes_artifacts=True, notes=list(self.typed_info["notes"]), typed=dict(self.typed_info["typed"]),
                                base=dict(self.typed_info["base"]), amounts={k: dict(v) for k, v in self.typed_info["amounts"].items()})
        art.update(horn_flute_uptime=self.art_ctx.horn_uptime, extra_boss_multiplier=self.extra_boss, extra_normal_multiplier=self.extra_norm,
                   hexagon_charm=dict(hex_per_stack=self.art_pre.hex_v, hex_average=self.art_pre.hex_avg, charm_full=self.art_pre.charm_val,
                                      charm_average=self.art_pre.charm_avg, phase_factor_boss=self.ph_b, phase_factor_normal=self.ph_n))
        return dict(
            total_dps=total,
            **({"timeline": self.event_info} if self.content.timeline else {}),
            **({"notes": list(self.notes)} if self.notes else {}),
            mp_sweet_spot=self.mp_sweet_spot(),
            artifacts=art,
            player_dps=self.player_dps,
            boss_dps=boss,
            normal_dps=normal,
            # the time weights the two branches count with (owner, 2026-12-23: the app shows the boss and the normal-monster DPS, never their dollar blend ``total_dps``):
            # both strictly between 0 and 1 = a blended fight (Breakthrough / Hero Dungeon), (1, 0) a boss fight or a PvP duel, (0, 1) a pack fight
            weights=dict(boss=1 - self.normal_weight, normal=self.normal_weight),
            # Chapter Breakthrough (production engine): the goal progress the weights come from (engine/common/goals.py); absent elsewhere
            **({"goals": goals.report(self.content.goal)} if self.content.goal is not None and self.monster_type == "breakthrough" else {}),
            player_boss_dps=self.pb_total,
            player_normal_dps=self.pn_total,
            skills=rows,
            companion=companion,
            engine_on=self.status_on,
            engine=dict(casts=dict(self.engine_n), phi_unif=self.phi_unif, phi_rows=dict(self.phi_rows)) if self.status_on else None,
            derived=dict(
                attack=self.attack, stat_damage=self.stat_damage, actions_per_second=self.actions_per_second, cast_rate=self.cast_rate,
                **self.derived_extra(),
                stunned_share_boss=self.stf_b, stunned_share_normal=self.stf_n,
                # computed Inputs rows
                monster_type=self.monster_type, chapter=self.content.chapter, stage=self.content.stage,
                breakthrough_normal_weight_pct=self.content.breakthrough_normal_weight_pct,
                breakthrough_stage_index=self.content.breakthrough_stage_index, monster_defense=self.monster_defense,
                fight_duration=self.fight_duration, normal_weight=self.normal_weight, fixed_duration_active=self.fixed_duration_active,
            ),
        )

    # ---- helpers shared by several (not all) classes ----
    def haste(self, base, haste):
        """Cooldown with a level-gated haste factor: ``(base * factor) if level >= threshold else base``."""
        return (base * haste[1]) if haste and self.level >= haste[0] else base

    def maple_mult(self, key):
        if key not in self.DATA.MAPLE_TARGETS:
            return 1.0
        return 1 + (self.DATA.MAPLE_TARGETS[key] / 10) * (self.maple_factor / 1000) / 100

    def monster_blend(self, boss_val, normal_val):
        if self.monster_type == "pvp":
            return boss_val
        return (1 - self.normal_weight) * boss_val + self.normal_weight * normal_val

    def passive_pct(self, key):
        """A passive's own contribution - 0 while locked."""
        p = self.DATA.PASSIVES[key]
        return self.coeff_pct(p["base"], p["fidx"], p["scales"], p["job_step"]) if self.unlocked(key) else 0.0

    def tier(self, spec):
        """Resolve a ``(default, (threshold, value))`` tier at the character's level; a plain value is returned unchanged."""
        if isinstance(spec, tuple):
            default, (threshold, value) = spec
            return value if self.level >= threshold else default
        return spec

    def cast_rate_py(self, key):
        """Casts per second of an action-costing skill: the engine's count with the engine on, else the exact / steady-state count."""
        if key in self.engine_n and self.fight.fixed_duration_active:
            return self.engine_n[key] / self.fight_duration
        eff = self.fight.eff_cooldown(self.skills[key]["cooldown"], self.skills[key]["costs_action"])
        return self.fight.non_buff_casts(eff) / self.fight_duration if self.fight.fixed_duration_active else 1 / eff

    def buff_avg(self, pct, duration, cooldown, costs_action):
        return pct * self.fight.buff_uptime(cooldown, duration, costs_action)

    def branch_multipliers(self, mastery_boss, mastery_normal, targets):
        """(boss branch, normal branch) multiplier of a row: each branch gets its own full (1+damage%/100) [x target count for normal]."""
        # outside the Boss/Normal Damage% buckets the artifacts add boss-only / normal-only multipliers (Reindeer's Spear, Contract of Darkness,
        # branch Final Damage), applied even in PvP (extra_boss / extra_norm are exactly 1.0 with no such artifact equipped)
        if self.monster_type == "pvp":
            return 1.0 * self.extra_boss, 1.0 * self.extra_norm
        targets = min(targets, self.fight.max_enemies_hit)
        boss_term = self.boss_damage + mastery_boss + self.monster_dmg_bonus + self.art_boss_damage
        normal_term = self.normal_damage + mastery_normal + self.monster_dmg_bonus + self.art_normal_damage
        return (1 + boss_term / 100) * self.extra_boss, (1 + normal_term / 100) * targets * self.extra_norm
