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
Boss contacts can start at the estimated in-range transition (the boss phase
of the damage model: the spawn plus his walk to the first basic reach). Whether
an impact then reaches him is decided by the replay's own positions (item 5):
the first contact is an outcome. If the transition falls before 20 s, the
first table also includes those hits on the survivors.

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
5. After the boss spawns the survivors stay the target (owner, 2026-12-24:
   one escape fails the run). Ordinary attacks keep aiming at the leader and
   moving as before the spawn, stepping into the pack for a two-sided area.
   The boss is one more unit of the line, ordered by position: an attack hits
   the first `cap` units whose place is inside its area, so he is hit when a
   known area covers him and his place in the line is within the cap. The
   normal-to-boss ledger multiplier ratio per target prices the normals' side
   of each boss-phase impact in the same units. An area that is not known hits
   the first `cap` normals and the boss only when no normal is ahead of him
   (marked * in the table). The hits that would have reached him earlier are
   lost: the first hit on the boss is an outcome of how fast the normals ahead
   of him die, not an estimate. Stun skills (the player's own, found through
   the engine's stun machinery, `timeline.stuns`) are the exception: the player
   appears at the boss, hits him and the nearest normals around him (the boss
   alone where the area is unknown) and is back at once - no walking, no travel
   time, the position before the jump is kept. The companion never walks: it
   hits the line, and the boss only when no normal is ahead of him; its contacts
   of the boss phase carry the damage per normal target and the boss damage of
   the same contact (the companion model's two branch ledgers). Continue
   scheduled attacks after the boss dies where a normal equivalent exists. One
   escape fails the run. Continue counting potential damage after a miss for
   diagnosis. Rows without any boss damage in the boss phase are not replayed
   after 20 s (as before). The full-rotation table shows the first hit on the
   boss and the boss hits by kind (stun skill / attacks / companion).

## Rotation selection and limits

The production planner compares the polished candidate, its finalists
and the natural rotation (the MP potion is the constant rule of `timeline.trigger_for`, the same for every candidate). The quickest
projected full clear wins; clears within 250 ms of the earliest one (`CLEAR_TIE_MS`,
owner 2026-12-24) are tied and the weighted objective decides among them
(a few milliseconds are noise in an expected-damage replay). If no plan clears, preserve the objective the
weighted winner already met. Among boss kills, prefer more normal kills,
then fewer escapes and greater normal HP removal. Among plans that kill
every normal, prefer greater boss HP removal. When neither goal is met, rank
the plans by the need-weighted goal progress `sum w_k min(1.2, p_k)` (below;
all plans equally far: the former order by kills, escapes and HP removed).
Otherwise retain the weighted winner. Ties preserve the earlier candidate.
This is a bounded comparison using expected damage. A clear is not a
probability or a guarantee. Candidate generation, the boss and
normal-monster DPS and Stat Values use the boss / normal weights of the
character: derived from the goal progress of its baseline (below), one pair
per character. The +1 comparison holds the selected rotation fixed.

### Goal progress and the weights

The two goals are clearing the pack (every normal dies before it reaches the
wall) and killing the boss. The progress of a goal is the share of the
baseline's own damage the replay needs to just reach it: `1 / m*`, where `m*`
is the smallest multiplier of that branch's damage (`simulate(scale=...)`,
applied where damage reaches a normal monster or the boss) at which the goal
is reached, found by bisection. It is a damage ratio, so it can exceed 100 %;
each goal is extended by 20 %, progress beyond 120 % counts nothing, and the
normal-monster weight is `(1.2 - p_n)+ / ((1.2 - p_n)+ + (1.2 - p_b)+)`, kept
within 2 % .. 98 % (both goals beyond 120 %: equal). The baseline is the plain
rotation of the character, built once (`engine/common/goals.py`); stages
without replay data and Average mode use equal weights.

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
for the 418-stage comparison with the saved FP Mage fixture, no holds
and a six-second summon. Use
`python3 tests/benchmark_rush.py --plan 32-2 39-2 40-2` to let the optimizer
select the rotation per stage. The two experiments answer different questions.

## Historical benchmark before timed Mist Eruption

Using the level 122 World Boss fixture with level 5 Wind Archer and six extra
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


## Mist Eruption in the Breakthrough replay

Use the saved FP Mage **Breakthrough** preset with level 4 Blaze Wizard
when checking the chapter 39 results. The historical benchmark above uses
a different preset. The two are not interchangeable.

### Game records and client checks

- HeroSkill 54020 unlocks at 103 and grants 54022. Its OnStart operation
  enables the disabled damage operation on 54021. The coefficient is
  30000 in tenths of a percent, scaled with graph 12. Mastery 50255 at
  level 122 adds 1000 per thousand to the skill damage multiplier.
- Poison Mist creates projectile 53020 with children 54020 and 54021.
  Mastery 50245 at level 118 enables the same parent on Flame Haze and
  raises all three instance limits to two. Anchor each field at the
  simulated caster position on creation. Each lives up to 20 seconds.
- The OnEnemyDie condition requires the victim inside an owned 53020.
  ExistCreatureInProjectileArea checks owner, projectile and area at
  0xb82a36c, 0xb82a3ec and 0xb82a43c. It does not require a killing
  blow by the player. Multiple deaths share one passive cooldown.
- FireProjectile.OnBegin passes count 1 and delay 100 ms to
  ReserveFireProjectile at 0xb348300. Default selection copies the
  matching owned projectiles at 0xb348578 and 0xb3485f4. Thus one death
  can fire both fields even when only one contains the dead monster.
- Child 54020 starts with two fires per instance. Mastery 50225 at level
  108 grants one more and lowers the shared cooldown from 4000 to 3000 ms.
  ApplyReduceCoolTime skips values below 4001 ms at 0xb45db38.
  UpdateProjectileTicked checks the fire limit at 0xbaa2cf4. An empty
  target list at 0xbaa3244 skips the success increment at 0xbaa36cc
  and ultimately the fire count increment at 0xbaa39c0.
- Child 54021 fires separately at 19.8 s if the field still exists.
  Both children select up to ten targets in a 2700 mm horizontal radius.
  Skill 54021 reserves 500 ms of delay. A target can leave the field after
  reservation. Dead and escaped targets lose the hit without replacement.

### Scope and validation

The replay substitutes this clock for both the normal aggregate and the
precomputed boss expiry samples. It uses the existing per-target skill
formula and the corresponding normal or boss buff weights at impact.
Stun, poison stack and secondary proc clocks remain upstream estimates.
The replay uses the lane priority rule for ties, ignores vertical separation
and treats simultaneous deaths as a single trigger opportunity. No planner
priority, the aggregate boss and normal-monster DPS or Stat Values formulas changed.

For a fixed-plan check, construct the model with the Breakthrough fixture,
change chapter_stage, and call rush_replay.report. Repeat with the same
model and a zero-valued pack_mist damage callback to isolate the effect
of the eruptions, keeping field placement and all casts identical.

| Stage | Final normal kills without eruption damage | With damage | Boss HP removed with damage |
| --- | ---: | ---: | ---: |
| 39-2 | 57 | 57 | 100% |
| 39-16 | 45 | 51 | 87.65% |
| 39-18 | 42 | 51 | 79.35% |
| 39-19 | 39 | 51 | 75.50% |

On 39-19 the opening 20 seconds include six damaging eruptions with 36
normal contacts and 18.92% of total normal HP removed by the skill.
These are replay estimates on the saved preset, not live observations.

## Chalice and companion inheritance

For timed Breakthrough stages with recovered lanes, the fifth normal death
activates Chalice after that frame. Its own killing hit receives no credit.
The 30 s window scales with Buff Duration Increase. Each subsequent normal
kill independently refreshes it with probability 0.02, including kills during
the guaranteed window. After expiry the expected active fraction is
1 − 0.98^n for n later kills still inside the window. No stacking.

The player uses the probability at each timed impact and the phase mean
for unscheduled rows. The companion keeps the expected value at summon,
even after expiry. Stun or support gains credited to the companion still
depend on the player's damage. The +1 replay builds its own death clock.
Other modes keep their existing kill-rate or phase estimates.

### Rush exit audit

In the recovered client, RushModeAiImpl.Update (0xaff3cc0) records the initial
position and blocks movement on the first update (0xaff3dd0). Subsequent updates
probe for a platform collision from current X minus direction X to current X
plus direction X / 5 (0xaff3e58). A wall flag at 0xaff3e68 leads to death and
RushDefence.IncDefenceMissCount at 0xaff3f14. This is a spatial check. The
planner duration by itself cannot establish whether an impact landed.

Motion.rush_exit_ms estimates the uninterrupted survivor's center crossing from
19 s, using the same expected movement as target(). Only stops that begin before
crossing extend the walk. Overlaps count once. Tick spacing, initial offset to
the first movement update, direction magnitude and collision probe distance
remain uncalibrated. Do not add a fixed grace period from one observed clear.

### Checking the FP Mage opener

Run `python3 tests/benchmark_rush_opener.py` for the constant potion rule and
the owner's six opening casts followed by normal priority. The benchmark
isolates movement latency. It does not search again or revise already priced
damage samples. The optimizer separately tries this sequence when available
and compares finalists again after the summon adjustments. No companion
casts are reordered. Other plans can still fill gaps with basics when a hold
sets an earliest start for a skill. A non-strict hold can be overrun by a
whole basic attack.

For the owner fixture the first Poison Breath starts at 1.630 s. The two
boss hits occur at 20.117 and 38.276 s. Blaze Wizard hits at 23.341 and
39.380 s. With the first three pauses the wall estimate is 39.33685 s.
An extra 43 ms of stationary time still falls short. At 44 ms the fourth
pause extends the crossing to 41.49585 s. This illustrates the sensitivity
of the result and does not establish the game's tick length. Both stages
still lose twelve normals in that experiment. Investigate field placement
and per-target poison history independently of the fourth stun.

### Tick ordering and the last projectile

BattleField.GetBattleTickMs (0xb8363dc) attempts a lookup before falling
back to BattleStaticData.get_BattleTickMs (0xafea54c). UpdateCreatures
(0xb837554) passes the supplied delta to BattleCreatureContainer. Neither
establishes a fixed 50 ms step for Breakthrough. Both visible paths in
UpdateTickInternal (0xb837910) call UpdatePlayers, UpdateCreatures and then
UpdateProjectiles in that order. If the wall check and a projectile impact
occur in those respective passes of one tick, the wall check runs first.
This does not establish which pass applies the BW stun or the tick phase.
The 44 ms result holds impact times fixed. Rounding just the wall clock
up to the next tick would not be a validated correction.

### Offline movement timing (supersedes the unknown default tick above)

BattleConstant..cctor loads four words at 0x243d400 into static offsets
0x38 to 0x44 (490, 25, 100, 3). CreateOfflineBattleSystemAsync reads
+0x3c at 0xc2b79dc and passes 25 ms as battleTickMs. UpdateBattleTickState
at 0xb8377f0 checks currentTimeMs modulo the 100 ms value at +0x40.
BattleCreature.UpdateTick calls AI on this gate (0xb10b44c) but calls
TransformController.UpdateTick with the incoming delta on both paths
(0xb10b49c and 0xb10b52c). MovingUpdateData stores it at +0x18.
UpdateByTargetPosition passes that value to TryWalkInternal at 0xbe6340c.
The latter multiplies direction by milliseconds and speed, then divides
twice by 1000 using signed integer division (0xbe65fb4 through 0xbe66020,
0xbeed150). With horizontal direction magnitude 1000 the default step
at 675 mm/s is 16 mm, yielding 640 mm/s over many steps.

RushClock assumes the first AI update coincides with spawn, no mode override,
flat movement, and the given stun intervals. It samples the pre-transform
position on AI checks. The default wall proxy is still the center. Use a
200 mm probe as a sensitivity case for direction magnitude 1000. Actual
Rush direction, same-tick status ordering and server overrides are unresolved.
