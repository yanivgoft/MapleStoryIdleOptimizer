# Performance, 2026-12-24

Owner requirement (2026-12-24): *"currently running anything in the app takes so long we need to cut it short to 20-30 % of the current run times for it to be more usable in most cases.  1 or 2 heavy calculations could be done at the
beginning, but steady state performance must improve"*, preferably without taking from accuracy.

Everything here was measured on the owner's profile (`msi-profiles (4).json`, FP Mage, the companion, artifacts and stats of each content as saved) with the tools in `tests/perf/` (`profile_compute.py`, `stages.py`, `warm_matrix.py`).
Baseline = `claude/goal-weights` e423be4.

**Units.**  Seconds are CPU seconds of one process (`time.process_time`), not wall clock: the machine is shared with other jobs (load 4 .. 45 during these runs).  The before / after pairs of section 1 were measured back to back on a quiet machine
(load about 4).  Cloud Run (1 vCPU) runs the same code about 2x slower than this machine; the container has 512 MiB.  "Cold" = the first compute of a character in a process, "repeated" = the same compute again after ONE small stat change (boss damage + 10 %):
the owner's steady state (every `compute` of the web app after the first).

## 1. Result

| flow | before: cold | before: repeated | after (memos only): cold | after: repeated | plan hint, same run (load 11): cold / repeated | repeated / cold | estimated quiet repeated with hint | of before: repeated |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Weapon Dungeon | 3.0 s | 1.3 s | 3.0 s | 1.2 s (96 %) | 4.5 s / 0.8 s | 18 % | 0.5 s | 41 % |
| World Boss | 18.7 s | 11.4 s | 15.7 s | 8.1 s (71 %) | 24.7 s / 4.9 s | 20 % | 3.1 s | 27 % |
| Chapter Boss | 21.0 s | 12.2 s | 16.5 s | 7.6 s (62 %) | 20.2 s / 2.8 s | 14 % | 2.3 s | 19 % |
| Breakthrough 32-2 | 23.9 s | 24.3 s | 9.3 s | 9.4 s (39 %) | 11.3 s / 1.9 s | 17 % | 1.6 s | 7 % |
| Breakthrough 45-7 | 36.8 s | 37.4 s | 15.4 s | 15.8 s (42 %) | 19.0 s / 3.6 s | 19 % | 2.9 s | 8 % |

* **Bit-identical items only** (the "after" columns without warm start): the compute JSON of the owner's Breakthrough 32-2 and Chapter Boss is byte-equal to the baseline's (`cmp`), the golden suites are unchanged.  Cold computes get 1.0 - 2.6x faster
  (Breakthrough 32-2 2.6x, 45-7 2.4x, Chapter Boss 1.3x, World Boss 1.2x, Weapon Dungeon 1.0x) and repeated ones 1.1 - 2.6x (Breakthrough 2.6 / 2.4x, Chapter Boss 1.6x, World Boss 1.4x, Weapon Dungeon 1.1x): the Breakthrough repeat is down to 39 - 42 % of before,
  Chapter Boss / World Boss to 62 - 71 %.  That is the floor of what can be cut without changing a number (section 7).
* **Warm start through a signed plan hint** (section 5; macro rule + hint, ON whenever the web sends the hint it got) takes the repeated compute of a small stat change to 7 - 41 % of before (Breakthrough 7 - 8 %, Chapter Boss 19 %, World Boss 27 %, Weapon Dungeon 41 % - estimated for a quiet
  machine from the ratio to the cold compute of the same run; 14 - 20 % of that run's cold compute in every flow).  Accuracy over the 143-case matrix: the warm result is never below the full search's for damage-only changes (52 cases, mean +0.14 %), mean +0.08 % over all 98 cases it took, worst -4.4 % (Weapon Dungeon,
  Cooldown Decrease +2: a compute that takes 1.4 s anyway), 12 of 98 below the full search; a change that moves a cast into another window or time bucket runs the full search (31 % of the matrix).  It is deterministic: the result is a pure function of the inputs and the hint the client sends back (section 5).

## 2. What the profile says (before)

1. **The whole compute is model builds** (`ModelBase.__init__`): Breakthrough 32-2 = 519 builds x 51 ms = 26.2 s wall, 0.1 % of it outside builds; Chapter Boss 231 builds (21.6 s wall).  The search's own Python is small in Breakthrough, but in a cProfile of a REPEATED Chapter Boss compute the anchoring sweep's candidate generation alone was 37 % (item 6).
2. **Half of a Breakthrough compute was a duplicate.**  `typed_artifacts.strip` built a probe model on the partially stripped inputs - with a full potion + placement search, 12.8 s of 26.2 s - only to read four effect rows, and the final model then searched again on the fully stripped inputs.
   Every character with Sealed Bottle / Sayram's Necklace / Flaming Lava / Icy Soul Rock equipped paid it (the owner's Breakthrough profile: Sealed Bottle).
3. **Inside a build** (Breakthrough 32-2, before, CPU per build of 46 ms: `event_damage.project` 35 ms, the model proper 0.5 ms): the Chalice replay 15 ms (monster positions 5.7 ms, the replay 6.4 ms), the Ignite wall DP 7.2 ms, the poison DPs 4.9 ms, the companion model 4.5 ms, 2 000 - 5 700 impact weights.
   In Chapter Boss / World Boss the poison DPs are 44 % of a cold compute (Chapter Boss: `toxin_attempts` 30 %, `distribution` 13 %; one 1 463-event toxin schedule takes 60 ms) and `anchors.sweep`'s own code another 22 %.
4. **Nothing is reused across a small stat change** except the poison DPs' LRU caches (192 / 256 entries).  A repeated Chapter Boss / World Boss compute is 58 - 61 % of the cold one, a repeated Breakthrough compute 102 % (its 456 poison keys thrash the LRU).  Every stage is done again from the plain rotation:
   the goal weights (0.1 - 0.3 s: this is NOT the 11 s of the task text, which is `rush_replay.choose_clear`: 12 - 14 s at 45-7), the potion search (34 % of the builds), the climbs, the scheduler, the pipeline, the anchoring sweep, the chip search, the summon pass, the pinned closing sweep, the clear rule.
5. **Exact duplicates**: 42 of the 262 builds of a Breakthrough compute (after item 2) were repeats - 28 in the potion search's cheap-estimate builds, because its memo key carried inputs the choice never reads.
6. **The anchoring sweep re-derived its candidates** after every failed candidate: 23 `_jobs` calls, 20 of them on a probed model it had already seen, 6.9 s of 33 (21 %) of a Chapter Boss compute (loaded machine); `_Search.gain` (65 k calls) recomputed the same removal sum every time.

## 3. Profile tables

CPU seconds; `incl` = with everything it calls, `excl` = its own code (children that are listed are not in it).  `builds inside` = model builds made anywhere inside the stage.

### Breakthrough 32-2 (owner profile, Chalice / Sealed Bottle / Hexagon / Ring of Cycles / Book of Ancient, Blaze Wizard Lv 4)

Before, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 3 | 22.55 | 0.00 | 480 |
| `event_damage.project` | 494 | 17.98 | 2.15 | 0 |
| `placement._choose` | 2 | 12.55 | 0.00 | 260 |
| `typed_artifacts.strip` | 2 | 11.92 | 0.00 | 260 |
| `chalice.apply` | 494 | 7.65 | 0.17 | 0 |
| `rush_replay.report` | 519 | 7.08 | 0.78 | 0 |
| `anchors.sweep` | 4 | 6.80 | 1.49 | 124 |
| `placement._pinned` | 2 | 5.99 | 0.00 | 110 |
| `potion.choose_potion` | 35 | 5.71 | 0.01 | 176 |
| `potion.choose_after_hold` | 30 | 4.71 | 0.00 | 144 |
| `rush_replay.choose_clear` | 4 | 4.09 | 0.00 | 116 |
| `ed.ignite_clock` | 494 | 3.77 | 0.02 | 0 |
| `persistent.wall_ticks` | 494 | 3.75 | 3.75 | 0 |
| `placement._climb` | 6 | 3.44 | 1.07 | 64 |

`builds total 519, 23.89 s (46 ms each); excl of BUILD (model proper) 0.28 s`

After, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 8.83 | 0.00 | 216 |
| `event_damage.project` | 221 | 7.07 | 0.98 | 0 |
| `placement._choose` | 1 | 5.57 | 0.00 | 130 |
| `chalice.apply` | 221 | 3.48 | 0.07 | 0 |
| `rush_replay.report` | 234 | 3.36 | 0.31 | 0 |
| `anchors.sweep` | 2 | 2.47 | 0.11 | 62 |
| `placement._pinned` | 1 | 2.11 | 0.00 | 55 |
| `potion.choose_potion` | 18 | 1.65 | 0.00 | 56 |
| `rush_replay.positions` | 234 | 1.55 | 0.00 | 0 |
| `wave_memo.tracks` | 234 | 1.55 | 1.55 | 0 |
| `placement._climb` | 3 | 1.52 | 0.49 | 32 |
| `rush_replay.simulate` | 237 | 1.49 | 1.49 | 0 |
| `potion.choose_after_hold` | 15 | 1.42 | 0.00 | 48 |
| `pipeline.improve` | 1 | 1.38 | 0.15 | 26 |

`builds total 230, 9.28 s (40 ms each); excl of BUILD (model proper) 0.12 s`

Before, repeated (boss damage + 10 %):

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 22.96 | 0.00 | 480 |
| `event_damage.project` | 494 | 18.31 | 2.15 | 0 |
| `placement._choose` | 2 | 12.89 | 0.00 | 260 |
| `typed_artifacts.strip` | 2 | 12.06 | 0.00 | 259 |
| `chalice.apply` | 494 | 8.06 | 0.17 | 0 |
| `rush_replay.report` | 519 | 7.50 | 0.77 | 0 |
| `anchors.sweep` | 4 | 6.87 | 1.48 | 124 |
| `placement._pinned` | 2 | 5.99 | 0.00 | 110 |
| `potion.choose_potion` | 34 | 5.83 | 0.01 | 176 |
| `potion.choose_after_hold` | 30 | 4.83 | 0.00 | 144 |
| `rush_replay.choose_clear` | 4 | 4.26 | 0.00 | 116 |
| `ed.ignite_clock` | 494 | 3.78 | 0.02 | 0 |
| `persistent.wall_ticks` | 494 | 3.76 | 3.76 | 0 |
| `placement._climb` | 6 | 3.48 | 1.07 | 64 |

`builds total 518, 24.29 s (47 ms each); excl of BUILD (model proper) 0.28 s`

After, repeated:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 1 | 8.98 | 0.00 | 216 |
| `event_damage.project` | 221 | 7.16 | 0.97 | 0 |
| `placement._choose` | 1 | 5.71 | 0.00 | 130 |
| `chalice.apply` | 221 | 3.64 | 0.08 | 0 |
| `rush_replay.report` | 234 | 3.53 | 0.40 | 0 |
| `anchors.sweep` | 2 | 2.47 | 0.11 | 62 |
| `placement._pinned` | 1 | 2.11 | 0.00 | 55 |
| `potion.choose_potion` | 17 | 1.72 | 0.00 | 56 |
| `rush_replay.positions` | 234 | 1.61 | 0.00 | 0 |
| `wave_memo.tracks` | 234 | 1.61 | 1.61 | 0 |
| `placement._climb` | 3 | 1.58 | 0.49 | 32 |
| `rush_replay.simulate` | 237 | 1.52 | 1.52 | 0 |
| `potion.choose_after_hold` | 15 | 1.49 | 0.00 | 48 |
| `rush_replay.choose_clear` | 2 | 1.41 | 0.00 | 42 |

`builds total 229, 9.41 s (41 ms each); excl of BUILD (model proper) 0.12 s`

### Breakthrough 45-7

