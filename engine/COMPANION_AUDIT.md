# Main companion audit

## Inheritance

The audited ARM64 build gets the leader at 0xbbc2154. The filter at 0xbbc2374 uses the predicate at 0xbbc3724, reading byte 0x1c, the same field as StatTypeData.get_IsSupporterStat at 0xbfbb540. The transfer at 0xbbc2434 reads the leader stat, looks up a per-stat multiplier defaulting to 1000 at 0xb5de8e4, and writes the scaled value to a snapshot dictionary at 0xb5de92c. Eligibility alone does not establish whether a given passive changes a stat or changes a particular attack operation.

| Multiplier | Client evidence | Optimizer treatment and limits |
|---|---|---|
| Attack | Attack ID 7 gets a separate ratio at 0xbbc22ac | Legendary graph 12 gives 600, 640, 680, 720, 750, 780, 810, 840, 870, 900 per thousand. Below level 100 multiply by leader level and divide by 100 with truncation before applying. The compare and division are at 0xbbc2260–88 and the leader level getter at 0xb107ba8. |
| Main stat and stat damage | Str, Dex, Int, Luk, MainStat and MainDamagePower eligible | Class hit unit already includes stat damage. No second main stat multiplier. |
| Damage and amplification | AttackPower and AttackPower2 eligible | Hit unit includes both. Hexagon Necklace adjusts the average to the summon stack count. |
| Basic and skill damage | BaseAttackPower and SkillPower eligible | Basic hit unit includes basic damage. Skill rows replace that bucket via the skill/basic ratio. |
| Critical rate and power | CriticalChance and CriticalPower eligible | Expected hit in the unit. Companion bonuses use a ratio against the player's chance and power. Seven leaders sample timed crit bonuses at summon as detailed below. Other temporary crit bonuses remain averaged. |
| Min/max multiplier | MinDamageRatio and MaxDamageRatio eligible | Expected hit plus max damage ratio adjustment. |
| Final damage | FinalDamage eligible | Unit plus snapshot correction and companion passive factors. Class-specific skill-only effects in the unit still need individual validation. Shadow Partner is explicitly removed for Night Lord and Shadower. |
| Boss and normal damage | AttackPowerToBoss and AttackPowerExcludeBoss eligible | Branch multiplier applied after the common unit. |
| Penetration | PiercePower eligible | Inherited penetration enters defence once. Extra penetration and enemy Defence changes use a ratio. Live enemy buffs remain separate. |
| Status effect damage | AttackPowerInCc eligible | Stun uptime weighting. Exact companion hit overlap is approximated. |
| Attack speed | AttackSpeed eligible | Rotation starts from the summon snapshot. Self buffs are additional. |
| Other eligible stats | SupporterDamage, HitChance, DebuffHitChance, DebuffResistIgnore and CoolTimeSpeed | No independent universal multiplier inferred. Unmodeled external modifiers and hit/miss behavior remain open. |
| Exclusions | Weakness, BuffDurationRatio, CoolTimeReduceRatio, CoolTimeReduce, all job and all-skill levels, BaseAttackMaxHitCount and SupporterDurationRatio lack IsSupporterStat | Weakness is target-side. Summon duration changes the owner's summon timer. Player skill levels and cooldown reduction do not automatically transfer. |

All 16 leader classes use a 100% basic hit as the starting unit. Player mastery arguments are neutralized where applicable. Workbook compatibility keeps the original fixed level factors and legacy mage and buff arithmetic.

### Which leader effects can transfer?

The 1.19.1 ARM64 client registers damage pipeline modifiers on the affected creature's stat controller. See ModAttrDamagePipelineStatBase.OnBegin at 0xb34ad1c, the registration call at 0xb34ae00 and ModDamagePipelineStatBase.OnBegin at 0xb34bd94. Damage processing reads the firing creature's stat controller at 0xb5ccac4. GiveDamagePower2 and GiveDamagePower3 have no transferable StatType entries. This explains why Fire/Poison 53050 and 54090 and Ice/Lightning 43050 and 44090, which target Myself, should stay on player hits. Fire/Poison 53060 affects the enemy, so Weakness still applies. Element Amplification remains subject to the leader's MP at summon.

