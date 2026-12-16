# Follow-up to the combat-audit review: items B11-B14

Branch `claude/tests` (fork of `bfbb72b`).  Written 2026-12-16.  B11-B13 are INVESTIGATIONS: nothing in the engine was changed for them, every number below was
measured on this branch with the default inputs of each class and content type (Python 3.11, `PYTHONHASHSEED=0`).  B14 (Def Pen 100) was implemented; see the last section.
Values taken from the game client (tables, timings) were treated as given and not verified.

How "timed / Average" is measured everywhere below: `compute(inputs, timeline_mode="Timeline")["total_dps"] / compute(inputs, timeline_mode="Average")["total_dps"]` on the
same inputs (`defaults(content)`, level as stated).  The sweep for B11 covers 16 classes x 8 fixed-length contents x levels 40..200 step 5 = 4224 pairs, 4124 with Average DPS > 0 (PvP and Chapter Hunt
excluded: PvP is being reworked elsewhere, Chapter Hunt has no timed fight).  Raw data: reproducible with `tests/golden/convergence_measure.py::total_ratio`.

---------------------------------------------------------------------------------------------------------------------------------------------------------------

## B11. FP Mage Burning Magic steps, and timed vs Average unlock gating

### B11a. Burning Magic follows the stack steps 0 / 15 / 25 %

`engine/data/mage_rules.py::PER_STACK = ((98, 5), (66, 3))` (% Damage per stack; Burning Magic is assumed at 5 stacks in the averaged model), so the always-on multiplier is
**x1.00 below Lv66, x1.15 for Lv66-97, x1.25 from Lv98**.  Before the PR it was a flat `coeff_pct(50, 0, False, 3) * 5` = 25 % at every level (`main:engine/classes/fp_mage.py:197`).
The same table also drives Ice/Lightning Mage's Frozen Break / Frost Clutch (`mage_stack_bonus`, `ice_lightning_mage.py:253`).  Total DPS now / Total DPS with the old constant 5 %/stack
(default inputs, World Boss, Chapter Boss gives the same within 0.1 pp):

| level | FP Mage Average | FP Mage timed | I/L Mage Average | I/L Mage timed |
|---|---|---|---|---|
| 40 | 0.811 | 0.812 | 0.852 | 0.852 |
| 60 | 0.811 | **0.962** | 0.846 | 0.846 |
| 65 | 0.811 | 0.810 | 0.846 | 0.846 |
| 66 | 0.924 | 0.924 | 0.938 | 0.938 |
| 70 / 97 | 0.924 | 0.923 | 0.938 | 0.938 |
| 98 .. 200 | 1.000 | 1.000 | 1.000 | 1.000 |

Findings:
* The drop is exactly the step table: -19 % of Total DPS (FP, Lv<66), -7.6 % (Lv66-97), none from Lv98.  It applies in BOTH modes, so it is not a timed-vs-Average difference.
* Anomaly: in TIMED mode at exactly Lv50-62 the effect is only -3.6 % (measured at 35, 38, 45, 49: -18.7 %; 50, 51, 55, 62: -3.6 %; 63+: -18.7 %).  Row by row at Lv55-62 only Basic Attack,
  Ignite, Poison Breath and Elemental Drain exist and each moves 2-9 %; the window is exactly "Elemental Drain unlocked (50) but Poison Mist (63) not yet", and from Lv63 every row moves ~19 % again.  Cause not isolated (the timed poison clock normalises the
  stack factor by the 5-stack value, `poison.py:55`, so a level-dependent table interacts with it); it is a second, level-local timed-vs-Average inconsistency below Lv63.
* Not decided here whether 15 / 25 % is right in game (data table, taken as given); the only ground truth in the repo is `tests/golden/test_combat_audit.py::test_mage_stack_fields_and_mist`, which pins the steps.

### B11b. Timed vs Average, per class and level (the >5 % list)

Overall: **2174 of 4124 (53 %) pairs differ by more than 5 %**, 392 (9.5 %) by more than 20 %.  (4224 pairs minus 100 where the Average DPS is 0: Bishop / Shadower / Hero / Paladin below their first skills.)  By class:

