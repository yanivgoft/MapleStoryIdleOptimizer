# Clock sensitivity at fight cutoff

Level 150, 57.3% attack speed, default builds, no holds. These comparisons
measure model sensitivity, not error against gameplay. Run
`tests/audit_clock_deltas.py --impact` and `--rows` with the project Python.
All calculations are offline.

## Surplus starts and activations

Remove the last surplus cast (or clear its events when starts match) from
the clock with the surplus, preserving the existing action schedule and MP
history. Rebuild scoring and effects. Isolated % measures that clock's DPS
lost without replacement attacks. Whole rotation % compares tick to continuous
and repeats for multiple differences in one rotation. Do not sum these rows.

| Content | Class | Skill ID | Extra | Clock | Isolated % | Whole rotation % |
|---|---|---|---|---|---:|---:|
| World Boss | fp_mage | 52030 | events-only | continuous | 0.997625 | -1.630864 |
| World Boss | ice_lightning_mage | 44040 | casts-only | tick | 0.0 | -0.50103 |
| World Boss | paladin | 22020 | events-only | continuous | 0.4992 | -0.619549 |
| World Boss | marksman | 84030 | both | continuous | 0.0 | 1.154498 |
| World Boss | night_lord | 94020 | both | continuous | 0.0 | -0.073256 |
| World Boss | wind_archer | 144030 | both | continuous | 0.0 | -0.829274 |
| Enhancement Dungeon | blaze_wizard | 153030 | casts-only | continuous | 0.0 | -0.255588 |
| Enhancement Dungeon | blaze_wizard | 154075 | both | continuous | 0.0 | -0.255588 |
| Enhancement Dungeon | buccaneer | -3.4681 | SERPENT_ASSAULT=-4.0056 | HOOK_BOMBER=-1.8553 | SEA_SERPENT_BURST=1.3909 |
| Enhancement Dungeon | corsair | 123020 | casts-only | continuous | 0.0 | 1.13068 |
| Enhancement Dungeon | shadower | 103030 | casts-only | continuous | 0.0 | -1.997115 |
| Breakthrough | marksman | 83020 | casts-only | continuous | 0.0 | -2.18492 |
| Breakthrough | buccaneer | -5.3591 | SERPENT_ASSAULT=-6.1117 | HOOK_BOMBER=-1.6578 | SEA_SERPENT_BURST=1.5144 |
| Equipment Dungeon | marksman | 84020 | casts-only | tick | 0.0 | -0.989116 |
| Equipment Dungeon | marksman | 84030 | both | continuous | 0.0 | -0.989116 |
| Equipment Dungeon | wind_archer | 144030 | both | continuous | 0.0 | -2.625608 |

## Why Buccaneer is sensitive

Equipment Dungeon has equal Nautilus Strike cast and event counts.
Skill 114030 queues damage for 2000 ms. The last event at 37665 ms hits
at 39665 ms. The tick event at 38300 ms hits at 40200 ms with first-tick
credit, missing the cutoff. This explains 6.18 percentage points.

In Enhancement Dungeon the second Rage hits at 14726 ms before mode expiry
at 15241 ms on continuous. On ticks it hits at 15300 ms, exactly at expiry.
Passive 114090 checks AssaultMode on attack by 114080. Giving the target
its creation-tick update advances Rage by 100 ms without moving player
casts. This affects associated marks too. The solo camp replay assumes hero first. World Boss retains enemy first.

| Content | Enemy first vs continuous (total %, Raging Serpent pp) | Hero first vs continuous (total %, Raging Serpent pp) |
|---|---|---|
| World Boss | (-3.0524, -1.5896) | (-0.7331, 0.3676) |
| Enhancement Dungeon | (-9.7207, -5.2121) | (-3.4681, 0.3646) |
| Breakthrough | (-10.3928, -3.4877) | (-5.3591, 0.8557) |
| Equipment Dungeon | (-16.2033, -4.7131) | (-11.8752, -0.7698) |

## All 64 rotations

