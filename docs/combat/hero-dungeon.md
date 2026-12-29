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
