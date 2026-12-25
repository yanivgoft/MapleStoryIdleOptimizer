// Copy of the Help tab.  Edit the text here; HelpPanel.tsx assembles it (and adds the two parts that come from data: the per-field hints of the
// selected class and the per-class "what is modelled" table).  Keep the claims in sync with APP.md / KNOWN_GAPS.md.
import type { ReactNode } from "react";
import type { ClassInfo } from "../types";

export const KNOWN_GAPS_URL = "https://github.com/yanivgoft/MapleStoryIdleOptimizer/blob/main/KNOWN_GAPS.md";

export interface HelpSection {
  id: string; // anchor, used by the table of contents
  title: string;
  body: ReactNode;
}

// ---- what each class supports (table) --------------------------------------------------------------------------------------------------------------

export const CAPABILITY_COLUMNS = ["Calculator", "Artifacts", "Companions", "Stat values", "Cubes", "Equipment compare"] as const;
export type Capability = (typeof CAPABILITY_COLUMNS)[number];

/** Per class: does each feature work?  Calculator is always on; Artifacts / Companions follow `status`; Stat values, Cubes and Equipment compare share one
 *  switch (`status.stat_values`: the cube tabs price stats with the stat-values engine). */
export function classCapabilities(c: ClassInfo): Record<Capability, boolean> {
  const st = c.status ?? {};
  const statValues = st.stat_values === true;
  return {
    Calculator: true,
    Artifacts: st.artifacts ?? c.artifacts_modelled ?? false,
    Companions: st.companions !== false,
    "Stat values": statValues,
    Cubes: statValues,
    "Equipment compare": statValues,
  };
}

// ---- sections ---------------------------------------------------------------------------------------------------------------------------------------

export const INTRO = (
  <p>
    This app estimates your damage per second (DPS) from the character stats you type in, for every class in the class picker, and tells you which stat, artifact, companion or potential line
    would raise it the most.  It is an estimate, not the game itself: read the conventions and the known limitations below before trusting a small difference.
  </p>
);

