"""Value-window placement of attack casts and buffs, and the cast order of a duel (owner, 2026-12-17; generalises the phase-aware boss-arrival hold of 2026-12-16).
The result lives in the internal input ``timeline_hold`` (``choose_hold``).

The rotation (``timeline.rotate``) casts every skill as early as it can.  A real player delays a cast to where its impacts are worth the most: right after a stun lands on the boss (Status
Effect Damage), inside a Boss KO window, once the boss has arrived, at a higher Hexagon / Charm stack, inside a buff / Candle / Horn Flute window ...  The model scores every impact itself
(``event_damage.project``: ``impact_weight``), so the search uses that very scoring:

0. THE OBJECTIVE (``objective``): the time-weighted blend of the two branches' RELATIVE growth over the plain rotation, ``(1-w) boss/boss0 + w normal/normal0`` (the ``weighted_ratio`` of
   ``engine/sensitivity.py``, CLAUDE.md bug 9).  Total DPS is the DOLLAR blend (a cast among 15 normal monsters is worth far more dollars than the same cast on the boss) and is NOT what a
   plan is scored by: with the default 'Equal' emphasis a cast on the boss and the same cast in the pack count alike.  Every number below (the value curves, the estimates, the acceptance)
   is in units of this objective.
1. ``project`` exposes its own per-impact weight function and each row's samples (``model.probe``, only for ``_probe`` builds).  The value of one impact of a row = its row's share of its
   branch's DPS per unit of weight, times the branch's time weight, times ``impact_weight(at, row)``; scanned on a 100 ms grid it gives the VALUE CURVE of every placeable skill's rows, and the
   rising edges of that curve (refined to the millisecond) are the value-window boundaries to aim at.  Nothing is named here: stun windows (the boss's AND, since 2026-12-17, the normal
   monsters' / the duel opponent's), KO windows, the boss arrival, Hexagon / Charm / Candle / Horn / Rainbow / Ring / MP / buff windows all appear because they move the model's own weight.
2. Candidates = (skill, cast number, earliest start): the cast of a non-basic, non-buff attack skill waits for a boundary (its first impact lands on it).  Stage 1 ranks them cheaply (the
   skill's shifted impacts re-valued on the curve, its later casts pushed by the cooldown, impacts past the fight end dropped); the best ones - and the boss-arrival rule of 2026-12-16 for every skill
   cast before the boss, whose benefit often lies in the casts it frees - go to stage 2: the EXACT rotation under that floor (``rotate_with_potion``: cooldowns, animation locks, MP, potions) with
   every skill's moved hits re-valued.  A BUFF cast may wait too (``buff_candidates``): its window is moved so that it ends where a value window (a knockdown window, a boss stun) ends or starts
   where it starts, every impact is re-weighted under the shifted effect spans (the model's own ``impact_weight``) and the companion's buff snapshot at its summon is charged.  The best few are
   evaluated with the FULL model (``build``) and kept only when the objective rises.  Repeat to a fixed point (bounded passes and full-model evaluations); delays that won in an earlier pass
   but lost to a better one are tried again against the new plan first, and the delayed cooldown shifts that skill's later casts and everything queued behind it (``rotate``'s ``holds``).
2b. STUN ALIGNMENT (Chapter Breakthrough, a stunning skill of the player's own; 2026-12-17): a stunning skill's own hits only wait when it is held, its value is where its STUN lands (on the boss, chained after another
   stun: the extension E and the stun-window damage).  ``_Search.stun_candidates`` offers the holds that make the exact rotation's boss stun time (``boss_stunned``) larger; ``_choose`` tries them on the plain rotation,
   climbs from the winner AND from the plain rotation (the greedy climb ends in a different optimum from each start) and keeps the better; a ``timeline_seed`` (``seed_from``: the cast times of the plan of another setting,
   e.g. another Total MP) is a third start.  Stage 1 of the ranked candidates keeps negative rigid estimates down to ``STAGE1_FLOOR`` (a delay often pays through the casts it frees).
3. PvP (``NO_WAITING``): nobody waits in a duel, but the ORDER of the casts decides which skill takes a free moment (the engine casts the first READY skill in priority order).  ``_search_order``
   is a first-improvement local search (move-to-front, adjacent swaps, other swaps) over the priority order of the non-buff attack skills, buffs always first, the basic attack last; orders
   that give an already seen cast sequence are skipped without a model run, at most ``ORDER_BUILDS`` full-model evaluations.
4. The result is a tuple of ``(skill id, cast number, earliest start ms, reason)`` entries and at most one ``("order", (skill ids...))`` entry - the internal input ``timeline_hold``; Sensitivity
   blocks and cube pricing reuse it, so every row compares the same placement.  A bare skill id (the 2026-12-16 form) still means "the first cast waits for the boss".

5. THE PIPELINE (2026-12-22, ``engine/common/pipeline.py``; owner: "attacks first, buffs second, then polish"): the climbs above mix attack and buff delays in one ranking and quit when the few best-ranked candidates
   each lose on a cascade (the first ``EVAL_PER_PASS`` of a pass; ``walk`` continues down the list).  The pipeline plans the way a player would: (S1 / S2) every placeable skill's cast chain by a cooldown-spaced
   dynamic programme on the NET value of a cast (its hits minus the basic attacks the same time would have been) over the windows we do not control, with the self-buffs left out of the weights, skipping a cast
   when a stronger timing exists and sliding each cast to the MIDDLE of its plateau; (S3) each self-buff's chain by a dynamic programme over the damage already placed it would cover; (S1') the scheduler's
   proposals again on the true curves; (S4) bounded local moves (+-1 / +-2 basic attacks, ranked by a robust estimate, a cascade across a window edge repaired together with the move) judged by the full model.
   The production search (``DEFAULT_VARIANT`` = "v4", ``VARIANTS``) runs the climbs + the scheduler AND the pipeline from the plain rotation, sends the better plan (both when they are within ``DUAL_MARGIN``)
   through the Old Music Box and companion passes, searches the cast ORDER (a duel always; any other content when the order raises the objective by ``ORDER_MIN_GAIN``) and closes with the pipeline's local moves.
   Never below the climbs' plan by the objective.  Total DPS (the dollar blend of the two branches) is never a decision input anywhere in the search (owner, 2026-12-23): plans, variants, stages, potion and summon choices are all ranked by ``objective``.
6. THE ANCHORING SWEEP (2026-12-23, ``engine/common/anchors.py``; owner: nothing is named, every skill is judged by its own value curve): after the closing polish, for every placeable attack skill and every cast the
   strongest windows of that skill's OWN value curve (chosen by ABSOLUTE value, not by how steep their edge is) are scanned; the cast start that lands its first hit a small margin inside the window (cast start = anchor
   minus the skill's real hit delay; the middle of the feasible range when several hits must fit) is judged ON ITS OWN by the full model and kept when the objective rises; a failed move is retried with the skills it shifts
   moved one / two slots (cascade repair); best promised gain first, until no move helps or ``ANCHOR_BUILDS`` evaluations are spent.  It never ends below the plan it starts from.
7. AFTER THE SEARCH (``choose_hold``, 2026-12-23): ``_chip`` climbs the plan briefly under the other potion rotations that can differ (the potion a caller hands over is only the search's seed), and ``_summon_pass`` judges
   the companion's candidate summon moments - and, for a companion that changes the leader's rotation, one cast moved to the summon - by full builds with ``objective`` (the companion model's own score is closed form and
   cannot see the leader's support effects).  Both are bounded, memoised with the plan and never below the plan they start from.
8. PINNED MOVES, CHAINS, FIELD SKILLS (2026-12-23, ``_pinned`` = the LAST stage of ``choose_hold``; owner: 'each skill is placed individually: moving Meteor puts a basic attack in that slot'): a move of one skill that
   leaves every other cast to the greedy rotation frees a slot that the NEXT READY skill takes (the opening Poison Mist slid from 3.1 s to 2.3 s when only Meteor's floor moved; the boss-phase Mist Eruption fell
   by 57 %).  ``_Search.moved`` is the move with every other non-basic cast HELD at its start (``timeline.Pin``: waited for only by a basic attack that would run past it, never blocking a skill that is ready now).
   ``_pinned`` runs the anchoring sweep once more from the plan that is final after the chip search and the summon pass (``anchors.sweep(pinned=True)``, at the potion chosen again for that plan): every move of
   it is the pinned form, it also moves a cast past the cooldown limit of its neighbour (the later casts are pushed by the cooldown: Meteor #2 at 39.0 s in the last Blaze stun asks for #1 at 6.0 s in the
   first one) and a FIELD SCAN closes it (``anchors.field_scan``: the casts of the skills behind a row only a full build sees - ``FIELD_ROWS``, Mist Eruption <- Poison Mist, Flame Haze - in steps of 0.3 s, judged by
   full builds); a duration skill's coverage of its lifetime is already on the value curve (its DoT ticks belong to its cast).  Why last and not inside ``_choose``: a pin is potion dependent (a pin that holds nothing at
   one potion can hold a cast at the potion that is chosen again) and a plan that is better at the seed potion can end below another one after the chip search; as the last stage it only ADDS to the plan the search
   already returned - accepted only when the plan scores higher with the potion chosen again for it, so the result is never below the plan before it (``PINS`` = False reproduces it exactly).

The search only ever accepts improvements of the objective: the result is never below the plain rotation's.  Average mode (no timeline) holds nothing.
"""
import os
from bisect import bisect_right
from contextlib import contextmanager

from .memokey import builder_id, inputs_json
from . import warm
from .timeline import timeline_on, EFFECTS, INFINITY, ORDER, STRICT_REASON, STRICT_REASONS, PIN_REASON, PIN_TAG, hold_floors, rotate_with_potion, order_of, apply_order, movable
from ..data.timeline_rules import SOURCES
from .content import boss_stun_factor

GRID_MS = 100            # resolution of the value curve scan
MAX_PASSES = 10          # accepted delays (each pass accepts at most one)
EVAL_PER_PASS = 4        # full-model evaluations of the best-ranked candidates per pass
MAX_BUILDS = 24          # full-model evaluations in total (the cost bound of one search: 0.05-0.25 s each in the slowest class)
STUN_PATH_BUILDS = 16    # full-model evaluations of the climb that starts from a stun-alignment plan
SEED_BUILDS = 10         # full-model evaluations of the climb that starts from a ``timeline_seed`` (cast times of another setting's plan)
SCHED_BUILDS = 7         # full-model evaluations of the per-skill scheduler (engine/common/schedule.py), which follows the climbs
STUN_BUILDS = 4          # full-model evaluations of the stun-alignment holds (``stun_candidates``), on top of the plan the ranked search found
STAGE1_FLOOR = -2e-2     # a candidate's rigid own-rows estimate may be this negative and still go to stage 2 (the exact rotation), while the best STAGE1_KEEP are taken
STAGE1_KEEP = 10         # candidates (by their own rows' estimate) whose whole rotation is re-derived exactly
LEGACY_FLOOR = -5e-3     # the boss-arrival rule is tried even when its own-rows estimate is not positive, unless it is clearly harmful (below this share)
MIN_PROXY = 2e-4         # a candidate whose estimated gain is below this share of the objective is not worth a model run
MIN_GAIN = 1e-4          # a delay is kept only when the objective rises by at least this share (a neutral shuffle is noise, not a plan)
MAX_EDGES = 24           # strongest rising edges per skill
EDGE_STEP = 0.003        # relative rise of the value curve that counts as a boundary

STUN_MIN_MS = 1000       # a buff is only worth waiting for to cover a stun that lasts at least this long (a knockdown window always counts)
BUFF_MIN_DELAY_MS = 500  # a buff cast later than this after its natural start is a placement (a smaller shift is noise)
STUN_KEEP = 2            # stun-alignment candidates (by the boss stun time they win) offered to the full-model evaluation per pass, ahead of the estimate's ranking
BUFF_KEEP = 4            # buff candidates (by estimate) offered to the full-model evaluation per pass

