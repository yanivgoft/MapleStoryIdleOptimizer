"""Sensitivity / stat values (class-agnostic core; FP-Mage and Dark Knight have specs): everything the workbook's ``Sensitivity`` sheet top section and
the Summary 'Marginal DPS & Stat Value' block provide, in plain Python and with the SAME numerics.

    from engine import sensitivity
    from engine.classes import fp_mage
    out = sensitivity.run(fp_mage, inputs)                               # everything
    out = sensitivity.run(fp_mage, inputs, which=["stats", "cdr"])       # a selection

``run_iter(class_module, inputs, which)`` yields the same tables as a stream of events ``(part, kind, payload)`` (``plan`` / ``base`` / ``row`` / ``part`` / ``done``, cheap rows first; the web's
progress bar and the API's ``?stream=1`` read it); ``run`` is that stream in table order (``assemble``), so both give bit-identical tables (KNOWN_GAPS "Streamed stat values").

``which`` (default all): ``"stats"`` (the continuous stats of the class's sweep, one +1 step each), ``"artifacts"`` (the 36 equip-toggle rows + ranking),
``"companions"`` (Companion Comparison table), ``"summon_time"`` (Summoning-Time potential-lines table), ``"cdr"`` (CDR milestone sweep).
The result is JSON-serialisable.  ``STAT_SWEEP`` / ``STAT_LIST`` / ``ARTIFACT_TOGGLES`` expose the (FP-Mage) sweep metadata for a UI; ``meta(class_module)`` /
``stat_sweep(class_module)`` the class's own.

Class-agnostic design: everything that differs between classes lives in a SPEC (``engine/sens_specs/<class>.py``, data: stat list, rebuild / search keys,
main-stat conversion, passive-level deltas, ...) and in the class module's ``model(inputs)``, which honours the ``inputs["_sens"]`` hooks of
``engine/common/sens.py``.  This module only builds the block inputs / hook values from a spec and combines the results; see engine/README.md
"How to add a class to the sensitivity engine".

How a "block" is evaluated
--------------------------
The workbook builds, per swept stat, a full private copy of the Calc + Summary pipeline with ONE Inputs value replaced by its New Value
(``build_stat_block``) and compares that block's Total DPS with the main sheet's.  Here a block is one more ``fp_mage.model()`` run on the
same inputs with that value replaced - plus the block-only terms the workbook adds (they are NOT part of a plain re-run; passed to the model
through ``inputs["_sens"]``, see ``fp_mage._build``):

* **flat_int / int_pct** - the main stat's FLAT-ATTACK channel (CLAUDE.md bug 7: 1 INT = 1 Attack, 1 LUK = 0.25 Attack, added before ATTACK%) next to the
  STAT_DAMAGE channel; ``compute()`` never applies it (the typed Flat ATTACK is assumed to include it).  ``mainstat_attack_delta``.
* **skill_lvl_2nd / 3rd / all** - Spell Mastery (Min Damage) and Magic Critical (Crit Rate / Crit Damage): their contribution is baked into the Inputs, only the
  DELTA of their level-dependent value is added in a block (the main sheet applies none of them).
* **crit_rate** with Book of Ancient equipped - its dependent Crit Damage (pct of the crit-rate change); **attack_speed** with Athena's Gloves / Bottle of Emotion
  equipped - their dependent Max Damage / Final Damage (all "baked into Inputs" artifacts keep their typed value, only the delta is modelled).
* **Equip toggles of the baked-in artifacts** (Book of Ancient, Athena's Gloves, Clear Spring Water, Soul Pouch, Lit Lamp, Star Rock, Cursed Doll, Shamaness
  Marble, Bottle of Emotion's Final Damage, Reindeer's base Def Pen) - equipping changes nothing in ``compute()`` (the user types the stat in), but the Equip row
  computes the what-if gain exactly as the blocks do (signed: adding when unequipped, removing when equipped).
* **Timeline strip and companion summon time**: since 2026-12-14 EVERY block re-solves the strip and re-searches the three summon candidates (the workbook reused the
  main strip for stats outside ``STATUS_REBUILD_KEYS`` and pinned candidate 0 outside ``COMPANION_FULL_SEARCH_KEYS``; the engine has the compute to be exact, and the
  pins were the source of the last equip-row residuals, e.g. ~5e-5 with Horn Flute).  The two key sets stay in the specs as documentation of which stats move timing.

Consequences of those semantics (reproduced on purpose, golden-checked; the rows still carry ``strip_reused`` / ``summon_time_pinned``, now always False):
(1) in Breakthrough / Hero Dungeon the blended RELATIVE gain is not the dollar delta of the two real states (bug 9, by design); (2) the workbook's companion chain
computes a permanent effect's uptime at a FRACTIONAL window (summoning time not a whole number of seconds) with a ~1.6e-9 relative precision loss ((a+b-|a-b|)/2 with
the 1e9 NEVER sentinel) - the engine is exact there.  (Until 2026-11-19 two more were listed here, both fixed: the level stats reused the main strip in KO contents,
and removing a baked-in Final Damage artifact was additive in the artifact bucket.)

The reported gain blends the two branches' RELATIVE growth by the time weight (CLAUDE.md bug 9): ``ratio = (1-w) boss_new/boss_base + w normal_new/normal_base``,
``DPS gain = Total x (ratio - 1)``, ``% gain = ratio x 100``, ``units per +1% = 1 / (% gain - 100)``.  Equip toggles use the direction-invariant convention of
CLAUDE.md item 15 (in blended content the equipped row inverts the per-branch removal ratios before blending: ``artifact_row``).
``inputs['typed_includes_artifacts']`` (the API default): the typed stats already contain the equipped artifacts, ``_Base`` evaluates every block on the character WITHOUT them
(``engine/typed_artifacts.py``), so the equip toggles are what-ifs on that base and Current / New of the stat table still show the typed numbers.  ``naive=True`` evaluates every block as a plain re-run instead (for documenting the differences; ``semantic_differences``).
"""
import copy
import math
import time

from .classes import fp_mage as _fp
from .common import companion as comp_mod
from .common import content as content_mod
from .common import factors
from .common import mp_pressure
from .common import timeline as timeline_mod
from .common import weight_band as WB
from .data import artifacts as AD
from . import artifacts as art_mod
from . import potentials
from . import rng_variance
from . import typed_artifacts
from . import sens_specs

# ----------------------------------------------------------------------------------------------------------------------------------------------
# sweep metadata (key, label, type) - the builder's STAT_SWEEP, in the same order.  The module-level names are FP-Mage's (public API); every class has its own in its spec
# ----------------------------------------------------------------------------------------------------------------------------------------------
_FP_SPEC = sens_specs.get("fp_mage")
STAT_LIST = [tuple(e) for e in _FP_SPEC.stat_list]
# Engine-only stat rows (not in the frozen workbooks' STAT_SWEEP): MP.  The model sees only Total MP; a flat point adds (1 + MP%/100) to it and one percentage point of MP %
# adds Total / (1 + MP%/100) / 100 (``_stat_sens`` -> ``_sens["mp_extra"]``).  Shown only when Total MP is entered.
ENGINE_STATS = (("mp_flat", "Max MP (flat)", "flat"), ("mp_pct_equips", "Max MP %", "pct"))
# MP is spent in whole casts, so DPS is a staircase of MP: the per-unit value is the AVERAGE of the gain per unit at +100, +300, +500 and +1000 Total MP (owner, 2026-12-16)
MP_PROBES = (100, 300, 500, 1000)
# Skill Level rows with a Total MP entered: +1 level raises every skill's MP cost (it scales with the same level as the damage), and whole casts / the Element Amplification threshold make a single
# step jump (even below 0); the per-level gain is averaged over these level probes like the MP rows.  (A mage in a timed fight reads each probe as the level's DAMAGE with the MP economy frozen times
# the MP cost priced on the plan's own events: ``engine/common/mp_pressure.py``, ``_Base.block``.)
LEVEL_PROBES = (5, 10, 20)
ENVELOPE = True        # the monotone pool envelope of the skill-level / Attack Speed rows (owner, 2026-12-25); False = the raw rows (measurement and the test that compares them)
# A pinned cast waits for its floor instead of letting a basic attack run past it (``timeline.Pin``): the carried plan of a probe whose costs / speed move the basic-attack grid by a few ms then IDLES for
# up to a whole basic attack at every pin (owner profile, +20 levels: four 570 - 600 ms gaps = four basic attacks, 2.4 % of the DPS - three quarters of what the probe 'lost' to the higher MP costs;
# the real MP effect was 7 more basic attacks without Element Amplification).  Every probe of an MP-sensitive row is therefore also played with this slack (a basic attack may run up to this share of its length
# past a pinned cast: ~150 ms late, the cast grid of a player) and the row takes the better by the weighted objective (KNOWN_GAPS "MP-aware rotation").  Skill levels / Max MP of a character priced by
# ``mp_pressure.economy`` do not need it (frozen economy, no carried-plan MP effect); Buff Duration, summon time and every character without that price keep it.
PROBE_PIN_SLACK = 0.25
# Attack Speed in a timed fight: a cast lands a little earlier / later, so the cast alignment (boss spawn, stun windows, holds, potion) steps; a single +1 point reads the step, not the slope.
# The per-point gain is averaged over these probes (points added).
ATTACK_SPEED_PROBES = (8, 16)
ENGINE_SEMANTICS = {"mp_flat": "average gain per flat MP point over +100, +300, +500 and +1000 Total MP (MP is spent in whole casts, so one point alone rarely changes anything)",
                    "mp_pct_equips": "average gain per percentage point of MP % over +100, +300, +500 and +1000 Total MP; the base MP is Total MP / (1 + MP % of your equipment and potential lines)"}
STEP_TEXT = {"flat": "+1", "pct": "+1 percentage point", "level": "+1 skill level", "mult": "x1.01 (multiplicative source)",
             "dr150": "+1 combined by diminishing returns (factor 150)", "dr100": "+1 combined by diminishing returns (factor 100)"}
# what differs between a block and a plain re-run of compute() with the value changed (documentation, exposed to the UI)
SEMANTIC_NOTES = dict(_FP_SPEC.semantics)


def _spec_of(class_module_or_spec):
    """The SensSpec of a class module (by ``CLASS_ID``) or a spec itself; NotImplementedError when the class has none."""
    if hasattr(class_module_or_spec, "stat_list"):
        return class_module_or_spec
    cid = getattr(class_module_or_spec, "CLASS_ID", None)
    spec = sens_specs.get(cid)
    if spec is None:
        raise NotImplementedError(f"engine.sensitivity is not implemented for {cid!r} (no spec in engine/sens_specs)")
    return spec


def stat_sweep(class_module_or_spec):
    """The class's sweep metadata [{key, label, type, step, semantics}] (what the UI renders; the order of the builder's STAT_SWEEP stat entries)."""
    spec = _spec_of(class_module_or_spec)
    return [dict(key=k, label=lab, type=t, step=STEP_TEXT[t], semantics=spec.semantics.get(k)) for k, lab, t in spec.stat_list]


def engine_stat_sweep():
    """The engine-only MP stat rows' metadata (appended to ``meta()`` / the API's sensitivity meta; ``stat_sweep`` stays the workbooks' list)."""
    return [dict(key=k, label=lab, type=t, step=STEP_TEXT[t], semantics=ENGINE_SEMANTICS.get(k)) for k, lab, t in ENGINE_STATS]


STAT_SWEEP = stat_sweep(_FP_SPEC)
ARTIFACT_TOGGLES = [dict(key=k, label=lab, rank=AD.ARTIFACT_RANK[k], effect=art_mod.effect_kind(k),
                         no_dps_effect=k in AD.ARTIFACT_NO_DPS_EFFECT, reason=AD.ARTIFACT_NO_DPS_EFFECT.get(k))
                    for k, lab in AD.ARTIFACT_LABELS.items()]

CDR_SWEEP_VALUES = [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0]
# stat sweeps whose block re-solves the Status/KO strip / blocks that search the summon-time candidates again: FP-Mage's lists (public names; every class has its own in its spec)
STATUS_REBUILD_KEYS = list(_FP_SPEC.status_rebuild_keys)
COMPANION_FULL_SEARCH_KEYS = tuple(_FP_SPEC.companion_full_search_keys)
# "Companion Summoning Time Increase %" potential lines (boots), value per rarity tier (companion_model.POTENTIAL_LINE_TIERS: a copy, checked by the tests)
POTENTIAL_LINE_TIERS = [("Epic", 5), ("Unique", 8), ("Legendary", 12), ("Mystic", 20)]
POTENTIAL_MAX_LINES = 3


def potential_line_totals():
    """{total %: sorted descriptions} over every combination of 1-3 summoning-time lines that can share one potential (copy of companion_model's)."""
    out = {}
    for i, (tier, v) in enumerate(POTENTIAL_LINE_TIERS):
        vals = sorted({v} | ({POTENTIAL_LINE_TIERS[i - 1][1]} if i > 0 else set()), reverse=True)

        def rec(prefix, start, remaining):
            if prefix:
                out.setdefault(sum(prefix), set()).add(f"{tier}: " + "+".join(str(x) for x in prefix))
            if remaining:
                for j in range(start, len(vals)):
                    rec(prefix + [vals[j]], j, remaining - 1)
        rec([], 0, POTENTIAL_MAX_LINES)
    return {k: sorted(v) for k, v in sorted(out.items())}


COMPANION_POT_TOTALS = [0] + list(potential_line_totals().keys())

