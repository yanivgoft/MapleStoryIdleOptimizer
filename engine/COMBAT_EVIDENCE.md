# Combat timing evidence

Addresses refer to the recovered ARM64 client build. Skill and projectile numbers identify decoded rows. Recheck both on updates. Scoring changes apply to Buffs first and Table order. Average retains the class estimates.

## Projectile motion and damage queues

ProjectileInfo updates position before checking ticks (0xba9f56c, 0xba9f698). MoveProjectilePosition (0xba9fd8c) reads the follow target and modified speed. ResetNextTickTimeMs (0xba9ec28) and UpdateProjectileTicked (0xbaa2ae4) handle the separate firing schedule and limits. The planner shows straight-line travel at base speed. Target movement, turns, hit areas and the tick schedule can change contact.

* Flame Haze 54040 sends the burn through moving projectile 54040 (1500 mm/s, 100 ms checks, lifetime 1900 ms). Stationary projectile 54041 fires burst 54042 once after 1900 ms. Score the latter delay from the animation event. Burn contact remains estimated.
* Poison Breath 52030 and Maelstrom 815430 attach stun to area damage. Neither uses projectile flight. Maelstrom has a 4500 ms campaign/trial branch and a 1500 ms fallback before resistance.
* AddOperationToQueueInternal (0xb472a00, reads at 0xb472cec and 0xb472cfc) uses QueueDelayMs[0] plus trunc(distance_mm × QueueDelayMs[1] / 1000) for a target with a nonzero second entry (0xb472dd8–0xb472e08). FiredFromProjectile selects the projectile position. At 2 m, 73041 adds 200 ms, 123042 totals 500 ms and 812362/812472 total 560 ms. These are child operations. Live gaps are unknown. DistanceDelayMs at offset 0x64 is a different field and remains unresolved.
* QueuedOperationQueue.UpdateTick (0xb46753c) scales elapsed time only for SyncQueueDelayBySkillSpeed (512 at 0xb467688). It fires when elapsed reaches delay (0xb467708–0xb467734). See common/impact.py for fixed delays. Divine Mark and Pinpoint Pierce delay only the second damage operation. Speed-synced queues, frame rounding and changes in flight remain estimates.

## Cancellation

CanCancelUsingSkillExt (0xbfb905c) checks the incoming flags, including the manual-use argument. UpdateManualSkill and UpdateReservedSkill call it at 0xb46a0f8 and 0xb46b2bc. UseSkillImmediately stops the current skill (0xb470db8). The end path calls End at 0xb4702c8.

Flag 8 occurs on 41040, 51040, 61040, 92030, 112020 and 122040, all excluded from auto use. Solluna Slash 164030 uses manual-only 0x200000. The manual preview assumes valid targeting, retains spent MP and cooldown, and drops unlaunched events from the interrupt onward. Exact same-frame ordering, queued damage cancellation and automatic decisions remain unverified.

## Conditional buffs and passives

Infinity 44050/54050/64050 starts 1500 ms after its event. The linked operation watches operation 1. ModStatOnTickBase.OnBegin (0xb351258) and OnTick (0xb351304) show a cap check, stat addition and increment (0xb351328–0xb351344). Model ten 1 s increments, first after a full interval. Magic Guard and Meditation/Bless use a 200 ms delay and level factors. The ally snapshot uses active values at summon. The observed four stuns support this scenario but cannot establish a universal snapshot rule.

TriggerSkill (0xb58cac4) compares current and next time (0xb58cc08), allowing equality. Condition and flag checks precede PollExt out of 1000 (0xb58cf2c). A failed roll skips use. Success records time before target lookup and TryUseSkill (0xb58cf34–0xb58cfd0). Failed targeting and failed use are unresolved.

Meteor 54031 excludes itself, rolls 300/1000 and has a 1000 ms cooldown. Passive 50235 enables operation 1. For funded candidate hits, success probability equals roll chance times the remaining probability of readiness. Successes within the preceding open second are mutually exclusive. The cooldown spans boss spawn. Damage waits another 1000 ms and assumes the original target leaves at the phase boundary. The trace reports expected landed procs per target scenario.

### Which hits qualify

BaseSkillDamageTrigger.InitDamageTrigger stores the damage flags at offset 0x60 (0xb58a354). TriggerSkill passes the receiving skill's flags from offset 0x68 (0xb58cea4, SkillData.get_TriggerFlag at 0xbfb551c). OnAttack.CheckSkillTriggerFlag (0xb58dc78) accepts ordinary damage at this gate. DamageFlag.Dot (1024) requires SkillTriggerFlag.CanTriggerOnDot (262144). Other conditions and cooldowns still apply.

Ignite 52060 requires fire, excludes 52061 and lacks CanTriggerOnDot. Its 500/1000 roll and 2500 ms cooldown remain rate-based. Meteor's passive 54031 deals Dot damage even though it is a single hit. Timed rotations therefore exclude it from Ignite. Direct Meteor Shower 54030 remains eligible. Average retains the workbook's extra rolls. Skills 52020 and 53031 explicitly allow Dot, subject to their own conditions.

GetDamageR.ProcessDamage (0xb349304–0xb349344) also sets DamageFlag.BaseAttack (128) for either a basic attack or SkillTriggerFlag.ReplaceBaseAttack (8192). This matters for 112030. DamageFlag.NoAttackTrigger uses the same number in a different enum. The damage pipeline tests that flag separately at 0xb5d6a38.

### Timed final attacks

All four records use OnAttack, TriggerTarget, a self-exclusion condition, a 300/1000 roll, a 1000 ms cooldown and Dot damage. None opts into Dot triggers. Each class uses its own target limits and funded event stream.

| Skill | ID | Delay after proc |
|---|---|---|
| Meteor | 54031 | 1000 ms |
| Blizzard | 44031 | 800 ms |
| Buccaneer Nautilus | 114031 | 500 ms |
| Corsair Nautilus | 124031 | 500 ms |

The planner reports expected landed hits. Breakthrough and Hero Dungeon separate waves from boss hits. Single-target and normal-only content display just the relevant scenario. Blackboot Bill 123020 now supplies Corsair events.

The candidate lists remain estimates. The model uses one opportunity per selected animation event per target, independent target rolls, and successful use on valid targets. It does not assume every displayed damage line triggers a roll. Summon attribution, repeated projectile contacts, simultaneous operations, target death during a queue and the full set of passive chains remain open. The Infinity snapshot and stun observations alone cannot resolve those questions.