MUSIC_BUILDS = 24  # additional evaluations only with a reachable Old Music Box proc
MUSIC_SUMMON_BUILDS = 12
SUPPORT_BUILDS = 15  # three alignments for five attacks, including the first Bishop pulse
SUMMON_RECHECKS = 8
CLOSING_SUMMON_BUILDS = 6
POLISH_BUILDS = 12       # full-model evaluations of the pipeline's local moves (engine/common/pipeline.py), and of the closing polish after the Old Music Box / companion passes
FINAL_POLISH_BUILDS = 6
RECENTER_BUILDS = 8      # ... of which this many are kept for the recentering moves (a cast on its plateau's edge moved to the middle)
CLEAR_RULE = True        # Breakthrough chapter >= 20 ends in ``rush_replay.choose_clear`` (the Codex replay rule); False = the weighted winner stays (measurement only)
PIN_BUILDS = 36          # full-model evaluations of the second, pinned anchoring sweep (``anchors.sweep(pinned=True)``)
PIN_ROUNDS = 1           # rounds of the closing stage (``_pinned``): a round = the pinned sweep (+ field scan); with more than one, ``PIN_POLISH_BUILDS`` polish builds sit between two rounds.  2 measured: owner +0.52 % more, classes +0.13 %, +35 % builds, but a sharper plan (KNOWN_GAPS "Pinned moves")
PIN_POLISH_BUILDS = 12   # ... full-model evaluations of the polish between two rounds (the pipeline's local moves, as after the Old Music Box / companion passes)
FIELD_BUILDS = 16        # full-model evaluations of the field scan (``anchors.field_scan``): the cast times of the skills behind a row that only a full build sees (Mist Eruption)
FROZEN = frozenset()     # skill ids the polish, the sweep and the field scan do not move (measurement of a fixed shape, e.g. the owner's Meteor casts; never set in production)
PINS = True              # the closing pinned sweep (``_pinned``): its single-skill moves hold every other non-basic cast at its start (``_Search.moved``, timeline.Pin): the freed slot takes a basic attack; False = no such stage
SUMMON_PASS = True       # the full-model summon pass after the plan (``_summon_pass``); False = off
SUMMON_BUILDS = 6        # full-model evaluations of the candidate summon moments of one plan
SUMMON_ALL = False      # measurement: also judge single-branch contents with a companion that keeps the leader's rotation (skipped: the closed-form choice is the objective there)
SUMMON_ALIGN = True      # a companion that changes the leader's rotation also gets the World Boss companion timing (``support_pass``) in the summon pass
CHIP = True              # the chip search after the main search (``_chip``): short climbs of the plan under the other potion rotations; False = off
CHIP_BUILDS = 10         # full-model evaluations of one chip climb
CHIP_ALTERNATIVES = 2    # other potion rotations a plan is tried under
ANCHOR_BUILDS = 36       # full-model evaluations of the anchoring sweep (engine/common/anchors.py): ~6 skills x ~3 windows x 2 casts
SECOND_BUILDS = 5        # ... of the pipeline's attacks-again round on the true curves (the scheduler's proposals)
PIPELINE_BUILDS = 2 + 4 + SECOND_BUILDS + POLISH_BUILDS + 8     # one pipeline run: the attack plan, the buffs (all at once, then one by one), the second round, the polish, the closing climb of v2 / v3
MAX_EVALUATIONS = PIN_ROUNDS * (PIN_BUILDS + FIELD_BUILDS + PIN_POLISH_BUILDS) + 2 + CLOSING_SUMMON_BUILDS + 2 * (SUMMON_RECHECKS + SUPPORT_BUILDS + MUSIC_BUILDS + MUSIC_SUMMON_BUILDS) + MAX_BUILDS + 2 * STUN_BUILDS + STUN_PATH_BUILDS + SEED_BUILDS + SCHED_BUILDS + 2 * PIPELINE_BUILDS + FINAL_POLISH_BUILDS + ANCHOR_BUILDS + 1     # the most full-model builds one ``_choose`` makes outside PvP (the plain rotation, the climbs, the stun tries, the seed, the scheduler, the pipeline from the plain rotation and from the stun plan, both candidates through the Old Music Box and companion passes, the closing polish)
NOT_PLACED = ("Chapter Hunt",)           # continuous content: no timeline
NO_WAITING = ("PvP",)                    # a duel: nobody waits (the opponent acts, the duel can end early) - only the ORDER of the casts is searched there
ORDER_BUILDS = 40                        # full-model evaluations of the cast-order search (swap / move-to-front local search)
ORDER_CONTENTS = ("PvP",)                # contents whose cast order is searched in every variant (a duel: only the order is searched)
ORDER_MIN_GAIN = 3e-3                    # ... in every other timed content (the production variant) an order is only kept when it raises the objective by this share: the Cast Planner then tells the player to press the skills in that order (2026-12-22, KNOWN_GAPS "Placement pipeline")
# The SEARCH VARIANTS measured on the matrix of 2026-12-22 (KNOWN_GAPS "Placement pipeline"); the production one is DEFAULT_VARIANT.  Switchable per process (env ``MSI_PLACEMENT_VARIANT``) or for a block of code
# (``with placement.variant("v0"):``) so that tests and measurements can compare them.
#   v0  the climbs of ``_climb`` (the first ``EVAL_PER_PASS`` ranked candidates per pass, the climb ends when none improves) + the per-skill scheduler: the search before the pipeline
#   v1  v0 whose climbs walk down the ranked candidates while builds remain (``walk``)
#   v2  the pipeline ATTACKS -> BUFFS -> POLISH (engine/common/pipeline.py) instead of the climbs, closing with a climb of ``CLOSING_CLIMB`` builds
#   v3  v2 whose closing climb walks
#   v4  PRODUCTION: v0 and the pipeline each find a plan from the plain rotation; the better one (when they are within ``DUAL_MARGIN`` of each other both) goes through the Old Music Box passes and the companion
#       timing; the pipeline's local moves close the search.  Never below v0 by the objective: the pipeline's plan is only taken when it beats v0's, and the closing polish only accepts improvements.
VARIANTS = {
    "v0": dict(climbs=True, walk=False, pipeline=False, final_polish=False, closing_climb=0, order=False, anchors=False),
    "v1": dict(climbs=True, walk=True, pipeline=False, final_polish=False, closing_climb=0, order=False, anchors=False),
    "v2": dict(climbs=False, walk=False, pipeline=True, final_polish=False, closing_climb=8, order=False, anchors=False),
    "v3": dict(climbs=False, walk=True, pipeline=True, final_polish=False, closing_climb=8, order=False, anchors=False),
    "v4": dict(climbs=True, walk=False, pipeline=True, final_polish=True, closing_climb=0, order=True, anchors=True),
    "v4n": dict(climbs=True, walk=False, pipeline=True, final_polish=True, closing_climb=0, order=False, anchors=True),       # v4 without the order search outside PvP (measurement of its effect)
    "v4x": dict(climbs=True, walk=False, pipeline=True, final_polish=True, closing_climb=0, order=True, anchors=False),       # v4 without the anchoring sweep (the production search of 2026-12-22 with Total DPS no longer a decision input)
}
DEFAULT_VARIANT = "v4"
DUAL_MARGIN = 0.05          # a pipeline plan that leads the climbs' plan by less than this share is not decided yet: both go through the Old Music Box / companion passes (those add a few percent to whichever plan they start from)
SCHEDULER = True            # the per-skill scheduler (engine/common/schedule.py) closes the climbs (False = the climbs only; the matrix measurements switch it)
VARIANT = CLIMBS = WALK = PIPELINE = FINAL_POLISH = CLOSING_CLIMB = ORDER_SEARCH = ANCHORS = None


def _apply(name):
    global VARIANT, CLIMBS, WALK, PIPELINE, FINAL_POLISH, CLOSING_CLIMB, ORDER_SEARCH, ANCHORS
    flags = VARIANTS[name]
    VARIANT, CLIMBS, WALK, PIPELINE, FINAL_POLISH, CLOSING_CLIMB, ORDER_SEARCH, ANCHORS = (name, flags["climbs"], flags["walk"], flags["pipeline"], flags["final_polish"], flags["closing_climb"],
                                                                                           flags["order"], flags["anchors"])


_apply(os.environ.get("MSI_PLACEMENT_VARIANT", DEFAULT_VARIANT))


@contextmanager
def variant(name):
    """Run a block of code under another search variant (``VARIANTS``); the memoised plans of ``choose_hold`` are keyed by the variant."""
    before = VARIANT
    _apply(name)
    try:
        yield
    finally:
        _apply(before)


WARM_REPAIR_BUILDS = 12   # the warm start (engine/common/warm.py, PROTOTYPE, off by default): full-model evaluations of the pipeline's local moves that repair the neighbour's plan ...
WARM_ANCHOR_BUILDS = 12   # ... and of the anchoring sweep after them
_CACHE = {}
_CACHE_SIZE = 256
STATS = {"builds": 0, "chips": 0, "summons": 0, "pinned": 0, "warm": 0, "warm_fallback": 0, "hint_pinned": 0, "warm_cheap": 0}                    # full-model builds of the searches (``run`` / ``trial``): the cost the matrix measurements report and the tests bound


def choose_hold(build, inputs):
    """Placement entries for these inputs.  ``build(inputs)`` -> an evaluated model (with ``total_dps`` and ``content.timeline``).  Memoised per (class, inputs)."""
    if not timeline_on(inputs.get("timeline_mode")) or inputs.get("content_type") in NOT_PLACED:
        return ()
    cheap = warm.cheap(inputs)             # a content whose whole search costs about what a warm start would save (``warm.CHEAP_CONTENTS``): it never starts warm
    if cheap and inputs.get("_plan_hint") is not None:
        near = warm.neighbour_of(inputs["_plan_hint"], inputs)
        if near is None or not near["exact"]:
            # a hint that is not this very character's is dropped, not merely unused: the answer, and the memo entry, are then the plain search's - bit for bit what a request without a hint gets
            # (an EXACT hint still pins its plan: two builds instead of the search, the tabs price the displayed plan)
            inputs = {k: v for k, v in inputs.items() if k != "_plan_hint"}
            STATS["warm_cheap"] += 1
    from .goals import attach
    inputs = attach(build, inputs)         # Breakthrough: the character's goal weights are part of the search (and of its memo key) whoever calls it
    if "timeline_potion" not in inputs and not inputs.get("_sens"):
        # the plan is searched under the first MP-potion moment the model itself would choose (``ModelBase.__init__`` chooses it BEFORE the placement): a caller that hands over bare inputs
        # (Cubes pricing) gets the same plan - and the same search key - as the model, and the search does not choose a potion again in every one of its builds
        from .potion import choose_potion
        inputs = dict(inputs, timeline_potion=choose_potion(build, inputs))
    key = (VARIANT, builder_id(build), inputs_json(inputs))          # (canonical: engine/common/memokey.py - the same character asked for by another tab / endpoint hits)
    if key not in _CACHE:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        final = None
        usable = VARIANT == DEFAULT_VARIANT and not inputs.get("_sens") and not inputs.get("_probe") and not inputs.get("_no_music")
        hint = inputs.get("_plan_hint")
        if usable and (hint is not None or (warm.ENABLED and not cheap)):
            # the neighbour's plan: from a plan state the REQUEST carries (a verified signed hint: the result is a pure function of the inputs and the hint), else from the in-process store (a measurement switch)
            neighbour = warm.neighbour_of(hint, inputs) if hint is not None else warm.lookup(build, inputs)
            if neighbour is not None:
                if neighbour["exact"] and hint is not None:
                    final = neighbour["plan"]                 # the hint is a state of exactly this character: its plan IS the plan the displayed compute played (Stat values / cubes / equipment price it)
                    STATS["hint_pinned"] += 1
                else:
                    final = _warm(build, inputs, neighbour)
                    STATS["warm" if final is not None else "warm_fallback"] += 1
        if final is None:
            final = _full_search(build, inputs)
        _CACHE[key] = final
        if usable and warm.ENABLED and hint is None and not cheap:
            _remember(build, inputs, final)
    return _CACHE[key]


def _full_search(build, inputs):
    """The whole search from the plain rotation: ``_choose``, the chip search, the summon pass, the closing pinned sweep and (Breakthrough) the clear rule."""
    initial = _choose(build, inputs)
    settled = _summon_pass(build, inputs, _chip(build, inputs, initial))
    final = _pinned(build, inputs, settled)
    if (CLEAR_RULE and (initial != final or settled != final) and inputs.get("content_type") == "Breakthrough"
            and VARIANT == DEFAULT_VARIANT and not inputs.get("_sens") and not inputs.get("_probe")):
        # Potion and summon refinement score weighted DPS. Restore the
        # earlier finalist if its lane replay strictly improves the result.
        from .rush_replay import choose_clear
        final = choose_clear(build, inputs, list(dict.fromkeys([final, settled, initial])))
    return final