LEVEL_KEYS = ("skill_lvl_1st", "skill_lvl_2nd", "skill_lvl_3rd", "skill_lvl_4th", "skill_lvl_all")
# Stat rows that can only HELP (owner, 2026-12-24: "decreasing cooldown can only benefit us, as we could always delay casting back to the previous value"): the value of such a row is the BETTER of the probe
# and of the baseline schedule replayed at the changed stat (``_Base.never_worse_block``).  ``SCHEDULE_BLIND_KEYS``: stats a replayed schedule cannot feel at all - every cast of the replay waits for its
# own pin, so a shorter cooldown moves none of them - the baseline itself is one more candidate (an exact one).
NEVER_WORSE_KEYS = ("skill_cooldown_decrease", "buff_duration_increase_pct", "companion_summon_time_increase_pct")
SCHEDULE_BLIND_KEYS = ("skill_cooldown_decrease",)
MIN_VERIFY = 1e-3         # a chain change the curves promise less than this share of the objective is not worth a model build (``_Base.cooldown_block``)
JOINT = False            # play the best proposal of every skill together as one more candidate (owner decision pending: 'no synergy validation across skills')
MAX_VERIFY = 5            # chain changes played with the model per Skill Cooldown Decrease value (the best-promising first)
OWN_COMPANION_KEYS = ("companion_summon_time_increase_pct",)          # the stat moves the companion's own window: the replay does not pin its summon (``comp_pin``)
# Blocks that change the ROTATION (its MP cost, cast speed or cooldowns: these keys, ``_sens["mp_extra"]``, or an artifact toggle = ``_sens["eq"]``): the pricing candidates of ``block_or_loose`` and the
# work estimate of the stream read them.  The MP potion needs nothing from a block: the constant rule (``timeline.trigger_for``) follows the changed character by itself (KNOWN_GAPS "Constant MP potion rule 2026-12-24").
ROTATION_ARTIFACTS = ("icy_soul_rock", "athena_gloves", "shamaness_marble")       # the artifacts that change the player's rotation itself (MP recovery, attack speed, buff duration); a test checks no other one does
ROTATION_KEYS = LEVEL_KEYS + ("total_mp", "attack_speed", "skill_cooldown_decrease", "buff_duration_increase_pct")


# ----------------------------------------------------------------------------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------------------------------------------------------------------------
def _num(v):
    return 0 if v is None else v


def supports(class_module):
    """Does this class have a Sensitivity spec AND a ``model`` entry (what ``api.registry`` asks)?"""
    return sens_specs.get(getattr(class_module, "CLASS_ID", None)) is not None and callable(getattr(class_module, "model", None))


def meta(class_module):
    """Static metadata of a class's tables (what a UI needs without computing)."""
    spec = _spec_of(class_module)
    return dict(class_id=spec.class_id, parts=list(PARTS), stats=stat_sweep(spec) + engine_stat_sweep(), artifacts=list(ARTIFACT_TOGGLES), cdr_values=list(CDR_SWEEP_VALUES))


def _add(sens, key, value):
    """sens[key] += value (hooks of several passives / artifacts may share a key)."""
    sens[key] = sens.get(key, 0.0) + value


def _new_value(kind, cur, extra=0.0):
    """Override expression of the stat sweeps (override_expr_for).  ``extra``: the live additive source sharing a "mult" stat's bucket (``SensSpec.mult_extra``)."""
    if kind == "dr150":
        return (1 - (1 - cur / 150) * (1 - 1 / 150)) * 150
    if kind == "dr100":
        return (1 - (1 - cur / 100) * (1 - 1 / 100)) * 100
    if kind == "mult":
        return (((1 + (cur + extra) / 100) * 1.01) - 1) * 100 - extra
    return cur + 1


def _ratio_div(new, base):
    """IFERROR(new / base, 1)."""
    return new / base if base != 0 else 1.0


def resolve_stars(inputs):
    """``({artifact id: resolved star 0..5}, {artifact id: unlocked?})`` for ALL artifacts: the equipped slots' stars, else ``inputs['artifact_stars']``
    ({id: 0..5 | None | 'Not Unlocked'}), else the workbook's default by rank (Epic 5, Unique 3, Legendary Not Unlocked)."""
    raw_slots = {}
    for a in inputs.get("artifacts") or []:
        if a is None:
            continue
        key = a.get("key") if isinstance(a, dict) else a
        key = art_mod.LABEL_TO_KEY.get(key, key)
        if key in AD.ARTIFACT_LABELS and key not in raw_slots:
            raw_slots[key] = a.get("star") if isinstance(a, dict) else None
    given = inputs.get("artifact_stars") or {}
    stars, unlocked = {}, {}
    for key in AD.ARTIFACT_LABELS:
        if key in raw_slots:
            s = raw_slots[key]
        elif key in given:
            s = given[key]
        else:
            s = art_mod.default_star(key)
        nu = s is None or s == "Not Unlocked"
        stars[key] = 0 if nu else int(s)
        unlocked[key] = not nu
    return stars, unlocked


def _choose_plan(class_module, inputs):
    """Put the baseline PLAN into ``inputs`` (in place): the phase placement ``timeline_hold``, chosen by the placement objective (never by Total DPS) unless the inputs already carry one (memoised search:
    engine/common/placement.py).  The MP potion is no part of a plan any more: the constant rule of ``timeline.trigger_for``.  The only place that does it: ``_Base`` and ``baseline_plan`` share it."""
    if "_goal" not in inputs:
        # Breakthrough: ONE pair of boss / normal weights per character, taken at the current setup (engine/common/goals.py): every block, row and pricing path reads this number
        from .common import goals
        inputs.update(goals.attach(class_module.model, inputs))
    if "timeline_hold" not in inputs:
        from .common.placement import choose_hold
        inputs["timeline_hold"] = choose_hold(class_module.model, inputs)          # every block compares the same phase placement
    return inputs


def baseline_plan(class_module, inputs):
    """The ``timeline_hold`` a ``_Base`` of ``inputs`` plays (the typed-artifact strip first, then the search: cheap right after a build, it is memoised).  What the API's pool hint carries so that
    another server instance can build the same character without searching again (``_Base(dict(inputs, timeline_hold=...))`` is the same model)."""
    stripped, _info = typed_artifacts.strip_if_flagged(class_module, dict(inputs))
    stripped.pop("_sens", None)
    _choose_plan(class_module, stripped)
    return stripped["timeline_hold"]


def stun_signature(timeline):
    """What a fight's stuns look like to a comparison: ``((list, source), count)`` pairs, sorted - ``list`` = ``stun_events`` (the boss) / ``pack_stun_events`` (the pack), ``source`` = who stunned
    (Player / Companion) - from the ``timeline`` block of ``result()`` (None / no timeline: ``()``).  A total that LOSES a stun against the baseline's signature is a knife-edge of the companion's
    action grid, not a sample of what more speed does (``engine/smoothing.py`` ``STEP``)."""
    out = {}
    for name in ("stun_events", "pack_stun_events"):
        for event in (timeline or {}).get(name) or ():
            key = (name, str(event[0]))
            out[key] = out.get(key, 0) + 1
    return tuple(sorted(out.items()))


