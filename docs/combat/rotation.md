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

The [stat table](../../engine/sensitivity.py) evaluates increases of 5, 10 and 20 levels, divides each gain by its step and averages the three values. A level has two sides: the damage it brings and the MP it costs (every skill's MP cost grows with the same level, by the model's own `mpFactors` ratio, and MP Eater's recovery with it).

For a mage with a Total MP in a timed fight (Element Amplification, no Icy Soul Rock, no Bishop pulse) the two sides are read separately ([`mp_pressure.py`](../../engine/common/mp_pressure.py), KNOWN_GAPS "MP rows priced by analytic MP pressure 2026-12-25"):

* the DAMAGE is a model run of the changed level with the MP economy (costs, MP Eater) held at the baseline's levels: a clean number, because the casts, the pool and the potions are the baseline's;
* the MP cost is read on the plan's own events. The plan's pool trace is a sawtooth (the potion refills it every 12 s). A level makes each cycle drain a little more (`rho` = the new net drain over the old, from the plan's own casts at the new costs), so Element Amplification's 35 % line, which an event meets when its pool is below `C - 0.65 C' / rho` on the baseline trace, slides up along the same trace. The damage events of the plan below the line lose `fd / (100 + fd)` of their damage (the model's own accounting, `event_damage.amp_factor`), so each row moves by its events' share below the line. The rule is the owner's: assume the burst skills are placed in the right window by the plan, and price the basic attack, the procs and the DoT ticks. The bursts of a cooldown skill's cast never pay (`mp_pressure.burst_rows`, read from the model's own data): its direct hits (the cast table's basic flag and cooldown, the rows the model does not compute as periodic ticks) and the field / delayed row the class links to it (`FIELD_ROWS`: Mist Eruption, the second burst of Poison Mist; another class's delayed field burst follows the same rule). The basic attack's hits, the procs (Ignite, Elemental Drain, Meteor proc ...) and the ticks of the DoT and summon rows (a burst skill's own DoT row and Ifrit too) pay. MP Eater is a dice roll, so an event's pool is the expected trace plus noise (sd about 900 MP at the end of a cycle) and an event is below the line with the probability the dice give it: the price is a smooth, monotone function of Total MP.

A STARVED pool (the plan's own potion cycles cannot pay every basic attack the unlimited-MP rotation wants) is priced by the owner's simplification: skills are cast exactly as the plan has them and the shortfall is paid by dropping basic attacks only - the pool pays `(pool + regen + MP Eater's recovery of the skill casts - their cost) / (a basic attack's net MP)` basic attacks per cycle (with MP Eater's dice as the smoothing), a level / a faster caster / a smaller pool changes that count, and the DPS moves by the basic attacks gained or lost (the Basic Attack row and the procs they trigger; nothing else). A level then costs as many basic attacks as its damage brings and reads 0 at a deeply starved pool; a point of pool is worth more the less pool there is.

The Stat values rows of the levels and of Attack Speed never read MORE at a smaller pool (owner: "once a level costs more than it brings it reads 0 and stays 0 at smaller pools"): each is the monotone envelope over the pool - the lower of its own reading and the reading of the same plan with 1.5 % of Total MP more pool, 3 %, ... up to the pool at which every basic attack is paid (the character's funded edge; no envelope at or above it) - computed with the same analytic price, no model build. The Max MP rows are not part of it.

The Cubes and Equipment compare tabs price skill-level lines as if the MP were unlimited (the damage of the level with the baseline's MP economy held): an MP shortage is fixed with MP, not with gear. The Stat values rows keep the MP price.

The result is not a replay of the plan at the changed level, so no pinned cast idles and no cast crosses a window edge. The same function prices the Max MP rows (a bigger pool slides the line down), the Attack Speed row (the drain of a faster caster) and the cube / Equipment compare lines of those stats. It converges to the unlimited-MP value once the pool is about 2 sd above the line, which is a little beyond the model's `mp_sweet_spot` (the least pool at which the EXPECTED trace keeps every attack cast above the line). The other rotation stats (Buff Duration, Cooldown Decrease, Summoning Time) and every character without the price (no Element Amplification, Icy Soul Rock, a Bishop pulse, Chapter Hunt, Average mode) keep the carried-plan probes, played also with the carried plan's pins loosened (`PROBE_PIN_SLACK`: a basic attack may run a quarter of its length past a pinned cast instead of idling for it) and the row takes the better of the two.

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
