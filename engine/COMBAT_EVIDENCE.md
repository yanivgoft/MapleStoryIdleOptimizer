# Combat timing evidence

Addresses refer to the recovered ARM64 client build. Skill and projectile numbers identify decoded rows. Recheck both on updates. Scoring changes apply to Buffs first and Table order. Average retains the class estimates.

## Projectile motion and damage queues

ProjectileInfo updates position before checking ticks (0xba9f56c, 0xba9f698). MoveProjectilePosition (0xba9fd8c) reads the follow target and modified speed. ResetNextTickTimeMs (0xba9ec28) and UpdateProjectileTicked (0xbaa2ae4) handle the separate firing schedule and limits. The planner shows straight-line travel at base speed. Target movement, turns, hit areas and the tick schedule can change contact.

* Flame Haze 54040 sends the burn through moving projectile 54040 (1500 mm/s, 100 ms checks, lifetime 1900 ms). Stationary projectile 54041 fires burst 54042 once after 1900 ms. Score the latter delay from the animation event. Burn contact remains estimated.
* Poison Breath 52030 and Maelstrom 815430 attach stun to area damage. Neither uses projectile flight. Maelstrom has a 4500 ms campaign/trial branch and a 1500 ms fallback before resistance.
* AddOperationToQueueInternal (0xb472a00, reads at 0xb472cec and 0xb472cfc) uses QueueDelayMs[0] plus trunc(distance_mm × QueueDelayMs[1] / 1000) for a target with a nonzero second entry (0xb472dd8–0xb472e08). FiredFromProjectile selects the projectile position. At 2 m, 73041 adds 200 ms, 123042 totals 500 ms and 812362/812472 total 560 ms. These are child operations. Live gaps are unknown. DistanceDelayMs at offset 0x64 belongs to the reservation path below.
* QueuedOperationQueue.UpdateTick (0xb46753c) scales elapsed time only for SyncQueueDelayBySkillSpeed (512 at 0xb467688). It fires when elapsed reaches delay (0xb467708–0xb467734). See common/impact.py for fixed delays. Divine Mark and Pinpoint Pierce delay only the second damage operation. The simulation uses millisecond boundaries. Frame rounding and movement during flight remain estimates.

### Reservations, speed and target lifetime

OperationController.ReserveOperation reads DelayMs and DistanceDelayMs together (0xb228148). It adds trunc(DistanceWithoutZ × DistanceDelayMs / 1000) at 0xb228304–0xb22832c. UpdateReservedOperations adds elapsed ticks unless solo time is frozen (0xb22750c–0xb227524). Brain Scrambler 124020 has a 500 ms reservation after its zero-time effect. The speed-sync flag governs the separate queue. The planner previews distance additions for 47 skill IDs. Scored runs apply the mapped direct operations in common/impact.py using estimated positions. Child operations with unknown projectile origins remain excluded.

For speed-synced queues GetSkillSpeed reads stat 11 (AttackSpeed), checking IgnoreSkillSpeed first (0xb467894–0xb4678f8). Puncture 14030 has 1000 ms of work, True Sight 163040 has 300 ms and Inferno Rise Lion 815420 has 200 ms. Timed player queues integrate across attack speed changes. True Sight's linked weakness starts on impact. Puncture's wound row moves with its parent but its individual ticks remain aggregated. Companion queues use estimated summon speed and assume no pending impact after despawn.

FireOperationToTarget reads CanUseToDeadTarget (2048 at 0xb463518) and passes it to FilterCreaturesByDead (0xb464e2c). That filter removes missing or expired targets regardless of the flag, and dead targets unless explicitly allowed (0xb5891e4–0xb589218). The optimizer assumes wave targets leave at boss spawn. It drops pending single-target Gungnir, Pinpoint Pierce and final attack hits there. Ground and self-centered attacks can still reach a new target. Individual deaths inside a phase are unknown.

## Cancellation

CanCancelUsingSkillExt (0xbfb905c) checks the incoming flags, including the manual-use argument. UpdateManualSkill and UpdateReservedSkill call it at 0xb46a0f8 and 0xb46b2bc. UseSkillImmediately stops the current skill (0xb470db8). The end path calls End at 0xb4702c8.

Flag 8 occurs on 41040, 51040, 61040, 92030, 112020 and 122040, all excluded from auto use. Solluna Slash 164030 uses manual-only 0x200000. The manual preview assumes valid targeting, retains spent MP and cooldown, and drops unlaunched events from the interrupt onward. Exact same-frame ordering, queued damage cancellation and automatic decisions remain unverified.

## Conditional buffs and passives

Infinity 44050/54050/64050 starts 1500 ms after its event. The linked operation watches operation 1. ModStatOnTickBase.OnBegin (0xb351258) and OnTick (0xb351304) show a cap check, stat addition and increment (0xb351328–0xb351344). Model ten 1 s increments, first after a full interval. Magic Guard and Meditation/Bless use a 200 ms delay and level factors. The ally snapshot uses active values at summon. The observed four stuns support this scenario but cannot establish a universal snapshot rule.