| class | cases (8 contents x levels 40-200 step 5, Average DPS > 0) | outside 0.95..1.05 | outside 0.80..1.20 | ratio range | rows that dominate the deviating cases |
|---|---|---|---|---|---|
| fp_mage | 264 | 145 (55%) | 44 | 0.64 .. 1.15 | CREEPING_TOXIN x47, BASIC_ATTACK x46, MIST_ERUPTION x33 |
| hero | 254 | 161 (63%) | 23 | 0.34 .. 1.36 | RAGING_BLOW x110, BEAM_BLADE x22, RUSH x14 |
| ice_lightning_mage | 264 | 159 (60%) | 46 | 0.55 .. 1.41 | CHAIN_LIGHTNING x41, THUNDER_BOLT x38, FREEZING_BREATH x29 |
| blaze_wizard | 264 | 201 (76%) | 20 | 0.66 .. 1.14 | FINAL_ORBITAL_FLAME x160, FLAME_VORTEX x35, CINDER_MAELSTROM x6 |
| paladin | 254 | 113 (44%) | 27 | 0.67 .. 1.17 | BLAST x61, HEAVENS_HAMMER x19, CLOSE_COMBAT x15 |
| bowmaster | 264 | 110 (42%) | 28 | 0.80 .. 1.85 | HURRICANE x73, ARROW_PLATTER x21, PHOENIX x13 |
| bishop | 224 | 109 (49%) | 3 | 0.87 .. 1.26 | BIG_BANG x65, BAHAMUT x30, GENESIS x14 |
| dark_knight | 264 | 143 (54%) | 22 | 0.86 .. 1.27 | DARK_IMPALE x129, RUSH x11, GUNGNIRS_DESCENT x3 |
| marksman | 264 | 125 (47%) | 18 | 0.70 .. 1.62 | ARROW_ILLUSION x56, FROSTPREY x23, SNIPE x20 |
| buccaneer | 264 | 79 (30%) | 0 | 0.85 .. 1.05 | NAUTILUS_STRIKE x76, HOOK_BOMBER x3 |
| corsair | 264 | 173 (66%) | 43 | 0.70 .. 1.60 | BROADSIDE_SUSTAINED x53, EIGHT_LEGS_EASTON x39, NAUTILUS_STRIKE x38 |
| night_lord | 264 | 64 (24%) | 17 | 0.33 .. 1.52 | QUAD_STAR x19, GUST_CHARM x17, DARK_FLARE x15 |
| shadower | 224 | 172 (77%) | 16 | 0.75 .. 1.68 | CRUEL_STAB x133, DARK_FLARE x31, PHASE_DASH x7 |
| dawn_warrior | 264 | 200 (76%) | 37 | 0.67 .. 1.40 | CELESTIAL_VISION x154, COSMIC_MATTER_BLAST x18, COSMIC_SHOWER x10 |
| night_walker | 264 | 88 (33%) | 31 | 0.68 .. 1.78 | SHADOW_SPARK_EXPLOSION x68, SHADOW_STITCH x19, QUINTUPLE_STAR x1 |
| wind_archer | 264 | 132 (50%) | 17 | 0.67 .. 1.40 | SONG_OF_HEAVEN x54, SPIRALING_VORTEX x39, FAIRY_SPIRAL x37 |

By content (levels 100-200 only, i.e. without the low-level gating cases):

| content (levels 100-200 only) | median | 10th pct | 90th pct | share outside 0.95..1.05 |
|---|---|---|---|---|
| Chapter Boss | 1.009 | 0.958 | 1.115 | 38% |
| Breakthrough | 1.129 | 1.043 | 1.239 | 85% |
| EXP Dungeon | 1.018 | 0.932 | 1.119 | 43% |
| Equipment Dungeon | 1.018 | 0.932 | 1.119 | 43% |
| Weapon Dungeon | 1.043 | 0.945 | 1.142 | 53% |
| Enhancement Dungeon | 0.886 | 0.761 | 1.050 | 75% |
| Hero Dungeon | 1.062 | 0.924 | 1.158 | 75% |
| World Boss | 0.912 | 0.855 | 1.063 | 72% |

Reading: Breakthrough is almost always ABOVE Average (median +13 %: the timed model places casts inside the 36.5 s boss phase and counts the extra stun time), World Boss and
Enhancement Dungeon almost always BELOW (median -9 % / -11 %: KO windows, Defence Up uptime, MP).  Chapter Boss, EXP / Equipment / Weapon Dungeon are the best converged (median +1 % .. +4 %, but still 38-53 % of their pairs outside 5 %).

**Cause per case.**  For every deviating pair the row that moved most was taken (a throw-away script; `tests/golden/convergence_measure.py::total_ratio` returns the two largest).  Two kinds of
cause could be identified with evidence:

1. **Unlock gating (FP Mage only, verified).**  `fp_mage._Model.unlocked` applies `EARLY_UNLOCK = {IGNITE 35, POISON_BREATH 38, ELEMENTAL_DRAIN 50, POISON_MIST_* 63, CREEPING_TOXIN 69}`
   only when `self.content.timeline` is set; in Average mode those rows have no entry in `UNLOCK_LEVEL` and are "unlocked from the start".  So below Lv70 the Average model counts
   skills the character does not have yet.  The `skills[].unlocked` flag of the two results disagrees for FP Mage at Lv40-65 (48 of its 145 deviating cases show a mismatch among their three largest rows, Lv40-65; no other class has one).  Experiment (monkey-patched, not committed): apply `EARLY_UNLOCK` in Average mode too:

   | content | level | timed/Average now | timed/Average with the same gating in Average | Average DPS change |
   |---|---|---|---|---|
   | Chapter Boss | 40 | 0.723 | 0.901 | x0.80 |
   | Chapter Boss | 50-60 | 0.743 | 0.825 | x0.90 |
   | Chapter Boss | 66 | 0.842 | 0.894 | x0.94 |
   | World Boss | 40 | 0.685 | 0.865 | x0.79 |
   | World Boss | 50-60 | 0.695 | 0.777 | x0.89 |
   | Hero Dungeon | 40 | 0.645 | 0.915 | x0.71 |
   | all three | >= 70 | unchanged | unchanged | x1.00 |

   (The review quoted 0.76 for Chapter Boss Lv40; the current default inputs give 0.72.)  Gating explains most but NOT all of the low-level gap (0.90 remains at Lv40; Lv50-60 stay at 0.78-0.83
   because Average also has no Burning-Magic-free stack timing, see B11a).
