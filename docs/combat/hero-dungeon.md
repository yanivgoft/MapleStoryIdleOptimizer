# Hero Dungeon route audit

All 160 decoded GuardianTower stages use player passive 23. The first
30 seconds are for farming. Skill 20 clears the other monsters at boss
spawn. The boss must die before 50 seconds. Do not count removals as kills.

## Kill bonuses

Ordinary 100010, 100040 and 100080 have no family death skill. Passive 23
is a guaranteed OnKill self trigger. Its 60 second ModStatR values are
20 per thousand Attack and 10 per thousand RunSpeedMms. Neither modifies
attack speed. GuardianTowerAttack and GuardianTowerSpeed cap at 100.
The latter omits AddStateCount. OperationInfo.Init defaults it to one
(0xb228a40–a54, 0xb228aac, 0xb228ad8–ae4). Override carries prior stacks
up to the cap (StateModifierContainer.Add 0xb6ef764–848). ModStatBase
requests the stack-aware value at 0xb34f4c8–4d0. OperationInfo multiplies
by count at 0xb230b14 and 0xb230c60. Credit only kills owned by the player
until attribution for allies is established.

Side Lioner 100060 additionally triggers 21 on death. Five AttackUp and
five AttackSpeedUp give 35% each from StateAction. Center Cellion 100050
triggers 22 for AttackUp and MoveSpeedUp instead. These are separate
from the ordinary stacks. A credited side kill therefore adds 37 Attack
points, 35 attack speed points and one movement point below cap if the
player receives skill 21. The death effect selects one enemy. Verify
recipient when companions are present.

## One-side decision

Run `python data/porting/hero_routes.py /path/to/rows 80` for estimated
HP, defense and per-target DPS over the entire available window.
Groups of five, two and one ordinary monsters have different HP. The
stage 80 side needs about 3.05T focused DPS for 30 seconds or 4.58T for
20 seconds of contact. These are post-defense values and exclude movement,
overkill and interruption. HP uses CreatureStat times MonsterTier / 1000.
Live overrides remain unverified.

Compare ordinary farming to one side plus incidental kills. With N fewer
credited kills on the side route, its additional Attack is 35 minus 2N
points before caps. Count the side kill in credited totals. At 17 fewer
kills the route is still one point ahead. At 18 it is one point behind.
Use capped counts. The helper break_even estimates the allowed baseline
boss damage sacrifice given a measured rotation gain and a common additive
Attack pool. Do not substitute 35% for the rotation gain. Final selection
requires actual boss damage from seconds 30–50, preserving cooldowns,
summon snapshot and speed cap. No automatic route selection is live.

## Route comparison at 121

Run `python data/porting/hero_map.py ROWS ALLMAPS 121` against the decoded
tables and map archive. All 160 stages share camp assignments by creature
and group size. Coordinates below are millimetres from the map origin.

* Farm near the middle. At spawn two medium pack centers (four monsters)
  fall inside Poison Breath's 3300 mm square. Near the boss spawn there
  are five packs. The smallest monsters are flyers in groups of five,
  two camps per side, with a 10000 mm sight box and 5000 ms camp cooldown.
  That cooldown does not guarantee another wave on a fixed schedule.
* A 100 mm platform scan with a 200 mm edge margin finds ten medium
  camp centers in the square at both (-7200,-8300) and (3800,-8300).
  Both positions lie inside the nominal sight boxes of two small camps.
  Try the inner end of the raised platform on either side of the boss.
  Camp centers are opportunities, not guaranteed contacts. Flying camps
  have 3500 mm horizontal spread. Poison Breath has a base six-target cap.
* For a Lioner attempt, travel straight outward and attack from the
  inner end of its platform before returning. The right platform has
  five medium pack centers in the same square at its inner edge versus
  four on the left. At the Lioner itself the counts are two versus zero.
  The small camp center is about 1.25 m away on the right and 1.67 m on
  the left. Both sides have the same rewards and HP. Horizontal round trip
  from start via Lioner to boss differs by just 18 mm. Jump timing, actual
  monster positions, target selection and kills are not simulated here.

Stage 121 requires about 101.93 AA/s of actual focused damage to kill
one Lioner in 20 seconds, leaving 10 seconds for travel and setup.
If farming yields 40 credited kills and the side yields 20 ordinary
kills plus the Lioner, the latter has three fewer Attack points. For a
farm Attack multiplier of 2.00, the side needs over 200/197 - 1 = 1.52%
additional boss damage from speed and timing at equal build cost. Include
any lost boss stats in the comparison. Compare actual 30–50 second damage,
not the number of attack speed points.