Before, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 3 | 35.17 | 0.00 | 576 |
| `placement._choose` | 2 | 23.77 | 0.00 | 376 |
| `event_damage.project` | 592 | 23.06 | 2.47 | 0 |
| `typed_artifacts.strip` | 2 | 18.22 | 0.00 | 308 |
| `rush_replay.report` | 1033 | 16.57 | 1.43 | 0 |
| `chalice.apply` | 592 | 10.93 | 0.16 | 0 |
| `rush_replay.choose_clear` | 4 | 10.54 | 0.00 | 112 |
| `rush_replay.simulate` | 1036 | 9.67 | 9.67 | 0 |
| `anchors.sweep` | 4 | 8.17 | 1.73 | 150 |
| `placement._pinned` | 2 | 6.99 | 0.00 | 126 |
| `placement._climb` | 10 | 5.87 | 1.72 | 102 |
| `pipeline.improve` | 4 | 5.84 | 0.53 | 100 |
| `potion.choose_potion` | 33 | 5.79 | 0.01 | 160 |
| `rush_replay.positions` | 1033 | 5.47 | 0.01 | 0 |

`builds total 615, 36.74 s (60 ms each); excl of BUILD (model proper) 0.32 s`

After, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 14.82 | 0.00 | 272 |
| `placement._choose` | 1 | 10.80 | 0.00 | 188 |
| `event_damage.project` | 277 | 9.29 | 1.17 | 0 |
| `rush_replay.report` | 498 | 8.19 | 0.66 | 0 |
| `chalice.apply` | 277 | 5.12 | 0.08 | 0 |
| `rush_replay.choose_clear` | 2 | 4.90 | 0.00 | 48 |
| `rush_replay.simulate` | 501 | 4.62 | 4.62 | 0 |
| `rush_replay.positions` | 498 | 2.91 | 0.00 | 0 |
| `anchors.sweep` | 2 | 2.91 | 0.11 | 75 |
| `wave_memo.tracks` | 498 | 2.91 | 2.91 | 0 |
| `pipeline.improve` | 2 | 2.63 | 0.26 | 50 |
| `placement._climb` | 5 | 2.61 | 0.79 | 51 |
| `placement._pinned` | 1 | 2.43 | 0.00 | 63 |
| `potion.choose_potion` | 17 | 1.84 | 0.00 | 56 |

`builds total 286, 15.33 s (54 ms each); excl of BUILD (model proper) 0.15 s`

### Chapter Boss 39 (Hexagon / Horn Flute / Book / Ring / Old Music Box, Wind Archer Lv 5)

Before, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 20.33 | 0.00 | 208 |
| `event_damage.project` | 224 | 13.03 | 3.05 | 0 |
| `placement._choose` | 1 | 10.74 | 0.00 | 115 |
| `ed.Poison` | 224 | 9.17 | 0.09 | 0 |
| `anchors.sweep` | 2 | 7.60 | 4.54 | 49 |
| `placement._pinned` | 1 | 6.85 | 0.00 | 38 |
| `poison.toxin_attempts` | 224 | 6.27 | 6.27 | 0 |
| `pipeline.improve` | 1 | 4.08 | 0.74 | 24 |
| `placement._finish` | 2 | 3.98 | 0.09 | 58 |
| `pipeline.polish` | 2 | 2.89 | 1.59 | 18 |
| `poison.distribution` | 224 | 2.82 | 2.82 | 0 |
| `placement._chip` | 1 | 2.72 | 0.01 | 54 |
| `potion.choose_potion` | 9 | 1.71 | 0.00 | 51 |
| `placement._climb` | 3 | 1.66 | 0.29 | 21 |

`builds total 231, 21.04 s (91 ms each); excl of BUILD (model proper) 0.15 s`

After, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 15.97 | 0.00 | 208 |
| `event_damage.project` | 215 | 12.97 | 2.98 | 0 |
| `placement._choose` | 1 | 10.70 | 0.00 | 115 |
| `ed.Poison` | 215 | 9.14 | 0.10 | 0 |
| `poison.toxin_attempts` | 215 | 6.22 | 6.22 | 0 |
| `pipeline.improve` | 1 | 4.12 | 0.76 | 24 |
| `placement._finish` | 2 | 4.00 | 0.08 | 58 |
| `anchors.sweep` | 2 | 3.27 | 0.18 | 49 |
| `pipeline.polish` | 2 | 2.89 | 1.57 | 18 |
| `poison.distribution` | 215 | 2.82 | 2.82 | 0 |
| `placement._chip` | 1 | 2.65 | 0.01 | 54 |
| `placement._pinned` | 1 | 2.61 | 0.00 | 38 |
| `placement._climb` | 3 | 1.59 | 0.20 | 21 |
| `potion.choose_potion` | 9 | 1.52 | 0.00 | 41 |

`builds total 221, 16.51 s (75 ms each); excl of BUILD (model proper) 0.15 s`

Before, repeated:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 1 | 11.75 | 0.00 | 208 |
| `anchors.sweep` | 2 | 5.54 | 4.53 | 49 |
| `placement._choose` | 1 | 5.27 | 0.00 | 115 |
| `placement._pinned` | 1 | 5.15 | 0.00 | 38 |
| `event_damage.project` | 224 | 4.14 | 3.09 | 0 |
| `pipeline.improve` | 1 | 2.39 | 0.75 | 24 |
| `pipeline.polish` | 2 | 2.00 | 1.59 | 18 |
| `placement._finish` | 2 | 1.36 | 0.09 | 58 |
| `placement._chip` | 1 | 1.31 | 0.01 | 54 |
| `potion.choose_potion` | 8 | 0.95 | 0.00 | 50 |
| `placement._climb` | 3 | 0.73 | 0.29 | 21 |
| `potion.choose_after_hold` | 6 | 0.57 | 0.00 | 30 |
| `companion.run` | 896 | 0.47 | 0.47 | 0 |
| `schedule.improve` | 2 | 0.36 | 0.11 | 12 |

`builds total 230, 12.18 s (53 ms each); excl of BUILD (model proper) 0.15 s`

After, repeated:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 1 | 7.34 | 0.00 | 208 |
| `placement._choose` | 1 | 5.15 | 0.00 | 115 |
| `event_damage.project` | 215 | 4.05 | 3.02 | 0 |
| `pipeline.improve` | 1 | 2.38 | 0.75 | 24 |
| `pipeline.polish` | 2 | 1.98 | 1.56 | 18 |
| `placement._finish` | 2 | 1.33 | 0.08 | 58 |
| `placement._chip` | 1 | 1.24 | 0.01 | 54 |
| `anchors.sweep` | 2 | 1.24 | 0.19 | 49 |
| `placement._pinned` | 1 | 0.92 | 0.00 | 38 |
| `potion.choose_potion` | 8 | 0.77 | 0.00 | 40 |
| `placement._climb` | 3 | 0.64 | 0.20 | 21 |
| `potion.choose_after_hold` | 6 | 0.59 | 0.00 | 30 |
| `companion.run` | 860 | 0.43 | 0.43 | 0 |
| `schedule.improve` | 2 | 0.36 | 0.11 | 12 |

`builds total 220, 7.56 s (34 ms each); excl of BUILD (model proper) 0.14 s`

### World Boss 20

Before, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 18.05 | 0.00 | 197 |
| `event_damage.project` | 210 | 12.24 | 3.32 | 0 |
| `placement._choose` | 1 | 11.14 | 0.00 | 130 |
| `ed.Poison` | 210 | 7.60 | 0.08 | 0 |
| `anchors.sweep` | 2 | 7.26 | 3.48 | 67 |
| `poison.toxin_attempts` | 210 | 5.38 | 5.38 | 0 |
| `placement._pinned` | 1 | 4.96 | 0.00 | 38 |
| `pipeline.improve` | 1 | 3.53 | 0.59 | 21 |
| `placement._finish` | 1 | 3.07 | 0.07 | 54 |
| `pipeline.polish` | 2 | 2.63 | 1.11 | 18 |
| `poison.distribution` | 210 | 2.14 | 2.14 | 0 |
| `placement._chip` | 1 | 1.96 | 0.01 | 29 |
| `placement._climb` | 2 | 1.45 | 0.41 | 12 |
| `potion.choose_potion` | 8 | 1.39 | 0.00 | 33 |

`builds total 216, 18.70 s (87 ms each); excl of BUILD (model proper) 0.21 s`

After, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 15.25 | 0.00 | 197 |
| `event_damage.project` | 203 | 12.16 | 3.23 | 0 |
| `placement._choose` | 1 | 11.05 | 0.00 | 130 |
| `ed.Poison` | 203 | 7.58 | 0.08 | 0 |
| `poison.toxin_attempts` | 203 | 5.34 | 5.34 | 0 |
| `anchors.sweep` | 2 | 4.43 | 0.59 | 67 |
| `pipeline.improve` | 1 | 3.55 | 0.59 | 21 |
| `placement._finish` | 1 | 3.07 | 0.06 | 54 |
| `pipeline.polish` | 2 | 2.65 | 1.11 | 18 |
| `placement._pinned` | 1 | 2.24 | 0.00 | 38 |
| `poison.distribution` | 203 | 2.16 | 2.16 | 0 |
| `placement._chip` | 1 | 1.95 | 0.01 | 29 |
| `placement._climb` | 2 | 1.42 | 0.37 | 12 |
| `schedule.improve` | 2 | 1.33 | 0.14 | 12 |

`builds total 208, 15.69 s (75 ms each); excl of BUILD (model proper) 0.20 s`

### Weapon Dungeon 123

Before, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 2.97 | 0.00 | 97 |
| `placement._choose` | 1 | 2.82 | 0.00 | 89 |
| `event_damage.project` | 98 | 2.21 | 0.38 | 0 |
| `ed.Poison` | 98 | 1.70 | 0.01 | 0 |
| `poison.toxin_attempts` | 98 | 1.16 | 1.16 | 0 |
| `pipeline.improve` | 1 | 0.88 | 0.13 | 19 |
| `pipeline.polish` | 2 | 0.81 | 0.33 | 18 |
| `placement._finish` | 2 | 0.79 | 0.02 | 31 |
| `anchors.sweep` | 2 | 0.55 | 0.03 | 19 |
| `poison.distribution` | 98 | 0.54 | 0.54 | 0 |
| `placement._climb` | 1 | 0.30 | 0.06 | 10 |
| `schedule.improve` | 2 | 0.26 | 0.01 | 10 |
| `companion.run` | 394 | 0.18 | 0.18 | 0 |
| `placement._pinned` | 1 | 0.16 | 0.00 | 8 |

`builds total 99, 2.99 s (30 ms each); excl of BUILD (model proper) 0.04 s`

After, cold:

| stage | calls | incl s | excl s | builds inside |
|---|---:|---:|---:|---:|
| `placement.choose_hold` | 2 | 2.97 | 0.00 | 97 |
| `placement._choose` | 1 | 2.82 | 0.00 | 89 |
| `event_damage.project` | 98 | 2.22 | 0.38 | 0 |
| `ed.Poison` | 98 | 1.71 | 0.01 | 0 |
| `poison.toxin_attempts` | 98 | 1.16 | 1.16 | 0 |
| `pipeline.improve` | 1 | 0.90 | 0.13 | 19 |
| `pipeline.polish` | 2 | 0.82 | 0.33 | 18 |
| `placement._finish` | 2 | 0.80 | 0.01 | 31 |
| `poison.distribution` | 98 | 0.54 | 0.54 | 0 |
| `anchors.sweep` | 2 | 0.53 | 0.02 | 19 |
| `placement._climb` | 1 | 0.29 | 0.05 | 10 |
| `schedule.improve` | 2 | 0.26 | 0.01 | 10 |
| `companion.run` | 394 | 0.18 | 0.18 | 0 |
| `placement._pinned` | 1 | 0.15 | 0.00 | 8 |

`builds total 99, 2.98 s (30 ms each); excl of BUILD (model proper) 0.04 s`

## 4. What was done (bit-identical), with bounds