2. **Cast-count / placement differences (all classes, attributed by the dominant row only).**  The dominant rows are cooldown skills whose cast COUNT or placement differs (Hero Raging Blow,
   Bowmaster Hurricane / Arrow Platter, Shadower Cruel Stab / Dark Flare, Dark Knight Dark Impale, Blaze Final Orbital Flame, Dawn Celestial Vision ...), a summon / DoT whose timed ticks differ,
   or a proc (Buccaneer / Corsair Nautilus, I/L Chain Lightning).  Examples: Bowmaster Breakthrough Lv80 Arrow Platter 143k -> 274k and Phoenix 82k -> 155k (the timed model fits two casts into
   the boss phase, Average counts one), Night Lord Breakthrough Lv80 Dark Flare 228k -> 433k, Night Lord Enhancement Dungeon Lv40 Gust Charm 14.2k -> 4.6k (the timed model's MP / rotation never casts it
   at the Average rate), Hero Enhancement Dungeon Lv80 Rush 16.3k -> 5.6k.  These are the differences of a closed-form estimate against a simulated rotation; I did NOT audit each one for
   correctness.

Full list of the deviating levels (|timed/Average - 1| > 5 %, levels in steps of 5; "worst" = the ratio furthest from 1 and its level):

| class | content | levels with timed/Average outside 0.95..1.05 | worst ratio (level) | dominant row(s) of the deviating cases |
|---|---|---|---|---|
| fp_mage | Chapter Boss | 40-70 | 0.72 (45) | CREEPING_TOXIN x4, ELEMENTAL_DRAIN x2 |
| fp_mage | Breakthrough | 40-65, 75-200 | 0.71 (40) | BASIC_ATTACK x26, CREEPING_TOXIN x6 |
| fp_mage | EXP Dungeon | 40-70 | 0.64 (45) | CREEPING_TOXIN x6, BASIC_ATTACK x1 |
| fp_mage | Equipment Dungeon | 40-70 | 0.64 (45) | CREEPING_TOXIN x6, BASIC_ATTACK x1 |
| fp_mage | Weapon Dungeon | 40-100, 110 | 0.77 (45) | BASIC_ATTACK x7, CREEPING_TOXIN x6 |
| fp_mage | Enhancement Dungeon | 40-70, 105-200 | 0.69 (45) | MIST_ERUPTION x17, CREEPING_TOXIN x6 |
| fp_mage | Hero Dungeon | 40-70, 130-200 | 0.64 (45) | BASIC_ATTACK x8, CREEPING_TOXIN x7 |
| fp_mage | World Boss | 40-80, 105-200 | 0.68 (45) | MIST_ERUPTION x16, CREEPING_TOXIN x6 |
| hero | Chapter Boss | 65-95, 110-115 | 0.90 (65) | RUSH x7, RAGING_BLOW x2 |
| hero | Breakthrough | 40-200 | 1.36 (40) | RAGING_BLOW x21, FLASH_SLASH x6 |
| hero | EXP Dungeon | 100, 120, 135-200 | 1.06 (100) | RAGING_BLOW x16 |
| hero | Equipment Dungeon | 100, 120, 135-200 | 1.06 (100) | RAGING_BLOW x16 |
| hero | Weapon Dungeon | 100, 110-115, 135-200 | 1.07 (100) | RAGING_BLOW x17 |
| hero | Enhancement Dungeon | 65-95, 105, 120-135, 160-200 | 0.34 (65) | RAGING_BLOW x10, BEAM_BLADE x6 |
| hero | Hero Dungeon | 40-60, 70-85, 100, 110-200 | 0.85 (40) | RAGING_BLOW x20, FLASH_SLASH x5 |
| hero | World Boss | 65-105, 120-135, 170-200 | 0.67 (95) | RAGING_BLOW x8, BEAM_BLADE x7 |
| ice_lightning_mage | Chapter Boss | 45, 80-85, 100, 115-130, 140-200 | 0.92 (80) | CHAIN_LIGHTNING x18, THUNDER_SPHERE x2 |
| ice_lightning_mage | Breakthrough | 40-65, 90-200 | 1.41 (200) | ELQUINES x13, FREEZING_BREATH x7 |
| ice_lightning_mage | EXP Dungeon | 45 | 0.94 (45) | THUNDER_BOLT x1 |
| ice_lightning_mage | Equipment Dungeon | 45 | 0.94 (45) | THUNDER_BOLT x1 |
| ice_lightning_mage | Weapon Dungeon | 40-45, 100-200 | 0.90 (45) | CHAIN_LIGHTNING x21, THUNDER_BOLT x2 |
| ice_lightning_mage | Enhancement Dungeon | 40-200 | 0.57 (45) | FREEZING_BREATH x18, THUNDER_BOLT x11 |
| ice_lightning_mage | Hero Dungeon | 50-65, 80-85, 100, 140-200 | 1.11 (200) | ELQUINES x13, THUNDER_BOLT x4 |
| ice_lightning_mage | World Boss | 40-70, 80-95, 105-200 | 0.55 (45) | FROZEN_ORB x15, THUNDER_BOLT x12 |
| blaze_wizard | Chapter Boss | 100-200 | 1.13 (200) | FINAL_ORBITAL_FLAME x21 |
| blaze_wizard | Breakthrough | 40-200 | 0.77 (40) | FINAL_ORBITAL_FLAME x21, FLAME_VORTEX x12 |
| blaze_wizard | EXP Dungeon | 100-200 | 1.13 (135) | FINAL_ORBITAL_FLAME x21 |
| blaze_wizard | Equipment Dungeon | 100-200 | 1.13 (135) | FINAL_ORBITAL_FLAME x21 |
| blaze_wizard | Weapon Dungeon | 100-200 | 1.13 (200) | FINAL_ORBITAL_FLAME x21 |
| blaze_wizard | Enhancement Dungeon | 40-60, 70-95, 125-200 | 0.67 (40) | FINAL_ORBITAL_FLAME x16, CINDER_MAELSTROM x6 |
| blaze_wizard | Hero Dungeon | 40-65, 105-200 | 1.10 (135) | FINAL_ORBITAL_FLAME x20, FLAME_VORTEX x6 |
| blaze_wizard | World Boss | 40-95, 110-200 | 0.66 (50) | FINAL_ORBITAL_FLAME x19, FLAME_VORTEX x12 |
| paladin | Chapter Boss | 100-105 | 1.09 (100) | BLAST x2 |
| paladin | Breakthrough | 40-70, 90-200 | 0.77 (40) | BLAST x21, CLOSE_COMBAT x7 |
| paladin | EXP Dungeon | 100 | 1.05 (100) | BLAST x1 |
| paladin | Equipment Dungeon | 100 | 1.05 (100) | BLAST x1 |
| paladin | Weapon Dungeon | 100, 110, 120 | 0.90 (110) | BLAST x1, HEAVENS_HAMMER x1 |
| paladin | Enhancement Dungeon | 70-90, 100, 110-200 | 0.67 (90) | HEAVENS_HAMMER x17, NOBLE_DEMAND x7 |
| paladin | Hero Dungeon | 40-70, 90, 100-200 | 1.13 (65) | BLAST x21, CLOSE_COMBAT x5 |
| paladin | World Boss | 90-95, 105-200 | 0.81 (95) | BLAST x13, DIVINE_MARK_MAIN x4 |
| bowmaster | Chapter Boss | none | 0.97 (105) |  |
| bowmaster | Breakthrough | 40-45, 65-200 | 1.85 (95) | HURRICANE x16, ARROW_PLATTER x10 |
| bowmaster | EXP Dungeon | none | 0.97 (105) |  |
| bowmaster | Equipment Dungeon | none | 0.97 (105) |  |
| bowmaster | Weapon Dungeon | 105 | 0.94 (105) | ARROW_STREAM x1 |
| bowmaster | Enhancement Dungeon | 65-95, 105-200 | 0.80 (105) | HURRICANE x20, PHOENIX x4 |
| bowmaster | Hero Dungeon | 65, 85-200 | 1.18 (95) | HURRICANE x17, PHOENIX x7 |
| bowmaster | World Boss | 65-95, 105-200 | 0.85 (200) | HURRICANE x20, ARROW_PLATTER x7 |
| bishop | Chapter Boss | 100-130, 140-200 | 1.09 (120) | GENESIS x13, BIG_BANG x7 |
| bishop | Breakthrough | 100-200 | 1.26 (130) | BAHAMUT x15, BIG_BANG x6 |
| bishop | EXP Dungeon | 100, 110-125 | 1.06 (110) | BIG_BANG x5 |
| bishop | Equipment Dungeon | 100, 110-125 | 1.06 (110) | BIG_BANG x5 |
| bishop | Weapon Dungeon | 100-130 | 1.19 (110) | BIG_BANG x7 |
| bishop | Enhancement Dungeon | 100, 110, 135-200 | 1.08 (100) | BIG_BANG x15, GENESIS x1 |
| bishop | Hero Dungeon | 100-200 | 1.15 (130) | BAHAMUT x15, BIG_BANG x6 |
| bishop | World Boss | 135-200 | 0.87 (135) | BIG_BANG x14 |
| dark_knight | Chapter Boss | 100-200 | 1.13 (105) | DARK_IMPALE x21 |
| dark_knight | Breakthrough | 90-200 | 1.27 (115) | DARK_IMPALE x21, RUSH x2 |
| dark_knight | EXP Dungeon | 100-200 | 1.16 (105) | DARK_IMPALE x21 |
| dark_knight | Equipment Dungeon | 100-200 | 1.16 (105) | DARK_IMPALE x21 |
| dark_knight | Weapon Dungeon | 100-200 | 1.25 (105) | DARK_IMPALE x21 |
| dark_knight | Enhancement Dungeon | 100-105, 115 | 1.16 (100) | DARK_IMPALE x3 |
| dark_knight | Hero Dungeon | 70, 90-200 | 1.19 (115) | DARK_IMPALE x21, RUSH x3 |
| dark_knight | World Boss | 70-95, 120-125, 135 | 0.86 (70) | RUSH x6, GUNGNIRS_DESCENT x3 |
| marksman | Chapter Boss | none | 0.95 (100) |  |
| marksman | Breakthrough | 40-60, 70-100, 110-200 | 1.62 (95) | ARROW_ILLUSION x19, FROSTPREY x7 |
| marksman | EXP Dungeon | 100 | 0.95 (100) | EMPOWERED_PIERCING_ARROW x1 |
| marksman | Equipment Dungeon | 100 | 0.95 (100) | EMPOWERED_PIERCING_ARROW x1 |
| marksman | Weapon Dungeon | 65-110 | 0.70 (65) | BOLT_BURST x10 |
| marksman | Enhancement Dungeon | 70-200 | 0.84 (110) | SNIPE x20, FROSTPREY x6 |
| marksman | Hero Dungeon | 65-100, 110-200 | 1.36 (95) | ARROW_ILLUSION x18, FROSTPREY x7 |
| marksman | World Boss | 40-55, 85-200 | 0.87 (110) | ARROW_ILLUSION x19, COVERING_FIRE x4 |
| buccaneer | Chapter Boss | none | 0.96 (200) |  |
| buccaneer | Breakthrough | 110-115 | 1.05 (110) | HOOK_BOMBER x2 |
| buccaneer | EXP Dungeon | 115-200 | 0.89 (200) | NAUTILUS_STRIKE x18 |
| buccaneer | Equipment Dungeon | 115-200 | 0.89 (200) | NAUTILUS_STRIKE x18 |
| buccaneer | Weapon Dungeon | 100 | 1.05 (100) | HOOK_BOMBER x1 |
| buccaneer | Enhancement Dungeon | 105-200 | 0.85 (200) | NAUTILUS_STRIKE x20 |
| buccaneer | Hero Dungeon | none | 1.05 (65) |  |
| buccaneer | World Boss | 105-200 | 0.87 (200) | NAUTILUS_STRIKE x20 |
| corsair | Chapter Boss | 40-60, 70-95 | 0.86 (85) | SIEGE_BOMBER x6, SWIFT_FIRE x5 |
| corsair | Breakthrough | 40-200 | 1.23 (40) | EIGHT_LEGS_EASTON x21, SWIFT_FIRE x12 |
| corsair | EXP Dungeon | 105, 120-200 | 0.87 (105) | NAUTILUS_STRIKE x18 |
| corsair | Equipment Dungeon | 105, 120-200 | 0.87 (105) | NAUTILUS_STRIKE x18 |
| corsair | Weapon Dungeon | 110-200 | 0.79 (200) | BROADSIDE_SUSTAINED x19 |
| corsair | Enhancement Dungeon | 40-200 | 1.60 (65) | BROADSIDE_SUSTAINED x19, BLACKBOOT_BILL x6 |
| corsair | Hero Dungeon | 65, 115-200 | 1.10 (200) | EIGHT_LEGS_EASTON x17, SIEGE_BOMBER x1 |
| corsair | World Boss | 65-80, 105, 120-200 | 0.85 (200) | BROADSIDE_SUSTAINED x14, SIEGE_BOMBER x4 |
| night_lord | Chapter Boss | none | 1.01 (100) |  |
| night_lord | Breakthrough | 70-90 | 1.52 (80) | DARK_FLARE x5 |
| night_lord | EXP Dungeon | none | 1.03 (200) |  |
| night_lord | Equipment Dungeon | none | 1.03 (200) |  |
| night_lord | Weapon Dungeon | 105 | 0.94 (105) | QUAD_STAR x1 |
| night_lord | Enhancement Dungeon | 40-200 | 0.33 (40) | QUAD_STAR x17, GUST_CHARM x16 |
| night_lord | Hero Dungeon | 40, 80-95 | 1.09 (40) | DARK_FLARE x4, GUST_CHARM x1 |
| night_lord | World Boss | 70-95, 135-200 | 0.82 (80) | SHOWDOWN x13, DARK_FLARE x6 |
| shadower | Chapter Boss | 75-90, 100-200 | 1.14 (100) | CRUEL_STAB x21, DARK_FLARE x4 |
| shadower | Breakthrough | 70-200 | 1.68 (80) | CRUEL_STAB x21, DARK_FLARE x6 |
| shadower | EXP Dungeon | 75-90, 100-200 | 1.17 (100) | CRUEL_STAB x21, DARK_FLARE x4 |
| shadower | Equipment Dungeon | 75-90, 100-200 | 1.17 (100) | CRUEL_STAB x21, DARK_FLARE x4 |
| shadower | Weapon Dungeon | 75-200 | 1.16 (100) | CRUEL_STAB x21, DARK_FLARE x5 |
| shadower | Enhancement Dungeon | 70-95, 105-135 | 0.75 (75) | CRUEL_STAB x6, PHASE_DASH x5 |
| shadower | Hero Dungeon | 65-70, 100-200 | 1.16 (100) | CRUEL_STAB x21, PHASE_DASH x1 |
| shadower | World Boss | 65-100 | 0.77 (70) | DARK_FLARE x6, PHASE_DASH x1 |
| dawn_warrior | Chapter Boss | 70-85, 100-200 | 0.82 (75) | CELESTIAL_VISION x21, COSMIC_SHOWER x4 |
| dawn_warrior | Breakthrough | 40-200 | 1.26 (40) | CELESTIAL_VISION x21, COSMIC_MATTER_BLAST x6 |
| dawn_warrior | EXP Dungeon | 90-200 | 1.15 (200) | CELESTIAL_VISION x21, SOL_RUSH_ENHANCED x2 |
| dawn_warrior | Equipment Dungeon | 90-200 | 1.15 (200) | CELESTIAL_VISION x21, SOL_RUSH_ENHANCED x2 |
| dawn_warrior | Weapon Dungeon | 100-200 | 1.17 (200) | CELESTIAL_VISION x21 |
| dawn_warrior | Enhancement Dungeon | 40-70, 80-85, 100-110, 140-180 | 0.67 (45) | CELESTIAL_VISION x9, COSMIC_MATTER_BLAST x6 |
| dawn_warrior | Hero Dungeon | 40-85, 100-200 | 1.40 (65) | CELESTIAL_VISION x20, COSMIC_MATTER_BLAST x5 |
| dawn_warrior | World Boss | 65-75, 100-110, 120-200 | 1.12 (100) | CELESTIAL_VISION x20, COSMIC_SHOWER x2 |
| night_walker | Chapter Boss | none | 1.03 (100) |  |
| night_walker | Breakthrough | 70-100, 115-200 | 1.09 (70) | SHADOW_STITCH x18, SHADOW_SPARK_EXPLOSION x6 |
| night_walker | EXP Dungeon | 40-60, 70-100 | 1.41 (70) | SHADOW_SPARK_EXPLOSION x12 |
| night_walker | Equipment Dungeon | 40-60, 70-100 | 1.41 (70) | SHADOW_SPARK_EXPLOSION x12 |
| night_walker | Weapon Dungeon | 70-105, 115-125 | 1.78 (70) | SHADOW_SPARK_EXPLOSION x11 |
| night_walker | Enhancement Dungeon | 50-60, 115 | 1.42 (50) | SHADOW_SPARK_EXPLOSION x3, SHADOW_STITCH x1 |
| night_walker | Hero Dungeon | 40-95 | 1.08 (40) | SHADOW_SPARK_EXPLOSION x12 |
| night_walker | World Boss | 40-95 | 0.83 (40) | SHADOW_SPARK_EXPLOSION x12 |
| wind_archer | Chapter Boss | 105-110 | 0.95 (105) | FAIRY_SPIRAL x2 |
| wind_archer | Breakthrough | 40-60, 100-135, 170-200 | 1.11 (115) | SONG_OF_HEAVEN x14, SPIRALING_VORTEX x5 |
| wind_archer | EXP Dungeon | 40-65 | 0.67 (40) | SPIRALING_VORTEX x6 |
| wind_archer | Equipment Dungeon | 40-65 | 0.67 (40) | SPIRALING_VORTEX x6 |
| wind_archer | Weapon Dungeon | 65, 105, 140-200 | 0.81 (65) | FAIRY_SPIRAL x14, PINPOINT_PIERCE_ARROW2 x1 |
| wind_archer | Enhancement Dungeon | 40-95, 105-200 | 1.40 (40) | SONG_OF_HEAVEN x20, SPIRALING_VORTEX x12 |
| wind_archer | Hero Dungeon | 40-60, 105-200 | 0.90 (105) | FAIRY_SPIRAL x20, SPIRALING_VORTEX x5 |
| wind_archer | World Boss | 40-60, 70, 105-200 | 1.18 (40) | SONG_OF_HEAVEN x20, SPIRALING_VORTEX x5 |

