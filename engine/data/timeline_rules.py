"""Skill-id tables of the timed rotation (engine/common/timeline.py, event_damage.py, companion.py): which cast id is a mage buff / a damage row / a queued operation, and the few
class-specific constants the timeline needs.  Data, not logic: a new class or skill is a row here (the ids are the cast tables' ids, ``web/src/lib/playerCasts.json``)."""

# the Infinity skill of each mage and the two Attack buffs (1 = Magic Guard tier, 2 = Meditation tier: the job step its level scales with)
INFINITY = {44050, 54050, 64050}
MAGE_ATTACK = {41030: 1, 51030: 1, 61030: 1, 42040: 2, 52040: 2, 62030: 2}
# a buff's Attack / Final Damage starts a moment after the cast (ms): 200 for the buffs, 1500 for Infinity
START_DELAY = {skill: 200 for skill in (*MAGE_ATTACK, 24050, 32040, 64040)}
START_DELAY.update({skill: 1500 for skill in INFINITY})
# Mastery level and delayed parent damage row (None for direct hits).
HIT_EFFECTS = {
    14040: (126, "MAGIC_CRASH"), 34040: (126, "MAGIC_CRASH"),
    22020: (44, None), 24020: (138, "DIVINE_MARK_DETONATION"),
    122020: (54, None), 143020: (94, "PINPOINT_PIERCE_ARROW2"),
    153030: (98, None), 164040: (138, "IMPALING_RAYS_PIERCE"),
}
IMMUNE_ONLY = {164040}
WEAKNESS_STACKS = {122020: 3}
# Attack buff operation queue in ms, and whether skill speed scales its delay.
ATTACK_QUEUES = {141030: (300, False), 151020: (300, True), 161020: (300, True), 162020: (300, True)}
# Job step for graph 21, duration mastery level, duration increase per thousand.
MASTERED_BUFFS = {
    34030: (4, 130, 400), 134030: (4, 126, 500),
    141030: (1, 21, 500), 151020: (1, 21, 500), 161020: (1, 21, 500),
    162020: (2, 54, 300),
}
# queued operations whose landing time follows the speed at that moment: skill id -> queue length (ms)
SYNC_QUEUE = {143030: 900, 154070: 200, 154075: 200, 14030: 1000, 64030: 1000, 163040: 300, 815420: 200, 801440: 1000, 802430: 700}
# base cooldown (ms) a cast row takes from this level on, where the class data does not carry it (Magic Guard 30 s -> 21 s at Lv21): id -> (level, ms)
COOLDOWN_OVERRIDES = {
    12040: (44, 31500), 32020: (104, 21000), 41030: (21, 21000),
    51030: (21, 21000), 61030: (21, 21000), 133030: (78, 25200), 143030: (78, 26600),
}
# Meditation (the MAGE_ATTACK tier 2 buffs) lasts 19.5 s from this level: (level, ms)
LONG_MEDITATION = (44, 19500)
# Infinity's "full" Final Damage the class ledger uses as the constant average of its ramp: class id -> the level-21 factor base (%); other classes: the ramp ratio below
INFINITY_FULL_VALUE = {"fp_mage": 216.67}
INFINITY_RAMP_RATIO = 64 / 45
# buffs whose Final Damage the summon snapshot must keep (it is part of the class's own summon formula): skill ids
NO_FD_SNAPSHOT = {134030}
# Keep the cast in buff priority. Its class model already times the state and stacks.
STATE_SCORED = {113030}
# companion kit row names -> the companion table's action slot (basic 0, actions 1 / 2 / 3)
ALLY_SLOT_OF = {"basic": 0, "vortex": 1, "pinpoint": 2, "song": 3}
# the Blaze Wizard's Maelstrom: the companion's cast chain that lengthens the Breakthrough boss phase with its stun impacts (engine/common/blaze_timing.py)
MAELSTROM = dict(companion="Blaze Wizard", content="Breakthrough", cast_root="a2", skill=815430, first_skill_ids=(815420, 815430, 815440, 815410))