Largest three contributions by magnitude in percentage points of continuous
DPS. All source changes, including companions, reconcile to the total before
rounding. A source includes changes in timing, damage and hit count.

| Content | Class | Tick delta % | First | Second | Third |
|---|---|---:|---|---|---|
| World Boss | fp_mage | -1.6309 | POISON_BREATH=-0.9872 | BASIC_ATTACK=-0.5505 | MIST_ERUPTION=0.1525 |
| World Boss | hero | -2.1566 | RAGING_BLOW=-1.0381 | MAGIC_CRASH=-0.9927 | FLASH_SLASH=-0.0754 |
| World Boss | ice_lightning_mage | -0.501 | CHAIN_LIGHTNING=-0.6034 | BLIZZARD_FINAL_ATTACK=0.1425 | FROZEN_ORB=-0.0821 |
| World Boss | blaze_wizard | -2.0998 | TOWERING_INFERNO_FOX=-1.1147 | FINAL_ORBITAL_FLAME=-0.7868 | BLAZING_EXTINCTION_FOX=-0.3015 |
| World Boss | paladin | -0.6195 | CLOSE_COMBAT=-0.4992 | BLAST=-0.4622 | NOBLE_DEMAND=0.3133 |
| World Boss | bowmaster | -0.7533 | ARROW_STREAM=-0.3622 | FLASH_MIRAGE=-0.3151 | HURRICANE=-0.0356 |
| World Boss | bishop | -2.3322 | BIG_BANG=-2.4167 | ANGEL_RAY=0.1734 | TRIUMPH_FEATHER=-0.1498 |
| World Boss | dark_knight | 0.9822 | REVENGE_OF_THE_EVIL_EYE=1.7417 | MAGIC_CRASH=-0.6130 | DARK_IMPALE=-0.1524 |
| World Boss | marksman | 1.1545 | COVERING_FIRE=0.7635 | EMPOWERED_PIERCING_ARROW=0.5099 | BOLT_SURPLUS=-0.1189 |
| World Boss | buccaneer | -3.0524 | RAGING_SERPENT_ASSAULT=-1.5896 | HOOK_BOMBER=-0.9215 | SERPENT_ASSAULT=-0.6264 |
| World Boss | corsair | -1.5763 | BROADSIDE_SUSTAINED=-0.9818 | EIGHT_LEGS_EASTON=-0.8485 | RAPID_FIRE=0.2774 |
| World Boss | night_lord | -0.0733 | SHOWDOWN=-0.3164 | QUAD_STAR=0.2224 | MARK_OF_ASSASSIN=0.0527 |
| World Boss | shadower | -1.3008 | ASSASSINATE=-1.1774 | PHASE_DASH=-0.1871 | CRUEL_STAB=0.1009 |
| World Boss | dawn_warrior | -0.2132 | CELESTIAL_VISION=-0.4072 | EQUINOX_SLASH=0.1146 | COSMIC_MATTER_BLAST=0.0503 |
| World Boss | night_walker | -0.1847 | QUINTUPLE_STAR=-0.2027 | SHADOW_DOUBLE=0.1119 | SHADOW_BAT=-0.0673 |
| World Boss | wind_archer | -0.8293 | FAIRY_SPIRAL=-0.8190 | SPIRALING_VORTEX=-0.2009 | STORM_BRINGER=0.1026 |
| Enhancement Dungeon | fp_mage | -1.8868 | BASIC_ATTACK=-1.4238 | ELEMENTAL_DRAIN=-0.1494 | METEOR_SHOWER_BURST=-0.1367 |
| Enhancement Dungeon | hero | -2.1707 | RAGING_BLOW=-2.1707 | BEAM_BLADE=0.0000 | ENHANCED_RAGING_BLOW=0.0000 |
| Enhancement Dungeon | ice_lightning_mage | 1.2782 | ELQUINES=1.5116 | CHAIN_LIGHTNING=-0.3737 | BLIZZARD_FINAL_ATTACK=0.1014 |
| Enhancement Dungeon | blaze_wizard | -0.2556 | FINAL_ORBITAL_FLAME=-0.1597 | ORBITAL_EXPLOSION=-0.0959 | BLAZING_EXTINCTION_FOX=0.0000 |
| Enhancement Dungeon | paladin | -1.5798 | BLAST=-1.3557 | DIVINE_JUDGMENT=-0.2241 | CLOSE_COMBAT=0.0000 |
| Enhancement Dungeon | bowmaster | -1.4495 | ARROW_STREAM=-1.2024 | ARROW_PLATTER=-0.1394 | FLASH_MIRAGE=-0.0696 |
| Enhancement Dungeon | bishop | -2.0548 | BIG_BANG=-2.0235 | TRIUMPH_FEATHER=-0.1169 | ANGEL_RAY=0.0461 |
| Enhancement Dungeon | dark_knight | -1.7919 | DARK_IMPALE=-1.7919 | EVIL_EYE_OF_DOMINANT=0.0000 | EVIL_EYE_SHOCK=0.0000 |
| Enhancement Dungeon | marksman | -1.744 | EMPOWERED_PIERCING_ARROW=-1.5661 | BOLT_SURPLUS=-0.1779 | ARROW_ILLUSION=0.0000 |
| Enhancement Dungeon | buccaneer | -9.7207 | RAGING_SERPENT_ASSAULT=-5.2121 | SERPENT_ASSAULT=-4.0056 | HOOK_BOMBER=-2.0561 |
| Enhancement Dungeon | corsair | 1.1307 | EIGHT_LEGS_EASTON=-1.0945 | RAPID_FIRE=0.7415 | ALL_ABOARD=0.4971 |
| Enhancement Dungeon | night_lord | -1.3977 | SHOWDOWN=-1.2392 | TOXIC_VENOM=-0.1471 | VENOM=-0.0115 |
| Enhancement Dungeon | shadower | -4.8102 | CRUEL_STAB=-4.1756 | TOXIC_VENOM=-0.3459 | SUDDEN_RAID_DOT=-0.2875 |
| Enhancement Dungeon | dawn_warrior | -1.3448 | CELESTIAL_VISION=-1.2469 | LUNA_DIVIDE=-0.4426 | EQUINOX_SLASH=0.3560 |
| Enhancement Dungeon | night_walker | -2.1202 | SHADOW_SPARK=-1.1187 | QUINTUPLE_STAR=-1.0227 | SHADOW_DOUBLE=0.2838 |
| Enhancement Dungeon | wind_archer | 1.2064 | FAIRY_SPIRAL=1.4481 | STORM_BRINGER=-0.2417 | PINPOINT_PIERCE_ARROW1=0.0000 |
| Breakthrough | fp_mage | -2.5912 | POISON_BREATH=-1.6131 | BASIC_ATTACK=-0.3958 | MIST_ERUPTION=-0.2603 |
| Breakthrough | hero | -2.3548 | RAGING_BLOW=-2.3548 | BEAM_BLADE=0.0000 | ENHANCED_RAGING_BLOW=0.0000 |
| Breakthrough | ice_lightning_mage | -1.2552 | CHAIN_LIGHTNING=-1.6725 | ELQUINES=0.2774 | FROZEN_ORB=0.0780 |
| Breakthrough | blaze_wizard | -1.6837 | FLAME_VORTEX=-1.5839 | FINAL_ORBITAL_FLAME=-0.1155 | ORBITAL_EXPLOSION=0.0158 |
| Breakthrough | paladin | -4.507 | BLAST=-2.7296 | DIVINE_JUDGMENT=-1.7775 | CLOSE_COMBAT=0.0000 |
| Breakthrough | bowmaster | -1.1186 | ARROW_STREAM=-1.0064 | ARROW_PLATTER=-0.1072 | FINAL_ATTACK_BOW=-0.0363 |
| Breakthrough | bishop | -2.2319 | BIG_BANG=-2.3333 | BAHAMUT=0.0459 | TRIUMPH_FEATHER=0.0422 |
| Breakthrough | dark_knight | -2.6649 | DARK_IMPALE=-2.6672 | EVIL_EYE_OF_DOMINANT=0.0024 | EVIL_EYE_SHOCK=0.0000 |
| Breakthrough | marksman | -2.1849 | EMPOWERED_PIERCING_ARROW=-1.5163 | BOLT_SURPLUS=-0.6686 | ARROW_ILLUSION=0.0000 |
| Breakthrough | buccaneer | -10.3928 | SERPENT_ASSAULT=-6.1117 | RAGING_SERPENT_ASSAULT=-3.4877 | HOOK_BOMBER=-1.8244 |
| Breakthrough | corsair | -3.4443 | RAPID_FIRE=-5.7798 | EIGHT_LEGS_EASTON=0.8114 | MAJESTIC_PRESENCE=-0.7977 |
| Breakthrough | night_lord | -1.9837 | SHOWDOWN=-1.7276 | TOXIC_VENOM=-0.1815 | VENOM=-0.0746 |
| Breakthrough | shadower | -1.3763 | CRUEL_STAB=-1.8935 | BLOOD_MONEY=0.7304 | TOXIC_VENOM=-0.1988 |
| Breakthrough | dawn_warrior | -1.3719 | CELESTIAL_VISION=-1.2240 | LUNA_DIVIDE=-0.7210 | EQUINOX_SLASH=0.5779 |
| Breakthrough | night_walker | -2.2521 | QUINTUPLE_STAR=-1.0428 | MARK_OF_DARKNESS=-0.7522 | SHADOW_DOUBLE=-0.2236 |
| Breakthrough | wind_archer | -2.4409 | FAIRY_SPIRAL=-1.2335 | STORM_BRINGER=-1.1656 | SONG_OF_HEAVEN=-0.0199 |
| Equipment Dungeon | fp_mage | -1.5076 | BASIC_ATTACK=-1.3541 | POISON_MIST_DOT=-0.0843 | METEOR_SHOWER_BURST=-0.0750 |
| Equipment Dungeon | hero | -1.1278 | RAGING_BLOW=-1.4868 | ENHANCED_RAGING_BLOW=0.3590 | BEAM_BLADE=0.0000 |
| Equipment Dungeon | ice_lightning_mage | -0.6495 | CHAIN_LIGHTNING=-0.8719 | FROZEN_ORB=0.1284 | ELQUINES=0.0334 |
| Equipment Dungeon | blaze_wizard | -1.1339 | FINAL_ORBITAL_FLAME=-1.1481 | ORBITAL_EXPLOSION=0.0141 | BLAZING_EXTINCTION_FOX=0.0000 |
| Equipment Dungeon | paladin | -1.8747 | BLAST=-1.9998 | DIVINE_JUDGMENT=0.1251 | CLOSE_COMBAT=0.0000 |
| Equipment Dungeon | bowmaster | -0.6215 | ARROW_STREAM=-0.6366 | FLASH_MIRAGE=0.1121 | ARROW_PLATTER=-0.0759 |
| Equipment Dungeon | bishop | -1.2944 | BIG_BANG=-1.4623 | TRIUMPH_FEATHER=0.1832 | GENESIS=-0.0509 |
| Equipment Dungeon | dark_knight | -1.5808 | DARK_IMPALE=-1.5919 | EVIL_EYE_OF_DOMINANT=0.0110 | EVIL_EYE_SHOCK=0.0000 |
| Equipment Dungeon | marksman | -0.9891 | EMPOWERED_PIERCING_ARROW=-0.9891 | ARROW_ILLUSION=0.0000 | BOLT_BURST=0.0000 |
| Equipment Dungeon | buccaneer | -11.8752 | NAUTILUS_STRIKE=-6.1818 | SERPENT_ASSAULT=-4.8851 | SEA_SERPENT_BURST=1.1652 |
| Equipment Dungeon | corsair | -1.0518 | BROADSIDE_SUSTAINED=-1.6969 | NAUTILUS_STRIKE=0.6408 | EIGHT_LEGS_EASTON=-0.4039 |
| Equipment Dungeon | night_lord | -1.142 | SHOWDOWN=-1.0133 | TOXIC_VENOM=-0.1065 | VENOM=-0.0222 |
| Equipment Dungeon | shadower | -0.7975 | CRUEL_STAB=-1.1098 | BLOOD_MONEY=0.4283 | TOXIC_VENOM=-0.1165 |
| Equipment Dungeon | dawn_warrior | -1.0292 | CELESTIAL_VISION=-0.9177 | LUNA_DIVIDE=-0.4721 | EQUINOX_SLASH=0.3784 |
| Equipment Dungeon | night_walker | -1.2819 | QUINTUPLE_STAR=-0.8028 | MARK_OF_DARKNESS=-0.4380 | BAT_EXPLOSION=-0.0285 |
| Equipment Dungeon | wind_archer | -2.6256 | STORM_BRINGER=-1.3211 | FAIRY_SPIRAL=-1.3146 | TRIFLING_WIND=0.0381 |

