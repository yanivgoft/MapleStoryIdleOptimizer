# Boss buffs and Peach

Use [the full evidence record](../../engine/PEACH.md) for encounter coverage and limitations. Start with [boss-buffs.csv](../../data/boss-buffs.csv) when a specific boss looks wrong. Match content, chapter, dungeon, trial and creature. Follow the source and skill path to the target, Buff flag, duration and cooldown. A blank state means the traversal recovered no explicit state on that path. It cannot rule out every boss effect.

## Rebuild and inspect the mapping

[map_boss_buffs.py](../../data/porting/map_boss_buffs.py) needs the decoded row directory and encounter join. With both inputs available, run from the root:

```sh
.venv/bin/python data/porting/map_boss_buffs.py "$DECODED_ROWS" "$BOSS_CONTENT_CSV"
git diff --stat -- data/boss-buffs.csv web/src/lib/bossBuffs.json
```

Review both the ledger and [browser profiles](../../web/src/lib/bossBuffs.json). Check a repeated creature with different skill sets and a stage with no removable buff. Verify [encounter selection](../../engine/common/peach.py) before changing scoring. A listed possible skill may never complete during a short fight.

## World Boss worked example

[King Castle Golem](../../engine/common/world_boss.py) can apply +15% Defence Up and Attack Up for 15 seconds. The first application rolls 8–10.9 s; the model takes its average, 9.45 s, and repeats at 35 s intervals. Suppose buffs start at 9 s and the first eligible player attempt is at 11 s.

- Without removal, Defence Up lasts to 24 s. Calculate penetration against boosted defence.
- Removing Attack Up grants linked Weakness from 11 to 16 s while defence remains boosted.
- Removing Defence Up grants the same Weakness and restores baseline defence from 11 to 24 s. The optimizer scores this retry outcome. Random selection gives equal odds only when these two buffs alone qualify.
- A repeat at 44 s can restore defence. The successful dispel has already consumed Peach for this wave. If the first interval had no eligible attempt, Peach would still be available.

The ordinary 20% attack proc has a separate refreshing five-second state. Keep its expected contribution even when the dispel fails to find a buff. Compare damage within each window with Hexagon equipped. Moving the window can change the attacks it covers. Check [boss buff tests](../../tests/golden/test_boss_buffs.py) and [World Peach UI tests](../../web/src/components/WorldPeachPanel.test.tsx).