def plan_state(build, inputs, plan):
    """The STATE of ``plan``, found for ``inputs`` (the dict ``choose_hold`` saw): what a signed plan hint carries and the in-process store keeps (``warm.make_state``) - the plan, the potion chosen for it, its objective gain
    over the plain rotation and its macro signature (two builds, the potion search is memoised).  None for a content without placement, an empty plan or a model without a probe."""
    if not plan or inputs.get("content_type") in NOT_PLACED + NO_WAITING or not timeline_on(inputs.get("timeline_mode")):
        return None
    from . import macro, potion
    chosen = potion.choose_after_hold(build, dict(inputs, timeline_hold=plan))
    STATS["builds"] += 2
    plain = build(dict(inputs, timeline_hold=(), _probe=True))
    base = build(dict(inputs, timeline_hold=plan, timeline_potion=chosen, _probe=True))
    if plain.content.timeline is None or not getattr(plain, "probe", None) or base.content.timeline is None or not getattr(base, "probe", None):
        return None
    gain = objective(base, branch_totals(plain))
    return warm.make_state(inputs, plan, chosen, gain, macro.signature(base)) if gain > 0 else None


def _remember(build, inputs, plan):
    """Keep the plan of a finished search in the in-process store (the measurement switch ``warm.ENABLED``)."""
    warm.remember(build, inputs, plan_state(build, inputs, plan))


def _warm(build, inputs, neighbour):
    """The WARM START (``engine/common/warm.py``; KNOWN_GAPS "Performance 2026-12-24"): the plan of the neighbour character (the same structure, the numbers a little apart) is used only when it keeps its MACRO structure
    here (``engine/common/macro.py``: every non-basic cast in the same window - KO / stun / buff / Hexagon / Charm / boss on the field / a coarse time-left bucket - and the same casts of every skill; slack inside a window
    is ignored; else None: the caller runs the full search), is judged by the full model at THIS character (one build at the potion chosen for it), kept only when its objective gain over the plain rotation still reaches
    ``warm.FIT`` of the gain it had (else None), repaired by the pipeline's local moves (``WARM_REPAIR_BUILDS``) and the anchoring sweep (``WARM_ANCHOR_BUILDS``) - both accept improvements only, and a move that changes
    the macro signature is refused (``macro.Gate``: the repair only adjusts timing inside the windows) - and, Breakthrough from chapter 20, put through the clear rule with the neighbour's plan as the other candidate.
    The old plan is never replaced by anything the objective scores lower."""
    if inputs.get("content_type") in NOT_PLACED + NO_WAITING or not timeline_on(inputs.get("timeline_mode")):
        return None
    from . import anchors, macro, pipeline, potion
    previous = neighbour["plan"]
    # the macro test first, at the potion the plan was found with: one build decides whether the rest is worth doing
    STATS["builds"] += 1
    first = build(dict(inputs, timeline_hold=previous, timeline_potion=neighbour["potion"], _probe=True))
    if first.content.timeline is None or not getattr(first, "probe", None):
        return None
    signature = macro.signature(first)
    warm.LAST.clear()
    if warm.MACRO_RULE and not macro.same(signature, neighbour["macro"]):
        warm.LAST.update(macro_ok=False, macro_diff=macro.diff(signature, neighbour["macro"])[:4])
        return None
    warm.LAST.update(macro_ok=True)
    chosen = potion.choose_after_hold(build, dict(inputs, timeline_hold=previous))
    memo = {}
    if chosen == neighbour["potion"]:
        memo[previous] = first

    def run(plan):
        if plan not in memo:
            STATS["builds"] += 1
            memo[plan] = build(dict(inputs, timeline_hold=plan, timeline_potion=chosen, _probe=True))
        return memo[plan]
    base = run(previous)
    if base is not first:
        signature = macro.signature(base)
        if warm.MACRO_RULE and not macro.same(signature, neighbour["macro"]):
            return None
    if base.content.timeline is None or not getattr(base, "probe", None):
        return None
    STATS["builds"] += 1
    plain = build(dict(inputs, timeline_hold=(), _probe=True))
    if plain.content.timeline is None or not getattr(plain, "probe", None):
        return None
    ref = branch_totals(plain)
    best = objective(base, ref)
    warm.LAST.update(fit_ratio=best / neighbour["gain"])
    if best < neighbour["gain"] * warm.FIT:
        return None
    gate = macro.Gate(run, signature) if (warm.MACRO_RULE and warm.GATE) else None
    judge = gate or run
    entries = previous
    if WARM_REPAIR_BUILDS:
        entries, base, best = pipeline.polish(judge, ref, entries, base, best, None, builds=WARM_REPAIR_BUILDS)
    if WARM_ANCHOR_BUILDS:
        entries, base, best = anchors.sweep(judge, ref, tuple(entries), base, best, None, builds=WARM_ANCHOR_BUILDS)
    final = tuple(entries)
    warm.LAST.update(rejected=gate.rejected if gate else 0, moved=final != previous)
    if (CLEAR_RULE and inputs.get("content_type") == "Breakthrough" and final != previous and not inputs.get("_sens") and not inputs.get("_probe")):
        from .rush_replay import choose_clear
        final = choose_clear(build, inputs, list(dict.fromkeys([final, previous])))
    return final


def _chip(build, inputs, entries):
    """The CHIP SEARCH after the main search (owner decision 2026-12-23, replacing the full second search of ``SEEDS`` = 2): the potion the caller hands over is only the SEED of the search - chosen on the
    plain rotation, where the candidates differ by ~1 %, while a placed plan moves the objective by 5 - 10 % - and the search is path dependent (the owner's Breakthrough 39-16 at 62 % attack speed ended 3.1 %
    below the search of 2026-12-22 from the seed the objective picks).  So for the plan the main search returned, the other potion rotations that can differ (``potion.alternatives``: the lowest threshold and
    the neighbours of the chosen one, distinct rotations only, at most ``CHIP_ALTERNATIVES``) each get a short climb of THAT plan under their potion (``CHIP_BUILDS`` full-model evaluations, never from scratch);
    every plan is scored with the potion that is chosen again for it (what ``ModelBase`` plays: ``potion.choose_after_hold``) by ``objective`` against ONE reference (the plain rotation at the caller's seed), and a
    plan replaces the main one only when it scores higher (a tie keeps the main plan).  Skipped without a timeline / Total MP, in a duel, in Chapter Hunt, for a plan without any hold, and in the Sensitivity
    blocks that carry their own plan.  ``CHIP`` = False switches it off."""
    if not CHIP or not entries or inputs.get("_sens") or "timeline_hold" in inputs or inputs.get("content_type") in NOT_PLACED + NO_WAITING or not timeline_on(inputs.get("timeline_mode")):
        return entries
    from . import potion
    held = dict(inputs, timeline_hold=entries)
    chosen = potion.choose_after_hold(build, held)
    alternatives = potion.alternatives(build, held, chosen, CHIP_ALTERNATIVES) if chosen is not None else []
    if not alternatives:
        return entries
    STATS["builds"] += 1
    plain = build(dict(inputs, timeline_hold=(), _probe=True))
    if plain.content.timeline is None or not getattr(plain, "probe", None):
        return entries
    ref = branch_totals(plain)

    def score(plan):
        STATS["builds"] += 1
        d = dict(inputs, timeline_hold=plan)
        return objective(build(dict(d, timeline_potion=potion.choose_after_hold(build, d))), ref)
    best, winner = score(entries), entries
    for alternative in alternatives:
        plan = _chip_climb(build, dict(inputs, timeline_potion=alternative), ref, entries)
        if plan != entries and plan != winner:
            got = score(plan)
            if got > best * (1 + MIN_GAIN):
                best, winner = got, plan
    STATS["chips"] += winner != entries
    return winner


def _pinned(build, inputs, entries):
    """The CLOSING PINNED SWEEP (owner, 2026-12-23: 'each skill is placed individually: moving Meteor puts a basic attack in that slot'): the anchoring sweep once more from the plan that is final after the chip search
    and the summon pass, every move of it in its pinned form (``_Search.moved``: every other non-basic cast held where it is, ``timeline.Pin``), the moves along the cooldown chain of a skill (Meteor #2 in the last
    Blaze boss stun asks for #1 in the first pack stun) and the field scan (the cast times of the skills behind a row only a full build sees: Mist Eruption <- Poison Mist, Flame Haze).  It runs at the potion chosen
    again for the incoming plan against ONE reference (the plain rotation at the caller's seed, like ``_chip``), at most ``PIN_BUILDS`` + ``FIELD_BUILDS`` builds, and its result replaces the plan only when it scores higher
    with the potion chosen again for IT (a pin is potion dependent): never below the plan it starts from, the stages before it are unchanged (``PINS`` = False).  Skipped like the sweep it repeats (no timeline,
    duel, Chapter Hunt, Average mode, Sensitivity blocks that carry their own plan, a variant without the anchoring sweep)."""
    if (not PINS or not ANCHORS or not FINAL_POLISH or inputs.get("_sens") or "timeline_hold" in inputs
            or inputs.get("content_type") in NOT_PLACED + NO_WAITING or not timeline_on(inputs.get("timeline_mode"))):
        return entries
    from . import anchors, potion
    entries = tuple(entries)
    chosen = potion.choose_after_hold(build, dict(inputs, timeline_hold=entries))
    memo = {}

    def run(plan):
        if plan not in memo:
            STATS["builds"] += 1
            memo[plan] = build(dict(inputs, timeline_hold=plan, timeline_potion=chosen, _probe=True))
        return memo[plan]
    plain = build(dict(inputs, timeline_hold=(), _probe=True))
    STATS["builds"] += 1
    base = run(entries)
    if plain.content.timeline is None or not getattr(plain, "probe", None) or base.content.timeline is None or not getattr(base, "probe", None):
        return entries
    ref = branch_totals(plain)
    from . import pipeline
    state = (entries, base, objective(base, ref))
    for number in range(max(1, PIN_ROUNDS)):
        before = state
        state = anchors.sweep(run, ref, *state, None, pinned=True)
        if number + 1 < PIN_ROUNDS and PIN_POLISH_BUILDS:
            state = pipeline.polish(run, ref, *state, None, builds=PIN_POLISH_BUILDS)         # (a polish move opens moves for the next sweep: traced at Breakthrough 38-13, +0.5 % then +0.8 %)
        if state[2] <= before[2] * (1 + MIN_GAIN):
            state = before
            break
    plan = state[0]
    if plan == entries:
        return entries

    def score(candidate):
        STATS["builds"] += 1
        d = dict(inputs, timeline_hold=candidate)
        return objective(build(dict(d, timeline_potion=potion.choose_after_hold(build, d))), ref)
    if score(plan) > score(entries) * (1 + MIN_GAIN):
        STATS["pinned"] += 1
        return plan
    return entries


