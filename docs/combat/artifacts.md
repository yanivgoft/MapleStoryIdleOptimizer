# Artifact scoring and conditional damage

Start in [artifacts.py](../../engine/artifacts.py) for equipment and average effects. Then inspect [timed_artifacts.py](../../engine/common/timed_artifacts.py) for player hits with timestamps. A timed replacement must remove the averaged contribution before applying the current value. Keep rows without a known impact on their documented baseline.

## Review one artifact at a time

| Effect | What to inspect | Useful comparison |
| --- | --- | --- |
| Candle | Separate Final Damage and additive boss damage. Preserve mastery in the boss bucket. | Same boss hit before and after expiry |
| Hexagon | Match its ramp to actual hit times. | Early and late Peach windows with identical casts |
| Silver Pendant | Follow expected stack counts through `silver_stacks` and `equipped_silver` in [peach.py](../../engine/common/peach.py). | Sparse attacks versus a burst followed by inactivity |
| Flaming Lava | [lava.py](../../engine/common/lava.py) multiplies distinct Final Damage conditions. A boss can recast a removed state. | Buff present, dispelled and restored |
| Peach | Separate repeated expected rolls from the once-per-wave removal. | [World Boss scenarios](bosses.md) |

## Avoid double counting

Hold the rotation fixed and compare one eligible hit, one ineligible hit and the total. Where two effects depend on the same boss cast, evaluate them on the same possible schedule before averaging. Multiplying independent average uptimes loses that dependency. Check the companion separately before applying a player-only correction.

See [timed artifact tests](../../tests/golden/test_timed_artifacts.py), [Lava tests](../../tests/golden/test_lava.py) and the [evidence notes](../../engine/COMBAT_EVIDENCE.md). For a rank change compare [rank data](../../data/artifact-ranks.csv) with the equipped star value and the browser display.
