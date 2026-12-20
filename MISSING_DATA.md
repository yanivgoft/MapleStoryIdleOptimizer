# Missing data - to gather later (owner list)

## Resolved or intentionally modeled

- **3. Element Amplification** uses integer truncation after applying the cost ratio. Covered by the MP boundary tests.
- **4. Burning Magic** unlocks at 66. At 98 the model assumes the eligible mastery was purchased. Incoming damage mitigation remains outside outgoing DPS.
- **5. Brain Scrambler** has one OnAttack opportunity per eligible target.
- **6. Divine Protection** is permanent. Use graph 22, base 250 per thousand. Only the difference between the two truncated values enters a skill-level comparison.
- **7. Nonlinear factors** matched all 6,300 recovered cells. Run `python3 data/porting/skill_progression.py ROWS --check` to verify the generated data against a decoded directory.
- **10. Ring of Cycles and Bottle of Emotion** retain linear scoring and per-point values by owner decision. Players can target the milestones themselves.

## Open measurements and decisions

Keep the original item numbers for cross-references. Priorities are H for high impact, M for moderate and L for low. Run `python3 tests/run_all.py --build` after changing scoring.

| # | Item | What we need | Where it lives now | Assumed today | Pri |
|---|------|--------------|--------------------|---------------|-----|
| 1 | Shield lifetime | Validate maximum HP, recast and same-tick behavior for 31-15 and 44-20. | [Replay](docs/combat/replay.md) handles pool depletion from recorded final damage. | 10% removable and 25% fixed respectively. No default duration. | M |
| 8 | Levels below 100 | Verify early basic attacks, passive ownership and mastery choices. | [Requirements](data/skill-unlocks.csv) for 16 jobs, 496 skills and 928 mastery nodes. | Explicit cast gates checked. Six Blaze Wizard gates corrected. Blank requirements remain unspecified. | L |
| 9 | Encounter clocks | Measure early rush endpoints and interruptions to boss chains. | [Encounter clocks](docs/combat/encounters.md) | Chapter limits and neutral World Boss down factor 1.955 confirmed. Enhancement nominal 20.6–24.6 s, currently 21–25 s. | M |
| 11 | PvP opponent | Opponent class / defensive skills / crit resistance: deliberately NOT modelled (no general build) | - | single target with typed Defense | - |
| 12 | Arkarium Statue (Unique artifact, game update 2026-12-17) | Effect text, whether any of it applies to the modelled content (World Boss, Chapter Boss / Hunt, Breakthrough, Hero Dungeon, PvP ...) and the star 0..5 values (and potential lines if they differ from other Unique artifacts) | `engine/data/artifacts_extra.py` (`EXTRA_NO_DPS_EFFECT`), `web/src/lib/artifacts.ts` (`EFFECTS`), `KNOWN_GAPS.md` "Arkarium Statue" | owner: no effect in any modelled content -> no-DPS-effect artifact (equipping it changes nothing); NO star values invented (no table, like Zakum's Stone Piece); default star 3 / 2 potential lines as for every Unique artifact | L |
| 13 | Breakthrough boss walk-in time | Seconds between the boss appearing (scheduled 19 s from chapter 3) and it standing in reach, i.e. when stuns and boss-only effects can start; the old "Boss walk before stuns" input was removed 2026-12-17 (Codex will fill the real value) | `engine/data/encounters.py` `WALK_IN_S` | 1 s: normal-monster phase 19 + 1 = 20 s, boss phase 19 s (16.5 s from chapter 39); total fight 39 s / 36.5 s unchanged | M |
| 14 | Typical Total MP by level | A Total MP (preset page) at several levels / gear stages, per class family if it differs | `engine/data/mp_defaults.py` `DEFAULT_TOTAL_MP` | constant 30,000 (a little above the largest MP sweet spot of any class at level 200: 24,250); used while a request / old profile has no Total MP (0 = unlimited is dropped for the app) | M |
| 15 | Old Music Box | Verify actual recipients, stun eligibility, cleanse delay and refreshes for each content. | [Candidates](data/boss-candidates.csv) and [replay](docs/combat/replay.md) | Existing web estimates retained. Calibrated replays use individual eligible applications and cooldowns. | M |

## Inputs that are not preset-page numbers (owner to decide)

Owner principle (2026-12-17): the user may give only numbers he can SEE on the in-game preset page (stats, levels, Total MP ...) plus plain choices (content, chapter / stage, companion); everything else the model should know.  Audit of what is still asked, nothing removed yet (recommendations only):

| Input | What it does | Could the model derive it? | Recommendation |
|-------|--------------|----------------------------|----------------|
| `first_down` "First boss knockdown" (World Boss, Enhancement Dungeon) | Second the first KO window starts (default 24 s / 21 s; World Boss repeats every 35 s) | Partly: it is boss script timing, not player-dependent except that targeting can delay it; the defaults are Codex's reading of the scripts | Remove; keep 24 / 21 as constants in a data module (a MISSING_DATA row for the measured values) |
| `exp_extensions` "EXP time bonuses earned" (EXP Dungeon) | 22 s + 4 s per bonus (0-5); "Estimated" = 40 s average | Yes in principle (a function of how fast the player kills; the model could take the bonuses from its own kill-rate), today an assumption | Remove; keep the 40 s estimate (or derive from DPS later) |
| `max_enemies_hit` "Max Enemies In Range" (EXP / Equipment Dungeon, Chapter Hunt, Breakthrough, Hero Dungeon) | Caps the normal-monster targets of area skills (999 = no limit; blank = uncapped) | Mostly: the pack size of each content is a game constant; the real limit is the player's position / range, which the model cannot know | Remove and use the content's own pack size (MISSING_DATA row: enemies per pack per content) |
| `boss_normal_weight_choice` "Boss/Normal Emphasis" (Breakthrough, Hero Dungeon) | Time weight of the normal-monster vs boss branch in the blended Total DPS (70 / 60 / 50 / 40 / 30 % normal) | It is a statement of what the player cares about (clear speed vs boss damage), not a fact; the two phase lengths are known (20 s / 19 s from the walk-in rule) | Keep as a plain choice, or replace by the actual time split of the fight (20 / 19 s) and drop the dropdown (owner's decision: it changes the meaning of "Total DPS") |
| `mp_regen` "MP recovery per second" | MP the character regains per second in the rotation | No (a stat of the character) but it IS shown on the in-game stats page | Keep (preset-page number) |
| `mp_pct_equips` "MP % from equipment" | Splits Total MP into flat and % so that Max MP % / flat stats can be priced | The game does not show the split, so it cannot be read from the page | Keep for now (needed only for Max MP pricing); or drop the Max MP stat values and this input together |
| `resist_ignore` "Ignore Debuff Resistance" (Breakthrough) | Points against the rush boss's 40 resistance (stun duration) | It is a character stat; whether it appears on the preset page is unconfirmed | Keep if it is on the preset page, else remove (owner to confirm) |
| `world_boss_stage` "World Boss Stage" | Picks the World Boss defense / duration (stages 1-2 37 s, 3-20 75 s) | It is a plain content choice (like chapter / stage) | Keep |
| `pvp_fight_length` "PvP Fight Length" | Duel length (default 15 s, capped 30 s) | No (depends on both players), but it is a plain choice of scenario | Keep, or fix at 15 s |
| `incoming_hit_rate` "Incoming Hit Rate" (Night Lord, Shadower) | Hits per second the character takes; drives Shadow Shifter's counterattack (20 % per hit) | Could be derived from the boss's attack pattern per content (a data table), not from the character | Remove; replace by a per-content boss attack rate (MISSING_DATA row) |
| `companion_summon_time_increase_pct` | Summoning time % of boots lines / artifacts for the companion duration | It is a stat (potential lines / Arwen's shoes), but the preset page may not show it separately | Keep (stat), owner to confirm it is on the page |
| Cast planner controls | The "Scored rotation" panel has no inputs any more (the projectile distance box was removed 2026-12-17) | - | none |
| Companions tab: levels | Level of each owned companion | It is shown in game | Keep |
| Cubes / Equipment / Artifacts tabs | Gear lines, artifact stars / potentials the user owns | They are read from the game screens | Keep |
| Sensitivity extras (`companion_comparison_level`, `artifact_stars`, ...) | What-if levels / stars for the gain tables | They are what-ifs, not facts | Keep |
