# MapleStory Idle RPG — DPS Calculators

> **The web app is the main product (2026-11).** One site for every class (the 12 workbook-verified classes below plus the engine-native Cygnus classes): pick your class, enter your stats, and get DPS, stat values, artifact and companion
> rankings, cube advice and equipment comparison, with profiles saved in your browser (and, optionally, to your Google account). Live at
> <https://maplestoryidleoptimizer.web.app>. It runs on the same verified model as the workbooks: the plain-Python `engine/` is checked bit-exact against the
> workbooks' independent Python re-derivation, `api/` serves it (FastAPI on Cloud Run) and `web/` is the React front end (Firebase Hosting).
> Start with `APP.md` (run it locally, layout), `deploy/README.md` (publishing) and `CLAUDE.md` (contributor guide, testing: **`python3 tests/run_all.py`**, ~80 s).
>
> The first 12 classes are workbook-verified (the engine is checked against their Excel workbooks); the Cygnus classes (Dawn Warrior, Blaze Wizard, Wind Archer, Night Walker as they are
> added) are engine-native: they have no workbook and are validated against the user's in-game numbers (see `CLAUDE.md` "Adding an engine-native class").
>
> **The Excel workbooks below are frozen: kept in the repository as the verified reference, but no longer extended or supported** (the web app has features they
> lack, e.g. the 5th artifact slot). They may come back into use if running the site ever becomes too expensive. Everything below this note describes the workbooks.

A set of per-class Excel DPS calculators for [MapleStory Idle RPG], built from live wiki data and
official patch notes. Pick your class, plug in your stats, and see your steady-state DPS broken
down by skill — plus which stat to invest in next.

## What's here

Twelve class folders, each fully self-contained and independently downloadable:

```
<Class>/
├── <Class>-DPS-Calculator.xlsx   # the workbook itself
└── potential_cubes_ev.py         # standalone Potential Cube EV calculator (see below)
```

| Stat identity | Classes |
|---|---|
| INT-main / LUK-sub | FP-Mage, Ice-Lightning-Mage, Bishop |
| LUK-main / DEX-sub | Night-Lord, Shadower |
| DEX-main / STR-sub | Bowmaster, Marksman, Corsair |
| STR-main / DEX-sub | Hero, Paladin, Dark-Knight, Buccaneer |

Just want one class? Download that one folder — nothing else is needed to use the workbook or
run its cube calculator.

`src/` holds the Python that generates and verifies every workbook (see "Regenerating a workbook"
below) — you don't need it just to *use* a calculator, only to rebuild or modify one.
`data/` holds the two small JSON tables (`factor_table.json`, `cube_potential_data.json`) those
scripts read from.

Each workbook is fully self-contained — open it in Excel (or LibreOffice/Google Sheets), fill in
your own stats, and every other sheet recalculates live.

## Using a workbook

1. Open `<Class>/<Class>-DPS-Calculator.xlsx`.
2. Read the **README** sheet first — it explains this specific class's own modeling decisions and
   any known data gaps for that class.
3. Edit only the **yellow-highlighted cells on the Inputs sheet** — everything else is computed
   and will be overwritten if the workbook is regenerated from source.
4. Check **Summary** for your Total DPS, a per-skill DPS breakdown, and a Marginal DPS & Stat
   Value table (how much DPS you gain per +1 of each stat — use this to decide what to invest in).
5. **Sensitivity** has the full detail behind that marginal-value table, one block per stat.
6. **Artifacts / ArtifactsInput** model all 36 artifacts' Equip Effects (pick up to 4 equipped
   slots per Content Type on the Inputs sheet) plus a reference-only Artifact Potentials
   calculator — see `KNOWN_GAPS.md` for exactly which effects are modeled live vs. assumed
   already folded into your own Inputs.
