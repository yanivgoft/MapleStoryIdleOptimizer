# Peach Tree Herb Pouch and boss buffs

The optimizer's Artifacts tab has a stage browser. The [state ledger](../data/boss-buffs.csv) covers 1,623 boss spawn records across 15 content categories in this client build. It follows direct skills, next skills, linked skills and projectile children. Rows describe possible effects. They do not prove a boss gets an uninterrupted cast or receives an area effect. Dungeon passives are separate from creature skills. A blank state row means no explicit state operation was recovered on those paths.

## Two independent Weakness states

Artifact 516 equips eight parent skills 9051600 through 9051670 in steps of ten. For each parent the following three child skills implement the effects.

| Child | Trigger | Result |
|---|---|---|
| +1 | OnAttack, 200/1000 | Applies Artifact_5_16_1 to the attacked target for five seconds. No listed cooldown. |
| +2 | OnTryAttack, 1000/1000 when the target has a Buff | Dispels one random buff and links Artifact_5_16_2 to that operation for five seconds. Cooldown 99,999,999 ms. |
| +3 | OnWaveStart | ModCoolTimeR −1000 on child +2 resets the dispel cooldown. |

Both states have MaxStack 1 and Override. Each refreshes independently. Their simultaneous modeled contribution is additive in the Weakness bucket. This is not a guaranteed increase of the same percentage in total DPS. Target debuffs use a fixed duration. The ordinary roll is independent of the presence of a boss buff.

| Stars | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|
| Each state | 15% | 18% | 21% | 24% | 27% | 30% | 33% | 36% |
| Both active | 30% | 36% | 42% | 48% | 54% | 60% | 66% | 72% |

## World Boss

King Castle Golem uses skill 9100840 in all 20 stages. Initial cooldown 6–8.9 s plus a 2 s event gives a nominal 8–10.9 s first window. The cooldown is 35 s. Interruptions, target availability and earlier actions may shift it.

* The boss gains Attack Up and Defence Up, each +15% at one stack for 15 s. If both are still present and no other buffs are eligible, random removal gives two possible outcomes. Removing Defence Up can improve damage. Removing Attack Up reduces incoming pressure. A later cast in the same wave does not recharge Peach.
* The same skill applies Attack Down to targets in a 15,000 mm radius for 20 s, −15% at one stack. Peach cannot cleanse it. The subsequent Weakness on the player from skill 9100810 is also distinct from Peach.
* Skill 12 adds BossAttackPowerUp every 1.5 s. It has no Buff tag. The same exclusion applies to the boss CC immunity and knockdown markers. A visible positive effect alone is insufficient.

### What Peach changes in the scored rotation

