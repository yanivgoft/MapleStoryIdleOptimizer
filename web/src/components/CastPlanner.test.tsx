import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { CastPlanner } from "./CastPlanner";
import { dpsView, type DpsKind } from "../lib/dpsView";
import { asKind } from "../test/dpsVariants";
import { fixtureFor } from "../test/fixtures";

test("passive estimates distinguish wave hits from alternate target scenarios", () => {
  const timeline = {
    end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
    stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
    lava: {buff: 4, debuff: 8, shield: 60, shield_kind: "fixed" as const, shield_ms: 0, world: false},
    horn_window: [6000, 36000] as [number, number],
    watch_stacks: [[9000, 1], [12000, 2]] as [number, number][],
    icy_stacks: [[0, 0], [200, 2], [700, 1]] as [number, number][],
    periodic_hits: {IFRIT: [5000, 19000, 23000]},
    expected_procs: {METEOR_PROC: {normal: 6.5, boss: 3.25}},
  };
  function render(target: "breakthrough" | "boss" | "normal") {
    return renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40}
      timeline={{...timeline, proc_target: target}} />);
  }
  expect(render("boss")).toContain("2 active bonuses");
  expect(render("boss")).toContain("Peach cannot remove it");
  expect(render("boss")).toContain("Shield bonus excluded");
  const cycles = renderToStaticMarkup(<CastPlanner classId="hero" inputs={{}} duration={70}
    timeline={{...timeline, lava: {...timeline.lava, shield_durations_ms: [24000, 16700]}}} />);
  expect(cycles).toContain("24 s, 16.7 s");
  expect(cycles).not.toContain("Shield bonus excluded");
  expect(render("boss")).toContain("up to 2 stacks");
  expect(render("boss")).toContain("player bonus from 34 to 4 s left");   // (40 s countdown: 6 s and 36 s after the start)
  expect(render("boss")).toContain("1 active bonus");
  expect(render("breakthrough")).toContain("ifrit · 3 events · 2 on boss");
  expect(render("breakthrough")).toContain("6.50 before boss, 3.25 on boss");
  expect(render("boss")).not.toContain("6.50");
  expect(render("normal")).not.toContain("3.25");
});

test("without a scored rotation nothing is rendered (no separate planner any more)", () => {
  expect(renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} />)).not.toContain("MP and cast timing");
});

test("held casts are listed with their reason and no DPS figure", () => {
  const timeline = {
    end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
    stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
    placement: [{skill: 54030, name: "Meteor Shower", cast: 1, natural_ms: 3466, start_ms: 14783, impact_ms: 15083, reason: "Infinity stack",
      note: "Meteor Shower (cast 1) is held until 14.8 s (plain rotation: 3.5 s): Infinity stack"}],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={timeline} />);
  expect(html).toContain("Held casts");
  expect(html).toContain("Meteor Shower (cast 1) at 25.217 s left instead of 36.534 s left: Infinity stack");
  expect(html).not.toMatch(/\d\s*(k|M|B)?\s*DPS/);       // (no absolute DPS figure: only the word)
});

test("the PvP cast order is listed with the first cast times and no DPS figure", () => {
  const timeline = {
    end_ms: 15000, boss_ms: 0, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
    stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
    cast_order: [{skill: 53020, name: "Poison Mist", first_ms: 1300}, {skill: 54040, name: "Flame Haze", first_ms: 2000}, {skill: 52030, name: "Poison Breath", first_ms: 2700}],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={15} timeline={timeline} />);
  expect(html).toContain("Cast order");
  expect(html.indexOf("Poison Mist")).toBeLessThan(html.indexOf("Flame Haze"));
  expect(html).toContain("Flame Haze · first cast at 13 s left");      // (15 s duel: 2 s after the start)
  expect(html).not.toMatch(/\d\s*(k|M|B)?\s*DPS/);
});

test("outside a duel the cast order says it decides which skill is cast first when several are ready together", () => {
  const timeline = {
    end_ms: 25000, boss_ms: 0, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
    stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
    cast_order: [{skill: 54040, name: "Flame Haze", first_ms: 1300}, {skill: 53020, name: "Poison Mist", first_ms: 2000}],
  };
  const boss = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{content_type: "Enhancement Dungeon"}} duration={25} timeline={timeline} />);
  expect(boss).toContain("Cast order");
  expect(boss).toContain("When several skills are ready together the order");
  expect(boss).not.toContain("In a duel nothing waits");
  const duel = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{content_type: "PvP"}} duration={15} timeline={timeline} />);
  expect(duel).toContain("In a duel nothing waits");
});

