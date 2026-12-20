# Cast order, cooldowns and MP

The calculator uses [timeline.py](../../engine/common/timeline.py) for finite rotations. The browser displays the server rotation through [CastPlanner](../../web/src/components/CastPlanner.tsx). Restart the API after editing the tables because Python loads them at import.

## Follow one cast

1. In `player_actions`, check unlock, learned level, cooldown reduction and cost. A fixed skill pays its listed MP. Other skills pay floor(base MP × factor / 1,000), indexing [mpFactors.json](../../web/src/lib/mpFactors.json) by learned level minus one, clamped to 0–999. Element Amplification applies after base cost scaling. The client multiplies by 1,100 and truncates after dividing by 1,000. At 65 MP the cost is 71. Test both 70 and 71 available MP. Animation and release rounding remain separate.
2. In `rotate`, compare the cooldown group's ready time with the current clock. With a positive MP capacity a skill must be affordable. Zero capacity disables this budget check. Check initial MP, recovery interval and the optional potion rule (`potion_threshold` in timeline.py) when a cast disappears.
3. Record start, animation release and each event in milliseconds. The group becomes ready at start plus adjusted cooldown. A cast starting at 2,000 with a 600 ms animation and 3,000 ms cooldown is ready at 5,000. Another animation or low MP can delay actual use.
4. Check [impact timing](effects.md) before counting damage. The final cast may start in time while its last event misses the fight.

## Compare browser and server

Use identical skill order, speed windows and MP. Find the first differing cast, then compare its previous release, group readiness and balance. Test exactly enough MP and one MP short. Run the [MP model tests](../../tests/golden/test_mp_model.py) and the [API timeline cases](../../api/tests/test_timeline.py).

## Before level 100

The [basic attack resolver](../../engine/common/early.py) selects the latest unlocked basic from the player's cast list. The damage row keeps its key across job changes, so integrations should use the displayed name when describing the attack. Check levels 1, 30, 60, 99 and 100 when changing the resolver.

| Job | Base coefficient | Hits | Base normal target limit |
| --- | ---: | ---: | ---: |
| First | 26% | 2 | 3 |
| Second | 40% | 3 | 5 |
| Third | 80% | 5 | 6 |

### Mastery changes

The 16 classes share the same basic mastery increments. The calculation assumes every eligible node has been purchased. Job changes replace the prior basic and its mastery bonuses.

| Job | Damage increases by level | Boss damage | Additional targets | Extra damage line |
| --- | --- | --- | --- | --- |
| First | 12 +15%, 19 +20%, 26 +20% | None | 15 and 22 | None |
| Second | 32 +15%, 42 +20%, 52 +20% | 47 +15% | 37 | 56 |
| Third | 62 +10%, 66 +11%, 76 +12%, 80 +13%, 88 +14%, 92 +15% | 71 and 84 each +10% | None | 96 |

Energy Bolt hits one primary target and up to two others before masteries. Night Lord's Shuriken Burst hits one primary and up to four others. These linked operations exclude the original target, so duplicated mastery operations affect each recipient once. The optimizer combines them under one target cap. Actual splash coverage depends on grouping.

Run `python3 data/porting/check_early_masteries.py PATH_TO_DECODED_ROWS` to compare the level immediately before and after each of the 320 mastery nodes against its operation. The [progression checks](../../tests/golden/test_skill_progression.py) also test the resulting DPS for each type of mastery in every class.

Apply growth factor 21 at the corresponding job's input level. Stage estimates can reduce the normal target limit. The model still assumes eligible masteries are learned. Unlocking a cast can lower DPS in a finite fight by displacing a stronger basic or pushing a later hit outside the fight. The [level sweep explanations](../../tests/golden/native_level_allowlist.json) record those cases.

## Skill-level comparisons with limited MP

The [stat table](../../engine/sensitivity.py) evaluates increases of 5, 10 and 20 levels, divides each gain by its step and averages the three values. A higher cost can invalidate a potion or held cast choice. When a timed probe loses damage with the baseline plan, the optimizer also tries a fresh plan at the new level. It uses the higher of the two results, including a negative return if both lose damage.

For regression checks use [the low MP cases](../../tests/golden/test_mp_low_and_levels.py). On 28-9 the nominal endpoint is 35.604 seconds. Compare the last funded hit before that cutoff with each plan before attributing the change to the damage coefficient.
