# Skill audit and regression guide

[Final decisions and validation for the eight-item audit](closure.md)

Run these from the repository root with the local decoded rows directory as ROWS.
The comparisons read the supplied tables and leave the checkout unchanged.

```sh
python3 data/porting/check_skill_models.py "$ROWS"
python3 data/porting/check_early_masteries.py "$ROWS"
python3 data/porting/skill_progression.py "$ROWS" --check
python3 tests/golden/test_combat_audit.py
python3 tests/golden/test_travel.py
python3 tests/golden/test_skill_progression.py
```

The reference set contains 216 scheduled player entries, seven extra forms,
one manual Blaze Wizard spirit selector, and 63 companion cast records across
16 classes. Compare the revision of the decoded rows before updating expectations.
A matching release list verifies the cast clock only. Target selection, rolls,
child operations and incoming enemy attacks need separate checks.

## Findings by class

| Class | Evidence and disposition |
| --- | --- |
| Hero | 13020 gains a fifth Beam Blade line at 94. 14030 uses a speed-synchronized queue. |
| Paladin | 22020 Close Combat could be scheduled with zero damage when the coarse model skipped it. The timeline now provides the missing cast basis. |
| Dark Knight | Compare 34020 and upgraded 34021 separately. Gungnir changes from 18000 × 2 to 9000 × 6. |
| Ice/Lightning | 44030 executes three waves of three lines. 44031 rolls on contacts with a shared 1 s lock and a separate 800 ms queue. See projectile table below. |
| Fire/Poison | 54030 has the same primary line structure as 44030. Companion 805430 has three delayed releases. Poison application and moving-target coverage remain estimates. |
| Bishop | 64010 uses only the 500 ms damage tick. Mastery 60255 enables 64020 op 3 per boss contact, with a 200 ms delay. The opposing player is excluded. |
| Bowmaster | 72020 damages at 600/700/800 ms. 74020 and 74021 use 20 and 35 releases. |
| Marksman | 82020 has the same three damaging releases. 84050 has a 100 ms lock for the eligible arrow attacks. |
| Night Lord | Triple Throw uses the scheduled burst fallback. 94070 has a 12 s lock even when only a contact rate is available. |
| Shadower | 104010 contacts 200 ms after release, including Venom listeners. 104070 shares the Night Lord lock rule. |
| Buccaneer | Keep the boss-only Octopunch follow-up separate at +200 ms. |
| Corsair | Swift Fire and Rapid Fire use three and seven events. 124090 selects basics, Brain Scrambler and Rapid Fire. Recoil Shot 122040 is manual-only and lacks a dedicated damage row. |
| Night Walker | Check projectile children for basic attacks. Parent rows alone omit their damage. |
| Wind Archer | 144020 emits 13 releases. 814440 is the companion channel. |
| Blaze Wizard | 153040 manually switches spirits. Compare Lion and Fox rows separately by target phase. |
| Dawn Warrior | 164040 op 3 requires stun immunity. Op 4 checks the mark 5 s after contact. Op 5 requires op 4 and level 138. The Breakthrough boss is stunnable. |

## Ice/Lightning projectile clocks

| Parent | Child | Interval | Lifetime | Queue after tick | Target cap |
| --- | --- | --- | --- | --- | --- |
| 43030 | 43031 | 2000 ms, 1400 at 104 | 10 s | 100 ms | 8 |
| 44020 | 44021 | 500 ms | 5 s | 0 | 10 |
| 44040 | 44041 | 500 ms, 300 at 126 | 6 s | 0 | 10 |
| 44060 | 44061 | 4000 ms, 2400 at 130 | 30 s | 1000 ms | 3, then 6 at 138 |

40215 and 40265 modify both tick fields proportionally. 40285 subtracts
200 ms directly. The number of lines per projectile does not multiply
Final Attack attempts. Trigger eligibility follows 44031's OnAttack condition.
Whether every child produces a qualifying notification still needs live validation.

## Limits

- The direct timing checks do not independently prove all 279 passive entries
  or 928 mastery records. The progression comparison checks requirements and
  references. The early mastery check tests 320 increments.
- Projectile motion, retargeting, enemy density and same-frame ordering affect
  actual contacts. In particular Frozen Orb uses a target-count approximation.
- Shadow Shifter uses observed plan contacts when available. With only a rate,
  successful arrivals are approximated by a Poisson process with a fixed lock.
- Impaling Rays uses the content immunity map. Weaken uptime remains averaged.
- Workbook compatibility preserves historical results. Native snapshots and
  production totals pin model output and are not independent evidence.

## Projectile mastery and timing follow-up

The table checker scans HeroSkillMastery for TickTimeMs operations. It compares
both indexed values to the resolved World Boss clock one level below and at
unlock. All 13 projectiles across nine classes matched. Dark Omen uses its bat
clock. A matching interval alone cannot establish the first hit or target choice.

### Corsair

- Siege Bomber 123030 at level 68 gains a one-time 15 s cooldown reduction
  queued at 700 ms. With a 22 s cooldown the second cast can start at 7 s.
  Two turrets may overlap. Later casts use the regular cooldown.
- Scurvy Summons 122031 first hits after 700 ms startup, one interval and
  500 ms delay. All Aboard 123041 uses 800 ms, one interval and 600 ms.
  At level 94 their intervals change from 1500 to 1050 ms and 2000 to
  1400 ms respectively. Level 104 enables buff duration scaling.
- The All Aboard delay combines a 400 ms queue and a 200 ms child delay.
  The second queue parameter adds 50 ms per metre, truncated to whole
  milliseconds at fire time (AddOperationToQueueInternal 0xb472dd8).
  Moving fields approximate the crew gap with player distance. With no
  motion track the model keeps the minimum delay.
  Nautilus Final Attack 124031 includes deployment contacts because the
  attack filter excludes only itself. Confirm those triggers in gameplay.

### Dawn Warrior

Cosmic Shower 163020 fires at intervals of 300 ms, falling to 200 ms at
level 104. A complete 15 s field has 50 or 75 pulses. The timeline scores
each pulse through the fight cutoff and resets consecutive target penalties
when the field is replaced or the boss phase starts. Repeated hits lose 20%
per step up to four steps. Against packs, the model assumes every eligible
enemy is equally likely on each draw. Actual target positions can change
that probability.