7. **CubeData / PotentialCubes** model your current gear's Potential Cube lines. For the
   standalone version of that same math — a command-line tool that reads your gear straight out
   of the workbook — grab the prebuilt executable for your OS from the
   **[latest Release](../../releases/latest)** (`potential_cubes_ev-macos` or
   `potential_cubes_ev-windows.exe`), drop it into that class's own folder next to the `.xlsx`,
   and double-click it — no Python required. (On macOS, right-click → Open the first time, since
   it isn't signed by an Apple-registered developer.) If you'd rather run it from source instead,
   `python3 potential_cubes_ev.py` from inside that folder does the same thing (auto-detects the
   one `.xlsx` file next to it); requires `pip install openpyxl formulas`. It reads the calculated values Excel
   stored in the file (a few seconds), so open and save the workbook in Excel first — a freshly generated file has
   no stored values and makes it recompute every formula itself (many minutes; `--recalc` forces that). Skill Cooldown Decrease
   lines are priced from the Sensitivity sheet's "Cooldown Reduction Milestone Sweep" table (CDR is a
   step function, so one "+1 second" rate would misprice +2s or +3s rolls), not from CubeData's per-unit rate.

### Content Type

`Content Type` on the Inputs sheet picks what you're fighting; `Monster Defense` and `Fixed Fight
Duration` are both computed from it automatically — you no longer set either one by hand (except
PvP's Defense, see below). `Chapter-Stage` (right below Content Type) feeds the chapter- and
dungeon-based types — type it as `28-9` (chapter-substage, e.g. Breakthrough Chapter 28 stage 9)
for the chapter-based types, or just a plain number like `80` for the five Dungeon types (their
own stage number, unrelated to Chapter). For Chapter Boss you can type just the chapter number
alone (e.g. `28`) since it has no sub-stage.

The table below describes workbook timings. The [web calculator](docs/combat/encounters.md) estimates rush timing by stage and defaults to all five EXP bonuses for 42 seconds.

| Content Type | Chapter-Stage format | Monster Defense | Duration |
|---|---|---|---|
| Chapter Boss | `28` (chapter only) | `3200 + 50 × (Chapter − 28)` | 70s |
| Breakthrough | `28-9` | see below | 40s |
| Chapter Hunt | `28-9` | same formula as Breakthrough | steady-state (no duration) |
| Hero Dungeon | `80` (stage only) | `650 + Stage × 50` | 50s |
| World Boss | — | flat `62,100` | 75s |
| Weapon Dungeon | `80` (stage only) | `Stage × 50` | 22s |
| Enhancement Dungeon | `80` (stage only) | `950 + Stage × 50` | 25s |
| EXP Dungeon | `80` (stage only) | `250 + Stage × 50` | 40s |
| Equipment Dungeon | `80` (stage only) | `250 + Stage × 50` | 40s |
| PvP | — | your own Defense stat (assumes the opponent has the same) | your **PvP Fight Length** input (default 15s) |

For Breakthrough/Chapter Hunt, the number after the dash is the sub-stage shown in-game (the "9"
in 28-9). Chapters 29–38 have 14 sub-stages each before that chapter's own boss; chapter 39 onward
has 19 sub-stages each. Defense is anchored at the one confirmed data point — 4860 at Chapter 28,
Stage 9 — and increases by 20 for every sub-stage crossed from there, correctly carrying the count
across chapter boundaries. Only that one anchor point is confirmed; everything computed from it is
an extrapolation using the known sub-stage-count pattern, not independently confirmed data.

If none of the above fits your content, or you have a more precise value, `PvP` is the one
Content Type where Monster Defense stays a value you set directly (via the `Defense` input, your
own character's Defense stat) rather than a computed one.

**Boss/Normal Emphasis** (only used when Content Type is Breakthrough or Hero Dungeon, since
those mix boss- and normal-monster kills) is a 5-option dropdown instead of a free-typed
percentage: More Normal (70% normal-weighted) / A Little More Normal (60%, the default) / Equal
(50%) / A Little More Boss (40%) / More Boss (30%).

**Dark Knight and Bishop** track `Defense` and `Defense %` as full stats (not just a PvP estimate)
— Iron Wall and Invincible respectively convert 10% of your total Defense into STR/INT once
unlocked, so these two classes' `Defense`/`Defense %` also have their own Sensitivity marginal-DPS
rows and a `Defense %` PotentialCubes value. Every other class's `Defense` input is used only for
the PvP estimate above and has no other DPS effect.

## Regenerating a workbook from source

Each workbook is generated by a matching Python script in `src/`, so it can be rebuilt or modified
without hand-editing formulas. Run these from the repo root:

```
python3 src/build_<class>_workbook.py      # writes <Class>/<Class>-DPS-Calculator.xlsx
python3 src/verify_<class>_workbook.py     # independently re-derives every DPS number in
                                            # pure Python and checks it against the live
                                            # Excel formulas, cell for cell