| item | what | bound / memory | pinned by | measured |
|---|---|---|---|---|
| strip probe | `typed_artifacts.strip` reads the four plan-free rows from a probe built with `timeline_hold=()`, no potion, baseline goal weights; no probe at all when Arwen's Glass Shoes is the only stripped artifact; Chapter Hunt / any other row keep the plain probe (`PLAN_FREE_ROWS`) | none | `test_strip_probe.py` (strip() and compute() old vs new probe over class x content x artifact matrix); compute JSON of Breakthrough 32-2 byte-equal | Breakthrough 32-2: 26.2 -> 13.1 s wall, 519 -> 262 builds (alone) |
| potion memo key | `potion.choose_potion` ignores `timeline_potion` / `_timeline_only` / `_no_sweet_spot` and an empty hold in its memo key (`CHOICE_IGNORES`) | none | `test_potion_choice.py`, `test_pool_memo.py`, byte-equal JSON | 262 -> 238 builds (Breakthrough 32-2) |
| `Motion.target` | memo per (motion by value, instant): `wave_memo.motion_id` / `target_store` | <= 128 motions, <= 80 000 instants (~8 MB), oldest first | `test_motion_memo.py` (memo == scan; equal motions share one store; bounds) | 604 k calls, 81 % repeats |
| `persistent.wall_ticks` | memo per (attempts, end, motion id) incl. the arrivals; the target of the placing hit is asked once per wall, not per tick | <= 160 results (~8 MB), locked | `test_motion_memo.py` (hit == computation incl. arrivals and order; callers own their copies) | Ignite DP 2.55 -> 0.73 s of a cold Breakthrough 32-2 |
| `Motion.overlaps` | one wave position per monster instead of two | none | `test_motion_memo.py` (== verbatim old code, 6 000 random queries) | |
| replay tracks | `wave_memo.tracks` sorts the <= 19 waves instead of 57 monsters (full sort at an instant where two waves share an x) | none | `test_motion_memo.py` (== full sort incl. a layout with ties) | replay positions 2.0 -> 1.55 s of a cold 32-2 |
| `anchors.candidates` | remembered on the probed `_Search` (key: skill, cast, chain form, every tuning constant, grid) | one search = a few hundred small lists; `search_of` keeps 4 | `test_search_memo.py` | Chapter Boss cold 29.2 -> 26.5 s, repeated 15.8 -> 12.7 s (loaded machine, this item alone) |
| `_Search.gain`, `_Curves.at` | a single skill's move starts from the remembered removal sum; direct grid lookup | per search, tiny | `test_search_memo.py` (== verbatim old gain, 1 500 random moves) | |

## 5. Warm start through a signed plan hint

Owner (2026-12-24, on the first prototype): *"the changes will never really be the big ones; the point of the plan is the MACRO structure - Meteor #1 / #2 inside the two companion stun windows, cast Ifrit with about 31 s left; moving 0.5 s within a window means nothing;
as long as we reach these bigger conclusions correctly, it is a smart move"*.  Two changes followed: the "plan still fits" test became a MACRO test, and the neighbour plan travels with the request in a signed hint instead of living in server memory.

**What a plan is, to the rule** (`engine/common/macro.py`).  For every non-basic cast of an evaluated plan, the WINDOW its first impact lands in (a buff: its cast), read from the model's own structure and not from skill names: the boss on the field or not, the n-th knockdown (KO) window, the n-th stun event of each actor of the boss and of the
pack (the companion's, the player's), Horn Flute's window, the Old Music Box's windows, Charm's 5 s windows, Hexagon's 20 s steps, Candle's and Ring of Cycles' start-up edges; a cast that lands in none of these gets a coarse 5 s "time left" bucket (the owner's "cast Ifrit with about 31 s left").  The signature of a plan =
the sorted list `(skill, n-th cast of the skill, window)`.  Slack inside a window is ignored; a cast in another window, an extra or a missing cast changes the signature.  Self-buff coverage is not part of it (`BUFF_COVERAGE = "off"`: a cast at the edge of a self-buff span flips with every change of speed; with exact coverage the matrix sent cases to the
full search whose forced warm plan lost only 0.1 - 0.7 %).

**Rule "the old plan still fits"** (else the full search runs, as today), judged by the FULL model:

1. NEIGHBOUR: the same structure id (class module, content, stage, companion choice, artifacts and stars, `level`, `total_mp`, hidden inputs: everything that is not a plain number, hashed) and every number within `MAX_CHANGE` = 0.9 of the larger magnitude (a floor of 25 points: a stat that is 0 may grow by 22 points).
2. MACRO: the old plan played at the NEW character (one build, at the potion chosen for it) has the old plan's signature.
3. FIT: its objective gain over the plain rotation is at least `FIT` = 0.99 of the gain it had (a stale-plan guard; the gain also moves with the character, so it predicts accuracy weakly: the 12 taken cases below the full search have ratios of 0.991 - 1.022).
4. REPAIR: `pipeline.polish` (<= 12 builds) + `anchors.sweep` (<= 12 builds) accept improvements only, through `macro.Gate`: a candidate plan whose signature differs from the reference scores 0, so the repair only adjusts timing INSIDE the windows (the gate costs the upside the ungated repair finds: +0.36 % Chapter Boss, +0.50 % World Boss,
   +3.1 % Weapon Dungeon in the first matrix; the gated result is never below the plan it started from).  Breakthrough from chapter 20 then goes through the clear rule against the old plan.

**What the rule cannot see**: it asks whether the OLD plan keeps its structure, never whether ANOTHER structure now wins.  In 22 of the 98 taken cases the full search from the plain rotation ends in a different structure (1 - 14 casts in another window or bucket); the warm result is then -4.4 .. +3.2 % of it (the full search is itself path dependent,
so "different" is as often better as worse: mean +0.08 % over all taken cases).

**Determinism**: `compute` is a pure function of (inputs, optional hint).  The API (`api/hint.py` `issue_plan` / `verify_plan`, `MSI_POOL_SECRET`) returns `plan_hint` = `{v, kind, cls, content, structure, rev, state, sig}` with every compute, HMAC-signed and bound to the class, the content type, the structure id and the code revision; the web
(`lib/poolStore.ts`, `api.ts`) keeps it per profile + content and sends it with the next compute and with every tab request.  A verified state becomes the hidden engine input `_plan_hint`; an unsigned, forged, edited, foreign-class, foreign-content or older-revision hint, a pool hint, `null` or garbage is IGNORED (full search, never a 4xx).  A hint of exactly this
character PINS its plan: Stat values, cubes, equipment compare and artifact potentials price the plan of the DISPLAYED compute.  `_plan_hint` sits inside the cleaned inputs, so the pool key, the result caches, the pool hint (`k`) and the engine's memos tell two plans of the same inputs apart; the potion choice ignores it
(`CHOICE_IGNORES`).  No hint = the existing behaviour, bit for bit.  Size: 1.8 - 4.1 KB per hint (Weapon Dungeon 1.8, Breakthrough 32-2 3.6, Chapter Boss 3.8, World Boss 4.1 KB) against the 64 KB body limit.  The in-process store of the first prototype remains only as a measurement switch (`MSI_WARM_START=1`, OFF).

**Accuracy** = the weighted relative growth of the warm result over the FULL search's result at the same character, `(1-w) boss_warm / boss_full + w normal_warm / normal_full - 1` (the placement objective's blend, never Total DPS).  Matrix = FP Mage x 4 contents x 11 changes (44 cases), Hero / Bishop / Bowmaster x Chapter Boss /
World Boss / Breakthrough x 11 changes (99 cases; Total MP 12 000); every change starts from the base character's remembered plan.  "Full" = the whole search from the plain rotation with every memo cleared (what the app does without a hint).

FP Mage (owner profile for Chapter Boss / World Boss / Breakthrough 40-2, a late-game test character for Weapon Dungeon), CPU seconds, a fallback row is the full search plus the failed attempt:

| content | change | warm CPU s | full CPU s | CPU saved | builds warm / full | warm vs full % | decision | full-search plan has another macro structure (casts) |
|---|---|---:|---:|---:|---:|---:|---|---:|
| Chapter Boss | boss_damage:1.05 | 3.5 | 11.5 | 69 % | 27 / 177 | +0.10 | warm | 0 of 28 |
| Chapter Boss | boss_damage:1.10 | 2.6 | 8.2 | 69 % | 27 / 177 | +0.10 | warm | 0 of 28 |
| Chapter Boss | boss_damage:1.25 | 2.6 | 11.4 | 77 % | 27 / 177 | +0.10 | warm | 0 of 28 |
| Chapter Boss | final_damage:1.10 | 2.5 | 10.7 | 77 % | 27 / 177 | +0.10 | warm | 0 of 28 |
| Chapter Boss | attack_speed:1.10 | 5.1 | 17.6 | 71 % | 29 / 136 | -0.61 | warm | 10 of 25 |
| Chapter Boss | attack_speed:1.25 | 5.4 | 27.5 | 81 % | 29 / 208 | -1.05 | warm | 10 of 27 |
| Chapter Boss | skill_cooldown_decrease:+2 | 14.5 | 7.3 | - | 176 / 173 | +0.00 | full search: macro signature changed | 0 of 29 |
| Chapter Boss | buff_duration_increase_pct:+10 | 22.3 | 10.8 | - | 160 / 155 | +0.00 | full search: fit rule (0.985) | 0 of 27 |
| Chapter Boss | skill_lvl_4th:+20 | 25.9 | 17.8 | - | 192 / 189 | +0.00 | full search: macro signature changed | 0 of 27 |
| Chapter Boss | skill_lvl_all:+10 | 25.5 | 16.3 | - | 187 / 184 | +0.00 | full search: macro signature changed | 0 of 28 |
| Chapter Boss | companion_summon_time_increase_pct:+10 | 3.1 | 17.1 | 82 % | 27 / 177 | +0.10 | warm | 0 of 28 |
| World Boss | boss_damage:1.05 | 5.0 | 12.4 | 60 % | 25 / 180 | +0.50 | warm | 0 of 24 |
| World Boss | boss_damage:1.10 | 3.6 | 9.0 | 60 % | 25 / 180 | +0.50 | warm | 0 of 24 |
| World Boss | boss_damage:1.25 | 4.1 | 12.6 | 68 % | 25 / 180 | +0.50 | warm | 0 of 24 |
| World Boss | final_damage:1.10 | 3.3 | 12.6 | 74 % | 25 / 180 | +0.50 | warm | 0 of 24 |
| World Boss | attack_speed:1.10 | 25.3 | 13.6 | - | 189 / 185 | +0.00 | full search: fit rule (0.961) | 0 of 24 |
| World Boss | attack_speed:1.25 | 29.4 | 20.7 | - | 212 / 207 | +0.00 | full search: fit rule (0.988) | 0 of 24 |
| World Boss | skill_cooldown_decrease:+2 | 21.4 | 14.6 | - | 245 / 242 | +0.00 | full search: macro signature changed | 0 of 24 |
| World Boss | buff_duration_increase_pct:+10 | 32.0 | 31.2 | - | 271 / 268 | +0.00 | full search: macro signature changed | 0 of 24 |
| World Boss | skill_lvl_4th:+20 | 5.6 | 27.5 | 80 % | 29 / 176 | +0.30 | warm | 9 of 24 |
| World Boss | skill_lvl_all:+10 | 5.9 | 23.7 | 75 % | 29 / 189 | -0.67 | warm | 3 of 24 |
| World Boss | companion_summon_time_increase_pct:+10 | 17.4 | 10.9 | - | 177 / 173 | +0.00 | full search: fit rule (0.963) | 0 of 24 |
| Weapon Dungeon | boss_damage:1.05 | 0.3 | 0.7 | 52 % | 21 / 62 | +0.00 | warm | 0 of 12 |
| Weapon Dungeon | boss_damage:1.10 | 0.3 | 0.6 | 54 % | 21 / 62 | +0.00 | warm | 0 of 12 |
| Weapon Dungeon | boss_damage:1.25 | 0.2 | 0.7 | 72 % | 21 / 62 | +0.00 | warm | 0 of 12 |
| Weapon Dungeon | final_damage:1.10 | 0.2 | 0.7 | 68 % | 21 / 62 | +0.00 | warm | 0 of 12 |
| Weapon Dungeon | attack_speed:1.10 | 0.7 | 1.4 | 51 % | 26 / 62 | +0.00 | warm | 0 of 12 |
| Weapon Dungeon | attack_speed:1.25 | 0.6 | 1.7 | 63 % | 24 / 65 | -0.55 | warm | 0 of 12 |
| Weapon Dungeon | skill_cooldown_decrease:+2 | 0.5 | 1.6 | 67 % | 25 / 78 | -4.42 | warm | 4 of 12 |
| Weapon Dungeon | buff_duration_increase_pct:+10 | 0.6 | 1.8 | 64 % | 22 / 63 | +1.84 | warm | 3 of 12 |
| Weapon Dungeon | skill_lvl_4th:+20 | 0.5 | 1.5 | 64 % | 21 / 64 | +0.00 | warm | 0 of 12 |
| Weapon Dungeon | skill_lvl_all:+10 | 0.3 | 1.1 | 75 % | 22 / 65 | +0.00 | warm | 0 of 12 |
| Weapon Dungeon | companion_summon_time_increase_pct:+10 | 0.2 | 0.5 | 68 % | 21 / 62 | +0.00 | warm | 0 of 12 |
| Breakthrough | boss_damage:1.05 | 3.2 | 17.8 | 82 % | 24 / 215 | +0.06 | warm | 0 of 19 |
| Breakthrough | boss_damage:1.10 | 2.5 | 14.6 | 83 % | 24 / 214 | +0.06 | warm | 0 of 19 |
| Breakthrough | boss_damage:1.25 | 18.4 | 17.5 | - | 222 / 218 | +0.00 | full search: fit rule (0.975) | 0 of 19 |
| Breakthrough | final_damage:1.10 | 3.2 | 16.6 | 81 % | 25 / 211 | +1.99 | warm | 4 of 19 |
| Breakthrough | attack_speed:1.10 | 17.6 | 16.6 | - | 217 / 214 | +0.00 | full search: macro signature changed | 0 of 19 |
| Breakthrough | attack_speed:1.25 | 17.2 | 16.7 | - | 221 / 218 | +0.00 | full search: macro signature changed | 0 of 19 |
| Breakthrough | skill_cooldown_decrease:+2 | 14.3 | 14.3 | - | 213 / 210 | +0.00 | full search: macro signature changed | 0 of 19 |
| Breakthrough | buff_duration_increase_pct:+10 | 3.2 | 16.6 | 81 % | 26 / 222 | +1.46 | warm | 4 of 19 |
| Breakthrough | skill_lvl_4th:+20 | 15.5 | 15.4 | - | 207 / 204 | +0.00 | full search: macro signature changed | 0 of 19 |
| Breakthrough | skill_lvl_all:+10 | 2.8 | 16.4 | 83 % | 25 / 232 | +3.19 | warm | 5 of 19 |
| Breakthrough | companion_summon_time_increase_pct:+10 | 2.7 | 13.0 | 79 % | 25 / 214 | +0.06 | warm | 0 of 19 |