The table indexes ordinary FinalDamage operations in the decoded job skill rows and contrasts them with ModSkillStat operations scoped to specific skills. Check the target, unlock, condition and active state before applying any ordinary row. The list identifies candidates for investigation. It does not assert every listed row is a permanent leader bonus or that every row is implemented.

| Leader | ModStat or ModStatR FinalDamage | Skill-specific FinalDamage |
|---|---|---|
| Hero | 13051, 14050, 14051, 14070 | 14080, 14100 |
| Paladin | 23080, 23081, 24050, 24060, 24090 | 24100 |
| Dark Knight | 34053, 34070 | 33050, 34080, 34100 |
| Ice/Lightning | 43080, 44050, 44080 | 44100 |
| Fire/Poison | 53080, 54050, 54080 | 54100 |
| Bishop | 63080, 64040, 64050, 64080, 64090 | 64100 |
| Bow Master | 73050, 73060, 74090 | 74040, 74050, 74080, 74100 |
| Marksman | 83060, 83070, 84090 | 84080, 84100 |
| Night Lord | 93080, 94040, 94060, 94071 | 94050, 94100 |
| Shadower | 103070, 104040, 104060, 104071 | 104100 |
| Buccaneer | 113030, 113032, 113080, 114040, 114050, 114060 | 114070, 114100 |
| Corsair | 123080, 124060, 124090 | 124080, 124100 |
| Night Walker | 134030, 134090 | 134050, 134060, 134100 |
| Wind Archer | 143050, 144082, 144090 | 144050, 144100 |
| Blaze Wizard | 153043, 153080, 154031, 154040, 154050, 154063 | 154100 |
| Dawn Warrior | 163080, 164051, 164061, 164080 | 164050, 164100 |

Night Lord and Shadower divide out Shadow Partner. Bishop uses the Big Bang branch to exclude Triumph Feather's skill bonus. Wind Archer and Blaze Wizard select a separate companion penetration branch. Archer combo uptime, temporary critical stats, other conditional passives and the latest release still need independent validation.

### Summon-time corrections

For timed fights, use the first cast event through the leader's effective duration, excluding the end instant. Masteries and leader buff duration extend the source window. A recast refreshes eligibility. The companion keeps the sampled value after the leader buff ends.

| Leader and cast | Values sampled |
|---|---|
| Night Walker 133020 | Shadow Double basic damage after mastery |
| Dawn Warrior 161020 | Soul Elemental Attack and Soul Blessing III Final Damage |
| Dawn Warrior 162020 | Equinox Attack, basic damage through 163072 and Final Damage through 164051 |
| Blaze Wizard 151020 | Flame Elemental Attack, basic and skill damage through 153071 and Final Damage through 154031 |

The Attack snapshot starts at full strength, so remove inactive bonuses. For Final Damage multiply the averaged unit by (100 + live bonus) / (100 + average bonus) per source. For basic and skill damage add the live minus average difference to the appropriate numerator. Keep the denominator and player contribution unchanged. Fights without a timeline keep the prior estimates.

Run `python tests/golden/test_companion_audit.py` from the repository root. The roster check fixes the host and casts, then varies only the level input to graph 12 for every leader and companion pair. A level 2 companion should deal half as much personal damage at leader level 50 as at 100. This isolates the transfer arithmetic from changes in actual player stats and skill unlocks.

## Version and timing coverage

The four installed APK hashes matched the December 14 recovery (Android 1.19.1, build 10003387). Downloaded balance data can change independently. The newer gameplay recording cannot validate every constant from that build.