**Recommendation B11.**
1. Apply `EARLY_UNLOCK` to the Average mode as well (a one-line change in `unlocked`, or move the five rows into `D.UNLOCK_LEVEL`).  It is wrong that Average gives a Lv40 mage Poison Mist.  It moves
   the frozen-workbook comparison below Lv70 (the workbook has the same flaw), so the Average goldens for FP Mage at Lv<70, if any are pinned, need a logged refresh (`update_goldens.py`).
2. Keep Burning Magic's step table (it is applied identically in both modes) but have the owner confirm 15 % / 25 % at Lv66-97 / 98+ against one in-game reading; investigate the Lv50-62 timed
   anomaly (B11a) because it is a modelling inconsistency, not data.
3. Do not try to "converge" the other classes' 5-40 % gaps without a decision on what the target is: they are cast-count effects of the rotation (the timed model is the more physical one).
   `tests/golden/convergence_tolerance.json` now records the Lv200 gap per class x content, so a change that moves one is visible.

---------------------------------------------------------------------------------------------------------------------------------------------------------------

## B12. Ring of Cycles: the 110 % basic-damage gate exists only in the timed path

Code: averaged `engine/artifacts.py:397-400`: `roc_excess_points = min(100, thr - 100)` for every `thr >= 100`, Basic Attack Damage = `excess x per-point` (x start-up uptime).
Timed `engine/common/timed_artifacts.py:111-122`: at the 5 s poll, `thr < 100` -> +Crit Rate; else skill: +Skill Damage; basic: only `if threshold >= 110`, `min(100, threshold - 100) x per-point`.
So in the timed model the bonus is 0 for 100 <= crit < 110 and JUMPS to `10 x per-point` (12 % Basic Attack Damage at star 5) at 110; above 110 both are identical.