cases 44: warm taken 30 (68 %), full search because the macro signature changed 9, because of the fit rule 5, no neighbour 0
accuracy over all cases (a full-search fallback is 0): mean +0.095 %, worst -4.420 %; over the taken cases: mean +0.139 %, worst -4.420 %, best +3.185 %, below the full search in 5 of 30
CPU of the taken cases: warm 74 s / full 309 s = 24 %; whole matrix incl. fallbacks (a fallback = the full search plus the failed attempt): 70 %
taken cases whose full-search plan has another macro structure than the warm plan: 9 of 30
  Chapter Boss attack_speed:1.10: -0.61 %, 10 cast(s) in another window, e.g. skill 52040 cast #1: before the boss, box 1, hexagon step 0 -> before the boss, hexagon step 0, 65-70 s left
  Chapter Boss attack_speed:1.25: -1.05 %, 10 cast(s) in another window, e.g. skill 53020 cast #1: before the boss, hexagon step 0, 65-70 s left -> before the boss, box 1, hexagon step 1
  World Boss skill_lvl_4th:+20: +0.30 %, 9 cast(s) in another window, e.g. skill 51030 cast #1: before the boss, box 1, hexagon step 0 -> before the boss, hexagon step 0, 70-75 s left
  World Boss skill_lvl_all:+10: -0.67 %, 3 cast(s) in another window, e.g. skill 53020 cast #3: before the boss, box 2, hexagon step 3 -> before the boss, KO window 1, box 2, hexagon step 3
  Weapon Dungeon skill_cooldown_decrease:+2: -4.42 %, 4 cast(s) in another window, e.g. skill 53020 cast #1: before the boss, 20-25 s left -> before the boss, 15-20 s left
  Weapon Dungeon buff_duration_increase_pct:+10: +1.84 %, 3 cast(s) in another window, e.g. skill 53020 cast #1: before the boss, 20-25 s left -> before the boss, 15-20 s left
  Breakthrough final_damage:1.10: +1.99 %, 4 cast(s) in another window, e.g. skill 53020 cast #2: boss on field, hexagon step 1, 10-15 s left -> boss on field, hexagon step 1, 5-10 s left
  Breakthrough buff_duration_increase_pct:+10: +1.46 %, 4 cast(s) in another window, e.g. skill 51030 cast #2: boss on field, hexagon step 1, 20-25 s left -> boss on field, hexagon step 1, 15-20 s left
  Breakthrough skill_lvl_all:+10: +3.19 %, 5 cast(s) in another window, e.g. skill 53030 cast #1: before the boss, hexagon step 0, 40-45 s left -> before the boss, pack Player stun #1, hexagon step 0
changes whose macro signature changes (examples):
  Chapter Boss skill_cooldown_decrease:+2: forced warm plan -5.12 %; e.g. skill 52040 cast #3: before the boss, horn, hexagon step 3 -> before the boss, horn, hexagon step 2
  Chapter Boss skill_lvl_4th:+20: forced warm plan +1.75 %; e.g. skill 53020 cast #3: before the boss, horn, hexagon step 3 -> no cast
  Chapter Boss skill_lvl_all:+10: forced warm plan -0.13 %; e.g. skill 53020 cast #3: before the boss, horn, hexagon step 3 -> no cast
  World Boss skill_cooldown_decrease:+2: forced warm plan -2.26 %; e.g. skill 9000 cast #2: before the boss, KO window 1, box 2, hexagon step 3 -> before the boss, box 2, hexagon step 2
  World Boss buff_duration_increase_pct:+10: forced warm plan -0.37 %; e.g. skill 53020 cast #2: before the boss, hexagon step 2, 30-35 s left -> before the boss, box 1, hexagon step 2
  Breakthrough attack_speed:1.10: forced warm plan -1.56 %; e.g. skill 54040 cast #2: boss on field, hexagon step 1, 10-15 s left -> boss on field, hexagon step 1, 5-10 s left
  Breakthrough attack_speed:1.25: forced warm plan -1.44 %; e.g. skill 51030 cast #1: before the boss, hexagon step 0, 40-45 s left -> before the boss, hexagon step 0, 35-40 s left
  Breakthrough skill_cooldown_decrease:+2: forced warm plan -11.07 %; e.g. skill 51030 cast #1: before the boss, hexagon step 0, 40-45 s left -> before the boss, hexagon step 0, 35-40 s left
  Breakthrough skill_lvl_4th:+20: forced warm plan +3.58 %; e.g. skill 54030 cast #2: boss on field, boss Companion stun #2, hexagon step 1 -> boss on field, boss Player stun #2, hexagon step 1


Other classes (Hero / Bishop / Bowmaster, 99 cases):

| class | content | cases | taken | warm CPU / full CPU (taken) | mean warm vs full (all cases, a fallback = 0) | worst |
|---|---|---:|---:|---:|---:|---:|
| hero | Chapter Boss | 11 | 9 | 39 % | -0.10 | -1.04 |
| hero | World Boss | 11 | 7 | 21 % | +0.05 | +0.00 |
| hero | Breakthrough | 11 | 10 | 24 % | +0.15 | -0.59 |
| bishop | Chapter Boss | 11 | 7 | 30 % | +0.06 | +0.00 |
| bishop | Breakthrough | 11 | 6 | 18 % | +0.00 | +0.00 |
| bowmaster | Chapter Boss | 11 | 8 | 39 % | -0.00 | -0.02 |
| bowmaster | World Boss | 11 | 7 | 41 % | +0.00 | +0.00 |
| bowmaster | Breakthrough | 11 | 8 | 50 % | +0.03 | -0.04 |
| bishop | World Boss | 11 | 6 | 40 % | +0.15 | +0.00 |

all 99 cases: taken 68 (69 %), full search because the signature changed 27, because of the fit rule 4; over the taken cases warm CPU / full CPU = 30 %, mean +0.055 %, worst -1.036 %, best +0.497 %, below the full search in 7

Findings:

* **Damage-only changes** (boss damage +5 / +10 / +25 %, final damage +10 %; 52 cases): taken in 51, never below the full search (mean +0.14 %: the warm start never leaves the plan the previous search found, the full search is path dependent), at 28 % of its CPU time (FP Mage Chapter Boss 24 %, World Boss 28 %, Breakthrough 19 %).  The one case not taken: Breakthrough boss damage +25 %, whose goal
  weights move (the fit ratio 0.975).
* **Other small changes**: companion summoning time +10 (9 of 13 taken), skill levels (4th +20: 11 of 13, all +10: 12 of 13), buff duration +10 % (5 of 13), attack speed +10 % (5 of 13) / +25 % (4 of 13); **Cooldown Decrease +2 is taken in 1 of 13**.  The first prototype (same casts, exact timing) took 0 of the attack-speed cases.
* **Changes that still need the full search because the SIGNATURE changes**: Cooldown Decrease +2 (the forced warm plan would lose 5.1 % in Chapter Boss, 2.3 % in World Boss, 11.1 % in Breakthrough), attack speed +10 / +25 % and buff duration +10 % in Breakthrough (-1.6 / -1.4 %), skill level +20 in Chapter Boss / Breakthrough (here the forced warm plan scores HIGHER than the full search: +1.8 / +3.6 %).  Examples (a cast changes its window): 
  Chapter Boss Cooldown Decrease +2: "skill 52040 cast #3: before the boss, horn, hexagon step 3 -> hexagon step 2"; Breakthrough attack speed +10 %: "skill 54040 cast #2: boss on field, hexagon step 1, 10-15 s left -> 5-10 s left"; Breakthrough skill level +20: "skill 54030 cast #2: boss companion stun #2 -> boss player stun #2".
* **Where it loses**: 12 of the 98 taken cases end below the full search: FP Mage Weapon Dungeon Cooldown Decrease +2 -4.4 %, FP Mage Chapter Boss attack speed +25 % -1.05 %, Hero Chapter Boss attack speed +10 % -1.04 %, FP Mage World Boss skill level all +10 -0.67 %, FP Mage Chapter Boss attack speed +10 % -0.61 %, Hero Breakthrough buff duration +10 % -0.59 %, FP Mage Weapon Dungeon attack speed +25 % -0.55 %, five more between -0.2 and 0.0 %.  The Weapon Dungeon case is a 1.4 s compute: the warm start there saves 1 s and costs up to 4 %; a content that cheap could stay on the full search (decision 1).
* "Full CPU" of a fallback row is not a clean number (the warm attempt had already run the same search and warmed the poison caches); a fallback costs the full search plus about one build.
* **Goal weights**: reusing the previous character's weights saves 0.1 - 0.3 s of 13 - 26 (<= 2 %) and they do move: Breakthrough 32-2 normal weight 0.475 -> 0.486 / 0.498 / 0.536 for boss damage +5 / +10 / +25 %, 0.440 for attack speed +10 %, 0.470 for final damage +10 %.  Not worth it.
* **A bug the matrix found**: the cast-ORDER entry of a plan (`["order", [ids]]`, searched in a duel and where it raises the objective by 0.3 %) was rejected as "not a well formed state", so Bishop World Boss never found a neighbour; fixed and pinned in `test_warm_start.py`.