TriggerSkill (0xb58cac4) compares current and next time (0xb58cc08), allowing equality. Condition and flag checks precede PollExt out of 1000 (0xb58cf2c). A failed roll skips use. Success records time before target lookup and TryUseSkill (0xb58cf34–0xb58cfd0). Failed targeting and failed use are unresolved.

Meteor 54031 excludes itself, rolls 300/1000 and has a 1000 ms cooldown. Passive 50235 enables operation 1. For funded candidate hits, success probability equals roll chance times the remaining probability of readiness. Successes within the preceding open second are mutually exclusive. The cooldown spans boss spawn. Damage waits another 1000 ms and assumes the original target leaves at the phase boundary. The trace reports expected landed procs per target scenario.

### Which hits qualify

BaseSkillDamageTrigger.InitDamageTrigger stores the damage flags at offset 0x60 (0xb58a354). TriggerSkill passes the receiving skill's flags from offset 0x68 (0xb58cea4, SkillData.get_TriggerFlag at 0xbfb551c). OnAttack.CheckSkillTriggerFlag (0xb58dc78) accepts ordinary damage at this gate. DamageFlag.Dot (1024) requires SkillTriggerFlag.CanTriggerOnDot (262144). Other conditions and cooldowns still apply.

Ignite 52060 requires fire, excludes 52061 and lacks CanTriggerOnDot. Timed rotations evaluate the 500/1000 roll and 2500 ms cooldown on eligible impacts. Meteor's passive 54031 deals Dot damage even though it is a single hit. Timed rotations therefore exclude it from Ignite. Direct Meteor Shower 54030 remains eligible. Average retains the workbook's extra rolls. Skills 52020 and 53031 explicitly allow Dot, subject to their own conditions.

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

### Multi-hit operations and separate rolls

GetDamageR.ProcessDamage reads the line count at 0xb3492f4. The damage loop clamps it to at least one (0xb5d1dc4), passes the current index and count at 0xb5d4adc–0xb5d4b04, then increments and compares at 0xb5d4c2c. ApplyDamageTrigger reads SkillTriggerTypeAttribute.IsApplyOnce and skips subsequent hits when set (0x64f80c4–0x64f80cc, getter 0xbfb90f0). In the metadata for SkillTriggerType (type 4181) the third constructor argument is true for OnAttack and OnAttacked, false for OnDamage. A multi-line damage operation therefore does not roll OnAttack on every damage line.

* Majestic Presence 124090 rolls 25% with a 500 ms cooldown on base attacks, Brain Scrambler or Rapid Fire. The two Brain Scrambler lines share one opportunity. Rapid Fire supplies seven separate events. Majestic Presence and Nautilus track independent readiness. Majestic Presence's five-second Final Damage buff still uses average uptime.
* Octopunch 114020 has three immediate lines. A separate operation requires a boss and adds two lines after 200 ms. The timeline scores the second operation only when its original boss target is present and the hit fits. Assuming independent operations, Nautilus has a second opportunity if the first roll failed. At full readiness with no intervening hits this gives 0.30 + 0.70 × 0.30 = 0.51.

Candidate lists, independent per-target rolls and successful use on valid targets remain assumptions. Summon attribution, repeated projectile contacts, same-tick ordering and the full set of passive chains remain open. Default PvP uses the workbook estimate and has no finite timeline.

## FP Mage persistent effects in timed rotations

These rules apply to Buffs first and Table order. Average retains the workbook rates. Continue to interpret a hit as a modeled damage event. Multiple damage lines can share an event.

### Projectile lifetimes

ProjectileContainer.CreateProjectile calls GetMaxProjectileCountExt and TrimProjectileCountOfCreature at 0xba9b6b0 and 0xba9b6c8. The latter sorts at 0xba9bbe8 and removes from the front. The comparer at 0xba9d4cc compares the right and left RunningMs fields in that order (offset 0x148, getter 0xba9d65c). The oldest instance leaves first. The model assumes replacement precedes any tick at the exact same time.

* Poison Mist and Flame Haze fog use projectile 53020. Mastery 50215 halves both 800 ms intervals at level 104. Mastery 50245 enables the second source and raises the shared cap to two at level 118. Ground effects assume continued contact across the wave boundary.
* Child 54021 fires after 19.8 seconds. Skill 54022 enables the damage operation with a 500 ms reservation. The model assumes the reservation survives natural fog expiry if the target remains. A normal monster selected before boss spawn disappears at the transition. Kill-based eruptions from 54020 still use a normal-monster rate estimate. No enemy deaths are inferred from boss damage.
* Flame Haze 54041 burns for 10 seconds on normal monsters or 20 on bosses and ticks every 500 ms. Start time approximates contact with the source event. A burn ends when the target leaves. Ifrit fires every four seconds and queues damage for one second. Its pending attack assumes the original target must still exist.

