"""Placeholder for the one stat the app cannot leave blank: Total MP.

The rotation pays for every cast with the character's MP pool, so the app always needs one (owner, 2026-12-17: "0 = unlimited MP" is dropped; the engine keeps 0 = unlimited only
for Average mode, goldens and tests).  ``DEFAULT_TOTAL_MP`` is the value the API / web use while the player has not typed theirs (and for an old profile / request that sent 0 or
nothing): it is just above the MP sweet spot (the least pool that lets every class cast its whole rotation) of every class at level 200 with no MP recovery - the largest, Bishop in
Chapter Hunt, is 24,250 - so the placeholder never starves a rotation and the result is the same as with plenty of MP.  The real typical Total MP by level is a ``MISSING_DATA.md``
row; replace this constant by a function of the level when it is known.
"""
DEFAULT_TOTAL_MP = 30000
MIN_TOTAL_MP = 1