### Nautilus Final Attack on both pirates

HeroSkillMastery enables damage operation 1 on 114031 and 124031 at level
113. At level 126 each receives its own GiveDamagePower1 +500 (50%),
separate from 114030 and 124030. The 30% trigger chance, one-second
cooldown and 500 ms hit delay stay unchanged. Workbook compatibility
retains the old payoff. The regression test removes the passive mastery
alone at fixed levels 125 and 126 to isolate the multiplier.

In default level-150 World Boss timelines with no holds and sweet spot
search disabled, enabling just this mastery raised total DPS by 1.22%
for Buccaneer and 1.53% for Corsair. These are model comparisons for
those profiles, not measured gameplay gains.

### Passive damage mastery coverage

The decoded-table checker scans GiveDamagePower1 operations targeting
passive or triggered skills. Excluding four early basic attack IDs, the
current tables have 26 distinct recipients. The checker compares each
schedule and temporarily removes each bonus in a level-150 World Boss
timeline. All 26 removals lowered total DPS. This detects unused data.
Shared bonuses can affect multiple rows, so the check cannot establish
individual proc rates or target eligibility.

- FP Mage 54031 gains 50% at 134 alongside 54030. The regression checks
  the passive payoff at 133 and 134 independently of the burst row.
- Marksman 84021 and 84022 both receive 50% at 108. UsePassiveSkill
  enables 84022 at 134. Its conditional damage is timed separately
  as described below.
- Bowmaster 72070 uses DAMAGE_SKILLS for its payoff. Changing the
  similarly named helper alone has no effect on total damage.

### Trigger eligibility and delayed deployments

- OnAttack.CheckSkillTriggerFlag at 0xb58dc78 checks the damage flag of
  the source. A repeating attack can still be ordinary damage. Ifrit
  54061 deals ordinary damage after a 1000 ms queue. Meteor 54031 rolls
  on those arrivals with the same cooldown as direct attacks. Its own
  damage carries Dot. The poison and scored clocks use the same source
  list. Average includes Ifrit ticks, with historical rates retained for workbook checks. Trigger dispatch
  from owned summons is inferred from the client flags, not a live trace.
- Broadside 124050 starts at its animation event. A 3000 ms queue and
  800 ms ship tick precede turret placement. Child projectile 124051 adds
  500 ms to the initial burst. The turret fires every 2000 ms. Before 118
  its damage waits 400 ms. From 118 the upgraded shots wait 500 ms in the
  queue plus a 500 ms reservation. First contacts therefore occur 4300 ms
  (burst), 6200 or 6800 ms (turret) after the event. Both can roll Nautilus.
  At 138 Setup enables a second ship and reduces the first cooldown by
  15000 ms after 700 ms. Concurrent ships use the oldest-instance
  replacement approximation. Each bombardment volley counts as one
  attack per target. AddSkillOperationToQueue reads FireRatio at 0xb472564,
  accumulates enabled weights at 0xb472610, draws once at 0xb472694 and
  appends the first matching entry at 0xb472700. For 124055 and 124057
  the three equal-weight operations are identical. One deals three lines
  to up to eight targets. The other two do not fire.

### Snipe mark order

The enhanced Snipe operation 84021[1] deals the primary damage. Child
84021[2] sets Sniping when absent. The passive 84022 checks for an
existing mark during OnAttack. It queues damage for 600 ms and then
clears the mark. Bolt Surplus 84050 accepts 84020 and 84021 but not
84022. The added hit must not create a second Bolt Surplus roll.

- OperationController.BeginOperation calls OperationInfo.Begin at
  0xb228f5c before BeginChildOperation at 0xb228f70.
- GetDamageR.ProcessDamage calls into the damage pipeline at 0xb349364.
  The call path through 0xb5cc8ec, 0xb5cd454, 0xb5d1584 and 0xb5d63e0
  reaches ApplyDamageTrigger at 0xb5d99c4. The generic argument at
  0xd0011e0 resolves to method specification 438683, OnAttack.
- TriggerExt routes to SkillTriggerManager.TriggerSkill. It reads
  TriggerCondition at offset 0x50 (0xb58ce00, getter 0xbfb54ec) and
  evaluates it at 0xb58ce3c before TryUseSkill at 0xb58cfd0.

This supports a follow-up on every second landed shot against a surviving
target. The timeline tracks marks by the motion model's selected target,
or one persistent target per phase without tracks. It checks survival,
phase boundaries and fight end. The Breakthrough HP replay replaces predicted follow-ups with a mark
per actual victim, including a separate boss mark. Killing the reserved
victim wastes the delayed hit. A shifted arrival still uses the original
forecast's relative buff weight, with Chalice applied at actual contact. Average mode uses half a follow-up per
shot. Workbook compatibility preserves its historical full follow-up.

### Quickdraw and cooldown timing

At level 125, ExtraSkillIndex 124071 counts Easton activations (124010).
Every third cast selects 124072 or 124073 with equal weights and clears
the counter. The selected skill reduces Brain Scrambler or Rapid Fire by
1500 ms. If the chosen skill is ready, its alternative receives the
reduction instead. No unused reduction carries to the next cooldown.

The timeline uses the cast start for OnActiveSkill and averages the two
possible ready times after clipping each reduction. For example, with
400 ms and 5000 ms remaining, the expected remaining cooldowns are
200 ms and 4250 ms. This deterministic schedule approximates random
rotations. It does not predict the average DPS across all possible cast
orders. UseSkillImmediately dispatches the active trigger at 0xb470f70
before AddSkillOperationToQueue at 0xb470ff8. The third Easton activation
grants QuickDraw_FusilladeBuff, selecting the 5800 coefficient instead of
2900. The timed model weights releases 1, 1, 2, removing the ledger's
4/3 average first. A lost target consumes a release. Average mode keeps
the long-run multiplier.

### Breakthrough thief passives

The HP replay uses actual contacts from the timed source list, including
after boss spawn. Replays with an extra basic target recalculate these
contacts. Each simulation starts with fresh state. A surviving monster
keeps its poison. The boss has a separate slot and joins the mark draw
when in range. The replay removes the aggregate passive samples before
applying victim-specific damage. The ordinary DPS ledger still uses
aggregate models.

