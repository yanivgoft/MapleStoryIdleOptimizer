"""Skill-id tables of the timed rotation (engine/common/timeline.py, event_damage.py, companion.py): which cast id is a mage buff / a damage row / a queued operation, and the few
class-specific constants the timeline needs.  Data, not logic: a new class or skill is a row here (the ids are the cast tables' ids, ``web/src/lib/playerCasts.json``)."""

# the Infinity skill of each mage and the two Attack buffs (1 = Magic Guard tier, 2 = Meditation tier: the job step its level scales with)
INFINITY = {44050, 54050, 64050}
MAGE_ATTACK = {41030: 1, 51030: 1, 61030: 1, 42040: 2, 52040: 2, 62030: 2}
# a buff's Attack / Final Damage starts a moment after the cast (ms): 200 for the buffs, 1500 for Infinity
START_DELAY = {skill: 200 for skill in (*MAGE_ATTACK, 24050, 32040, 64040)}
START_DELAY.update({skill: 1500 for skill in INFINITY})
# queued operations whose landing time follows the speed at that moment: skill id -> queue length (ms)
SYNC_QUEUE = {14030: 1000, 64030: 1000, 163040: 300, 815420: 200, 801440: 1000, 802430: 700}
# base cooldown (ms) a cast row takes from this level on, where the class data does not carry it (Magic Guard 30 s -> 21 s at Lv21): id -> (level, ms)
COOLDOWN_OVERRIDES = {41030: (21, 21000), 51030: (21, 21000), 61030: (21, 21000)}
# Meditation (the MAGE_ATTACK tier 2 buffs) lasts 19.5 s from this level: (level, ms)
LONG_MEDITATION = (44, 19500)
# Infinity's "full" Final Damage the class ledger uses as the constant average of its ramp: class id -> the level-21 factor base (%); other classes: the ramp ratio below
INFINITY_FULL_VALUE = {"fp_mage": 216.67}
INFINITY_RAMP_RATIO = 64 / 45
# buffs whose Final Damage the summon snapshot must keep (it is part of the class's own summon formula): skill ids
NO_FD_SNAPSHOT = {134030}
# companion kit row names -> the companion table's action slot (basic 0, actions 1 / 2 / 3)
ALLY_SLOT_OF = {"basic": 0, "vortex": 1, "pinpoint": 2, "song": 3}
# the Blaze Wizard's Maelstrom: the companion's cast chain that lengthens the Breakthrough boss phase with its stun impacts (engine/common/blaze_timing.py)
MAELSTROM = dict(companion="Blaze Wizard", content="Breakthrough", cast_root="a2", skill=815430, first_skill_ids=(815420, 815430, 815440, 815410))

# Player damage rows driven directly by a cast. Passive triggers retain their class formulas.
SOURCES = {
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
    163040: "TRUE_SIGHT", 164040: "IMPALING_RAYS IMPALING_RAYS_PIERCE", 164070: "COSMIC_BURST",
}

# Flaming Lava's debuff bookkeeping (engine/common/lava.py): the boss-phase skills that leave a damage-taken DoT state, id -> its length (ms); Sudden Raid's own debuff length;
# Peach / Silver Pendant: (miss chance per hit, window ms) of an enemy that does not get their debuff
LAVA_DOTS = ((54040, 20000), (94030, 5000), (104030, 5000))
# queued (speed-synchronised) skills whose queued hit leaves the same kind of damage-taken state: id -> its length (ms)
LAVA_QUEUED_DOTS = ((14030, 10000),)
# the boss shield cycles Flaming Lava scores (ms after the boss appears): removable shield (chapter 31) = (first appearance, period), fixed shield (chapter 44) likewise
LAVA_SHIELD = dict(removable=(26000, 25000), fixed=(29300, 24000))
ARTIFACT_MISS = ((0.8, 5000), (0.85, 30000))

# skills whose EVERY SOURCES row is an attack opportunity for Peach / Silver Pendant (the others count their first row only)
MULTI_ROW_SOURCES = {24020, 143020}
# a skill whose second operation needs a boss already hit by the first: skill id -> delay of that follow-up (ms) (engine/common/impact.py ``boss_followup``)
BOSS_FOLLOWUP_MS = {114020: 200}
