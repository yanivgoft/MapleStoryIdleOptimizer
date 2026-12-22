# Chapter Breakthrough normal waves

Open Scored rotation → Breakthrough for a timed stage in chapters 20–50.
The comparison holds the rotation constant and adds one basic attack target.
Look at escapes, kills and HP together. Damage spread across surviving enemies
can raise HP removed without finishing another enemy. Killing one earlier
can also change where the player stands for a later attack.

## Data and clock

Run `python3 data/porting/rush_hp.py <recovery-root>` to refresh the compact
table. The input joins the trial rows of Balance/monster-content.csv to
CreatureStat and MonsterTier. Estimated HP equals base MaxHp times the
tier ratio divided by 1000. This conversion still needs a live HP check.
Do not extrapolate it to boss health or shield expiry.

All 418 supported trials have 19 normal waves of three, one each second
starting at zero. Each wave has its own HP value. Positions use the existing
horizontal motion model, including expected stun pauses and different speeds.
Reaching the left boundary counts as an escape. The replay measures the
first 20 seconds, excluding hits at exactly 20 s. The boss spawns at 19 s.
Normal impacts stop at the engine's phase transition if that happens earlier
than the replay cutoff. Survivors continue moving until the cutoff.

## Damage and positioning

1. Reuse the scored rotation's normal impact times and their damage weights.
   Divide each row's normal damage by the target multiplier originally
   charged and allocate it to impacts in proportion to their weights.
2. Re-sort living enemies by distance to the exit at impact. The first
   eligible one receives priority. For a directional rectangle assume the
   player stands at the front facing incoming enemies. For a symmetric area
   move inside as far as useful while retaining the first target. At boss
   spawn stop repositioning for normal enemies. Keep the final origin for
   remaining normal rectangles. This is an ideal positioning assumption.
3. Apply the class target cap including mastery and target bonuses. Remove
   each victim immediately at zero HP. Same-time operations use damage row
   order, then companion contacts. Count only remaining HP as useful damage.
4. Repeat with one extra basic target. Do not change proc probabilities,
   stuns, MP, skill order or companion behavior between the two runs.

The replay is an estimate separate from Total DPS, the planner and Stat
Values. Damage fractions use the total starting HP of all 57 enemies.
Asterisked skills use target caps without verified rectangles. Persistent
effects approximate their coverage at impact. The engine still supplies
original projectile arrival times and expected chance damage. The model
does not simulate separate target debuffs, random rolls, physical walking
time, vertical hitboxes, or retarget every queued operation after a kill.
Companion basic, direct and periodic contacts use the selected summon.
Untimed companion procs and support uplift are excluded. Player damage
without a normal hit schedule is listed as omitted, including the FP Mage
kill-based Mist Eruption estimate. These limitations can bias clears in
either direction. Keep the phase weight until the boss and surviving
monsters are simulated together through the actual end of the encounter.

## Checks

Run `python3 tests/golden/test_rush_replay.py` for wave counts, target
selection, timing, class and companion checks. Run `python3 tests/benchmark_rush.py`
for the 418-stage comparison with the saved FP Mage fixture, no holds,
no potion search and a six-second summon. Use
`python3 tests/benchmark_rush.py --plan 32-2 39-2 40-2` to let the optimizer
select the rotation per stage. The two experiments answer different questions.
