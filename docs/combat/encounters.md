# Encounter phases, stuns and KO

[content.py](../../engine/common/content.py) resolves stage indexing, defence, fight length, boss appearance, weighting and KO windows. Its phase lengths are seconds. Convert once at the boundary to the millisecond scheduler.

## Chapter Breakthrough

Explicit KillBoss finales, including 31-15 and 44-20, use Chapter Boss rules from the start. The saved selection is preserved. The calculation returns a note when this happens. The point of separation is [ModelBase](../../engine/common/model.py), before rotation planning. Workbook compatibility mode preserves the old routing. KillAllEnemies finales still need a separate wave model.

| Moving stages | Scheduled spawn | Estimated in reach | Scored boss time | End |
| --- | ---: | ---: | ---: | ---: |
| 1–2 fallback | Unknown | 20 s | 20 s | 40 s |
| 3–38 | 19 s | 20 s | 19 s | 39 s |
| 39 onward | 19 s | 20 s | 16.5 s | 36.5 s |

The extra second is an estimate. The late endpoint is player-reported. Compare actual positions with [encounter replay](replay.md) before revising defaults.

## Diagnose a control effect

- Check the target phase at impact. A normal enemy stun before arrival gives no evidence for boss stun uptime.
- Breakthrough uses 40 resistance from skill 26, giving 53% duration reduction at zero resistance ignore. A 4.5 s stun becomes 2.115 s. This value is specific to this model and should not be generalized to all monsters.
- Chapter Boss, Weapon Dungeon, Enhancement Dungeon and World Boss suppress ordinary skill stuns. Trace content-driven knockdown separately through `ko_windows` and `down_multiplier`. A damage bonus during KO does not establish a skill-triggered stun.
- Compare individual landing times with the union of active intervals. Four successful applications can overlap and give less than four full durations.

See [stun rules](../../tests/golden/test_boss_stun_rules.py) and [companion timing](companions.md). For new observations record chapter, stage, boss arrival, first contact, control start/end and whether the boss survived to the endpoint.
