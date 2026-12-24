# Performance, 2026-12-24

Owner requirement (2026-12-24): *"currently running anything in the app takes so long we need to cut it short to 20-30 % of the current run times for it to be more usable in most cases.  1 or 2 heavy calculations could be done at the
beginning, but steady state performance must improve"*, preferably without taking from accuracy.

Everything here was measured on the owner's profile (`msi-profiles (4).json`, FP Mage, the companion, artifacts and stats of each content as saved) with the tools in `tests/perf/` (`profile_compute.py`, `stages.py`, `warm_matrix.py`).
Baseline = `claude/goal-weights` e423be4.

**Units.**  Seconds are CPU seconds of one process (`time.process_time`), not wall clock: the machine is shared with other jobs (load 4 .. 45 during these runs).  The before / after pairs of section 1 were measured back to back on a quiet machine
(load about 4).  Cloud Run (1 vCPU) runs the same code about 2x slower than this machine; the container has 512 MiB.  "Cold" = the first compute of a character in a process, "repeated" = the same compute again after ONE small stat change (boss damage + 10 %):
the owner's steady state (every `compute` of the web app after the first).

## 1. Result

| flow | before: cold | before: repeated | after: cold | after: repeated | repeated, warm start ON |
|---|---:|---:|---:|---:|---:|
| Weapon Dungeon | 3.0 s | 1.3 s | 3.0 s | 1.2 s (96 %) | 0.6 s (43 %) |
| World Boss | 18.7 s | 11.4 s | 15.7 s | 8.1 s (71 %) | 3.4 s (30 %) |
| Chapter Boss | 21.0 s | 12.2 s | 16.5 s | 7.6 s (62 %) | 2.8 s (23 %) |
| Breakthrough 32-2 | 23.9 s | 24.3 s | 9.3 s | 9.4 s (39 %) | 2.1 s (9 %) |
| Breakthrough 45-7 | 36.8 s | 37.4 s | 15.4 s | 15.8 s (42 %) | 2.9 s (8 %) |

* **Bit-identical items only** (the "after" columns without warm start): the compute JSON of the owner's Breakthrough 32-2 and Chapter Boss is byte-equal to the baseline's (`cmp`), the golden suites are unchanged.  Cold computes get 1.0 - 2.6x faster
  (Breakthrough 32-2 2.6x, 45-7 2.4x, Chapter Boss 1.3x, World Boss 1.2x, Weapon Dungeon 1.0x) and repeated ones 1.1 - 2.6x (Breakthrough 2.6 / 2.4x, Chapter Boss 1.6x, World Boss 1.4x, Weapon Dungeon 1.1x): the Breakthrough repeat is down to 39 - 42 % of before,
  Chapter Boss / World Boss to 62 - 71 %.  That is the floor of what can be cut without changing a number (section 7).
* **Warm start** (a PROTOTYPE, default OFF, section 5) takes the repeated compute of a damage-only change to 8 - 43 % of before (Breakthrough 8 - 9 %, Chapter Boss 23 %, World Boss 30 %, Weapon Dungeon 43 %): in the 56-case matrix the result is never lower than the full search's by more than 0.03 %
  (mean +0.4 %), and a change that moves the cast timing runs the full search.  It is the only item that gets Chapter Boss / World Boss under the owner's 30 % target; it is the owner's decision (section 8).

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

## 5. Warm start (PROTOTYPE, default OFF)

`engine/common/warm.py` + `placement._warm`; switch `MSI_WARM_START=1` / `warm.ENABLED`.  **Not accuracy-neutral: the owner decides.**

* **Neighbour**: the same class and the same structure (content, stage, companion and level, artifacts and stars, level, Total MP, hidden inputs), every other number within 30 % of the remembered character's.  <= 64 remembered characters (a plan is a short tuple).
* **Rule "plan still fits"** (else the full search runs, as today): (1) TIMING: the remembered plan played at the changed character must make exactly the casts it made before (a light build of the bare timeline, milliseconds) - an attack speed, cooldown, buff duration, skill level, MP change
  moves the schedule and is another problem; (2) FIT: its objective gain over the plain rotation, one full-model build at the potion chosen for it, must reach 97 % of the gain it had.
* **Repair**: the pipeline's local moves (<= 12 builds) and the anchoring sweep (<= 12 builds), both of which only accept improvements, so the plan is never below the plan it started from by the objective; Breakthrough from chapter 20 then goes through the clear rule against the old plan.
  A finished search costs two builds more (`_remember`).
* **Accuracy** = the weighted relative growth of the warm result over the FULL search's result at the same character, `(1-w) boss_warm / boss_full + w normal_warm / normal_full - 1`.

