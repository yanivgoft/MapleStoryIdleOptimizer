# Replaying an encounter

Run `.venv/bin/python -m engine.encounter_replay < recording.json` from the repository root. This local comparison uses the ordinary class model twice, first with the existing estimate and then with the supplied evidence. The web calculator exposes no new fields. Both examples are synthetic test data.

## Old Music Box

Without a replay, Weapon uses first contact at 6.9 s and World Boss uses a 7.45 s first cast. Mapped Chapter Boss stages use the midpoint of initial cooldown ranges, queue offsets and leaf ticks from the candidate index. Simultaneous contacts count once. A chapter with no eligible candidates scores zero. These estimates assume grounded contact and uninterrupted casts. A linked skill can add delays that the nominal schedule misses.

```json
{
  "job": "fp_mage",
  "inputs": {
    "content_type": "Weapon Dungeon", "level": 200, "timeline_mode": "Timeline",
    "artifacts": [{"key": "old_music_box", "star": 0}]
  },
  "applications": [[6000, 1], [15000, 1]]
}
```

Each pair is battle milliseconds and the independent probability that an eligible player debuff applies. Use 1 for an observed application. An empty list means no successful applications. Omitting the list retains the default. Strip duplicate events and resolve targeting, immunity and shared outcomes first. The [candidate index](../../data/boss-candidates.csv) includes potential operations, including direct Stun. It cannot establish that a cast occurred. The chapter and trial rows overlap on KillBoss maps, which are listed under Chapter.

The [clock](../../engine/common/music_box.py) branches on failed and successful rolls. It models a 20 s cooldown from the trigger, a 200 ms queue and a refreshing Attack% effect lasting 25 s × (1 + Buff Duration Increase / 100). The recovered state `Artifact_5_2` is a positive, single-stack override buff. `CalcDurationWithStat` (0xb6ea1dc) reads the recipient’s BuffDurationRatio. At +40% the buff lasts 35 s. Neither the cooldown nor the queue scales with that stat. In this 22 s example the second contact is inside cooldown. The first grants 25 points from 6.2 s to the end, averaging 17.95 points. Confirm the queue propagation and refresh behavior in recordings. The calculator replaces the mean in the additive Attack bucket at timed hits and summon snapshots. Damage without timestamps retains the mean.

For Weapon stage 1–160, 9100110 requires a grounded target inside its rectangle. Its queue puts nominal first contact at 5.4–8.4 s. For World Boss, use the actual 9100840 start where available. Its self-centered AttackDown area occurs two seconds later. The linked Weakness and stuns need separate eligibility checks. The nominal helpers return opportunities only. A replay fixes the supplied debuff times while the World Boss defense model still averages its possible start times. Do not interpret this as a joint simulation of a measured defense roll.

## Chapter shields

```json
{
  "job": "fp_mage",
  "inputs": {
    "content_type": "Breakthrough", "chapter_stage": "31-15", "level": 200,
    "timeline_mode": "Timeline", "artifacts": [{"key": "flaming_lava", "star": 0}]
  },
  "shield": {"maximum_hp": 1000, "lines": [[26000, 60], [26200, 70], [51999, 100]]}
}
```

Use maximum boss HP and chronological pairs of battle milliseconds and final incoming damage before absorption. Include all eligible sources. Supply a complete trace for the same build, without early dispels. A missing line can extend the lifetime. The [pool](../../engine/common/shields.py) subtracts the smaller of damage and remaining shield. The second line above absorbs 40 and spills 30 into health. The breaking millisecond is included, so the two observed natural durations are 201 and 1,000 ms. The current planner cannot distinguish multiple lines in the same millisecond. Recasts assume replacement. The trace is fixed during optimization, so repeat with a new trace for a different build. Reported DPS remains gross damage, not a prediction of the game's score for absorbed hits.

Chapter 31 has a 10% dispellable pool at 26 s then every 25 s. Chapter 44 has a 25% undispellable pool at 29.3 s then every 24 s. Peach and Flaming Lava consume the same natural durations. A successful Peach dispel shortens the removable pool only. Maximum HP estimates from the recovered tier table are provisional. For timed builds with Peach or Flaming Lava, the calculator estimates depletion using a dry rotation with the same potion and hold choices. Timestamped rows distribute their damage across weighted impacts. Remaining damage is spread over 100 ms intervals. Flaming Lava accelerates depletion. Provisional HP is approximately 2.7031 × 10¹⁶ for chapter 31 and 2.3804 × 10²¹ for chapter 44. A supplied replay takes precedence. The estimate can be inaccurate near a burst or dispel boundary.

## Reach and validation

An optional `"range": {"separation_mm": 2000, "reach_mm": 1000, "closing_mm_s": 675}` reports a 1,482 ms horizontal estimate. It does not change DPS. Check facing, vertical overlap, platform and travel time independently. A nonclosing target outside reach returns null.

Use `tests/golden/test_encounter_replay.py`, `test_music_box.py`, `test_lava.py` and `test_encounter_clocks.py` under the same directory. Regenerate the candidate CSV with `python3 data/porting/encounter_candidates.py PATH_TO_MISSING_DATA` using the recovery exports. Preserve the distinction between an explicit zero and an unknown measurement.