- Night Lord 93060 and Shadower 103060 apply Venom for 10 seconds with
  one tick per second. Application rises from 50% to 60% at level 98.
  For each monster the replay sums the probabilities of unexpired
  applications. Each contact adds its chance times the remaining
  unpoisoned probability. A tick is reserved for its original victim.
- Toxic Venom 94080 and 104080 roll at 20% against the probability the
  victim was poisoned before that contact. The precise same-hit order of
  the two passives remains an assumption. Periodic damage with the Dot
  flag does not create another attempt.
- At level 82 operation 2 grants 15 percentage points of Weakness and
  watches operation 1. For ordinary normal hits the replay removes the
  unearned portion from the existing additive damage bucket. Poison and
  Toxic Venom hits already require the effect. This is expected damage,
  not a simulation of correlated random kill times.
- Assassin's Mark 92040 samples up to seven live targets within 4000 mm,
  rising to ten through 94050 at level 107. The period and duration drop
  from 2500 to 2000 ms at level 138. Each eligible monster receives the
  marginal probability of being selected, consumed by its first eligible
  contact. A replacement monster does not inherit a mark. The replay
  estimates player position at the timer from the same walking model
  as attacks. Secondary passive chains are not recursively expanded.


### Shadower Assassinate

104020 grants one Assassination stack after a 100 ms reservation. Its
NextSkillIndex points to 104021, whose condition requires more than one
stack. The finisher clears the counter. StopUsingSkillInfo calls
UseNextSkill at 0xb4703d8. Both child skills have a 400 ms hit event,
700 ms duration and no MP cost. The timeline counts them as a second
event and animation on every second funded cast. The parent cooldown
still starts at the first animation. A fight ending during the second
animation can lose the extra hit.

At 108, the enabled switch to 104022 consumes Bloody_Assassination on
the finisher and doubles its one line from 300% to 600% before growth.
104051 grants the charge on a Meso Explosion with Bloody Pocket.
The model uses the probability of at least one eligible spend since the
previous finisher. Pocket production still estimates eligible contacts
and pack sizes. A failed acquisition or interrupted chain is not modeled.
At 134 all three damage operations get their own 50% multiplier.
Average mode uses half a finisher per cast and retains the existing
estimate of Bloody uptime. Workbook compatibility keeps historical values.

### Meso generation and Bloody Pocket

Skill 103031 listens for OnAttack and excludes Meso Explosion (103030)
and Blood Money (104051). Its 100 ms cooldown is shared across victims.
SkillTriggerManager.TriggerSkill calls PollExt at 0xb58cf2c. The failure
branch at 0xb58cf30 exits before TryUseSkill at 0xb58cfd0. A failed roll
therefore does not prevent another enemy or a later impact from rolling.
Ordinary direct damage and Dark Flare impacts are included. Damage lines
on the same victim do not add rolls. Sudden Raid's damage over time is
excluded.

For n simultaneous enemies hit when ready, Meso success probability is
1 − (1 − p)^n. The base p is 50%, raised to 75% by 103080 at level 75.
Skill 104050 enables operation 3 at 107. Its 500 per thousand FireChance
invokes 104052 once per successful generation. Against three enemies at
107+, one ready hit therefore gives a 98.4375% Meso chance and a
49.21875% Bloody Pocket chance. These probabilities are conditional on
the attack reaching all three enemies and the lock being clear.

The model keeps the probability of each possible stack count and next
ready time. The caps from State are ten and five. At 122 and 138 each
Bloody Pocket can hit two and three enemies respectively. Blood Money
queues damage 800 ms after activation. The replay prices each enemy in
priority order by the chance that the stack count reaches that slot.
This includes surviving monsters ahead of the boss. Assassinate's
enhancement uses the probability of at least one successful Bloody spend
since the previous finisher. Unspent stacks cannot enhance it.

The scheduler uses skill caps, basic target increases and a threshold of
one expected Meso. The Breakthrough replay reuses that cast plan and
recalculates the probabilities from landed contacts for each target-count
scenario. It does not reschedule an attempted spend if the realized stack
count would be zero. Greed uptime and Average mode remain rate estimates.

#### Meso Explosion selection and consumption

Skill 103030 uses Meso count for both eligibility and TargetCount.
FindSkillTargetCreatures reads the expression at 0xb587e3c and applies
modifiers at 0xb587e58. UseSkillImmediately stores targets at 0xb470e78
before Begin. FireSkill skips reselection at 0xb592c80 because neither
RetargetOnFire nor RetargetOnDead is set (offsets 0x118 and 0x119).
Replay reserves each victim's probability at activation, using the
existing leader-first positioning assumption. Victims that die or escape
lose their share. A boss that spawns during windup cannot inherit it.
Blood Money retains its separate impact-time area selection.

UpdateTargetVality also bypasses reselection with both flags absent
(0xb59272c–0xb592730 and 0xb5927c0–0xb5927c8). Its later all-dead check
requires a nonzero +0xe0 marker. UpdateFireSkill stores zero there for
the final event (0xb592198 and 0xb5921d4–0xb5921e4). ReserveOperation
rejects expired recipients at 0xb228088 and dead ones without flag 2048
at 0xb2280c8–0xb2280f4. The damage operation has no independent area or
dead-target flag. Keeping a living target after it walks out of range is
inferred from the retained list and absence of a second skill range check.
The model has no separate invulnerability or despawn transition.

UpdateFireSkill dispatches the animation event at 0xb5921e8. The base
offset is 600 ms, scaled by cast speed. Operation 2 clears Meso on self.
With no queue delay or reservation delay the client takes the immediate
branches at 0xb462aa8 and 0xb228448. Windup gains cannot add victims and
are cleared at fire. They can still generate Bloody Pocket and block
another roll for 100 ms.

