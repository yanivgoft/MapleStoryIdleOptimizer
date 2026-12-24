"""Content-type tables and formulas shared by every class.

Everything here mirrors the workbook's Inputs-sheet computed rows (``monster_type``, ``chapter``/``stage``, ``breakthrough_stage_index``,
``monster_defense``, ``fight_duration``, ``breakthrough_normal_weight_pct``) and the status/KO windows, as identical to the
``_compute_*`` helpers of the ``src/verify_<class>_workbook.py`` scripts (the three classes compared - FP-Mage, Hero, Shadower -
carry byte-identical copies).
"""

from ..data.encounters import DEBUFF_DURATION_REDUCTION, KILL_BOSS_STAGE, SINGLE_BOSS_CLEAR, WALK_IN_S

CONTENT_TYPES = [
    "Chapter Boss", "Breakthrough", "PvP", "EXP Dungeon", "Equipment Dungeon",
    "Weapon Dungeon", "Enhancement Dungeon", "Hero Dungeon", "World Boss", "Chapter Hunt",
]

BOSS_NORMAL_WEIGHT_CHOICES = ["More Normal", "A Little More Normal", "Equal", "A Little More Boss", "More Boss"]

# Per-content-type fields that do not apply to every content type (workbook: INPUT_ROW_APPLICABLE_CONTENT_TYPES).  Keys not
# listed apply to all ten.  A field that does not apply is passed as None / omitted and reads as 0 (blank Excel cell).
INPUT_APPLICABLE_CONTENT_TYPES = {
    "chapter_stage": ["Chapter Boss", "Breakthrough", "Chapter Hunt", "Weapon Dungeon", "Equipment Dungeon",
                      "Enhancement Dungeon", "EXP Dungeon", "Hero Dungeon"],
    "boss_normal_weight_choice": ["Hero Dungeon"],       # Breakthrough: derived from the goal progress (``goals.py``, owner 2026-12-23); the frozen workbooks keep the dropdown there (``legacy_clamp``)
    "pvp_fight_length": ["PvP"],
    "max_enemies_hit": ["EXP Dungeon", "Equipment Dungeon", "Chapter Hunt", "Breakthrough", "Hero Dungeon"],
}

CHAPTER_STAGE_DEFAULT_BY_CONTENT_TYPE = {
    "Chapter Boss": "28", "Breakthrough": "28-9", "Chapter Hunt": "28-9",
    "Weapon Dungeon": "80", "Equipment Dungeon": "80", "Enhancement Dungeon": "80",
    "EXP Dungeon": "80", "Hero Dungeon": "80",
}

DEFAULT_PVP_FIGHT_LENGTH = 15


def compute_monster_type(content_type):
    if content_type == "PvP":
        return "pvp"
    if content_type in ("Breakthrough", "Hero Dungeon"):
        return "breakthrough"
    if content_type in ("EXP Dungeon", "Equipment Dungeon", "Chapter Hunt"):
        return "normal"
    return "boss"


def compute_breakthrough_stage_index(chapter, stage):
    if chapter == 28:
        return stage - 9
    return stage + 14 * max(0, min(chapter - 1, 38) - 28) + 19 * max(0, chapter - 39)


WORLD_BOSS_DEFENSE = (1500, 3000, 4500, 7800, 13200, 23200, 35700, 54500, 82500) + (62100,) * 11


def compute_monster_defense(content_type, chapter, stage, defense):
    if content_type == "Chapter Boss":
        return 1000 if chapter in (1, 2, 3) else 3200 + 50 * (chapter - 28)
    if content_type == "World Boss":
        return WORLD_BOSS_DEFENSE[int(stage) - 1] if 1 <= stage <= 20 else 62100
    if content_type == "Weapon Dungeon":
        return stage * 50
    if content_type == "Enhancement Dungeon":
        return 950 + stage * 50
    if content_type in ("EXP Dungeon", "Equipment Dungeon"):
        return 250 + stage * 50
    if content_type == "Hero Dungeon":
        return 650 + stage * 50
    if content_type in ("Breakthrough", "Chapter Hunt"):
        if chapter == 1:
            return {1: 1, 2: 5, 3: 10}.get(stage, 1) if content_type == "Chapter Hunt" else 1
        if 2 <= chapter < 28:
            return 180 * (chapter - 2) + 20 * stage
        return 4860 + 20 * compute_breakthrough_stage_index(chapter, stage)
    return defense  # PvP fallback - manual, opponent-dependent


# Breakthrough: the boss is scheduled at 19 s and walks in for ``WALK_IN_S`` (1 s, engine/data/encounters.py), so the normal-monster phase is 20 s and the rest of the fight
# is the boss phase (19 s; 16.5 s from chapter 39).  The total fight lengths (39 s / 36.5 s) are unchanged.  No tagged rush boss in chapters 1-2: the legacy 20 + 20 fallback.
# The LEGACY mode of ``factors`` (the frozen workbooks' behaviour, tests only) has no walk-in: 19 s + 20 s / 17.5 s, which is what the workbook-derived goldens pin.
BREAKTHROUGH_FALLBACK = (20, 20)
BREAKTHROUGH_SPAWN = 19          # the scheduled boss spawn (chapters 3 and up)
BREAKTHROUGH_TOTAL = 39          # chapters 3-38
BREAKTHROUGH_TOTAL_LATE = 36.5   # from BREAKTHROUGH_LATE_CHAPTER (player observation)
BREAKTHROUGH_LATE_CHAPTER = 39