class _Base:
    """The evaluated main model + everything the blocks read from it (``class_module`` defaults to FP-Mage)."""

    def __init__(self, inputs, naive=False, class_module=None):
        self.module = class_module if class_module is not None else _fp
        self.spec = _spec_of(self.module)
        self.inputs = dict(inputs)
        self.inputs.pop("_sens", None)
        # typed stats that already include the equipped artifacts (inputs["typed_includes_artifacts"]): the blocks are what-ifs on the character WITHOUT them, derived
        # ONCE here (the flag is cleared in ``self.inputs`` so no block strips again); ``typed_inputs`` keeps what the user typed (the tables' Current / New columns)
        self.typed_inputs = self.inputs
        self.inputs, self.typed_info = typed_artifacts.strip_if_flagged(self.module, self.inputs)
        self.naive = naive
        _choose_plan(self.module, self.inputs)             # every block compares the same phase placement (by the objective)
        if "_goal" in self.inputs:
            self.typed_inputs = dict(self.typed_inputs, _goal=self.inputs["_goal"])      # the what-if baselines built from the typed values (levels, Attack Speed re-plans) read the SAME boss / normal weights
        self.model = self.module.model(dict(self.inputs, _sens={"want_comp_host": True}))
        m = self.model
        self.total = m.total_dps
        res = m.result()
        self.boss_only, self.normal_only = res["boss_dps"], res["normal_dps"]
        self.w = m.normal_weight
        self.eq = dict(m.eq)
        self.strip = (m.e1, m.e_engine) if (m.status_on and m.e1 is not None) else None
        cr = m.companion_result
        self.pin = (cr["s"], cr["E"]) if cr is not None else None
        self.stars, self.unlocked = self._resolve_stars()

    # ---- artifact stars (ArtifactsInput) ----
    def _resolve_stars(self):
        return resolve_stars(self.inputs)

    # ---- block evaluation ----
    def _block_inputs(self, overrides=None, sens=None, free_levels=False):
        """The model inputs of one block: the main inputs with ``overrides`` and the block-only terms ``sens`` (``_sens``).  ``free_levels``: the skill levels of the what-if are valued as if the MP were unlimited
        (the PRICING of skill-level lines, ``line_pricing.LineRunner``): every cast's cost and MP Eater's recovery stay at the baseline's levels, for every class with a Total MP."""
        d = dict(self.inputs)
        if overrides:
            d.update(overrides)
        if self.naive:
            d["_sens"] = {k: v for k, v in (sens or {}).items() if k == "eq"}
        else:
            s = dict(sens or {})
            # Every block re-solves the timeline strip and searches the companion's summon time again (2026-12-14): a block is then exactly what a full model run of the changed
            # inputs gives.  The workbook blocks reused the main sheet's strip and pinned its summon choice unless the stat moved them (``rebuild`` / ``full_search``, kept as
            # arguments and as the ``naive`` semantics; the reuse left offsets - Horn Flute +1.3 %, Charm's row -10 % - and was an Excel limitation, not game behaviour)
            if self.spec.pin_monster_defense:
                s["monster_defense"] = self.model.monster_defense
            if not self.spec.reindeer_dose_in_rows:
                s["def_pen_dose_rows"] = False
            if self.spec.passive_deltas_in_model:      # the class module adds ``own passive value - the main model's`` itself (Paladin, see SensSpec)
                s["passive_ref"] = self.model.passive_values
            levels_moved = bool(overrides) and any(_num(v) != _num(self.inputs.get(k)) for k, v in overrides.items() if k in LEVEL_KEYS)
            if mp_pressure.economy(self) is not None:
                # a character whose MP cost is priced analytically (engine/common/mp_pressure.py): the block carries the DAMAGE of a skill-level what-if with the MP economy (every cast's cost, MP Eater's
                # recovery) frozen at the baseline's levels - a clean number - and plays the baseline's pool; the MP a level / the pool changes is priced by ``_Base.mp_change`` on top (``block``)
                if levels_moved:
                    s["mp_cost_levels"] = tuple(_num(self.inputs.get(k)) for k in timeline_mod.LEVEL_FIELDS)
                s.pop("mp_extra", None)
            elif free_levels and levels_moved and _num(self.inputs.get("total_mp")) > 0:
                s["mp_cost_levels"] = tuple(_num(self.inputs.get(k)) for k in timeline_mod.LEVEL_FIELDS)          # (every other class with a Total MP: the same frozen economy, no analytic price on top)
            d["_sens"] = s
        return d

    # ---- placement plans of a changed block (the optimum a player would find there; ``engine/smoothing.py`` Attack Speed) ----
    def plan_inputs(self, overrides=None, sens=None):
        """The block's inputs WITHOUT the baseline's plan (``timeline_hold``): what a placement search at the changed inputs starts from."""
        d = self._block_inputs(overrides, sens)
        d.pop("timeline_hold", None)
        return d

    def baseline_plan(self):
        """The ``timeline_hold`` the baseline plays (a plan IS its hold: the MP potion is the constant rule)."""
        return tuple(self.inputs.get("timeline_hold") or ())

    def search_plan(self, overrides=None, sens=None, light=False):
        """The plan (hold) the placement search finds at the changed inputs; memoised by the search itself (``engine/common/placement.py``).  ``light`` = without the Old Music Box refinement (``_no_music``:
        40 - 50 % of a search on a character that wears it; the plan is one more candidate, the baseline's refined rotation stays in the pool)."""
        from .common.placement import choose_hold
        d = self.plan_inputs(overrides, sens)
        if light:
            d["_no_music"] = True
        return tuple(choose_hold(self.module.model, d))

    def climb_plan(self, plan, overrides=None, sens=None):
        """``plan`` (found for another setting) played at the changed inputs and climbed from (``placement.climb_from``: never below it by the placement objective)."""
        from .common.placement import climb_from
        d = self.plan_inputs(overrides, sens)
        return tuple(climb_from(self.module.model, d, plan))

    def play_plan(self, plan, overrides=None, sens=None, detail=None):
        """``(total, boss-only, normal-only)`` DPS of the changed inputs played with ``plan`` (a hold, nothing searched); ``detail`` as in ``block``."""
        return self.block(dict(overrides or {}, timeline_hold=plan), sens, detail=detail)

    def baseline_stuns(self):
        """``stun_signature`` of the baseline's own fight (the stun events the typed character gets)."""
        return stun_signature(getattr(self.model, "event_info", None))

    def plain_branches(self, overrides=None, sens=None):
        """``(boss-only, normal-only)`` DPS of the PLAIN rotation (no placement) at the changed inputs: the reference of the placement objective there."""
        _t, b, n = self.block(dict(overrides or {}, timeline_hold=()), sens)
        return b, n

    def block(self, overrides=None, sens=None, rebuild=False, full_search=False, detail=None, free_levels=False):
        """Total / boss-only / normal-only DPS of one block: the main inputs with ``overrides`` and the block-only terms ``sens``.  Every block plays the baseline's phase placement (``timeline_hold``) and the
        constant MP potion rule of ITS OWN character (``timeline.trigger_for``: a block with more MP, other levels or the Icy Soul Rock toggled gets its own trigger from the same function, nothing is chosen).
        ``detail`` (a dict) is filled with what the evaluated model shows besides the three numbers: ``stuns`` = ``stun_signature`` of its stun events, ``mp_free`` = the three numbers before the MP price
        (the damage of the what-if with the MP economy held: the unlimited-MP value of a level).  ``free_levels`` (the PRICING of skill-level lines: cubes, Equipment compare; owner, 2026-12-25: 'we don't want the
        user to think he has a bad roll when he just has MP problems to fix'): the levels of the what-if carry no MP price at all - only their damage, with the baseline's MP economy held."""
        d = self._block_inputs(overrides, sens, free_levels)
        change = self.mp_change(overrides, sens, free_levels)
        if change is not None and not overrides and not any(k != "mp_extra" for k in (sens or {})):
            # a pure pool change has no damage side: the baseline's own numbers, priced below
            triple, stuns = (self.total, self.boss_only, self.normal_only), stun_signature(self.model.event_info)
        else:
            m = self.module.model(d)
            triple, stuns = m.dps_triple(), (stun_signature(m.event_info) if m.content.timeline else None)         # (``result()["timeline"]`` is the model's ``event_info``; the three numbers of ``result()`` without the rest of it: ``ModelBase.dps_triple``)
        if detail is not None:
            detail["stuns"] = stuns
            detail["mp_free"] = triple
        if change is None:
            return triple
        # the MP the what-if costs (more skill levels) or brings (more pool), priced on the plan's own events (engine/common/mp_pressure.py)
        factors = mp_pressure.economy(self).factors(**change)
        boss, normal = triple[1] * factors["boss"], triple[2] * factors["normal"]
        old, new = (1 - self.w) * triple[1] + self.w * triple[2], (1 - self.w) * boss + self.w * normal
        return (triple[0] * (new / old) if old else triple[0], boss, normal)

    def mp_change(self, overrides=None, sens=None, free_levels=False):
        """What a block changes of the MP economy, for a character priced analytically (``mp_pressure.economy``): ``{"pool": MP added, "levels": ((level key, levels added), ...)}``, or None when it changes
        none (or the character is not priced that way: the carried-plan blocks read the MP off the model run)."""
        econ = mp_pressure.economy(self)
        if econ is None or self.naive:
            return None
        pool = _num((sens or {}).get("mp_extra"))
        levels = () if free_levels else tuple((k, _num(v) - _num(self.inputs.get(k))) for k, v in (overrides or {}).items() if k in LEVEL_KEYS and _num(v) != _num(self.inputs.get(k)))
        if not pool and not levels:
            return None
        return dict(pool=pool, levels=levels)

    def slack_block(self, overrides=None, sens=None, detail=None, free_levels=False):
        """``block`` with the carried plan's pins loosened (``PROBE_PIN_SLACK``): the same plan and MP potion rule, only a basic attack may run slightly past a pinned cast instead of idling for it.  The candidate
        of ``_level_average`` / ``never_worse_block`` next to the probe as it is; the baseline itself is never played with it (``timeline_pin_slack`` is a block-only input)."""
        if not PROBE_PIN_SLACK or not getattr(self.model.content, "timeline", None) or self.naive:
            return None
        return self.block(dict(overrides or {}, timeline_pin_slack=PROBE_PIN_SLACK), sens, detail=detail, free_levels=free_levels)

    def block_or_loose(self, overrides=None, sens=None, free_levels=False):
        """``block``, or - for a run that changes the ROTATION (a skill level, Max MP, Buff Duration, cast speed, cooldown: ``ROTATION_KEYS`` / ``mp_extra``) - the better by the weighted objective of the probe as it is
        and the same probe with the carried plan's pins loosened (``slack_block``): what the pricing paths (cube lines, Equipment compare, Artifact potentials: ``line_pricing.LineRunner``) read, the same
        two candidates as the Stat values rows (``_level_average`` / ``never_worse_block``).  The typed state itself (no override) is the baseline, never loosened."""
        own = self.block(overrides, sens, free_levels=free_levels)
        priced = mp_pressure.economy(self) is not None                       # skill levels / Max MP of such a character: the damage is read with the economy frozen, the MP priced analytically (no pins to loosen)
        frozen = priced or free_levels                                         # (``free_levels``: the economy is frozen for every class, so a level moves no cast: nothing to loosen either)
        moves = [_num(v) - _num(self.inputs.get(k)) for k, v in (overrides or {}).items() if k in ROTATION_KEYS and not (frozen and k in LEVEL_KEYS)]
        moves.append(0.0 if priced else _num((sens or {}).get("mp_extra")))
        if not any(moves) or any(m < 0 for m in moves):
            return own                      # the typed state itself is the baseline, and a player with LESS of a stat cannot replay the plan of one with more (the never-worse rule, ``never_worse_block``)
        loose = self.slack_block(overrides, sens, free_levels=free_levels)
        if loose is None or self.weighted_ratio(loose[1], loose[2]) <= self.weighted_ratio(own[1], own[2]):
            return own
        return loose

    def line_runner(self, long_term=False):
        """This character's ``line_pricing.LineRunner`` (created on first use): the model at changed typed totals, with the smoothed curves of the noisy stats (``engine/smoothing.py``)
        every consumer of the character shares - the Attack Speed row below, the cube lines, Equipment compare.  ``long_term`` = the runner of the long-term tabs (Cubes, Equipment compare), which
        blends the two branches' growth with the weights of the long-term band (``engine/common/weight_band.py``); the default blends with the derived weights (Stat values)."""
        attr = "_line_runner_lt" if long_term else "_line_runner"
        runner = getattr(self, attr, None)
        if runner is None:
            from .line_pricing import LineRunner
            runner = LineRunner(self, long_term=long_term)
            setattr(self, attr, runner)
        return runner

    def block_rel(self, overrides=None, sens=None, rebuild=False, full_search=False):
        """``block`` (kept as the single call site name of the rows): every block re-solves the strip and re-searches the summon time, so it is already expressed against the main model."""
        return self.block(overrides, sens, rebuild, full_search)

    # ---- rows that can never lose: the better of the probe and the baseline schedule replayed ----
    def pinned_replay(self, extras=False):
        """``placement.replay_pinned`` of the baseline model (made once per form): the baseline's casts and basic attacks, each pinned at its start; ``extras`` = a cast the baseline did not make may still be added."""
        hit = getattr(self, "_pinned_replay", None)
        if hit is None:
            hit = self._pinned_replay = {}
        if extras not in hit:
            from .common.placement import replay_pinned
            hit[extras] = replay_pinned(self.model, extras)
        return hit[extras]

    def replay_block(self, overrides=None, sens=None, detail=None, pin_companion=True, extras=False):
        """``(total, boss-only, normal-only)`` DPS of the changed inputs with the BASELINE schedule replayed (``placement.replay_pinned``): what a player with more of a
        'more is never worse' stat gets by casting every skill at its old time (``never_worse_block``).  The companion keeps the baseline's summon moment (``comp_pin``) unless the stat IS the
        companion's (``pin_companion`` False).  One full-model build.  ``detail`` as in ``block``."""
        d = dict(overrides or {}, timeline_hold=self.pinned_replay(extras))
        if pin_companion and self.pin is not None and not self.naive:
            sens = dict(sens or {}, comp_pin=self.pin)
        return self.block(d, sens, detail=detail)

    def never_worse_block(self, key, overrides=None, sens=None, rebuild=False, full_search=False, detail=None):
        """``block_rel`` for a stat that can only HELP (owner, 2026-12-24: 'Cooldown Decrease cannot be negative ... we could always delay casting back to the previous value'): the player with more of it can
        always play the baseline schedule with every cast back at its baseline start, so the value is the BETTER, by the weighted objective (``weighted_ratio``: the time-weighted growth of the two
        branches, never the dollar blend), of (a) the probe as ``block_rel`` evaluates it - the baseline's PLAN played at the changed inputs, whose floors do not hold every cast, so a cast that is ready
        earlier moves earlier and what was cast around it follows (owner profile, Breakthrough 40-2: Skill Cooldown Decrease -1.49 %) - and (b) the replay (``replay_block``: one more full-model build:
        every cast and basic attack of the baseline held at its start and no cast added - except for a shorter cooldown, where an added cast is the one thing the stat can bring to a pinned schedule).  Not a clamp: when the replay is the better one the row IS the replay's own
        value.  For a stat a pinned schedule cannot feel at all (``SCHEDULE_BLIND_KEYS``: every cast of the replay waits for its own pin, so a shorter cooldown moves none of them) the baseline itself - the
        replay with nothing changed, bit for bit (``tests/golden/test_never_worse_rows.py``) - is a third candidate: a replay run measures there only the closed-form rows that read the cooldown
        (a Flame Haze stack ramp built on the cast RATE the pinned schedule does not play), which can read a few tenths of a percent either way.
        ``key`` = the swept stat (None: the MP probes; a total BELOW the baseline's own value keeps the probe: the player has less, not more).  Fights without a cast timeline (Chapter Hunt, Average
        mode) and the workbook semantics (``naive``) keep ``block_rel`` alone.  ``detail`` (a dict) gets ``"won"`` = ``"probe"`` / ``"replay"`` / ``"baseline"`` (ties keep the earlier one) and the
        candidate triples under ``"candidates"``."""
        own = self.block_rel(overrides, sens, rebuild, full_search)
        if self.naive or not getattr(self.model.content, "timeline", None):
            return own
        if key is not None and _num((overrides or {}).get(key)) < _num(self.inputs.get(key)) - 1e-12:
            return own                      # LESS of the stat than the baseline has (a milestone / potential-line total below the typed value): the baseline schedule is no longer reachable
        found = [("probe", own), ("replay", self.replay_block(overrides, sens, pin_companion=key not in OWN_COMPANION_KEYS, extras=key in SCHEDULE_BLIND_KEYS))]
        slack = self.slack_block(overrides, sens) if _num(self.inputs.get("total_mp")) > 0 else None
        if slack is not None:
            found.append(("slack", slack))
        if key in SCHEDULE_BLIND_KEYS or key is None:
            # the baseline itself: a schedule-blind stat cannot be felt by a replay; Max MP (``key`` None) cannot be replayed exactly under the constant potion rule (a bigger pool moves the first
            # potion, 40 % of another pool, by a poll: the replay of the baseline's casts lost up to 0.001 % of the owner's World Boss at +1000 MP) - the player with more MP can only do better
            found.append(("baseline", (self.total, self.boss_only, self.normal_only)))
        best = found[0]
        for name, triple in found[1:]:
            if self.weighted_ratio(triple[1], triple[2]) > self.weighted_ratio(best[1][1], best[1][2]):
                best = (name, triple)
        if detail is not None:
            detail["won"] = best[0]
            detail["candidates"] = dict(found)
        return best[1]

    # ---- Skill Cooldown Decrease: the chains the shorter cooldown allows (engine/common/cooldown_chains.py) ----
    def chains(self):
        """``cooldown_chains.Chains`` of this character - one probe build of the baseline plan, made on first use; None when the content has no cast timeline (or nothing scored) to read."""
        if not hasattr(self, "_chains"):
            from .common.cooldown_chains import Chains
            self._chains = Chains.of(self)
        return self._chains

    def plan_block(self, entries, overrides=None, sens=None, detail=None):
        """``(total, boss-only, normal-only)`` DPS of the changed inputs played with the plan ``entries`` (``timeline_hold``) and the companion's summon pinned: one full-model build."""
        d = dict(overrides or {}, timeline_hold=tuple(entries))
        if self.pin is not None and not self.naive:
            sens = dict(sens or {}, comp_pin=self.pin)
        return self.block(d, sens, detail=detail)

    def cooldown_block(self, key, new, sens=None, detail=None, **kw):
        """``(total, boss-only, normal-only)`` of Skill Cooldown Decrease at ``new`` (owner, 2026-12-24: 'we just need a smarter model for cooldowns'; KNOWN_GAPS "Cooldown Decrease read off the plan"): the
        baseline plan with what the shorter cooldown allows, skill by skill, never below it.

        * the CLOSED-FORM part: the baseline schedule replayed at the new cooldown (``replay_block``, every cast pinned at its baseline start, so no cast of the timeline can move): what the model itself adds
          for the same schedule (a buff's time-averaged uptime, the pack phase's Mist Eruption ...); a change below 0 is the model's inconsistency (rate-based averages next to a schedule that is not played
          at that rate), not a loss of the player, and is left out;
        * the CHAINS (``cooldown_chains.Chains.proposals``): per skill the best chain the shorter cooldown opens (one more cast inside the fight frame, a cast started earlier, fewer casts in better windows),
          proposed from the plan's own value curves with every other cast left where it is, in order of the promised gain; each is played with the model (one build) and counts only when it beats the same
          schedule without it (what it adds over the replay), so the baseline chain is always kept where the change does not pay.
        A total at or below the baseline's own, content without a cast timeline and the workbook semantics keep ``never_worse_block``.  ``detail`` gets ``won`` = "chains" and the parts."""
        cur = _num(self.inputs.get(key))
        chains = self.chains() if (new > cur and not self.naive) else None
        if chains is None:
            return self.never_worse_block(key, {key: new}, sens, **kw, detail=detail)
        r0 = self.replay_block({key: new}, sens, extras=False)
        wr0 = self.weighted_ratio(r0[1], r0[2])
        closed = (r0[1] / self.boss_only - 1, r0[2] / self.normal_only - 1) if wr0 >= 1 and self.boss_only and self.normal_only else (0.0, 0.0)
        gain_b = gain_n = 0.0
        parts, seen, accepted = [], set(), []
        props = chains.proposals(new)
        for p in props:
            if p["skill"] in seen or (p["est"] < MIN_VERIFY and not p.get("stun")) or len(parts) >= MAX_VERIFY:
                continue
            got = self.plan_block(chains.entries(p), {key: new}, sens)
            db = (got[1] - r0[1]) / self.boss_only if self.boss_only else 0.0
            dn = (got[2] - r0[2]) / self.normal_only if self.normal_only else 0.0
            verified = (1 - self.w) * db + self.w * dn
            parts.append(dict(p, verified=verified))
            if verified > 0:
                seen.add(p["skill"])
                accepted.append(p)
                gain_b, gain_n = gain_b + db, gain_n + dn
        if JOINT and len({p["skill"] for p in props if p["est"] >= MIN_VERIFY or p.get("stun")}) > 1:
            # (owner decision pending, off by default: 'no synergy validation across skills') the best proposal of EVERY skill played together: the compression of a cooldown-bound chain (every later cast
            # earlier) needs the skills to move together, which a one-skill-at-a-time check cannot show; counts when it beats the sum
            best = {}
            for p in props:
                if p["est"] >= MIN_VERIFY or p.get("stun"):
                    best.setdefault(p["skill"], p)
            got = self.plan_block(chains.joint_entries(list(best.values())), {key: new}, sens)
            jb, jn = (got[1] - r0[1]) / self.boss_only, (got[2] - r0[2]) / self.normal_only
            parts.append(dict(skill=None, kind="joint", verified=(1 - self.w) * jb + self.w * jn))
            if (1 - self.w) * jb + self.w * jn > (1 - self.w) * gain_b + self.w * gain_n:
                gain_b, gain_n = jb, jn
        boss = self.boss_only * (1 + closed[0] + gain_b)
        normal = self.normal_only * (1 + closed[1] + gain_n)
        total = self.total * self.weighted_ratio(boss, normal)
        if detail is not None:
            detail.update(won="chains", closed_form=closed, parts=parts, candidates={"chains": (total, boss, normal)})
        return total, boss, normal

    def weighted_ratio(self, new_boss, new_normal):
        w = self.w
        return ((1 - w) * _ratio_div(new_boss, self.boss_only) + w * _ratio_div(new_normal, self.normal_only))

    def inverse_weighted_ratio(self, new_boss, new_normal):
        """The time-weighted blend of the INVERSE per-branch ratios (base / new): for an equip toggle measured as a REMOVAL (``new`` = the model without the artifact)
        this is the growth blend of the matching ADDING view, ``(1-w) boss_with / boss_without + w normal_with / normal_without``."""
        w = self.w

        def inv(new, base):
            return base / new if (base != 0 and new != 0) else 1.0
        return (1 - w) * inv(new_boss, self.boss_only) + w * inv(new_normal, self.normal_only)


