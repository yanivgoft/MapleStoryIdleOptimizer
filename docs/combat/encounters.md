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

The 554 mapped assignments use each stage's own spawn and starting positions. Missing layouts use the former chapter fallback. Movement, vertical overlap and different skill ranges can shift actual first contact. The normal versus boss weights of a Breakthrough are derived from the goal progress of the character's baseline (`engine/common/goals.py`); Hero Dungeon's emphasis remains a player preference.

## Automatic estimates

- EXP Dungeon starts with 22 seconds and five four-second bonuses. A partial run can override the count.
- A blank target cap uses the peak number of normal monsters within the basic attack rectangle centered at a camp. Rushes use overlapping waves within the time to cross that rectangle, capped by the map limit. This is a maximum before kills, shared by player and companion. Each skill retains its target limit. Enter 999 to remove the map cap.
- A blank Shadow Shifter rate uses landed damaging contacts from the [boss schedule](../../engine/common/boss_schedule.py). Separate damaging ticks can count separately. Simultaneous damage lines from the same skill count once. A state without damage can activate Music Box without funding Shadow Shifter. Unmapped content keeps one hit per second. A measured rate, including zero, wins.
- KO defaults remain the observed 24 s for World Boss and 21 s for Enhancement. The nominal World Boss start range is 22.3–25.2 s. Enhancement's uninterrupted chain gives 20.6–24.6 s. Enter an observed first knockdown when it differs.

To regenerate from the local exports, run `python3 data/porting/stage_geometry.py RECOVERY_ROOT` and `python3 data/porting/boss_cadence.py RECOVERY_ROOT/outputs` at the repository root. Check the stage boundary cases in `tests/golden/test_combat_audit.py` before updating snapshots.

## Boss attacks and deliberate contacts

Open **Calculator → Scored rotation → Boss attacks** in a timed boss fight. The schedule covers 50 Chapter Boss encounters plus Weapon, Enhancement and World Boss. Mapped single-boss finales use the same chapter rules. Moving rush and ordinary monster packs have no inferred boss debuff schedule.

The generator reads the active and basic skill roster, follows chained skills and projectile children, and accounts for operation-specific tick selectors and queue offsets. A linked state inherits its parent hit’s timing and shape. The debuff candidate list is filtered against the state table. Neither shield qualifies. Rebuild with both the recovery exports and the sibling `work/rows` directory available.

The scheduler reserves the major Weapon, World, Enhancement and shield casts. Other skills use cooldown readiness, with active skills before basic attacks. Full chain durations block new actions. Use the first possible projectile contact when travel depends on the target. Overlapping areas of one skill at one instant share one contact. These are scheduling assumptions. The separate observed knockdown inputs still set the player's damage windows.

| Plan | Interpretation |
| --- | --- |
| Expected | Direct hits and large fields without a modeled escape route land automatically. |
| Dodge | Treat local areas, ground checks, directed projectiles and warnings as avoidable. Movement costs no attack time. |
| Take hit | Accept a dodgeable debuff that starts Music Box as soon as its cooldown allows. |

Music Box triggers are greedy (owner, 2026-12-22): the first contact that can start it, then the first contact at or after the previous trigger plus the 20 s cooldown, whether it is voluntary or not. A voluntary hit is never skipped to start the box, so no search compares skipping a trigger. Contacts happen at their nominal times with probability 1. Where a boss start is uncertain (the World Boss first cast, 8–10.9 s), its average time is used for everything keyed to it. Simultaneous contacts use the mandatory one. Mandatory contacts and explicit replay traces are unchanged. The greedy triggers give the same mean uptime as the best possible schedule in every mapped encounter and buff duration measured (583 cases), with more triggers in some chapters. The model does not include survival, the damage lost to an uncleansed stun, or deliberate hits purely to trigger Shadow Shifter. See [Music Box replay](replay.md) for measured applications.

## Diagnose a control effect

- Check the target phase at impact. A normal enemy stun before arrival gives no evidence for boss stun uptime.
- Breakthrough uses 40 resistance from skill 26, giving 53% duration reduction at zero resistance ignore. A 4.5 s stun becomes 2.115 s. This value is specific to this model and should not be generalized to all monsters.
- Chapter Boss, Weapon Dungeon, Enhancement Dungeon and World Boss suppress ordinary skill stuns. Trace content-driven knockdown separately through `ko_windows` and `down_multiplier`. A damage bonus during KO does not establish a skill-triggered stun.
- Compare individual landing times with the union of active intervals. Four successful applications can overlap and give less than four full durations.

See [stun rules](../../tests/golden/test_boss_stun_rules.py) and [companion timing](companions.md). For new observations record chapter, stage, boss arrival, first contact, control start/end and whether the boss survived to the endpoint.

See [Field movement and projectile contacts](field.md) for map bounds, dashes, target loss and camp replacement.