Both paths in BattleField.UpdateTickInternal update creatures before
projectiles (0xb8379f8 and 0xb837b40). Within a creature, skills precede
reserved operations and state updates (0xb10b47c, 0xb10b5f8, 0xb10b614).
The skill controller processes the current cast before the operation
queue (0xb469c70 and 0xb469c84). Dark Flare creates projectile 103040.
A Flare contact on the selection tick therefore misses selection, while
one on the clear tick survives. The model counts contacts from the prior
fire inclusive to the next activation exclusive. It uses millisecond
timestamps and does not reconstruct client frame rounding or ordering
between different creatures.

#### Blood Money timing

Skill 104051 checks for Bloody Pocket at Meso Explosion activation. Only
branches with at least one stack trigger the attack and arm the finisher.
Operation 1 queues damage for 800 ms. In the inspected client,
QueuedOperationQueue.UpdateTick (0xb467734) dispatches FireOperationToTarget,
which calls GetMaxHitCount (0xb463580) and CalculateExt (0xb458d14).
This supports reading the stack expression when the attack fires.
Operation 2 delays ClearState by 900 ms. ReserveOperation reads the delay
at 0xb228148 and ClearState.OnBegin calls StateController.ClearState at
0xb235770.

A stack gained 500 ms after activation can increase the victim count of
an already triggered attack. A stack gained at 850 ms misses the hit and
is cleared at 900 ms. If the attack never triggered, both stacks survive
for the next spend. The model carries the Meso lock across the clear and
processes scheduled events before contacts at the same timestamp. That
tie order is a simulation convention pending frame-level verification.

#### Offline firing threshold

The 25 ms movement step and 100 ms creature gate are distinct (see
[offline movement](breakthrough.md)). NeedUpdateBattleTick reads +0x170
at 0xb833c18. BattleCreature.UpdateTick reads the same flag at 0xb10b430
and bypasses AI and skill work at 0xb10b44c when false. On the ordinary
path the skill delta at 0xb10b474 comes from the 100 ms constant loaded
at 0xb10b420. The operation and state updates share the gate at 0xb10b5c0.

UsingSkillInfo.Begin checks time zero (0xb591d74). UpdateUsingSkill
converts the delta to double, applies current skill speed and advances
the cast (0xb46bb50–0xb46bb98). Elapsed animation time is accumulated
at 0xb592520. UpdateFireSkill compares each integer threshold against
that double at 0xb5921c4 and fires on equality or overshoot. The integer
conversion at 0xb592540 is later and does not round the firing test.

#### First credit and completion

For a successful ordinary reservation, manual and basic selection run
before UpdateReservedSkill (0xb469c4c–0xb469c64). It calls
UseSkillImmediately at 0xb46b558 or 0xb46b74c. Begin checks zero and
the current cast is installed at controller +0x68 (0xb470ee0).
UpdateUsingSkill follows at 0xb469c70 and reads that very slot at
0xb46b988. It receives the same 100 ms delta, with no start-frame
subtraction. This assumes an active, unfrozen creature and a valid cast.

A successful NextSkillIndex child is different. The completion path
calls StopUsingSkillInfo at 0xb46bbb0, then returns without another
UpdateUsingSkill. Stop can call UseNextSkill (0xb4703d8) which tries
the child immediately. Its zero event can fire on Begin but its first
positive increment is on the following update. Assassinate 104020
and its conditional 104021 finisher are an example.

Run `python3 data/porting/probe_skill_ticks.py` for relative times. A
fresh Meso Explosion at constant 1.573x reaches 600 on update four
(+300 ms), completes 1000 on update seven (+600 ms), and frees the next
ordinary reservation at +700 ms. Completion and next availability must
stay separate. These offsets start at successful activation, not at a
button press or the beginning of the encounter.

#### Animation carryover

On normal completion, UpdateTick subtracts the effective animation
duration from accumulated double progress (0xb5925a4–0xb5925e0).
End clamps that excess to [0, duration] and stores it at +0xd0
(0xb592274, 0xb5922e4–0xb592304). The ordinary completion call sets
isCancel to false at 0xb46bba8. StopUsingSkillInfo takes the branch at
0xb4701d4 and saves the excess under get_SkillIndex at 0xb470210–220.
Cancellation skips that write. The later End(0) does not overwrite it.

SetSkillOverlappedTimeMs and GetSkillOverlappedTimeMs access the same
controller dictionary at +0xd8 (0xb4734dc and 0xb471d74). A missing
key returns zero. UseSkillImmediately resolves a changed skill index
before lookup (0xb470a04–0xb470a50, 0xb470e10), passes the value to
Begin (0xb470eb4–0xb470ec4), which seeds +0xc8 at 0xb591cec. Begin
checks only zero-time events. Positive thresholds use the seeded progress
on the first update. No cooldown-based reset was found in this path.

This is animation progress, independent of the speed on the next cast.
Carry belongs to one creature and one resolved skill ID. Even a linked
finisher uses its own balance. At constant 1.573x the first four uses of
103030 fire at +300, +300, +300 and +200 ms. Their animation slots occupy
700, 600, 700 and 600 ms respectively, excluding cooldown wait. The
fourth use starts with 146 ms of credit. This does not shorten cooldowns.

The probe models completed casts. Production still uses continuous
timing. Moving a hit to an earlier tick alone would leave the cast lock,
buff edges, movement, MP, cooldown eligibility and projectile clock on
inconsistent schedules. Live mode overrides, interruptions and the
initial encounter phase are outside this probe.

#### Ordering within a creature update

BattleCreatureContainer.Add branches on IsNonInteractable (+0x178 at
0xb107bdc and 0xb10eaf8). Ordinary creatures enter the shared collection
at 0xb10eb38. GetCreatures returns its value list (+0x20 at 0xb10f890).
SnapshotDictionary.AddOrUpdate appends new entries at the old count
(0x898323c–0x898325c). TryRemove removes the key and value by index
(0x898361c and 0x8983638), then repairs indices from that slot forward
(0x8983658–0x8983674). The key removal shifts the tail at 0x836b068.

UpdateCreatures starts at index zero, calls UpdateTick, then increments
(0xb10ffec, 0xb1100b0, 0xb1100b4). Non-interactable creatures run in a
later pass at 0xb110134. Removal of expired creatures follows both passes.
For ordinary new entries this supports registration order. If the player
was registered before a wave monster, the player's skill sees that
monster before its movement update. An earlier registered monster can
already have moved. This is separate from the order used to select
victims. Replay does not know live registration or re-registration order,
so no global player-first or boss-first rule is applied.

