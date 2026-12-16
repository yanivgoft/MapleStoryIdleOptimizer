# Damage, defence and penetration

Start in [damage.py](../../engine/common/damage.py) for arithmetic and [hit_trace.py](../../engine/hit_trace.py) for an isolated ordinary hit. The trace accepts resolved inputs. A saved calculator profile still needs its class model to resolve equipment, buffs, target type and skill levels.

## Reproduce a discrepancy

1. Hold the class, level and target constant. Check flat attack times (1 + attack percent / 100). Compare a single skill coefficient before multiplying by hit count.
2. Read monster defence from [content.py](../../engine/common/content.py). Check which penetration the class passes for this target. With 10,000 defence and 25% penetration, effective defence is 7,500 and the surviving fraction is 5,000 / 13,500, about 37.04%.
3. Ordinary penetration clamps to 0–99.9%. The engine rounds away floating point noise before truncation and retains at least one defence on positive targets. Explicit bypass and nonpositive starting defence return a multiplier of one. Test both paths when changing this formula.
4. For expected damage, cap the minimum roll at the maximum and average the endpoints. Convert crit chance and resistance separately to tenths of a percentage point, truncate, subtract and clamp to 0–1,000. A 50% effective chance with +80% crit damage gives a 1.4× average multiplier.
5. Compare the class ledger with [event projection](../../engine/common/event_damage.py). If the per-hit value matches, compare funded casts, landed events and temporary modifiers before adjusting coefficients.

## Regression checks

Use [defence cases](../../tests/golden/test_defense.py) and [combat cases](../../tests/golden/test_combat_audit.py). Include a fractional boundary, a bypass and a boss with Defence Up. Apply that buff to monster defence before penetration. Keep normal and boss results separate until the encounter weighting step.
