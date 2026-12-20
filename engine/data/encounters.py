"""Encounter constants that are data, not logic (``engine/common/content.py`` reads them).

``WALK_IN_S``: seconds the Breakthrough boss walks in after it appears (assumed 1 s, owner 2026-12-17; the real value is a row of ``MISSING_DATA.md``).  The Breakthrough
normal-monster phase is therefore the scheduled spawn plus the walk-in: 19 + 1 = 20 s, and the boss phase is the rest of the fight (19 s / 16.5 s from chapter 39).  Stuns
and every boss-only effect start at the end of the walk-in; it is NOT a user input any more (the old ``rush_walk`` field).
"""
WALK_IN_S = 1

# Balance/trials.csv and trial-spawns.csv: these KillAllEnemies maps each
# spawn one tagged boss at zero, matching Research/boss-stats.csv by ID.
SINGLE_BOSS_CLEAR = {ch: 10 for ch in (3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19)}

# Trial final_index for the 35 KillBoss maps.
KILL_BOSS_STAGE = {1: 4, 2: 8, 8: 10, 14: 10,
                   **{ch: 10 for ch in range(20, 29)},
                   **{ch: 15 for ch in range(29, 39)},
                   **{ch: 20 for ch in range(39, 51)}}

# StatGapValue, indexed by positive integer stat difference, in thousandths.
DEBUFF_AVOID = (
    0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 114,
    128, 141, 154, 167, 179, 191, 203, 214, 225, 236, 246, 256,
    266, 275, 284, 293, 302, 310, 318, 328, 337, 346, 355, 364,
    372, 380, 388, 396, 403, 412, 420, 428, 436, 444, 451, 458,
    465, 472, 479, 486, 493, 500, 507, 514, 520, 526, 532, 538,
    544, 550, 556, 562, 568, 574, 579, 584, 589, 594, 599, 604,
    608, 612, 616, 620, 624, 628, 632, 636, 639, 643, 647, 651,
    654, 657, 660, 663, 666, 669, 672, 675, 678, 681, 684, 687,
    690, 693, 696, 698, 700,
)

# StatGapValue, indexed by positive integer stat difference, in thousandths.
DEBUFF_DURATION_REDUCTION = (
    0, 100, 115, 130, 144, 158, 172, 186, 199, 212, 225, 237,
    249, 261, 273, 285, 296, 307, 318, 329, 340, 351, 362, 373,
    384, 395, 405, 415, 425, 435, 445, 454, 463, 472, 481, 490,
    498, 506, 514, 522, 530, 538, 546, 554, 562, 570, 577, 584,
    591, 598, 605, 612, 619, 626, 633, 640, 646, 652, 658, 664,
    670, 676, 682, 688, 694, 700, 705, 710, 715, 720, 725, 730,
    735, 740, 745, 750, 755, 760, 765, 770, 775, 779, 783, 787,
    791, 795, 799, 803, 807, 811, 815, 819, 823, 827, 831, 835,
    838, 841, 844, 847, 850,
)