#### Linked action coverage

The decoded kit check covers 16 player and 16 companion kits. It exercises
four completed uses at effective 1.0x and 1.573x for each distinct action
with an explicit duration (209 player, 63 companion). These are synthetic
threshold checks. They do not establish which speeds each class can reach.

The direct NextSkillIndex links are player 104020 to 104021 and companion
810440 to 810441. Their alternate children are 104022 and 810442. Each
child has its own skill ID. The companion's existing combined 1400 ms
animation matches the two 700 ms base durations. At 1.573x from zero
credit the parent hits at +200 ms and completes at +400 ms. The linked
child hits 300 ms after that completion, at +700 ms from the parent.
A combined animation is therefore a base-data shorthand, not an exact
representation of the two carry balances.

#### Offline comparison in the scheduler

Run each command in its own process from the repository root.

```sh
python3 tests/benchmark_rush_opener.py
python3 tests/benchmark_rush_opener.py --ticks
```

The tick replay uses the existing priority, holds, MP, potion and state
logic. It rounds eligibility up to the next update relative to the start,
previews basic attacks without consuming credit, samples haste at each
update, and dispatches direct speed-synced queues after the current
animation update. The companion keeps the 300 ms initial delay and its
own automatic rotation. Delayed projectile travel still uses the original
distance model. The benchmark selects this mode outside the API.

With the saved FP Mage fixture and the six opening casts, the boss stun
attempts shift from 20.095 / 23.341 / 38.280 / 39.380 s to
20.600 / 23.400 / 38.700 / 39.500 s. The three-pause exit is 40.500 s
at the center and 40.100 s with a 200 mm probe. Both admit the last
stun. The center estimate with all four pauses is 42.600 s.

| Stage | Continuous kills | Tick kills | Continuous boss HP removed | Tick boss HP removed |
|---|---:|---:|---:|---:|
| 39-19 | 54/57 | 57/57 | 81.47% | 86.73% |
| 40-2 | 53/57 | 54/57 | 73.35% | 75.14% |

These are fixed-opener simulations, not optimized clears or gameplay
measurements. The production default remains continuous. Before switching
defaults, check independent regular and Bloody finisher balances, remaining
passive queues and full optimizer parity. The API and
shared pool cannot select a different clock.

For existing Breakthrough walk locks, the tick replay allows movement on
the completion update. The skill controller runs before the transform
controller and End clears its transform blocker at 0xb592308. The next
ordinary reservation is still one update away. This changes neither opener
result above. The walk-lock list itself remains a model of movement
restrictions, separate from an explicit LockTimeMs field.

#### Same-tick damage and passive opportunities

In 48 s level-150 timelines at 57.3% input attack speed, Blizzard, Meteor
Shower, Covering Fire (Bowmaster and Marksman) and Rapid Fire all cross
multiple animation thresholds on one update. Each threshold stays in the
event list. For two 50% checks on one enemy, zero cooldown yields one
expected activation. A cooldown that blocks the second success yields
0.75. Damage lines within an operation do not create extra checks.

Breakthrough replay records a victim count for every operation in source
order. A miss keeps its zero slot. Split projectile arrivals add to their
own launch. Triumph Feather, Storm Bringer and Shadow Bat read those
counts independently. A test with three tied operations hitting two,
one and zero surviving targets protects against reusing the maximum.
This correction applies to both clocks.

Offline placement and MP references now reuse the selected clock, as
do Night Walker support, companion diagnostics, Dawn Warrior's companion
queue, Equinox and Luna. Travel after release keeps its distance delay.
The fixed FP Mage opener results above were unchanged on rerun.

#### Conditional finisher timing sensitivity

The decoded checker runs four regular finishers and an alternating
regular/Bloody sequence for both 104021/104022 and 810441/810442.
With a constant effective 1.573x speed, the isolated linked hit offsets
for one repeated ID are 300, 200, 300, 200 ms. With alternating IDs
they are 300, 300, 200, 200 ms. The second hit shifts by 100 ms even
though the combined duration over this example is unchanged.

#### Probability-weighted Shadower replay

The isolated sequences above are test cases. For short encounters,
`engine.rotations.shadower.player_paths` and `companion_paths` replay the
scheduler for each reachable sequence of child skills. Each result has
a probability, child IDs in order and the full cast list. Branches keep
separate animation credit for each resolved ID. Later reservations,
cooldowns and resource checks run again on the resulting clock.

The player switch 104020 operation 3 requires Bloody_Assassination.
104022 operation 4 clears it. The replay conditions on prior choices,
retaining stack counts and the Meso generation lock rather than multiplying
independent marginal charge probabilities. Meso activation still uses
expected stack eligibility. The replay assumes a valid target and successful
completion. It does not simulate a missed or interrupted child.

Companion 810440 operation 2 rolls 300 per thousand for 810442. Both
children have the same damage. Only 810442 adds a one-second stun attempt.
At 57.3% snapshot speed and companion level 4, the second child lands
at 14.8 s with probability 0.58 (same version twice) or 14.9 s with
probability 0.42 (different versions). Stun attempt mass at those times
is 0.09 and 0.21 respectively. This example excludes target resistance.

```python
from engine.rotations.shadower import companion_paths, finisher_impacts

hits = finisher_impacts(companion_paths(4, 57.3, 15000), companion=True)
# Each timestamp maps to hit probability mass, regular finisher damage
# equivalents and stun attempt mass.
```

### World Boss scoring and optimizer validation

Use `engine.common.finisher_score.rank_plans(module, inputs, plans)` with
a Shadower player or Shadower companion. Pass a list of hold tuples, including
`()` for the plain rotation. Each result is (expected DPS, hold tuple).
Use `score_player` or `score_companion` for the individual branches.
Each plan fixes summon time before rolling. Player paths condition on prior
charges and companion paths use automatic casts at snapshot speed. Other
proc probabilities retain their existing model assumptions.

