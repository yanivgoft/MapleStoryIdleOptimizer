# Field movement and projectile contacts

The horizontal field model supplies estimated contact times to Timeline.
All positions are millimetres relative to the player start. Times are
battle milliseconds. Changing an arrival does not refund MP, restart a
cooldown or move the original animation event.

## Rebuilding the map data

From the repository root run both generators with the same recovery root.

    .venv/bin/python data/porting/movement.py <recovery-root>
    .venv/bin/python data/porting/lanes.py <recovery-root>

The second generator reads Dungeon, map definitions and monster-content.csv.
It stores 2,094 stage assignments in 208 layouts. 1,897 assignments have
a flat starting floor in the data. The key is chapter, stage and trial flag.
Chapter bosses use stage zero. The camp records contain first spawn time,
signed x, spawn count and cooldown. The original speed table covers every
normal spawn in all 562 recovered trial schedules.

## Player movement

DashFromMyself.OnBegin (0xb342640) uses position and direction.
CheckLinearCollisionAndAdjust (0xb343908) queries the top-view blocker,
checks DungeonFlag 512 and uses a platform or ceiling collision test.
The parabolic path (0xb343b20) has its own collision queries. TopViewMode
and CannotDashToSamePlatform occur together in all 160 Equipment Dungeon
assignments. The side-view model skips them.

The approximation takes the highest horizontal floor at or below the first
player start. Intersecting vertical walls further restrict that interval.
The player faces the nearest live horizontal center, moves linearly and
stays on that interval. The next movement starts at the interpolated player
position. Basic range still caps generic reservation distance.

| Operation | Displacement | Duration |
|---|---:|---:|
| Warrior Rush | 3600 | 300 |
| Covering Fire | −1000 | 500 |
| Phase Dash and Corkscrew Blow | 2500 | 200 |
| Corsair 122040 when cast | −1400 | 400 |
| Both Sol Rush variants | 2900 | 300 |
| Equinox Slash | 1500 | 300 |

Covering Fire begins movement at its speed-scaled 100 ms event. Damage
uses 600, 700 and 800 ms. Rotation eligibility remains separate from
displacement. ManualDirection, conditional DashToTarget, vertical motion,
platform changes, jumps, auto-walking between casts and collision-induced
duration changes are unresolved. A missing floor suppresses displacement.

## Selection and replacement

Each scheduled monster has an individual slot. Identical trajectories
share a geometry check until lifetimes differ. A nearest-target tie uses
stable slot order. Breakthrough uses spawn time, speed and the expected
pause from overlapping stuns. Reaching the estimated left wall removes
a moving normal. The existing boss split ends remaining pack lifetimes.

CampInfo.UpdateCampExpired (0xaff0068) checks alive count and an optional
family threshold. ForceExpire writes elimination time at 0xaff0528.
TryGetNextRelativeSpawnableTimeMs (0xafeda28) adds cooldown to elimination
time or the configured threshold time. The recovered families in scope
have no positive remaining-count threshold or maximum-respawn override.
For ordinary relative cooldowns the last death starts a whole-camp timer.

For an internal replay, apply observations in chronological order before
calling with_casts. For example, given a Motion named field, use
`field = field.remove(slot=0, at=1250)`. The replacement reuses the slot
with a new birth time. A reserved hit keeps the old lifetime. No replay
inputs are exposed through the API. Without observed deaths the preset
cannot determine kill times. Production uses scheduled spawns and exits,
with no invented kills. Chapter Hunt still uses the steady-state model.
The existing maximum-target estimate still prices aggregate damage.

## Projectiles and attack areas

* Reserved attacks check the original spawn at impact. A replacement cannot
  receive an old reservation. Arrow Platter stays at its placement point
  with a 7000 mm horizontal limit and 100 ms per metre reservation, even
  without a dash. See projectile 73040 and damage operation 73041.
  Divine Judgment 24071 reserves one enemy for 200 ms. Its damage can
  fail if the target dies, while the earlier grant still applies.
* Cosmic Matter and Shadow Bat have SkillTarget and RetargetOnDead.
  The client checks death at 0xba9f49c and queries closest targets at
  0xba9f4d0 and 0xba9f520. The model keeps the launch origin independent of
  later player movement, advances 12 mm/ms and can reverse on loss. No
  available replacement ends the modeled flight. Only first bat contact
  is timed. Further bounces remain aggregated. On maps without slot data,
  a phase change can still force a turn. Travel uses the projectile's
  position at handoff. Contact exactly at expiry is excluded.
* In Breakthrough, Flame Haze checks travel every 100 ms. The stationary
  burst checks a separate rectangle. Mist and Ignite check each tick for
  any live center, allowing another enemy to enter. Ignite uses the selected
  center as the estimated operation center. Raging Serpent Assault, Lion
  and Fox, both Dark Flares, Phoenix and Bahamut also use projected bounds.
  Lion travels at 1200 mm/s. Phoenix and Bahamut follow the player.
* These checks estimate whether any enemy is in range. They do not resolve
  per-line HP, full hitboxes, vertical overlap, random spawn spread or
  exact victim counts. Other skills retain their existing damage and
  travel rules. Use gameplay captures to verify ambiguous contact edges.

Run tests/golden/test_field.py and tests/golden/test_travel.py first.
Then check test_convergence.py and the full tests/run_all.py --build suite.
