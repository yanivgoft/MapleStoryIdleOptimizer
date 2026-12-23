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

## Client evidence for base health and the loss condition

The recovered ARM64 client exposes the creature and tier fields at offsets
0x18 and 0x28 in StatCalculationInput (0xb59768c and 0xb59769c).
CalculateCreatureBaseStat loads them at 0xb5b3a60 and 0xb5b3a68 and passes
them as x3 and x5 at 0xb5b3b50 and 0xb5b3b58. The next helper forwards
them at 0xb5b4f28 and 0xb5b4f1c. In the helper at 0xb5b694c, the creature
stat and tier ratio dictionaries both use offset 0x18 (getters 0xbf9d698
and 0xbfaf8a4). StatData.GetPlus at 0xb5bab30 and 0xb5bb6e0 reads the
same stat key. The ordinary ratio path loads the tier value at 0xb5baaf4.
The product at 0xb5ba484 is divided at 0xb5ba488 by d8, loaded from
0x243b020 as a double equal to 1000. Overrides can replace the ratio.
This verifies the base arithmetic, not final server HP or rounding.

For 20-2 the first wave uses creature 200010 and tier 10200026. Base 20
times 2214903909470 / 1000 gives 44298078189.4. The boss uses creature
200020 and tier 10200029, giving 332235586420.5. The generator matches
every RushDefence stage to one 19-second boss and nineteen normal waves.
All 418 conditions have Values [1] and TimeLimitMs [60000].
IncDefenceMissCount compares the incremented count with the positive
failure threshold at 0xb10150c–0xb101518. IsUserWin checks elimination
and remaining spawns at 0xb1016f0 and 0xb10170c. A projected boundary
crossing is still an estimate of the client's actual miss event.
