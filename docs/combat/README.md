# Combat optimizer maintenance guides

Start with the symptom. Each guide links to the implementation, evidence or tests needed to investigate it. Paths in shell examples assume the repository root.

| Question | Guide |
| --- | --- |
| Does a World Boss replay match the meter and companion table? | [Recording validation](validation.md) |
| How do I compare a recorded debuff or shield break? | [Encounter replay](replay.md) |
| Why did a single hit change? | [Damage, defence and crits](damage.md) |
| How do I change a skill or check level scaling? | [Class models and growth](classes.md) |
| How many monsters does one extra basic target help defeat? | [Breakthrough replay](breakthrough.md) |
| When does the boss arrive or become vulnerable? | [Encounter phases, stuns and KO](encounters.md) |
| Why was a skill skipped or delayed? | [Cast order, cooldowns and MP](rotation.md) |
| Can FP Mage and Blaze Wizard land four stuns? | [Companion summons](companions.md) |
| Which hits trigger a passive or survive a phase change? | [Impacts and persistent effects](effects.md) |
| Why did an artifact ranking change? | [Timed artifacts and stacking](artifacts.md) |
| Which buff can Peach remove and when? | [Boss mapping and World Boss](bosses.md) |
| How do I reproduce a UI issue or verify a release? | [API, browser and regression checks](integration.md) |

For a DPS discrepancy, compare the same profile at four points in order. Check resolved stats, one hit, the event schedule and finally the total. Record the first difference in a focused regression case. Keep observed timings, decoded rules and optimizer assumptions distinct when updating [combat evidence](../../engine/COMBAT_EVIDENCE.md), [Peach evidence](../../engine/PEACH.md) or [known gaps](../../KNOWN_GAPS.md).