test("times count down like the in-game timer, and the EXP Dungeon says it includes the extra time", () => {
  const timeline = {
    end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [[11000, 500]] as [number, number][], delayed_hits: [],
    stun_events: [["Companion", 23000, 2115, 1]] as [string, number, number, number][], down_windows: [[21, 25]] as [number, number][], expected_rows: [], basic_rate: 0,
    player_events: [[54030, 3500, [4600]], [54010, 100, [600]]] as [number, number, number[]][],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{content_type: "EXP Dungeon"}} duration={40} timeline={timeline} />);
  expect(html).toContain("Time left (s)");
  expect(html).toContain("counts down from 40 s");
  expect(html).toContain("Boss appears with 21 s left");
  expect(html).toContain("Knockdown 19–15 s left");
  expect(html).toContain("Companion at 17 s left");              // 23 s after the start
  expect(html).toContain("2.115 s after resistance");             // a LENGTH stays a length
  expect(html).toContain("29 s left (+500)");                     // the potion at 11 s
  expect(html).toContain("<td>36.5</td>");                        // Meteor Shower activated 3.5 s after the start
  expect(html).toContain("Time past (s)");                          // the same times read from the start of the fight, next to the countdown
  expect(html).toContain("<td>36.5</td><td>3.5</td><td>Player</td><th>Meteor Shower</th><td>35.4</td><td>4.6</td>");   // left / past: activation 3.5 s and its impact 4.6 s after the start
  expect(html).toContain("includes the 20 seconds gained from killing the 5 monsters that give extra time (4 s each)");
  const other = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{content_type: "Chapter Boss"}} duration={40} timeline={timeline} />);
  expect(other).not.toContain("seconds gained from killing");
});

test("auto or manual: held casts and a set order are manual, everything else the plan casts on time can stay on auto", () => {
  const events = [[52030, 1000, [1500]], [54030, 4000, [5000]], [53020, 6000, [6500]], [54010, 100, [600]]] as [number, number, number[]][];
  const timeline = {
    end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [], stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: events,
    placement: [{skill: 54030, name: "Meteor Shower", cast: 1, natural_ms: 3466, start_ms: 14783, impact_ms: 15083, reason: "Infinity stack", note: ""}],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={timeline} />);
  const earlier = {...timeline.placement[0], skill: 53020, name: "Poison Mist", start_ms: 8000};
  const sorted = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40}
    timeline={{...timeline, placement: [...timeline.placement, earlier]}} />);
  expect(sorted).toMatch(/Poison Mist · cast 1 at 32 s left.*Meteor Shower · cast 1 at 25.217 s left/s);
  expect(timeline.placement[0].skill).toBe(54030);
  expect(html).toContain("Auto or manual");
  expect(html).toContain("Meteor Shower · cast 1 at 25.217 s left");
  expect(html).toMatch(/Can stay on full auto: [^<]*Poison Breath/);
  expect(html).toMatch(/Can stay on full auto: [^<]*Poison Mist/);
  expect(html).not.toMatch(/Can stay on full auto: [^<]*Meteor Shower/);
  expect(html).not.toMatch(/Can stay on full auto: [^<]*(Energy Bolt|Flame Orb)/);             // the basic attack is not a skill to set
  const duel = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={15} timeline={{...timeline, placement: undefined, cast_order: [{skill: 53020, name: "Poison Mist", first_ms: 1300}]}} />);
  expect(duel).toContain("Poison Mist · number 1 in the order above");
  const none = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={{...timeline, placement: undefined}} />);
  expect(none).toContain("Nothing has to be cast by hand");
});

test("boss schedule explains when to take a debuff and when to dodge", () => {
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={22}
    timeline={{end_ms: 22000, boss_ms: 0, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
      stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
      music_box: {duration_ms: 35000, uptime: 14900 / 22000, replay: false, summon_ms: 8600, summon_selected: true, snapshot_bonus: 25},
      boss_contacts: [
        {at_ms: 6900, skill: 9100110, damage: true, states: ["Stun"], action: "take", proc: true},
        {at_ms: 15900, skill: 9100110, damage: true, states: ["Stun"], action: "avoid", proc: false},
      ]}} />);
  for (const text of ["summon at 13.4 s left", "snapshots +25.0%", "Take hit", "Dodge", "Damage, Stun", "67.7%", "Buff duration 35 s", "Triggers", "<td>15.1</td><td>6.9</td>", "<td>6.1</td><td>15.9</td>", "Time past (s)"]) {   // (22 s countdown: contacts 6.9 s and 15.9 s after the start)
    expect(html).toContain(text);
  }
});

test("Bishop shows the scored haste interval and successful MP checks", () => {
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40}
    timeline={{end_ms: 40000, boss_ms: 0, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
      stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
      bishop: {haste_ms: [6100, 36000], pulses: 14, boosts_ms: [8000, 12000], unlimited: false}}} />);
  expect(html).toContain("2 of 14 MP pulses");
  expect(html).toContain("from 33.9 to 4 s left");           // (40 s countdown: 6.1 s and 36 s after the start)
  expect(html).toContain("refreshed at 32, 28 s left");
});