| Kit | Timing or trigger checked |
|---|---|
| Hero | 801440 queued at 1000 ms, 801430 travel 80 ms per metre |
| Paladin | 802431 child at 700 ms, 802481 proc at 500 ms |
| Dark Knight | 803450 self haste, 803440 at 900 ms, Revenge at 600 ms |
| Ice/Lightning | Basic travel 100 ms per metre, delayed weakness on 804441 |
| Fire/Poison | 805430 queues three events at 300, 400 and 500 ms plus 1000 ms |
| Bishop | See COMBAT_EVIDENCE.md for player rotation, recovery, HP and haste gates |
| Bow Master | 807420 movement and three damage events, 807440 up to 20 hits |
| Marksman | 808420 movement, debuff and damage events |
| Night Lord | See COMBAT_EVIDENCE.md for projectile and passive handling |
| Shadower | 810470 dispel rolls against Golem buffs with 3 s cooldown |
| Buccaneer | 811400 self haste, 811430 boss follow-up after 200 ms, delayed serpent |
| Corsair | 812450 self haste, ship delay 3500 ms, tick origin 4200 ms |
| Night Walker | 813410 and 813420 direct plus child after 400 ms |
| Wind Archer | 814440 up to 13 hits, 814430 mark on second hit 600 ms later |
| Blaze Wizard | 815410 travel 70 ms per metre, 815461 basic-only trigger |
| Dawn Warrior | See COMBAT_EVIDENCE.md for HP, mark and penetration timing |

World Boss proc probabilities use eligible operations and cooldowns. Multi-line damage does not automatically imply multiple rolls. Unverified secondary chains, individual positions and exact movement remain sources of error. Shadower credits player damage recovered by removing Defence Up outside Peach cycles. Overlapping dispels are described below. The independent planner searches a bounded set of rotations. Rankings near a tie need matched gameplay comparisons.

## Timing and inheritance follow-up

### What belongs to the player

In a timed Golem fight the player support ledger integrates actual damage between stat transitions. The first 100 ms matter. Skill operations 804470, 805450, 806450, 806480, 807450, 808450, 809460, 810450, 810460, 812450, 812480, 814450, 814470, 815450, 815470, 815480, 816450 and 816470 have delayed friend effects. See FRIEND_DELAY in common/ally_impact.py for the row map. Applying the same offset to the self row would incorrectly delay effects such as Corsair's own haste.

A Bishop comparison must include the difference in player damage between runs. The direct attack total excludes support. The companion ledger adds timed support but some effects already changed player damage upstream. Compare total damage against a no-companion run, then subtract direct damage to estimate the net player gain. Adding that net gain to the entire companion ledger double counts support.

Bishop 806420 watches HP at 100 ms intervals and requires at least 30% for its Attack bonus. 806430 follows the 15-second toughness effect. 806460 checks the target's MP after recovery and refreshes a single Final Damage state. 806480 recalculates with HP every 200 ms. Without a player HP trace we still assume the Heal condition passes and use the full-HP tier of 806480 from level 3. See the removal audit below for the distinction between OnStart and independently timed effects.

### What belongs to the snapshot

43080, 53080 and 63080 apply FinalDamage to the caster while MpRatio is at least 350 per thousand. All three mage hit units already include the bonus. At summon the companion multiplier divides it out below the threshold. Later recovery changes the player's live hits, without rewriting the linked snapshot. The game watches the condition every 100 ms. The model samples the current MP ledger at summon, so the last 100 ms around a crossing can be ambiguous. Unlimited MP keeps the bonus.

### Shadower and projectile checks

* 810410 adds a fixed 200 ms after the speed-scaled attack tick. 810440 chains to 810441 or 810442. Both follow-ups use another 700 ms animation with a 400 ms hit. The 30% branch carries the stun. Do not add that stun to the initial damage.
* 810400 clears two buffs at summon even at level 1. 810470 rolls once per eligible attack with a three-second cooldown. For Golem casts untouched by Peach, one random dispel has a half chance to remove Defence Up. The second clears both and loses the Flaming Lava buff condition. Integrate the change over landed player damage until natural expiry, averaging the possible start milliseconds.
* A cast already assigned to Peach keeps the retry-for-defence assumption. No extra player adjustment is made for that cast. A Shadower-first dispel could redirect Peach to another buff or a later cycle. This order remains unresolved. Music Box uses its average in the incremental adjustment, and the companion's own attacks do not get a separate defence correction here.
* Moving targets can reverse projectile arrival order. Sort arrivals before clipping by phase or summon end. Do not reorder the launch schedule used for animation locks.
* Persistent damage still uses the tick-time Attack read described in COMBAT_EVIDENCE.md. The trace does not establish a universal rule for secondary projectiles or all skill coefficients.