| class | content | change | warm CPU s | full CPU s | CPU saved | builds warm / full | warm vs full (weighted %) | boss % | normal % | warm start |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| fp_mage | Chapter Boss | boss_damage:1.05 | 3.1 | 11.4 | 72 % | 25 / 177 | +0.36 | +0.36 | +0.00 | used |
| fp_mage | Chapter Boss | boss_damage:1.10 | 2.6 | 11.3 | 77 % | 25 / 177 | +0.36 | +0.36 | +0.00 | used |
| fp_mage | Chapter Boss | boss_damage:1.25 | 2.5 | 10.9 | 77 % | 25 / 177 | +0.36 | +0.36 | +0.00 | used |
| fp_mage | Chapter Boss | attack_speed:1.10 | 14.5 | 5.6 | - | 138 / 136 | +0.00 | +0.00 | +0.00 | fell back (timing / fit) |
| fp_mage | Chapter Boss | final_damage:1.10 | 3.1 | 16.3 | 81 % | 25 / 177 | +0.36 | +0.36 | +0.00 | used |
| fp_mage | World Boss | boss_damage:1.05 | 3.5 | 8.3 | 58 % | 25 / 180 | +0.50 | +0.50 | +0.00 | used |
| fp_mage | World Boss | boss_damage:1.10 | 2.2 | 8.5 | 74 % | 25 / 180 | +0.50 | +0.50 | +0.00 | used |
| fp_mage | World Boss | boss_damage:1.25 | 2.8 | 8.5 | 67 % | 25 / 180 | +0.50 | +0.50 | +0.00 | used |
| fp_mage | World Boss | attack_speed:1.10 | 17.3 | 9.5 | - | 187 / 185 | +0.00 | +0.00 | +0.00 | fell back (timing / fit) |
| fp_mage | World Boss | final_damage:1.10 | 3.7 | 15.6 | 76 % | 25 / 180 | +0.50 | +0.50 | +0.00 | used |
| fp_mage | Weapon Dungeon | boss_damage:1.05 | 0.3 | 0.5 | 34 % | 23 / 62 | +3.07 | +3.07 | -1.25 | used |
| fp_mage | Weapon Dungeon | boss_damage:1.10 | 0.2 | 0.5 | 66 % | 23 / 62 | +3.07 | +3.07 | -1.25 | used |
| fp_mage | Weapon Dungeon | boss_damage:1.25 | 0.2 | 0.5 | 70 % | 23 / 62 | +3.08 | +3.08 | -1.25 | used |
| fp_mage | Weapon Dungeon | attack_speed:1.10 | 1.3 | 0.5 | - | 64 / 62 | +0.00 | +0.00 | +0.00 | fell back (timing / fit) |
| fp_mage | Weapon Dungeon | final_damage:1.10 | 0.2 | 0.5 | 66 % | 23 / 62 | +3.07 | +3.07 | -1.25 | used |
| fp_mage | Breakthrough | boss_damage:1.05 | 2.3 | 12.6 | 82 % | 24 / 215 | +0.06 | +0.12 | +0.00 | used |
| fp_mage | Breakthrough | boss_damage:1.10 | 2.3 | 12.5 | 81 % | 24 / 214 | +0.06 | +0.12 | +0.00 | used |
| fp_mage | Breakthrough | boss_damage:1.25 | 2.3 | 13.3 | 83 % | 24 / 218 | -0.03 | +0.45 | -0.44 | used |
| fp_mage | Breakthrough | attack_speed:1.10 | 13.2 | 12.9 | - | 216 / 214 | +0.00 | +0.00 | +0.00 | fell back (timing / fit) |
| fp_mage | Breakthrough | final_damage:1.10 | 2.5 | 12.6 | 80 % | 25 / 211 | +1.99 | +1.65 | +2.36 | used |

| class | content | cases | warm CPU / full CPU | mean warm vs full | worst warm vs full | fell back |
|---|---|---:|---:|---:|---:|---:|
| fp_mage | Chapter Boss | 5 | 23 % | +0.28 | +0.00 | 1 |
| fp_mage | World Boss | 5 | 30 % | +0.40 | +0.00 | 1 |
| fp_mage | Weapon Dungeon | 5 | 41 % | +2.46 | +0.00 | 1 |
| fp_mage | Breakthrough | 5 | 19 % | +0.42 | -0.03 | 1 |

all 20 cases: warm CPU / full CPU = 24 % over the 16 cases the warm start took (a fallback costs the full search plus the light schedule build), mean warm vs full +0.889 %, worst -0.027 %, best +3.078 %, fell back 4