def _summon_pass(build, inputs, entries):
    """The FULL-MODEL SUMMON PASS (owner decision 2026-12-23): the companion model scores its three candidate summon moments in closed form (its own damage, its effect through the stuns, the Hexagon / Charm
    snapshots and the boss-phase extension) and cannot see what runs through the LEADER's rotation - Bishop's buff, the haste of Night Walker and the haste companions (``support_plan``) - nor the time
    split of a blended fight.  So once the plan is final (after the chip search), each distinct candidate moment - the earliest summon, the one that lasts to the fight's end, the 20 / 40 / 60 s aligned ones, never
    the incumbent's - is judged by a full build with ``objective`` against one reference (the plain rotation at the caller's seed), through the hold tag ``MUSIC_SUMMON`` (honoured with or without the Old Music Box;
    all at the potion chosen for the incumbent), the best replaces the incumbent only when it scores higher (a tie keeps it): at most ``SUMMON_BUILDS`` candidate builds.  A companion that changes the leader's
    rotation (``support.changes_rotation``) then gets the World Boss companion timing (``support_pass``: a cast moved to the summon, at most ``SUPPORT_BUILDS`` builds) on the incumbent and on the best other
    candidate, and the best of the four wins: the summon only pays through those casts (measured: Breakthrough with Bishop 6 s -> 20 s +0.4 % alone, +6.9 % aligned, the incumbent aligned at 6 s +9.5 %).
    Never below the plan it starts from.  Skipped without a timeline, in a duel, in World Boss (``support_pass`` / the box passes own its summon), when a summon is pinned (``timeline_summon``, or a tag the Old Music
    Box passes already chose), without a companion, for a single-branch content with a companion that does not change the leader's rotation (the closed-form choice is the objective there) and when no other moment is
    feasible.  ``SUMMON_PASS`` = False switches it off, ``SUMMON_ALIGN`` = False leaves out the alignment."""
    if (not SUMMON_PASS or inputs.get("_sens") or "timeline_hold" in inputs or not timeline_on(inputs.get("timeline_mode"))
            or inputs.get("content_type") in NOT_PLACED + NO_WAITING + ("World Boss",) or inputs.get("timeline_summon")):
        return entries
    from . import potion
    from .companion import EARLIEST_SUMMON, normalise_companion
    from .support import changes_rotation
    from .timeline import MUSIC_SUMMON
    choice, level = normalise_companion(inputs.get("companion_choice"), inputs.get("companion_level"))
    if choice == "None" or level < 1 or any(e[0] == MUSIC_SUMMON for e in entries):
        return entries
    support = changes_rotation(choice, level)
    base = build(dict(inputs, timeline_hold=tuple(entries), _probe=True))                 # (the caller's seed potion: only to see what the content and the companion are)
    STATS["builds"] += 1
    clock, result = base.content.timeline, base.companion_result
    if (clock is None or not getattr(base, "probe", None) or clock.summon or not result or base.monster_type == "pvp"
            or not (SUMMON_ALL or 0 < branch_weight(base) < 1 or support)):
        return entries
    chosen = potion.choose_after_hold(build, dict(inputs, timeline_hold=entries))

    def run(plan):
        STATS["builds"] += 1
        return build(dict(inputs, timeline_hold=plan, timeline_potion=chosen, _probe=True))
    memo = {}

    def model(plan):
        if plan not in memo:
            memo[plan] = run(plan)
        return memo[plan]
    base = model(tuple(entries))
    result = base.companion_result
    if not result or base.content.timeline.summon:
        return entries
    current, earliest, end = round(result["s"] * 1000), round(EARLIEST_SUMMON * 1000), base.event_info["end_ms"]
    duration = round(30000 * (1 + getattr(base, "summon_time_inc", 0) / 100))
    moments = [earliest, max(earliest, end - duration), 20000, 40000, 60000]
    moments = [at for at in dict.fromkeys(moments) if earliest <= at < end - 1000 and at != current][:SUMMON_BUILDS]
    if not moments:
        return entries
    STATS["builds"] += 1
    plain = build(dict(inputs, timeline_hold=(), _probe=True))
    if plain.content.timeline is None or not getattr(plain, "probe", None):
        return entries
    ref = branch_totals(plain)
    scored = [(objective(base, ref), tuple(entries))]
    for at in moments:
        candidate = tuple(entries) + ((MUSIC_SUMMON, 0, at),)
        scored.append((objective(model(candidate), ref), candidate))
    best_plain = max(scored[1:], key=lambda x: (x[0], -scored.index(x)))
    if support and SUMMON_ALIGN:
        for plan in dict.fromkeys([tuple(entries), best_plain[1]]):
            aligned = tuple(support_pass(model, ref, plan, None))
            if aligned != plan:
                scored.append((objective(model(aligned), ref), aligned))
    # the finalists - the incumbent and the two best others by the score at the incumbent's potion - are compared once more with the potion that is chosen AGAIN for each (what ``ModelBase`` plays: the
    # re-choice ranks by its own reference, so a plan that wins at the fixed potion can lose there): the best final score wins, a tie keeps the incumbent
    best, winner = scored[0]
    finalists = sorted((x for x in scored[1:] if x[0] > best * (1 + MIN_GAIN)), key=lambda x: -x[0])[:2]
    for _, plan in finalists:
        STATS["builds"] += 1
        d = dict(inputs, timeline_hold=plan)
        final = objective(build(dict(d, timeline_potion=potion.choose_after_hold(build, d))), ref)
        if final > best * (1 + MIN_GAIN):
            best, winner = final, plan
    STATS["summons"] += winner != tuple(entries)
    return winner


def _chip_climb(build, inputs, ref, entries):
    """``entries`` climbed at ``inputs`` (their own potion): the first ``CHIP_BUILDS`` full-model evaluations of the search's passes from that plan, then ``_prune``; never below ``entries`` there."""
    memo = {}

    def run(candidate):
        if candidate not in memo:
            STATS["builds"] += 1
            memo[candidate] = build(dict(inputs, timeline_hold=candidate, _probe=True))
        return memo[candidate]
    start = run(entries)
    if start.content.timeline is None or not getattr(start, "probe", None):
        return entries
    state = _climb(run, ref, (entries, start, objective(start, ref), set(), {}), MAX_PASSES, CHIP_BUILDS)
    return tuple(_prune(state[1], state[0]))


_CLIMBS = {}


def climb_from(build, inputs, entries):
    """A WARM START of the search (2026-12-22, the Attack Speed curve of ``engine/smoothing.py``): the plan ``entries`` - cast floors of a plan found for ANOTHER setting of the same character, e.g. another
    attack speed - is evaluated as a plan of its own at THESE ``inputs`` and climbed from (``SEED_BUILDS`` full-model evaluations, then the per-skill scheduler, then ``_prune``); the result is never
    below ``entries`` itself by the objective, whatever the plain search of ``choose_hold`` would have found here.  ``()`` when the content has no placement.  Memoised per (class, inputs, entries) like the
    plain search (``inputs`` carry the potion moment: ``timeline_potion``)."""
    if not timeline_on(inputs.get("timeline_mode")) or inputs.get("content_type") in NOT_PLACED:
        return ()
    entries = tuple(tuple(e) if e and e[0] != ORDER else (ORDER, tuple(e[1])) for e in entries)
    key = (builder_id(build), inputs_json(inputs), entries)
    if key in _CLIMBS:
        return _CLIMBS[key]
    memo = {}

    def run(candidate):
        if candidate not in memo:
            memo[candidate] = build(dict(inputs, timeline_hold=candidate, _probe=True))
        return memo[candidate]
    plain = run(())
    out = entries
    if plain.content.timeline is not None and getattr(plain, "probe", None):
        ref = branch_totals(plain)
        seeded = run(entries)
        state = _climb(run, ref, (entries, seeded, objective(seeded, ref), set(), {}), MAX_PASSES, SEED_BUILDS)
        if SCHEDULER and inputs.get("content_type") not in NO_WAITING:
            from . import schedule
            state = schedule.improve(run, ref, state)
        out = tuple(_prune(state[1], state[0]))
    if len(_CLIMBS) >= _CACHE_SIZE:
        _CLIMBS.pop(next(iter(_CLIMBS)))
    _CLIMBS[key] = out
    return out


def placeable(timeline):
    """Actions the search may delay: attacking non-basic skills without a self-buff effect (buffs are always cast first, at the start)."""
    return [a for a in timeline.actions if a["attack"] and not a["basic"] and a["id"] not in EFFECTS]


def branch_totals(model):
    """(boss branch, normal branch) DPS of an evaluated model, companion included (the ``boss_dps`` / ``normal_dps`` of ``result()``)."""
    cr = model.companion_result
    return (model.pb_total + (cr["comp_boss_dps"] if cr else 0.0), model.pn_total + (cr["comp_norm_dps"] if cr else 0.0))


def branch_weight(model):
    """The normal-monster time weight the model blends its two branches with (0 in a duel: single target)."""
    return 0.0 if model.monster_type == "pvp" else model.normal_weight


def branch_change(model, other):
    """``(boss, normal)`` relative change of ``model`` over ``other`` (the two branches' own DPS, companion included): the second figure of a search trace row - never the dollar blend of Total DPS."""
    (b1, n1), (b0, n0) = branch_totals(model), branch_totals(other)
    return (b1 / b0 - 1 if b0 else 0.0, n1 / n0 - 1 if n0 else 0.0)


def objective(model, ref):
    """THE score of a placement (owner, 2026-12-17: 'casting Meteor against boss or normal monsters should have the SAME weight when the Equal approach is used'): the time-weighted blend of
    the two branches' RELATIVE growth over the plain rotation, ``(1-w) boss/boss0 + w normal/normal0`` (``engine/sensitivity.py``'s ``weighted_ratio``, CLAUDE.md bug 9).  Total DPS is the
    DOLLAR blend: a cast among 15 normal monsters is worth far more dollars than the same cast on the boss, which says nothing about which of the two the player's time is spent on."""
    w = branch_weight(model)
    boss, normal = branch_totals(model)
    ratio = lambda new, base: new / base if base else 1.0
    return (1 - w) * ratio(boss, ref[0]) + w * ratio(normal, ref[1])