# ----------------------------------------------------------------------------------------------------------------------------------------------
# stat table
# ----------------------------------------------------------------------------------------------------------------------------------------------
def _mp_row(base, key, label, kind, cur):
    """A stat row of the MP stats: the gain per UNIT (flat MP point / percentage point of MP %) averaged over the probes ``MP_PROBES`` (Total MP added), each probe being the
    full rotation re-run with that much more MP.  ``new`` = ``cur`` + 1 unit, ``dps_gain`` / ``pct_gain`` = the averaged per-unit gain."""
    inp = base.inputs
    p = _num(inp.get("mp_pct_equips")) + _num(inp.get("mp_pct_potentials"))
    per_unit = (1 + p / 100) if key == "mp_flat" else _mp_base(inp) / 100            # Total MP one unit adds
    gains, boss_gains, normal_gains = [], [], []
    probes = base.__dict__.setdefault("_mp_probes", {})            # (the flat and the % row run the SAME four blocks: one set of builds)
    for amount in MP_PROBES:
        if amount not in probes:
            if mp_pressure.economy(base) is not None:
                probes[amount] = base.block(None, {"mp_extra": amount})                  # (the pool has no damage side: the baseline priced on its own events, engine/common/mp_pressure.py)
            else:
                probes[amount] = base.never_worse_block(None, {}, {"mp_extra": amount}, rebuild=True, full_search=True)       # (more Max MP: never below the baseline schedule replayed)
        total, boss, normal = probes[amount]
        ratio = base.weighted_ratio(boss, normal)
        units = amount / per_unit
        gains.append((ratio - 1) / units)
        boss_gains.append((_ratio_div(boss, base.boss_only) - 1) / units)
        normal_gains.append((_ratio_div(normal, base.normal_only) - 1) / units)
    mean = lambda xs: sum(xs) / len(xs)
    ratio = 1 + mean(gains)
    gain = base.total * (ratio - 1)
    d = 100 * (ratio - 1)
    return dict(key=key, label=label, type=kind, current=cur, new=cur + 1, baseline_total=base.total, new_total=base.total * ratio, dps_gain=gain, pct_gain=ratio * 100,
                dps_per_1=gain, units_per_1pct=(1 / d if d != 0 else None), new_boss_total=base.boss_only * (1 + mean(boss_gains)), new_normal_total=base.normal_only * (1 + mean(normal_gains)),
                boss_ratio=1 + mean(boss_gains), normal_ratio=1 + mean(normal_gains), semantics=ENGINE_SEMANTICS[key], strip_reused=False, summon_time_pinned=False)


def _mp_base(inputs):
    """Base (flat) MP: Total MP without the MP % of the equipment (typed) and of the potential lines (``mp_pct_potentials``, set by the API from the Cubes tab)."""
    return _num(inputs.get("total_mp")) / (1 + (_num(inputs.get("mp_pct_equips")) + _num(inputs.get("mp_pct_potentials"))) / 100)


def _stat_sens(base, key, cur, new):
    """Block-only terms of a stat sweep (see the module docstring)."""
    inp, spec = base.inputs, base.spec
    sens = {}
    if key in ("mp_flat", "mp_pct_equips") and _num(inp.get("total_mp")) > 0:
        p = _num(inp.get("mp_pct_equips")) + _num(inp.get("mp_pct_potentials"))
        sens["mp_extra"] = (1 + p / 100) * (new - cur) if key == "mp_flat" else _mp_base(inp) * (new - cur) / 100
    eq, stars = base.eq, base.stars
    ms = spec.mainstat
    sub_ratio = dict(ms.subs)
    if key in (ms.flat, ms.pct) or key in sub_ratio:
        flat, pct = _num(inp.get(ms.flat)), _num(inp.get(ms.pct))
        nf, np_ = (new, pct) if key == ms.flat else ((flat, new) if key == ms.pct else (flat, pct))
        delta = (nf * (1 + np_ / 100)) - (flat * (1 + pct / 100))
        if key in sub_ratio:                        # a sub stat: ratio x its own change (the main part of the delta is 0)
            delta = delta + sub_ratio[key] * (new - cur)
        sens["mainstat_attack_delta"] = delta
    if key in LEVEL_KEYS and not spec.passive_deltas_in_model:
        level = inp["level"]
        sl_old = factors.SkillLevels(level, *(_num(inp.get(k)) for k in LEVEL_KEYS))
        sl_new = factors.SkillLevels(level, *(new if k == key else _num(inp.get(k)) for k in LEVEL_KEYS))
        for p in spec.passive_levels:
            if p.unlock is not None and level < p.unlock:
                continue
            if p.integer_operation and not factors.legacy_clamp_enabled():
                new_v = factors.operation_value(p.base, sl_new.input_level(p.step), p.fidx) / 10
                old_v = factors.operation_value(p.base, sl_old.input_level(p.step), p.fidx) / 10
            else:
                new_v, old_v = sl_new.coeff_pct(p.base, p.fidx, True, p.step), sl_old.coeff_pct(p.base, p.fidx, True, p.step)
            delta = new_v - old_v
            if delta:
                if p.hook == "final_damage_delta":
                    # a Final Damage passive multiplies the whole product: the ratio of its new / old value (the typed stat already contains the old one)
                    sens["final_damage_passive_ratio"] = sens.get("final_damage_passive_ratio", 1.0) * (1 + new_v / 100) / (1 + old_v / 100)
                else:
                    _add(sens, p.hook, delta)
    if key == "crit_rate" and "book_of_ancient" in eq:
        sens["crit_damage_delta"] = (sens.get("crit_damage_delta", 0.0)
                                     + art_mod.sv("book_of_ancient_crit_damage_pct_of_crit_rate", stars["book_of_ancient"]) / 100 * (new - cur))
    if key == "attack_speed":
        if "athena_gloves" in eq:
            sens["max_damage_delta"] = art_mod.sv("athena_gloves_max_damage_pct_of_attack_speed", stars["athena_gloves"]) / 100 * (new - cur)
        if "bottle_of_emotion" in eq:
            star = stars["bottle_of_emotion"]
            sens["final_damage_factor"] = (1 + _bottle_fd(star, new) / 100) / (1 + _bottle_fd(star, cur) / 100)
    if spec.extra_stat_sens is not None:
        sens.update(spec.extra_stat_sens(base, key, cur, new))
    return sens


_BAKED_FD = ("clear_spring_water", "soul_pouch", "cursed_doll", "lit_lamp", "bottle_of_emotion")


def _baked_fd_value(art, star, ct, mt, as_cur):
    """Final Damage % a baked-in Final Damage artifact grants in this content (the value typed into Inputs when equipped)."""
    sv = art_mod.sv
    if art == "clear_spring_water":
        return sv("clear_spring_water_final_damage", star) if ct in AD.GROWTH_DUNGEON_CONTENT_TYPES else 0
    if art == "soul_pouch":
        return sv("soul_pouch_final_damage", star) if mt == "pvp" else 0
    if art == "cursed_doll":
        return sv("cursed_doll_final_damage", star)
    if art == "lit_lamp":
        return sv("lit_lamp_final_damage", star) if ct == "World Boss" else 0
    return _bottle_fd(star, as_cur)


def _bottle_fd(star, attack_speed):
    """Bottle of Emotion's Attack-Speed-dependent Final Damage (artifact_bottle_of_emotion_final_damage_value_expr, equipped)."""
    per_point = art_mod.sv("bottle_of_emotion_final_damage_per_3pct_as", star) / 3
    cap = art_mod.sv("bottle_of_emotion_final_damage_cap", star)
    return min(cap, max(0, per_point * (attack_speed - 60)))


def _gain_fields(base, new_total, new_boss, new_normal):
    ratio = base.weighted_ratio(new_boss, new_normal)
    return ratio, base.total * (ratio - 1), ratio * 100


def _level_average(base, key, cur, new, spec, probes=None, free=None):
    """(ratio, gain, pct, new total, new boss, new normal) of ONE skill level, averaged over ``LEVEL_PROBES`` (+5 / +10 / +20 levels, each the full re-run, divided by its size); never below the
    no-change value (ratio 1, gain 0, ``units_per_1pct`` None): a negative average reads as 0 (owner, 2026-12-23).  ``free`` (a dict, filled for a character priced by ``mp_pressure.economy``): ``"ratio"`` =
    the same average WITHOUT the MP price (the level's damage with the MP economy held: what the pricing of skill-level lines uses, owner 2026-12-25)."""
    per_level, per_free, free_triples = [], [], []
    for amount in (LEVEL_PROBES if probes is None else probes):
        probe = cur + amount * (new - cur)
        sens = _stat_sens(base, key, cur, probe)
        det = {}
        total, boss, normal = base.block({key: probe}, sens, rebuild=key in spec.status_rebuild_keys, full_search=key in spec.companion_full_search_keys, detail=det)
        r, _, _ = _gain_fields(base, total, boss, normal)
        if mp_pressure.economy(base) is not None:
            per_level.append((r - 1) / amount)                # (frozen economy + the analytic MP price: ``_Base.block``; nothing to loosen, replay or re-plan)
            if det.get("mp_free") is not None:                # (a stubbed block reports no detail: the free reading is then not made)
                per_free.append((base.weighted_ratio(det["mp_free"][1], det["mp_free"][2]) - 1) / amount)
                free_triples.append((amount, probe - _num(base.inputs.get(key)), det["mp_free"]))
            continue
        loose = base.slack_block({key: probe}, sens)          # the same probe with the pins of the carried plan loosened (PROBE_PIN_SLACK): the better of the two
        if loose is not None:
            r = max(r, base.weighted_ratio(loose[1], loose[2]))
        # Higher MP costs can invalidate the baseline hold plan.
        # On a loss, compare with the baseline schedule replayed at the new level (one build:
        # a level that fits the MP changes nothing about when the casts happen), then with an
        # independently scheduled rotation at the same skill level.  Keep real losses when
        # every plan loses damage.
        if r < 1 and base.model.content.timeline:
            _, b, n = base.replay_block({key: probe}, sens)
            r = max(r, base.weighted_ratio(b, n))
        if r < 1 and base.model.content.timeline:
            raw = {k: v for k, v in base.typed_inputs.items() if k != "timeline_hold"}
            raw[key] = _num(raw.get(key)) + amount * (new - cur)
            hold = baseline_plan(base.module, raw)
            _, b, n = base.block({key: probe, "timeline_hold": hold}, sens)
            r = max(r, base.weighted_ratio(b, n))
        per_level.append((r - 1) / amount)
    # owner decision 2026-12-23: a level that costs more MP can make an MP-starved rotation cast fewer skills, and that is worth 0 - an MP-starved caster would not take the level - never a loss
    gain = sum(per_level) / len(per_level)
    if free_triples and ENVELOPE:
        gain = min(gain, _level_envelope(base, key, free_triples))
    mean = max(1.0, 1 + gain)
    if free is not None and per_free:
        free["ratio"] = max(1.0, 1 + sum(per_free) / len(per_free))
    return mean, base.total * (mean - 1), mean * 100, base.total * mean, base.boss_only * mean, base.normal_only * mean


def _level_envelope(base, key, probes):
    """The monotone envelope of a skill-level row over the pool (owner, 2026-12-25: 'once a level costs more than it brings it reads 0 and stays 0 at smaller pools' - the value of a level may never RISE as the
    pool FALLS): ``min`` over the pools above the typed one, up to the character's funded edge (``Economy.pool_grid``), of the row's per-level gain READ AT THAT POOL - the probes' own damage (frozen-economy
    blocks: ``probes`` = ``[(probe size, levels added, (total, boss, normal))]``) times the level's MP price at the larger pool (``Economy.factors``: the character's own plan and events with that much more pool, no model
    build; the price of a level is the change over the same pool without it).  ``inf`` for a pool at or above the edge (empty grid): the row is the number it was.  A few ms: ~20 pools x the probes x two
    ``factors`` calls."""
    econ = mp_pressure.economy(base)
    best = float("inf")
    for d in econ.pool_grid():
        at_pool = econ.factors(pool=d)
        gains = []
        for amount, added, free in probes:
            f = econ.factors(pool=d, levels=((key, added),))
            gains.append((base.weighted_ratio(free[1] * f["boss"] / at_pool["boss"], free[2] * f["normal"] / at_pool["normal"]) - 1) / amount)
        best = min(best, sum(gains) / len(gains))
    return best