| Breakthrough change | normal weight base -> changed | normal progress % | boss progress % |
|---|---|---|---|
| fp_mage boss_damage:1.05 | 0.475 -> 0.486 | 75.7 -> 75.7 | 71.0 -> 73.1 |
| fp_mage boss_damage:1.10 | 0.475 -> 0.498 | 75.7 -> 75.7 | 71.0 -> 75.3 |
| fp_mage boss_damage:1.25 | 0.475 -> 0.536 | 75.7 -> 75.7 | 71.0 -> 81.7 |
| fp_mage attack_speed:1.10 | 0.475 -> 0.440 | 75.7 -> 82.2 | 71.0 -> 71.9 |
| fp_mage final_damage:1.10 | 0.475 -> 0.470 | 75.7 -> 80.3 | 71.0 -> 75.3 |


Other classes (cheap builds, not MP limited: Total MP 12 000), the same changes plus attack speed:

| class | content | cases | warm CPU / full CPU | mean warm vs full | worst warm vs full | fell back |
|---|---|---:|---:|---:|---:|---:|
| hero | Chapter Boss | 4 | 41 % | +0.00 | +0.00 | 1 |
| hero | World Boss | 4 | 30 % | +0.04 | +0.00 | 1 |
| hero | Weapon Dungeon | 4 | 33 % | +0.00 | +0.00 | 1 |
| bishop | Chapter Boss | 4 | 31 % | +0.00 | +0.00 | 1 |
| bishop | World Boss | 4 | 40 % | +0.18 | +0.00 | 1 |
| bishop | Weapon Dungeon | 4 | 54 % | +0.09 | +0.00 | 1 |
| bowmaster | Chapter Boss | 4 | 36 % | +0.00 | +0.00 | 1 |
| bowmaster | World Boss | 4 | 39 % | +0.00 | +0.00 | 1 |
| bowmaster | Weapon Dungeon | 4 | 46 % | +0.00 | +0.00 | 1 |

all 36 cases: warm CPU / full CPU = 36 % over the 27 cases the warm start took (a fallback costs the full search plus the light schedule build), mean warm vs full +0.035 %, worst +0.000 %, best +0.239 %, fell back 9

Findings:

* 56 cases = FP Mage 4 contents x 5 changes + Hero / Bishop / Bowmaster 3 contents x 4 changes; the warm start took 43 of them: damage-only changes (boss damage +5 / +10 / +25 %, final damage +10 %) in every case (the schedule is unchanged), costs 19 - 41 % of the full search (FP Mage; 30 - 54 % for the cheap classes) and its result is **never lower than the full search's by more than 0.03 %**; it is often higher
  (Chapter Boss +0.36 %, World Boss +0.50 %, Weapon Dungeon +3.1 %, Breakthrough final damage +2.0 %) because the full search from the plain rotation is path dependent: it ends in a different local optimum at every character, the warm start never leaves the plan the previous search had found.
* Attack speed +10 % (and anything else that moves the cast schedule) falls back to the full search (+ the light build): without the timing rule the matrix v1 (FIT rule only) took those cases too and lost up to **-1.56 %** (Breakthrough, boss -2.46 %); the fit rule alone did not notice (the plan still has a similar gain over the plain rotation).
* The "full CPU" of a fell-back row is not a clean number (the warm attempt had already run the same search and warmed the poison caches); a fallback costs the full search plus the light schedule build (milliseconds) - `-` in the CPU-saved column.  The v1 matrix (fit rule only, before the timing rule)
  gave for attack speed +10 %: Chapter Boss -0.17 %, Weapon Dungeon +2.3 %, Breakthrough -1.56 %, World Boss fell back by the fit rule.
* **Goal weights**: reusing the previous character's weights saves 0.1 - 0.3 s of 13 - 26 (<= 2 %) and they do move: Breakthrough 32-2 normal weight 0.475 -> 0.486 / 0.498 / 0.536 for boss damage +5 / +10 / +25 %, 0.440 for attack speed +10 %, 0.470 for final damage +10 % (progress of the boss goal 71 -> 73 / 75 / 82 %).  Not worth it.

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


## 7. The floor (what remains, and why)

* A compute is still ~200 full-model builds (cold) because the search is a sequence of judged candidates; per build the floor is the model's own arithmetic: the Chalice replay (Breakthrough, a third of a build), the Ignite wall DP, the poison DPs (Chapter Boss / World Boss, 44 % of a cold compute), 2 000 - 5 700 impact weights.
  The remaining exact-repeat rates are low (`rush_replay.simulate` 25 %, `wall_ticks` 29 %, companion 7 %, `Poison.factor` instants 20 % per build) and every cache is limited by the 512 MiB container (one `poison.distribution` entry is ~0.25 MB, so its LRU stays at 192).