### Reproducing a comparison

Run tests/golden/test_companion_audit.py and tests/golden/test_bishop_support.py with the project interpreter. For manual validation record the preset, companion level, artifacts and stars, potion threshold, first skill times, summon time, KO banners and cumulative score every five seconds. Compare the same rotation first, then independently optimize every candidate. Test summon shifts of at least one video sampling interval. A ranking that flips inside the measurement uncertainty is a practical tie.

## World Boss rotation comparison

The optional comparison in Companions starts with a no-companion run. Each owned companion then supplies one independently optimized plan. The planner revisits attack timing around the selected summon after skill placement and the Music Box search. The additional pass tests up to twelve single changes, prioritizing longer cooldowns. It keeps a change only when the evaluated objective improves for that potion setting. Potion timing may be reconsidered afterward.

The companion-replay API receives a validated preset, source companion and owned levels. It derives holds internally and replays the same floors, summon and potion threshold for every owned target. A floor sets the earliest possible start. Actual cast times can differ because MP, haste, animation locks and cooldowns are recalculated. See Rotation details for the recipient's resulting casts. Equipping the companion in Calculator reruns the individual planner and does not import the alternate plan.

For N owned companions the browser requests N plans sequentially and compares N squared modeled scores. A missing replay invalidates the comparison. Each candidate keeps its best result, preferring its own plan on exact ties. The highest score is the best tested option, with no global optimality guarantee. The time cost is highest for Fire/Poison and large rosters. Quick rankings and other content modes keep their existing workflow.

## Player attack speed from companions

The timed engine first chooses the summon from the unassisted player clock. It then pins that summon and rebuilds the player's actions, MP spending, potion checks and impact timing. The quick comparison removes the equipped companion's support before testing another candidate. The speed bonus is excluded from the old basic-attack estimate during a timed replay. Average mode keeps the prior approximation.

| Companion | Skill | Effect on the player |
|---|---|---|
| Bow Master | 807400 | 20% starting 100 ms after summon for 20 s |
| Shadower | 810460 | 15% starting 100 ms after summon |
| Buccaneer | 811400 | 15% starting 100 ms after summon for 15 s |
| Corsair | 812450 | 10% starting 100 ms after summon |
| Night Walker | 813470 | From level 2, 5% per active skill for 2 s, up to five stacks |
| Bishop | 806480 | From level 3, up to 20% starting 100 ms after summon, using the full HP assumption |

The fixed Friend operations are distinct from the companion's own speed effects. Corsair and Buccaneer apply their self effects immediately. Dark Knight's 803450 targets only itself. OnStart haste ends at departure. Night Walker can complete its last two-second recipient window after departure. The leader's buff duration increase is not inherited by the companion.

Night Walker's Skill row uses OnActiveSkill, a 2,000 ms state and a watched AttackSpeed value of 50 per thousand times the state count. State caps it at five with Override. UseSkillImmediately calls Begin at 0xb470ec4, checks the active reservation at 0xb470eec and dispatches at 0xb470f70. The three fields match OnActiveSkill at 0xb58dc34, 0xb58dc44 and 0xb58dc54. The model uses non-basic companion cast starts and refreshes the shared expiry. This assumes automated companion actions use the active slot reservation. Projectile impacts and repeated lines do not grant extra stacks. The override path at 0xb6ef770 reads the old stack count before clearing and clamping the new state.

Run tests/golden/test_bishop_support.py for delay boundaries, manual summons, MP and level conditions, stack limits and comparison parity across player classes. Recheck the windows against the latest release when available.