def _replay_hold(base):
    """A plan that REPLAYS the baseline's cast schedule: a floor on every non-basic cast at its baseline start (a faster caster can wait for each floor, so the old schedule stays
    reachable at a higher speed).  Same entry format as ``timeline_hold``."""
    tl = base.model.content.timeline
    group_of = {a["id"]: a.get("group", a["id"]) for a in tl.actions}
    from .common.placement import plan_tags
    seen, out = {}, plan_tags(base.model)
    for c in sorted(tl.casts, key=lambda c: c.start):
        if c.basic or c.skill not in group_of:
            continue
        g = group_of[c.skill]
        n = seen.get(g, 0)
        seen[g] = n + 1
        out.append((c.skill, n, int(c.start), "replay"))
    return tuple(out)


def _replanned_average(base, key, cur_typed, step, probes):
    """Per-unit gain of a stat that moves the CAST ALIGNMENT (Attack Speed in a timed fight), averaged over ``probes`` (units added).  Each probe is the better of two plans the
    player could play at the faster cast: the whole model re-built with its OWN placement search, and the BASELINE schedule replayed (a faster cast can always wait for the old cast
    times, so a search that missed the baseline's plan, or a plan that wins a discrete stun at one speed only, must not make a faster cast look worthless).
    Returns (ratio, gain, pct, new total, new boss, new normal) like ``_level_average``."""
    hidden = ("timeline_hold",)
    replay = _replay_hold(base)
    per_unit = []
    for amount in probes:
        raw = {k: v for k, v in base.typed_inputs.items() if k not in hidden}
        value = cur_typed + amount * step
        best = 1.0
        for extra in ({}, {"timeline_hold": replay}):
            probe = _Base(dict(raw, **{key: value}, **extra), naive=base.naive, class_module=base.module)
            best = max(best, base.weighted_ratio(probe.boss_only, probe.normal_only))
        per_unit.append((best - 1) / amount)
    mean = 1 + sum(per_unit) / len(per_unit)
    return mean, base.total * (mean - 1), mean * 100, base.total * mean, base.boss_only * mean, base.normal_only * mean


def _smoothed_average(base, key, cur, step, probes):
    """Per-unit gain of Attack Speed in a timed fight from the SMOOTHED response (``engine/smoothing.py``: the same curve the cube lines and Equipment compare read), averaged over the
    probes (units added, as the old best-of-replan probes were).  ``cur`` is the stripped base's total, ``step`` one unit combined by diminishing returns.  Returns (ratio, gain, pct, new
    total, new boss, new normal) like ``_level_average``.  When the stat has no curve (the class cannot smooth it) the old replanned probes are used."""
    smoother = base.line_runner().smoother(key)
    if smoother is None:
        return _replanned_average(base, key, _num(base.typed_inputs.get(key)), step, probes)
    per_unit = [(smoother.growth(cur, cur + amount * step) - 1) / amount for amount in probes]
    gain = sum(per_unit) / len(per_unit)
    econ = mp_pressure.economy(base)
    if ENVELOPE and econ is not None and getattr(smoother, "basic_rate", None):
        # the same monotone envelope as the skill-level rows (owner, 2026-12-25): a point of speed that is worth nothing at a pool reads nothing at every smaller pool - the analytic stack read at the larger
        # pools up to the funded edge (the cube / Equipment compare Attack Speed LINES are not touched: ``LineRunner`` reads the smoother at the typed pool)
        for d in econ.pool_grid():
            gain = min(gain, sum((smoother.growth(cur, cur + amount * step, d) - 1) / amount for amount in probes) / len(probes))
    mean = 1 + gain
    return mean, base.total * (mean - 1), mean * 100, base.total * mean, base.boss_only * mean, base.normal_only * mean


def stat_entries(spec, has_mp, keys=None):
    """The ``(key, label, kind)`` of the stat table in table order: the class's sweep, then the engine-only MP rows when a Total MP is entered.  ``keys`` (a set of row keys): only those rows, in table order
    (the rows are independent of each other, ``stat_row``: a partial table holds the very numbers of the full one)."""
    entries = tuple(spec.stat_list) + (ENGINE_STATS if has_mp else ())
    return entries if keys is None else tuple(e for e in entries if e[0] in keys)


def stat_row(base, key, label, kind):
    """One row of the stat table (the +1 step of ``key``, or the averaged probes of the rows that need them).  Independent of every other row."""
    spec = base.spec
    has_mp = _num(base.inputs.get("total_mp")) > 0
    cur = _num(base.inputs.get(key))
    typed_hit = None
    extra_fields = {}                                  # additive row fields (``dps_gain_mp_free``)
    if key == "incoming_hit_rate" and base.inputs.get(key) is None and hasattr(base.model, "incoming_hit_rate"):
        # Compare +1 hit/s against the same boss cadence the baseline scored.  Only THIS row steps from the model's own rate: an explicit rate in the inputs of every block would be a
        # different (uniform) Shadow Shifter model, and every other row would read that difference as part of its own gain.
        cur = typed_hit = base.model.incoming_hit_rate
    extra = _num(getattr(base.model, dict(spec.mult_extra)[key])) if (kind == "mult" and key in dict(spec.mult_extra)) else 0.0
    new = _new_value(kind, cur, extra)
    if key in ("mp_flat", "mp_pct_equips"):
        return _mp_row(base, key, label, kind, cur)
    if typed_hit is not None:
        # An explicit rate selects uniform hits. Divide out that model switch
        # before projecting the marginal change onto the scheduled baseline.
        _, b0, n0 = base.block({key: cur})
        _, b1, n1 = base.block({key: new})
        boss = base.boss_only * _ratio_div(b1, b0)
        normal = base.normal_only * _ratio_div(n1, n0)
        ratio, gain, pct = _gain_fields(base, base.total, boss, normal)
        total = base.total * ratio
    elif has_mp and key in LEVEL_KEYS:
        free_levels = {}
        ratio, gain, pct, total, boss, normal = _level_average(base, key, cur, new, spec, free=free_levels)           # (the single +1 step is not needed: the probes replace it)
        if "ratio" in free_levels:
            extra_fields = dict(dps_gain_mp_free=base.total * (free_levels["ratio"] - 1))
    elif key == "attack_speed" and getattr(base.model.content, "timeline", None):
        ratio, gain, pct, total, boss, normal = _smoothed_average(base, key, cur, new - cur, ATTACK_SPEED_PROBES)
    else:
        sens = _stat_sens(base, key, cur, new)
        kw = dict(rebuild=key in spec.status_rebuild_keys, full_search=key in spec.companion_full_search_keys)
        if key == "skill_cooldown_decrease":
            total, boss, normal = base.cooldown_block(key, new, sens, **kw)                   # (the chains a shorter cooldown allows, read off the plan: engine/common/cooldown_chains.py)
        elif key in NEVER_WORSE_KEYS:
            total, boss, normal = base.never_worse_block(key, {key: new}, sens, **kw)       # (a stat that can only help: never below the baseline schedule replayed)
        else:
            total, boss, normal = base.block_rel({key: new}, sens, **kw)
        ratio, gain, pct = _gain_fields(base, total, boss, normal)
    d = pct - 100
    # Current / New show what the user TYPED and would type (the model steps the stripped base; with the flag off the two are the same number)
    typed_cur = _num(base.typed_inputs.get(key)) if typed_hit is None else typed_hit
    typed_new = new if typed_cur == cur else _new_value(kind, typed_cur, extra)
    return dict(key=key, label=label, type=kind, current=typed_cur + extra, new=typed_new + extra, baseline_total=base.total, new_total=total, dps_gain=gain,
                pct_gain=pct, dps_per_1=gain, units_per_1pct=(1 / d if d != 0 else None), new_boss_total=boss, new_normal_total=normal,
                boss_ratio=_ratio_div(boss, base.boss_only), normal_ratio=_ratio_div(normal, base.normal_only),
                semantics=spec.semantics.get(key),
                # the workbook's block reuses the main sheet's Status/KO strip unless the stat moves timing (so e.g. a buff's level bonus does not
                # change the strip's buff values in KO / stun contents) and pins the main sheet's summon-time choice unless it searches again
                strip_reused=False, summon_time_pinned=False, **extra_fields)


def stats_part(base, rows):
    return dict(baseline_total=base.total, baseline_boss_total=base.boss_only, baseline_normal_total=base.normal_only, normal_weight=base.w, rows=rows)


def stat_table(base):
    has_mp = _num(base.inputs.get("total_mp")) > 0
    return stats_part(base, [stat_row(base, key, label, kind) for key, label, kind in stat_entries(base.spec, has_mp)])


# ----------------------------------------------------------------------------------------------------------------------------------------------
# artifact equip toggles
# ----------------------------------------------------------------------------------------------------------------------------------------------
def _toggle_sens(base, art, equipped, star):
    """(eq after the toggle, block-only terms) of one artifact's equip toggle: ``T`` = +1 adding / -1 removing."""
    inp = base.inputs
    t = -1 if equipped else 1
    eq = dict(base.eq)
    if equipped:
        eq.pop(art)
    else:
        eq[art] = star
    sens = {"eq": eq}
    spec = base.spec
    ct, mt = base.model.content_type, base.model.monster_type
    sv = art_mod.sv
    as_cur, cr_cur = _num(inp.get("attack_speed")), _num(inp.get("crit_rate"))
    if art == "book_of_ancient":
        direct = t * sv("book_of_ancient_crit_rate", star)
        sens["crit_rate_threshold_extra"] = direct
        pct = sv("book_of_ancient_crit_damage_pct_of_crit_rate", star) / 100
        if equipped:   # removing: strip the Crit Damage the REAL crit rate produced (Inputs value + the real Ring of Cycles / Rainbow contributions)
            rows = base.model.art_effects.rows
            # (a class with a live crit-rate source, e.g. Dark Knight's Lord of Darkness, exposes it as ``model.crit_rate_bonus``)
            sens["boa_crit_damage"] = (-pct, cr_cur + rows["roc_crit_rate"] + rows["rainbow_crit_rate"] + getattr(base.model, "crit_rate_bonus", 0.0))
        else:          # adding: the full dependent value from the resulting total crit rate
            sens["boa_crit_damage"] = (pct, None)
    elif art == "athena_gloves":
        direct = t * sv("athena_gloves_attack_speed", star)
        if spec.athena_as_in_aps:
            sens["attack_speed_extra"] = direct
        pct = sv("athena_gloves_max_damage_pct_of_attack_speed", star) / 100
        sens["max_damage_delta"] = t * pct * ((as_cur + direct) if not equipped else as_cur)
    elif art in _BAKED_FD:
        # baked-in Final Damage artifacts: the value typed into Inputs!final_damage multiplies the whole product, so the what-if is a factor on it:
        # (1 + x/100) when adding, its inverse when removing (see fp_mage ``final_damage_factor``)
        x = _baked_fd_value(art, star, ct, mt, as_cur)
        sens["final_damage_factor"] = 1 / (1 + x / 100) if equipped else 1 + x / 100
    elif art == "star_rock":
        sens["boss_damage_extra"] = t * sv("star_rock_boss_damage", star)
    elif art == "shamaness_marble":
        if spec.bdi_toggle_wired:
            sens["bdi_extra"] = t * sv("shamaness_marble_buff_duration_increase_pct", star)
    elif art == "reindeer_spear":
        sens["def_pen_dose"] = (t, sv("reindeer_spear_def_pen", star))
    if spec.extra_toggle_sens is not None:
        sens.update(spec.extra_toggle_sens(base, art, equipped, star))
    return eq, sens


def _line_entry(entry):
    """``{"star"?, "lines": [...]}`` of one ``artifact_lines`` entry, lines as given."""
    return {k: v for k, v in entry.items() if k in ("star", "lines")}


def lines_potential_gains(base, lines, stats=None):
    """``{artifact id: Total Potential DPS Gain}`` of the potential lines in ``lines`` (``inputs["artifact_lines"]``: ``{artifact id: {"star"?, "lines": [(rarity, stat) |
    {rarity, stat}, ...]}}``): each line is priced at the character's own stat rates (this class's stats part at the current inputs, ``stats`` = that part when the caller
    has it already), the artifact's lines unlock with its RESOLVED star (equip slot, else ``artifact_stars``, else the default by rank; an entry's own ``star`` wins), the
    class's own ``potentials`` stat map applies.  This is the value ``artifact_table`` adds to the artifact's equip row (``artifact_potential_gain``): for an UNEQUIPPED
    artifact what equipping it brings besides its effect, for an EQUIPPED one what removing it loses besides its effect (its lines are real stats of the preset)."""
    stats = stats if stats is not None else stat_table(base)
    rates = {r["key"]: r["dps_gain"] for r in stats["rows"]}
    s2k = (base.spec.stat_to_key or {}).get("potentials")
    state = {}
    for art, entry in (lines or {}).items():
        if art not in AD.ARTIFACT_LABELS or not isinstance(entry, dict):
            continue
        norm = []
        for ln in entry.get("lines") or []:
            if isinstance(ln, dict):
                norm.append((ln.get("rarity") or potentials.DEFAULT_RARITY, ln.get("stat") or potentials.NONE_STAT))
            else:
                norm.append(tuple(ln))
        state[art] = {"star": entry["star"] if "star" in entry else base.stars[art], "lines": norm}
    if not state or not base.total > 0:
        return {}
    return {art: g for art, g in potentials.potential_gains(state, rates, base.total, s2k).items() if art in state}


