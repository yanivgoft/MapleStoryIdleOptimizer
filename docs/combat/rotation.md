# Cast order, cooldowns and MP

The calculator uses [timeline.py](../../engine/common/timeline.py) for finite rotations. The browser displays the server rotation through [CastPlanner](../../web/src/components/CastPlanner.tsx). Restart the API after editing the tables because Python loads them at import.

## Follow one cast

1. In `player_actions`, check unlock, learned level, cooldown reduction and cost. A fixed skill pays its listed MP. Other skills pay floor(base MP × factor / 1,000), indexing [mpFactors.json](../../web/src/lib/mpFactors.json) by learned level minus one, clamped to 0–999. Element Amplification applies after base cost scaling. The client multiplies by 1,100 and truncates after dividing by 1,000. At 65 MP the cost is 71. Test both 70 and 71 available MP. Animation and release rounding remain separate.
2. In `rotate`, compare the cooldown group's ready time with the current clock. With a positive MP capacity a skill must be affordable. Zero capacity disables this budget check. Check initial MP, recovery interval and the optional potion rule (`potion_threshold` in timeline.py) when a cast disappears.
3. Record start, animation release and each event in milliseconds. The group becomes ready at start plus adjusted cooldown. A cast starting at 2,000 with a 600 ms animation and 3,000 ms cooldown is ready at 5,000. Another animation or low MP can delay actual use.
4. Check [impact timing](effects.md) before counting damage. The final cast may start in time while its last event misses the fight.

## Compare browser and server

Use identical skill order, speed windows and MP. Find the first differing cast, then compare its previous release, group readiness and balance. Test exactly enough MP and one MP short. Run the [MP model tests](../../tests/golden/test_mp_model.py) and the [API timeline cases](../../api/tests/test_timeline.py).
