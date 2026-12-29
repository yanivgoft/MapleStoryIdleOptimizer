# Skill, attack speed %, duration (None follows despawn). Only the Friend
# operation has DelayMs=100. The ally's own speed is handled by ally_rotation.
FIXED_HASTE = {
    "Bow Master": (807400, 20, 20000),
    "Shadower": (810460, 15, None),
    "Buccaneer": (811400, 15, 15000),
    "Corsair": (812450, 10, None),
}


def changes_rotation(name, level):
    return level >= 1 and (name == "Bishop" or name in FIXED_HASTE or (name == "Night Walker" and level >= 2))


HEALER = "Bishop"
STACKING_HASTE = "Night Walker"
STACK_SKILL = 813470

FRIEND_DELAY = {
    "IL Mage": {"p3"}, "FP Mage": {"p1"}, "Bishop": {"p1", "p4_cd", "p4_as"},
    "Bow Master": {"p1"}, "Marksman": {"p1"}, "Night Lord": {"p2"},
    "Shadower": {"p1", "p2"}, "Corsair": {"p1", "p4"},
    "Wind Archer": {"whispers", "windwalk_cb"},
    "Blaze Wizard": {"p1_p", "p3_n", "p3_b", "p4_bt"},
    "Dawn Warrior": {"p2", "p3"},
}

TIMED_FRIEND = {
    ("Bishop", "a1"): 806420, ("Bishop", "a2"): 806430,
    ("IL Mage", "a1"): 804420, ("Paladin", "a3"): 802440,
    ("Night Walker", "a2"): 813430, ("Night Walker", "a3"): 813440,
    ("Buccaneer", "a1_p"): 811420, ("Paladin", "p3"): 802470,
}

EVENT_PROCS = {"Bishop", "Night Lord", "Dawn Warrior", "Night Walker", "Wind Archer",
               "Buccaneer", "Paladin", "Dark Knight", "Blaze Wizard"}

TRAVEL_MS_PER_M = {("Hero", "a2"): 80, ("Blaze Wizard", "basic"): 70,
                ("Night Walker", "basic"): 40, ("Night Walker", "a1_1"): 60, ("IL Mage", "basic"): 100,
                ("Bow Master", "a1"): 100, ("Bow Master", "a3"): 60,
                ("Marksman", "a1"): 100, ("Marksman", "basic"): 50, ("Marksman", "a3"): 50,
                ("Wind Archer", "vortex"): 70, ("Wind Archer", "song"): 60,
                ("Wind Archer", "pinpoint"): 70, ("Wind Archer", "pinpoint_second"): 70,
                ("Wind Archer", "pinpoint_debuff"): 70}

FIXED_DELAY_S = {("Dark Knight", "a3"): .9, ("Night Walker", "a1_2"): .4,
             ("Buccaneer", "p5"): .9, ("Buccaneer", "p5_mark"): .9,
             ("Corsair", "a2"): .5, ("Corsair", "a3"): 3.5, ("Corsair", "a3_dot"): 4.2, ("IL Mage", "a2"): .1, ("IL Mage", "a3_taken"): .5, ("Bow Master", "a2"): .5}

THROWER = "Night Lord"

COSMIC = "Dawn Warrior"

SINGLE_THROW = ("Night Walker", "a1_2")

# Animation and self haste overrides apply before the first action.
ALLY_EVENTS = {810440: dict(duration=1400, events=[400, 1100]), 806410: dict(events=[500])}
SELF_HASTE = {"Dark Knight": (1, 25), "Bishop": (3, 20), "Corsair": (1, 10)}
INITIAL_HASTE = {"Buccaneer": (0, 15000, 15)}
DELAYED_BASIC = 810410
FINISHER = 810440
FINISHER_IDS = (810441, 810442)
FINISHER_STUN_CHANCE = .3
FINISHER_CHAIN = (1, 400, 700)  # every activation, child event, child duration
DASH_ARROWS = (807420, 808420)
SHIELD_WATCH = ("Paladin", "p3")
FINISHER_ROW = ("Shadower", "a3")
FOLLOW_ROW = ("Buccaneer", "a2_b")
REPEAT_ROW = ("FP Mage", "a2")
DASH_ROWS = {("Bow Master", "a1"), ("Marksman", "a1")}
CHANNEL_ROWS = {("Bow Master", "a3"), ("Wind Archer", "song")}
DOUBLE_ROW = ("Wind Archer", "pinpoint")
DISPELLER = "Shadower"
DISPEL_PROC = "810470"