### Expected rolls and stack damage

* Ignite 52060 places a wall for 20 seconds. Each wall ticks every second until expiry or a third newer wall arrives. The timeline propagates successful placement probabilities and then the conditional distribution of three subsequent placements. A failed roll leaves the next attack eligible. Fire basics, direct Meteor Shower, Flame Haze burst and Ifrit are candidates. The model assumes a wall remains in range across waves. Passive Meteor and burns cannot trigger this roll.
* Elemental Drain 52020 has a 50% OnHit roll on Poison damage and allows DoTs. It excludes itself and 53033. The simulation rolls on Breath, Mist, fog and timed eruptions. The state ArchMagePoison uses OverrideByFiredCreature with a five-stack cap. Skill 50145 unlocks an additional projectile at level 73. Every two seconds during Creeping Toxin it can seed three stacks with 53033 on an unpoisoned target.
* Each modeled target tracks stack count, expiry, next tick and source coefficient. Burning Magic and Fervent Drain use the expected product of their bonuses at each stack count. The calculation assumes a successful application refreshes the 20-second lifetime, preserves the one-second tick phase and replaces the damage coefficient. The source hit sees pre-application stacks. A new boss starts clean. Normal waves use one representative target, without tracking each monster's death.
* Skill 53031 listens for fire hits during a funded 15-second region. Skill 53032 requires own poison and applies a 2-second per-target lock. The timeline tracks poison presence jointly with that lock for fire basics, Meteor Shower, Flame Haze burst and burn, and Ifrit. Damage weighting uses the mean stack bonus at that instant. OnHit.CheckSkillTriggerFlag at 0xb58f7e8–0xb58f81c accepts Dot (1024) with CanTriggerOnDot (262144). Both Ignite 52061 and passive Meteor 54031 have Fire and Dot. Their arrival probabilities enter the same lock as direct hits. Timing treats marginal random arrivals as independent, so repeated ticks from a single wall can be correlated in game more strongly than in the projection. Simultaneous contacts can only trigger one activation. Feedback from Toxin into Ignite and secondary chains between monsters remain unresolved.

The planner shows expected stack ticks, wall ticks and toxin activations separately. These values are expectations over repeated rolls. The three probabilistic effects receive no retry adjustment. Target positioning, simultaneous event ordering and refresh clocks still require gameplay validation.

## Artifact timing audit

The [rank ledger](../data/artifact-ranks.csv) compares 356 coefficient values for 32 artifacts to the optimizer. Run `python3 data/porting/audit_artifacts.py PATH_TO_ROWS` with the decoded Artifact and Skill tables to regenerate it. Each record pins the equip rank, actual skill and operation. It covers selected numeric fields, including parameters inside conditional expressions. It does not verify runtime conditions, expression evaluation or every operation. The seven items outside this coefficient comparison are Pig's Ribbon, Mushmom's Cap, the three raid artifacts, Lunar Dew and Ancient Text Piece.

Timed player hits replace the following ledger averages. Rows without impact times, companion contributions and Average mode keep existing estimates.

| Item | Evidence | Timed model |
|---|---|---|
| Charm of the Undead | 9030100, timer 10 s, duration 5 s | Active from 10 to 15 s and every 10 s thereafter. The Attack adjustment accounts for other active Attack buffs. |
| Hexagon Necklace | 9040200, timer 20 s, duration 30 s | Apply the effective Damage increase at 20, 40 and 60 s, including time gained through stuns. Assume refresh carries stacks. Phase averages are removed once. |
| Candle | 9051700, OnWaveStart, linked operation watches parent | Final Damage for the first 40 s, additive Boss Damage from 20 until 40 s. Assume one wave. The boss bucket retains each skill's mastery and excludes Frozen Orb's single-target multiplier. |
| Rainbow-colored Snail Shell | 9040100, OnWaveStart, linked Critical Power | Apply both bonuses for the first 15 s before critical chance caps. |
| Ring of Cycles | 9052300–9052370, every 5 s, clear states before rechecking | No bonus until 5 s. Below 100% crit grants crit chance, 100% and above grants skill damage, and 110% and above also grants basic damage. The model retains the continuous excess-point calculation and 100-point cap. The expression’s internal rounding is unverified. Rainbow expires before the 15 s check by assumption. Other crit buffs use their existing estimates. |
| Icy Soul Rock | 9051200 and 9051201, all eight ranks | With finite MP, restore 1% of maximum MP every 2 s. Estimated average polls the actual balance every 200 ms. Each qualifying 50% or 75% threshold grants a separate 300 ms bonus. Manual bands override the critical bonuses. Without a balance the default stays at 1.5 bonuses. |

