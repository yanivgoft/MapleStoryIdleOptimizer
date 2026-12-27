# Skill audit and regression guide

Run these from the repository root with the local decoded rows directory as ROWS.
The comparisons read the supplied tables and leave the checkout unchanged.

```sh
python3 data/porting/check_skill_models.py "$ROWS"
python3 data/porting/check_early_masteries.py "$ROWS"
python3 data/porting/skill_progression.py "$ROWS" --check
python3 tests/golden/test_combat_audit.py
python3 tests/golden/test_travel.py
python3 tests/golden/test_skill_progression.py
```

The reference set contains 216 scheduled player entries, seven extra forms,
one manual Blaze Wizard spirit selector, and 63 companion cast records across
16 classes. Compare the revision of the decoded rows before updating expectations.
A matching release list verifies the cast clock only. Target selection, rolls,
child operations and incoming enemy attacks need separate checks.

## Findings by class

| Class | Evidence and disposition |
| --- | --- |
| Hero | 13020 gains a fifth Beam Blade line at 94. 14030 uses a speed-synchronized queue. |
| Paladin | 22020 Close Combat could be scheduled with zero damage when the coarse model skipped it. The timeline now provides the missing cast basis. |
| Dark Knight | Compare 34020 and upgraded 34021 separately. Gungnir changes from 18000 × 2 to 9000 × 6. |
| Ice/Lightning | 44030 executes three waves of three lines. 44031 rolls on contacts with a shared 1 s lock and a separate 800 ms queue. See projectile table below. |
| Fire/Poison | 54030 has the same primary line structure as 44030. Companion 805430 has three delayed releases. Poison application and moving-target coverage remain estimates. |
| Bishop | 64010 uses only the 500 ms damage tick. Mastery 60255 enables 64020 op 3 per boss contact, with a 200 ms delay. The opposing player is excluded. |
| Bowmaster | 72020 damages at 600/700/800 ms. 74020 and 74021 use 20 and 35 releases. |
| Marksman | 82020 has the same three damaging releases. 84050 has a 100 ms lock for the eligible arrow attacks. |
| Night Lord | Triple Throw uses the scheduled burst fallback. 94070 has a 12 s lock even when only a contact rate is available. |
| Shadower | 104010 contacts 200 ms after release, including Venom listeners. 104070 shares the Night Lord lock rule. |
| Buccaneer | Keep the boss-only Octopunch follow-up separate at +200 ms. |
| Corsair | Swift Fire and Rapid Fire use three and seven events. 124090 selects basics, Brain Scrambler and Rapid Fire. Recoil Shot 122040 is manual-only and lacks a dedicated damage row. |
| Night Walker | Check projectile children for basic attacks. Parent rows alone omit their damage. |
| Wind Archer | 144020 emits 13 releases. 814440 is the companion channel. |
| Blaze Wizard | 153040 manually switches spirits. Compare Lion and Fox rows separately by target phase. |
| Dawn Warrior | 164040 op 3 requires stun immunity. Op 4 checks the mark 5 s after contact. Op 5 requires op 4 and level 138. The Breakthrough boss is stunnable. |

## Ice/Lightning projectile clocks

| Parent | Child | Interval | Lifetime | Queue after tick | Target cap |
| --- | --- | --- | --- | --- | --- |
| 43030 | 43031 | 2000 ms, 1400 at 104 | 10 s | 100 ms | 8 |
| 44020 | 44021 | 500 ms | 5 s | 0 | 10 |
| 44040 | 44041 | 500 ms, 300 at 126 | 6 s | 0 | 10 |
| 44060 | 44061 | 4000 ms, 2400 at 130 | 30 s | 1000 ms | 3, then 6 at 138 |

40215 and 40265 modify both tick fields proportionally. 40285 subtracts
200 ms directly. The number of lines per projectile does not multiply
Final Attack attempts. Trigger eligibility follows 44031's OnAttack condition.
Whether every child produces a qualifying notification still needs live validation.

## Limits

- The direct timing checks do not independently prove all 279 passive entries
  or 928 mastery records. The progression comparison checks requirements and
  references. The early mastery check tests 320 increments.
- Projectile motion, retargeting, enemy density and same-frame ordering affect
  actual contacts. In particular Frozen Orb uses a target-count approximation.
- Shadow Shifter uses observed plan contacts when available. With only a rate,
  successful arrivals are approximated by a Poisson process with a fixed lock.
- Impaling Rays uses the content immunity map. Weaken uptime remains averaged.
- Workbook compatibility preserves historical results. Native snapshots and
  production totals pin model output and are not independent evidence.