# Player damage rows driven directly by a cast. Passive triggers retain their class formulas.
SOURCES = {
    154020: "BLAZING_EXTINCTION_LION", 154025: "BLAZING_EXTINCTION_FOX",
    154070: "TOWERING_INFERNO_LION", 154075: "TOWERING_INFERNO_FOX TOWERING_INFERNO_FOX_STRIKES",
    103030: "MESO_EXPLOSION BLOOD_MONEY",
    32030: "EVIL_EYE_SHOCK", 34061: "EVIL_EYE_SHOCK",
    14020: "ENHANCED_RAGING_BLOW",
    12020: "FLASH_SLASH", 13020: "BEAM_BLADE", 13030: "RUSH", 14030: "PUNCTURE PUNCTURE_WOUND",
    14040: "MAGIC_CRASH", 22020: "CLOSE_COMBAT", 23020: "RUSH", 23040: "NOBLE_DEMAND",
    24020: "DIVINE_MARK_MAIN DIVINE_MARK_DETONATION", 24030: "HEAVENS_HAMMER", 24040: "MAGIC_CRASH",
    33020: "RUSH", 34020: "GUNGNIRS_DESCENT", 34040: "MAGIC_CRASH",
    42030: "THUNDER_BOLT", 43020: "GLACIER_WALL", 43030: "THUNDER_SPHERE", 44020: "FREEZING_BREATH",
    44030: "BLIZZARD", 44040: "FROZEN_ORB", 44060: "ELQUINES",
    52030: "POISON_BREATH", 53020: "POISON_MIST_BURST POISON_MIST_DOT", 53030: "CREEPING_TOXIN",
    54030: "METEOR_SHOWER_BURST", 54040: "FLAME_HAZE_BURST FLAME_HAZE_DOT FLAME_HAZE_FOG", 54060: "IFRIT",
    64020: "ANGEL_RAY ANGEL_RAY_BOSS_PROC", 64030: "GENESIS", 64060: "BAHAMUT",
    72020: "COVERING_FIRE", 73030: "PHOENIX", 73040: "ARROW_PLATTER", 74020: "HURRICANE",
    82020: "COVERING_FIRE", 83020: "FROSTPREY", 83030: "BOLT_BURST", 84020: "SNIPE", 84040: "ARROW_ILLUSION",
    92020: "GUST_CHARM", 93020: "TRIPLE_THROW", 93040: "DARK_FLARE", 94020: "QUAD_STAR",
    94030: "SUDDEN_RAID_BURST SUDDEN_RAID_DOT", 103020: "PHASE_DASH", 103040: "DARK_FLARE",
    104020: "ASSASSINATE", 104030: "SUDDEN_RAID_BURST SUDDEN_RAID_DOT",
    113020: "CORKSCREW_BLOW", 114020: "OCTOPUNCH", 114030: "NAUTILUS_STRIKE",
    122020: "SWIFT_FIRE", 122030: "SCURVY_SUMMONS ALL_ABOARD", 123020: "BLACKBOOT_BILL",
    123030: "SIEGE_BOMBER",
    124020: "BRAIN_SCRAMBLER", 124030: "NAUTILUS_STRIKE", 124040: "RAPID_FIRE",
    124050: "BROADSIDE_BURST BROADSIDE_SUSTAINED", 132020: "SHADOW_SPARK SHADOW_SPARK_EXPLOSION",
    134040: "SHADOW_STITCH", 142020: "SPIRALING_VORTEX", 143020: "PINPOINT_PIERCE_ARROW1 PINPOINT_PIERCE_ARROW2",
    144020: "SONG_OF_HEAVEN", 152020: "FLAME_VORTEX", 153020: "FLAME_TEMPEST", 153030: "CINDER_MAELSTROM",
    162030: "COSMIC_MATTER COSMIC_MATTER_BLAST", 163020: "COSMIC_SHOWER", 163030: "SOL_RUSH SOL_RUSH_ENHANCED",
    163040: "TRUE_SIGHT", 164030: "EQUINOX_SLASH", 164040: "IMPALING_RAYS IMPALING_RAYS_PIERCE", 164070: "COSMIC_BURST",
}

# Flaming Lava's debuff bookkeeping (engine/common/lava.py): the boss-phase skills that leave a damage-taken DoT state, id -> its length (ms); Sudden Raid's own debuff length;
# Peach / Silver Pendant: (miss chance per hit, window ms) of an enemy that does not get their debuff
LAVA_DOTS = ((54040, 20000), (94030, 5000), (104030, 5000))
# queued (speed-synchronised) skills whose queued hit leaves the same kind of damage-taken state: id -> its length (ms)
LAVA_QUEUED_DOTS = ((14030, 10000),)
# the boss shield cycles Flaming Lava scores (ms after the boss appears): removable shield (chapter 31) = (first appearance, period), fixed shield (chapter 44) likewise
LAVA_SHIELD = dict(removable=(26000, 25000), fixed=(29300, 24000))
ARTIFACT_MISS = ((0.8, 5000), (0.85, 30000))