GetMotR.OnTick calls GetMpR.ProcessMana at 0xb349ae0. The ratio uses stat 6 (MaxMp), operation value 10 and divisor 1000 at 0xb349bd0–0xb349bf8. The downstream MpRecoverPower modifier (stat 37) is assumed neutral. The projection retains fractional MP. At equal times, natural recovery precedes the item tick, potion check and cast. The 200 ms poll uses the resulting balance. The planner's separate rotation preview does not include this recovery.

Outstanding checks include wave resets, buff-duration scaling on artifact timers, Ring of Cycles rounding and other class-specific crit buffs, exact shield depletion, companion cleanup ordering, enemy counts and HP-dependent effects. The [Peach audit](PEACH.md) covers retry policy and separate probabilistic effects.

### Flaming Lava and debuff eligibility

All eight ranks of skill 9051300 through 9051370 have three independent Final Damage operations. The ExpressionMacro definitions check the following conditions at damage time.

| Condition | Rank 0 | Rank 7 | Interaction with Peach |
|---|---:|---:|---|
| IfBuffExceptShield | 4% | 9.6% | Count tagged buffs after subtracting an active Shield. King Castle Golem retains one buff after either removal. |
| IfDebuff | 8% | 19.2% | Both Peach states count. The linked effect starts before damage and the ordinary roll follows the hit. |
| IfShield | 60% | 144% | Both Shield and ShieldNotBuff count. Only Shield is a Peach target. |

The damage stack rule compounds independent Final Damage modifiers. For example, a rank-zero hit against a target with all three conditions uses 1.04 × 1.08 × 1.60. The calculation removes the existing assumed debuff bonus from timed boss hits and evaluates the applicable factors, including the joint timing of Toughness and dispel. Other damage rows keep their class estimates.

* Chapter 31 uses 9107150 at 26 s after spawn, repeating every 25 s. Shield initially covers 10% of max HP. A successful dispel removes it before damage on that hit.
* Chapter 44 uses 9108740 at 29.3 s after spawn, repeating every 24 s. ShieldNotBuff covers 25% of max HP and survives the dispel. Its Attack Up can independently qualify.
* The Combat timeline field for boss shield lifetime accepts seconds until depletion in the absence of a dispel. Zero gives no shield damage bonus and preserves the long-lived chapter 31 Peach opportunity. A measured lifetime also limits that opportunity. This is a damage modifier estimate. The engine does not subtract shield HP or simulate time to kill.

Elemental Decrease 53060 starts at level 72, has a 25% roll per eligible direct attack and lasts seven seconds. Mastery 50165 doubles the trigger ratio at level 82. The FP Mage projection replaces its constant Weakness estimate at each timed hit. New targets start without the state. The same timer contributes to Ice Mage's Lava eligibility through 43060 and 40165. Venom 93060 and 103060 prevent reapplication for ten seconds. Their 50% chance rises to 60% at level 98.

Other modeled sources include Peach, Silver Pendant's 30-second healing reduction, own poison, direct Flame Haze burn, Puncture, Sudden Raid, timed Weakness effects and tracked stuns. The model approximates independent roll streams. Additional passive burns, other players' effects, untimed companion debuffs and failed applications can change the actual uptime. BossDown alone has no Debuff tag.

### Summon artifact timing

Shiny Watch equips separate skills on the leader and supporter. Skill 9052501 supplies the leader's Attack bonus. Supporter skill 9052500 activates 9052502, which grants one Final Damage stack every three seconds up to ten. Skill 9052504 mirrors the count for display. The existing compounded stack rule is retained. The engine now weights scheduled basic attacks, direct impacts and individual companion ticks by elapsed summon time. Effects without timestamps retain the window average. A delayed summon shifts the whole ramp.

Horn Flute 9051900 applies on summon. The Chapter Boss replacement clears the first state after 100 ms and supplies two stacks. The projection retains the previous doubled-value assumption there. Skill 9051901 checks for despawn every 200 ms. The clock is anchored at the summon and clips to encounter end. Player hits use that window. The companion's own Horn Flute calculation and summon candidate search still use their existing estimates. The exact order of snapshot, summon effects and same-frame attacks needs a live check.

## Movement and travel in scored rotations

Regenerate with `.venv/bin/python data/porting/movement.py <recovery-root>`. The generator joins Dungeon, the map camps, monster-content.csv, CreatureStat and MonsterTier. Tests in test_travel.py cross-check boss positions against all 554 rush keys and basic reach against all class kits.

* Breakthrough uses the nearest modeled normal wave and then the boss center from its 19 s spawn. Time in overlapping stun windows is counted once, assuming independent rolls. The existing phase split still determines when the boss becomes attackable. The wall clock and extension are unchanged.
* Static encounters use horizontal starting gaps. The player is assumed to follow within basic reach. Vertical gaps, terrain, player dashes, killed waves, collision radii and individual target selection are uncertain. A missing map leaves the old hit timing intact.
* The reservation multiplier samples distance at release. Pinpoint Pierce adds its second queue independently. A reserved normal hit cannot transfer to a new boss. Movement changes the damage clock, never the next cast or MP charge. Shadow Spark's explosion remains separate.
* Cosmic Matter 162030 homes at 12,000 mm/s. The model estimates first center contact and groups the blast with it. Flame Haze 54040 checks every 100 ms at 1,500 mm/s. Its burn starts at estimated overlap. Its stationary burst and mist have separate clocks. Both moving paths assume cast range at release. Rebounds, retargeting, terrain and projectile-origin child attacks need further measurements.