def walk_in_s():
    """Seconds the Breakthrough boss walks in after it spawns: ``WALK_IN_S`` (0 in the legacy workbook mode, ``factors.legacy_clamp``)."""
    from . import factors
    return 0 if factors.legacy_clamp_enabled() else WALK_IN_S


# Boss-only contents whose boss cannot be stunned by skills at all (user, 2026-12-14): it is only stunned / knocked out where the content itself does it
# (World Boss and Enhancement Dungeon: ``ko_windows``).  Hero Dungeon's boss phase is the same; the Breakthrough boss IS stunnable (reduced).
BOSS_STUN_IMMUNE_CONTENT = ("Chapter Boss", "Weapon Dungeon", "Enhancement Dungeon", "World Boss")


def breakthrough_phases(chapter):
    """(normal-monster phase, boss phase) in seconds."""
    if chapter < 3:
        return BREAKTHROUGH_FALLBACK
    normal = BREAKTHROUGH_SPAWN + walk_in_s()
    return (normal, (BREAKTHROUGH_TOTAL_LATE if chapter >= BREAKTHROUGH_LATE_CHAPTER else BREAKTHROUGH_TOTAL) - normal)


def compute_fight_duration(content_type, chapter=0, stage=None):
    if content_type == "Chapter Boss":
        return {1: 30, 2: 25, 3: 40, 4: 55}.get(chapter, 70)
    if content_type == "World Boss":
        return 37 if stage in (1, 2) else 75
    if content_type == "Equipment Dungeon":
        # A bare stage number is parsed into the first (chapter) field.
        stage = chapter if stage is None else stage
        for end, duration in ((5, 30), (10, 32), (15, 34), (20, 37)):
            if 1 <= stage <= end:
                return duration
        return 40
    if content_type == "Breakthrough":
        return sum(breakthrough_phases(chapter))
    return {
        "Chapter Hunt": 0, "Weapon Dungeon": 22,
        "Enhancement Dungeon": 25, "Hero Dungeon": 50, "EXP Dungeon": 22 + 5 * 4,
    }.get(content_type, 0)


def scheduled_spawn(content_type, chapter=0):
    """Spawn clock in seconds, before range and animation. Early rushes have no tagged spawn."""
    if content_type == "Breakthrough":
        return BREAKTHROUGH_SPAWN if chapter >= 3 else None
    return 30 if content_type == "Hero Dungeon" else 0


def boss_appear_time(content_type, chapter=0):
    """Estimated second at which the boss is in reach in the contents whose normal-monster phase comes first (0 elsewhere).  Breakthrough: the scheduled spawn
    (spawn + walk-in = 20 s from chapter 3, the fallback's 20 s before); Hero Dungeon: 30 s.
    A function of the content and chapter, never inferred from the fight length."""
    spawn = scheduled_spawn(content_type, chapter)
    if content_type == "Breakthrough":
        return spawn + walk_in_s() if spawn is not None else BREAKTHROUGH_FALLBACK[0]
    return spawn


# Rush boss skill 26 supplies 40 resistance. Table entries are reductions per thousand.
RUSH_REDUCTION = DEBUFF_DURATION_REDUCTION[:41]


def boss_stun_factor(content_type, ignore=0):
    """Share of a skill's stun that lands on the BOSS: 1 where the boss can be stunned normally (or the content is not a boss fight), 1 - 0.53 in
    Breakthrough (debuff tolerance), 0 where skills cannot stun it (``BOSS_STUN_IMMUNE_CONTENT``, Hero Dungeon)."""
    if content_type in BOSS_STUN_IMMUNE_CONTENT or content_type == "Hero Dungeon":
        return 0.0
    if content_type == "Breakthrough":
        return 1.0 - RUSH_REDUCTION[max(0, 40 - max(0, int(ignore)))] / 1000
    return 1.0


def parse_chapter_stage(raw):
    """'28-9' -> (28, 9); '37' -> (37, 37) (a bare number serves as chapter AND stage); unparsable -> (28, 9)."""
    raw = str(raw)
    if "-" in raw:
        left, right = raw.split("-", 1)
        try:
            return float(left), float(right)
        except ValueError:
            return 28.0, 9.0
    try:
        v = float(raw)
        return v, v
    except ValueError:
        return 28.0, 9.0


def trial_finale(inputs):
    """Only explicit chapter-stage selections identify a final map."""
    raw = inputs.get("chapter_stage")
    if inputs.get("content_type") != "Breakthrough" or "-" not in str(raw):
        return False
    chapter, stage = parse_chapter_stage(raw)
    return KILL_BOSS_STAGE.get(chapter) == stage or SINGLE_BOSS_CLEAR.get(chapter) == stage