The dispel uses StateSelectPriorityType.Random (0), distinct from First (2). ClearStateByPriority branches to the random path at 0xb6f12a0, shuffles at 0xb6f1418 and trims to the requested count. ListExtension.ShuffleExt draws from the battle random generator at 0x642c230. The order of the two operations in skill 9100840 does not select the winner. With exactly these two eligible states each has a 50% chance in the game; the headline score takes the best case (Defence Up removed, reached by resetting the fight, like Chalice's "fish for the outcome" rule) and the 50/50 mean is a display-only comparison. The client data cannot identify the result of an individual unobserved fight.

The calculation uses a uniform millisecond range of 8,000 through 10,900 for the first application and the same offset plus 35,000 for repeats. These are nominal times. UseNextSkill passes ignoreCoolTime=false to TryUseSkill (0xb4737ac, 0xb473888 and 0xb473940). Cooldown readiness alone cannot establish an exact action start. Player rotation, animations, knockdowns and the boss's own attack sequence can change observed times.

For each possible start the model takes the first eligible player attack in the 15 s buff interval. Missing the entire interval leaves Peach available for the next cast. One successful dispel consumes it for the wave. The extra Weakness starts at that attempt and expires 5 s later, independently of the natural expiry of the removed buff. The triggering attack is assumed to benefit. OnTryAttack.CheckSkillTriggerFlag checks Dot and CanTriggerOnDot at 0xb590954–0xb590970. Ordinary DoT ticks do not consume Peach.

The player DPS table keeps the regular 20% Peach roll in all rows. Removing Attack Up adds the linked Weakness. Removing Defence Up also restores normal defence until that cast would expire. The model applies +15% to monster defence before piercing and uses the class's boss penetration. The score assumes a retry for Defence Up removal. The random average remains available for comparison. Both calculations preserve the correlation between buff start, dispel time and expiry. This changes timed World Boss damage even without Peach because the boss otherwise keeps Defence Up. The estimate excludes survival, target-dependent Attack Down, other players' dispels, and any change in companion behavior. Rates with no timed impact remain in the player total at their baseline.

### Hexagon and the timing slider

Hexagon 9040200–9040250 uses a 20 s timer, a 30 s modifier and an Override state capped at three. The model assumes the existing stack count carries across each refresh (StateModifierContainer.Add at 0xb6ef770–0xb6ef7dc). Timed player damage across encounters replaces the average necklace factor with the current factor on the 20, 40 and 60 s boundaries. The effective per-stack gain uses the character's Damage stat. With 200% Damage and a 30% necklace the effective factor rises from 1 to 1.2, 1.4 and 1.6.

The slider isolates the incremental five-second Weakness on the same rotation, keeping Defence Up intact. Values are gains in player DPS averaged over the entire fight. It scans full windows at whole seconds. This comparison cannot reserve the proc in game. A late buff might overlap more Hexagon stacks yet miss important hits. FP Mage uses separate timed events for Poison Mist, Flame Haze burn and fog, Creeping Toxin and Ifrit. Ifrit fires every 4 s and queues damage for another second. Tick placement assumes continued target contact. Creeping Toxin requires a qualifying fire hit against a poisoned target and applies a two-second lock per target. See [combat timing](COMBAT_EVIDENCE.md) for the trigger assumptions.

## Encounter coverage

Weapon Dungeon stages 1–160 use MushMom's Attack Up, +15% for 30 s, with nominal first onset at 7.4–10.4 s. Enhancement Dungeon stages 1–160 have no mapped creature buff. Hero Dungeon stages 1–160 list GuardianTowerAttack and GuardianTowerSpeed under dungeon passive 23, triggered on kill. The boss's own skills supply neither, so the optimizer excludes them.

There are 23 chapter bosses with mapped buffs and 23 corresponding Breakthrough stages out of 604. The rest have no explicit matching creature buff in these paths. Chapter 39-2, for example, has only the regular roll. Chapter 44's ShieldNotBuff is excluded even though its Attack Up counts. The table gives nominal seconds from boss appearance, followed by effect duration. Branch timing depends on a parent skill choice. Long-lived effects can end on removal or exhaustion.

| Chapter | Breakthrough | Client boss code | Buff and strength at one stack | First onset | Duration | Skill |
|---|---|---|---|---|---|---|
| 2 | 2-8 | 8220007 | AttackUp +15% | 7.4–10.4 s | 30 s | 9100020 |
| 3 | 3-10 | Faust | AttackUp +15% | 14.2 s | 20 s | 9101520 |
| 3 | 3-10 | Faust | MoveSpeedUp +15% | 14.2 s | 20 s | 9101520 |
| 6 | 6-10 | KingCrang | Toughness +15% | 10.9 s | 5 s | 9103220 |
| 7 | 7-10 | ZombieMushMom | AttackUp +15% | 13.9 s | 30 s | 9101720 |
| 8 | 8-10 | 9300471 | Toughness +15% | 10 s | 10 s | 9106620 |
| 10 | 10-10 | Ellizya | AttackUp +15% | 13.8 s | 30 s | 9101920 |
| 10 | 10-10 | Ellizya | MoveSpeedUp +15% | 13.8 s | 30 s | 9101920 |
| 11 | 11-10 | 9300472 | AttackUp +15% | 7.7 s | 25 s | 9106720 |
| 11 | 11-10 | 9300472 | Toughness +15% | 16 s | 5 s | 9106730 |
| 17 | 17-10 | 8170000 | AttackUp +15% | Branch | 10 s | 9106811 |
| 17 | 17-10 | 8170000 | Thanatos_MoveSpeedUp +25% | Branch | 10 s | 9106811 |
| 20 | 20-10 | Yomi | AttackUp +15% | 9–11 s | 10 s | 9103320 |
| 20 | 20-10 | Yomi | MoveSpeedUp +15% | 9–11 s | 10 s | 9103320 |
| 22 | 22-10 | Deu | MoveSpeedUp +15% | 9 s | 30 s | 9102420 |
| 26 | 26-10 | Leviathan | Toughness +15% | 15–20 s | 30 s | 9102530 |
| 26 | 26-10 | Leviathan | AttackUp +15% | 15–20 s | 30 s | 9102530 |
| 27 | 27-10 | TaeRyoon | AttackUp +15% | 15.3–18.3 s | 30 s | 9102940 |
| 28 | 28-10 | 2600321 | AttackUp +15% | 12–18 s | 10 s | 9106330 |
| 29 | 29-15 | YokaiSensha | YokaiSensha_MoveSpeedUp +50% | 8 s | 15 s | 9103020 |
| 29 | 29-15 | YokaiSensha | AttackUp +15% | 8 s | 30 s | 9103020 |
| 30 | 30-15 | 9100024 | SnowFro_ToughnessUp +5% | 10.7–12.7 s | Long-lived | 9107030 |
| 31 | 31-15 | 9500390 | Shield 10% of max HP | 26 s | Long-lived | 9107150 |
| 33 | 33-15 | 8220005 | AttackUp +15% | Branch | 25 s | 9107331 |
| 33 | 33-15 | 8220005 | AttackUp +15% | Branch | 25 s | 9107332 |
| 33 | 33-15 | 8220005 | Toughness +15% | Branch | 8 s | 9107332 |
| 34 | 34-15 | 8220006 | AttackUp +15% | 16.4–20.4 s | 30 s | 9107430 |
| 34 | 34-15 | 8220006 | Lyka_AttackSpeedUp +30% | 25.1–27.1 s | 10 s | 9107440 |
| 36 | 36-15 | 8148012 | AttackSpeedUp +15% | 16.2–20.2 s | Long-lived | 9107630 |
| 37 | 37-15 | 4300013 | RockSpirit_Toughness +15% | 28.5 s | 10 s | 9107830 |
| 38 | 38-15 | 4310015 | EnragedRockSpirit_AttackSpeedUp unknown | 12 s | 18 s | 9107940 |
| 44 | 44-20 | 3502008 | AttackUp +15% | 16.3 s | Long-lived | 9108730 |
| 49 | 49-20 | 8600003 | MutantRibbonPig_AttackUp +10% | 10–12 s | 10 s | 9109720 |
| 49 | 49-20 | 8600003 | MutantRibbonPig_MoveSpeedUp +15% | 10–12 s | 10 s | 9109720 |

## Scoring and evidence limits

Average retains the workbook estimate. In Buffs first and Table order the timed player damage rows replace Peach's baseline in the Weakness multiplier. Against the boss the regular probability is 1 − 0.8ⁿ for n modeled attacks strictly within the preceding five seconds. The first attack can trigger the dispel before its own damage. Hits at the same timestamp share the same ordinary probability. The model uses basic attacks and selected direct skill events, excludes summon placement and does not infer additional rolls from individual damage lines, companion hits or DoTs.

The retry policy selects a defensive buff only among states live on the first eligible attack. It retains the distribution of initial cooldowns, missed windows and partial five-second windows. No retry moves Weakness into a better Hexagon interval. Outside World Boss each root skill has an independent uniform initial cooldown. Its operations share that roll and repeat on cooldown. Skill locks, interruptions, other dispels and exact ordering remain uncertain.

* Chapter 17 assumes a retry for the self-buff branch 9106811 of 9106810 at 9.7 s. The two FireRatio entries do not establish the observed branch frequency.
* Chapter 33 starts with 9107331. It disables operation 1 and enables the initially disabled operation 2 of 9107330. The next cast uses 9107332 and clears Lilynouch_ChangeSkill. Attack Up begins at 11.2–12.2 s. Toughness first arrives at 29.8–30.8 s, usually after Peach is spent.
* The direct-hit reconstruction multiplies by 1 − Toughness / 1000 (IgnoreToughness branch at 0xb5cef74). Timed hits assume ordinary susceptibility. Chapters 6, 8, 11, 26, 33 and 37 lose 15% while active and chapter 30 loses 5%. The same rules apply to their mapped Breakthrough stages. Chapter 26 favors Toughness over simultaneous Attack Up. Chapter 11 normally spends Peach on Attack Up first. Recasts restore mitigation. The model assumes one active stack and no extra raw DPS from stripping movement, attack, speed or shields. Shield absorption and changes to walking time are outside this estimate.
* Skills 9050300–9050370 apply Silver Pendant Weakness for 5 s with probability 150/1000. Artifact_5_3_1 caps at five. Timed boss hits estimate the mean of a binomial count capped at five over strictly preceding attacks in that window. This assumes independent durations and approximates overflow at the cap. Average retains the workbook stack estimate.

The artifact breakdown reports the class baseline. Normal waves, companion contributions and damage rows still using class rates retain that estimate. The scored rotation shows the separate boss projection. Chapter Hunt retains its workbook exclusion. Check the full skill path, conditions, operation target and stack values in the ledger before using records from other content. A player-facing debuff or a buff on another unit is not a dispel candidate on the boss.

Dispel.OnBegin calls ClearStateByPriority at 0xb346224 and saves the removal count at 0xb346238. The state filter checks StateData.Buff at 0xb6f11b0 and the random path shuffles at 0xb6f1418. StateModifierContainer.RecalculateStat reads StateData.StatType and the StateAction stack row at 0xb6f99dc and 0xb6f9a7c–0xb6f9a88. The raw value of 150 in a ratio stat is 15%. Chapter 38's custom speed state has a Buff tag but no corresponding numeric StateAction in this build.

Regenerate with `python3 data/porting/map_boss_buffs.py <decoded-rows-directory> <boss-content.csv>`. Run `python3 tests/golden/test_boss_buffs.py` to check coverage, rank values, expiry, wave boundaries and scoring.

### Flaming Lava overlap

The [artifact timing audit](COMBAT_EVIDENCE.md#flaming-lava-and-debuff-eligibility) describes the three independent checks. Removing Defence Up on World Boss preserves the non-shield buff bonus through Attack Up. A single removable Attack Up on Weapon Dungeon loses that bonus while the linked Weakness qualifies for the debuff bonus. The measured boss shield lifetime setting affects chapters 31 and 44. Peach only removes the former shield.
