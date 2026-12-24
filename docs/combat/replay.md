# Replaying an encounter

Run `.venv/bin/python -m engine.encounter_replay < recording.json` from the repository root. This local comparison uses the ordinary class model twice, first with the existing estimate and then with the supplied evidence. The web calculator exposes no new fields. Both examples are synthetic test data.

## Old Music Box

The [boss schedule](encounters.md) takes each contact that can start the box as soon as its cooldown allows. Every time is nominal: the contacts land at their average times with probability 1, with no averaging over a timing range.

| Encounter | Nominal plan | Expected buff time |
| --- | --- | --- |
| Weapon, 22 s | Take the first stun at 6.9 s, dodge the second at 15.9 s | 14.9 s, or 67.7% |
| World Boss, 75 s | Attack Down at 9.45 and 44.45 s triggers the box. Dodge local stuns | 50 s with no duration bonus, 65.35 s at +40% |
| Enhancement | No eligible state in the mapped chain | Zero |

World Boss applies the first Attack Down and Defence Up together; the cast rolls 8–10.9 s and the model takes its average, 9.45 s. Their repeat comes 35 s later. The box trigger, both Golem buff windows and the Peach dispel are all keyed to that one time, so each window is a sharp step. This keeps the World Boss defence retry assumption. The stun area uses a 2 s queue after the 9.5 s chain tick. The 15,000 mm effects are assumed to reach the player.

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

Weapon skill 9100110 requires a grounded target inside its rectangle. Its queue puts first contact at 5.4–8.4 s. Measured applications replace the automatic trigger plan. They do not replace the World Boss defence schedule or supply a damage-contact recording for Shadow Shifter. Use an explicit hit rate for the latter. A cleanse removes one random eligible debuff. The optimizer assumes the linked buff activates after 200 ms and does not simulate which debuff remains or its impact on survival.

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

## Checking companion rankings against a recorded fight

Use the same character inputs, fight length, summon time,
artifact set and attack holds for each companion in a matched comparison.
Then vary the summon time across the observed cooldown transition and
repeat with immediate skills and delayed burst. Test gear uncertainty
separately. Changing a companion can change the player rotation, so compare
total damage as well as companion damage.

In the level 122 FP Mage World Boss replay, 16 level 2 companions were
compared at 42.50, 42.64, 42.75, 42.85 and 43.01 s. The first time is the
earlier baseline. The others sample the approximate recorded interval.
The two scenarios used Old Music Box and Hexagon Necklace both at zero
or both at five stars (the potion of that replay was fixed at an 80% threshold; the app now plays the constant rule of `timeline.trigger_for`). Delayed first-cast
floors in milliseconds were:

    9000 2400, 51030 3700, 52040 2500, 54050 26500, 52030 5000
    53020 5500, 53030 7800, 54030 26500, 54040 8300, 54060 44200

Bishop ranked first in all ten delayed cases. Wind Archer trailed by
0.81–2.21% of the winning total. With immediate casts Bishop placed
second or third, 0.65–1.24% behind first. The gear and holds are hypotheses.
The clip only shows Bishop. These results measure sensitivity to rotation
and cannot establish a universal ranking or validate absolute damage.

## Player HP with Bishop support

In a World Boss recording with Bishop summoned, add a top-level field
`"player_hp_pct": [[0, 100], [42000, 72], [46200, 29], [48000, 35]]`.
This synthetic example uses battle milliseconds and the player's HP percent.
Begin at zero. Each reading holds until the next observed change. Omission
keeps the full-health assumption. Do not use the boss score bar.

806420 checks the 30% threshold every 100 ms while Heal is active. At
companion level 3 or higher, 806480 starts 100 ms after summon and uses
200 ms samples for attack speed and critical damage. The replay assumes
whole 10% HP steps. Only recipient effects change. The companion's own HP
and the player's class-specific HP passives are independent of this trace.