class _Curves:
    """Value curves of one probed model: ``(row, at) -> gain of the objective (``objective``) one impact of that row at that moment is worth``: the impact's relative gain inside
    its OWN phase (its row's share of that phase's DPS per unit of impact weight, over the phase's baseline total) times the phase's time share."""

    def __init__(self, model, ref):
        probe = self.probe = model.probe
        self.split, self.end = probe["split"], probe["end"]
        nw = branch_weight(model)
        self.unit = {}                      # row key -> (boss unit, normal unit): the row's DPS per unit of impact weight, over its branch's total, times the branch's time weight
        for key, (_, samples, (boss, normal)) in probe["rows"].items():
            sb = sum(w for at, w in samples if at >= self.split)
            sn = sum(w for at, w in samples if not self.split or at < self.split)
            self.unit[key] = ((1 - nw) * boss / (sb * ref[0]) if sb and ref[0] else 0.0, nw * normal / (sn * ref[1]) if sn and ref[1] else 0.0)
        self.grid = {}
        # Scope to one set of effects. Neutral and buffed searches have
        # separate curves. Never reuse this grid during live buff shifts.
        self.weights = {}

    def value(self, at, key):
        ub, un = self.unit[key]
        w = self.probe["weight"](at, key)
        return w * ((ub if at >= self.split else 0.0) + (un if (not self.split or at < self.split) else 0.0))

    def curve(self, key):
        if key not in self.grid:
            group = self.probe.get("weight_groups", {}).get(key, key)
            if group not in self.weights:
                weight = self.probe["weight"]
                self.weights[group] = [weight(i * GRID_MS, key) for i in range(self.end // GRID_MS + 2)]
            ub, un = self.unit[key]
            split = self.split
            self.grid[key] = [w * ((ub if i * GRID_MS >= split else 0.0)
                                   + (un if not split or i * GRID_MS < split else 0.0))
                              for i, w in enumerate(self.weights[group])]
        return self.grid[key]

    def at(self, key, ms):
        c = self.grid.get(key)
        if c is None:
            c = self.curve(key)
        i = (ms + GRID_MS // 2) // GRID_MS
        n = len(c) - 1
        return c[0 if i < 0 else n if i > n else i]               # (= c[min(n, max(0, i))])

    def edges(self, keys, lo, hi):
        """Rising edges (ms, relative step) of the curves of ``keys`` in [lo, hi], strongest first, each refined to the millisecond."""
        found = {}
        for key in keys:
            c = self.curve(key)
            for i in range(max(1, lo // GRID_MS), min(len(c), hi // GRID_MS + 2)):
                before, after = c[i - 1], c[i]
                if after > before * (1 + EDGE_STEP) + 1e-300:
                    step = (after - before) / max(after, 1e-300)
                    a, b = (i - 1) * GRID_MS, i * GRID_MS               # the first millisecond where the value is above the middle of the step
                    half = (before + after) / 2
                    while b - a > 1:
                        mid = (a + b) // 2
                        if self.value(mid, key) > half:
                            b = mid
                        else:
                            a = mid
                    if found.get(b, 0) < step:
                        found[b] = step
        return sorted(found.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_EDGES]


def _reason(probe, at):
    """What the boundary at ``at`` (ms) is, from the model's own windows: the boss arrival, a stun, a knockdown, a buff / Infinity stack coming up, a Hexagon / Charm / Candle timer."""
    names = []
    if probe["split"] and abs(at - probe["split"]) <= 1:
        names.append("boss arrival")
    for actor, start, length, chance in list(probe["stuns"]) + list(probe.get("pack_stuns", ())):
        if abs(at - start) <= 2:
            names.append(f"{actor.lower()} stun")
    for lo, hi in probe["windows"]:
        if abs(at - 1000 * lo) <= 2:
            names.append("knockdown window")
    for (stat, skill), spans in probe["effects"].items():
        for start, stop, _ in spans:
            if abs(at - start) <= 2:
                names.append(f"{probe['names'].get(skill, skill)} up")
            elif skill in INFINITY and start < at < stop and abs((at - start) % 1000) <= 2:
                names.append("Infinity stack")
    horn = probe.get("horn")
    if horn and abs(at - horn[0]) <= 2:
        names.append("Horn Flute window")
    timers = probe["timers"]
    if "hexagon" in timers and at and at % 20000 <= 2:
        names.append("Hexagon stack")
    if "charm" in timers and at >= 10000 and at % 10000 <= 2:
        names.append("Charm window")
    if "candle" in probe["equipped"] and abs(at - 20000) <= 2:
        names.append("Candle window")
    if "ring_of_cycles" in probe["equipped"] and abs(at - 5000) <= 2:
        names.append("Ring of Cycles")
    return " + ".join(dict.fromkeys(names)) or "higher-value window"


class _Search:
    """One probed model: its value curves, the samples of every attack row grouped by the cast that made them, and the two-stage estimate of a candidate placement."""

    def __init__(self, model, ref):
        self.model = model
        self.ref = ref
        self._weight0 = {}                  # (row, at) -> the weight under the model's own effect windows (buff estimates compare against it)
        self.t = model.content.timeline
        self.curves = _Curves(model, ref)
        self.end = self.curves.end
        rows_of = {}
        for key, (skill, samples, _) in self.curves.probe["rows"].items():
            rows_of.setdefault(skill, []).append((key, samples))
        casts_of = {}
        for c in self.t.casts:
            if c.start < self.end:
                casts_of.setdefault(c.skill, []).append(c)
        self.rows_of, self.casts_of = rows_of, casts_of
        self._old, self._removal = {}, {}     # per skill: its present cast starts / the objective its present hits are worth (``gain``)
        self.memo = {}                        # derived tables of this probed model that other modules remember here (anchors.candidates)
        self.owned = {}                     # skill -> per cast: the (row, impact time) pairs it made (a hit belongs to the last cast that began before it: DoT ticks follow their cast)
        for skill, rows in rows_of.items():
            starts = [c.start for c in casts_of.get(skill, ())]
            if not starts:
                continue
            owned = [[] for _ in starts]
            for key, samples in rows:
                for at, _ in samples:
                    j = max(0, bisect_right(starts, at) - 1)
                    owned[j].append((key, at - starts[j]))
            self.owned[skill] = owned

    def gain(self, new_starts):
        """Estimated change of the objective (a share of the plain rotation's) when the casts of ``new_starts`` = {skill: start of its 1st, 2nd, ... cast} move: the hits of a cast keep their offsets from it (the 1st cast's
        offsets for an extra cast), a cast that no longer happens before the fight's end loses its hits, the extra casts of a skill that now fits one more add theirs.

        A move of ONE skill (every candidate of the sweeps' chain curves, 65 k calls in a Chapter Boss compute) starts from the same removal of that skill's present hits whatever its new starts are: that sum
        (``total`` after the removal loop, accumulated from 0.0 in the same order) is remembered per skill, so the float arithmetic is the one of the general loop below."""
        c, total = self.curves, 0.0
        if len(new_starts) == 1:
            (skill, starts), = new_starts.items()
            old = self._old.get(skill)
            if old is None:
                old = self._old[skill] = [x.start for x in self.casts_of.get(skill, ())]
            if starts[:len(old)] == old and len(starts) == len(old):
                return total
            owned = self.owned.get(skill, ())
            total = self._removal.get(skill)
            if total is None:
                total = 0.0
                for j, offsets in enumerate(owned):
                    total -= sum(c.at(key, old[j] + off) for key, off in offsets)
                self._removal[skill] = total
            end = self.end
            for j, start in enumerate(starts):
                if owned:
                    for key, off in owned[j] if j < len(owned) else owned[-1]:
                        if start + off < end:
                            total += c.at(key, start + off)
            return total
        for skill, starts in new_starts.items():
            old = [x.start for x in self.casts_of.get(skill, ())]
            if starts[:len(old)] == old and len(starts) == len(old):
                continue
            owned = self.owned.get(skill, ())
            for j, offsets in enumerate(owned):
                total -= sum(c.at(key, old[j] + off) for key, off in offsets)
            for j, start in enumerate(starts):
                if owned:
                    for key, off in owned[j] if j < len(owned) else owned[-1]:
                        if start + off < self.end:
                            total += c.at(key, start + off)
        return total

    def lead(self, skill, number, cast):
        """Milliseconds from the start of cast ``number`` to its first scored impact (animation + the skill's own landing delay)."""
        offsets = [off for _, off in self.owned[skill][number]]
        return min(offsets) if offsets else ((cast.events[0] - cast.start) if cast.events else 0)

    def casts_under(self, entries):
        """The exact cast list under ``entries`` (cheap: nothing is scored)."""
        t = self.t
        actions = apply_order(t.actions, order_of(entries))
        return rotate_with_potion(t.job, actions, t.duration, t.speed, t.capacity, t._regen, t.bdi, t.icy, t.amp, t.eater, hold_floors(actions, entries), bishop=t.bishop, haste=t.haste, agile=t.agile, threshold=t.potion_arg)[0]

    def moved(self, entries, entry, who="", keep=()):
        """``entries`` with the single-skill move ``entry`` = ``(skill, cast number, floor, reason)`` - and every OTHER non-basic cast of this plan held at the start it has now (``timeline.PIN_REASON``).  The
        owner's model (2026-12-23): 'each skill is placed individually; moving Meteor just puts a basic attack in that slot'.  Without the pins a move frees a slot that the next READY skill takes
        (the opening Poison Mist slid from 3.1 s to 2.3 s when only Meteor's floor was moved, and Mist Eruption fell by 57 %); the move changes that one skill, the rest of the rotation stays where
        it is and only what a pin cannot hold (a cooldown chain, an MP / potion moment, an animation lock) moves.  A pin is waited for only by a basic attack that would run past it and never blocks a
        skill that is ready now (``timeline.Pin``).  Casts at 0 and the cast being moved get no pin (nor do the ``keep`` casts, ``(skill, cast number)`` pairs: the moves already in ``entries``); an entry of the plan for a pinned cast is replaced by its pin."""
        if not pins_on(who):
            return merge(entries, entry)
        t, end = self.t, self.end
        group_of = {a["id"]: a.get("group", a["id"]) for a in t.actions}
        seen, per_skill, pins = {}, {}, {}
        skill, number = entry[0], entry[1]
        for c in sorted(t.casts, key=lambda c: c.start):
            if c.basic or c.skill not in group_of or c.start >= end:
                continue
            g = group_of[c.skill]
            n = seen.get(g, 0)
            seen[g] = n + 1
            j = per_skill.get(c.skill, 0)
            per_skill[c.skill] = j + 1
            if (c.skill, j) == (skill, number) or (c.skill, j) in keep or c.start <= 0:
                continue
            pins[(c.skill, n)] = (c.skill, n, int(c.start), PIN_REASON, PIN_TAG)
        old = {(e[0], e[1]): e for e in entries if len(e) > 3 and isinstance(e[0], int)}
        pins = {k: (v[0], v[1], v[2], old[k][3], PIN_TAG) if k in old and old[k][3] != PIN_REASON else v for k, v in pins.items()}      # (a held cast keeps the reason it was held for)
        kept = tuple(e for e in entries if not (len(e) > 1 and (e[0], e[1]) in pins) and (e[0], e[1]) != (skill, number))
        return kept + tuple(pins.values()) + (entry,)

    def rotation(self, entries, casts=None):
        """The exact rotation under ``entries`` (cheap: nothing is scored) as {skill: starts of its casts before the fight's end}."""
        casts = self.casts_under(entries) if casts is None else casts
        out = {skill: [] for skill in self.owned}
        for c in casts:
            if c.start < self.end and c.skill in out:
                out[c.skill].append(c.start)
        return out

    def candidates(self, entries, skip=()):
        """Ranked ``(estimated gain, entry)`` list.  Stage 1 values every (skill, cast, boundary) by the rigid shift of that skill's own casts (the cooldown pushes its later casts); the best
        few, and the boss-arrival placement of every skill cast before the boss (the 2026-12-16 rule, whose benefit often lies in the casts it frees), go to stage 2: the exact rotation
        under the entry, every skill's moved hits re-valued on the curves."""
        t, curves = self.t, self.curves
        found = []
        for a in placeable(t):
            casts = self.casts_of.get(a["id"], ())
            if a["id"] not in self.owned or not casts:
                continue
            keys = [k for k, _ in self.rows_of[a["id"]]]
            starts = [c.start for c in casts]
            for k, cast in enumerate(casts):
                lead = self.lead(a["id"], k, cast)
                lo = cast.start + lead + 1
                for edge, _ in curves.edges(keys, lo, self.end):
                    floor = edge - lead
                    if floor <= cast.start:
                        continue
                    new, prev = list(starts), None
                    for j in range(k, len(starts)):             # the cooldown pushes the later casts
                        new[j] = max(starts[j], floor if j == k else prev + a["cd"])
                        prev = new[j]
                        if j > k and new[j] == starts[j]:
                            break
                    estimate = self.gain({a["id"]: new})
                    if estimate >= STAGE1_FLOOR:                          # (a delay often pays only through the casts it frees, which stage 2 sees: negative own-rows estimates fill the pool too)
                        found.append((estimate, (a["id"], k, floor, _reason(curves.probe, edge))))
        found.sort(key=lambda x: (-round(x[0], 4), x[1][0], x[1][1], -x[1][2]))      # equal estimates (a plateau of the curve): the later start first
        pool = [entry for _, entry in found[:STAGE1_KEEP]]
        split = curves.split
        legacy = []
        if split:
            for a in placeable(t):
                casts = self.casts_of.get(a["id"], ())
                if casts and casts[0].start < split and a["id"] in self.owned:
                    lead = self.lead(a["id"], 0, casts[0])
                    for floor in (split - lead, split):                  # (the impacts on the boss / the whole cast on the boss: the 2026-12-16 rule)
                        entry = (a["id"], 0, floor, "boss arrival")
                        if floor > casts[0].start:
                            legacy.append(entry)
        out, best_legacy, seen = [], {}, set()
        for entry in dict.fromkeys(pool + legacy):
            rotation = self.rotation(merge(entries, entry))
            signature = tuple((k, tuple(v)) for k, v in rotation.items())
            if signature in seen:                                        # the same rotation as a candidate already valued (another floor that lands on the same casts)
                continue
            seen.add(signature)
            estimate = self.gain(rotation)
            if entry in legacy:                                          # the boss-arrival rule is kept as a candidate whatever the estimate says (its benefit often lies in what it frees)
                if entry[0] not in best_legacy or estimate > best_legacy[entry[0]][0]:
                    best_legacy[entry[0]] = (estimate, entry)
            if estimate >= MIN_PROXY:
                out.append((estimate, entry))
        for estimate, entry in best_legacy.values():
            if LEGACY_FLOOR <= estimate < MIN_PROXY and (entry, tuple(entries)) not in skip:          # (forced tries are not repeated in a later pass)
                out.append((MIN_PROXY, entry))
        out.extend(e for e in self.buff_candidates() if (e[1], tuple(entries)) not in skip)
        out.sort(key=lambda x: (-round(x[0], 4), x[1][0], x[1][1], -x[1][2]))
        return out

    # ---- the player's own stunning skills: where a cast's STUN lands is worth more than where its own hits land ---------------------------------------------------------------------
    def stun_skills(self):
        """``{skill id: (stun length on the boss in ms, chance)}`` of the player's own stunning skills (``timeline.stuns`` -> ``SOURCES``), read from the stun windows the model scored for their casts.
        Empty where skills cannot stun the boss (Hero Dungeon, ``boss_stun_factor``)."""
        if hasattr(self, "_stun_skills"):
            return self._stun_skills
        t, probe, model = self.t, self.curves.probe, self.model
        keys = set((getattr(t, "stuns", None) or {}).values())
        ids = [a["id"] for a in t.actions if keys & set(SOURCES.get(a["id"], "").split())]
        fb = boss_stun_factor(model.content_type, model.content.resist_ignore)
        out = {}
        if fb > 0:
            for skill in ids:
                for cast in self.casts_of.get(skill, ()):
                    if not cast.events:
                        continue
                    at = cast.events[0]
                    hit = next(((length, chance) for actor, start, length, chance in probe["stuns"] if actor == "Player" and abs(start - at) <= 1), None) \
                        or next(((length * fb, chance) for actor, start, length, chance in probe.get("pack_stuns", ()) if actor == "Player" and abs(start - at) <= 1), None)
                    if hit:
                        out[skill] = hit
                        break
        self._stun_skills = out
        return out

    def boss_stunned(self, casts):
        """The boss time (ms) the stun windows cover under ``casts`` (the other stunners' windows as scored, every cast of a stunning skill landing on the boss): the model's own extension E in the
        Chapter Breakthrough.  The fight end moves with it (``probe['base']`` + E: iterated to a fixed point)."""
        probe, split, skills = self.curves.probe, self.curves.split, self.stun_skills()
        others = [(s, s + l) for actor, s, l, c in probe["stuns"] if actor != "Player"]
        mine = [(c.events[0], c.events[0] + skills[c.skill][0] * skills[c.skill][1]) for c in casts if c.skill in skills and c.events]
        end = probe["base"]
        total = 0.0
        for _ in range(4):
            spans = sorted((max(a, split), min(b, end)) for a, b in others + mine if max(a, split) < min(b, end))
            total, last = 0.0, -1
            for a, b in spans:
                a = max(a, last)
                if b > a:
                    total += b - a
                    last = b
            end = probe["base"] + total
        return total

    def stun_alignments(self, length):
        """``{moment ms: label}`` where the stun of a cast (``length`` ms on the boss) is worth landing: the boss's arrival, right after another stunner's window, so that it ends where another starts."""
        probe = self.curves.probe
        out = {}
        if self.curves.split:
            out[self.curves.split] = "its stun lands on the boss"
        for actor, start, span, chance in probe["stuns"]:
            if actor != "Player" and chance > 0:
                out.setdefault(start + span, f"its stun follows the {actor.lower()} stun")
                if start - length > 0:
                    out.setdefault(start - round(length), f"its stun ends where the {actor.lower()} stun starts")
        for lo, hi in probe["windows"]:
            out.setdefault(round(1000 * hi), "its stun follows the knockdown window")
        return out

    def stun_candidates(self, entries, skip=()):
        """``(boss stun time gained in ms, entry)`` of the holds that make a stunning skill's stun cover more of the boss's time (cast ``k`` landing on the boss / after another stun: the hold sits on cast
        ``k`` or on any earlier cast of the skill, the cooldown carries the delay on).  The value of such a hold is NOT in the skill's own hits (they only wait), so the estimate of ``candidates`` ranks
        it low: it is read from the exact rotation instead (``boss_stunned``), and the best few go to the full model next to the ranked candidates."""
        skills = self.stun_skills()
        if not skills:
            return []
        t = self.t
        plain = self.casts_under(entries)
        current = self.boss_stunned(plain)
        found, seen = [], set()
        for a in placeable(t):
            if a["id"] not in skills:
                continue
            casts = [c for c in plain if c.skill == a["id"] and c.start < self.end and c.events]
            length = skills[a["id"]][0]
            for k, cast in enumerate(casts):
                lead = cast.events[0] - cast.start
                for moment, label in sorted(self.stun_alignments(length).items()):
                    if not 0 < moment - cast.events[0] <= a["cd"]:
                        continue
                    for j in range(k + 1):
                        floor = moment - lead - (k - j) * a["cd"]
                        if floor <= casts[j].start:
                            continue
                        entry = (a["id"], j, floor, label)
                        if (entry, tuple(entries)) in skip:
                            continue
                        new = self.casts_under(merge(entries, entry))
                        signature = tuple((c.skill, c.start) for c in new)
                        if signature in seen:
                            continue
                        seen.add(signature)
                        gained = self.boss_stunned(new) - current
                        if gained > 1:
                            found.append((gained, self.gain(self.rotation(None, new)), entry))
        found.sort(key=lambda x: (-round(x[0] / 20), -round(x[1], 4), x[2][0], x[2][1], -x[2][2]))
        return [(gained, entry) for gained, _, entry in found[:STUN_KEEP]]

    # ---- buffs: the cast of a self-buff may wait so that its window still covers a value window (knockdown / stun) ----------------------------------------------------------------------
    def value_windows(self):
        """``(start ms, end ms, label)`` of the windows worth being buffed in: the content's knockdown windows and the boss-phase stuns (never in a duel: no waiting there)."""
        probe = self.curves.probe
        if self.model.monster_type == "pvp":
            return []
        out = [(round(1000 * lo), round(1000 * hi), "knockdown window") for lo, hi in probe["windows"]]
        out += [(start, start + length, f"{actor.lower()} stun") for actor, start, length, chance in probe["stuns"] if chance > 0 and length >= STUN_MIN_MS]
        return out

    def buffs(self):
        return [a for a in self.t.actions if (EFFECTS.get(a["id"], {}).keys() - {"Weakness"}) and a["cd"] and self.casts_of.get(a["id"])
                and any(k[1] == a["id"] for k in self.t.effects)]

    def effect_gain(self, skill, new_starts):
        """Estimated change of the objective when the casts of buff ``skill`` start at ``new_starts``: every scored impact of every row re-weighted under the shifted effect windows (the model's
        own weight function, evaluated with the buff's spans moved; the rotation itself is not re-derived)."""
        t, c = self.t, self.curves
        old = [x.start for x in self.casts_of[skill]]
        delta = [new - o for new, o in zip(new_starts, old)]
        keys = [k for k in t.effects if k[1] == skill]
        saved = {k: t.effects[k] for k in keys}
        lo = min(min(s for s, _, _ in spans) for spans in saved.values())
        hi = max(max(e for _, e, _ in spans) for spans in saved.values())
        shifted = {k: [(sp[0] + d, sp[1] + d, sp[2]) for sp, d in zip(spans, delta + [0] * len(spans))] for k, spans in saved.items()}
        lo, hi = min(lo, min(sp[0] for v in shifted.values() for sp in v)), max(hi, max(sp[1] for v in shifted.values() for sp in v))
        total = 0.0
        try:
            for key, (_, samples, _) in c.probe["rows"].items():
                ub, un = c.unit[key]
                for at, _ in samples:
                    if not lo <= at <= hi:
                        continue
                    unit = (ub if at >= c.split else 0.0) + (un if (not c.split or at < c.split) else 0.0)
                    if not unit:
                        continue
                    before = self._weight0.get((key, at))
                    if before is None:
                        t.effects.update(saved)
                        before = self._weight0[(key, at)] = c.probe["weight"](at, key)
                    t.effects.update(shifted)
                    total += unit * (c.probe["weight"](at, key) - before)
            cr = self.model.companion_result
            if cr and cr.get("own_boss_dps") is not None and c.probe["rows"]:
                # the companion's damage is snapshotted from the player's buffs at its summon: a buff that is not up yet when it arrives costs the companion's own damage that share
                at, key = round(1000 * cr["s"]), next(iter(c.probe["rows"]))
                t.effects.update(saved)
                before = c.probe["weight"](at, key)
                t.effects.update(shifted)
                ratio = c.probe["weight"](at, key) / before if before else 1.0
                nw = branch_weight(self.model)
                total += (((1 - nw) * cr["own_boss_dps"] / self.ref[0] if self.ref[0] else 0.0) + (nw * cr["own_norm_dps"] / self.ref[1] if self.ref[1] else 0.0)) * (ratio - 1)
        finally:
            t.effects.update(saved)
        return total

    def buff_candidates(self):
        """``(estimated gain, entry)`` for each buff cast that could start later so its window ends where a value window ends / starts where it starts (nothing named: the windows come from the model)."""
        windows = self.value_windows()
        found = []
        if not windows:
            return found
        t = self.t
        for a in self.buffs():
            casts = self.casts_of[a["id"]]
            spans = next(v for k, v in t.effects.items() if k[1] == a["id"])
            starts = [c.start for c in casts]
            for k, cast in enumerate(casts):
                if k >= len(spans):
                    break
                length, lead = spans[k][1] - spans[k][0], spans[k][0] - cast.start
                for lo, hi, label in windows:
                    for eff in sorted({hi - length, lo}):
                        floor = eff - lead
                        if floor <= cast.start + BUFF_MIN_DELAY_MS or floor >= self.end:
                            continue
                        new, prev = list(starts), None
                        for j in range(k, len(starts)):
                            new[j] = max(starts[j], floor if j == k else prev + a["cd"])
                            prev = new[j]
                            if j > k and new[j] == starts[j]:
                                break
                        gain = self.effect_gain(a["id"], new)
                        if gain >= MIN_PROXY:
                            found.append((gain, (a["id"], k, floor, f"{self.curves.probe['names'].get(a['id'], a['id'])} covers the {label}")))
        found.sort(key=lambda x: (-round(x[0], 4), x[1][0], x[1][1], -x[1][2]))
        return found[:BUFF_KEEP]


_SEARCHES = []                      # the last few probed models with their ``_Search`` (the climb's last pass and the scheduler's first round read the same model: its value curves are built once)


def search_of(base, ref):
    """``_Search(base, ref)``, built once per model (the value curves are the cost of it)."""
    for model, r, search in _SEARCHES:
        if model is base and r == ref:
            return search
    search = _Search(base, ref)
    _SEARCHES.append((base, ref, search))
    del _SEARCHES[:-4]
    return search


def pins_on(who):
    """Whether the stage ``who`` (the closing sweep and its field scan, "anchors") tries the pinned form of its moves (``PINS`` True, or a collection naming the stages: measurement).  The polish stays unpinned: a polish with pins found worse local optima."""
    return bool(PINS) and (not isinstance(PINS, (set, frozenset, tuple)) or who in PINS)


def merge(entries, entry):
    """``entries`` with ``entry`` replacing any entry of the same (skill, cast)."""
    return tuple(e for e in entries if (e[0], e[1]) != (entry[0], entry[1])) + (entry,)


def with_order(entries, order):
    """``entries`` with the cast-order entry replaced by ``order``."""
    return tuple(e for e in entries if not (isinstance(e, (tuple, list)) and e and e[0] == ORDER)) + ((ORDER, tuple(order)),)


def _neighbours(order):
    """Candidate orders of the local search, in a fixed order: each skill moved to the front, then the adjacent swaps, then every other swap."""
    n = len(order)
    for i in range(1, n):
        yield (order[i],) + order[:i] + order[i + 1:]
    pairs = [(i, i + 1) for i in range(n - 1)] + [(i, j) for i in range(n) for j in range(i + 2, n)]
    for i, j in pairs:
        new = list(order)
        new[i], new[j] = new[j], new[i]
        yield tuple(new)


def _cast_signature(t, entries, order):
    """The cast sequence a priority order produces (cheap: no scoring): two orders with the same one give the same model, so only the first is evaluated."""
    actions = apply_order(t.actions, order)
    casts = rotate_with_potion(t.job, actions, t.duration, t.speed, t.capacity, t._regen, t.bdi, t.icy, t.amp, t.eater, hold_floors(actions, entries), bishop=t.bishop, haste=t.haste, agile=t.agile, threshold=t.potion_arg)[0]
    return tuple((c.skill, c.start) for c in casts)


def _search_order(run, entries, base, ref, best, budget, trace=None, min_gain=None):
    """Local search over the priority order of the movable skills (the engine casts the first READY skill in priority order, so the order decides which skill takes a free moment): first-improvement
    hill climbing through ``_neighbours``, orders that give an already seen cast sequence are skipped for free, at most ``budget`` full-model evaluations.  Returns (entries, model, objective)."""
    min_gain = MIN_GAIN if min_gain is None else min_gain
    t = base.content.timeline
    order = tuple(a["id"] for a in movable(t.actions))
    if len(order) < 2:
        return entries, base, best
    seen = {_cast_signature(t, entries, order)}
    evals = 0
    improved = True
    while improved and evals < budget:
        improved = False
        for cand in _neighbours(order):
            signature = _cast_signature(t, entries, cand)
            if signature in seen:
                continue
            seen.add(signature)
            if evals >= budget:
                break
            evals += 1
            trial = with_order(entries, cand)
            model = run(trial)
            score = objective(model, ref)
            if trace is not None:
                trace.append((("order", cand), 0.0, score / best - 1, branch_change(model, base)))
            if score > best * (1 + min_gain):
                entries, base, best, order, improved = trial, model, score, cand, True
                t = base.content.timeline
                break
    return entries, base, best


def _climb(run, ref, state, passes, max_builds, trace=None, stun_builds=0, stun_first=False, walk=None):
    """The passes of the search: ``state`` = (entries, base model, objective, tried, proven); each pass evaluates the best-ranked candidates (carried winners first) with the full model and keeps the best
    that raises the objective.  ``stun_builds`` > 0 adds the stun-alignment holds (``_Search.stun_candidates``) with that many evaluations of their own; ``stun_first`` = the first pass evaluates only those.
    ``walk`` (default ``WALK``): when none of the ``EVAL_PER_PASS`` best-ranked candidates improves, the pass goes on down the ranked list - the next untried ones, ``EVAL_PER_PASS`` at a time while builds
    remain - instead of ending the climb (2026-12-22: the best-ranked attack candidates each lost on a cascade side effect and the climb quit with most of its builds unused, while a lower-ranked buff
    placement was worth +9.5 %).  Returns the new state."""
    entries, base, best, tried, proven = state
    walk = WALK if walk is None else walk
    builds, stunned = 0, 0
    for number in range(passes):
        winner = None
        search = search_of(base, ref)
        only_stun = stun_first and number == 0
        ranked = [] if only_stun else search.candidates(entries, tried)
        stunning = search.stun_candidates(entries, tried) if stun_builds else []
        # the delays that raised the objective in an earlier pass but lost to a better one come first (the estimate ranks them lower once the plan has moved; their combination with the winner is what a
        # later pass is for), then the estimate's own order; the stun-alignment holds have their own few evaluations: their value is not in the skill's own rows (the estimate ranks them last)
        carried = [] if only_stun else [(proven[e], e) for e in sorted(proven, key=lambda e: -proven[e]) if (e[0], e[1]) not in {(x[0], x[1]) for x in entries if x[0] != ORDER}]
        queue = list(dict.fromkeys([e for _, e in carried] + [e for _, e in ranked]))
        if walk:
            queue = [e for e in queue if (e, tuple(entries)) not in tried]
        stun_pool = [e for _, e in stunning if e not in queue[:EVAL_PER_PASS]][:STUN_KEEP]
        for lo in range(0, max(1, len(queue)) if walk else 1, EVAL_PER_PASS):
            pool = queue[lo:lo + EVAL_PER_PASS] if walk else queue[:EVAL_PER_PASS]
            for entry in pool + (stun_pool if lo == 0 else []):
                extra = entry in stun_pool and lo == 0 and entry not in pool
                if (stunned >= stun_builds) if extra else (builds >= max_builds):
                    continue
                if extra:
                    stunned += 1
                else:
                    builds += 1
                tried.add((entry, tuple(entries)))
                trial = merge(entries, entry)
                model = run(trial)
                score = objective(model, ref)
                if trace is not None:
                    trace.append((entry, 0.0, score / best - 1, branch_change(model, base)))
                if score > best * (1 + MIN_GAIN):
                    proven[entry] = score / best - 1
                else:
                    proven.pop(entry, None)
                if score > best * (1 + MIN_GAIN) and (winner is None or score > winner[2]):
                    winner = (trial, model, score, entry)
            if winner is not None or builds >= max_builds:
                break
        if winner is None:
            break
        proven.pop(winner[3], None)
        entries, base, best = winner[:3]
    return entries, base, best, tried, proven


def support_plans(model, entries):
    """Revisit attack holds after choosing a summon. Try a completed cast at
    entry, then a cast just inside support. Keep every unrelated floor."""
    t = model.content.timeline
    at = round(model.companion_result["s"] * 1000)
    casts = {}
    for cast in t.casts:
        if cast.start < at:
            casts.setdefault(cast.skill, []).append(cast)
    skills = sorted(movable(t.actions), key=lambda a: -a["cd"])
    # Give short cooldowns a turn before trying a third floor for long ones.
    for offset in (None, 100, 2000):
        for action in skills:
            skill = action["id"]
            before = casts.get(skill)
            if not before:
                continue
            cast = before[-1]
            floor = at + (offset if offset is not None else cast.start - cast.release)
            if cast.start < floor < t.duration:
                yield merge(entries, (skill, len(before) - 1, floor, "align with companion summon"))


def support_pass(run, ref, entries, trace):
    base = run(entries)
    best, winner = objective(base, ref), entries
    for i, candidate in enumerate(support_plans(base, entries)):
        if i >= SUPPORT_BUILDS:
            break
        trial = run(candidate)
        score = objective(trial, ref)
        if trace is not None:
            trace.append((("companion timing", candidate[-1][0]), 0., score / best - 1,
                          branch_change(trial, base)))
        if score > best * (1 + MIN_GAIN):
            best, winner = score, candidate
    return winner


def _finish(build, inputs, run, memo, ref, state, trace):
    """The passes that follow the plan search: the Old Music Box passes (its attack placements, then the companion summon) when its proc is reachable, then the World Boss companion timing.  ``state`` =
    (entries, model, objective, ...) of the plan found so far; returns the final entries."""
    entries, base = state[0], state[1]
    box = base.art_pre.music_box
    music = inputs.get("content_type") not in NO_WAITING and box and box.starts and box.bonus and not inputs.get("_no_music")
    if music:
        from . import music_placement

        def trial(candidate):
            # The last pass visits each distinct rotation once. Keep the
            # winning model without retaining every discarded combat trace.
            if candidate in memo:
                return memo[candidate]
            STATS["builds"] += 1
            return build(dict(inputs, timeline_hold=candidate, _probe=True))

        entries, base = music_placement.improve(trial, ref, state, trace)
        entries = music_placement.summon(trial, ref, _prune(base, entries), base, trace)
    else:
        entries = _prune(base, entries)
    if (inputs.get("content_type") == "World Boss" and base.companion_result
            and base.companion_choice != "None" and base.companion_level >= 1):
        entries = support_pass(run, ref, entries, trace)
        if music:
            entries = music_placement.refine_summon(run, ref, entries, trace)
    return tuple(entries)


def _choose(build, inputs, trace=None):
    memo = {}

    def run(entries):
        if entries not in memo:                     # (the climb from the plain rotation and the one from a stun plan meet the same plans)
            STATS["builds"] += 1
            memo[entries] = build(dict(inputs, timeline_hold=entries, _probe=True))
        return memo[entries]
    entries = ()
    base = run(entries)
    if base.content.timeline is None or not getattr(base, "probe", None):
        return ()
    ref = branch_totals(base)                       # the plain rotation's branch totals: the baselines of the relative growth the objective blends
    state = ((), base, 1.0, set(), {})              # objective of the plain rotation = 1
    candidates = [state]
    if inputs.get("content_type") not in NO_WAITING:
        # the stun-alignment holds (a stunning skill's cast moved so that its stun lands on the boss / chains after another stun) pay through the boss time they buy, which the estimates of the ranked
        # candidates cannot see; when one raises the objective the plan is climbed from it as well, and the better of the two climbs (from the plain rotation / from the stun plan) is kept: the search is
        # greedy, so the two starting points end in different optima
        start = state
        if inputs.get("content_type") == "Breakthrough" and _Search(base, ref).stun_skills():
            start = _climb(run, ref, ((), base, 1.0, set(), {}), 1, 0, trace, stun_builds=STUN_BUILDS, stun_first=True)
        better = lambda a, b: b if b[2] > a[2] * (1 + MIN_GAIN) else a
        plain_state = state
        if CLIMBS:
            plain_path = _climb(run, ref, state, MAX_PASSES, MAX_BUILDS, trace)
            state = plain_path
            if start[0]:
                stun_path = _climb(run, ref, start, MAX_PASSES, STUN_PATH_BUILDS, trace, stun_builds=STUN_BUILDS)
                state = better(state, stun_path)
            if SCHEDULER:
                from . import schedule
                state = schedule.improve(run, ref, state, trace)
        candidates = [state]
        if PIPELINE:
            # attacks -> buffs -> polish from the plain rotation (and from the stun plan): a second plan next to the climbs' (the pipeline's engine/common/pipeline.py)
            from . import pipeline
            piped = pipeline.improve(run, ref, plain_state, trace)
            if start[0]:
                piped = better(piped, pipeline.improve(run, ref, start, trace))
            if not CLIMBS:
                state = piped
                candidates = [piped]
            elif piped[2] > state[2] * (1 + MIN_GAIN):
                # the passes below (Old Music Box, companion timing) add a few percent to whichever plan they start from: a plan that leads by less than DUAL_MARGIN is not decided yet, both go through them
                candidates = [piped, state] if piped[2] < state[2] * (1 + DUAL_MARGIN) else [piped]
                state = piped
        seed = tuple(tuple(e) for e in (inputs.get("timeline_seed") or ()))
        if seed:
            # warm start (``seed_from``): the cast times of a plan found under ANOTHER setting of the same character (a finite MP pool: its potion waits and holds) are evaluated as a plan of their own and
            # climbed from, so that the plan of this setting is never below what that rotation gives here
            seeded = run(seed)
            from_seed = _climb(run, ref, (seed, seeded, objective(seeded, ref), set(), {}), MAX_PASSES, SEED_BUILDS, trace)
            if from_seed[2] > state[2] * (1 + MIN_GAIN):
                state = from_seed
                candidates = [from_seed]
    entries, base, best = state[:3]
    finals = [_finish(build, inputs, run, memo, ref, cand, trace) for cand in candidates]
    if len(finals) > 1:
        scored = [(objective(run(f), ref), f) for f in finals]
        entries = max(scored, key=lambda x: x[0])[1]
    else:
        entries = finals[0]
    if inputs.get("content_type") in ORDER_CONTENTS or ORDER_SEARCH:
        base = run(tuple(entries))
        entries, base, best = _search_order(run, tuple(entries), base, ref, objective(base, ref), ORDER_BUILDS, trace,
                                            min_gain=MIN_GAIN if inputs.get("content_type") in ORDER_CONTENTS else ORDER_MIN_GAIN)
    if FINAL_POLISH and inputs.get("content_type") not in NO_WAITING:
        from . import pipeline
        base = run(tuple(entries))
        entries, base, best = pipeline.polish(run, ref, tuple(entries), base, objective(base, ref), trace, builds=FINAL_POLISH_BUILDS)
        if ANCHORS:
            from . import anchors
            entries, base, best = anchors.sweep(run, ref, tuple(entries), base, best, trace)
        if (inputs.get("content_type") == "World Boss" and base.companion_result
                and base.companion_choice != "None" and base.companion_level >= 1
                and not inputs.get("_no_music") and base.art_pre.music_box
                and base.art_pre.music_box.starts and base.art_pre.music_box.bonus):
            from .music_placement import refine_summon
            entries = refine_summon(run, ref, tuple(entries), trace, closing=True)
    if (CLEAR_RULE and VARIANT == DEFAULT_VARIANT and inputs.get("content_type") == "Breakthrough"
            and not inputs.get("_sens") and not inputs.get("_probe")
            and getattr(base.content, "chapter", 0) and base.content.chapter >= 20):
        from .rush_replay import choose_clear, compact_opener, opener_with_holds
        opening = compact_opener(run)
        plans = [tuple(entries), *map(tuple, finals), (), opening,
                 opener_with_holds(run, opening, entries)]
        if any(plans):
            return choose_clear(build, inputs, plans)
    return tuple(entries)


def plan_tags(model):
    """Preserve priority and summon decisions while replacing cast floors."""
    return [tuple(e) if e[0] != ORDER else (ORDER, tuple(e[1]))
            for e in getattr(model, "raw_inputs", {}).get("timeline_hold") or ()
            if e[0] in (ORDER, "music_summon")]


def replay_exact(model):
    """The EXACT REPLAY of an evaluated model's rotation at another speed: a strict floor (``timeline.Strict``: waited for, never filled by a basic attack that would overrun it) on every non-basic cast at
    its start, ``(skill id, cast number in its cooldown group, start ms, "replay exact")``, plus the plan's priority / summon tags.  A caster that is faster than the plan's own can always do what the
    slower one does, so by this plan the faster caster is never below the slower one (basic attacks fill the gaps faster; the skills hit at the same times) - the floor candidate of every
    search that compares two speeds.  ``()`` without a timeline."""
    t = model.content.timeline
    if t is None:
        return ()
    group_of = {a["id"]: a.get("group", a["id"]) for a in t.actions}
    seen, out = {}, plan_tags(model)
    for c in sorted(t.casts, key=lambda c: c.start):
        if c.basic or c.skill not in group_of:
            continue
        g = group_of[c.skill]
        n = seen.get(g, 0)
        seen[g] = n + 1
        out.append((c.skill, n, int(c.start), STRICT_REASON))
    return tuple(out)


def rotation_under(t, entries):
    """The exact cast list of the timeline ``t`` under hold ``entries`` (cheap: the rotation only, nothing is scored) - ``_Search.casts_under`` for a bare timeline."""
    actions = apply_order(t.actions, order_of(entries))
    return rotate_with_potion(t.job, actions, t.duration, t.speed, t.capacity, t._regen, t.bdi, t.icy, t.amp, t.eater, hold_floors(actions, entries), bishop=t.bishop, haste=t.haste,
                              agile=t.agile, threshold=t.potion_arg)[0]


NEVER_MS = 10 ** 9           # a pin this far out is never reached: the cast it holds does not happen (``replay_pinned``, ``extras`` False: no cast beyond the baseline's)


def replay_pinned(model, extras=False):
    """The PINNED REPLAY of an evaluated model's rotation (owner, 2026-12-24: 'we could always delay casting back to the previous value'): every cast of the fight - the basic attacks too: a faster caster
    can wait before them as well, and an attack that starts 80 ms early leaves a stun window the old one was in (a Bowmaster whose longer Attack Speed buff cost 0.18 %) - held at the start it has in
    ``model`` by a ``timeline.Pin`` (``_Search.moved``'s entries for a move that touches no skill), plus the plan's priority / summon tags.  A player with MORE of a stat that can only help (cooldown
    decrease, buff duration, Max MP) can play exactly this schedule: a cast cannot start before its pin, a basic attack that would run past a pin waits (one that ends exactly at it fits), a
    lower-priority skill that is ready now still casts - at the baseline's own inputs the baseline's casts and basic attacks come out bit for bit.  Three forms are tried, the first that reproduces the
    baseline's casts before the end of the fight exactly (checked by the cheap rotation, ``rotation_under``) is the replay: all pins; or the plan's own STRICT floors (a floor that is waited for,
    ``timeline.Strict``: the plan idles before it) kept with their reason, moved up to the cast's start, and pins elsewhere; or the plan's own entries UNCHANGED plus pins for the casts it has no
    entry for (a Weapon Dungeon Bishop whose plan idles before a floor that lies BEFORE the cast it holds).  None matching (a rotation that the entries cannot hold) returns the all-pins form: a
    schedule the player can play, but not the baseline's.
    ``replay_exact`` (``timeline.Strict`` everywhere) is NOT this: its floors idle for a whole basic attack's length before a floor, so at the SAME speed it drops the basics that fit exactly (World
    Boss owner profile: 111 casts instead of 129, -8 % of the damage).  A cast at 0 gets no pin.  ``extras`` False (the default: the EXACT replay): the cast AFTER the last one of each skill's cooldown
    group is pinned at ``NEVER_MS`` (far beyond the fight) - a shorter cooldown / a longer companion window makes a skill ready again before the fight ends and the greedy rotation would take the
    extra cast, which the baseline schedule does not make and which can cost a basic attack for nothing (a Magic Guard 1 s before the end of a Weapon Dungeon: -1.1 %).  ``extras`` True: such a cast
    is taken when the rotation can (the only thing a shorter cooldown can add to a pinned schedule).  ``()`` without a timeline."""
    t = model.content.timeline
    if t is None:
        return ()
    end = model.event_info["end_ms"] if getattr(model, "event_info", None) else t.duration
    group_of = {a["id"]: a.get("group", a["id"]) for a in t.actions}
    plan = {}                                               # (cooldown group, cast number) -> the entry ``hold_floors`` would act on (the highest floor; the later one on a tie)
    for e in getattr(model, "raw_inputs", {}).get("timeline_hold") or ():
        if isinstance(e, (tuple, list)) and len(e) > 3 and e[0] in group_of and e[2]:
            key = (group_of[e[0]], e[1])
            if key not in plan or int(e[2]) >= int(plan[key][2]):
                plan[key] = e
    tags = plan_tags(model)
    casts, seen, skill_of, basics = [], {}, {}, set()
    for c in sorted(t.casts, key=lambda c: c.start):
        if c.skill not in group_of or c.start >= end:
            continue
        g = group_of[c.skill]
        n = seen.get(g, 0)
        seen[g] = n + 1
        skill_of[g] = c.skill
        if c.basic:
            basics.add(g)
        if c.start > 0:
            casts.append((c, g, n))
    # (a faster caster may fit one more BASIC attack at the end: no ceiling on those)
    closing = () if extras else tuple((skill_of[g], n, NEVER_MS, PIN_REASON, PIN_TAG) for g, n in seen.items() if g not in basics)
    all_pins = tuple(tags) + tuple((c.skill, n, int(c.start), PIN_REASON, PIN_TAG) for c, g, n in casts) + closing

    def strict_kept():
        out = list(tags)
        for c, g, n in casts:
            e = plan.get((g, n))
            if e is not None and len(e) <= 4 and e[3] in STRICT_REASONS and e[3] != PIN_REASON:
                out.append((c.skill, n, int(c.start), e[3]))
            else:
                out.append((c.skill, n, int(c.start), PIN_REASON, PIN_TAG))
        return tuple(out) + closing

    def plan_kept():
        out = [tuple(e) if e[0] != ORDER else (ORDER, tuple(e[1])) for e in (getattr(model, "raw_inputs", {}).get("timeline_hold") or ())]
        for c, g, n in casts:
            if (g, n) not in plan:
                out.append((c.skill, n, int(c.start), PIN_REASON, PIN_TAG))
        return tuple(out) + closing

    def signature(cs):
        return tuple((c.skill, c.start) for c in cs if c.start < end)
    target = signature(t.casts)
    forms = [lambda: all_pins]
    if any(len(e) <= 4 and e[3] in STRICT_REASONS and e[3] != PIN_REASON for e in plan.values()):
        forms.append(strict_kept)
    forms.append(plan_kept)
    for form in forms:
        entries = form()
        if signature(rotation_under(t, entries)) == target:
            return entries
    return all_pins


def seed_from(model):
    """``timeline_seed`` entries from an evaluated model of the SAME character under another setting (e.g. another Total MP): the start of every non-basic cast of its rotation as a hold floor,
    ``(skill id, cast number in its cooldown group, start ms, reason)``, so that the rotation of this setting reproduces those cast times where it can (a finite pool's potion waits included).
    Nothing but ``choose_hold`` reads it (hidden engine input ``timeline_seed``, never accepted from the API)."""
    t = model.content.timeline
    if t is None:
        return ()
    end = model.event_info["end_ms"] if getattr(model, "event_info", None) else t.duration
    group_of = {a["id"]: a.get("group", a["id"]) for a in t.actions}
    skip = {a["id"] for a in t.actions if a["basic"]}
    count, out = {}, plan_tags(model)
    for c in sorted(t.casts, key=lambda c: c.start):
        if c.skill in skip or c.skill not in group_of or c.start >= end:
            continue
        number = count[group_of[c.skill]] = count.get(group_of[c.skill], -1) + 1
        if c.start > 0:
            out.append((c.skill, number, c.start, "its time in the other plan"))
    return tuple(out)


def _prune(base, entries):
    """``entries`` without the holds that change nothing: a floor the rotation (with the other entries) never reaches casts the same sequence without it."""
    t = base.content.timeline
    plain = tuple(a["id"] for a in movable(t.actions))
    holds = [e for e in entries if not (isinstance(e, (tuple, list)) and e and e[0] == ORDER)]
    if len(holds) < 1:
        return tuple(entries)
    order = plain
    keep = list(entries)
    full = _cast_signature(t, tuple(keep), order)
    for e in list(keep):
        if isinstance(e, (tuple, list)) and e and e[0] == ORDER:
            continue
        rest = tuple(x for x in keep if x is not e)
        if _cast_signature(t, rest, order) == full:
            keep = list(rest)
    return tuple(keep)


def describe_order(model, entries):
    """The ``timeline["cast_order"]`` list of a model that runs under a searched priority order: the movable skills in priority order with the time of their first cast (None = never cast)."""
    order = order_of(entries)
    if not order:
        return []
    t = model.content.timeline
    from .timeline import PLAYERS
    names = {s["id"]: s["name"] for s in PLAYERS[model.DATA.__name__.split(".")[-1]]}
    first = {}
    for c in t.casts:
        if c.start < model.event_info["end_ms"]:
            first.setdefault(c.skill, c.start)
    return [dict(skill=i, name=names.get(i, str(i)), first_ms=first.get(i)) for i in order if any(a["id"] == i for a in t.actions)]


def describe(model, entries):
    """The ``timeline["placement"]`` notes of a finished model: one record per held cast - the skill, which cast, where the plain rotation would have cast it, where it is cast now, when its first
    impact lands, and why that moment is worth more (the search's boundary label + the windows the impact falls in).  Times are milliseconds; no DPS figure."""
    from .timeline import rotate_with_potion, PLAYERS
    t = model.content.timeline
    info = model.event_info
    names = {s["id"]: s["name"] for s in PLAYERS[model.DATA.__name__.split(".")[-1]]}
    plain = rotate_with_potion(t.job, t.actions, t.duration, t.speed, t.capacity, t._regen, t.bdi, t.icy, t.amp, t.eater, bishop=t.bishop, haste=t.haste, agile=t.agile, threshold=t.potion_arg)[0]
    out = []
    for entry in entries:
        if not isinstance(entry, (tuple, list)) or len(entry) < 4:
            continue
        skill, number, floor, reason = entry[:4]
        if reason == PIN_REASON:
            continue                                         # (a pin only keeps a cast where it is while another skill moves: the move is the note)
        casts = [c for c in t.casts if c.skill == skill and c.start < info["end_ms"]]
        if number >= len(casts):
            continue
        cast = casts[number]
        before = [c for c in plain if c.skill == skill]
        if number < len(before) and cast.start <= before[number].start:
            continue                                         # (a floor that keeps a cast from moving EARLIER when the others wait: not a delay, nothing to tell)
        impact = cast.events[0] if cast.events else cast.start
        where = []
        if info["boss_ms"] and impact >= info["boss_ms"]:
            where.append("boss on the field")
        for actor, start, length, chance in list(info["stun_events"]) + list(info.get("pack_stun_events", ())):
            if start <= impact < start + length:
                where.append(f"{actor.lower()} stun")
        for lo, hi in info["down_windows"]:
            if 1000 * lo <= impact < 1000 * hi:
                where.append("knockdown window")
        box = model.art_pre.music_box
        if box and box.bonus and "Old Music Box" not in (reason or ""):
            bonus = box.mean + box.delta(impact)
            if bonus > 1e-8:
                where.append(f"Old Music Box also active at first event (+{bonus:.1f}% expected Attack)")
        why = ", ".join(dict.fromkeys(where + [reason if reason and reason != "higher-value window" else "worth more at that moment"]))
        if any(a["id"] == skill and (EFFECTS.get(skill, {}).keys() - {"Weakness"}) for a in t.actions):
            why = reason                                       # a buff: the reason names the window it covers (the impact of a buff cast is not scored)
        name = names.get(skill, str(skill))
        sec = lambda v: f"{v / 1000:.1f}"
        out.append(dict(skill=skill, name=name, cast=number + 1, natural_ms=before[number].start if number < len(before) else None, start_ms=cast.start, impact_ms=impact, reason=why,
                        note=f"{name} (cast {number + 1}) is held until {sec(cast.start)} s" + (f" (plain rotation: {sec(before[number].start)} s)" if number < len(before) else "") + (f": {why}" if why else "")))
    return out
