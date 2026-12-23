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
Bosses use their own creature and tier records. Shields are outside this estimate.

All 418 supported trials have 19 normal waves of three, one each second
starting at zero. Each wave has its own HP value. Positions use the existing
horizontal motion model, including expected stun pauses and different speeds.
Reaching the left boundary counts as an escape. The replay measures the
first 20 seconds, excluding hits at exactly 20 s. The boss spawns at 19 s.
A second result continues through the scheduled rotation, capped at 60 s.
Boss contacts start at the estimated in-range transition. If that transition
falls before 20 s, the first table also includes normal splash from those hits.

## Damage and positioning

1. Reuse the scored rotation's normal impact times and their damage weights.
   Divide each row's normal damage by the target multiplier originally
   charged and allocate it to impacts in proportion to their weights.
2. Re-sort living enemies by distance to the exit at each impact. Aim at
   the leader before boss contact. For symmetric areas, move into the pack
   while retaining the priority target. Base run speed is 2000 mm/s. Add
   unlocked sticky HeroSkill and HeroSkillMastery bonuses, with graph 22
   where present. Both shared haste skills grant 10% while their watched
   AttackSpeed operation is active. Assume casts without CanMoveWhileUse
   prevent walking until release. Replay scheduled dash displacement.
3. Apply the class target cap including mastery and target bonuses. Remove
   victims at zero HP. Resolve direct contacts in row order, followed by
   companion contacts and immediate triggered attacks. Exclude overkill.
4. Repeat with one extra basic target. Keep the schedule, stun estimates,
   MP and summon fixed. Recalculate generic Final Attack and Meteor chance
   from actual source contacts, including zero hits. Reserve expected
   cooldown mass at trigger time, even for a later projectile arrival.
   Storm Bringer, bat attacks and Triumph Feather get one correction pass
   using observed source counts. Same-frame repeated sources use their
   maximum count in that pass. Omen grants its own bats. Other linked
   effects, including poison chains, keep their original expected weights.
5. Give the boss first claim on a target slot. Face survivors if the boss
   remains in range. Use the normal-to-boss ledger multiplier ratio per
   target for splash in a known area. Unknown boss areas and companion
   boss hits receive no splash credit. Continue scheduled attacks after
   the boss dies where a normal equivalent exists. One escape fails the
   run. Continue counting potential damage after a miss for diagnosis.

## Rotation selection and limits

The production planner compares the polished candidate, its finalists
and the natural rotation with their post-hold potion choices. The quickest
projected full clear wins. If no plan clears, preserve the objective the
weighted winner already met. Among boss kills, prefer more normal kills,
then fewer escapes and greater normal HP removal. Among plans that kill
every normal, prefer greater boss HP removal. Otherwise retain the weighted
winner. Ties preserve the earlier candidate. This is a bounded comparison using
expected damage. A clear is not a probability or a guarantee. Candidate
generation, Total DPS and Stat Values still use the phase weight. The
+1 comparison holds the selected rotation fixed.

The engine retains unmapped projectile times, persistent field estimates,
boss-phase passive expectations and scheduled end. It does not recast after
a kill or extend the rotation to chase survivors. Walking uses the next
impact position, without vertical collision or pathfinding. Untimed damage,
individual debuff histories, shield overrides and companion support uplift
can change borderline results. The UI lists omitted normal rows. Asterisks
mark target-cap estimates without verified normal rectangles.

## Checks

Run `python3 tests/golden/test_rush_replay.py` for wave counts, target
selection, timing, class and companion checks. Run `python3 tests/benchmark_rush.py`
for the 418-stage comparison with the saved FP Mage fixture, no holds,
no potion search and a six-second summon. Use
`python3 tests/benchmark_rush.py --plan 32-2 39-2 40-2` to let the optimizer
select the rotation per stage. The two experiments answer different questions.

## Reproduction examples

Using the level 122 FP Mage fixture with level 5 Wind Archer and six extra
basic targets, the fixed rotation benchmark projects 200 clears at baseline
and 201 with another basic target. Eleven stages gain normal kills and
none lose them. These results are specific to this preset and schedule.