class _EqView:
    """``base`` seen with another equipped set: the stat-sweep terms of a potential line depend on which artifacts are equipped (Book of Ancient's dependent Crit Damage)."""

    def __init__(self, base, eq):
        self._base = base
        self.eq = eq

    def __getattr__(self, name):
        return getattr(self._base, name)


def _apply_step(kind, cur, value, sign):
    """The typed stat after adding (sign +1) / removing (sign -1) ``value`` points of a potential line: plain addition, diminishing-returns stats combine / un-combine."""
    if kind in ("dr100", "dr150"):
        d = 100.0 if kind == "dr100" else 150.0
        return (1 - (1 - cur / d) * (1 - value / d)) * d if sign > 0 else (1 - (1 - cur / d) / (1 - value / d)) * d
    return cur + sign * value


def line_steps(base, art, entry):
    """``[(sweep key, kind, points)]`` the ACTIVE potential lines of ``art`` add to the character's typed stats (``entry`` = ``{"star"?, "lines": [(rarity, stat) | {rarity, stat}]}``):
    a line counts from its rank's Star Level (``potentials.line_min_star``), same-stat lines add, stats without a DPS bucket are skipped."""
    s2k = (base.spec.stat_to_key or {}).get("potentials")
    star = potentials.resolve_star(entry["star"] if "star" in entry else base.stars[art])
    mins = potentials.line_min_star(art)
    kinds = {k: kind for k, _label, kind in tuple(base.spec.stat_list) + ENGINE_STATS}
    points = {}
    for i, ln in enumerate(entry.get("lines") or []):
        rarity, stat = ((ln.get("rarity") or potentials.DEFAULT_RARITY, ln.get("stat") or potentials.NONE_STAT) if isinstance(ln, dict) else tuple(ln))
        if i >= len(mins) or star < mins[i] or stat == potentials.NONE_STAT or stat not in potentials.VALUES or rarity not in potentials.VALUES[stat]:
            continue
        key = potentials.stat_key(stat, s2k)
        if key is None or key not in kinds:
            continue
        points[key] = points.get(key, 0.0) + potentials.VALUES[stat][rarity]
    return [(k, kinds[k], v) for k, v in points.items()]


def _steps_block(base, steps):
    """(total, boss, normal) of the character with ``steps`` (potential-line points) ADDED to its typed stats and nothing else changed: the reference value of lines on the Artifacts tab."""
    overrides, sens = {}, {}
    for skey, kind, value in steps:
        cur = _num(base.inputs.get(skey))
        new = _apply_step(kind, cur, value, 1)
        overrides[skey] = new
        for k, v in _stat_sens(base, skey, cur, new).items():
            sens[k] = sens[k] + v if (isinstance(v, (int, float)) and isinstance(sens.get(k), (int, float))) else v
    return base.block(overrides or None, sens)


def potential_rows(class_module, inputs, state, equipped_slots=None):
    """The Artifacts tab's potential rows (``potential_answer``'s ``rows``)."""
    return potential_answer(class_module, inputs, state, equipped_slots)["rows"]


def potential_answer(class_module, inputs, state, equipped_slots=None):
    """The Artifacts tab's potential table, exact: ``rows`` = per artifact ``lines`` (each line's DPS gain when it alone is added to the character's typed stats, ``active`` by the rank's unlock
    stars) and ``total`` (all active lines together).  Same-stat lines add, different stats multiply because the MODEL combines them; Defense Penetration combines multiplicatively;
    the class's own stat map applies (2026-12-14: replaces the rate x points estimate, which was off wherever a stat has diminishing returns, a cap or a shared bucket).

    A LONG-TERM table that reads the TIME-WEIGHTED GROWTH (owner, 2026-12-24: 'Artifact potentials should not be dollar-value; for MIXED content every single part must go through the weighted
    computation'): where both phases count (Breakthrough, Hero Dungeon: ``0 < w < 1``) a line's value is ``(1-w') boss_new / boss_base + w' normal_new / normal_base - 1`` - the SAME blend as the Cubes
    and Equipment compare of ``engine/common/weight_band.py`` (``w'`` = the derived normal weight limited to the band, ``weights_used``) - not the dollar blend ``(1-w) boss + w normal`` of
    the changed minus the unchanged character (a cast among 15 pack monsters is worth far more dollars than the same cast on the boss).  ``gain`` / ``total`` / ``baseline_total`` keep the units of
    the model's Total (``baseline_total`` = the unchanged character's Total, ``gain = baseline_total x growth``, so ``gain / baseline_total`` is the growth); ``gain_pct`` / ``total_pct`` (additive)
    are the growth itself in % - what the app shows.  In every SINGLE-branch content (w = 0 or 1: the dollar blend IS the branch's growth) the old expression ``changed Total - Total`` runs unchanged
    (bit-identical gains; ``gain_pct`` = ``gain / baseline_total x 100``)."""
    base = _Base(inputs, class_module=class_module)
    mixed = 0.0 < base.w < 1.0
    wl = WB.long_term_weight(base.w)
    baseline_total = base.total

    def gain_of(triple):
        """The value of the changed character (``triple`` = its (total, boss, normal)) in the units of Total, and as a growth fraction."""
        if mixed:
            growth = (1 - wl) * _ratio_div(triple[1], base.boss_only) + wl * _ratio_div(triple[2], base.normal_only) - 1.0
            return baseline_total * growth, growth
        gain = triple[0] - baseline_total
        return gain, (gain / baseline_total if baseline_total else 0.0)
    state = state or {}
    rows = []
    for art, label in AD.ARTIFACT_LABELS.items():
        s = state.get(art) or {}
        star = s["star"] if "star" in s else potentials.default_star(art)
        n = potentials.num_lines(art)
        lines = [tuple(x) if not isinstance(x, dict) else (x.get("rarity") or potentials.DEFAULT_RARITY, x.get("stat") or potentials.NONE_STAT) for x in (s.get("lines") or [])][:n]
        while len(lines) < n:
            lines.append((potentials.DEFAULT_RARITY, potentials.NONE_STAT))
        star_r = potentials.resolve_star(star)
        unlock = potentials.line_min_star(art)
        out_lines = []
        for i, (rarity, stat) in enumerate(lines):
            active = star_r >= unlock[i]
            gain = growth = 0.0
            if active:
                one = line_steps(base, art, {"star": star, "lines": [lines[i] if j == i else (potentials.DEFAULT_RARITY, potentials.NONE_STAT) for j in range(n)]})
                if one:
                    gain, growth = gain_of(_steps_block(base, one))
            out_lines.append(dict(rarity=rarity, stat=stat, active=active, gain=gain, gain_pct=growth * 100))
        all_steps = line_steps(base, art, {"star": star, "lines": lines})
        total, total_growth = gain_of(_steps_block(base, all_steps)) if all_steps else (0.0, 0.0)
        rows.append(dict(key=art, label=label, rank=AD.ARTIFACT_RANK[art], equipped=potentials.resolve_equipped(equipped_slots, art), star=star_r, lines=out_lines, total=total, total_pct=total_growth * 100))
    return dict(rows=rows, baseline_total=baseline_total, weights_used=WB.report(base.w))


def _toggle_block(base, art, equipped, star, steps=(), scale=None):
    """(total, boss, normal) of the equip toggle of ``art`` WITH its potential lines applied to the typed stats: adding the artifact adds the lines, removing it removes them (the
    preset page contains the lines of what is equipped).  Exact: the lines are real stat changes of the same block, not a rate x points estimate (a line on a stat the artifact's
    own effect shares - Boss Damage next to Star Rock, Crit Rate next to Ring of Cycles, Damage % next to the Hexagon Necklace - or a diminishing-returns stat is worth different
    amounts with and without the artifact; 2026-12-14)."""
    _eq, sens = _toggle_sens(base, art, equipped, star)
    key = f"{art}_equipped"
    rebuild = key in base.spec.status_rebuild_keys
    full = key in base.spec.companion_full_search_keys
    overrides = {"artifact_effect_scale": {art: scale}} if scale is not None else {}       # ``scale``: the chance artifact's effect in a run with other luck (engine/rng_variance.py)
    if steps:
        view_eq = {k: v for k, v in _eq.items() if not (art == "book_of_ancient" and not equipped and k == art)}    # (adding Book: its dependent Crit Damage already follows the total crit rate)
        view = _EqView(base, view_eq)
        sign = -1 if equipped else 1
        for skey, kind, value in steps:
            cur = _num(base.inputs.get(skey))
            new = _apply_step(kind, cur, value, sign)
            overrides[skey] = new
            for k, v in _stat_sens(view, skey, cur, new).items():
                sens[k] = sens[k] + v if (isinstance(v, (int, float)) and isinstance(sens.get(k), (int, float))) else v
            rebuild = rebuild or skey in base.spec.status_rebuild_keys
            full = full or skey in base.spec.companion_full_search_keys
    return base.block_rel(overrides or None, sens, rebuild=rebuild, full_search=full)


def _compose(base, equipped, total, boss, normal, pot=0.0):
    """(dollar gain, % gain, ratio, ratio_adding or None, hyp or None) of one equip toggle from its block; ``pot`` = a flat potential-line amount (explicit constants only)."""
    ratio = base.weighted_ratio(boss, normal)
    hyp = ratio_add = None
    if equipped and 0.0 < base.w < 1.0:
        # Blended content (Breakthrough / Hero Dungeon): the row measures REMOVAL, whose per-branch ratios r' = without / with are not invertible by the
        # time-weighted blend (bug 9: (1-w) r'_boss + w r'_normal is not 1 / the adding blend).  Invert each branch first, then blend: exactly the adding view
        # of the same real pair, so both directions report the SAME gain and % gain (2026-11-25).  Pure boss / pure normal content (w = 0 / 1) is unchanged
        # bit for bit (the two forms are algebraically equal there).
        ratio_add = base.inverse_weighted_ratio(boss, normal)
        hyp = total                                      # the hypothetical-UNEQUIPPED blended total (the block without the artifact)
        dollar = hyp * (ratio_add - 1) + pot
        h = hyp - pot                                    # without the artifact its flat potential amount is gone too
        pct = (h + dollar) / h * 100
    else:
        dollar = (-1 if equipped else 1) * base.total * (ratio - 1) + pot
        # direction-invariant % (CLAUDE.md item 15): divide by the HYPOTHETICAL-UNEQUIPPED total in both directions
        pct = base.total / (base.total - dollar) * 100 if equipped else (base.total + dollar) / base.total * 100
    return dollar, pct, ratio, ratio_add, hyp


def artifact_row(base, art, pot=0.0, steps=None):
    """One row of the artifact table: the equip toggle of ``art`` (adding when unequipped, removing when equipped).  ``steps`` = ``line_steps`` of its potential lines (exact: applied to
    the block's stats); ``pot`` = an explicit flat DPS amount of lines (``artifact_potential_gain`` constants: scaled by the effect ratio, they multiply with the effect)."""
    label = AD.ARTIFACT_LABELS[art]
    equipped = art in base.eq
    star = base.stars[art]
    no_effect = art in AD.ARTIFACT_NO_DPS_EFFECT
    row = dict(key=art, label=label, rank=AD.ARTIFACT_RANK[art], effect=art_mod.effect_kind(art), no_dps_effect=no_effect,
               reason=AD.ARTIFACT_NO_DPS_EFFECT.get(art), equipped=equipped, star=star, unlocked=base.unlocked[art], potential_gain=pot,
               baked_into_inputs=art in art_mod.REFERENCE_ONLY or art == "reindeer_spear")
    if no_effect:
        # the stat is not used by the model: the block is bit-for-bit the baseline; skip the evaluation
        row.update(new_total=base.total, ratio=1.0, dps_gain=0.0 + pot, pct_gain=(base.total / (base.total - pot) if equipped else (base.total + pot) / base.total) * 100)
        return row
    total0, boss0, normal0 = _toggle_block(base, art, equipped, star)
    if steps:
        total, boss, normal = _toggle_block(base, art, equipped, star, steps)
        dollar0 = _compose(base, equipped, total0, boss0, normal0)[0]
        dollar, pct, ratio, ratio_add, hyp = _compose(base, equipped, total, boss, normal)
        row["potential_gain"] = dollar - dollar0                 # the DPS the lines add on top of the artifact's own effect (their value in THIS state)
    else:
        total, boss, normal = total0, boss0, normal0
        pot_eff = pot * (total / base.total) if base.total else pot      # a flat constant multiplies with the effect (2026-12-14)
        dollar, pct, ratio, ratio_add, hyp = _compose(base, equipped, total, boss, normal, pot_eff)
        row["potential_gain"] = pot_eff
    row.update(new_total=total, ratio=ratio)
    if ratio_add is not None:
        row["ratio_adding"] = ratio_add
    row.update(dps_gain=dollar, pct_gain=pct)
    if rng_variance.has_spread(art):
        row.update(_spread_fields(base, art, equipped, star, steps, pot, (total, boss, normal)))
    return row


