# Companion summons and stun timing

Start with [kits](../../src/companion_kits.py) and the [companion model](../../src/companion_python_model.py). The [engine adapter](../../engine/common/companion.py) normalizes the selection, supplies host stats and probes stun windows. The neutral probe helps identify control timing. Use the actual host when checking damage.

## FP Mage with Blaze Wizard

Use 57.3% attack speed, +40% summon duration, earliest summon and opening Nimble Feet as a reproducible scenario. Record the companion level, chapter and unlocked skills along with those settings.

1. The earliest summon is at 6 s. The base duration is 30 s, so +40% extends the summon to 42 s.
2. The companion snapshots the player’s stats at summon. Include active Nimble Feet and Old Music Box bonuses. Later player buff changes do not update an existing snapshot. Compare summons before and after expiry in [blaze_timing.py](../../engine/common/blaze_timing.py).
3. Follow `ally_rotation` in [timeline.py](../../engine/common/timeline.py). The average bridge selects the first event of each Maelstrom cast (815430) and converts milliseconds to seconds. Add the summon offset once when comparing with battle time.
4. List Poison Breath and Maelstrom contacts separately. Check each against [boss arrival and immunity](encounters.md), summon expiry and fight end. Compare two player and two companion applications with the observed run. Report overlap separately from application count.

For World Boss use the actual manual summon time. A delayed summon can sample a different speed window. Compare [timeline tests](../../tests/golden/test_timeline.py) with the [API tests](../../api/tests/test_timeline.py) when changing duration or shared artifact windows.
