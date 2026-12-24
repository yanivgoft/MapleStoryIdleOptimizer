"""Cheap estimate of the Chapter Breakthrough goal progress and weights - RESEARCH PROTOTYPE (2026-12-24, ``docs/combat/goal_weight_estimate.md``).  Pure functions on plain numbers;
NOT wired into ``compute`` and imported by no production module.

What it is for.  ``goals.py`` measures how far a character's baseline is from the two goals (clear the pack, kill the boss) by bisection on the replay (0.1 - 0.7 s) and turns the two
progresses into the weight of the normal-monster branch.  The question was whether a closed formula on the branch DPS can stand in for the replay.  What the research found:

* THE NEEDED DAMAGE IS SIMPLE.  The boss HP is the SAME multiple of the pack's cumulative HP in all 418 stages (``HP_RATIO`` = 0.13054830287, exact to 1e-11), so the needed DPS of the two
  branches are ``Y = boss HP / T_boss`` and ``X = pack HP / T_normal`` and their ratio is ``7.66 x T_boss / T_normal`` (about 6.3 - 7.1) in every stage: no curve over the stages is needed.
* THE ACHIEVED DAMAGE IS NOT THE DPS.  ``p_boss = e_boss x boss_dps x T_boss / boss HP`` and ``p_normal = e_normal x normal_dps x T_normal / pack HP`` hold with an EFFICIENCY ``e``
  that the replay decides (how many of the ledger's targets stand inside the skills' areas, overkill, the boss's wall clock ...): ``e_boss`` ~ 1.0 without a companion and 0.6 - 0.9 with one,
  ``e_normal`` 0.3 - 1.0 by class, level, skill levels, stage layout and companion.  ``e`` is constant along the damage scale (+-1 %), so it is a property of the CHARACTER, not of the stage's HP.
* HENCE ``calibrate`` (ONE true run measures the two efficiencies, uncapped) + ``Calibration.estimate`` (every later stat change moves the DPS features and the progress follows the ratio) is
  the accurate use of the formula: multiplicative stat changes (damage, boss / normal damage, final damage, crit, defence penetration ...) are followed to ~0.4 points of weight (+10 %) / ~1.5
  (+50 %); a change of the ROTATION (attack speed, cooldown, buff duration, target count, skill-level mix, level, companion, stage) re-rolls the efficiency by 3 - 18 % and needs a new
  calibration (``needs_recalibration``).  The class table ``CLASS_EFFICIENCY`` (no calibration at all) is only an order of magnitude: see the report.
* THE WEIGHT HAS A CLIFF.  ``goals.weight_of`` reads progress only up to 120 %: one goal at >= 120 % gives its branch weight 2 %, both give EQUAL, so a +1 % damage change can move the weight by
  48 points.  No estimator can be better than the replay there; ``weight_slope`` gives the amplification (how many points of weight one % of progress error costs).

* THE TRUTH TABLE (FP Mage pilot, 2026-12-24, last section of this module and docs/combat/goal_weight_estimate.md section 11): the efficiency itself looked up in an offline table of true
  derivations indexed by level bracket, companion summon-time bracket (+ companion / identity), buff duration, cooldown, skill level and a stage factor; STEP lookups only.  Measured: 3.8 points
  mean error, 81 % of random characters within 5 points; no smoother than the replay (its jitter under small rotation changes is the same), not faster in any way that matters (the derivation is
  0.1 - 0.3 s of a compute), a model change makes it stale.

Features come from the caller (``features_of`` reads them off an evaluated model: the plain-rotation timeline build, or an Average-mode build which is 25x cheaper and about as good once
calibrated).  Nothing here touches the engine's state.
"""
from collections import namedtuple

from ..data.rush_hp import BOSS_HP, PATTERNS, STAGES
from .goals import FLOOR, MARGIN, P_MIN, weight_of

HP_RATIO = 0.13054830287          # boss HP / cumulative normal HP: the same in every one of the 418 stages (``hp_ratio`` recomputes it, the test pins the constant)

Features = namedtuple("Features", "boss_dps normal_dps stage t_normal t_boss")                       # what one character contributes (``features_of``)
Efficiency = namedtuple("Efficiency", "normal boss")                                                 # progress / (DPS x T / HP) per branch
Estimate = namedtuple("Estimate", "p_normal p_boss weight")
UNIT = Efficiency(1.0, 1.0)                                                                           # the owner's hypothesis taken literally (every ledger dollar lands)

