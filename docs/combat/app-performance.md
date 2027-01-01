# Class audit — local app timings

The first four timing columns show seconds on main (`c1ed55e`) → audit (`e8c7e07`), followed by the change in elapsed time. Negative means faster. Each row measures a pair of local API workers started together with a fresh process for each class and revision. The pair shares the same machine, so treat small differences as noise. Equipment Compare shows milliseconds. Each measurement is a single local observation.

| Class | Calculator | Stat Values | First three cube rows | All 32 cube rows | Equipment Compare (ms) |
|---|---:|---:|---:|---:|---:|
| Bishop | 2.70 → 2.08 (-23.0%) | 2.50 → 2.24 (-10.5%) | 1.35 → 1.26 (-7.2%) | 5.59 → 5.44 (-2.8%) | 76 → 63 |
| Blaze Wizard | 1.89 → 1.34 (-29.0%) | 1.41 → 1.04 (-26.2%) | 0.95 → 0.81 (-14.6%) | 5.12 → 4.84 (-5.6%) | 60 → 55 |
| Bowmaster | 1.46 → 1.12 (-22.9%) | 1.95 → 1.61 (-17.4%) | 1.06 → 0.93 (-12.8%) | 5.33 → 5.08 (-4.7%) | 62 → 52 |
| Buccaneer | 1.61 → 1.55 (-3.5%) | 2.50 → 2.06 (-17.8%) | 1.21 → 1.17 (-3.7%) | 5.41 → 5.29 (-2.2%) | 66 → 62 |
| Corsair | 2.10 → 1.97 (-6.1%) | 2.56 → 2.49 (-2.7%) | 1.15 → 1.17 (+1.9%) | 5.64 → 5.59 (-0.8%) | 57 → 57 |
| Dark Knight | 1.81 → 1.20 (-33.6%) | 1.55 → 1.29 (-17.2%) | 0.91 → 0.81 (-11.2%) | 4.94 → 4.86 (-1.7%) | 44 → 35 |
| Dawn Warrior | 2.59 → 1.92 (-25.8%) | 1.50 → 1.42 (-5.4%) | 1.09 → 1.10 (+0.8%) | 5.26 → 5.25 (-0.4%) | 70 → 50 |
| FP Mage | 21.52 → 17.72 (-17.7%) | 5.60 → 4.61 (-17.8%) | 4.58 → 3.88 (-15.2%) | 10.09 → 9.12 (-9.6%) | 190 → 121 |
| Hero | 2.30 → 1.99 (-13.7%) | 2.08 → 1.91 (-8.2%) | 1.13 → 1.09 (-4.0%) | 5.52 → 5.41 (-2.0%) | 100 → 70 |
| Ice/Lightning Mage | 2.60 → 1.80 (-30.7%) | 1.76 → 1.70 (-3.3%) | 1.13 → 1.07 (-5.1%) | 5.24 → 5.17 (-1.3%) | 56 → 71 |
| Marksman | 1.28 → 0.98 (-23.5%) | 1.64 → 1.28 (-21.8%) | 1.02 → 0.96 (-5.9%) | 5.27 → 5.15 (-2.3%) | 51 → 42 |
| Night Lord | 1.39 → 1.14 (-17.9%) | 2.25 → 1.86 (-17.6%) | 1.15 → 1.00 (-13.1%) | 5.41 → 5.16 (-4.5%) | 64 → 75 |
| Night Walker | 1.29 → 1.22 (-5.5%) | 2.06 → 1.74 (-15.5%) | 1.06 → 1.01 (-4.6%) | 5.43 → 5.22 (-4.0%) | 81 → 76 |
| Paladin | 1.94 → 1.40 (-27.7%) | 1.71 → 1.45 (-15.2%) | 0.97 → 0.86 (-11.3%) | 5.01 → 4.86 (-3.0%) | 59 → 31 |
| Shadower | 2.13 → 1.93 (-9.6%) | 2.81 → 2.66 (-5.5%) | 1.40 → 1.31 (-6.5%) | 5.91 → 5.80 (-1.9%) | 68 → 96 |
| Wind Archer | 1.19 → 0.85 (-28.5%) | 1.51 → 1.32 (-12.2%) | 0.89 → 0.86 (-3.7%) | 5.07 → 4.95 (-2.4%) | 57 → 74 |

Median percentage change across classes for the calculator, Stat Values, first cube batch and full cube run, respectively, was -23.0%, -15.3%, -6.2%, -2.3%.

## Reproduce

Run `PYTHONHASHSEED=0 python3 tests/benchmark_app_tabs.py` with the API dependencies installed, or append class names such as `shadower corsair`. Run the same script against both revisions. It starts a fresh worker for each class. The measurements above used the same request sequence on two checkouts with a barrier between classes. A separate initial sweep had more variation because the workers were also competing with profiling and verification jobs.

- Level 150 World Boss, 57.3% attack speed, 300,000 flat attack, level 4 Shadower companion. Other values use API defaults. This is a comparison profile, not a saved player preset.
- Calculator runs first. Subsequent tabs reuse its plan hint on the same worker. Stat Values includes artifact rankings. The first streamed row timestamp is server time, not browser paint.
- Cubes follows Stat Values, so it can reuse pricing work. Both cube times include preparation. Each row has one Epic Damage +3% line. The app requests three rows at a time. The first batch is included in the full cube time.
- Equipment Compare checks an empty item against an Attack Speed +4% line. Compare absolute milliseconds for this short request.
- Local times exclude browser rendering, network latency, Cloud Run startup and queueing. Opening Cubes first, changing gear, or using different content may change the results.

## What changed

The World Boss scorer skips dispel comparisons without Peach. Damage scoring converts knockdown windows to milliseconds once per projection. The poison replay keeps up to four recent Drain schedules and three Toxin schedules per worker thread. It resumes only identical event prefixes, retaining the original order of events tied on a frame. This trades some memory for less repeated work. All 204 unique Drain and 248 unique Toxin schedules captured from the FP Mage calculator profile matched fresh replay exactly. That comparison checks reuse, not the underlying game mechanics.