## World Boss main companion comparison

The player damage integral in world_boss.py uses the same per-hit results as Golem.score. Uniform damage rows contribute proportionally. The comparison uses this integral for the summon and the scheduled stat windows, including Heal and Holy Magic Shell. Each scheduled stat transition splits the player damage integral. Simultaneous effects are combined before multiplying by the damage inside that interval. Companion damage still uses averaged stat values. The quick comparison shares player holds and the potion threshold. Optimize each rotation runs the bounded planner independently for each owned candidate. Bishop gets a separate rotation replay. A manual summon takes precedence. Horn-dependent rotations keep the original summon in the equipped calculation.

Bishop's Big Bang 806410 fires damage on 500[1]. The 100 ms tick selects operations 2, 5 and 6. Passive 806480 applies critical power and speed to friend and self after 100 ms. The schedule uses the full HP assumption of +20% speed from companion level 3. The inherited snapshot stays separate. Heal 806420 checks HP of at least 30%. Shell 806430 also cleanses one condition. MP Boost 806460 restores 3% on a two-second timer and checks for 50% MP before granting five seconds of 8% final damage to the friend.

### Bishop replay

The first pass selects a summon with the ordinary player clock. A second pass pins that time and applies 806480 to casts starting from summon +100 ms until despawn. Speed uses the existing capped combination rule. It does not change cooldowns or rescale an animation already in progress. The player's MP, potion checks, skill funding, speed-synced queues and skill placement use the adjusted clock. The companion inherits the snapshot before its own haste starts. The ordinary basic-attack uplift approximation is disabled for Bishop during replay. Old Music Box can still test alternate summons.

806460 targets a single friend. Its Final Damage operation targets the parent, with no separate self operation. The timeline therefore assigns this buff to the player only. Each two-second pulse before despawn restores 3% of maximum MP before the threshold check and before a tied potion check. Successful pulses refresh one five-second window. Unlimited MP qualifies on every pulse. The last window can finish after despawn. Exact same-frame ordering and post-despawn persistence need live verification.

The ranking measures the extra player damage against a neutral rotation. The calculator's own companion DPS field excludes the casts and Final Damage now credited directly to the player. Compare total DPS with and without the companion to reproduce the ranking gain. The scored rotation displays the haste interval and successful MP checks.

### Night Lord

* Summon 809400 has separate coefficients of 800% and 2400% per line against normal targets and bosses respectively, four lines each. Previously the timeline inherited 300% and 900% from the workbook.
* Quadruple Throw 809430 has one GetDamageR operation with four lines, then three visual effects. Model one OnAttack opportunity and 130 ms per metre. Purge Area 809440 creates its 20-second touch projectile after 1200 ms. Its child 809441 applies 20% Weakness against bosses. Continuous contact is assumed.
* Sudden Raid 809420 applies a 15% boss Defence reduction for ten seconds. 809470 gains up to fifteen 1.5% Final Damage stacks. 809480 is a 35% boss-only OnAttack roll. The timeline counts direct attack operations, excluding repeat DoT, visual and passive chains. The number of rolls per multi-line operation remains an assumption.

### Dawn Warrior

* 816400 delays the player's ten-second Attack and Critical Power bonuses by 100 ms. 816420 uses 12,000 mm/s homing travel. World Boss passive 816460 rolls at basic activation and queues 816411 for 200 ms scaled by skill speed, followed by 80 ms per metre.
* For World Boss, 816430 uses the estimated HP at every 300 ms tick. 816440 checks below 50% at the initial mark. Operation 4 requires the mark five seconds later and starts the ten-second Weakness window. Effects are clipped at the summon boundary. 816481 starts on an eligible below-half hit and refreshes in ten-second windows. Damage weighting still uses estimated uptime.
* Stage 20 alone has InfiniteBossHp in Dungeon 3000. We assume it never crosses half. The infinity display supports this interpretation but does not expose the internal HpRatio. Finite stage HP uses CreatureStat 1008 and MonsterTier 3000001–3000020. Estimate the crossing from the player hit curve plus the companion's pre-execute contribution spread across the summon. If the boss stays above half, no execute bonuses are earned. Other modes retain the prior HP assumptions. This is a DPS comparison over the selected encounter duration, not a kill-time solver.

### Validation and remaining assumptions

