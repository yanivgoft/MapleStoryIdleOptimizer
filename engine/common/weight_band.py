"""The LONG-TERM PRICING WEIGHT BAND (owner, 2026-12-24): the boss / normal-monster weights the three long-term tabs blend with.

The Breakthrough weights come from the goal progress of the character as it is (``goals.py``) and may be anywhere in 2 % .. 98 %.  That is right for 'what should I improve NOW' (the Stat values
table, the placement, the potion, the companion's summon moment ...), but CUBES, Equipment compare and Artifact potentials are LONG-TERM decisions: a character that is very strong on one side (say the
pack: Normal Monster Damage maxed) is fixed by balancing the stats, not by rolling cubes, and an extreme weight makes those tabs undervalue the strong side's stats (Basic Attack Target Increase at a
pack weight of 0.1 is worth a third of its value at 0.3 although taking it away is bad long term).  So those three tabs blend the two branches' growth with the DERIVED weight clamped into
``LONG_TERM_WEIGHT_BAND`` = (0.30, 0.70) on the NORMAL-monster weight (each side keeps at least 30 %): ``long_term_weight``.

* Only where BOTH phases count (``0 < w < 1`` strictly: Breakthrough, Hero Dungeon).  A single-branch content (World Boss, Chapter Boss, the dungeons, Chapter Hunt, PvP: w = 0 or 1) is returned as it is - a
  clamp there would credit a monster type that is not in the fight.  Inside the band the weight is returned UNCHANGED (the same float), so every number there is bit-identical to the engine without the band.
  The Hero Dungeon dropdown ("More Boss" .. "More Normal" = 30 .. 70 %) is inside the band by construction; the band bites on the Breakthrough goal weights.
* It changes ONLY how the two branches' growth is blended into the % the user sees and ranks by: the character, the plan (placement, potion, summon moment), every model build and every DECISION inside a
  block (``_Base.weighted_ratio``, ``never_worse_block``, ``cooldown_block``) keep the DERIVED weights, and so do the Stat values, the Artifacts' equip rows, Companions and the Cast Planner.
* The workbook-derived goldens stay independent: ``factors.legacy_clamp_enabled()`` (the frozen workbooks' mode) never clamps.

``report(derived_w)`` is the additive ``weights_used`` block of the three answers: ``{boss, normal, clamped, derived: {boss, normal}, band: [lo, hi]}``.
"""
from . import factors

LONG_TERM_WEIGHT_BAND = (0.30, 0.70)
ENABLED = True                 # False = the derived weights everywhere (measurements / tests that compare with the engine without the band)


def active():
    return ENABLED and not factors.legacy_clamp_enabled()


def long_term_weight(normal_weight):
    """The NORMAL-monster weight the long-term tabs blend with: ``normal_weight`` itself (the same float) inside the band and wherever one phase only counts, else the nearer edge of the band."""
    w = normal_weight
    if w is None or not (0.0 < w < 1.0) or not active():
        return w
    lo, hi = LONG_TERM_WEIGHT_BAND
    return lo if w < lo else hi if w > hi else w


def report(normal_weight, applied=True):
    """The ``weights_used`` block for a character whose derived normal-monster weight is ``normal_weight`` (``applied`` False = a pricing that did not use the band: weights = the derived ones)."""
    w = float(normal_weight or 0.0)
    wl = long_term_weight(w) if applied else w
    return dict(boss=1 - wl, normal=wl, clamped=wl != w, derived=dict(boss=1 - w, normal=w), band=[float(LONG_TERM_WEIGHT_BAND[0]), float(LONG_TERM_WEIGHT_BAND[1])])