export const HOW_TO_USE: HelpSection = {
  id: "help-how-to-use",
  title: "How to use it",
  body: (
    <>
      <h4>Quick start</h4>
      <ol>
        <li>
          <strong>Pick your class</strong> in the header.
        </li>
        <li>
          <strong>Pick a content type</strong> on the Calculator (Chapter Boss, Breakthrough, PvP, a dungeon, World Boss, Chapter Hunt) and add the chapter / stage when it asks.  Each content type keeps its own
          stats, so you can type your PvP stats once and come back to them.
        </li>
        <li>
          <strong>Type the values your in-game preset page shows</strong> (see "Which stats to type" below).  The result updates a moment after you stop typing.
        </li>
        <li>
          <strong>Read the result</strong>: the boss DPS and the normal-monster DPS, side by side where the content has both (Breakthrough, Hero Dungeon) and one figure in a boss fight, a pack fight or PvP; each skill's share of its own DPS and, when a companion is chosen, its share.  The Scored rotation below it says what following the plan buys over casting everything on cooldown.
        </li>
        <li>
          <strong>See what to improve next</strong> on Companions, Artifacts, Stat values, Cubes and Equipment compare, and keep your setup on Profiles.
        </li>
      </ol>
      <h4>The tabs</h4>
      <ul>
        <li>
          <strong>Calculator</strong> - the inputs and the result.  Like the content type's other values, its <strong>Equipped artifacts</strong> (up to 5 slots, one dropdown each, an artifact once) are set here and saved with the profile.
        </li>
        <li>
          <strong>Companions</strong> - set the level of each legendary companion you have (Not unlocked, 1-18).  Compares them (DPS it adds, rank).  The
          companion you actually use in a content type is chosen on the Calculator.
        </li>
        <li>
          <strong>Artifacts</strong> - one table with every artifact: set each artifact's star level (Not unlocked, 0-5; Legendary artifacts go up to 7) and, per artifact, up to three potential lines (rarity + stat; the third line only
          for Legendary artifacts) with the % DPS each line and the artifact's potential total would add.  Stars and lines are the same for every content type.  The artifacts you have <strong>equipped</strong> are
          chosen per content type in the <strong>Equipped artifacts</strong> section of the Calculator; in the table the rows equipped in the current content type carry an "equipped" marker.  Filter the table by
          name or show only unlocked / equipped artifacts.  Below it: what the equipped artifacts do in the calculation and the artifact ranking (% DPS gain if equipped).  "Not unlocked" counts as star 0 once the artifact is equipped.
        </li>
        <li>
          <strong>Stat values</strong> - how much of each stat you need for 1% more DPS.
        </li>
        <li>
          <strong>Cubes</strong> - enter the potential and bonus-potential lines of your equipment slots, Necklace 2 included (each line's stat list shows only what that piece can roll) and press Calculate: for each slot, how many cubes until rolling is expected to pay off, and whether it is
          worth rolling.  The numbers on your Calculator tab already contain the lines you wear, so a worn line is priced by what you would lose without it and a roll by what you would gain
          by swapping it in for the worn lines, both worked out on your whole character (a Critical Rate line past 100%, a Min Damage line above your Max Damage, a Summoning Time line that gives a 2nd stun
          and the like are worth what they really do).  Enter the lines you wear so they can be taken out.  Two numbers describe the lines you wear: <strong>Worth now</strong> is what they add on top of the same gear
          without them (a 5% Final Damage line reads 5%, two of them 10.25%), <strong>Loss if removed</strong> is what you would lose of today&apos;s DPS if they were taken out (a 5% Final Damage line = 4.76% of
          today&apos;s DPS; hover it for each line on its own).  The cubes CSV&apos;s <code>CurrentValue%</code> column is the Worth now number.  Choose the <strong>track to calculate</strong> next to the Calculate button -
          Potential (the default), Bonus Potential or Both: only that track is calculated, which is faster; rows of the other track that you calculated earlier for the same inputs stay in the table, dimmed and
          marked &quot;not recalculated&quot;.
        </li>
        <li>
          <strong>Equipment compare</strong> - type the lines of the equip you wear and the one you could swap to; shows which is better and by how much.  The stats on your Calculator tab
          contain the equip you wear: it is taken out and the new one put in on your whole character, so thresholds and caps count (Cooldown Decrease, Buff Duration and Summoning Time lines too).
        </li>
        <li>
          <strong>Profiles</strong> - save the current setup in this browser, load it later, or export it to a file and import it on another device.  Stats, companion levels, artifacts and the cube / equipment
          lines are all part of a profile.
        </li>
        <li>
          <strong>Help</strong> - this page.
        </li>
      </ul>
    </>
  ),
};