Run `tests/golden/test_bishop_support.py` with the project interpreter. It compares equipping each of the three companions with the ranking across all sixteen player classes under common World Boss settings. Keep gear, stage, levels, MP and holds fixed when comparing game captures. Individual companion coordinates are unavailable, so travel uses the modeled player gap. Full HP, target contact, the trigger source set, and continuous coverage of the summon are assumptions. Average mode retains workbook rules. Timed World Boss uses 806470's 20% rolls, three-second cooldown and 150 ms per metre travel.

### Persistent Attack reads in the December 14 recovery

GetDotR.OnTick (0xb349444) passes Dot (0x400) to GetDamageR.ProcessDamage at 0xb349468. ProcessDamage retrieves FiredCreature at 0xb349298 and passes it to 0xb5cc8ec at 0xb349364. That routine reads its StatController at 0xb5ccac4 and queries Attack (7) at 0xb5ccd1c. This supports evaluating Attack at tick time. For a summoned creature that controller can itself hold inherited snapshot stats. This path does not establish whether every other modifier, child effect or coefficient is live.

The Flame Haze regression in test_companion_audit.py isolates an Attack window on one tick. Recheck these addresses against later clients before attributing changes to a patch.

## Section 3 timing audit

### Target selection and movement

* Companion distance reservations sample at release. Skill 814430 operations
  1 and 2 both specify 70 ms/m. Only operation 2 queues another 600 ms.
  Weakness has ParentOperationNo 2. Keep the original action even if the
  reserved hit expires. The phase boundary stands in for target loss
  (FireOperationToTarget at 0xb463518 and 0xb464e2c). Individual normal
  monster deaths are unknown.
* Projectile 162030 follows SkillTarget at 12000 mm/s with RetargetOnDead.
  UpdatePositionAndUseSkill checks death at 0xba9f49c and calls the closest
  target routine at 0xba9f4d0 and 0xba9f520. HasReachedBounceTarget measures
  magnitude without Z at 0xbaa14a4. The optimizer follows the selected wave
  until the phase change, then assumes the new target is on the same axis.
  The range cap, wave selection, continuous motion between stops and exact
  retarget instant are estimates. No new kill rate or pack size is assumed.

### Trigger clocks

* 12030 and 33070 use OnAttack. Linked Combo and Lord of Darkness use
  landed direct events, including the speed-adjusted 14030 queue. Rebuild
  opportunities after attaching movement. Extra multi-target rolls and
  passive chains remain unverified.
* 142050 uses OnActiveSkill, ratio 1000 and 2000 ms cooldown. Its self
  queue releases 142051 after 500 ms. 143040 substitutes 142052. Both use
  150 ms/m. Count volleys in expected_procs. Existing arrow count, double
  damage and repeated-hit estimates stay in the class ledger. Cast start
  approximates the activation frame and one gap represents the volley.
  Song arrows and Storm Bringer remain separate from these procs.

### Boss schedule and Old Music Box

* Regenerate engine/data/boss_cadence.py with data/porting/boss_cadence.py
  and the recovered outputs directory. Of 235 traversed skills, 11 had
  fixed DelayMs. Include both the queue and reservation. For 9106820 the
  300 ms reservation moves damage and attached Stun to 1600, 2300 and
  3300 ms relative to cast start. Projectile patterns retain first-tick
  contact estimates. Initial cooldown midpoint, dodging and positioning
  still need gameplay observations.
* Voluntary contacts initially optimize active time. Timeline then tests up to four skips for damage (see docs/combat/encounters.md). The summon search evaluates
  full builds and reserves two of twelve candidates for +1 and +2 seconds
  from the current winner if the box is active. This can displace late
  candidates. It respects manual pins and does not guarantee a global
  optimum. On the level 200 Hero / level 4 Blaze Wizard World Boss fixture
  with a zero-star box, 14.3 s beat 12.3 s by about 0.11% with the same
  attack holds. This is a simulation result for that fixture only.

Regression coverage lives in test_travel.py, test_companion_audit.py and
test_music_box.py under tests/golden.

### Storm Bringer

144040 rolls 500 per thousand on active skills, with a 25 s base cooldown
and a 15 s grant of 144041. The latter excludes itself, uses OnAttack,
300 per thousand before mastery, 500 ms cooldown and 90 ms/m. Each possible
storm start gets its own conditional attack sequence. The timeline uses
funded direct attacks, including both Pinpoint operations. Secondary passive
chains, independent rolls per normal target and the exact activation frame
remain uncertain. Separate storm windows assume the inner cooldown resets
on regrant. The Average model retains the steady-state rate.

## Passive timing checkpoint (a81b753)

* Bishop 63050 grants 63051 after 400 ms. Mastery 60155 adds 100/1000 to
  63051 at level 78. 60195 enables the separate 63052 volley at level 94.
  The 1 s TriumphFeather_Check is per target and caster. 60215 upgrades both
  line counts. Stable target slots approximate packs. See common/feather.py.
* 64010 only damages on tick 500[1]. 64031 queues 1000 ms with speed sync.
  Bahamut 64060 fires every 4 s and 64061 reserves 1500 ms. See test_travel.py.