## Android 1.20.0 follow-up

The second BlueStacks instance contains com.nexon.ma version code 10003393. The prior 1.19.1 reference is 10003387. Addresses below refer only to the 1.20.0 ARM64 client.

- SupporterManager.SetSupporterCreatureStatContainer at 0xc039ca4 still has the same 413 instruction mnemonics in order as the earlier method. Operands and call targets require separate checks.
- The manager reads the leader at 0xc039dfc. At 0xc039ef4–0xc039f30 the per-thousand product is followed by integer scaling when the leader level falls below the configured threshold. The threshold is loaded from data. This check alone does not confirm the value 100 or the current level curve.
- The filter at 0xc03b480 reads byte 0x1c, matching StatTypeData.get_IsSupporterStat at 0xc40f298. The manager calls the transfer routine at 0xc03a0dc. That routine reads the leader controller at 0xb960a8c, reads the stat at 0xb960b14, supplies a default of 1000 at 0xb960b3c, then multiplies, divides and writes at 0xb960b78–0xb960b84. Its body changed from 184 to 294 instructions. These checks cover the transfer arithmetic, not every branch.
- ModAttrDamagePipelineStatBase and ModDamagePipelineStatBase still get a creature stat controller and call AddDamagePipelineStatModifier at 0xb6cb81c and 0xb6cc7b4. Keep personal pipeline effects separate from ordinary linked stats.

The current evidence supports retaining the snapshot model. The exact eligible stat list, per-skill values, Bishop conditions and any later stat refreshes remain unverified for this release. Earlier table IDs and values in this document remain 1.19.1 evidence unless explicitly rechecked.

### Infinite boss health lines in 1.20.0

BossHpBarContent.TryInitInfiniteBossHpLine reads a cached double at 0xc8a7448 and passes 500 at 0xc8a745c. InfiniteBossHpLineCalculator.Init at 0xc8b2a30 multiplies expectedDamage by that integer. A positive result initializes both line capacity and remaining health, with zero completed lines. Expected damage here is a client input. Do not substitute measured DPS or the optimizer's total score.

ApplyDamage at 0xc8b2a60 subtracts positive damage. When a line empties, it counts the completed line plus any whole lines in the overflow and carries the remainder into the next line. An exact boundary gives a fresh full line. For example, with expected damage 200, each line holds 100,000. Applying 225,000 from full completes two lines and leaves 75% of the third. UpdateInfiniteBossHpLineGauge forwards the result to the display at 0xc8a7520.

The combat getter at 0xb944ae0 follows a separate path. Its implementation reads stat 5 at 0xb944b94 and current HP at 0xb944bbc, matching get_Hp at 0xb944ac8. It scales, divides, caps and converts to an integer at 0xb944ce8–0xb944d10. There is no line index or remaining line percentage in that calculation.

Keep the World Boss stage 20 half-HP rule unchanged. A visible line crossing 50% does not establish a combat HP threshold crossing for conditional companion damage. Stage 20's infinite flag comes from the earlier dungeon data. Recheck that flag separately if updated data becomes available.

### 1.20.0 resource comparison

Compared the complete sets of named Unity TextAsset payloads from the two installed table bundles, including the index assets and every chunk. Equality here means identical bytes for both builds. A difference only identifies a resource to review, since a repack can move many unrelated rows.

| Table | Identical assets / union | Finding |
|---|---:|---|
| StatType | 3 / 3 | The same 48 rows carry IsSupporterStat. The native predicate still reads the same flag. |
| SupporterLevelStatFactor | 5 / 5 | Graph 12 is still 600, 640, 680, 720, 750, 780, 810, 840, 870, 900 per thousand. |
| SupporterOption | 5 / 5 | Option definitions match. |
| Supporter | 2 / 3 | The data chunk differs. Recheck which graph and skill IDs each companion uses. |
| Skill | 4 / 46 | Only chunks 0 through 3 match. No blanket confirmation of skill coefficients. |
| State | 0 / 11 | Durations, stacking and refresh semantics need row-level confirmation. |