# (class id, with a companion) -> efficiency measured on the generic late-game character (level 140, chapters >= 39 regime): ``tests``' table, median over the damage ladder.  An ORDER OF MAGNITUDE
# only: the same class at level 80 / 200 or with other skill levels moves ``normal`` by 0.6 - 1.3x, another companion by +-15 %, another stage layout by +-20 % in some classes.
CLASS_EFFICIENCY = {
    ("bishop", False): Efficiency(0.90, 1.00), ("bishop", True): Efficiency(0.74, 0.83),
    ("blaze_wizard", False): Efficiency(0.59, 1.00), ("blaze_wizard", True): Efficiency(0.46, 0.87),
    ("bowmaster", False): Efficiency(0.87, 1.00), ("bowmaster", True): Efficiency(0.70, 0.81),
    ("buccaneer", False): Efficiency(0.51, 1.00), ("buccaneer", True): Efficiency(0.33, 0.80),
    ("corsair", False): Efficiency(0.48, 0.96), ("corsair", True): Efficiency(0.44, 0.77),
    ("dark_knight", False): Efficiency(0.87, 0.97), ("dark_knight", True): Efficiency(0.68, 0.87),
    ("dawn_warrior", False): Efficiency(0.76, 1.00), ("dawn_warrior", True): Efficiency(0.51, 0.81),
    ("fp_mage", False): Efficiency(0.76, 1.00), ("fp_mage", True): Efficiency(0.52, 0.80),
    ("hero", False): Efficiency(0.95, 1.00), ("hero", True): Efficiency(0.66, 0.84),
    ("ice_lightning_mage", False): Efficiency(0.46, 1.00), ("ice_lightning_mage", True): Efficiency(0.53, 0.82),
    ("marksman", False): Efficiency(0.58, 0.88), ("marksman", True): Efficiency(0.42, 0.84),
    ("night_lord", False): Efficiency(0.97, 0.91), ("night_lord", True): Efficiency(0.73, 0.69),
    ("night_walker", False): Efficiency(0.80, 1.00), ("night_walker", True): Efficiency(0.55, 0.82),
    ("paladin", False): Efficiency(0.87, 1.00), ("paladin", True): Efficiency(0.66, 0.85),
    ("shadower", False): Efficiency(0.77, 0.89), ("shadower", True): Efficiency(0.57, 0.74),
    ("wind_archer", False): Efficiency(0.39, 0.88), ("wind_archer", True): Efficiency(0.58, 0.83),
}
GENERIC_EFFICIENCY = {False: Efficiency(0.77, 1.00), True: Efficiency(0.56, 0.82)}                    # class-free medians (with / without a companion)

# the stats whose change re-rolls the efficiency (they move the rotation, the skill mix or the geometry): measured 3 - 18 % of progress error after a plain ratio rescale, whatever the size of the
# step (attack speed +10: 11 %, +30: 11 %; cooldown +3: 18 %, +8: 13 %; buff duration +10: 8 %; targets +1: 3 %, +3: 7 %; level -10: 9 %; skill damage +50: 10 %).  Everything else is a multiplier.
ROTATION_KEYS = ("attack_speed", "skill_cooldown_decrease", "buff_duration_increase_pct", "basic_attack_target_increase", "skill_damage", "basic_attack_damage",
                 "skill_lvl_1st", "skill_lvl_2nd", "skill_lvl_3rd", "skill_lvl_4th", "skill_lvl_all", "level", "companion_choice", "companion_level",
                 "companion_summon_time_increase_pct", "chapter_stage", "content_type", "max_enemies_hit", "total_mp")


# --------------------------------------------------------------------------- the needed damage (data only)
def stage_hp(stage):
    """``(boss HP, cumulative HP of the 57 normal monsters)`` of ``stage`` = ``(chapter, stage)`` (the replay's own tables: ``rush_hp``)."""
    pattern, *values = STAGES[stage]
    return BOSS_HP[stage], sum(3 * values[int(c)] for c in PATTERNS[pattern])


def hp_ratio(stage):
    """Boss HP over the pack's cumulative HP (``HP_RATIO`` in every stage)."""
    boss, pack = stage_hp(stage)
    return boss / pack


def needed_dps(stage, t_normal, t_boss):
    """``(X, Y)``: the DPS the pack (cumulative HP over the normal phase) and the boss (HP over the boss phase) need - the owner's 'needed DPS per branch'.  ``Y / X = HP_RATIO x t_normal / t_boss``."""
    boss, pack = stage_hp(stage)
    return pack / t_normal, boss / t_boss


def needed_ratio(t_normal, t_boss):
    """Needed normal DPS over needed boss DPS, ``X / Y = (1 / HP_RATIO) x t_boss / t_normal`` (6.3 at 16.5 s / 20 s)."""
    return t_boss / (HP_RATIO * t_normal)