## 6. The other tabs (steady state)

Chapter Boss, owner profile, through the API test client (`POST /api/classes/fp_mage/...`, in-process; CPU seconds, "builds" = model builds; the flow of the web app, tab by tab, on the same character):

| step | before | after | builds (after) |
|---|---:|---:|---:|
| compute, cold | 21.3 s | 16.6 s | 221 |
| compute again, boss damage + 10 % | 12.2 s | 7.7 s | 220 |
| Stat values stream (stats + artifacts parts) | 6.9 s | 6.9 s | 251 |
| `cubes/prepare` | 0.5 s | 0.3 s | 13 |
| `cubes`, one gear row | 3.1 s | 3.1 s | 77 |
| Equipment compare (after the stream) | 0.2 s | 0.2 s | 11 |
| Equipment compare, second edit (cached runner) | 0.1 s | 0.1 s | 4 |
| Artifact potentials | 0.1 s | 0.1 s | 4 |
| Equipment compare FIRST after a compute (fresh pool, no Stat values tab visited) | 5.1 s | 5.0 s | 199 |

* **They reuse the baseline**: `placement.STATS["builds"]` is 354 after the whole sequence = two searches of 177 builds (the two computes); the stream, prepare, cubes, equipment and potentials add NO search build - they read the plan the compute made (pool + `memokey`), so
  no baseline search is redone (verified here by the counter, not assumed).
