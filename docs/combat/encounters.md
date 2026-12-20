# Encounter phases, stuns and KO

[content.py](../../engine/common/content.py) resolves stage indexing, defence, fight length, boss appearance, weighting and KO windows. Its phase lengths are seconds. Convert once at the boundary to the millisecond scheduler.

## Chapter Breakthrough

Explicit KillBoss finales, including 31-15 and 44-20, use Chapter Boss rules from the start. The saved selection is preserved. The calculation returns a note when this happens. The point of separation is [ModelBase](../../engine/common/model.py), before rotation planning. Workbook compatibility mode preserves the old routing. The 15 KillAllEnemies finales each spawn one tagged boss at time zero. Each creature ID matches the corresponding chapter boss, so those explicit stages also use boss rules.

The [geometry model](../../engine/common/geometry.py) separates scheduled spawn from estimated first contact. For a mapped rush, subtract half the monster size and the player's current basic attack reach from the horizontal separation at spawn. Divide a positive gap by closing speed and round to whole seconds with a minimum of one. A target already in range needs no approach. The timeline uses this phase boundary once. Individual projectile travel remains separate.

| Stage | Spawn | End before stuns | Basis |
| --- | ---: | ---: | --- |
| Chapters 1–2 | Unknown | 40 s | Fallback with a 20 s split |
| 3-2 | 19 s | 33.249 s | 9,618 mm at 675 mm/s |
| 38-2 | 19 s | 38.599 s | Map travel |
| 39-2 | 19 s | 36.5 s | Player observation retained for chapter 39 onward |

The 554 mapped assignments use each stage's own spawn and starting positions. Missing layouts use the former chapter fallback. Movement, vertical overlap and different skill ranges can shift actual first contact. The normal versus boss emphasis remains a player preference.

## Automatic estimates

- EXP Dungeon starts with 22 seconds and five four-second bonuses. A partial run can override the count.
- A blank target cap uses the peak number of normal monsters within the basic attack rectangle centered at a camp. Rushes use overlapping waves within the time to cross that rectangle, capped by the map limit. This is a maximum before kills, shared by player and companion. Each skill retains its target limit. Enter 999 to remove the map cap.
- A blank Shadow Shifter rate counts one opportunity per damaging boss action in Chapter Boss, World Boss, Enhancement and Weapon. The estimator schedules cooldowns around animation locks and includes damaging child skills with their parent. It assumes contact and does not simulate dodge, immunity or individual projectile hits. Unmapped content keeps one hit per second. A measured rate, including zero, wins.
- KO defaults remain the observed 24 s for World Boss and 21 s for Enhancement. The nominal World Boss start range is 22.3–25.2 s. Enhancement's uninterrupted chain gives 20.6–24.6 s. Enter an observed first knockdown when it differs.

To regenerate from the local exports, run `python3 data/porting/stage_geometry.py RECOVERY_ROOT` and `python3 data/porting/boss_cadence.py RECOVERY_ROOT/outputs` at the repository root. Check the stage boundary cases in `tests/golden/test_combat_audit.py` before updating snapshots.

## Diagnose a control effect

- Check the target phase at impact. A normal enemy stun before arrival gives no evidence for boss stun uptime.
- Breakthrough uses 40 resistance from skill 26, giving 53% duration reduction at zero resistance ignore. A 4.5 s stun becomes 2.115 s. This value is specific to this model and should not be generalized to all monsters.
- Chapter Boss, Weapon Dungeon, Enhancement Dungeon and World Boss suppress ordinary skill stuns. Trace content-driven knockdown separately through `ko_windows` and `down_multiplier`. A damage bonus during KO does not establish a skill-triggered stun.
- Compare individual landing times with the union of active intervals. Four successful applications can overlap and give less than four full durations.

See [stun rules](../../tests/golden/test_boss_stun_rules.py) and [companion timing](companions.md). For new observations record chapter, stage, boss arrival, first contact, control start/end and whether the boss survived to the endpoint.