def _spread_fields(base, art, equipped, star, steps, pot, block):
    """``gain_p75`` / ``gain_p90`` (+ ``rng``) of the equip row of a CHANCE artifact (Silver Pendant, Peach Tree): the row's own gain in a run with better luck than 75 % / 90 % of
    the runs, same units and same adding / removal convention as ``pct_gain`` / ``dps_gain`` (``{"pct_gain", "dps_gain", "effect_ratio"}``).  Exact on the model: the percentile run's
    effect (a multiple of the mean effect, ``rng_variance.spread``) is fed back as the hidden input ``artifact_effect_scale`` and the SAME toggle is evaluated again -
    unequipped: the block with the artifact added at that effect against the baseline; equipped: the baseline model with the artifact at that effect against the block without it
    (``block`` = the mean row's own without-artifact block).  {} when the artifact has no chance component in this content."""
    spread = rng_variance.spread(base, art)
    if spread is None:
        return {}
    total, boss, normal = block
    out = {"rng": {k: v for k, v in spread.items() if k not in ("scale",)}}
    for name, scale in spread["scale"].items():
        # Only the BOSS side is a run: the dice are rolled on the boss's qualifying attacks (a pack of normal monsters averages its stacks over its targets and stays at its mean), so in a
        # blended fight (Breakthrough / Hero Dungeon) the normal-monster branch keeps the mean row's own numbers - the re-run's normal DPS carries a small residual of the scaled average
        # rows (the expected-value rows and the companion read ``art_effects.rows``) which is not a run
        if equipped:
            with_total, with_boss, _with_normal = base.block_rel({"artifact_effect_scale": {art: scale}})
            view = copy.copy(base)                      # the model with the artifact at this run's effect plays the baseline: ``_compose`` then reads the same removal convention
            view.total, view.boss_only = with_total, with_boss
            reference = view                            # (view.normal_only stays the mean model's)
        else:
            total, boss, _normal = _toggle_block(base, art, False, star, steps or (), scale)
            normal = block[2]
            reference = base
        pot_eff = 0.0 if steps else (pot * (total / reference.total) if reference.total else pot)
        dollar, pct, _ratio, _ratio_add, _hyp = _compose(reference, equipped, total, boss, normal, pot_eff)
        out[f"gain_{name}"] = dict(pct_gain=pct, dps_gain=dollar, effect_ratio=spread["effect"][name])
    return out


def artifact_rank(rows):
    """Rank the rows in place (``rank_position``) and return the ranking: unlocked artifacts only, best % gain first, ties by table position (the sheet's SUMPRODUCT + COUNTIFS rank)."""
    order = sorted((i for i, r in enumerate(rows) if r["unlocked"]), key=lambda i: (-rows[i]["pct_gain"], i))
    for pos, i in enumerate(order, 1):
        rows[i]["rank_position"] = pos
    for r in rows:
        r.setdefault("rank_position", None)
    return [rows[i]["key"] for i in order]


def artifact_table(base):
    potential = base.inputs.get("artifact_potential_gain") or {}
    steps = getattr(base, "line_steps", None) or {}
    rows = [artifact_row(base, art, potential.get(art, 0.0), steps.get(art)) for art in AD.ARTIFACT_LABELS]
    ranking = artifact_rank(rows)
    return dict(baseline_total=base.total, rows=rows, ranking=ranking)


# ----------------------------------------------------------------------------------------------------------------------------------------------
# companion tables
# ----------------------------------------------------------------------------------------------------------------------------------------------
def _companion_levels(base, level=None):
    """Level of each companion for the comparison table (the CompanionsInput sheet): ``inputs['companion_levels']`` {name: level}, else ``level`` /
    ``inputs['companion_comparison_level']`` for all of them, else the chosen companion's level (10 when none)."""
    given = base.inputs.get("companion_levels") or {}
    default = level if level is not None else base.inputs.get("companion_comparison_level")
    if default is None:
        default = base.model.companion_level or 10
    out = {}
    for name in comp_mod.COMPANIONS_ORDER:
        out[name] = int(given.get(name, default) or 0)
    return out


def companion_rows(base, level=None):
    """``(names, row of one name, finish(rows) -> part)`` of the Companion Comparison table: a row is independent of the others, ``finish`` ranks them."""
    m = base.model
    host = m.comp_host
    pb, pn, w = m.pb_total, m.pn_total, base.w
    cur = m.companion_dps
    levels = _companion_levels(base, level)
    from .common.support import changes_rotation
    # Compare each companion against the same player clock. Faster casts are player damage and must not leak into the other candidates.
    neutral = m
    holds = base.inputs.get("timeline_hold") or ()
    comparison = dict(base.inputs, timeline_hold=tuple(e for e in holds if e[0] != "music_summon"))
    if (len(comparison["timeline_hold"]) != len(holds) or getattr(m.content.timeline, "bishop", None)
            or getattr(m.content.timeline, "support_start", None) is not None):
        neutral = base.module.model(dict(comparison, companion_choice="None", companion_level=0,
                                         _sens={"want_comp_host": True}))
        host = neutral.comp_host
        pb, pn = neutral.pb_total, neutral.pn_total

    def one(name):
        lvl = levels[name]
        r = comp_mod.run(host, name, lvl, m.summon_time_inc) if lvl >= 1 else comp_mod.run(host, "None", 0, m.summon_time_inc)
        candidate = neutral
        if changes_rotation(name, lvl) and m.content.timeline:
            candidate = m if len(comparison["timeline_hold"]) == len(holds) and m.companion_choice == name and m.companion_level == lvl else base.module.model(
                dict(comparison, companion_choice=name, companion_level=lvl, _sens={"want_comp_host": True}))
            r = candidate.companion_result
        ratio = ((1 - w) * _ratio_div(candidate.pb_total + r["comp_boss_dps"], pb)
                 + w * _ratio_div(candidate.pn_total + r["comp_norm_dps"], pn))
        return dict(name=name, level=lvl, unlocked=lvl >= 1, dps_gain=(neutral.player_dps if neutral is not m else base.total - cur) * (ratio - 1),
                    pct_gain=(ratio - 1) * 100 + 100,
                    companion_dps=r["comp_blend_dps"], companion_boss_dps=r["comp_boss_dps"], companion_normal_dps=r["comp_norm_dps"])

    def finish(rows):
        order = sorted((i for i, r in enumerate(rows) if r["unlocked"]), key=lambda i: (-rows[i]["dps_gain"], i))
        for pos, i in enumerate(order, 1):
            rows[i]["rank_position"] = pos
        for r in rows:
            r.setdefault("rank_position", None)
        return dict(baseline_total=base.total, chosen=m.companion_choice, chosen_level=m.companion_level, current_companion_dps=cur,
                    rows=rows, ranking=[rows[i]["name"] for i in order])
    return list(comp_mod.COMPANIONS_ORDER), one, finish


def companion_table(base, level=None):
    names, one, finish = companion_rows(base, level)
    return finish([one(name) for name in names])


def summon_time_rows(base):
    """``(totals, row of one total, finish(rows) -> part)`` of the Summoning-Time potential table (rows of the Sensitivity 'Companion Summoning Time Increase %' table).
    b0 = the Inputs value WITHOUT the boots lines listed on PotentialCubes (``inputs['companion_potential_lines_pct']``, default 0) + Arwen's Glass Shoes.  A row reads the
    total-0 row's numbers too (computed on first use, once)."""
    m = base.model
    host = comp_mod.duration_host(m.comp_host)
    own_lines = _num(base.inputs.get("companion_potential_lines_pct"))
    b0 = max(0, _num(base.inputs.get("companion_summon_time_increase_pct")) - own_lines) + art_mod.summon_time_inc_pct(base.eq)
    choice, lvl = m.companion_choice, m.companion_level
    pb, pn, w = m.pb_total, m.pn_total, base.w
    teff = m.pvp_len if m.monster_type == "pvp" else m.fight_duration
    tb0 = m.content.boss_appear
    tbp = max(0.000001, (teff - tb0) if tb0 > 0 else 1)
    typed_wo_lines = max(0, _num(base.inputs.get("companion_summon_time_increase_pct")) - own_lines)
    results, exact = {}, {}

    def at(x):
        if x not in results:
            results[x] = comp_mod.run(host, choice, lvl, b0 + x)
            # the WHOLE model at every total (2026-12-17): the companion-only columns hold the player's DPS fixed, so a stun that raises the PLAYER's boss damage (Blaze Wizard's
            # 2nd Maelstrom) is invisible in ``weighted_dps_change``; ``exact_weighted_dps_change`` is the real gain (Arwen's Glass Shoes is added by the model itself)
            exact[x] = base.never_worse_block("companion_summon_time_increase_pct", {"companion_summon_time_increase_pct": typed_wo_lines + x}, {}, rebuild=True, full_search=True)
        return results[x], exact[x]

    def dm(r):
        return pb * tbp + r["dmg_b"] + r["upl_b"] + r["ext"]

    def tm(r):
        return tbp + r["E"]

    def one(x):
        r0, e0 = at(0)
        r, e = at(x)
        row = dict(total_pct=x, summon_time_increase_pct=b0 + x, companion_dps=r["comp_blend_dps"], best_candidate=r["best"], summon_time_s=r["s"], window_s=r["W"])
        if tb0 > 0:
            row["avg_boss_dps_change"] = (((dm(r) / tm(r)) / (dm(r0) / tm(r0)) - 1) if dm(r0) != 0 and tm(r0) != 0 else 0.0)
            row["boss_phase_time_factor"] = tm(r) / tm(r0)
            row["boss_damage_change"] = (dm(r) / dm(r0) - 1) if dm(r0) != 0 else 0.0
        else:
            row["avg_boss_dps_change"] = row["boss_phase_time_factor"] = row["boss_damage_change"] = None
        row["normal_dps_change"] = ((pn + r["comp_norm_dps"]) / (pn + r0["comp_norm_dps"]) - 1) if (pn + r0["comp_norm_dps"]) != 0 else 0.0
        row["weighted_dps_change"] = ((1 - w) * _ratio_div(pb + r["comp_boss_dps"], pb + r0["comp_boss_dps"])
                                      + w * _ratio_div(pn + r["comp_norm_dps"], pn + r0["comp_norm_dps"]) - 1)
        row["exact_weighted_dps_change"] = (1 - w) * _ratio_div(e[1], e0[1]) + w * _ratio_div(e[2], e0[2]) - 1
        return row

    def finish(rows):
        return dict(b0=b0, companion=choice, companion_level=lvl, boss_phase_content=tb0 > 0, rows=rows)
    return list(COMPANION_POT_TOTALS), one, finish


def summon_time_table(base):
    totals, one, finish = summon_time_rows(base)
    return finish([one(x) for x in totals])


# ----------------------------------------------------------------------------------------------------------------------------------------------
# CDR milestones
# ----------------------------------------------------------------------------------------------------------------------------------------------
def cdr_rows(base):
    """``(values, row of one value, finish(rows) -> part)`` of the CDR milestone sweep.  ``step_gain`` is the gain over the PREVIOUS milestone, so the rows are asked in order
    (the previous total is computed first when it is not known yet)."""
    totals = {}

    def block_at(i):
        if i not in totals:
            cdr = CDR_SWEEP_VALUES[i]
            totals[i] = base.cooldown_block("skill_cooldown_decrease", cdr, {}, rebuild=True, full_search=True)       # (the chains a shorter cooldown allows; a total at or below the baseline's own keeps the probe)
            if i > 0 and CDR_SWEEP_VALUES[i - 1] > _num(base.inputs.get("skill_cooldown_decrease")) and not base.naive and base.chains() is not None:
                # more cooldown decrease can only help: every chain of the smaller decrease is still possible, so the table never steps down (the verified builds of two milestones differ by a few hundredths)
                before = block_at(i - 1)
                if base.weighted_ratio(before[1], before[2]) > base.weighted_ratio(totals[i][1], totals[i][2]):
                    totals[i] = before
        return totals[i]

    def total_at(i):
        return block_at(i)[0]

    def growth_at(i):
        """The time-weighted growth over the baseline at milestone ``i`` (bug 9: the two branches' own ratios blended by the time weights)."""
        _total, boss, normal = block_at(i)
        return base.weighted_ratio(boss, normal)

    def one(cdr):
        i = CDR_SWEEP_VALUES.index(cdr)
        total = total_at(i)
        # ``pct_gain`` / ``step_gain`` are the workbook's table (the dollar blend of the two branches: parity with the Excel golden); ``pct_gain_weighted`` / ``step_gain_weighted_pct`` are the
        # same two numbers as the time-weighted growth, which is what the app shows (2026-12-23: the dollar blend is never shown; they are equal in a fight with one branch)
        return dict(cdr=cdr, total_dps=total, step_gain=(total - total_at(i - 1)) if i > 0 else 0.0,
                    pct_gain=(0 if base.total == 0 else (total - base.total) / base.total * 100),
                    pct_gain_weighted=(growth_at(i) - 1) * 100, step_gain_weighted_pct=(growth_at(i) - growth_at(i - 1)) * 100 if i > 0 else 0.0)

    def finish(rows):
        return dict(baseline_total=base.total, current_cdr=_num(base.inputs.get("skill_cooldown_decrease")), rows=rows,
                    note="step function in fixed-duration content (exact cast counts); fixed-duration content only")
    return list(CDR_SWEEP_VALUES), one, finish


def cdr_table(base):
    values, one, finish = cdr_rows(base)
    return finish([one(v) for v in values])


# ----------------------------------------------------------------------------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------------------------------------------------------------------------
PARTS = ("stats", "artifacts", "companions", "summon_time", "cdr")


def _which(which):
    """The requested parts in canonical order (``None`` = all); ValueError for an unknown one."""
    which = list(PARTS) if which is None else ([which] if isinstance(which, str) else list(which))
    for p in which:
        if p not in PARTS:
            raise ValueError(f"unknown part {p!r} (choose from {PARTS})")
    return [p for p in PARTS if p in which]