The eligible set from the matching StatType payload is listed below. Eligibility allows a stat to transfer when present. A separate multiplier or a condition can still affect its value.

- Attack, Defence, MaxHp, MaxMp, CriticalChance, CriticalPower, AttackSpeed, Str, Dex, Int, Luk, MainStat, MainDamagePower
- MpRegen, DebuffAvoidChance, DebuffHitChance, BreakPower, Toughness, RunSpeedMms, HpRegenRatio, MpRegenRatio
- AttackPower, AttackPower2, BaseAttackPower, SkillPower, HpRecoverPower, MpRecoverPower, HealPower, PiercePower, HpRegen
- AttackPowerToBoss, AttackPowerExcludeBoss, AttackPowerInCc, MpConsumeRatio, BaseAttackToughness, BaseAttackWeakness, SkillToughness, SkillWeakness
- CoolTimeSpeed, CriticalResist, HitChance, AvoidChance, MinDamageRatio, MaxDamageRatio, FinalDamage, DebuffResist, DebuffResistIgnore, SupporterDamage

This resolves the flag and graph-value uncertainties above. The level threshold, graph assignment and individual skills remain separate questions.

### Bishop boundary checks and fixed-plan replay

The previous skill records remain the working model for these tests. The 1.20.0 skill and state assets differ, so passing a regression test does not confirm the latest coefficients.

- 806420 grants 15% Attack at or above 30% HP for up to 10 seconds. The HP condition is assumed satisfied. 806430 supplies the other Attack window. 806450 supplies 24 percentage points of MaxDamageRatio.
- 806460 restores 3% MP every two seconds during the summon. At 1,000 capacity a pulse beginning at 469 misses the threshold and one beginning at 470 qualifies. A pulse exactly at despawn is excluded. Qualifying pulses refresh a single 8% Final Damage effect for five seconds. Its modeled duration can extend beyond despawn.
- 806470 has a modeled 20% roll with a three-second cooldown. 806480 starts 100 ms after summon from companion level 3. At full HP the model uses 20% haste and 40 percentage points of critical damage. An actual HP history would be needed to evaluate lower tiers.

A fixed World Boss replay used the previous level 122 Fire/Poison approximation, 18,602 MP, 57.7% attack speed, zero-star Old Music Box and Hexagon Necklace, the Wind Archer plan, summon at 40 seconds and potion threshold 70%. All scores cover 75 seconds. This isolates changes under a shared plan and does not rank a newly optimized roster.

| Bishop level | Total AB | Personal companion AB |
|---|---:|---:|
| None | 3.815265 | 0 |
| 1 | 4.599997 | 0.127218 |
| 2 | 4.653460 | 0.180681 |
| 3 | 5.011396 | 0.220109 |
| 4 | 5.021481 | 0.263936 |

At level 2, 14 of 16 MP pulses qualified. The first qualifying pulse was at 44 seconds. Total improvement was 0.838195 AB, of which 0.657514 AB came from the player's net gain. Do not assign the entire level 3 increase to haste since crit, companion damage and MP timing also change.

### Timed critical stats inherited from the leader

For a known cast, subtract the averaged contribution already in the hit unit and add the active contribution before the critical chance cap and per-thousand rounding. Apply the ratio of the resulting expected hit to the original expected hit only to companion damage. The player rotation keeps its own inputs.

| Leader | Source | Modeled timing |
|---|---|---|
| Dawn Warrior | Soul Elemental 161020 through 163061 | Critical chance and power during the parent window |
| Blaze Wizard | Flame Elemental 151020 through 154031 | Critical power during the parent window |
| Bowmaster, Marksman, Wind Archer | Sharp Eyes 74030, 84030, 144030 | Self state at +600 ms, flat critical power child at +700 ms until parent expiry |
| Night Lord, Shadower | Dark Sight 91030, 101030 through 91031, 101031 | Critical chance beginning at +100 ms |

### Conditional companion inheritance