Run `python tests/benchmark_finisher_score.py` to compare the optimizer's
selection with plain casts and verify reuse against exhaustive scoring.
On this stun-immune boss, companion children with identical cast schedules
deal identical damage. Reuse is local to one player path. The two level-150
cases took about 73 ms for 8 paths and 458 ms for 64 paths after reuse
versus 165 and 943 ms exhaustively in the initial local benchmark.
These results support offline shortlist checks. The live search still
uses its ordinary clock. Branch counts can double per finisher and a
moving enemy would require separate stun and exit histories.

### Passive timing on the experimental clock

The skill controller runs before the operation controller. The latter
advances elapsed time before testing a reservation (UpdateReservedOperations
0xb227514–524, BeginReservedOperation 0xb2275c0). QueuedOperationQueue
checks its delay at 0xb467700. A self operation scheduled during skill
activation can therefore receive its first 100 ms immediately. Apply this
credit once to the activation delay, without scaling it by attack speed.

This covers Divine Judgment, Trifling Wind, Rage, Bloody Pocket and
Crew Commandership. Corsair's level-122 buff begins 100 ms after activation
and lasts 20 seconds before duration bonuses. Its timing matters for both
player damage and the companion snapshot. Hostile reservations and projectile
callbacks still depend on creature and update order. Do not assume they
receive the same credit.

### Projectile callbacks and enemy reservation order

Both paths in BattleField.UpdateTickInternal update creatures before
projectiles (0xb8379f8–a08 and 0xb837b40–b50). ProjectileContainer
processes reserved fires before movement (0xba9c9c0–9d8). Touched and
periodic callbacks submit skill operations at 0xbaa2478 and 0xbaa36bc.
QueuedOperationQueue.Add fires directly for delays below 1 ms
(0xb462aa4–aa8, 0xb462b08). ReserveOperation likewise begins immediately
for a nonpositive final delay (0xb228444–448, 0xb228474). No blanket
100 ms penalty applies to projectile hits. Positive delays submitted
during this projectile pass have missed the creature update.

For direct Rage against a later registered ordinary enemy, the target
can advance its reservation in the dispatch tick. Probe with
`rage_hits(..., target_updates_later=True)` on the tick clock. Its 400 ms
queue plus 500 ms reservation lands at +700 ms in that order or +800 ms
if the enemy already updated. For fresh solo camp encounters
the tick replay now uses the former. PlayerEnterLog.Run adds the hero at
0xaed525c before conditional camp preload at 0xaed56bc. AddHero calls
AddCreature at 0xb836c6c, which registers at 0xb8373b8. Preload calls
UpdateCampSpawn at 0xb837c8c. BattleField.Start also updates camps at
0xb835b8c. CampInfo.SpawnImmediately calls AddCreature at 0xafee2c4.
FireOperationToTarget reads the selected target at 0xb4669e4, obtains
its controller at 0xb466ac0 and reserves at 0xb466bb8. This supports
hero-first order for normal entry, without proving live log order for
rejoins or pre-existing enemies. World Boss and PvP retain the old order. This probe does not change
the live +900 ms model.

### Fixed rotation clock benchmark before direct queue credit

Run `python tests/benchmark_combat_clocks.py` for all 16 classes at level
150 and 57.3% attack speed. Other values use class defaults. No hold
search is included. Each build has one warmup and five timed repetitions
in alternating order. The offline build includes replay subclass creation.

| Content | Median absolute DPS change | Sum of live medians (ms) | Sum of tick medians (ms) |
| --- | ---: | ---: | ---: |
| World Boss | 1.08% | 62.49 | 62.85 |
| Enhancement Dungeon | 1.65% | 27.83 | 29.59 |
| Breakthrough | 2.35% | 51.72 | 56.38 |
| Equipment Dungeon | 1.13% | 50.24 | 52.19 |

These are local observations, not performance thresholds. The largest
difference was Buccaneer in Equipment Dungeon (-14.652%). The last
Nautilus Strike event moves from 37,665 to 38,300 ms. Decoded skill
114030 adds a 2,000 ms GetDamageR queue, moving damage from 39,665 to
40,300 ms across the 40,000 ms cutoff. Even a 100 ms queue credit cannot
save the latter hit. Other damage rows change too. A cutoff difference
alone does not establish which cast clock is more accurate. Keep tick
replay outside the live optimizer pending validation of the cast sequence.

### Direct queue credit and the Equipment Dungeon cutoff

In the tick replay, UpdateUsingSkill submits direct queues before
UpdateOperationQueue (0xb469c70 and 0xb469c84). Credit one update to
Magic Crash (three classes), Gungnir, Blizzard, Meteor Shower and Nautilus
Strike (both classes). The decoded checker verifies all eight GetDamageR
queue lengths. The damage and final attack trigger paths share the same
contact time. Preserve the release timestamp for victim retention.
This rule excludes projectile callbacks and passive children.

Second Buccaneer Nautilus Strike, same fixed fixture as above, times in ms.
The fight ends before damage at 40,000 ms.

| Attack speed | Live | Tick with credit |
| --- | ---: | ---: |
| 20% | 39558 | 39900 |
| 40% | 40269 | 39300 |
| 57% | 39727 | 39000 |
| 57.3% | 39665 | 40200 |
| 58% | 38922 | 38800 |

At 57.3% the initial skill 9000 has a decoded 1 ms duration and takes one
update slot. The first Nautilus cast starts at 3,700 ms versus 3,186 ms
live after seven opening actions. The reversal at 40% shows why a global
timing offset is inappropriate. At 20% credit changes a miss to a hit.
These are fixed plan comparisons, not evidence for tuning attack speed to
a single simulated cutoff. Live search remains on the continuous clock.

### Per-skill diagnostics and confirmed corrections

Run `python tests/audit_clock_deltas.py` for a tab-separated comparison.
Of 64 fixed plans, 63 differed in individual cast counts, 60 in animation
events, 46 in tracked effect coverage and 52 in expected trigger or tick
mass. These are differences between clocks, not confirmed errors. Zero-weight
damage branches are excluded. Effects are clipped and merged before
measuring coverage. The script does not run in the optimizer.