WEAKNESS_LEVELS = {163040: (21, 3)}
WEAKNESS_PARENTS = {skill: key or SOURCES[skill] for skill, (_, key) in HIT_EFFECTS.items()}
WEAKNESS_PARENTS[163040] = "TRUE_SIGHT"

# Skills where every damage row is an attack opportunity for Peach and Silver Pendant.
MULTI_ROW_SOURCES = {24020, 143020}
# a skill whose second operation needs a boss already hit by the first: skill id -> delay of that follow-up (ms) (engine/common/impact.py ``boss_followup``)
BOSS_FOLLOWUP_MS = {114020: 200}

VENOM_TRIGGERS = (92020, 93020, 94020, 94030, 103020, 104020, 104030)

ARROW_TRIGGERS = {72020: "COVERING_FIRE", 74020: "HURRICANE"}

FEATHER_TRIGGERS = {64020: "ANGEL_RAY", 64030: "GENESIS"}

GENESIS = 64030

FEATHER_VOLLEY = 63052

FEATHER_SINGLE = 63051

METEOR_PROC = 54031

TRIFLING_WIND = 142051

PINPOINT = 143020

STORM_BRINGER = 144041

SPARK = 132020

STITCH = 134040

OMEN = 134020

RESERVED_BOSS_SKILLS = {9100840, 9102020, 9100110, 9107150, 9108740}

PER_METRE = {
    13020: 80, 41010: 50, 44010: 100, 51010: 50, 61010: 50, 63051: 150, 63052: 150, 64020: 100,
    71010: 100, 72020: 100, 74020: 60, 74021: 60, 81010: 100, 82010: 70,
    82020: 100, 83010: 60, 84010: 50, 84020: 50, 84021: 50, 92010: 50,
    93020: 130, 94020: 130, 121010: 80, 122020: 80, 122040: 80, 124040: 60,
    132010: 50, 132020: 60, 133010: 45, 134010: 40, 142010: 80, 142020: 70, 142051: 150, 142052: 150,
    143020: 70, 144020: 60, 144041: 90, 151010: 70, 152010: 70, 153010: 70, 154010: 70,
}

COSMIC_PROJECTILE = 162030

SPARK_EXPLOSION = "SHADOW_SPARK_EXPLOSION"

MASTERY_ANIMATION = {74020: (134, 74021)}
DAMAGE_EVENTS = {72020: [600, 700, 800], 82020: [600, 700, 800], 64010: [500]}
PERSISTENT_DELAY_MS = {"BAHAMUT": 1500, "PHOENIX": 500, "THUNDER_SPHERE": 100, "ELQUINES": 1000}
TURRET = "ARROW_PLATTER"
TARGET_BOUND_DOT = "SUDDEN_RAID_DOT"

# Conditional active skills may start only inside the parent state.
from . import dawn_warrior as _dw

REQUIRES_STATE = {164030: _dw.CYCLE_CAST}
GRANTS_STATE = {_dw.CYCLE_CAST: (_dw.CYCLE_QUEUE_MS, _dw.EQUINOX_CYCLE)}
STATE_VARIANTS = {_dw.RUSH_CAST: (_dw.CYCLE_CAST, _dw.RUSH_ROWS)}
VARIANT_STUN_SECONDS = dict(zip(_dw.RUSH_ROWS, _dw.SOL_RUSH_STUN))


# Ice Strike and Cruel Stab. Direct damage and on-hit listeners share these clocks.
BASIC_QUEUE_MS = {43010: 300}
BASIC_RESERVE_MS = {104010: 200}
BASIC_IMPACT_DELAY = {**BASIC_QUEUE_MS, **BASIC_RESERVE_MS}

# Level, delay before ModCoolTime, cooldown reduction in ms. The sticky
# first-drop state prevents subsequent casts from receiving the reduction.
FIRST_COOLDOWN_REDUCTION = {123030: (68, 700, 15000), 124050: (138, 700, 15000)}

# OnActiveSkill counter: unlock, casts, recipient groups, reduction (ms).
# Quickdraw 124071 chooses 124072 or 124073 with equal weight.
COOLDOWN_DRAW = {124010: (125, 3, (124020, 124040), 1500)}

# NextSkillIndex follow-up after every N casts: count, event and duration (ms).
# 104021 and its Bloody variant 104022 use the same animation clock.
CHAIN_CAST = {104020: (2, 400, 700)}