These corrections apply to the companion's personal hits in timed fights. The player's rotation and the underlying averaged hit unit retain their prior calculations. Steady-state estimates and workbook compatibility keep their existing behavior. The evidence below uses the previously recovered job skill, mastery, projectile and state rows. Code lives in `engine/common/linked_passives.py` and the companion numerator in `src/companion_python_model.py`.

#### Sharp Eyes and Concentration

The three archer skills clear SharpEyes at +400 ms. Operation 3 at +500 ms excludes the target. Operation 4 at +600 ms grants the caster 200 per thousand of CriticalPower. Operation 5 adds its level-scaled flat power 100 ms after the parent and watches that state every 200 ms. The model samples 20% of pre-buff power once, before the flat child. It assumes immediate expiration with the parent, no additional area bonus to the summon, and no recursion. Artifact power still uses the host average.

Bowmaster 73070 triggers on OnActiveSkill. The state caps at ten, uses Override, and has a six-second base duration. The model counts one non-basic active cast start, including buffs, and refreshes the entire pile. Rapid-fire ticks do not add more stacks. The percentage effect reads the pile at Sharp Eyes activation. The flat contribution of the pile itself is sampled again at summon. The exact mapping of automated basic attacks to the trigger and duration extensions on this state remain assumptions.

#### Enrage and Lord of Darkness

Hero 14050 is a guaranteed OnTimer operation. It grants seven seconds of Final Damage with a watched critical power bonus, starts sticky passive 14051 and defers the original timer. Model the first firing at 300 ms and subsequent firings every 12 seconds from that point. Mastery and buff duration follow the class inputs. This assumes timers start at encounter entry.

Dark Knight 33070 has a 300 per thousand OnAttack chance, three-second cooldown, and eight-second base duration. LordOfDarkness has a one-stack Override state. Each direct attack event is one modeled opportunity. For each successful roll, multiply its probability by the probability of failing all later eligible rolls through summon. Sum only outcomes whose last success is still active. Evaluate crit chance and power together in both states before weighting the two expected hits. This keeps the chance cap and the paired bonuses intact. Additional rolls per enemy, autonomous attacks and periodic damage are unverified.

#### Smokescreen

104040 creates a projectile after 1,600 ms and grants a separate 20-second self Final Damage effect at the same delay. Projectile 104042 is a 20-second child field. Mastery 100235 at level 113 enables operation 2 of skill 104042 for 40 points of critical power. Assume the leader stays in the field for its lifetime. Only the self buff uses duration extension. Actual movement, field-entry latency and direct field effects on companions already present need gameplay checks.

#### Penetration

The leader unit has already paid the defense multiplier. Divide that out, combine the live penetration sources by remaining defense, and apply the existing defense resolver including companion penetration and monster debuffs. Keep the player contribution unchanged.

- Blaze Wizard 154031 grants 30 per thousand scaled on graph 22 during Flame Elemental. Apply the existing Fox bonus only on the boss branch.
- Buccaneer 114040 grants 50 per thousand on graph 21 for the same 12-second base window as Crossbones Final Damage. The full-buff snapshot includes the entire scaled Final Damage, so cancel it in full when inactive.
- Hero mastery 10275 enables operation 2 of 12030 at level 130. Each combo stack gives 1% penetration. The recovered attack trigger is 400 per thousand plus 100 from Combo Synergy 13050. Model one roll per direct event, cap at eight at this level, refresh the shared ten-second timer on success, and average resolved defense over possible stack counts. The earlier player model uses 30% plus 10% and a target-count approximation. This pass only changes companion penetration. Correlation with the leader's averaged combo Attack and Final Damage and extra opportunities on groups remain open.

Other observed PiercePower sources on 74090, 123050, 134090 and 144090 are persistent OnStart operations. Adding these again could double count preset stats. The 153048 Fox condition remains tied to the existing class selection.

The tests compare each active and expired window to an otherwise identical host with the crit adjustment disabled. Run tests/golden/test_companion_audit.py and tests/golden/test_bishop_support.py for the snapshot and support boundaries.

