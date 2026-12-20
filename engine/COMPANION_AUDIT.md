# Main companion audit

## Inheritance

The audited ARM64 build gets the leader at 0xbbc2154. The filter at 0xbbc2374 uses the predicate at 0xbbc3724, reading byte 0x1c, the same field as StatTypeData.get_IsSupporterStat at 0xbfbb540. The transfer at 0xbbc2434 reads the leader stat, looks up a per-stat multiplier defaulting to 1000 at 0xb5de8e4, and writes the scaled value to a snapshot dictionary at 0xb5de92c. Eligibility alone does not establish whether a given passive changes a stat or changes a particular attack operation.

| Multiplier | Client evidence | Optimizer treatment and limits |
|---|---|---|
| Attack | Attack ID 7 gets a separate ratio at 0xbbc22ac | Legendary graph 12 gives 600, 640, 680, 720, 750, 780, 810, 840, 870, 900 per thousand. Below level 100 multiply by leader level and divide by 100 with truncation before applying. The compare and division are at 0xbbc2260–88 and the leader level getter at 0xb107ba8. |
| Main stat and stat damage | Str, Dex, Int, Luk, MainStat and MainDamagePower eligible | Class hit unit already includes stat damage. No second main stat multiplier. |
| Damage and amplification | AttackPower and AttackPower2 eligible | Hit unit includes both. Hexagon Necklace adjusts the average to the summon stack count. |
| Basic and skill damage | BaseAttackPower and SkillPower eligible | Basic hit unit includes basic damage. Skill rows replace that bucket via the skill/basic ratio. |
| Critical rate and power | CriticalChance and CriticalPower eligible | Expected hit in the unit. Companion bonuses use a ratio against the player's chance and power. Temporary crit windows still use aggregate values. |
| Min/max multiplier | MinDamageRatio and MaxDamageRatio eligible | Expected hit plus max damage ratio adjustment. |
| Final damage | FinalDamage eligible | Unit plus snapshot correction and companion passive factors. Class-specific skill-only effects in the unit still need individual validation. Shadow Partner is explicitly removed for Night Lord and Shadower. |
| Boss and normal damage | AttackPowerToBoss and AttackPowerExcludeBoss eligible | Branch multiplier applied after the common unit. |
| Penetration | PiercePower eligible | Inherited penetration enters defence once. Extra penetration and enemy Defence changes use a ratio. Live enemy buffs remain separate. |
| Status effect damage | AttackPowerInCc eligible | Stun uptime weighting. Exact companion hit overlap is approximated. |
| Attack speed | AttackSpeed eligible | Rotation starts from the summon snapshot. Self buffs are additional. |
| Other eligible stats | SupporterDamage, HitChance, DebuffHitChance, DebuffResistIgnore and CoolTimeSpeed | No independent universal multiplier inferred. Unmodeled external modifiers and hit/miss behavior remain open. |
| Exclusions | Weakness, BuffDurationRatio, CoolTimeReduceRatio, CoolTimeReduce, all job and all-skill levels, BaseAttackMaxHitCount and SupporterDurationRatio lack IsSupporterStat | Weakness is target-side. Summon duration changes the owner's summon timer. Player skill levels and cooldown reduction do not automatically transfer. |

All 16 classes start from a class-specific 100% basic hit with neutral mastery arguments. The audit confirms the transfer list and branch arithmetic. It cannot prove each class-specific composite multiplier belongs in that hit unit. The workbook compatibility path retains the original fixed level factors.