* **What the tabs cost is their own blocks**: a plain stat step is ONE build (0.03 s in Chapter Boss).  The Stat values table is 185 builds / 5.5 s CPU for its 29 rows (stats part alone, measured on the owner's Chapter Boss inputs), 90 % of it in eight rows:

| row | builds | CPU s |
|---|---:|---:|
| Skill Level 4th job | 30 | 1.39 |
| Max MP % (equips) | 34 | 1.14 |
| Skill Level all | 30 | 0.79 |
| Skill Level 2nd job | 30 | 0.59 |
| Skill Cooldown Decrease | 10 | 0.53 |
| Skill Level 3rd job | 14 | 0.28 |
| Max MP (flat) | 8 | 0.12 |
| Skill Level 1st job | 6 | 0.10 |
| the other 21 rows | 1 each | 0.03 each |

  The level rows are the three probes (+5 / +10 / +20) each with its own potion re-choice (~6 builds) and, when a probe loses, a full `baseline_plan` search; the MP rows enumerate probes the same way.  Proposals (not made: `engine/sensitivity.py` belongs to another agent's work): one potion re-choice per
  row when the candidate rotations are unchanged (`potion.signature` already tests it), and no `baseline_plan` search for a probe whose row is floored at 0 anyway (owner rule 2026-12-23).
* **Equipment compare / Artifact potentials wait for the whole stats part** of the character when it is the first tab opened (`PricingService.rates_context`): 5.0 s CPU / 199 builds in Chapter Boss, though the exact pricing needs only the baseline total and the crit facts (`rate_by_stat` is informational).
* The bit-identical items do not touch these numbers (Chapter Boss has no replay / Ignite wall and the blocks play a fixed plan); a Breakthrough stat table was not measured.

* **With the plan hint** every tab request carries the hint of the displayed compute (`plan_hint`; the hint of EXACTLY this character pins its plan, two builds instead of a search), so the tabs price the plan the compute displayed even when that plan came from a warm start, and the pool / result caches never mix two plans of the same inputs
  (`_plan_hint` is part of the cleaned inputs).  The pool keeps its one-flight rule per (character, plan).

## 7. The floor (what remains, and why)

* A compute is still ~200 full-model builds (cold) because the search is a sequence of judged candidates; per build the floor is the model's own arithmetic: the Chalice replay (Breakthrough, a third of a build), the Ignite wall DP, the poison DPs (Chapter Boss / World Boss, 44 % of a cold compute), 2 000 - 5 700 impact weights.
  The remaining exact-repeat rates are low (`rush_replay.simulate` 25 %, `wall_ticks` 29 %, companion 7 %, `Poison.factor` instants 20 % per build) and every cache is limited by the 512 MiB container (one `poison.distribution` entry is ~0.25 MB, so its LRU stays at 192).
* The repeated compute of the bit-identical build is bounded by the same builds (the damage part: the replay, the weights, the companion values): 7.6 s against 16.5 s cold in Chapter Boss, 9.4 s against 9.3 s in Breakthrough 32-2 (no stage repeats there).
* Only fewer builds change that: the warm start does it by not repeating the search (24 - 25 counted builds instead of 177 - 218).

## 8. Decisions for the owner

1. **Warm start through the signed plan hint: ON as shipped?**  Built as the owner asked: macro rule, deterministic (a pure function of the inputs and the hint the web sends back; no hint = today's answer bit for bit), consistent across tabs (the tabs price the displayed plan).  It is ON whenever a client sends a hint it got (the web does);
   `MSI_PLAN_HINT=0` switches it off on the server (none issued, received ones ignored).  The price: a taken case is on average 0.08 % ABOVE the full search over 98 cases, 12 are below it (worst -4.4 % in a 1.4 s Weapon Dungeon compute, -1.0 % elsewhere), and a change that moves a cast across a window or time bucket runs the full search (31 % of a matrix
   that is mostly "other" stats than damage; 2 % of the damage-only changes).  Gain: the repeated compute is 14 - 20 % of the cold one (estimated quiet machine: Chapter Boss 2.3 s against 12.2 s before, World Boss 3.1 against 11.4, Breakthrough 32-2 1.6 against 24.3, 45-7 2.9 against 37.4, Weapon Dungeon 0.5 against 1.3).
   Knobs: `warm.FIT` 0.99, `warm.MAX_CHANGE` 0.9 / `MIN_SCALE` 25, `macro.TIME_BUCKET_MS` 5 000 (a smaller bucket = stricter), `macro.BUFF_COVERAGE` "off", `placement.WARM_REPAIR_BUILDS` / `WARM_ANCHOR_BUILDS` 12 / 12.
   Sub-decisions: (a) the repair is GATED (it may only keep the signature); ungated it finds +0.36 % (Chapter Boss) / +0.50 % (World Boss) / +3.1 % (Weapon Dungeon) more in the first matrix but may drift to another structure - kept gated, the structure is the owner's point; (b) a content whose full search is cheap (Weapon Dungeon 1.4 s) skips the
   warm start altogether (it saves 1 s and carries the worst loss): DONE at integration (owner decision, `warm.CHEAP_CONTENTS`, section 11); (c) for a Cloud Run service with two instances `MSI_POOL_SECRET` must be shared (the deploy script already does it): otherwise a hint verifies only on the instance that issued it and the other instance runs the full search.
2. **Equipment compare / Artifact potentials wait for the whole Stat values part** of the character (`PricingService.rates_context`, the pool design): the first Equipment compare after a compute costs the full stat table (5.0 s CPU / 199 builds in Chapter Boss) although the answer only needs the total and the crit facts
   (`rate_by_stat` is informational).  Making the rates lazy changes no priced number but is an API / design change of the pool; not done.
3. **Stat values' heavy rows** (`engine/sensitivity.py`, another agent's file): skill-level rows with a Total MP cost ~30 builds each (3 probes x potion re-choice, plus a full `baseline_plan` search when a probe loses), Max MP % 34 + Max MP 8, Cooldown Decrease 10: together 164 of the 185 builds (90 %) and 4.97 of the 5.46 s CPU (91 %) of the Chapter Boss rows of the table.
   Proposals, none made: reuse one potion re-choice for the three level probes (the candidate rotations are the same unless the cost crosses a threshold: `signature` already tests it), and skip the `baseline_plan` search of a losing probe when the row will be floored at 0 anyway (owner rule 2026-12-23).
4. **Bigger caches are not available**: the container has 512 MiB; one poison-DP result is ~0.25 MB (192 kept today).  A compact encoding (arrays of doubles: ~7x smaller) would let a Breakthrough repeat hit (poison is ~11 % of it): a day of work for ~10 % of a repeated Breakthrough compute.
5. **Search budgets** are the only other lever and they cost accuracy: the closing stages (`_chip`, `_summon_pass`, the anchoring sweeps, the pinned sweep, the clear rule) are 52 % (124 of 238 builds in Breakthrough 32-2: `_chip` 21, `_summon_pass` 6, `_pinned` 55, `choose_clear` 42; 4.5 of 9.3 s CPU) of a Breakthrough compute's builds and each was added for a measured gain (KNOWN_GAPS "Chip search", "Pinned moves", "Anchoring sweep"; this report did not re-measure them).  Not touched.
6. Cloud Run: more vCPUs do not speed up one compute (the engine is single-threaded); only a faster CPU class would.


## 9. Verification

* Full `python3 tests/run_all.py` on the final tree (Python 3.11, PYTHONHASHSEED=0): **ALL GREEN** - golden 126 / 126 jobs, API 533 passed (14 skipped), web 1 391 vitest + tsc + `gen_xlsx_map --check` (894 s on a machine shared with other agents' runs, load 5 - 14; ~80 s when idle).
* New suites in that run: `test_strip_probe.py`, `test_motion_memo.py`, `test_search_memo.py`, `test_macro.py` (the macro signature on synthetic models: window per cast, slack ignored, bucket edges, JSON round trip, the gate), `test_warm_start.py` (state is JSON data of one structure, the neighbour rule,
  the macro / fit rules, a pure function of (inputs, state), the memo key contains the state, an exact state pins its plan, a cast-order entry, `MIN_SCALE`), `api/tests/test_plan_hint.py` (answer without a hint = the engine's compute + one additive field; same inputs + same hint = same answer on another app with a cold memo;
  forged / edited / foreign class / foreign content / pool hint / garbage ignored; hint A, hint B and none are separate pool and result-cache entries; the tabs price the displayed plan; the kill switch), `web/src/api.planhint.test.ts` (the web stores the hint per profile + content and sends it).
* Byte equality of the whole compute JSON against the baseline tree e423be4 (`cmp` of `json.dumps(result, sort_keys=True)`): Breakthrough 32-2 (after the strip probe, after the memos), Chapter Boss (after the search memos).  The potion key / tracks / wall memo changes are covered by the Breakthrough 32-2 run.

## 10. Re-measuring

```
python3 tests/perf/profile_compute.py "Breakthrough" 32-2          # cold + repeated compute with the per-stage table (CPU seconds)
python3 tests/perf/warm_matrix.py --classes fp_mage --contents "Chapter Boss" --changes boss_damage:1.10 attack_speed:1.10 [--buff-coverage exact|off] [--fit 0.99] [--ungated]
                                                                   # warm vs full (accuracy, CPU), the decision per case, and the macro structure the full search found
```

## 11. Cheap contents never start warm (integration, owner decision 2026-12-24)

Decision 1(b) of section 8 was taken at integration: a content whose whole cold compute is a few seconds is not warm-started (`warm.CHEAP_CONTENTS` = Weapon Dungeon, EXP Dungeon, Equipment Dungeon, Enhancement Dungeon).  The criterion is the measured cold compute, line = 4 s CPU, by
`python3 tests/perf/content_cost.py` (a fresh process per content; COLD = the first compute, REPEATED = the full search after boss damage +10 %, WARM = the same compute with the plan state of the first as a hint, the gate emptied for the measurement).  Late-game FP Mage sample with Total MP 12 000 for the
dungeons, the committed owner fixtures for Breakthrough 40-2 / Chapter Boss / World Boss (CPU seconds, load average 8 - 10 from other agents' jobs):

| content | cold s | builds | repeated (full search) s | warm s | warm builds | verdict |
|---|---:|---:|---:|---:|---:|---|
| Weapon Dungeon | 1.4 | 62 | 0.6 | 0.3 | 19 | cheap |
| EXP Dungeon | 1.5 | 56 | 0.9 | 0.4 | 19 | cheap |
| Equipment Dungeon | 3.0 | 102 | 1.4 | 0.6 | 26 | cheap |
| Enhancement Dungeon | 2.8 | 118 | 1.2 | 0.5 | 25 | cheap |
| Hero Dungeon | 4.7 | 113 | 2.2 | 0.5 | 18 | keeps the warm start (above the line; the owner profile reads 6.8 - 7.1 s) |
| Chapter Boss | 18.5 | 177 | 8.5 | 2.2 | 25 | keeps it |
| World Boss | 16.3 | 180 | 8.3 | 3.1 | 23 | keeps it |
| Breakthrough 40-2 | 15.1 | 217 | 15.7 | 1.0 | 19 | keeps it |

Owner profile (`msi-profiles (4).json`, Total MP 30 000 where the profile has 0, the API's placeholder; the same tree, load 5 - 14): Weapon Dungeon 3.5 - 4.0 s cold (96 builds) / 1.4 - 1.8 s repeated / 0.6 s warm, EXP Dungeon 2.7 - 2.9 / 1.6 - 1.9 / 1.1, Equipment Dungeon 3.1 - 3.6 / 1.6 - 1.8 / 0.6, Enhancement Dungeon 3.7 / 1.6,
Hero Dungeon 6.8 - 7.1 / 3.2 - 3.4 / 1.2.  A change the macro rule REFUSES (attack speed +10 %) cost 3.1 - 3.8 s on those dungeons against 1.4 - 1.9 s for the plain full search: the failed attempt plus a search that has not yet warmed the memos.  So on the four dungeons the warm start saves 0.3 - 1.0 s
when it is taken, costs 1.5 - 2 s when it is refused, and carried the worst accuracy loss of the matrix (-4.4 %, Weapon Dungeon Cooldown Decrease +2).

What the gate does (`placement.choose_hold`): for these contents a hint that is not EXACTLY the request's character is dropped before the memo key is made, so the answer and the memo entry are the plain search's, bit for bit; an exact hint still pins its plan (two builds instead of the search: the other tabs price the plan the compute displayed);
the in-process store (`MSI_WARM_START=1`) neither remembers nor serves them.  `STATS["warm_cheap"]` counts the dropped hints.  The matrix tool `warm_matrix.py` empties the gate (it measures the warm start itself).

## 12. After integration (measured on the merged tree, 2026-12-24)

The tree = `claude/goal-weights` (replay rules) + `claude/cdr-chains` + `claude/perf` + the cheap-content gate + `claude/cube-weight-clamp`.  Same tools and the same owner profile (`msi-profiles (4).json`, FP Mage) as section 1, one fresh process per flow and mode.
**Machine: quiet** (load average 3.2 - 4.2 during the whole series, no other test run of this agent in parallel); CPU seconds (`time.process_time`), Python 3.11, `PYTHONHASHSEED=0`.  Total MP as the API sends it (the profile's value, 30 000 where it is 0).
"Repeated" = the same compute after boss damage +10 % in the SAME process (the app's steady state); "with the hint" = that compute with the plan state of the first one (`plan_hint.state_of`, 0.01 - 0.09 s) as `_plan_hint`.

| flow | before (e423be4): cold / repeated | cold | builds | repeated, no hint | repeated, with the hint | builds | what the hint did | with the hint / before repeated |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| Breakthrough 32-2 | 23.9 / 24.3 s | 9.4 s | 230 | 9.7 s | **1.5 s** | 42 | warm start taken | 6 % |
| Breakthrough 45-7 | 36.8 / 37.4 s | 15.4 s | 286 | 15.9 s | **2.8 s** | 53 | warm start taken | 7 % |
| Chapter Boss 39 | 21.0 / 12.2 s | 16.4 s | 221 | 7.5 s | **2.3 s** | 55 | warm start taken | 19 % |
| World Boss 20 | 18.7 / 11.4 s | 15.5 s | 208 | 7.9 s | **3.4 s** | 49 | warm start taken | 29 % |
| Weapon Dungeon 123 | 3.0 / 1.3 s | 3.1 s | 102 | 1.4 s | 1.4 s | 101 | hint DROPPED (cheap content, section 11) | 105 % |

* The cold computes equal the "after (memos only)" column of section 1 (Breakthrough 32-2 9.3 s, 45-7 15.4 s, Chapter Boss 16.5 s, World Boss 15.7 s, Weapon Dungeon 3.0 s) within 1 - 5 %: the replay rules of `claude/goal-weights` (survivors first, stun jump, first boss contact) and the cooldown / never-worse code add no measurable cost to a compute.
* The repeated compute with the hint is 6 - 29 % of the "before" repeated compute in the four long flows (section 1 estimated 7 / 8 / 19 / 27 % from the ratio to the cold compute of a loaded run; measured now: 6 / 7 / 19 / 29 %), and 16 - 21 % of the integrated cold compute.  The Weapon Dungeon stays at the full search (1.4 s) by the owner's decision.
* Accuracy of the hinted compute against the full search of the same changed character (boss DPS / normal DPS, the weighted blend never Total DPS): Breakthrough 32-2 identical / identical, 45-7 +0.12 % / identical, Chapter Boss +0.11 % / identical, World Boss +0.50 % / identical, Weapon Dungeon identical (it IS the full search).  Never below the full search in these five flows.

**Stat values stream** (`sensitivity.run_iter`, the `stats` part = the Stat values table, 29 rows, after a compute whose hint pins the displayed plan: `hint_pinned` 1, no placement search; owner profile, load 4):

| content | compute (cold) | stream CPU | model builds | rows below 100 |
|---|---:|---:|---:|---|
| Breakthrough 40-2 (Blaze Wizard Lv 4, Total MP 19 349) | 15.0 s | **5.6 s** | 195 | none (the owner's profile reads no negative row) |
| World Boss 20 (Wind Archer Lv 5, Total MP 18 602) | 16.0 s | **7.4 s** | 202 | only Companion Summoning Time 99.9455 (-0.0545 %: the companion model's own window arithmetic, the known dip) |

All five parts of the stream (stats, artifacts, companions, summon time, cooldown milestones: 114 rows): Breakthrough 40-2 11.4 s / 363 builds, World Boss 14.1 s / 365 builds (the `stats` part finishes last: the heavy probes run last).  In the other parts a value under 100 is not a loss
(the milestone table reads the percentage GAIN of a cooldown decrease, every value positive; the companion table compares OTHER companions with the chosen one).  For reference the same Breakthrough 40-2 stream took 29.0 s through the API on 2026-12-23 (KNOWN_GAPS "Wave memo"): about half of the drop is the
plan hint (the stream prices the displayed plan with two builds instead of its own search), the rest the memos and the cheaper never-worse / cooldown-chain rows.

Re-measure: `python3 tests/perf/profile_compute.py`, `tests/perf/content_cost.py` and the owner-profile scripts of this section (`/tmp` helpers are not committed: they read the profile file next to this machine's Downloads folder; the committed fixtures `tests/golden/fp_mage_owner_*_inputs.json` give the same
Breakthrough 40-2 / Chapter Boss / World Boss characters).

## 13. Cube pricing (2026-12-24, after the release f281bff; owner: "Cube pricing still takes very long")

Tools: `tests/perf/cubes_flow.py` (the Cubes tab as the web drives it, through the API test client: CPU seconds, model builds, requests per step), `tests/perf/cubes_accuracy.py` (speed and accuracy of the opt-in modes, one process per mode), `tests/perf/cubes_neighbour_reuse.patch` (the reuse prototype, section 13.6).
Owner profile (`msi-profiles (4).json`, FP Mage, Blaze Wizard Lv 4, his artifacts and the 16 x 2 cube rows he typed), CPU seconds (`time.process_time`, every thread) on a machine with load 4 - 6 (other agents' jobs: the before and after of each content were measured back to back, one fresh process each; a before / after pair is comparable to a few %,
two measurements of the same step differ by up to 10 % between runs).  Cloud Run (1 vCPU) is about 2x slower than this machine.

### 13.1 What the web does when the owner opens the Cubes tab and presses Calculate

1. ONE `POST cubes/prepare` (NDJSON stream; body = the inputs + `mp_pct_potentials` + the 16 - 32 gear rows + `plan_hint` + `pool_hint`, 8 - 12 KB).  Server: the character's stat rows (the pool's single flight: the whole 29 - 31 row Stat values table) and then the pricing model (`pricing_from_sensitivity`).
2. Then `POST cubes` with `only` = 3 rows per request, SEQUENTIALLY (`CubesRunner`, `CUBES_CHUNK_ROWS` = 3: 6 requests for the 16 rows of the default track "Potential", 11 for "Both"), each request repeating the whole body.  Server: `cubes_lookup` (row cache), the pricing (cache hit), `cubes.recommend` for the missing rows,
   JSON of 3 rows (each with the 1 001-point EV curve: ~100 KB for 16 rows; 0.02 s for six cached requests).  Caches: row cache 256 entries (key = class + inputs + the gear's Max MP % total + the row + the gear-wide lines that exceed the typed total), pricing 16, light rows 32, pool 32, all 600 s.
3. "Very long" is the FIRST Calculate of a character and again after EVERY edit of a stat in the calculator (a new character: its stat rows, its pricing, its knots and curves, every row); an edit of ONE gear line costs 0.03 s (the row's own roll enumeration: every model total it needs was already evaluated by the other rows) except a Max MP % line (another pricing key: every row is new).

### 13.2 Where the time went (before), Breakthrough 40-2, CPU s / builds

| step | CPU s | builds | what it is |
|---|---:|---:|---|
| `cubes/prepare` | 6.3 | 209 | the 29 Stat values rows (the pool flight): the skill-level / Max MP / Cooldown Decrease rows are 90 % of it (section 6); then the pricing model 0.7 s (a second `_Base`, the plan, the companion stand-in knots) |
| 16 rows, 6 requests | 7.2 | 215 | first chunk 3.4 s / 109 builds (it builds every knot its rows need), second 1.9 s / 57, third 1.3 s / 40, the remaining 7 rows 0.6 s |
| (a Max MP % edit, then Calculate) | 7.3 | 192 | the pricing key changes: a new Stat values flight (the two MP rows) + every row |

* **The rows are model builds**: 215 builds = 128 in the KNOTS of the five smoothed stats (`engine/smoothing.py` RECORDS: Buff Duration 5 knots / 50 builds / 1.35 s, Max MP % 4 / 43 / 1.05 s, Skill Level all 3 / 30 / 0.67 s, Cooldown Decrease 3 / 19 / 0.71 s, Companion Summoning Time 5 / 5), 87 in the curves
  (main stat % 33 builds / 0.84 s - its parabola check fails in Breakthrough, so every total is a run -, Basic Attack Target Increase 9 / 0.60 s, Defense Penetration 4, Critical Rate 8, flat main stat 4).  A knot is ~10 builds because it chooses the MP-potion moment again (`potion._choose`: a light timeline build, the cheap estimate of EVERY candidate rotation, the exact build of the best two) and then runs the model once.
  By kind: 102 full builds (2.7 s), 84 potion estimates (2.3 s: in Breakthrough a cheap `_poison_tol` build costs as much as a full one), 29 light timeline builds (0.1 s).  World Boss: knots 111 of 169 builds = 5.1 of 8.5 s, the 67 estimates alone 3.6 s.
* `ModelBase.result()` (called by every block for three numbers) was 12.6 % of the rows (0.9 s: in Breakthrough it attaches the Codex replay, two replays of the clear).  The pure-Python part of 16 rows is about 1.3 s (the optimal-stopping trace `_trace_python` 0.6, the improvement chain 0.2, the roll enumerations `_lines_core` 0.4); there is NO numpy in the production image (the backend falls back to Python).
* **Per gear row but depends on the character only**: nothing is redone between rows - the knots (`smoothing._STORE`), the curve runs (`LineRunner._cache`), the roll enumerations (`Pricing.shared`) and the pricing are shared by every chunk and by the second track (a second track adds 3.5 s for its 16 rows).
  **Redone after a small stat edit**: all of it (the character is new): the stat rows, the baseline plan (hint-pinned: 2 builds), the pricing, every knot and every curve total.  **Redone after a Max MP % line edit** although it depends on the character only: the curve runs (a new `LineRunner`); the knots of the non-MP stats were already shared.
* Serialisation, validation and request overhead: 3 ms per request (six cached requests 0.02 s); the roll-distribution enumeration is 0.4 s per 16 rows, never the bottleneck.

### 13.3 What was done (bit-identical), with bounds

| item | what | bound / memory | pinned by |
|---|---|---|---|
| light stat rows | the cube pricing in lines mode never reads the rate of a stat that has a model curve (Critical Rate, Attack Speed, Defense Penetration, every skill level line, Basic Attack Target Increase, Cooldown Decrease, Buff Duration, Companion Summoning Time, the main stat, Final Damage, Max MP %); only the stats WITHOUT a curve read a row (`engine.cubes.lines_rate_keys` / `certain_curve_stats`: 6 - 9 plain +1 steps such as Damage %, Critical Damage %, Skill Damage %), so `cubes/prepare` builds those rows (`sensitivity.run_iter(stat_keys=)`, rows are independent) instead of the 29: 6.3 s -> 0.7 s.  A running or finished pool flight is followed instead (the Stat values tab, Equipment compare), a hint-seeded context wins as before | 32 entries, 600 s (`PricingService.light`), key = the pool's character key + Max MP % total | `test_cube_pricing_speed.py` (partial table == the full table's rows; the NaN-poison audit over the 16 classes: no curve stat's rate is read; pricing from the needed rows == from all rows), `api/tests/test_cubes_light.py` |
| `dps_triple` | `_Base.block` reads `(total, boss, normal)` straight from the model (`ModelBase.dps_triple`, the very operands of `result()`) instead of building the whole result (rows, companion block, artifact report, the Breakthrough replay) | none | `test_cube_pricing_speed.py` (every class x boss content, three classes x every content, the owner characters: bit-equal to `result()`; `block` incl. the stun signature) |
| model-run memo | every `LineRunner` model run (`_run`) is kept per process by (canonical inputs, totals, potion mode, and the gear's Max MP % lines for the MP runs only): a pricing rebuilt for the same character (another Max MP % total, an expired pricing, Equipment compare's runner) repeats nothing | 4 096 entries (`RUN_MEMO_SIZE`, < 1 MB, least recently used first, locked) | `test_cube_pricing_speed.py` (memoised == unmemoised, a second runner makes no run, another character / another Max MP % total of an MP run never shares, bounded) |

The rows of the API (`cubes` answers, both tracks, 32 rows) of the owner's four cases (Breakthrough 40-2, 32-2, World Boss, Chapter Boss) are BYTE-EQUAL to those of the tree before (`cmp` of the JSON of every chunk answer, `/tmp` helpers not committed; the golden suites are unchanged, no golden was touched).

### 13.4 Result (CPU s / builds; first open = `cubes/prepare` + the 16 rows of the default track; "one stat edit" = boss damage +10 %, `plan_hint` on, then Calculate again)

| content | step | before: CPU s / builds | after: CPU s / builds | after / before |
|---|---|---:|---:|---:|
| Breakthrough 40-2 | first open: `cubes/prepare` | 6.5 / 212 | 0.7 / 23 | 10 % |
| Breakthrough 40-2 | first open: 16 rows, 6 requests | 7.5 / 215 | 7.1 / 217 | 95 % |
| Breakthrough 40-2 | **first open total** | 14.0 / 427 | 7.7 / 240 | 55 % |
| Breakthrough 40-2 | after ONE stat edit: `cubes/prepare` | 6.6 / 212 | 0.8 / 23 | 12 % |
| Breakthrough 40-2 | after ONE stat edit: 16 rows | 7.6 / 215 | 7.4 / 217 | 97 % |
| Breakthrough 40-2 | **after ONE stat edit total** | 14.2 / 427 | 8.2 / 240 | 57 % |
| Breakthrough 40-2 | edit a Critical Rate line of one row | 0.0 / 0 | 0.0 / 0 | 100 % |
| Breakthrough 40-2 | edit a Max MP % line (new pricing key) | 7.3 / 192 | 2.4 / 58 | 33 % |
| Breakthrough 40-2 | edit a Damage % line of one row | 0.0 / 0 | 0.1 / 0 | 167 % |
| Breakthrough 32-2 | first open: `cubes/prepare` | 7.4 / 220 | 0.8 / 23 | 11 % |
| Breakthrough 32-2 | first open: 16 rows, 6 requests | 7.2 / 181 | 6.3 / 183 | 87 % |
| Breakthrough 32-2 | **first open total** | 14.6 / 401 | 7.1 / 206 | 48 % |
| Breakthrough 32-2 | after ONE stat edit: `cubes/prepare` | 7.3 / 220 | 0.8 / 23 | 10 % |
| Breakthrough 32-2 | after ONE stat edit: 16 rows | 7.1 / 181 | 5.9 / 183 | 83 % |
| Breakthrough 32-2 | **after ONE stat edit total** | 14.4 / 401 | 6.7 / 206 | 46 % |
| Breakthrough 32-2 | edit a Critical Rate line of one row | 0.0 / 0 | 0.0 / 0 | 100 % |
| Breakthrough 32-2 | edit a Max MP % line (new pricing key) | 6.9 / 159 | 2.2 / 54 | 32 % |
| Breakthrough 32-2 | edit a Damage % line of one row | 0.0 / 0 | 0.0 / 0 | 100 % |
| World Boss | first open: `cubes/prepare` | 8.1 / 216 | 0.7 / 21 | 8 % |
| World Boss | first open: 16 rows, 6 requests | 8.4 / 167 | 8.6 / 169 | 102 % |
| World Boss | **first open total** | 16.4 / 383 | 9.2 / 190 | 56 % |
| World Boss | after ONE stat edit: `cubes/prepare` | 9.3 / 234 | 0.8 / 21 | 8 % |
| World Boss | after ONE stat edit: 16 rows | 8.4 / 167 | 9.1 / 169 | 108 % |
| World Boss | **after ONE stat edit total** | 17.7 / 401 | 9.8 / 190 | 56 % |
| World Boss | edit a Critical Rate line of one row | 0.0 / 0 | 0.0 / 0 | 100 % |
| World Boss | edit a Max MP % line (new pricing key) | 4.8 / 145 | 1.8 / 41 | 37 % |
| World Boss | edit a Damage % line of one row | 0.0 / 0 | 0.0 / 0 | 100 % |
| Chapter Boss | first open: `cubes/prepare` | 6.0 / 193 | 0.5 / 21 | 8 % |
| Chapter Boss | first open: 16 rows, 6 requests | 7.5 / 166 | 7.7 / 168 | 103 % |
| Chapter Boss | **first open total** | 13.5 / 359 | 8.2 / 189 | 61 % |
| Chapter Boss | after ONE stat edit: `cubes/prepare` | 6.5 / 194 | 0.6 / 21 | 8 % |
| Chapter Boss | after ONE stat edit: 16 rows | 7.3 / 163 | 7.6 / 165 | 104 % |
| Chapter Boss | **after ONE stat edit total** | 13.8 / 357 | 8.1 / 186 | 59 % |
| Chapter Boss | edit a Critical Rate line of one row | 0.0 / 0 | 0.0 / 0 | 100 % |
| Chapter Boss | edit a Max MP % line (new pricing key) | 4.3 / 143 | 1.6 / 40 | 38 % |
| Chapter Boss | edit a Damage % line of one row | 0.0 / 0 | 0.0 / 0 | 100 % |

* The first open is 48 - 61 % of before (Breakthrough 40-2 14.0 -> 7.7 s, 32-2 14.6 -> 7.1, World Boss 16.4 -> 9.2, Chapter Boss 13.5 -> 8.2; Cloud Run about twice that: 28 -> 15 s on Breakthrough 40-2), and the silence before the first row is 0.7 s instead of 6.5 s (then the first three rows after about 3.4 s: they build every knot their slots need).
  The steady state after a stat edit is the same (46 - 59 %): everything is a new character.  `cubes/prepare` itself is 8 - 12 % of before; the 16 rows are 83 - 108 % of before - the rows are model builds, and in World Boss / Chapter Boss (poison DP: 75 - 90 ms per build) `result()` was cheap, so `dps_triple` gains nothing there (Breakthrough 5 - 13 %).
* A Max MP % line edit costs 32 - 38 % of before (the run memo: only the MP runs and the MP knots are new); every other gear edit is one row of 0.03 s, before and after.  Both tracks (32 rows), Breakthrough 40-2: before 6.5 + 10.7 = 17.2 s, after 0.7 + 9.7 = 10.4 s (60 %).
* **The 20 - 30 % target is NOT reached by bit-identical changes**: what is left (7 - 9 s for 16 rows) is 120 - 170 full-model builds - the knots (60 % of the builds in World Boss, 55 % in Breakthrough) and the curve totals - plus 1.3 s of pure Python.

### 13.5 Approximations measured (default OFF, nothing of this is switched on)

*(2026-12-24, later: the `local` mode below is gone - the potion search it approximated was removed by the constant MP potion rule, section 14; `cubes_accuracy.py` keeps `exact` and `cdr2`.)*

`python3 tests/perf/cubes_accuracy.py run <content> [<stage>] --mode <mode>` + `compare`: the 32 rows (both tracks) of the owner's gear, the owner's character; differences in PERCENTAGE POINTS of DPS of what the rows show (`current_value_pct`, `row_loss_pct`, each `line_loss_pct`, the EV % at 5 / 25 / 100 / 300 / 1 000 cubes).  Time = prepare + rows, % of the exact mode of the same content.

| mode | what | Breakthrough 40-2 | Breakthrough 32-2 | World Boss | Chapter Boss |
|---|---|---|---|---|---|
| `local` (`LineRunner.knot_local_potion`) | a knot chooses its MP-potion moment by the LOCAL search around the baseline's choice (about half the builds) | 79 %; mean 0.005 / worst 0.037 pp | 84 %; 0.016 / 0.31 pp | 85 %; **0.17 / 5.4 pp**, 3 verdicts change | 89 %; 0.0003 / 0.017 pp |
| `cdr2` (`sensitivity.MAX_VERIFY` 5 -> 2) | the Cooldown Decrease chain verification plays 2 proposals per value | 89 %; 0.0000 / 0.002 pp | 89 %; 0.0000 / 0.005 pp | 96 %; 0.0001 / 0.012 pp | 96 %; 0.0000 / 0.004 pp |
| both | | 77 %; 0.005 / 0.037 pp | 70 %; 0.016 / 0.31 pp | 82 %; 0.17 / 5.4 pp | 87 %; 0.0003 / 0.017 pp |

* `local` is NOT acceptable: the World Boss worst case is Necklace / Potential "what the worn lines are worth" 10.7 % -> 16.1 % (an All Skill Level knot whose local potion search stopped at a worse rotation) and 3 of the 32 rows change their verdict (yes / maybe / no at 100 cubes).  It is the search the KNOWN_GAPS "Potion timing chosen by DPS" section already refuses for every number shown as "the model's value".
* `cdr2` is harmless (<= 0.012 pp) but saves only 4 - 11 %; `MAX_VERIFY` is one module constant of the Stat values' Cooldown Decrease row too, so a cube-only value would need a parameter on `cooldown_block`.  Not done.

### 13.6 The only lever that reaches the target: carry a neighbouring character's work over (PROTOTYPE, `tests/perf/cubes_neighbour_reuse.patch`, not in the engine)

*(2026-12-24, later: the prototype reused the knots' POTION decisions; with the constant MP potion rule there is nothing to reuse of that kind and the patch no longer applies - kept as the record of the measurement.  The value-reuse half is untouched by the rule and is the lever that remains, section 14.)*

After a stat edit that moves only DAMAGE numbers (boss / normal / final / skill / crit damage, attack %, flat attack ...) a neighbour's knots and curve totals are still right: the same casts, cooldowns and MP costs, only every branch is a little larger.  The prototype keeps, in PROCESS MEMORY, (a) the MP-potion decision of every knot
(`DECISION_REUSE`: the edited character plays the neighbour's potion moment at that knot instead of searching it: 1 build per knot instead of ~10), and (b) the neighbour's plain model runs scaled by the ratio of the two anchors, after ONE real run of the same stat group agreed within 5e-4 (`VALUE_REUSE`).  The neighbour must have EXACTLY the same plan (hold, potion) and every non-damage input.
Measured after the owner's flow (compute with the warm-start `plan_hint`, then Calculate; 32 rows; prepare + rows, % of the exact run of the same edited character):

| edit | Breakthrough 40-2: time | mean / worst difference | note |
|---|---:|---|---|
| boss damage +10 % | 50 % (66 builds instead of 253) | 0.0001 / 0.003 pp | |
| final damage +10 % | 68 % | 0.0008 / 0.084 pp | |
| attack % +10 % | 65 % | 0.0017 / 0.105 pp | 3 rows' smallest N moves by >= 10 cubes |
| crit damage +20 | 51 % | 0.010 / 0.178 pp | 4 rows' smallest N moves by >= 10 cubes |
| boss damage +25 % | 98 % | - | no neighbour: the warm start refused the old plan, another hold |
| World Boss: boss damage +10 %, final damage +10 % | 99 % / 112 % | - | no neighbour: the warm plan moved a cast by a few hundred ms inside its window (exact plan equality is too strict there) |

* Even a perfect reuse stops at about 50 % of the exact run for 32 rows: 66 builds (2.4 s) plus about 2.1 s of PURE PYTHON (the optimal-stopping trace 1.3 s - ~0.1 s per row that starts at Legendary, a 714-bucket pity table x 1 000 cubes -, the improvement chain 0.5 s, the enumerations 0.8 s in a cProfile of the second pass) and the 0.7 s prepare.  With numpy in the image the trace is 2.7x faster (measured with the system numpy: second pass 5.6 -> 3.4 cProfile-seconds), the rows differ at 1e-12.
* Why it is a prototype: the neighbour lives in server memory, so the answer would depend on what this instance computed before (the plan hint was built to avoid exactly that: the warm start's neighbour travels in a signed hint the web sends back).  A shipped version = the decisions (<= 40 small integers) and the scaled runs' key data in a signed `cube_hint`, a structure id that tolerates the macro-equal plan (the plan hint's signature) instead of the exact hold, tests like the warm start's.
* Estimated outcome for the owner's steady state if all of it were done (reuse + numpy): prepare 0.7 s + 16 rows ~2 s = about 20 % of the 13.3 s before, for the edits the plan hint warm-starts (the majority of damage-only edits; 0 of 2 in World Boss as built).

### 13.7 The floor, and the decisions for the owner

* **Floor of the bit-identical work**: ~50 - 60 % of before.  A model build is 26 ms in Breakthrough (the Chalice replay 15 ms of it, the Ignite wall DP, the companion model) and 45 - 90 ms in Chapter / World Boss (the poison DPs); the 16 default rows need 120 - 170 of them because every knot re-chooses the potion (the full search is what keeps the knot values right: `local` shows what it costs to skip it) and every row's base state needs its own totals.  What was avoidable (the 29-row table, the result object, the repeated runs of one character) is gone.
* **Decisions**: (1) Ship the bit-identical set (done, nothing to decide: byte-equal rows).  (2) Build the neighbour reuse as a signed `cube_hint` (section 13.6: to ~25 % of before in the steady state of the damage-only edits, <= 0.18 pp, a day or two of work; the numbers then depend on the hint like the plan does)?
  (3) Put numpy into the API image (`api/requirements.txt`: ~30 MB, the cube trace 2.7x faster; the rows then equal the Python backend to 1e-12, not bit for bit - the goldens use 1e-9)?  (4) More vCPUs on Cloud Run do not speed up one Calculate (single thread); the knots are independent, so a process pool would, at 2 - 4x the CPU bill.
  (5) Equipment compare / Artifact potentials still wait for the whole Stat values table (`PricingService.rates_context`, section 8 item 2); the same light-rows idea does not apply there without changing `rate_by_stat`.  (6) `local` stays off (5.4 pp), `cdr2` is not worth a parameter.
* Why the first chunk still takes 3.4 s: it builds every knot the first three slots need; the web asks in slot order.  No order of the rows reduces the total (every row's own totals are needed anyway; the 7 rows after the first nine cost 0.5 s of the 7.2 s because the earlier rows already built what they share).

### 13.8 Re-measuring

```
.venv/bin/python tests/perf/cubes_flow.py "Breakthrough" 40-2 [--track Both] [--no-plan-hint] [--steps compute,prepare,rows,gear,stat]   # the table of 13.4 (needs the owner's profile json; MSI_OWNER_PROFILE=<path>)
.venv/bin/python tests/perf/cubes_accuracy.py run "World Boss" --mode exact|local|cdr2|local+cdr2 [--edit boss_damage:1.10 [--prime]]   # one process per mode, then:  ... compare "World Boss" --modes local cdr2
```

## 14. After the constant MP potion rule (2026-12-24; owner: "let's get rid of that [the potion search] ... save the compute because it is SO NOT WORTH IT")

The MP potion is no search any more (KNOWN_GAPS "Constant MP potion rule 2026-12-24"): the first potion at a constant trigger (Icy Soul Rock 70 %; the mages and Blaze Wizard 40 %; otherwise 10 % or the dearest cast rounded up), every later one when the 12 s cooldown is over.  Removed from the cost: the potion search of every compute (`choose_potion` before the placement, `choose_after_hold` after it, the chip search's alternatives and their re-choices, the summon pass's and the pinned sweep's finalist re-choices), the per-block re-choice of every Stat values probe, the per-knot re-choice of every cube / equipment / potentials knot, the cheap-estimate ranking builds of FP Mage (`_poison_tol`).

**Method.**  One process per measurement, `time.process_time()` (CPU seconds of the process), model builds = `ModelBase.__init__` calls, the owner's FP Mage profile of 2026-12-24 (`Fire_Poison_Arch_Mage_Excel_import_ (1).json`: Chapter Boss 18,456 / Breakthrough 19,349 / World Boss 18,602 Total MP).  BEFORE = the Part A merged tree (`89d833c`, exported with `git archive`), AFTER = this branch, measured one after the other, sequentially, on a machine with a load average of 3 - 5 (other agents share it: the seconds are good to ~10 %, the builds are exact).  A first pass run in parallel at load 30 - 60 read 10 - 25 % more seconds on both sides and the same builds.  "one stat edit" = boss damage +10 % after the cold compute in the same process (placement memos warm, no plan hint).  Tools: `tests/perf/owner_profile_cost.py` (compute / Stat values rows of the owner's import JSON, with the sha256 of the whole row dump), `tests/perf/cubes_flow.py` for the Cubes flow.

| flow (owner FP Mage profile) | before cold | after cold | before one stat edit | after one stat edit | before repeat | after repeat |
|---|---|---|---|---|---|---|
| Chapter Boss (Total MP 18,456) | 18.2 s / 246 | 13.4 s / 171 | 8.6 s / 245 | 9.2 s / 178 | 0.0 s / 1 | 0.0 s / 1 |
| Breakthrough 32-2 (19,349) | 9.2 s / 230 | 6.6 s / 175 | 9.4 s / 229 | 5.5 s / 174 | 0.1 s / 2 | 0.1 s / 2 |
| Breakthrough 40-2 (19,349) | 14.3 s / 290 | 11.4 s / 201 | 14.6 s / 286 | 12.0 s / 209 | 0.1 s / 2 | 0.1 s / 2 |
| World Boss (18,602) | 15.6 s / 208 | 13.4 s / 171 | 8.2 s / 207 | 6.9 s / 170 | 0.0 s / 1 | 0.0 s / 1 |

| Stat values stream (all stat rows) | before | after |
|---|---|---|
| Chapter Boss, Total MP 18,456 | 27.5 s / 641 builds | 15.5 s / 242 builds |
| Breakthrough 40-2, Total MP 19,349 | 23.0 s / 682 builds | 13.6 s / 272 builds |
| Chapter Boss, Total MP 99,999,999 | 16.3 s / 302 builds | 16.0 s / 255 builds |
| Breakthrough 40-2, Total MP 99,999,999 | 13.6 s / 318 builds | 13.1 s / 265 builds |

| row (units per 1 % DPS) | CB 18,456 before | after | BT 40-2 19,349 before | after | CB 99,999,999 | BT 99,999,999 |
|---|---|---|---|---|---|---|
| skill_lvl_4th | 5.45 | 7.20 | 4.39 | 4.12 | 3.86 | 3.64 |
| skill_lvl_all | 2.76 | 3.18 | 2.53 | 2.42 | 2.29 | 2.27 |
| attack_speed | 6.72 | 7.05 | 8.12 | 7.98 | 5.87 | 6.84 |
| buff_duration_increase_pct | 2.19 | 3.10 | 33.56 | 1.73 | 2.70 | 1.16 |
| skill_cooldown_decrease | 0.91 | 0.89 | 0.77 | 21.26 | 0.81 | 2.79 |
| mp_flat | 628.08 | 1391.05 | 1834.21 | 402.56 | - | - |
| mp_pct_equips | 6.52 | 14.44 | 18.16 | 3.98 | 7631926160.60 | - |

sha big CB before/after: edea32b3b24b299c edea32b3b24b299c  BT: e563d74423cf00ba e563d74423cf00ba


**Cubes tab** (`tests/perf/cubes_flow.py`, through the API test client, 32 gear rows / 16 rows of the default track "Potential", plan hint on; CPU s / builds):

| step | Breakthrough 40-2 before | after | Chapter Boss before | after |
|---|---|---|---|---|
| compute, cold | 14.4 / 293 | 11.5 / 204 | 16.6 / 223 | 17.4 / 183 |
| `cubes/prepare` | 0.69 / 23 | 0.68 / 21 | 0.46 / 21 | 0.46 / 19 |
| the 16 rows (6 requests) | 7.83 / 290 | 3.93 / 102 | 8.44 / 228 | 3.53 / 79 |
| **first open (prepare + rows)** | **8.5 / 313** | **4.6 / 123** | **8.9 / 249** | **4.0 / 98** |
| after a Max MP % line edit: prepare + rows | 0.34 + 2.14 / 81 | 0.33 + 0.89 / 18 | 0.21 + 1.41 / 48 | 0.21 + 0.88 / 16 |
| after ONE stat edit: compute (plan hint) | 1.85 / 43 | 1.55 / 28 | 2.70 / 57 | 1.82 / 30 |
| after one stat edit: prepare + rows | 0.66 + 7.70 / 313 | 0.62 + 3.74 / 123 | 0.52 + 8.26 / 246 | 0.46 + 3.15 / 98 |
| **after one stat edit, whole** | **10.2 / 356** | **5.9 / 151** | **11.5 / 303** | **5.4 / 128** |

**What the rule removed, by consumer** (builds, Breakthrough 40-2 before -> after): a cold compute 290 -> 201 (the potion search, the chip alternatives and the finalist re-choices); the Stat values stream 682 -> 272 (every level / MP / CDR / Buff Duration probe chose its potion again: 3 x ~10 builds per skill-level row); the 16 cube rows 290 -> 102 (each smoothed-stat knot re-chose it, ~10 builds a knot).  The cheap-estimate builds of FP Mage (`_poison_tol`) are gone with it.  What stays in the Cubes flow is the knots' own model run (1 build per knot) and the pricing's two-candidate probe (`block_or_loose`).

**At unlimited MP nothing changed**: the Stat values tables of the owner profile at 99,999,999 Total MP are bit-identical (sha256 of the whole row dump equal, Chapter Boss and Breakthrough 40-2); their time is the same (16.3 -> 16.0 s, 13.6 -> 13.1 s; the build counts fall 302 -> 255 and 318 -> 265 because the cheap potion estimate builds of the plan search are gone too).

**The floor**: the cold compute is the placement search (~170 - 200 builds at ~65 ms), unchanged by this rule; a warm start through the plan hint (section 5) remains the lever for an edit loop.