## Breakthrough phase changes

Run the same script with `--phases`. Direct rows count scored samples, not
individual damage lines. Projected rows use expected proc mass for each phase.
The changes below include other timing and buff effects on the same row.

| Skill | Continuous normal / boss | Tick normal / boss | Change (pp) |
|---|---|---|---:|
| Rapid Fire | 14 / 7 | 7 / 14 | -5.7798 |
| Serpent Assault | 4 / 3 | 3 / 4 | -6.1117 |
| Hook Bomber | 26 / 23 | 24 / 25 | -1.6578 |
| Blast | 22 / 18 | 21 / 18 | -2.7296 |
| Cruel Stab | 22 / 22 | 21 / 22 | -1.8935 |

Rapid Fire's second volley lands from 18372 to 18930 ms on continuous
and 19364 to 19941 ms on ticks. Boss spawn is at 19000 ms. Moving damage
to the boss can reduce blended DPS when the normal phase offers many
targets. The DPS difference alone does not establish a worse clear.

## Basic attacks and the last activation

The 25 s Shadower fixture starts 29 continuous Cruel Stabs and 28 tick
casts. The final tick release at 24800 ms reserves damage on the enemy
(104010, DelayMs 200). A later-updating enemy lands it at 24900 ms.
The same contact drives Meso and Venom. Skill 43010 uses QueueDelayMs 300
instead, so its dispatch tick counts even when the victim has already acted.
Neither rule changes continuous scoring.