# --------------------------------------------------------------------------- features
def features_of(model):
    """The ``Features`` of an evaluated Breakthrough model (read only): its two branch DPS (companion included, ``placement.branch_totals``), the stage and the two phase lengths the replay uses
    (``motion.split`` = the pack phase, the rest of the fight = the boss phase).  The model is the plain-rotation timeline build (~15 - 150 ms) or an Average-mode build (~3 ms)."""
    cr = model.companion_result
    boss = model.pb_total + (cr["comp_boss_dps"] if cr else 0.0)
    normal = model.pn_total + (cr["comp_norm_dps"] if cr else 0.0)
    split = model.content.timeline.motion.split / 1000
    return Features(boss, normal, (model.content.chapter, model.content.stage), split, model.fight_duration - split)


def raw_progress(f):
    """``(p_normal, p_boss)`` with efficiency 1: the achieved damage over the needed one, ``dps x T / HP`` per branch (the hypothesis as stated; an upper bound, 1.3x - 2.5x too high)."""
    boss, pack = stage_hp(f.stage)
    return f.normal_dps * f.t_normal / pack, f.boss_dps * f.t_boss / boss


# --------------------------------------------------------------------------- estimate
def estimate(f, efficiency=UNIT):
    """``Estimate(p_normal, p_boss, weight)`` of ``Features`` ``f`` under ``efficiency`` (progress clipped like the production read: ``[P_MIN, MARGIN]``, weight = ``goals.weight_of``)."""
    p_n, p_b = raw_progress(f)
    p_n, p_b = p_n * efficiency.normal, p_b * efficiency.boss
    return Estimate(p_n, p_b, weight_of(min(MARGIN, max(P_MIN, p_n)), min(MARGIN, max(P_MIN, p_b))))


def class_estimate(f, class_id, companion):
    """The table-only estimate (no replay, no calibration): ``CLASS_EFFICIENCY`` of the class, ``GENERIC_EFFICIENCY`` for an unknown one.  An order of magnitude, see the module docstring."""
    return estimate(f, CLASS_EFFICIENCY.get((class_id, bool(companion)), GENERIC_EFFICIENCY[bool(companion)]))


Calibration = namedtuple("Calibration", "features efficiency p_normal p_boss")


def calibrate(f, p_normal, p_boss):
    """One TRUE measurement (``p_normal`` / ``p_boss`` = the replay's progress, UNCAPPED: a value read at the 1.2 cap or the 0.05 floor says nothing about the ratio, ``ValueError``) turned into the
    character's efficiency: the calibration every later ``Calibration.estimate`` rescales from."""
    for p in (p_normal, p_boss):
        if not P_MIN < p < MARGIN * 4:
            raise ValueError(f"progress {p} is not an uncapped measurement")
    raw_n, raw_b = raw_progress(f)
    if raw_n <= 0 or raw_b <= 0:
        raise ValueError("calibration needs both branches' DPS")
    return Calibration(f, Efficiency(p_normal / raw_n, p_boss / raw_b), p_normal, p_boss)


def rescale(cal, f):
    """``Estimate`` of the character with features ``f`` from calibration ``cal`` (same stage and rotation): progress follows the DPS ratio, ``p = p_cal x dps / dps_cal`` per branch - the
    stage's HP and the phase lengths cancel when ``f`` is at the calibration's stage."""
    return estimate(f, cal.efficiency)


def needs_recalibration(before, after):
    """Whether a change of the user's inputs (``before`` / ``after`` = the inputs dicts) re-rolls the efficiency: any key of ``ROTATION_KEYS`` differs.  A pure multiplier (damage, boss / normal damage,
    final damage, crit, defence penetration ...) never does."""
    return any(before.get(k) != after.get(k) for k in ROTATION_KEYS)


# --------------------------------------------------------------------------- how much a progress error costs
def weight_slope(p_normal, p_boss):
    """Points of weight per 1 % relative error of ``p_normal`` (the cliff amplifier): ``d w / d ln p_n`` at ``(p_normal, p_boss)`` x 0.01 x 100.  0 outside the open interval (floor / cap / equal)."""
    if not (P_MIN < p_normal < MARGIN and P_MIN < p_boss < MARGIN):
        return 0.0
    n, b = MARGIN - p_normal, MARGIN - p_boss
    d = n + b
    # w = n / d, n = MARGIN - p_n: dw/dp_n = (-d + n) / d^2 = -b / d^2 ; d p_n = p_n x 0.01
    return -b / (d * d) * p_normal * 0.01 * 100