Basic Attack Damage % granted while the Ring is active (FP Mage Lv200, star 5, per-point 1.2):

| Total Crit Rate before the Ring | averaged | timed |
|---|---|---|
| 100 | 0 | 0 |
| 102 | 2.4 | 0 |
| 105 | 6.0 | 0 |
| 109.9 | 11.88 | 0 |
| 110 | 12.0 | 12.0 |
| 120 | 24.0 | 24.0 |
| 150 | 60.0 | 60.0 |
| 200 | 120.0 | 120.0 |
| 250 | 120.0 (cap: 100 points over) | 120.0 |

Effect on Total DPS (timed model, with the gate / the gate removed, same everything else; star 5, Lv200):

| class / content | crit 102 | crit 105 | crit 109 | step at 110 |
|---|---|---|---|---|
| FP Mage World Boss | -0.6 % | -1.6 % | -2.8 % | +3.2 % |
| FP Mage Chapter Boss | -0.6 % | -1.6 % | -2.8 % | +3.2 % |
| Hero World Boss | -0.9 % | -2.2 % | -3.9 % | +4.5 % |
| Hero Chapter Boss | -0.9 % | -2.2 % | -4.0 % | +4.6 % |

Which is right according to the docs?  The repo says two different things:
* `KNOWN_GAPS.md` "Crit Rate cap-check didn't account for Ring of Cycles" (line ~875) and `web/src/lib/artifacts.ts:436` ("+x % Basic Attack Damage **per 1 % over 100**") describe a continuous
  bonus from 100 %, capped at 100 excess points ("deliberately not a 10-point-stepped jump ... so a Crit Rate roll keeps a smooth marginal value").  The averaged path implements that.