* The repeated compute of the bit-identical build is bounded by the same builds (the damage part: the replay, the weights, the companion values): 7.6 s against 16.5 s cold in Chapter Boss, 9.4 s against 9.3 s in Breakthrough 32-2 (no stage repeats there).
* Only fewer builds change that: the warm start does it by not repeating the search (24 - 25 counted builds instead of 177 - 218).

## 8. Decisions for the owner

1. **Warm start ON or OFF?**  Recommended ON for the app's `compute` path (it is the only item that reaches the 20-30 % target for the repeated compute): 56 matrix cases (43 taken), never more than 0.03 % below the full search, mean +0.4 % above it, timing changes fall back by themselves.
   The price is in the product: a result then depends on the HISTORY of the process (the plan found for the previous, neighbouring character is the start), so the same inputs can return a slightly different - never worse than the previous - plan after a neighbour was computed than from a cold start,
   and two Cloud Run instances can differ.  Today every compute is a pure function of its inputs, and the search is already path dependent (neighbouring characters end 0.4 - 3 % apart in the matrix), but it is deterministic.  If reproducibility matters more than the 2.3 - 13x (repeated compute: Weapon Dungeon 2.3x, World Boss 3.4x, Chapter Boss 4.4x, Breakthrough 11 - 13x), leave it OFF.
   Knobs if ON: `warm.FIT` 0.97, `warm.MAX_CHANGE` 0.30, `placement.WARM_REPAIR_BUILDS` / `WARM_ANCHOR_BUILDS` 12 / 12 (Chapter Boss: the repair spends 12 + 9 of its 24 builds, the potion searches are the other half of the 56 builds of the repeated compute).
2. **Equipment compare / Artifact potentials wait for the whole Stat values part** of the character (`PricingService.rates_context`, the pool design): the first Equipment compare after a compute costs the full stat table (5.0 s CPU / 199 builds in Chapter Boss) although the answer only needs the total and the crit facts
   (`rate_by_stat` is informational).  Making the rates lazy changes no priced number but is an API / design change of the pool; not done.
3. **Stat values' heavy rows** (`engine/sensitivity.py`, another agent's file): skill-level rows with a Total MP cost ~30 builds each (3 probes x potion re-choice, plus a full `baseline_plan` search when a probe loses), Max MP % 34 + Max MP 8, Cooldown Decrease 10: together 164 of the 185 builds (90 %) and 4.97 of the 5.46 s CPU (91 %) of the Chapter Boss rows of the table.
   Proposals, none made: reuse one potion re-choice for the three level probes (the candidate rotations are the same unless the cost crosses a threshold: `signature` already tests it), and skip the `baseline_plan` search of a losing probe when the row will be floored at 0 anyway (owner rule 2026-12-23).
4. **Bigger caches are not available**: the container has 512 MiB; one poison-DP result is ~0.25 MB (192 kept today).  A compact encoding (arrays of doubles: ~7x smaller) would let a Breakthrough repeat hit (poison is ~11 % of it): a day of work for ~10 % of a repeated Breakthrough compute.
5. **Search budgets** are the only other lever and they cost accuracy: the closing stages (`_chip`, `_summon_pass`, the anchoring sweeps, the pinned sweep, the clear rule) are 52 % (124 of 238 builds in Breakthrough 32-2: `_chip` 21, `_summon_pass` 6, `_pinned` 55, `choose_clear` 42; 4.5 of 9.3 s CPU) of a Breakthrough compute's builds and each was added for a measured gain (KNOWN_GAPS "Chip search", "Pinned moves", "Anchoring sweep"; this report did not re-measure them).  Not touched.
6. Cloud Run: more vCPUs do not speed up one compute (the engine is single-threaded); only a faster CPU class would.


## 9. Verification

* Full `python3 tests/run_all.py` on the final tree (Python 3.11, PYTHONHASHSEED=0): **ALL GREEN** - golden 125 / 125 jobs, API 523 passed (14 skipped), web 1 387 vitest + tsc + `gen_xlsx_map --check` (860 s on a machine shared with other agents' runs; ~80 s when idle).
* New suites in that run: `test_strip_probe.py`, `test_motion_memo.py`, `test_search_memo.py`, `test_warm_start.py`.
* Byte equality of the whole compute JSON against the baseline tree e423be4 (`cmp` of `json.dumps(result, sort_keys=True)`): Breakthrough 32-2 (after the strip probe, after the memos), Chapter Boss (after the search memos).  The potion key / tracks / wall memo changes are covered by the Breakthrough 32-2 run.

## 10. Re-measuring

```
python3 tests/perf/profile_compute.py "Breakthrough" 32-2          # cold + repeated compute with the per-stage table (CPU seconds)
python3 tests/perf/warm_matrix.py --classes fp_mage --contents "Chapter Boss" --changes boss_damage:1.10 attack_speed:1.10
```