* 70285 replaces 74020 with 74021 at level 134. Covering Fire 100[2] is a
  dash. Arrow Platter uses player distance as a turret position estimate.
  72030 permits the explicit 70275 Dot chain. See common/archer.py.
* TriggerSkill reads TriggerTimeMs[2] at 0xb58cd90 and checks the result at
  0xb58cdc0. 152080 starts immediately with 200 + 1000 ms grant delay.
  84050 has a 100 ms cooldown and 100 ms queue. 144020 launches 142052.
* Shadow Bat uses first contact for aggregate bounces. Venom assumes a
  preexisting state for Toxic Venom. 94070 and 104070 use 12 s cooldowns
  when an incoming schedule exists. 92041 consumes a timed mark per target.
  24070 counts basic activations. Attack speed scaling of its projectile is
  estimated. Bishop HP replay instructions are in docs/combat/replay.md.

### Six class rotation audit

The evidence here comes from the extracted Skill, SkillProjectile and State
tables and their operations. The optimizer schedules funded player casts in
milliseconds. Each candidate gets fresh state. The damage projection uses
the old per-second ledger as a unit conversion, then prices the landed
events inside the actual windows. Average mode keeps its workbook assumptions.
No new preset fields are needed.

#### Buccaneer

* 112030 checks BaseAttack. The cooldown starts at 7 seconds, with the
  existing mastery reductions at 78 and 118. 112031 leads to a delayed
  Burst or a 113051 Assault during mode from level 69.
* 113030 needs five SerpentStone stacks, consumes MP and clears them.
  110135 grants five on wave start at 68. We count the initial wave only.
  A qualifying basic builds one stone outside mode, two from 104.
  Each held stone grants 2% Final Damage. AssaultMode lasts 10 seconds,
  15 from 94, and lacks the State buff flag.
* 114080 lands 900 ms after Octopunch starts. 114090 checks mode on
  that attack. Creation follows 500 ms later, with a 1 second period
  and 5 second lifetime. The model includes the fifth tick, replaces
  an older projectile in the same slot and excludes hits at fight end.
  A capture would confirm the last tick and replacement behavior.
* The opening five stones make short fights diverge from Average.
  At level 94 the longer mode can also postpone the next rebuild.
  Check test_travel.py and test_pvp_timeline.py before changing either.

#### Hero

12030 rolls 400 per thousand per enemy attacked. 13050 adds 100 at 75.
14020 checks five stacks without spending them. Timeline schedules the
first eligible cast once the accumulated expected successes reach five.
The gate treats an attack as refreshing the ten-second window and uses
up to six targets in packs. Actual first passage varies with RNG, skill
target limits and misses. The existing averaged ramp still prices the
combo buffs, now with Timeline's corrected chance.

#### Dark Knight

32020 creates Beholder after 500 ms for 20 seconds. 33040 ticks every
second. 32030 and its 34061 replacement require a live projectile.
34062 needs BeholdersRevenge and sets an independent five-second off
state. We use eligible player attack events within the summon lifetime.
Secondary projectiles and the enhancement damage folded into the old
coefficients still need individual contact validation.

#### Shadower

103031 excludes Explosion and Blood Money and has a 100 ms lockout.
Chance rises from 50% to 75%. Each successful generation has a separate
50% chance to use 104052. For simultaneous targets we allow one success.
103030 checks positive Meso and clears it. Its target count uses Meso.
104051 uses one 3600% line with an 800 ms queue from activation.
100255 and 100295 change maximum targets, not the line count.
Timeline calculates a distribution for each spend and applies caps
before averaging. The cast gate uses one expected Meso. It groups
the clears at the spend and approximates packs with up to six targets.
Greed and Murderous Intent remain averaged.

#### Night Walker

131030 enables the mark rolls. 131031–131033 apply five-second marks
and a one-second periodic effect. Shadow Double 133020 copies basics
while the servant is active. Both use funded windows with buff duration.
Mark timing estimates capped independent applications on landed basic,
Spark and Stitch hits. The first tick phase, refreshes at the cap, enemy
turnover and clone travel require gameplay validation. Weaken still uses
average marked uptime.

#### Blaze Wizard

153043 and 153045 check boss presence. Use Lion before the modeled boss
boundary and Fox after it, keeping the shared cooldown group. PvP retains
the existing Fox convention. A spawn before the boss comes into range
may switch the spirit earlier in game.
154020 and 154025 use projectile intervals of 500 and 700 ms over
3 and 5 seconds before mastery. 154070 and 154075 queue 200 ms scaled
by skill speed. 154071 queues 154074 after 200, 300 and 400 ms on a
boss. The fourth mastery strike follows the same spacing by assumption.
Test the switch and the shared cooldown in test_class_clocks.py.

### Dawn Warrior timing audit

The extracted operations for 162020[1] put the start of Equinox Cycle
300 speed-scaled ms after its 400 ms animation event. Its base duration
is 15 seconds. Mastery 160105 adds 30% at level 54. The timeline applies
the regular buff duration increase after that mastery.

