# Missing data - to gather later (owner list)

## Resolved or intentionally modeled

- **3. Element Amplification** uses integer truncation after applying the cost ratio. Covered by the MP boundary tests.
- **4. Burning Magic** unlocks at 66. At 98 the model assumes the eligible mastery was purchased. Incoming damage mitigation remains outside outgoing DPS.
- **5. Brain Scrambler** has one OnAttack opportunity per eligible target.
- **6. Divine Protection** is permanent. Use graph 22, base 250 per thousand. Only the difference between the two truncated values enters a skill-level comparison.
- **7. Nonlinear factors** matched all 6,300 recovered cells. Run `python3 data/porting/skill_progression.py ROWS --check` to verify the generated data against a decoded directory.
- **10. Ring of Cycles and Bottle of Emotion** retain linear scoring and per-point values by owner decision. Players can target the milestones themselves.

- **11, 12 and 14.** Keep PvP opponent modeling, Arkarium Statue and the Total MP fallback unchanged by owner decision.
- **EXP Dungeon** assumes the player kills all five time-extension monsters. The default is 42 seconds. Explicit selections from zero to five remain valid.

- **Companions** snapshot player stats at summon, including active temporary bonuses. Treat this as settled.
- **8. Early progression** assumes every [eligible mastery](docs/combat/rotation.md) is purchased when its required level is reached.
- **Animation cancellation** is outside the planned rotation. Assume the player avoids cancellations.

## Measurements that would improve estimates

| # | Implemented | What to measure |
|---|---|---|
| 1 | [Shield depletion](docs/combat/replay.md) in timed chapters 31 and 44 | Validate tier HP, replacement on recast, simultaneous hits and actual depletion under different DPS. |
| 9 | [Encounter clocks](docs/combat/encounters.md) from stage geometry and observed KO starts | Capture interruptions, early wall times and actual KO starts. |
| 13 | Size-adjusted basic attack reach for 554 rush assignments | Check player movement, vertical alignment and individual skill reach against recordings. |
| 15 | [Old Music Box](docs/combat/replay.md) with Buff Duration Increase on scheduled boss debuffs | Validate which attacks can be dodged, random cleanse outcomes with multiple debuffs and actual cast times against recordings. Contacts (and the World Boss first cast, 8-10.9 s) are taken at their nominal average times, and every ready contact is taken (owner, 2026-12-22). |

## Inputs and overrides

New profiles use estimates where possible. Existing explicit values remain overrides. Clear a saved target cap or incoming rate to opt into automatic estimates.

| Input | What it does | Could the model derive it? | Recommendation |
|-------|--------------|----------------------------|----------------|
| `first_down` "First boss knockdown" (World Boss, Enhancement Dungeon) | Second the first KO window starts (default 24 s / 21 s; World Boss repeats every 35 s) | Partly: it is boss script timing, not player-dependent except that targeting can delay it; the defaults are Codex's reading of the scripts | Remove; keep 24 / 21 as constants in a data module (a MISSING_DATA row for the measured values) |
| `exp_extensions` | EXP duration | Five by default, including legacy Estimated | Override only for incomplete runs |
| `max_enemies_hit` | Normal target cap | Stage layout and basic range | Leave blank for automatic, 999 for uncapped |
| `boss_normal_weight_choice` "Boss/Normal Emphasis" (Hero Dungeon only since 2026-12-24) | Time weight of the normal-monster vs boss branch in every blended percentage (70 / 60 / 50 / 40 / 30 % normal) | Hero Dungeon: a statement of what the player cares about; its pack phase gathers buffs, the requirement is the boss kill, so it needs its own model (owner, 2026-12-23) and keeps the dropdown until then.  **Chapter Breakthrough: REMOVED, derived** (owner, 2026-12-23: "our math should do it on its own"): the weights follow from how far the character's baseline is from each goal (clear the pack, kill the boss) in the replay, `engine/common/goals.py`, KNOWN_GAPS "Breakthrough weights from the goal progress"; a saved profile / API client / Excel cell that still carries it for Breakthrough is accepted and ignored | Hero Dungeon: replace by its own goal model; Breakthrough: nothing to ask |
| `mp_regen` "MP recovery per second" | MP the character regains per second in the rotation | No (a stat of the character) but it IS shown on the in-game stats page | Keep (preset-page number) |
| `mp_pct_equips` "MP % from equipment" | Splits Total MP into flat and % so that Max MP % / flat stats can be priced | The game does not show the split, so it cannot be read from the page | Keep for now (needed only for Max MP pricing); or drop the Max MP stat values and this input together |
| Ignore Debuff Resistance | Rush boss stun duration | Only Zakum self-buffs 9703000 and 9709000 grant it in the reviewed tables | Removed from inputs. Player value stays zero. |
| `world_boss_stage` "World Boss Stage" | Picks the World Boss defense / duration (stages 1-2 37 s, 3-20 75 s) | It is a plain content choice (like chapter / stage) | Keep |
| `pvp_fight_length` "PvP Fight Length" | Duel length (default 15 s, capped 30 s) | No (depends on both players), but it is a plain choice of scenario | Keep, or fix at 15 s |
| `incoming_hit_rate` | Shadow Shifter | Damaging boss actions per second, fallback 1 | Leave blank for automatic. Zero means no hits |
| `companion_summon_time_increase_pct` | Summoning time % of boots lines / artifacts for the companion duration | It is a stat (potential lines / Arwen's shoes), but the preset page may not show it separately | Keep (stat), owner to confirm it is on the page |
| Cast planner controls | The "Scored rotation" panel has no inputs any more (the projectile distance box was removed 2026-12-17) | - | none |
| Companions tab: levels | Level of each owned companion | It is shown in game | Keep |
| Cubes / Equipment / Artifacts tabs | Gear lines, artifact stars / potentials the user owns | They are read from the game screens | Keep |
| Sensitivity extras (`companion_comparison_level`, `artifact_stars`, ...) | What-if levels / stars for the gain tables | They are what-ifs, not facts | Keep |