# Work estimate of one row, in units of ~0.05 s of the dev laptop (a plain +1 step block): used only to ORDER the stream (cheap rows first) and to scale a progress bar.
# Calibrated on the owner profile (FP Mage Chapter Boss / Breakthrough, KNOWN_GAPS "Streamed stat values (2026-12-21)"); an estimate, never an input of any number.
COST_PLAIN = 1.0              # a stat's +1 step, a closed-form companion row costs less (COST_COMPANION)
COST_ROTATION = 12.0          # a stat that changes the rotation (``ROTATION_KEYS``): the block plays a new cast timeline
COST_BUFF_DURATION = 6.0
COST_LEVEL_MP = 20.0          # skill level rows with a Total MP: three probes, each with its loosened-pin candidate
COST_MP_FLAT = 30.0           # Max MP (flat): four probes
COST_MP_PCT = 3.0
COST_ATTACK_SPEED = COST_PLAIN  # Attack Speed in a timed fight: the analytic stack (smoothing.ANALYTIC): the typed plan's own result + two closed-form (Average mode) runs, milliseconds (it was 400: six placement searches); shared with the cube lines / Equipment compare
COST_ARTIFACT = 1.0           # an equip toggle
COST_ARTIFACT_ROTATION = 12.0   # ROTATION_ARTIFACTS: the toggle changes the rotation itself
COST_ARTIFACT_SPREAD = 3.0    # chance artifacts (p75 / p90 re-runs)
COST_COMPANION = 0.2          # closed-form companion run
COST_COMPANION_ROTATION = 2.0  # a companion that changes the player's rotation (Bishop, the haste companions: engine/common/support.py) in a timed fight: a whole model build + its support probe
COST_SUMMON = 1.0             # one exact block (full summon-time search)
COST_CDR = 4.0                # one cooldown value: the pinned replay + the verified chain changes (``_Base.cooldown_block``)


def _stat_cost(key, has_mp):
    if key == "mp_flat":
        return COST_MP_FLAT
    if key == "mp_pct_equips":
        return COST_MP_PCT
    if has_mp and key in LEVEL_KEYS:
        return COST_LEVEL_MP
    if key == "attack_speed":
        return COST_ATTACK_SPEED
    if key == "skill_cooldown_decrease":
        return COST_CDR
    if key == "buff_duration_increase_pct":
        return COST_BUFF_DURATION
    if key in ROTATION_KEYS:
        return COST_ROTATION
    return COST_PLAIN


def _artifact_cost(art):
    return COST_ARTIFACT_ROTATION if art in ROTATION_ARTIFACTS else COST_ARTIFACT_SPREAD if rng_variance.has_spread(art) else COST_ARTIFACT


def _plan(spec, inputs, which, stat_keys=None):
    """The stream's plan, from the inputs alone (nothing is built yet): per part the ``{key, label, cost}`` of every row in table order.  ``stat_keys`` (a set of stat row keys): the ``stats`` part holds
    only those rows (``stat_entries``)."""
    has_mp = _num(inputs.get("total_mp")) > 0
    items = {}
    for part in which:
        if part == "stats":
            items[part] = [dict(key=k, label=lab, cost=_stat_cost(k, has_mp)) for k, lab, _kind in stat_entries(spec, has_mp, stat_keys)]
        elif part == "artifacts":
            items[part] = [dict(key=k, label=lab, cost=_artifact_cost(k)) for k, lab in AD.ARTIFACT_LABELS.items()]
        elif part == "companions":
            from .common.support import changes_rotation
            from .common.timeline import timeline_on
            timed = timeline_on(inputs.get("timeline_mode"))
            levels = inputs.get("companion_levels") or {}
            default = inputs.get("companion_comparison_level")
            if default is None:
                default = inputs.get("companion_level") or 10
            items[part] = [dict(key=n, label=n, cost=COST_COMPANION_ROTATION if timed and changes_rotation(n, int(levels.get(n, default) or 0)) else COST_COMPANION) for n in comp_mod.COMPANIONS_ORDER]
        elif part == "summon_time":
            items[part] = [dict(key=x, label=f"+{x}%", cost=COST_SUMMON) for x in COMPANION_POT_TOTALS]
        else:
            items[part] = [dict(key=v, label=f"{v:g}%", cost=COST_CDR) for v in CDR_SWEEP_VALUES]
    return items


def plan(class_module, inputs, which=None, stat_keys=None):
    """The ``plan`` event of ``run_iter`` (``{parts, items, total, cost}``), from the inputs alone: nothing is built.  NotImplementedError / ValueError like ``run``."""
    spec = _spec_of(class_module)
    which = _which(which)
    items = _plan(spec, inputs, which, stat_keys)
    return dict(parts=list(which), items=items, total=sum(len(v) for v in items.values()), cost=sum(i["cost"] for v in items.values() for i in v))


def replay_events(class_module, inputs, which, result):
    """The events of a FINISHED run (``run`` / ``assemble``'s result for the same ``inputs`` / ``which``) as a short stream: ``plan``, ``base``, one ``part`` per part, ``done`` (no ``row``
    events: a client that renders rows as they arrive has the whole part at once).  What the API answers a streaming request with when the result is cached."""
    first = plan(class_module, inputs, which)
    total, cost = first["total"], first["cost"]
    counters = dict(done=total, total=total, cost_done=cost, cost_total=cost, t=0.0)
    yield (None, "plan", first)
    yield (None, "base", dict({k: v for k, v in result.items() if k not in PARTS}, t=0.0))
    for part in first["parts"]:
        if part in result:
            yield (part, "part", dict(data=result[part], **counters))
    yield (None, "done", counters)


def run_iter(class_module, inputs, which=None, naive=False, companion_level=None, cheap_first=True, stat_keys=None):
    """The tables of ``run`` as a stream of events ``(part, kind, payload)`` (``part`` is ``None`` for the whole-run events); every payload is JSON-able:

    * ``(None, "plan", {parts, items: {part: [{key, label, cost}]}, total, cost})`` first, from the inputs alone: the parts, every row of every part in TABLE order and the number of rows
      (``total``) / their estimated work (``cost``, relative units, only for a progress bar);
    * ``(None, "base", header)`` once the baseline model is built (the placement choice happens once per stream): ``header`` = the top-level fields of ``run``'s result;
    * ``(part, "row", {index, key, row, done, total, cost_done, cost_total, t})`` per finished row: ``row`` is the row as the final table has it (``index`` = its table position; the ranking
      fields ``rank_position`` of the artifact / companion rows are ``None`` until the part is complete), ``t`` = seconds since the start of the run;
    * ``(part, "part", {data, done, total, cost_done, cost_total, t})`` when a part is complete: ``data`` = the part exactly as ``run`` returns it;
    * ``(None, "done", {done, total, cost_done, cost_total, t})`` last.

    ``cheap_first`` (default) runs the rows in order of their estimated cost (plain stat steps, companions, artifacts first; Attack Speed / Skill Level / Max MP probes last): the rows
    are independent, so the tables are bit-identical to ``cheap_first=False`` (table order, what ``run`` uses).  An exception ends the iterator (what has been yielded stays valid).
    ``close()`` / dropping the generator stops it after the row in progress.  NotImplementedError for a class without a spec, ValueError for an unknown part, both before the first event.
    ``stat_keys`` (a set of stat row keys, default None = every row): the ``stats`` part holds only those rows - what the Cubes tab prices from (``cubes.lines_rate_keys``: the heavy rows are not read by it);
    every row is the very row of the full table (``stat_row`` is independent of the others), the part is not a whole table (the web's Stat values never asks for one)."""
    spec = _spec_of(class_module)
    first = plan(class_module, inputs, which, stat_keys)
    which, items, total, cost_total = first["parts"], first["items"], first["total"], first["cost"]
    t0 = time.perf_counter()

    def clock():
        return round(time.perf_counter() - t0, 3)
    yield (None, "plan", first)
    base = _Base(inputs, naive=naive, class_module=class_module)
    header = dict(class_id=class_module.CLASS_ID, content_type=base.model.content_type, baseline_total=base.total, baseline_boss_total=base.boss_only,
                  baseline_normal_total=base.normal_only, normal_weight=base.w, semantics="naive" if naive else "workbook")
    if base.typed_info is not None and base.typed_info["notes"]:
        header["typed_notes"] = list(base.typed_info["notes"])        # e.g. typed_below_artifact:<id>: the typed value is smaller than that equipped artifact's effect
    yield (None, "base", dict(header, t=clock()))
    # per part: (row functions in table order, finish(rows) -> the part)
    work = {}
    has_mp = _num(base.inputs.get("total_mp")) > 0
    for part in which:
        if part == "stats":
            work[part] = ([(lambda k=k, lab=lab, kind=kind: stat_row(base, k, lab, kind)) for k, lab, kind in stat_entries(spec, has_mp, stat_keys)], lambda rows: stats_part(base, rows))
        elif part == "artifacts":
            lines = base.inputs.get("artifact_lines")
            if lines:
                # the potential lines are applied to the equip block's stats (exact), not priced by a rate x points estimate
                base.line_steps = {art: st for art, entry in lines.items() if art in AD.ARTIFACT_LABELS and isinstance(entry, dict) for st in [line_steps(base, art, _line_entry(entry))] if st}
            potential = base.inputs.get("artifact_potential_gain") or {}
            steps = getattr(base, "line_steps", None) or {}

            def finish_artifacts(rows):
                return dict(baseline_total=base.total, rows=rows, ranking=artifact_rank(rows))
            work[part] = ([(lambda art=art: artifact_row(base, art, potential.get(art, 0.0), steps.get(art))) for art in AD.ARTIFACT_LABELS], finish_artifacts)
        else:
            keys, one, finish = {"companions": lambda: companion_rows(base, companion_level), "summon_time": lambda: summon_time_rows(base), "cdr": lambda: cdr_rows(base)}[part]()
            work[part] = ([(lambda one=one, key=key: one(key)) for key in keys], finish)
    queue = [(part, i) for part in which for i in range(len(items[part]))]
    if cheap_first:
        queue.sort(key=lambda pi: (items[pi[0]][pi[1]]["cost"], PARTS.index(pi[0]), pi[1]))      # (stable: equal costs keep table order, which the ordered rows - CDR steps - rely on)
    rows = {part: [None] * len(items[part]) for part in which}
    left = {part: len(items[part]) for part in which}
    done, cost_done = 0, 0.0
    for part, i in queue:
        row = work[part][0][i]()
        rows[part][i] = row
        done += 1
        cost_done += items[part][i]["cost"]
        shown = dict(row, rank_position=None) if part in ("artifacts", "companions") else dict(row)
        yield (part, "row", dict(index=i, key=items[part][i]["key"], row=shown, done=done, total=total, cost_done=cost_done, cost_total=cost_total, t=clock()))
        left[part] -= 1
        if left[part] == 0:
            yield (part, "part", dict(data=work[part][1](rows[part]), done=done, total=total, cost_done=cost_done, cost_total=cost_total, t=clock()))
    yield (None, "done", dict(done=done, total=total, cost_done=cost_done, cost_total=cost_total, t=clock()))


def assemble(events):
    """The result of ``run`` from the events of ``run_iter`` (or the ``base`` / ``part`` events of a stream, however they were ordered): the header, then the parts in table order."""
    header, parts = None, {}
    for part, kind, payload in events:
        if kind == "base":
            header = {k: v for k, v in payload.items() if k != "t"}
        elif kind == "part":
            parts[part] = payload["data"]
    if header is None:
        raise ValueError("no base event")
    out = dict(header)
    for p in PARTS:
        if p in parts:
            out[p] = parts[p]
    return out


def run(class_module, inputs, which=None, naive=False, companion_level=None):
    """Sensitivity tables of ``inputs`` (the ``<class>.compute`` input dict; extra optional keys: ``artifact_stars`` {id: star}, ``artifact_potential_gain``
    {id: DPS}, ``artifact_lines`` {id: {star?, lines}} (the potential lines entered on the Artifacts tab: priced here and added to that artifact's equip / removal row, see
    ``lines_potential_gains``), ``companion_levels`` {name: level}, ``companion_potential_lines_pct``).  ``which``: iterable of PARTS (default all).  JSON-serialisable.
    NotImplementedError for a class without a spec (``engine/sens_specs``).  The same tables, bit for bit, as the stream of ``run_iter`` (this runs it in table order)."""
    return assemble(run_iter(class_module, inputs, which, naive=naive, companion_level=companion_level, cheap_first=False))


def semantic_differences(class_module, inputs):
    """{stat key: (workbook-semantics DPS gain, plain re-run DPS gain)} - where the two differ (documentation helper)."""
    a = stat_table(_Base(inputs, class_module=class_module))["rows"]
    b = stat_table(_Base(inputs, naive=True, class_module=class_module))["rows"]
    return {x["key"]: (x["dps_gain"], y["dps_gain"]) for x, y in zip(a, b) if x["dps_gain"] != y["dps_gain"]}


def timeline_equipment(module, inputs, comparison, mapping):
    """Re-evaluate a whole item. Line gains remain marginal estimates for display."""
    base = _Base(inputs, class_module=module)
    kinds = {k: kind for k, _, kind in tuple(base.spec.stat_list) + ENGINE_STATS}
    extras = dict(base.spec.mult_extra)
    for side in ("current", "new"):
        item = comparison[side]
        changes = {}
        for row in item["rows"]:
            key = mapping.get(row["stat"])
            if key and row["value"]:
                changes[key] = changes.get(key, 0) + row["value"]
        overrides, hooks = {}, {}
        for key, amount in changes.items():
            old = _num(base.inputs.get(key))
            kind = kinds.get(key)
            extra = _num(getattr(base.model, extras[key])) if key in extras else 0
            # Each same-stat group is one source, including diminishing-return fields.
            new = old + amount * (_new_value(kind, old, extra) - old)
            overrides[key] = new
            for name, value in _stat_sens(base, key, old, new).items():
                if name.endswith(("_ratio", "_factor")):
                    hooks[name] = hooks.get(name, 1) * value
                else:
                    hooks[name] = hooks.get(name, 0) + value
        # the TIME-WEIGHTED growth (the boss and the normal-monster DPS each grow on their own; owner 2026-12-24), in units of Total for ``total_gain``; not reachable from the app (it prices
        # through ``line_pricing.equipment_exact``), kept for the timeline test
        ratio = base.weighted_ratio(*base.block_rel(overrides, hooks)[1:]) if changes else 1.0
        item.update(total_gain=base.total * (ratio - 1), pct=(ratio - 1) * 100)
    delta = comparison["new"]["pct"] - comparison["current"]["pct"]
    comparison.update(delta_pct=delta, delta_dps=comparison["new"]["total_gain"] - comparison["current"]["total_gain"],
                      better="new" if delta > 0 else "current" if delta < 0 else "equal", timeline=True)