- 38-13 goes from 55 kills to 57 and clears at 30.855 s elapsed.
- 39-18 stays at 11 kills. Extra contacts still increase useful damage.
- With planning enabled, the fallback change raises normal kills at 39-2
  from 39 to 46 without losing the boss kill. The +1 replay defeats 48.
  At 40-2 both objectives are missed so the weighted plan remains.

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
Final server HP and rounding still need live verification.

For 20-2 the first wave uses creature 200010 and tier 10200026. Base 20
times 2214903909470 / 1000 gives 44298078189.4. The boss uses creature
200020 and tier 10200029, giving 332235586420.5. The generator matches
every RushDefence stage to one 19-second boss and nineteen normal waves.
All 418 conditions have Values [1] and TimeLimitMs [60000].
IncDefenceMissCount compares the incremented count with the positive
failure threshold at 0xb10150c–0xb101518. IsUserWin checks elimination
and remaining spawns at 0xb1016f0 and 0xb10170c. A projected boundary
crossing is still an estimate of the client's actual miss event.

## Runtime HP override audit

BattleCreature.get_TierIndex at 0xb1079f0 and get_TierRatioGroupName at
0xb107a7c prefer the last entry in their respective override lists. Empty
lists fall back to CampMonsterData fields at 0x14 and 0x18. RecalculateStat
calls the getters at 0xb5c495c and 0xb5c4994. An empty group name skips
the spawn-count lookup at 0xb5c49c4. BattleCreature.Init can add player
overrides for a nonzero tier or nonempty group at 0xb109cb4 and 0xb109ce4.
Other direct calls include BurningField spawn, SetMonsterTier.OnBegin,
elite gear spawns and SpawnCreatureByTarget.OnBegin for tier changes.

Regeneration checks all 8,360 RushDefence camp records against the actual
Dungeon.OverrideFamilyIndex → CampFamily.Monster selection. Families already
include the trial replacement. No selected monster has a TierRatioGroupName.
Boss extra skill 26 modifies DebuffResist only. No other active, passive
or dungeon skills appear on these rows. Neither DEFAULT nor any of the 28
selected DungeonBattleDefine codes sets MaxHpMultiplyRatio (getter
0xbf9f5c0). Both FixedStatByDungeonType rows refer to MapleBeach.
The generated HP table is unchanged. This establishes the client defaults.
A live BattlePlayer payload or runtime buff could still change them.

## TriggerTarget reservations

The Skill records for 44031, 54031, 114031 and 124031 specify OnAttack,
TriggerTarget, one target, 300 per thousand chance and 1000 ms cooldown.
Their GetDamageR queue delays are 800, 1000, 500 and 500 ms respectively.
Retain the source contacts through the delay. Assume rolls in lane priority
order. The first successful roll on zero-based victim j has probability
p × (1 − p)^j before the cooldown adjustment. A dead or escaped victim
loses its share. Expected damage still approximates discrete outcomes.

## Operation reservation and travel

The recovered OperationController.ReserveOperation takes a target list
index. At 0xb228148 it loads DelayMs and DistanceDelayMs together from
0x60 and 0x64. At 0xb228304 it calls MVector3.DistanceWithoutZ. The
multiply, signed division by 1000 and addition at 0xb22830c–0xb22832c
give the additional delay in milliseconds. GetDamageR.ProcessDamage
reads the reserved creature at 0xb349244 and checks IsDead at 0xb349254.
QueueDelayMs is separate. AddOperationToQueueInternal reads its two
elements from 0x58 at 0xb472cec–0xb472d10.

For mapped direct normal rows, reserve the living slots inside the
release rectangle. Use horizontal distance to each slot and keep fixed
delays. Equal arrival times share one group. Losing a target does not
transfer the hit. Generic on-hit rolls move with the arrivals. Damage
weights still use the original rotation clock. The replay cannot recover
a shot already discarded by the upstream phase or range filters. The
boss and companion clocks are unchanged.