162021 checks for a basic attack and SM_SolunaTime on activation.
Operations 2, 4 and 6 have a 200 ms speed-scaled queue. Child damage
162022, 162023 and 162024 reserves 120, 100 and 80 ms per metre.
The latter two replace prior operations with passives 163070 and 164050.
The projection assumes activation at cast start and target selection at
child release. A projectile already in flight cannot transfer to the boss.

The HeroSkill export lists 162021 in ExtraSkillIndex for 162020 at level 45.
Celestial Vision 162010, 163010 and 164010 all carry ReplaceBaseAttack.
The Timeline scores arrivals from funded basic casts. The damage ledger
already includes both lines and the full Cycle multipliers. Average mode
still uses estimated uptime.

164030 requires SM_SolunaTime on the caster. At level 103 it joins the
scheduler with 120 base MP, a 200 ms damage event and a 600 ms animation.
Each cast must start during Cycle and respect its hold, MP and cooldown.
The cooldown falls from 11 to 7.7 seconds at 126 before gear reductions.
The state check applies at cast start. A hit can land after Cycle expires.
Remaining approximations include the exact timing of passive activation,
the range of moving targets and dash displacement.

### Sol Rush replacement and stun

The extracted client registers ChangeSkill on begin (0xb235328) and removes
it on end (0xb2353f0). UseSkillImmediately calls GetChangedSkillIndex at
0xb470a04 before looking up the replacement. Operation 162020[2] watches
the Cycle state from operation 1. Choose at activation even if the state
expires before damage. Keep one scheduler slot and cooldown group 163030.

| Active skill | Base damage | Target cap | Base stun |
| --- | --- | --- | --- |
| 163030 | 300% twice | 7 | 1 s |
| 163031 | 430% twice | 8 | 1.5 s |

Both have 55 base MP, a 100 ms hit and 600 ms animation before speed scaling.
Masteries 160135 and 160185 affect both variants. The latter changes 26 s
to 18.2 s at level 90. Call of Cygnus 164100[3,4] covers both forms.
Stun operation 3 targets the parent damage operation. Apply the content
factor once to its duration. At 40 Breakthrough resistance and zero ignore,
the remaining 47% yields 470 or 705 ms. Normal packs get the full duration
until the phase ends. Immune bosses retain their own KO schedule.

The ledger uses a single cast group and separate damage rows. The normal
and enhanced dash operations both move 2900 mm over 300 ms. The simulator
does not replay that displacement or determine whether a moving target
escaped the hit area. See test_travel.py for duration and resistance checks.

### Sol Rush displacement bounds

DashFromMyself.OnBegin (0xb342640) reads direction and position and
contains both linear collision adjustment (0xb343094) and same-platform
placement (0xb3431f4). Both Rush variants request 2900 mm over 300 ms.
Their ground operation requests SamePlatform. Their air operation does
not. The damage and dash are sibling operations on the same animation
event. The stun targets the damage operation's victims.

The available target-distance estimate is unsigned and capped at basic
reach (3500 or 4000 mm at the levels where Rush is available). It lacks
the player's platform, facing and exact position. Subtracting 2900 mm
would assume unobstructed motion and miss overshoots. Keep displacement
out of damage and stun timing until those inputs can be reconstructed.

### Buccaneer Sea Serpent’s Rage and Serpent Mark

Passive 114080 unlocks at 117. OnActiveSkill checks 114020 with a 1000/1000
chance. UseSkillImmediately dispatches triggers before AddSkillOperationToQueue
(0xb470f70, 0xb470fb4, 0xb470ff8). The model starts the passive at activation.
Operation 1 queues 400 ms without the speed-sync flag, then reserves damage
for 500 ms. A funded Octopunch creates one two-line hit with an eight-target
cap. The two additional boss-only Octopunch lines do not launch it again.
A target removed between release and contact loses the reserved hit.

Operation 2 targets operation 1's victims. State.json marks SerpentMark as
Debuff with one stack and Override. CalculateFinalDurationMs calls
CalcDurationWithStat at 0xb231514. That helper checks Buff at 0xb6ea20c
and Debuff at 0xb6ea26c, then evaluates the stat gap at 0xb6ea2a0.
Use five seconds before resistance. Breakthrough uses the modeled boss
gap, giving 2350 ms at zero ignore. The pack loses the mark on phase change.
The workbook retains historical buff-duration scaling for comparisons.

For timed player hits, replace the mean in the existing monster damage
bucket with the active value. Assume the applying hit precedes its mark.
Companion and averaged rows use mean coverage. Individual pack deaths and
hit ordering within one frame remain uncertain. Raging Serpent Assault
still uses average Assault Mode uptime. Projectile 114090 has a 500 ms
creation delay, a five-second lifetime and one-second ticks of 114091.
Its trigger requires both a Rage attack and active Assault Mode.