```

Requires Python 3 with `openpyxl` and `formulas` installed (`pip install openpyxl formulas`).

Rebuilding preserves your own Inputs and PotentialCubes values from the existing file, so you
won't lose your stats if you regenerate after an update. If you rebuild, remember to re-copy
`src/potential_cubes_ev.py` into that class's folder too — it's a plain copy, not a symlink, so
the two don't auto-sync.

## Credits & data sources

- **[MapleStory Damage Calculator](https://djc-0de.github.io/Maplestory-Damage-Calculator/)** —
  this project's `data/factor_table.json` and `data/cube_potential_data.json` (the level 1→300
  skill-scaling factor table and the Potential Cube line/rate tables) are extracted directly from
  that project's own already-built game-mechanics data. This project exists as a companion to it,
  covering per-class DPS math as standalone Excel workbooks rather than a web UI.
- **[idle.maplestorywiki.net](https://idle.maplestorywiki.net)**, an editable community wiki, is
  the primary source for every skill's damage curve, cooldown, and mastery table used in this
  project. Its own content is published under a
  [Creative Commons Attribution-NonCommercial-ShareAlike](https://creativecommons.org/licenses/by-nc-sa/4.0/)
  license — credit to that wiki's editors for compiling the underlying game data these
  calculators are built from.
- **[maplestoryidle.info](https://maplestoryidle.info)** is a second, independent data source used
  to cross-check the wiki above and to fill in classes the wiki itself never fully documented
  (Buccaneer and Corsair's own skill data there is a direct game-client capture, not a
  community-edited page). It has caught several real wiki errors this project would otherwise
  still have — including a skill's damage value off by a full order of magnitude (10x) and two
  skills off by roughly 100x — see `KNOWN_GAPS.md` for the specifics.
- Post-patch numeric deltas (where the wiki lagged behind a game update) are cross-referenced
  against the game's own official in-game patch notes.

Every skill's damage, cooldown, and mastery bonus is sourced from the wiki above and
cross-referenced against those official patch notes. Where a skill has a full per-level curve on
the wiki, that curve is matched exactly (not approximated) against the game's own internal
scaling table. Where it doesn't — a handful of classes were added to the wiki without full
per-skill documentation — the workbook says so explicitly, both in that class's own README sheet
and in **[KNOWN_GAPS.md](KNOWN_GAPS.md)**, which is the single project-wide list of every
assumption or approximation in every class. Nothing is silently guessed; anything uncertain is
labeled as such in the workbook itself.

## Accuracy

Every number in every workbook is independently re-derived in a plain Python script and checked
against the live Excel formulas — not just at your current stats, but across every monster type
(boss/normal/breakthrough/PvP), both fixed-duration and steady-state combat modes, and every
level from 1 to 200, checking specifically that no unlock or mastery threshold ever *decreases*
your DPS. See `KNOWN_GAPS.md` for the handful of places where the underlying game data itself —
not the spreadsheet math — is uncertain.

## Future work

(For the web app's open items see `CLAUDE.md` and `APP.md`; the notes below are the workbooks' own history.)

Have a feature you want, a bug you've found, or a class that feels off? Open an issue — feedback
and requests are welcome.

**Next up:** Bishop's own remaining data gap (Divine Protection's growth curve past level 1) is
the last significant hole among the four classes with the weakest wiki coverage — Paladin,
Buccaneer, and Corsair have since been substantially closed out using a second data source
(`maplestoryidle.info`, see "Credits & data sources" above), which also caught a real 10x
magnitude bug in Corsair's own Broadside skill. See `KNOWN_GAPS.md` for exactly what's still
flagged in each class.

**Status Effect Damage / KO phases** (FP-Mage, 2026-11-14): a new Inputs row plus the time-resolved `Timeline` engine (`src/status_timeline.py`; see `KNOWN_GAPS.md`
"Status Effect Damage, KO phases and the timeline engine"); the other eleven classes are the follow-up (Ice-Lightning-Mage ported 2026-11-14 together with Companions: see `KNOWN_GAPS.md` "Ice-Lightning-Mage: Companions + Status Effect Damage").
Hero has the same Status Effect Damage input and all 16 companions as of 2026-11-14 (see `KNOWN_GAPS.md` "Hero: Companions + Status Effect Damage"). Paladin followed on 2026-11-15, including its own Rush stun and Guardian / Divine Blessing as timed Final Damage buffs (see `KNOWN_GAPS.md` "Paladin: Companions + Status Effect Damage"). Dark Knight followed on 2026-11-15 with its own Rush and Evil Eye Shock stuns and Hex of the Evil Eye / Dark Resonance / Cross Over Chains / Hyper Body as timed Attack% buffs (see `KNOWN_GAPS.md` "Dark Knight: Companions + Status Effect Damage"). Buccaneer followed on 2026-11-15 with its own Corkscrew Blow stun and Crossbones / Time Leap as timed Final Damage buffs (the Serpent Scale / Assault Mode loop stays averaged; see `KNOWN_GAPS.md` "Buccaneer: Companions + Status Effect Damage"). Corsair followed on 2026-11-16 with its own Blackboot Bill stun and Jolly Roger as a timed Final Damage buff (Quickdraw's cooldown divisor, the Ahoy Mateys proc and Nimble Feet stay averaged; see `KNOWN_GAPS.md` "Corsair: Companions + Status Effect Damage"). Marksman followed on 2026-11-16 with its own Covering Fire / Bolt Burst stuns and Frostprey as a periodic freeze, Illusion Step as the timed Attack% buff (see `KNOWN_GAPS.md` "Marksman: Companions + Status Effect Damage"). Night Lord followed on 2026-11-16 with its own Gust Charm stun, Dark Sight (Attack%) and Frailty Curse (Final Damage) as timed buffs and Dark Flare / Quad Star / Sudden Raid / Triple Throw / Gust Charm as engine casts (Alchemic Adrenaline, Nimble Feet and Shadow Partner stay averaged; see `KNOWN_GAPS.md` "Night Lord: Companions + Status Effect Damage"). Shadower followed on 2026-11-16 with its own Phase Dash stun, Dark Sight (Attack%) / Into Darkness / Smokescreen as timed buffs and Phase Dash / Meso Explosion + Blood Money / Dark Flare / Assassinate / Sudden Raid as engine casts (Steal, Meso Mastery, Nimble Feet and Shadow Partner stay averaged; see `KNOWN_GAPS.md` "Shadower: Companions + Status Effect Damage"). Bishop followed on 2026-11-17 with its own Angel Ray stun (1 s, 17 s cooldown, Lv103), Magic Guard / Heal / Bless / Holy Magic Shell (Attack%) and Advanced Blessing / Infinity (Final Damage) as timed buffs and Angel Ray (+ its boss proc) / Genesis / Bahamut as engine casts (Nimble Feet, Holy Fountain / Holy Symbol / Divine Protection and Triumph Feather stay averaged; see `KNOWN_GAPS.md` "Bishop: Companions + Status Effect Damage").

**Further out:** Companions (summoned allies using a snapshot of the player's stats, all 16 kits) are modelled in all 12 class
workbooks (see `KNOWN_GAPS.md` "Companions" and `src/companion_model.py`; cast timing per the 2026-11-18 user measurement).
More companion kits are added as data rows in `src/companion_kits.py`. MP consumption was also considered, but no scaling
data for it exists on either data source above (confirmed by checking both, including each site's
own backend data) — it's likely to stay out of scope unless that changes.