def compute_breakthrough_normal_weight_pct(choice):
    return {
        "More Normal": 70, "A Little More Normal": 60, "Equal": 50,
        "A Little More Boss": 40, "More Boss": 30,
    }.get(choice, 60)


def compute_normal_weight(monster_type, breakthrough_normal_weight_pct):
    """Time weight of the normal-monster branch: 1 for normal content, the emphasis % for Breakthrough / Hero Dungeon (boss and
    normal phases), 0 for boss content and PvP (PvP never blends)."""
    return (
        1.0 if monster_type == "normal"
        else breakthrough_normal_weight_pct / 100 if monster_type == "breakthrough"
        else 0.0
    )


def ko_windows(fight_duration, first=None):
    """Observed starts, configurable independently of skill stuns. Clip to the encounter clock."""
    def windows(start, duration, offsets):
        return [(start + offset, min(fight_duration, start + offset + duration))
                for offset in offsets if start + offset < fight_duration]
    first = first or None             # blank and 0 both mean "not entered" (the field's minimum is 1 s): the content's observed start
    return {"World Boss": windows(24 if first is None else first, 10, (0, 35)),
            "Enhancement Dungeon": windows(21 if first is None else first, 4, (0,))}


def down_multiplier(content_type, weakness=0, defense_power=0):
    """Incremental effect of 9100831 or 9102030 on existing target fields, in percent."""
    if content_type == "World Boss":
        return (1 + 15 / (100 + weakness)) * (1 + 70 / (100 - defense_power))
    if content_type == "Enhancement Dungeon":
        return 1 + 100 / (100 - defense_power)
    return 1.0


class Content:
    """Everything the Inputs sheet derives from the content type (and chapter-stage / defense / emphasis inputs)."""

    __slots__ = ("content_type", "chapter", "stage", "monster_type", "breakthrough_normal_weight_pct", "normal_weight", "goal",
                 "monster_defense", "fight_duration", "fixed_duration_active", "breakthrough_stage_index", "boss_appear", "resist_ignore", "timeline", "notes")

    def __init__(self, content_type, chapter_stage_raw, defense, weight_choice, *, extensions=None, resist_ignore=0, goal=None):
        self.timeline = None
        self.notes = []                   # user-facing messages about inputs that cannot apply (``result()["notes"]``), never silence
        self.resist_ignore = resist_ignore
        self.content_type = content_type
        self.chapter, self.stage = parse_chapter_stage(chapter_stage_raw)
        if content_type == "World Boss" and not chapter_stage_raw:
            self.stage = 20
        self.monster_type = compute_monster_type(content_type)
        self.breakthrough_normal_weight_pct = compute_breakthrough_normal_weight_pct(weight_choice)
        self.normal_weight = compute_normal_weight(self.monster_type, self.breakthrough_normal_weight_pct)
        self.goal = goal
        if goal is not None and self.monster_type == "breakthrough":
            # Breakthrough in the production engine: the weights come from the goal progress of the character's baseline (``goals.py``), never from the emphasis dropdown
            self.normal_weight = goal.weight
            self.breakthrough_normal_weight_pct = 100 * goal.weight
        self.monster_defense = compute_monster_defense(content_type, self.chapter, self.stage, defense)
        self.breakthrough_stage_index = compute_breakthrough_stage_index(self.chapter, self.stage)
        self.fight_duration = compute_fight_duration(content_type, self.chapter, self.stage)
        from .factors import legacy_clamp_enabled
        if content_type == "EXP Dungeon" and legacy_clamp_enabled():
            self.fight_duration = 40  # frozen workbook
        if extensions is not None and str(extensions) not in ("Estimated", "0", "1", "2", "3", "4", "5"):
            raise ValueError(f"exp_extensions must be 'Estimated' or 0-5 (got {extensions!r})")
        if content_type == "EXP Dungeon" and not legacy_clamp_enabled() and str(extensions) in ("0", "1", "2", "3", "4", "5"):
            self.fight_duration = 22 + 4 * int(str(extensions))
        self.boss_appear = boss_appear_time(content_type, self.chapter)
        # Fixed fight-duration mode: off for PvP (own always-on fixed-duration model) or when no duration is set (steady state)
        self.fixed_duration_active = self.monster_type != "pvp" and self.fight_duration > 0

    def make_timed_pvp(self, pvp_len):
        """PvP through the timeline (owner, 2026-12-16): the fight is a fixed-length single-target duel of ``pvp_len`` seconds, so it runs like every other fixed-length content
        (exact cast counts, the rotation search, buffs cast first); the monster type stays "pvp" (one enemy, no Boss / Normal Monster Damage%, the PvP-only rules).  The averaged
        PvP model (every cooldown skill cast once, ``fixed_duration_active`` off) is what stays when the timeline is off."""
        self.fight_duration = pvp_len
        self.fixed_duration_active = True
        self.boss_appear = 0