Run `tests/audit_clock_deltas.py --final-contacts` to extend each rotation
three seconds and check that the original cast starts and scored contacts
are reproduced. At 57.3% speed the following times are in ms.

| Skill | Clock | Start | Event | Contact | Time left |
|---|---|---:|---:|---:|---:|
| Poison Breath | Continuous | 73997 | 74349 | 74349 | 651 |
| Poison Breath | Tick | 74800 | 75000 | 75000 | 0 |
| Nautilus Strike | Continuous | 37252 | 37665 | 39665 | 335 |
| Nautilus Strike | Tick | 38000 | 38300 | 40200 | -200 |

52030 has a 600 ms animation threshold with immediate GetDamageR and a
linked stun. No extra travel applies. In the active battle branch, creature
and projectile updates (0xb8379f8, 0xb837a08) precede UpdateClearCondition
(0xb837a84). ClearConditionManager reads main time and checks remaining
time for a positive value (0xb103388–3ac, subtraction at 0xb103adc).
MainTimeManager.Update advances the clock later (0xb837b7c, 0xbbc41dc).
If the first actionable tick is at main time zero and the local check owns
the cutoff, the boundary hit could count. The server's World Boss score
cutoff and initial alignment remain unverified. Keep the exclusive cutoff.
Nautilus misses under either convention. At 57% and 58% both final contacts
land before timeout on the tick clock. Do not apply a universal offset.