* `engine/COMBAT_EVIDENCE.md:99` (client-derived, not verified by me) says skill damage from 100 % and **basic damage from 110 %**, "the model retains the continuous excess-point
  calculation and 100-point cap".  The timed path implements that.  Nowhere else documents the 110 % threshold; `KNOWN_GAPS` was not updated.
So the user-facing text and the owner-confirmed KNOWN_GAPS entry match the AVERAGED path; the timed path follows the unverified client note.  Neither path is "documented as intended" for the
100-110 window.  Side effects of the timed gate: a cliff (+3-4.5 % of Total DPS in one crit point) and a Crit Rate stat value of exactly 0 for the Crit Rate points between 100 and 110.

**Recommendation B12.**  Do not leave two rules.  Ask the owner for one in-game reading (Ring equipped, total Crit Rate 105 % vs 115 %: does Basic Attack Damage appear at 105?).
If the 110 % gate is real: put it into the averaged path too and fix `KNOWN_GAPS`, the web label ("per 1 % over 100, from 110 %") and the cube / equipment crit-cap rows.
If not: delete the `threshold >= 110` branch in `timed_artifacts.py` (the effect is at most +4.5 % in a 10-point window).  Either way keep the rule in one shared function.
`tests/golden/test_crit_cap.py` and `test_convergence.py` pin today's difference and will fail when the two rules are aligned (update them then).

