# Cast order, cooldowns and MP

The calculator uses [timeline.py](../../engine/common/timeline.py) for finite rotations. The browser displays the server rotation through [CastPlanner](../../web/src/components/CastPlanner.tsx). Restart the API after editing the tables because Python loads them at import.

## Follow one cast

1. In `player_actions`, check unlock, learned level, cooldown reduction and cost. A fixed skill pays its listed MP. Other skills pay floor(base MP × factor / 1,000), indexing [mpFactors.json](../../web/src/lib/mpFactors.json) by learned level minus one, clamped to 0–999. Element Amplification applies after base cost scaling. The client multiplies by 1,100 and truncates after dividing by 1,000. At 65 MP the cost is 71. Test both 70 and 71 available MP. Animation and release rounding remain separate.
2. In `rotate`, compare the cooldown group's ready time with the current clock. With a positive MP capacity a skill must be affordable. Zero capacity disables this budget check. Check initial MP, recovery interval and the potion rule (`trigger_for` / `potion_trigger` in timeline.py: the first potion at the class's constant trigger, every later one when the 12 s cooldown is over) when a cast disappears.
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

The [stat table](../../engine/sensitivity.py) evaluates increases of 5, 10 and 20 levels, divides each gain by its step and averages the three values. A higher cost can invalidate a held cast choice (the MP potion is the constant rule of the character: it follows the changed cost by itself). When a timed probe loses damage with the baseline plan, the optimizer also tries a fresh plan at the new level. It uses the higher of the two results, including a negative return if both lose damage.

Every such probe is also played with the carried plan's pins loosened (`PROBE_PIN_SLACK`: a basic attack may run a quarter of its length past a pinned cast instead of idling for it) and the row takes the better of the two: the carried plan of a probe whose costs shift the basic-attack grid by a few milliseconds otherwise idles for ~0.6 s at a pin, which read as an MP effect (owner profile, +20 levels: four idle gaps = 2.4 % of the DPS). What stays is the real cost of the pool: more basic attacks below Element Amplification's 35 % line (about 0.1 % each) and 7 % slower casting there. The Attack Speed stack adds the same effect for a faster caster ([`mp_pressure.py`](../../engine/common/mp_pressure.py)). (A rotation-level rule that held a skill back for a potion due soon, `timeline.MP_DEFER`, was deleted on 2026-12-25: the placement search already places skills inside the Element Amplification windows.)

For regression checks use [the low MP cases](../../tests/golden/test_mp_low_and_levels.py) and [the MP-aware tests](../../tests/golden/test_mp_aware_rotation.py). On 28-9 the nominal endpoint is 35.604 seconds. Compare the last funded hit before that cutoff with each plan before attributing the change to the damage coefficient.

## When to wait for Old Music Box

Open **Calculator → Scored rotation**. A hold labeled “Old Music Box at 9.65 s” targets a buff timing. The skill may start earlier so that its first hit lands near that time. A note saying the box was also active at the first event indicates overlap with a hold selected for another reason. A separate summon recommendation shows the expected Attack bonus captured at summon.

The [Music Box search](../../engine/common/music_placement.py) runs after the regular planner for a timed fight with a reachable proc. It keeps the existing plan as its starting score.

| Encounter | First buff time tested | Reason |
| --- | --- | --- |
| World Boss | 9.65 s (then 44.65 s) | First Attack Down at its average time (9.45 s) plus the 200 ms queue |
| Weapon Dungeon | 7.1 s | First grounded stun plus the queue |
| Chapter Boss or matching finale | Scheduled accepted debuff plus 200 ms | Current estimates use a single nominal schedule for each chapter |

Each rising window is one sharp moment at its nominal time (owner, 2026-12-22): the bonus is nothing before the contact plus 200 ms and the full bonus for the buff duration after it. The score has no timing average, so an attack aimed at that moment receives the bonus. A refresh that maintains uninterrupted coverage creates no new opening. Explicit application replays use their own rising buff times.

1. Compare opening bursts and individual attack holds. Ordinary basics fill idle time. The engine accounts for cooldowns, animation locks, MP, later impacts and the fight cutoff.
2. Check later activations and overlaps with Hexagon Necklace stacks, knockdowns and Peach’s extra Weakness. Recompute the rotation because moving an attack can change when Peach dispels. For nearby Peach outcomes, the likeliest timing in each five-second cluster supplies a candidate. The score retains the distribution.
3. With the best attack schedule, compare companion summons at activation and overlapping effect times. Keep the six-second minimum and honor explicit summon pins. A stronger snapshot can still lose if waiting costs too much companion damage.

Production can carry two candidates into these passes, one from the original
search and one from the attack-first pipeline. Each can spend up to 24
evaluations on Music Box attack placement and 12 on summon choices. On World
Boss, support alignment can try 15 player holds and eight more summon times
per candidate. After the final ordering and polish, up to six additional
summon times test one to three seconds before each knockdown, including
summons too late to use the full duration. This last comparison keeps the
player holds. The companion always runs on auto. A manual summon pin prevents
the search from moving it.

These bounds limit the search cost. Other combinations of holds and summons
can still win. See the [benchmark and summon audit](../../tests/benchmark_windows.md)
for the profile, assumptions and replay instructions.

Run `.venv/bin/python tests/golden/test_music_box.py` for focused checks and `.venv/bin/python tests/golden/check_music_box_plans.py` for comparisons against the ordinary planner with the same artifacts equipped.
