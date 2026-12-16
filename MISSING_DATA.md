# Missing data - to gather later (owner list)

Everything below is currently an ASSUMPTION or an unfilled value in the model.  Fill a row in when you have an in-game reading, then change the code/data it names and
run `python3 tests/run_all.py`.  (Priority: H = changes DPS noticeably, M = small, L = cosmetic / far future.)

| # | Item | What we need | Where it lives now | Assumed today | Pri |
|---|------|--------------|--------------------|---------------|-----|
| 1 | Boss shield lifetime, chapter 31 (Chapter Boss) and 44 (Breakthrough) | Seconds from the shield appearing until it is depleted WITHOUT Peach, at typical gear | field "Boss shield lifetime" (`timeline_shield`), `engine/common/lava.py` | 0 = not entered: the shield's damage-taken bonus is not scored (the boss still has the shield; Peach can still dispel it) | M |
| 2 | MP Eater unlock level and tier (all three mages) | The level the skill unlocks and its job tier (the growth factor is curve 22 at the tier's base) | `engine/data/{fp_mage,ice_lightning_mage,bishop}.py` `MP_RULES["eater"]` | unlock Lv 49, 2nd-job tier (fits the 2.4 % reading at total level 215) | M |
| 3 | Element Amplification +10 % MP cost rounding | Is the increased cost rounded half-up, down or up? (one cast with a known base cost) | `engine/common/timeline.py` `rotate` (`int(cost * 1.1 + .5)`) | half up | L |
| 4 | FP / Ice-Lightning Burning Magic steps | Confirm 0 / 15 / 25 % at Lv < 66 / 66-97 / >= 98 for FP Mage (it copies Ice/Lightning's steps) | `engine/data/fp_mage.py` | same steps as Ice/Lightning | M |
| 5 | Brain Scrambler (Corsair) | Does each of its two damage lines roll Majestic Presence (25 %, 0.5 s ICD), or one roll per cast?  See `QUESTIONS_FOR_CODEX.md` | `engine/classes/corsair.py` | one roll per cast (both modes); <= 0.09 % of Corsair DPS | L |
| 6 | Bishop Divine Protection growth curve | Per-level values (the last big per-skill hole) | `engine/data/bishop.py`, `KNOWN_GAPS.md` | flagged assumption (see the Bishop section of `KNOWN_GAPS.md`) | M |
| 7 | Non-linear skill growth curves 1-7, 9, 20 beyond level 300 | Where `engine/data/extended_factors.py` comes from (no generator / provenance); no class formula uses these curves today | `engine/data/extended_factors.py` | tabulated to 1000, curves 3-7 flat from 401 | L |
| 8 | Levels below 100 | Real unlock levels / masteries for every class (everything was modelled from level 100); FP's early unlocks (Ignite 35, Poison Breath 38, Elemental Drain 50, Poison Mist 63, Creeping Toxin 69) are taken from Codex | `engine/data/*.py`, `EARLY_UNLOCK` in `engine/classes/fp_mage.py` | other classes gate only at their first modelled level | L (planned revamp) |
| 9 | Encounter values taken from Codex, not measured by you | Breakthrough chapters 3-38 = 19 s + 20 s (you confirmed only chapter 39+ = 19 + 17.5 s); Enhancement Dungeon KO 21-25 s; World Boss KO multiplier x1.955; Chapter Boss durations 30/25/40/55/70 by chapter | `engine/common/content.py`, `KNOWN_GAPS.md` | Codex's values | M |
| 10 | Ring of Cycles / Bottle of Emotion real step sizes | The game moves in 10 % steps; the model deliberately averages (continuous from 100 % crit rate) for "value per 1 %".  Nothing to gather unless you want an exact Total DPS at a given crit rate | `engine/artifacts.py`, `engine/common/timed_artifacts.py` | continuous | L |
| 11 | PvP opponent | Opponent class / defensive skills / crit resistance: deliberately NOT modelled (no general build) | - | single target with typed Defense | - |