export const GLOSSARY: HelpSection = {
  id: "help-glossary",
  title: "Glossary",
  body: (
    <dl className="help-glossary help-fields">
      <div>
        <dt>DPS</dt>
        <dd>Your estimated damage per second over the fight in the selected content type.  Where the content has both a boss phase and a normal-monster phase (Breakthrough, Hero Dungeon) the Calculator shows the boss DPS and the normal-monster DPS separately: a cast among many normal monsters is worth far more damage than the same cast on the boss, so adding the two would say nothing.  In a boss fight, a pack fight or PvP there is one figure.</dd>
      </div>
      <div>
        <dt>% DPS (time-weighted)</dt>
        <dd>Every percentage outside those figures (a stat, an artifact, a cube line, an equip, a companion) is how much the boss DPS and the normal-monster DPS each grow, blended by the content&apos;s time weights (Breakthrough: derived from how far your current setup is from each goal, see below; Hero Dungeon: the Boss / Normal emphasis).  In a boss fight, a pack fight or PvP it is the growth of that one DPS.</dd>
      </div>
      <div>
        <dt>Goal weights (Breakthrough)</dt>
        <dd>
          A Chapter Breakthrough is cleared when every normal monster dies before it escapes and the boss dies.  The app asks the replay how much of the damage each goal needs your current setup
          (the plain rotation, before any placement) delivers - for example 90% for the pack and 75% for the boss - and weighs the two by what is still missing up to 120% of the goal (the extra
          20% is a margin for the calculator&apos;s own error): the goal further away counts more (90% / 75% gives 40% normal monsters and 60% boss), a goal that is met by 120% counts almost nothing.  There is
          nothing to enter.  Stages without replay data (below chapter 20, or a stage the tables lack) count both equally, and the notes under the result say so.  The weights are those of your
          setup as typed: every table (stat values, artifacts, cubes, equipment, companions) uses that same pair, they do not move while you compare.  Hero Dungeon still has its Boss / Normal emphasis.
        </dd>
      </div>
      <div>
        <dt>Content type</dt>
        <dd>The kind of fight you are calculating for (Chapter Boss, Breakthrough, PvP, a dungeon, World Boss, Chapter Hunt).  Each one keeps its own stats and its own equipped artifacts.</dd>
      </div>
      <div>
        <dt>Stat values</dt>
        <dd>What one more step of each stat is worth for your build: the % DPS it adds (time-weighted), and how many units of the stat give +1% DPS.</dd>
      </div>
      <div>
        <dt>pp</dt>
        <dd>Percentage point: going from 40% to 41% is +1 pp.</dd>
      </div>
      <div>
        <dt>Baked in</dt>
        <dd>An artifact whose bonus is already inside the numbers on your preset page.  Do not add it again; the calculator only shows what equipping it is worth.</dd>
      </div>
      <div>
        <dt>Cube</dt>
        <dd>The in-game item that rerolls the three lines of a Potential or Bonus Potential on one piece of equipment.</dd>
      </div>
      <div>
        <dt>EV (expected value)</dt>
        <dd>The average result over many tries.  On the Cubes tab: the average gain (in % DPS) after a number of cubes when you keep a roll only if it is better than what you have.</dd>
      </div>
      <div>
        <dt>Pity</dt>
        <dd>The count of cubes since the last rarity upgrade; at a fixed number (the cap) the next upgrade is guaranteed.  Potential and Bonus Potential have different caps.</dd>
      </div>
      <div>
        <dt>K, M, B, T, Qa, Qi</dt>
        <dd>Number suffixes: thousand, million, billion, trillion, quadrillion (Qa, 10^15) and quintillion (Qi, 10^18).  You can type them too: 12.5M means 12,500,000.</dd>
      </div>
    </dl>
  ),
};

export const WHICH_STATS_INTRO = (
  <>
    <p>
      Type the numbers shown <strong>on your in-game preset page</strong>, as they are after everything you wear and have unlocked, not the base values of a single item.  The calculator does not
      add anything for the artifacts listed as baked in (next section): they are already inside those numbers.
    </p>
    <p>Every field has a short hint under it; here are the hints for the class you have selected.  Numbers outside a field's allowed range are rejected with a message under the field.</p>
  </>
);

export const NO_SCHEMA_HINTS = <p className="note">Load a class (header) to see its field hints here.</p>;

