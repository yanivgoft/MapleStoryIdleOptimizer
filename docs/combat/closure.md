# Combat audit closeout

These fixed rotations use level 150 and 57.3% attack speed. Differences are
100 × (tick DPS / continuous DPS − 1). Row contributions are percentage
points of continuous total DPS. They measure sensitivity to clock choice.
Neither clock is a recording. Use the current figures here in place of
earlier experiments in clock-impact.md.

## 1. Buccaneer

112030 checks basic attacks. Its seven-second cooldown falls to five and
three seconds at 78 and 118. At 68, 110135 grants five stones on wave
start. 113030 consumes them. 113032 cannot grant stones during Assault
Mode. At 104, 110215 enables the second award from 112031. Five is the cap.
The mastered state lasts 15 seconds and lacks the Buff flag.

Continuous mode ends the first window at 15.241 s. The 14.670 s attack
earns an Assault hit at 15.170 s. The tick replay instead checks at
15.300 s, exactly at expiry, earns two stones, reaches five at 21.500 s
and starts the second window at 22.100 s versus 25.215 s continuous.
Keep the exclusive boundary. The elapsed-time comparison supports it,
but creation-tick processing is inferred (skill-audit.md, Assault Mode expiry).

| Encounter | Gap | Explanation |
| --- | ---: | --- |
| Equipment Dungeon | −11.8752% | Nautilus 114030 releases at 37.665 vs 38.300 s. Its 2 s queue lands at 39.665 vs 40.200 after dispatch credit. Missing the 40 s cutoff costs 6.182 points. Eight vs seven Assault hits cost 4.885 more. |
| Breakthrough | −5.3615% | Seven Assault hits in both runs. The pack/boss split changes from 4/3 to 3/4 (−6.112 points). Hook Bomber shifts from 26/23 to 24/25. Burst recovers 1.514 points. |
| Enhancement Dungeon | −3.4656% | Four vs three Assault hits cost 4.006 points. The first hit of window two lands at 25.500 s, beyond the 25 s limit. Burst gains one hit. |
| World Boss | −3.0524% | Five Rage arrivals qualify in both runs. The tick replay loses the 15.300 and 38.200 s activations and gains 49.600 and 72.500 s. The last projectile only fits one tick before 75 s. This leaves 21 vs 25 ticks (−1.590 points), plus one fewer Hook Bomber. |

Retain the existing model. Moving the timeout or extending the state
to force another hit would contradict the same rules elsewhere.

## 2. Paladin

Breakthrough is −4.5070%. Blast hits change from 22/18 to 21/18
(pack/boss), costing 2.730 points. Judgment costs the other 1.777.
24070 counts every tenth basic activation. Continuous grants at 18.341 s,
fires at 19.188 and hits at 19.388. Tick grants at 19.100 and fires at
19.947. The 200 ms reservation on 24071 crosses the 20 s split.
The original monster has gone. Do not award its hit to the boss.
The fourth continuous grant at 36.719 also cannot land before 36.779.
Keep target retention and separate grants from impacts. Flight time
still uses the estimated speed curve, so the 53 ms margin is sensitive.

## 3. Corsair

Breakthrough is −3.4443%. This fixture changes phase at 19 s.
Rapid Fire 124040 emits seven shots per activation with 60 ms/m travel.
All 21 land. The middle volley moves from 18.372–18.930 s to
19.364–19.941 s. Phase counts change from 14/7 to 7/14, costing
5.780 points. Majestic Presence 124090 rolls on eligible hits at 25%
with a shared 500 ms cooldown. Its contribution falls 0.798 points.
Easton and Nautilus Strike recover 0.811 and 0.729 points respectively.

Scurvy Summons, All Aboard and Siege Bomber keep 15/3, 11/2 and
15/23 contacts. Sustained Broadside changes from 5/15 to 5/16.
No volley is missing. Retain the phase-specific travel and deployment model.

## 4. Night Walker

Keep the production mark approximation. The compact shared-phase model
matched the exact enumerator in 600 seeded cases. At the registration-order
assumption its DPS changes were −0.1403% World Boss, −1.7189% Breakthrough
and −0.3197% Equipment Dungeon. Median fixed-plan times went from 5.79
to 7.48, 3.89 to 4.32 and 3.51 to 4.57 ms respectively. Even the
Breakthrough estimate changes sign (+0.3107%) if expiry is inclusive.
The largest gain in fidelity is uncertain and the measured cost is
11–30% for these individual builds. No shared-phase solver in the optimizer.
Reproduce with `python3 tests/benchmark_mark_clock.py`.

## 5. Clock decision

Keep continuous scoring in production and the 100 ms replay as an offline
diagnostic. Do not apply a class-specific correction factor. The state,
target and cooldown checks above support the existing mechanics. The
disagreements come from where casts fall relative to hard boundaries.
The recorded client does not establish the phase of each update against
the local simulation, so substituting one clock for the other would not
give a verified improvement. Real runs near a cutoff can differ materially.

Across 64 fixed plans, 13 differ by under 1%, 31 by 1–2%, 14 by 2–3%,
four by 3–5% and two by at least 5%. All six at or above 3% are
explained above. Accept the rest under the agreed review threshold.
Reopen a case only with new client evidence, a reproducible gameplay
contradiction or a material regression. A different cast count alone
does not reopen the review.

## 6. Performance gate

Run `PYTHONHASHSEED=0 python3 tests/benchmark_combat_clocks.py --cpu --searches`
in fresh processes. Compare the starting engine (fa72482) and checkout
in baseline/current/current/baseline order. The runtime files are identical.
The following results measure run variation, not an optimization claim.
Units are CPU ms, averaged across two runs per checkout.

| Workload | Baseline | Current | Change |
| --- | ---: | ---: | ---: |
| 64 continuous builds, summed medians | 197.21 | 196.86 | −0.17% |
| 64 tick builds, summed medians | 208.69 | 209.52 | +0.40% |
| Five World Boss searches | 26928.22 | 26709.48 | −0.81% |

Planner cases use a level 4 Shadower summoned at 6 s. Search times
(baseline → current, ms) were FP Mage 19594 → 19463, Shadower 2213 → 2200,
Buccaneer 1567 → 1551, Paladin 1467 → 1450 and Corsair 2087 → 2045.
The aggregate passes the +5% ceiling. The 64 rounded DPS comparisons and
basic/non-basic cast differences reproduced across all four runs.

## 7. Validation

The full run at fa72482 passed 135/135 engine jobs, 570 API tests
(15 skipped), 1,403 web tests, TypeScript, workbook mapping and the
production build. No engine, API, web, src, golden test or runner files
changed in this closeout. We reused that result and reran 47 combat
audit, 49 class clock and 51 travel tests. All 147 passed.

The decoded-row checker passed for 16 player and 16 companion kits.
Run `PYTHONHASHSEED=0 python3 tests/audit_clock_deltas.py --check-closure`
to verify the 64 comparisons and leading contributors in the six cases.
This is a historical regression check. A future change warrants inspection
before updating the reference, even if the gap becomes smaller.

## 8. Disposition

All eight review tasks are closed. No production formula or scheduler
changes were warranted during this closeout. Recordings that establish
actual expiration order, Judgment flight or contact timing near an exit
would provide new evidence. They are not required to finish this audit.
Hero Dungeon route optimization is a separate project.