Buccaneer 113030 retains buff priority. Only the class state prices the
mode and stones. Mode lasts 10 seconds, 15 with mastery 110195 at 94.
State.Buff is absent. Skill 113032 follows 113030 with factor 21. A
summon replaces the average with the current state once. The level 150
World Boss fixture with a level 4 Blaze Wizard summoned at 12 seconds
changed player DPS by -10.23% and companion DPS by +11.58%. Two local
runs of seven batches of 60 fixed builds each gave median times of
3.55–3.78 ms before and 3.48–3.56 ms after. No optimizer search included.

Hero and Dark Knight Magic Crash gain Weakness from mastery at level 126.
The 15 second effect follows the queued damage operation. Paladin lacks
that operation. Offline self reservations now credit the current update
for the verified 200 and 1500 ms delays, including Infinity.

Night Walker 131031–33 roll 20% on attack. The last tier doubles the
chance against non-bosses. The client creates a single periodic effect
per caster while marked, with damage based on current stacks. Replay
still estimates capped applications on individual one-second schedules.
The Breakthrough fixture differs by 13.98 expected normal stack ticks
between clocks. This is not a count of missed attacks. A future shared
tick model needs expiry-order evidence and a runtime comparison.

### Shared mark experiment

Run `python tests/benchmark_mark_clock.py`. OperationInfo.UpdateTick checks
enable conditions before ExecuteRuntimeTick and processes its own duration
afterward (0xb2297d0, 0xb229868, 0xb229820–830). Mark and periodic damage
are separate operations. This does not settle which state survives an
equal-time expiry. Compare both boundaries, assuming the tick precedes a
new application and the oldest mark is replaced at cap.

Local fixed plans took 35–127 ms per build with shared ticks versus
3.7–5.2 ms currently. Total DPS differences ranged from -1.70% to +0.74%
across the three fixtures and two expiry assumptions. Keep the distribution
enumeration offline. The timing cost and uncertain boundary do not justify
using it in live search.

### Faster Night Walker comparison and expiration order

The same benchmark now includes a compact calculation. A successful
application inherits its tick phase from the most recent unexpired
success, or starts a new phase if there is none. Its survival to a tick
depends only on how many subsequent successes would replace it at cap.
Combining these independent probabilities avoids enumerating complete
histories. The test compares 600 seeded cases by timestamp and mass,
then compares full DPS for three encounters under three expiry rules.

The registration-order scenario assumes the first mark expires before
the periodic effect checks stacks, while subsequent marks expire after
that check. BeginOperation registers the operation in the controller's
+0x48 dictionary at 0xb228f24 before beginning children at 0xb228f70.
UpdateOperations reads its values at 0xb2277fc–81c and visits them in
ascending index order at 0xb22784c–8e4. Expire calls EndInternal at
0xb22a4e0 and ends the target state at 0xb22f8e4. This supports testing
the scenario. It does not establish every tie with reapplication,
stack eviction, or operations added during an update.

| Fixed plan | Live median ms | Compact ordered ms | Full ordered ms | Ordered DPS change |
| --- | ---: | ---: | ---: | ---: |
| World Boss | 5.23 | 7.10 | 156.34 | -0.1511% |
| Breakthrough | 3.67 | 4.02 | 40.64 | -1.6851% |
| Equipment Dungeon | 3.36 | 3.96 | 67.64 | -0.2869% |

The compact and full results agree within 1e-12 relative DPS. These
measurements are for fixed plans. The World Boss overhead is still about
36% against live scoring. Keep the compact method in the benchmark.

### Mastery and contact audit

The decoded checker follows disabled Weakness operations to their
enabling mastery, parent damage operation, stack cap and duration.
Additional gates are Close Combat 44, Divine Mark 138, Swift Fire 54,
Pinpoint Pierce 94, Cinder Maelstrom 98 and Impaling Rays 138. The last
requires the stun-immune target path and its five-second pierce. The
second arrow and Divine Mark detonation wait 600 and 700 ms respectively
before travel, with one update credited only in tick replay.

Swift Fire hits at three animation thresholds. Each retained contact adds
three percentage points up to nine and refreshes the eight-second window.
The class ledger's estimated average is removed once. The timeline uses
the decoded duration. Like other victim effects, this remains a branch
approximation for a changing pack. It does not keep independent stacks
for every enemy. On equal timestamps the model includes the new stack
in the impact window. Exact parent damage versus child application order
on the same millisecond remains a source of uncertainty.

| Buff skill | Mastery | Before | After |
| --- | ---: | ---: | ---: |
| 34030 | 130 | 20 s | 28 s |
| 134030 | 126 | 15 s | 22.5 s |
| 141030, 151020, 161020 | 21 | 12 s | 18 s |
| 162020 | 54 | 15 s | 19.5 s |

Apply skill graph 21 and then duration bonuses to the mastered windows.
Storm Elemental waits a fixed 300 ms. Flame Elemental, Soul Elemental
and Equinox Cycle queue 300 ms scaled by skill speed. Linked companion
effects use the same starts. Timing changes do not enable the experimental
clock in live scoring.

In fixed level-150 World Boss builds at 57.3% attack speed with no holds,
the seven tested classes changed by under 1% total DPS each versus
5dbec06. Timings stayed near 1.6–5.4 ms per build. These measurements
exclude optimizer search and do not bound effects near mastery levels.

### Weakness application order and live targets

OperationController.BeginOperation calls OperationInfo.Begin at 0xb228f5c
before BeginChildOperation at 0xb228f70. Begin dispatches the runtime at
0xb229f3c. GetDamageR.OnBegin calls ProcessDamage at 0xb3491ac and
ProcessDamage enters damage processing at 0xb349364. An applying hit
therefore uses the existing stacks. For Swift Fire the first three hits
see 0, 3 and 6 points, leaving 9 for the next hit. Do not shift other
effects by a millisecond. Other simultaneous skills still depend on
event ordering. Placement gives each parent its own weight group.
True Sight uses third-job graph 21. Normal-target Weakness stops at
the phase split, even when its nominal duration runs longer.

In a scored Breakthrough normal wave, replace the forecast contribution
with the sum for this monster at actual contact. Keep other contributions
in the same additive bucket. Apply the new stack only after pricing the
hit. Companion damage retains its separate model. This does not simulate
random resistance or resolve unrelated same-frame ties.