def tolerated_rho_error(p_boss, rho=1.0, points=5.0):
    """Relative error of ``rho = p_normal / p_boss`` that moves the weight by ``points`` (at progress ``p_boss`` and ratio ``rho``): the accuracy an estimator needs.  Shrinks as the goals near 120 %."""
    p_n = rho * p_boss
    if not (P_MIN < p_n < MARGIN and P_MIN < p_boss < MARGIN):
        return 0.0
    n, b = MARGIN - p_n, MARGIN - p_boss
    d = n + b
    dw_drho = -b * p_boss / (d * d)              # d w / d rho
    return abs(points / 100 / (dw_drho * rho))


# --------------------------------------------------------------------------- the truth table (FP Mage pilot, 2026-12-24)
# An efficiency table is DATA (``engine/data/goal_efficiency.py``, built offline by ``data/porting/goal_efficiency.py``: one true derivation per entry on a fixed reference character) with STEP
# lookups only (owner, 2026-12-24: only unlocks / thresholds change anything, nothing is interpolated): the level bracket of the class's own unlock / mastery thresholds, the companion's summoning
# time increase bracket (floor: 0 - 11.9 % is the 0 bracket, 12 % its own), the nearest buff-duration, cooldown-decrease and skill-level brackets, and - without the companion's identity - either
# ``flag`` (a companion is present: one entry per summon bracket) or ``identity`` (one entry per companion: the reference the flag is measured against).  A per-stage factor corrects the stage layout.
# Not axes: the damage-type stats (the efficiency is flat along the damage scale, +-1 %: they are carried by the live DPS of the two branches), attack speed (its shift of the weight is
# measured in the report), Total MP (the table assumes the MP sweet spot is reached).
def bucket(x, lows, mode="nearest"):
    """Index of the bracket ``x`` falls in: ``floor`` = the largest lower bound <= x (a threshold: below the first bound it is the first bracket), ``nearest`` = the closest bound."""
    if mode == "floor":
        return max((i for i, low in enumerate(lows) if low <= x + 1e-9), default=0)
    return min(range(len(lows)), key=lambda i: abs(lows[i] - x))


def content_phases(stage):
    """``(normal phase, boss phase)`` seconds of the stage as the content defines them (``content.breakthrough_phases``): the clocks the table's efficiencies are defined with (no timeline needed)."""
    from .content import breakthrough_phases
    return breakthrough_phases(int(stage[0]))


def lookup(table, level, companion, summon=0.0, buff=0.0, cdr=0.0, skill=100, identity=False):
    """``Efficiency(normal, boss)`` of a character from ``table`` (the data dict of ``engine/data/goal_efficiency.py``): STEP lookups on the brackets only.  ``companion`` = a name or 'None';
    ``skill`` = the 4th-job skill-level bonus total (``skill_lvl_4th`` + ``skill_lvl_all``); ``identity`` selects the per-companion entries instead of the one per summon bracket."""
    axes, modes = table["axes"], table["modes"]
    bracket = max((i for i, first in enumerate(table["brackets"]) if level >= first), default=0)
    i, j, k = (bucket(buff, axes["buff"], modes["buff"]), bucket(cdr, axes["cdr"], modes["cdr"]), bucket(skill, axes["skill"], modes["skill"]))
    n_b, n_c, n_k = len(axes["buff"]), len(axes["cdr"]), len(axes["skill"])
    if companion == "None" or companion not in table["companions"]:
        idx = ((bracket * n_b + i) * n_c + j) * n_k + k
        return Efficiency(table["none_normal"][idx], table["none_boss"][idx])
    s = bucket(summon, axes["summon"], modes["summon"])
    n_s = len(axes["summon"])
    if identity:
        c = table["companions"].index(companion)
        idx = (((((bracket * len(table["companions"]) + c) * n_s + s) * n_b + i) * n_c + j) * n_k + k)
        return Efficiency(table["id_normal"][idx], table["id_boss"][idx])
    idx = ((((bracket * n_s + s) * n_b + i) * n_c + j) * n_k + k)
    return Efficiency(table["flag_normal"][idx], table["flag_boss"][idx])


def table_estimate(table, boss_dps, normal_dps, stage, level, companion, summon=0.0, buff=0.0, cdr=0.0, skill=100, identity=False):
    """``Estimate`` of a character from the truth table: efficiency by ``lookup`` x the stage factor, progress from the live branch DPS (the plain-rotation timeline build the table was made with)
    over the content's phase clocks and the stage's HP."""
    e = lookup(table, level, companion, summon, buff, cdr, skill, identity)
    fn, fb = table.get("stage", {}).get((float(stage[0]), float(stage[1])), (1.0, 1.0))
    t_normal, t_boss = content_phases(stage)
    return estimate(Features(boss_dps, normal_dps, stage, t_normal, t_boss), Efficiency(e.normal * fn, e.boss * fb))