export const CONVENTIONS: HelpSection = {
  id: "help-conventions",
  title: "How the numbers are calculated",
  body: (
    <>
      <h4>Artifacts and your typed stats</h4>
      <ul>
        <li>
          <strong>Stats you type already include every artifact you have equipped</strong>: the preset page shows the totals.  Do not subtract anything.  Equipping or unequipping an artifact in the Calculator
          changes nothing in the total, because the numbers you type are the truth.
        </li>
        <li>
          The artifact ranking is a <strong>what-if</strong>: for an artifact you wear it is what you would lose by removing it, for the others what you would gain by equipping it (its potential lines are
          counted too).
        </li>
        <li>
          <strong>p75 / p90 next to the % gain</strong> (Stat values and Artifacts tabs): the gain of an artifact that is a <em>dice roll per attack</em> (Silver Pendant, Peach Tree Herb Pouch) in a run with better luck than
          75% / 90% of runs.  The % gain itself is the mean over many runs and is what the ranking uses; a single run can differ a lot (Silver Pendant's stacks vary by roughly a quarter from run to run in a one-minute boss
          fight), so a lucky run of such an artifact can beat a steady one that the mean ranks above it.  Artifacts without a chance component show a dash: they give the same gain every run.  The p75 / p90 values come
          from simulating the dice on the same attacks the calculation uses and re-running the whole calculation at that run's effect.  The &quot;Order by&quot; buttons above the table sort by p75 or p90 instead of the mean.
        </li>
        <li>
          <strong>Five artifact slots</strong>: up to five artifacts can be equipped per content type.  Order does not matter, an artifact counts once, and nothing in an effect depends on which slot it sits in.
        </li>
        <li>
          <strong>Eight artifacts have no DPS effect here</strong> (Pig's Ribbon, Mushmom's Cap, Zakum's Stone Piece, Horntail's Scale, Pink Bean's Giant Rib, Lunar Dew, Ancient Text Piece, Arkarium Statue): their stat is
          not used by the calculator or their content (raids, Guild Conquest, Arkarium) is not covered.  They are listed greyed with the reason.
        </li>
      </ul>
      <h4>Boss and normal monsters, fight length</h4>
      <ul>
        <li>
          Content with both bosses and normal monsters (Breakthrough, Hero Dungeon) is a <strong>time-weighted blend</strong> of the boss and the normal-monster damage.  In Breakthrough the weights come from how far your setup is from each goal (nothing to enter); in Hero Dungeon "Boss/Normal Emphasis" sets how the time splits.
          The Stat values ranking blends the stats' <em>relative</em> gains by that same time weight, so a stat is not favoured just because normal-monster damage numbers are bigger.
        </li>
        <li>
          <strong>Cubes, Equipment compare and the Artifact potentials are long-term decisions</strong>, so they never weigh one side below 30%: when the weights derived from your goals are more extreme (say 8% boss / 92% pack),
          those three tabs blend with 30:70 instead and say so under their result.  A character that is very strong on one side is fixed by balancing its stats, not by rolling cubes.  The Stat values, the Artifacts ranking,
          Companions and the Cast Planner keep the derived weights (what to improve now).  Content with one side only (World Boss, the dungeons, Chapter Hunt, PvP) is never changed.
        </li>
        <li>
          <strong>Skill level lines are priced as if you had unlimited MP</strong> on the Cubes and Equipment compare tabs (they say so under their result when you entered a Total MP): a level that costs more MP than
          your pool can pay would otherwise make a good roll look bad.  An MP shortage is fixed with MP, not with gear.  The Stat values keep the MP-aware value of a level (what one more level is worth to you today);
          Max MP % lines and Attack Speed lines are priced with the MP they cost in both places.
        </li>
        <li>
          Chapter Hunt uses sustained damage (averaged over a long steady state). When a timed fight has a stun or KO window (a stunning companion, KO phases, Status Effect
          Damage) and a single target, the calculator switches to a <strong>second-by-second schedule</strong>: it casts your buffs and cooldown skills at the moments that pay most, and damage inside a stun or KO second is
          multiplied.
        </li>
        <li>
          Skill stuns (a companion's and your own) <strong>do not stun a boss</strong> in Chapter Boss, Weapon Dungeon, Enhancement Dungeon, World Boss and Hero Dungeon: those bosses are only stunned
          where the content itself does it (World Boss and Enhancement Dungeon knock-out windows).  In Chapter Breakthrough the boss can be stunned but has 40 resistance. Stuns are 53% shorter at zero ignore and 34% shorter at 20 ignore.
          From chapter 3 the Breakthrough boss spawns at 19 s and we assume it walks in for 1 s (an estimate): 20 s of normal monsters, then 19 s of boss through chapter 38 and 16.5 s from chapter 39. Stuns count from 20 s.
        </li>
      </ul>
      <h4>Companions</h4>
      <ul>
        <li>
          A companion is summoned for <strong>30 s x (1 + Summoning Time Increase %)</strong> with a <strong>90 s cooldown</strong>.  The calculator compares a few summon times starting at <strong>6 s</strong>. The calculator picks the summon time that pays most.
        </li>
        <li>
          We estimate a 0.3 s startup. In Timeline mode the companion keeps the attack speed you had at summon, including active Nimble Feet.
          Cooldown starts on activation. Animation length and other skills can delay the next cast. Average mode uses fixed intervals for most companions.
        </li>
        <li>
          <strong>Arwen's Glass Shoes</strong> gives +20% (star 0) up to +40% (star 5) Summoning Time while equipped; that is already part of the value you type.
        </li>
        <li>
          A companion uses your stats at the moment of the summon, scaled by its level multiplier; it does not benefit from skill levels, Basic Attack Target Increase, Buff Duration or cooldown decrease.
        </li>
      </ul>
      <h4>Reading the Stat values tab</h4>
      <ul>
        <li>
          <strong>Units per +1% DPS: lower is better.</strong>  It is how many units of that stat give +1% DPS, so a smaller number means each unit is worth more.  "n/a" means one step gives no gain at all.
        </li>
        <li>
          Units differ between stats (+1 flat INT is not +1 percentage point): multiply the units shown by their in-game cost per unit to compare upgrades.  One step is a marginal number measured at your current stats; the Cubes and Equipment compare tabs price whole lines by removing / replacing them on your whole character instead.
        </li>
        <li>
          The table fills in while it is calculated: each row appears as soon as it is ready (the slowest ones, such as Attack Speed and the skill levels, come last) and the bar shows how far it is.  If the connection drops or the calculation takes too long, the rows that arrived stay and "Try again" asks for the rest.
        </li>
      </ul>
    </>
  ),
};

/** Genuinely important assumptions (at most ~12), condensed from KNOWN_GAPS.md. */
export const LIMITATIONS: ReactNode[] = [
  <>
    <strong>MP and cast timing.</strong> Your DPS and equipment comparisons use individual casts (a timeline) in every fixed-length fight.
    The calculator estimates enemies in range and incoming hits. It assumes the first knockdown starts 24 seconds into World Boss and 21 seconds into Enhancement Dungeon. World Boss repeats it 35 seconds later if time allows.
    Enter your Total MP, the MP % of your equipment and your MP recovery per second. Total MP is required: until you type yours a typical placeholder is used and the result says so. Icy Soul Rock's crit damage bonuses follow your simulated MP. You start full and an MP potion (full restore, 12 s cooldown) is used
    by a fixed rule, the same for everybody: the first one when your MP falls to the level where your class stops doing its best damage (40% for the mages, whose Element Amplification needs 35%, and for Blaze Wizard; 70% with Icy Soul Rock; otherwise 10%, or the cost of your most expensive skill when that is more), every later one as soon as the 12 s cooldown is over.
    The MP sweet spot under the DPS figures is the Total MP after which more MP adds no DPS.
    Scored rotation shows the times used in your result as a COUNTDOWN, like the timer in the game (EXP Dungeon assumes all five bonus kills for a total of 42 seconds). It also says which skills can stay on full auto and which have to be set to manual: a skill whose cast the plan holds later, or puts in a set order, is cast by hand; the rest fire as soon as they are ready. The companion always casts by itself.
    Event times may precede projectile impacts. PvP is timed like the other fixed-length fights (one opponent, the PvP Fight Length you enter). Chapter Hunt averages a long steady state of the same rotation.
  </>,
  <>
    <strong>Some skill curves are assumptions.</strong>  Where the game tables give only a level-1 value, the growth shape is assumed.  Bishop's Divine Protection has only its level-1 value (25% Defense) and an assumed
    curve; a few Paladin, Buccaneer and Corsair skills (for example Greater Sea Serpent I's 430% line) also use assumed curve shapes.  Wind Archer's skill growth is an estimate (taken from the game's tables where they list it, otherwise assumed from the other classes) until it is checked in game.  Cooldowns, hit counts and ratios mostly come from the game's own tables.
  </>,
  <>
    <strong>Proc rules.</strong>  A chance proc rolls once per attack per enemy hit, not per damage line.  "When attacking, X% chance, 1 s cooldown" masteries use a steady-state rate with the combined cast rate of
    basic attacks and action-costing damage skills (summons and damage-over-time ticks do not trigger them).  Internal cooldowns of these procs are not shortened by Skill Cooldown Decrease.  A few Final Attack folds
    (Hero, Paladin, Dark Knight) still count per damage line rather than per attack.
  </>,
  <>
    <strong>Steady-state approximations.</strong>  Stack, resource and uptime mechanics (Buccaneer's Assault Mode and Serpent Scales, Hero's combo stacks, Marksman's Blink Bolt, Paladin's Vessel of Light) are
    averaged as duty cycles, not simulated exactly.  Marksman's Blink Bolt is probably a slight overestimate.
  </>,
  <>
    <strong>Skill damage masteries multiply.</strong>  A "+70%" skill mastery counts as x1.7 of that skill's damage and the basic-attack chain is summed first, then multiplied.  This was measured in game for FP-Mage;
    the other classes assume the same rule.
  </>,
  <>
    <strong>HP- and condition-based passives are not included</strong> (for example Buccaneer's Perseverance, Corsair's Fullmetal Jacket defense penetration mastery, Groggy Mastery's conditional Final Damage): assumed to
    be inside the stats you type.
  </>,
  <>
    <strong>Left out</strong>: Corsair's Swift Fire Weaken and the Siege Bomber / Broadside "Setup" masteries, Paladin's Divine Judgment +30% Basic Attack Damage buff, and Bowmaster's
    Hurricane attack-speed behaviour.  Corsair's Bombardment (level 118) is a large part of its DPS and is worth an in-game check.
  </>,
  <>
    <strong>Not yet checked in game</strong>: Ice / Lightning Mage's Elquines strike-interval mastery (level and value), Illusion Step at level 118 (Bowmaster / Marksman), and Hero's Puncture wound debuff.
  </>,
  <>
    <strong>Artifacts</strong>: all of them are listed and the equip effects of the live ones are counted.  The potential lines of the Artifacts table are a reference / what-if tool only: they never change the main
    result.  Artifacts that need their stat typed in (baked in) only show a what-if gain.
  </>,
  <>
    <strong>Companion and timeline simplifications</strong>: companions follow the kits provided by the community and the rules above; a stun on normal monsters gets no timing alignment, Candle / Chalice / Ring of Cycles
    stay at their fight averages and only Hexagon Necklace and Charm of the Undead are resolved second by second.
  </>,
  <>
    <strong>Stat values, Cubes and Equipment compare</strong> are available for the classes marked in the table above; the others show "not available for this class yet".
  </>,
  <>
    <strong>Game data moves.</strong>  The numbers follow the community data sources and the patch notes at the time of the last check; a patch can
    make a value stale.  Treat differences of a percent or two as noise.
  </>,
];

/** Shown only in builds where the optional accounts feature is configured (see lib/cloud/config.ts).  The id is linked from the sign-in privacy note. */
export const ACCOUNTS: HelpSection = {
  id: "help-accounts",
  title: "Accounts (sign in with Google)",
  body: (
    <>
      <p>
        Signing in is optional.  Without an account everything works as before and your profiles stay in this browser.  With a Google account your <strong>profiles</strong> (and two small settings: the
        theme and the last class you used) can follow you to other browsers and devices.
      </p>
      <h4>What is saved, and when</h4>
      <ul>
        <li>
          <strong>Saved</strong>: each profile you saved on the Profiles tab (the stats, artifacts, companion levels and cube / equipment lines it holds), its name and the time it was last changed; your theme and
          last class; and your Google account id and e-mail address (kept by Google sign-in).  Nothing else, and no analytics or advertising cookies.
        </li>
        <li>
          <strong>Save to account</strong> (account menu, or the Profiles tab) is the only thing that writes to the cloud: it copies just the profiles that changed since the last save, in one go.  Editing
          alone never uploads anything; changed profiles are marked with an <em>unsaved</em> cloud icon (and a dot on your avatar) and the browser warns before you close the tab with unsaved changes.
        </li>
        <li>
          <strong>Refresh from account</strong> reads your account again and merges it with this device.  The app also does this once when you sign in; it does not listen for changes in the background.
        </li>
        <li>
          <strong>First sign-in</strong> on a browser that already holds profiles asks whether to upload them (all, some or none).  Profiles you keep on this device only are marked <em>local only</em>.
        </li>
      </ul>
      <h4>Two devices, one profile</h4>
      <p>
        Profiles are matched by an id, and the <strong>newest edit wins</strong> (by the time of the last change, so keep your devices' clocks right).  When the same profile was changed on two devices, the version
        that lost is kept on this device under <em>Version history</em> (account menu) and a notice tells you; <em>Restore as new profile</em> puts it back.  A profile deleted on one device is deleted on the others
        at their next refresh (the cloud keeps a small marker for 30 days).
      </p>
      <h4>Limits</h4>
      <p>An account holds up to 50 profiles; a single profile must stay under about 180 KB (far more than a normal profile).  Profiles that do not fit are left out with a message, never dropped silently.</p>
      <h4>Privacy and deleting your data</h4>
      <ul>
        <li>
          Your data is stored in Google Firebase (Authentication and the Firestore database); security rules let only your own signed-in account read or write it.  The person running this site can, as an
          administrator of the Firebase project, technically see stored data: do not put anything in a profile name that you would not want them to see.
        </li>
        <li>
          <strong>Download all my data (JSON)</strong> (account menu) gives you everything stored for your account.
        </li>
        <li>
          <strong>Delete my account and data</strong> (account menu) asks you to type DELETE and to sign in with Google once more, then removes all your documents and the sign-in account.  Profiles that are on
          this device stay here as ordinary local profiles.
        </li>
        <li>
          <strong>Sign out</strong> lets you keep this browser's profiles or clear them.  The Google sign-in is remembered by your browser until you sign out.
        </li>
      </ul>
    </>
  ),
};

/** Where people reach the operator (no personal e-mail published); change it here and the footer / policy follow. */
export const CONTACT_URL = "https://github.com/yanivgoft/MapleStoryIdleOptimizer/issues";
export const PRIVACY_LAST_UPDATED = "2026-11-24";

/** Always shown (also without the accounts feature).  Linked from the footer and from the address `#privacy`. */
export const PRIVACY: HelpSection = {
  id: "help-privacy",
  title: "Privacy policy",
  body: (
    <>
      <p>
        <em>Last updated {PRIVACY_LAST_UPDATED}.</em>  This is a free, fan-made calculator for MapleStory Idle RPG, run by an individual.  It is not affiliated with or endorsed by Nexon.  Questions or
        requests about your data: open an issue at{" "}
        <a href={CONTACT_URL} target="_blank" rel="noreferrer">
          {CONTACT_URL}
        </a>
        .
      </p>
      <h4>Without an account</h4>
      <ul>
        <li>
          The stats and settings you type are kept <strong>in your browser</strong> (local storage: profiles, theme, last class).  They never leave your device unless you sign in and press Save to account.
        </li>
        <li>
          To calculate a result, the numbers you enter are sent to this site's calculation server (Google Cloud Run).  It computes the answer from them in memory and does not save them; it keeps recent
          answers in a short-lived memory cache (about 10 minutes) so that repeating a request is fast.  Like any web host, the hosting provider keeps standard request logs (such as IP address, time and
          address requested) under its own policy.  The server also uses your IP address, in memory only, to limit how many requests one visitor can make.
        </li>
        <li>
          Importing a file happens <strong>entirely in your browser</strong>: the file is read there and never uploaded.
        </li>
      </ul>
      <h4>With a Google account (optional)</h4>
      <ul>
        <li>
          <strong>Stored</strong>: your Google account id and e-mail address (kept by Google sign-in), the profiles you chose to save (their stats, artifacts, companion levels, cube and equipment lines, their names
          and last-changed times), and your theme and last-used class.  Your Google name and photo are displayed but not stored by this app.
        </li>
        <li>
          <strong>Where and who</strong>: Google Firebase (Authentication and Firestore).  Security rules allow only your own signed-in account to read or write your documents.  The person running this site can,
          as the administrator of the Firebase project, technically see stored data; it is not used for anything except providing the saved profiles, and it is never sold or shared.
        </li>
        <li>
          <strong>When</strong>: nothing is uploaded until you press <em>Save to account</em>.  Google processes your sign-in under{" "}
          <a href="https://policies.google.com/privacy" target="_blank" rel="noreferrer">
            Google's privacy policy
          </a>
          .
        </li>
      </ul>
      <h4>Cookies and tracking</h4>
      <p>
        No advertising, no analytics and no tracking cookies.  The browser storage used is functional only: your profiles and settings, and (if you sign in) the Google / Firebase sign-in session.
      </p>
      <h4>Your choices</h4>
      <ul>
        <li>
          <strong>Download all my data (JSON)</strong> and <strong>Delete my account and data</strong> are in the account menu; deletion removes your documents and your sign-in account.  Google may keep
          deleted data in its own systems for a limited time under its policies.
        </li>
        <li>
          <strong>Local data</strong>: clear this site's storage in your browser settings (or sign out and choose "clear this browser") to remove profiles kept on your device.
        </li>
        <li>
          Anything else (access, correction, deletion, questions): use the contact link above.
        </li>
      </ul>
      <p>This site is not directed at children.  If this policy changes, the date above changes with it.</p>
    </>
  ),
};