Run `python tests/benchmark_weakness.py` for alternating comparisons.
The stage 39-2 fixture scales default normal damage to exercise partial
clears. It is not a prediction for a player preset. The measured times
are for the report, not optimizer latency.

| Class | Global kills | Per-target kills | Global ms | Per-target ms |
| --- | ---: | ---: | ---: | ---: |
| Corsair | 39 | 39 | 21.22 | 21.37 |
| Wind Archer | 39 | 36 | 18.37 | 19.52 |
| Paladin | 36 | 31 | 1.85 | 2.00 |
| Hero | 39 | 36 | 2.09 | 2.21 |

The effect on kills justifies the extra work in the HP replay. General
candidate scoring does not run a new per-enemy simulation.

### Non-basic cast cutoffs and Flame Fox

Run `python3 tests/audit_clock_deltas.py --cutoffs` for 16 classes across
four contents at level 150, 57.3% speed and no holds. At this revision six
rows differ only in starts, six in starts and animation events, and three
only in events. Last-start margins are milliseconds before each clock's
effective end. Events do not imply damage landed.

The controller (0xb469c04) updates cooldowns before dispatching new casts
(0xb469cd4, 0xb45f63c, 0xb45c474). This does not support advancing all new
cooldowns by an extra tick. Buccaneer's fourth basic contact at 15300 ms
ties Assault Mode expiry on the tick clock. The continuous contact is at
14670 ms before expiry at 15241 ms. Same-tick expiry order remains open.

Fox 154075 queues 154072. Both 154072 and 154074 declare 300 ms plus
100 ms per metre. We use modeled release distance and assume 154071
OnTryAttack fires at main contact. Exact callback phase and self-area
distance are unverified. The three boss follow-ups queue at 200/300/400 ms.
Mastery 150295 changes operation 1 Value[2] by one (GetDamageR.ProcessDamage
0xb3492e4 reads index 2). This gives nine lines instead of six at 138.
In Enhancement Dungeon the second continuous release at 24983 ms misses
the cutoff even at zero distance. Both clocks score one main contact.

### Mastered buff cooldowns and Assault Mode expiry

The schedule now uses Spirit Blade 31.5 s at 44 (10085), Darkness Ascending
25.2 s at 78 (130155), and Emerald Flower 26.6 s at 78 (140155) before
player cooldown reduction. The decoded-row checker verifies 26 percentage
masteries on skills selected in level 150 rotations at their unlock levels.
Flower and Dust launch after a shared speed-scaled 900 ms queue. Only Dust's
self buff scales with buff duration. The model still averages their resulting
coverage over the fight, so burst alignment remains approximate.

This supersedes the previous cutoff counts. Six rows differ only in starts,
three only in animation events and seven in both. Wind Archer's extra
Sharp Eyes starts have 17 ms and 82 ms left, too little for the self buff.

BattleCreature.UpdateTick dispatches skills (0xb10b47c) before operations
(0xb10b5f8). OperationInfo.Init zeroes elapsed time (0xb228a2c). UpdateTick
adds delta (0xb2297c8) and tests elapsed against duration (0xb229824–830).
With the creation tick counted, a 300 ms start reaches 15 s elapsed during
the 15200 ms update. This supports the exclusive 15300 ms boundary for
Hook Bomber 114010 triggering 112030. Creation-tick inclusion for this
specific operation remains inferred. Keep the existing rule. The tick run
gains two stones at expiry and activates again at 22100 ms. Continuous
gains those stones at 18283 ms and cannot complete another activation.

### Counting remaining differences

Run `python3 tests/audit_clock_deltas.py --summary` for one row per class.
It compares fixed level 150 plans at 57.3% speed for World Boss,
Enhancement Dungeon, Breakthrough and Equipment Dungeon. Columns list
skill IDs with different cast or release counts, effect sources with
different active time, and passive names with different expected counts.
The same source is counted once per class across encounters and phases.
Keep the columns separate. A missing attack can also change several
passives and a buff window. These are clock differences, not a list of
unverified skills or independent bugs.

At b74b9d0 the detailed report has 71 cast, 67 release, 110 uptime and
130 proc differences. Deduplication gives 30 cast/release IDs, 47
class/effect pairs and 30 class/passive pairs. Assault Mode remains
sensitive to expiry order, and Night Walker mark totals depend on the
number of attacks and shared tick phase. Use `--cutoffs` and `--impact`
to isolate a particular release before changing production scheduling.

### Passive, buff and target checks

* Meteor 54031 rolls on each ordinary Ifrit 54061 attack. The rate model
  uses ticks per second, including in Chapter Hunt with no fight end.
  The timed model uses delayed arrivals. Ignite and Creeping Toxin share
  ordinary fire contacts, including Meteor Shower queue credit on the
  experimental clock. Only Creeping Toxin also listens for fire DoT.
  Ignite works independently before Elemental Drain unlocks.
* Fire Energy 152080 grants 152081 after 200 ms in the queue and a
  1000 ms delay. The 15 s window uses the same duration bonus in both
  models. In a 40 s fight the second window contributes 8.8 s at base
  duration. The rate estimate still smooths attack spacing.
* Gungnir 34020 and 34021 queue for 600 ms and have no retarget flags.
  On the experimental clock direct queues receive the dispatch tick.
  A recorded removal at impact loses the selected target. This is a
  simulation tie convention. It does not prove all live death orderings.
* Octopunch 114020 operation 2 targets the parent victim, requires a boss
  and reserves two lines for 200 ms. UpdateReservedOperations adds the
  delta before comparing elapsed time at 0xb227514–524. If the victim
  still updates this tick, the experimental clock therefore uses 100 ms.
  The normal clock and World Boss keep 200 ms. Nautilus and item rolls
  follow the same second hit. Solo ordering is inferred as described above.

A local CPU-time comparison of 48a8848 and b74b9d0 used the 64 cases
from `tests/benchmark_combat_clocks.py` in baseline/current/current/baseline
order. Summed medians averaged 284.3 vs 282.4 ms for continuous scoring,
301.7 vs 300.1 ms for tick scoring. Differences were within run variation.
These measurements exclude the plan search and network time.