---------------------------------------------------------------------------------------------------------------------------------------------------------------

## B13. Level-1000 growth

`factors.get_factor` clamps `level` to 1000 for EVERY curve (`min(1000, max(1, round(level)))`), so the linear curves, which used to continue by their last slope, are now flat past 1000.
Curves 1-7, 9 and 20 come from `engine/data/extended_factors.py` (700 values for levels 301-1000, no generator or provenance in the repo).  Table at the boundaries
("used by a class formula": curve index appears as `fidx` / `coeff_pct` in `engine/data` and `engine/classes`: only 0, 12, 21, 22 and 23 do; curves 1-7, 9, 20 are reachable only through
`engine/hit_trace.py::operation_value(graph=...)`, the illustrative hit trace):

| curve | kind | used by a class formula | F(300) | F(301) | step 299>300 / 300>301 | F(600) | F(1000) | F(1001) | linear, unclamped: F(1001) / F(1100) / F(1500) | flags |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | table (all zero) | yes | 0 | 0 | 0 / 0 | 0 | 0 | 0 |  |  |
| 1 | extended table | no | 88573 | 89902 | 1309 / 1329 | 7714052 | 2976469742 | 2976469742 |  |  |
| 2 | extended table | no | 381637 | 389270 | 7484 / 7633 | 145121145 | 399760126273 | 399760126273 |  |  |
| 3 | extended table | no | 6991522 | 7201268 | 203637 / 209746 | 134367814 | 134367814 | 134367814 |  | FLAT from level 401 (599 identical values) |
| 4 | extended table | no | 125363453 | 130377992 | 4821672 / 5014539 | 6331475293 | 6331475293 | 6331475293 |  | FLAT from level 401 (599 identical values) |
| 5 | extended table | no | 2185120762 | 2294376801 | 104053370 / 109256039 | 287346130215 | 287346130215 | 287346130215 |  | FLAT from level 401 (599 identical values) |
| 6 | extended table | no | 37157073039 | 39386497422 | 2103230550 / 2229424383 | 12607472302228 | 12607472302228 | 12607472302228 |  | FLAT from level 401 (599 identical values) |
| 7 | extended table | no | 614631863830 | 657656094299 | 40209561186 / 43024230469 | 533326102464783 | 533326102464783 | 533326102464783 |  | FLAT from level 401 (599 identical values) |
| 8 | linear | no | 2000 | 2000 | 0 / 0 | 2000 | 2000 | 2000 | 2000 / 2000 / 2000 | plateau by design |
| 9 | extended table | no | 53326 | 53860 | 528 / 534 | 1056179 | 56533431 | 56533431 |  |  |
| 10 | linear | no | 2500 | 2500 | 0 / 0 | 2500 | 2500 | 2500 | 2500 / 2500 / 2500 | plateau by design |
| 11 | linear | no | 1100 | 1100 | 0 / 0 | 1100 | 1100 | 1100 | 1100 / 1100 / 1100 | plateau by design |
| 12 | linear | yes | 2500 | 2505 | 5 / 5 | 4000 | 6000 | 6000 | 6005 / 6500 / 8500 | clamped at 1000 (was linear) |
| 13 | linear | no | 4000 | 4010 | 10 / 10 | 7000 | 11000 | 11000 | 11010 / 12000 / 16000 | clamped at 1000 (was linear) |
| 14 | linear | no | 5500 | 5515 | 15 / 15 | 10000 | 16000 | 16000 | 16015 / 17500 / 23500 | clamped at 1000 (was linear) |
| 15 | linear | no | 7000 | 7020 | 20 / 20 | 13000 | 21000 | 21000 | 21020 / 23000 / 31000 | clamped at 1000 (was linear) |
| 16 | linear | no | 8500 | 8525 | 25 / 25 | 16000 | 26000 | 26000 | 26025 / 28500 / 38500 | clamped at 1000 (was linear) |
| 17 | linear | no | 10000 | 10030 | 30 / 30 | 19000 | 31000 | 31000 | 31030 / 34000 / 46000 | clamped at 1000 (was linear) |
| 18 | linear | no | 11500 | 11535 | 35 / 35 | 22000 | 36000 | 36000 | 36035 / 39500 / 53500 | clamped at 1000 (was linear) |
| 19 | linear | no | 13000 | 13040 | 40 / 40 | 25000 | 41000 | 41000 | 41040 / 45000 / 61000 | clamped at 1000 (was linear) |
| 20 | extended table | no | 7558 | 7600 | 42 / 42 | 36875 | 276906 | 276906 |  |  |
| 21 | linear | yes | 2200 | 2204 | 4 / 4 | 3400 | 5000 | 5000 | 5004 / 5400 / 7000 | clamped at 1000 (was linear) |
| 22 | linear | yes | 1900 | 1903 | 3 / 3 | 2800 | 4000 | 4000 | 4003 / 4300 / 5500 | clamped at 1000 (was linear) |
| 23 | linear | yes | 8800 | 8810 | 10 / 10 | 11800 | 15800 | 15800 | 15810 / 16800 / 20800 | clamped at 1000 (was linear) |