## Companion removal and effects on the player

The recovered 1.19.1 ARM64 client distinguishes effects by their originating skill.

1. SupporterManager.Update calls DestroySpawnedSupporter at 0xbbc1094. Removal calls OperationController.OnDie at 0xbbc12c0 and BattleCreature.Expire at 0xbbc12d4.
2. OnDie calls ClearAllAppliedOperation, clears reserved operations, then handles local operations on death. The first call is the important cross-creature cleanup.
3. At 0xb2269e0 the controller passes 16 to GetSkillTriggerInfoList. SkillTriggerType 16 is OnStart. It reads SkillTriggerInfoList._infoDictionary at offset 0x40, skips the departing creature and dead recipients, then passes its creature number and each registered skill index to RemoveOperationsOfSkillAndFireCreature at 0xb226b44.
4. The remover checks both FiredCreatureNo and SkillIndex, collects matching IDs and calls RemoveOperation at 0xb22b570. This is selective cleanup. Local RemainOnDie flags alone do not describe the lifetime of Friend effects.

Bishop 806450 and 806480 are OnStart. Remove their max damage, crit power and haste at despawn. Skills 806420 and 806430 are active casts with watched 10-second and 15-second parents. Skill 806460 is OnTimer, with a five-second effect on the recovered friend. The working inference is that player effects already applied by these skills can finish naturally. No more attacks, casts or MP pulses occur after removal. Shield destruction, a failed watch condition or a dispel can still end a buff early. The cleanup path does not prove that no other path can remove an effect. The available recording covers the end of battle before the modeled despawn.

### What the simulation now counts

- Timed Friend effects 802440, 804420, 806420, 806430, 811420, 813430 and 813440 finish their own windows. Paladin 802470 first fires ten seconds after summon and repeats every ten seconds. Its five-second shield is assumed intact. Night Walker 813470 leaves a two-second haste state after the last qualifying activation. Reapplication refreshes a single state.
- World Boss uses actual landed player damage for each interval, including after departure. Attack gain per percentage point is weighted by the Attack present at the hit. That includes active class buffs, Charm and Old Music Box. Untimed damage keeps a mean denominator. Other finite fights use the appropriate phase's average player DPS for the remaining seconds. Steady and workbook modes keep the existing approximation. No new rule is inferred for monster debuffs, lingering attacks or random stack effects.
- 806460 targets the friend. GetMpR.ProcessMana reads MaxMp (stat 6) at 0xb349bd0, multiplies by the operation value and divides by 1000 at 0xb349bf8. Nonzero MpRecoverPower (stat 37) is truncated and passed to StatUtil.MultStat at 0xb349d80. The calculator assumes zero bonus recovery power. A successful pulse refreshes five seconds, so two consecutive misses can leave a gap even when two isolated misses would not.
- 806480 reads the fired target's HP ratio separately for self and friend. EvaluationValueWrapper.op_Division truncates the floating path at 0xbcd1784 and uses integer division at 0xbcd17cc. The recovered expression therefore supports ten whole HP tiers, each granting four points of critical power and two of haste, reevaluated every 200 ms. The optimizer still assumes full HP for this level 3+ effect. This is separate from the 30% threshold on 806420.
- For a single World Boss phase, reconcile the companion's personal damage plus the player support in the companion ledger plus the change in player DPS against an otherwise neutral run. MP recovery, haste and 806460 already affect player damage. Do not apply them again through the comparison table. The regression test compares all 256 leader and companion combinations against equipped runs.

Run `python tests/golden/test_bishop_support.py` for the post-departure boundary, shield timing, final haste expiry, recovery thresholds, attack-weighted samples and roster reconciliation.

## Comparing plans

Optimize runs independent rotations outside timed World Boss. In timed World Boss each owned companion tries every completed donor schedule. Equal scores prefer its own schedule, then alphabetical donor name. Interrupted comparisons retain completed schedules in memory until the inputs change or the panel unmounts. Quick comparisons discard automatic summon pins from the equipped plan and keep manual choices.
