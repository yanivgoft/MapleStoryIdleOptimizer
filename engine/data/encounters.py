"""Encounter constants that are data, not logic (``engine/common/content.py`` reads them).

``WALK_IN_S``: seconds the Breakthrough boss walks in after it appears (assumed 1 s, owner 2026-12-17; the real value is a row of ``MISSING_DATA.md``).  The Breakthrough
normal-monster phase is therefore the scheduled spawn plus the walk-in: 19 + 1 = 20 s, and the boss phase is the rest of the fight (19 s / 16.5 s from chapter 39).  Stuns
and every boss-only effect start at the end of the walk-in; it is NOT a user input any more (the old ``rush_walk`` field).
"""
WALK_IN_S = 1

# Trial final_index for the 35 KillBoss maps only. KillAllEnemies has its own
# spawn pattern and must not silently acquire boss-only scoring.
KILL_BOSS_STAGE = {1: 4, 2: 8, 8: 10, 14: 10,
                   **{ch: 10 for ch in range(20, 29)},
                   **{ch: 15 for ch in range(29, 39)},
                   **{ch: 20 for ch in range(39, 51)}}