Findings:
* **No discontinuity at 300 -> 301** for any curve: the per-level step is the same (linear curves) or grows smoothly by 1.5-3 % (extended tables).  Monotone non-decreasing everywhere.
* **Curves 3, 4, 5, 6, 7 are flat from level 401**: 599 identical values to level 1000 (`EXTENDED[k][100:]` is one constant).  Either a real cap at 400 or a generator that stopped; unused by DPS formulas.
* Curves 1, 2, 9: x2.98e6, x4.0e8, x5.7e4 at level 1000 (not plausible as a damage multiplier; unused by DPS formulas).
* **The used linear curves (12, 21, 22, 23) are clamped at 1000 although total skill level above 1000 is reachable**: a 4th-job skill level is `(char level - 100) x 3 + skill4 + all`, the schema
  allows `skill_lvl_*` up to 1000, so level 200 with Skill Level (All) 800 is 1100.  Hero World Boss Lv200, DPS with the clamp / with the old unclamped continuation:

  | Skill Level (All) | total 4th-job level | clamped / unclamped DPS |
  |---|---|---|
  | 600 / 700 | 900 / 1000 | 1.000 |
  | 800 | 1100 | 0.900 |
  | 1000 | 1300 | 0.649 |
  | 1200 | 1500 | 0.427 |

  Curve 23 (Maple Hero) already has a slope change at level 120 by design; no other slope breaks.  Plateau curves 8, 10, 11 are flat by design.
* CLAUDE.md still says "(the growth curves) CONTINUE past level 300 with their last slope"; that is now true only to 1000.

**Recommendation B13.**  (a) Clamp only the curves that have a finite table (EXTENDED, 1000 max) and let LINEAR curves continue (the pre-PR behaviour; one `if idx in LINEAR_CURVES` before the clamp).
It changes nothing at or below total level 1000.  (b) Add the provenance of `extended_factors.py` (who measured it / generator) or delete the five flat curves; add a test that each used curve is
continuous at 300 and 1000 (`test_factor_extension.py` covers 300 only for the linear ones).  (c) If the game really stops at 1000, document it in CLAUDE.md and make the schema max 1000
for the TOTAL level, not per input.

---------------------------------------------------------------------------------------------------------------------------------------------------------------

## B14. Def Pen above 99.9: implemented (approved)

Old profiles, drafts, imported workbooks and API clients can still hold Defense Penetration 100 (the cap used to be 100; the engine caps the damage formula at 99.9 anyway).  Now clamped to the
schema maximum with a visible message instead of a validation error:

* **API** (`api/validation.py`): a value in (99.9, 100] is clamped to 99.9; the validated inputs carry `.notes` (`CleanInputs`, a dict subclass); `POST /api/classes/{id}/compute` adds
  `"input_notes": [{"field": "def_pen", "message": "100 is above the maximum of 99.9 (positive defense always reduces damage); used 99.9"}]` to the result.  Sensitivity / cubes / equipment
  routes get the clamped value.  Anything above 100 (or negative, or text) is still a 422 `must be between 0 and 99.9`.  The existing range test now sends 100.5; new tests in `api/tests/test_def_pen_clamp.py`.
* **Saved profiles / drafts / cloud profiles** (`web/src/lib/clampOnLoad.ts`, called by `normalizeState`): clamped on load; `App.tsx` shows the message ("Defense Penetration was 100%, above the maximum of 99.9%; set to 99.9%.") in a status notice
  (`data-testid="load-notes"`) when a profile or the draft is opened.
* **Excel import** (`importXlsx.ts::coerce`): clamped with a warning in the import report (`Inputs!C19  Defense Penetration: was 100%, ... set to 99.9%.`); other out-of-range values keep the old "kept as typed + flagged" rule.
* Tests: `web/src/lib/clampOnLoad.test.ts` (5), `api/tests/test_def_pen_clamp.py` (11 incl. every class).  Only `def_pen` is in `CLAMP_TO_MAX_KEYS` / `CLAMP_TO_MAX_UP_TO`; adding a field is one entry.