test("rotation, manual settings and companions share English labels even with an older response", () => {
  const timeline = {
    end_ms: 40000, boss_ms: 0, mp_spent: 0, casts: {}, potions: [], delayed_hits: [], stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0,
    player_events: [[84020, 500, [1000]], [84021, 13000, [13500]]] as [number, number, number[]][],
    ally_impacts: [[801420, 1000]] as [number, number][],
    placement: [{skill: 84020, name: "Sniping", cast: 1, natural_ms: 0, start_ms: 500, impact_ms: 1000, reason: "", note: ""}],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="marksman" inputs={{companion_choice: "Hero"}} duration={40} timeline={timeline} />);
  expect(html).toContain("Snipe · cast 1");
  expect(html).not.toContain("Sniping");
  expect(html).not.toContain("Can stay on full auto: Snipe");
  expect(html.match(/<th>Snipe<\/th>/g)).toHaveLength(2);
  expect(html).toContain("<th>Flash Slash</th>");
});

test("an earlier summon can win outside Music Box", () => {
  const html = renderToStaticMarkup(<CastPlanner classId="night_lord" inputs={{}} duration={75}
    timeline={{end_ms: 75000, boss_ms: 0, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
      stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
      music_box: {duration_ms: 20000, uptime: 0.5, replay: false, summon_ms: 40000, summon_selected: true, snapshot_bonus: 0}}} />);
  expect(html).toContain("summon at 35 s left");
  expect(html).toContain("without a Music Box bonus");
  expect(html).not.toContain("snapshots +0.0%");
});

test("what following the plan buys: both branches in a blended fight, one number in a single-branch one, nothing without it", () => {
  const timeline = {
    end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
    stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
  };
  type Plan = {boss_pct: number | null; normal_pct: number | null};
  const view = (kind: DpsKind) => dpsView(asKind(fixtureFor("fp_mage").result, kind));
  const html = (kind?: DpsKind, plan: Plan | null = {boss_pct: 12.78, normal_pct: -1.513}) =>
    renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={{...timeline, plan_vs_plain: plan ?? undefined}} view={kind ? view(kind) : undefined} />);
  expect(html("blended")).toContain("Compared with casting everything on cooldown: Boss +12.8%, Normal monsters −1.51%.");
  expect(html("boss")).toContain("Compared with casting everything on cooldown: Boss +12.8%.");
  expect(html("boss")).not.toContain("Normal monsters");
  expect(html("pack")).toContain("Compared with casting everything on cooldown: Normal monsters −1.51%.");
  expect(html("pack")).not.toContain("Boss +");
  expect(html("duel")).toContain("Compared with casting everything on cooldown: PvP +12.8%.");
  expect(html(undefined)).toContain("Boss +12.8%, Normal monsters");          // (without a view both are told)
  expect(html("blended", {boss_pct: 3, normal_pct: null})).toContain("Boss +3.00%.");
  expect(html("blended", {boss_pct: 3, normal_pct: null})).not.toContain("Normal monsters");
  expect(html("blended", null)).not.toContain("Compared with casting everything on cooldown");   // no plan (Average mode, nothing held): no line
  expect(html("blended", {boss_pct: null, normal_pct: null})).not.toContain("Compared with casting everything on cooldown");
  expect(html("blended")).not.toMatch(/\d\s*(k|M|B)?\s*DPS/);
});

test("wave comparison counts useful damage and uses countdown times", () => {
  const outcome = {boss_fraction: 1, boss_death_ms: 25000, clear_ms: 25000,
    cleared: true, killed: 2, escaped: 0, normal_fraction: 1, boss_first_ms: 21000, boss_hits: {attack: 5, stun: 1, ally: 2, field: 0}};
  const timeline = {
    end_ms: 32000, boss_ms: 20000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
    stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
    rush_replay: {outcome, spawn_ms: 19000, escaped_slots: [], spawned: 2, killed: 2, killed_at_spawn: 1, escaped: 0, basic_hits: 3,
      removed_fraction: 1, deaths_ms: [8000, 19500], omitted: [],
      plus_one: {outcome, killed: 2, killed_at_spawn: 2, escaped: 0, basic_hits: 4, removed_fraction: 1},
      rows: [{key: "basic", name: "Flame Sweep", mean_targets: 1.5, hp_fraction: 1,
        useful_damage: 75, raw_damage: 100, area_known: true}]},
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={32} timeline={timeline} />);
  for (const text of ["Clear · 7 s left", "2 of 2", "13 s left", "12.5 s left", "Boss in range with 12 s left", "First hit on the boss with 11 s left", "First hit on the boss", "1 / 5 / 2", "Wave by wave", "+1 basic target", "1.50", "25.00%"])
    expect(html).toContain(text);
});
