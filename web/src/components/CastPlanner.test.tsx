import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { CastPlanner } from "./CastPlanner";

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
  expect(render("boss")).toContain("player bonus from 6 to 36 s");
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
    placement: [{skill: 54030, name: "Meteor", cast: 1, natural_ms: 3466, start_ms: 14783, impact_ms: 15083, reason: "Infinity stack",
      note: "Meteor (cast 1) is held until 14.8 s (plain rotation: 3.5 s): Infinity stack"}],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={timeline} />);
  expect(html).toContain("Held casts");
  expect(html).toContain("Meteor (cast 1) is held until 14.8 s (plain rotation: 3.5 s): Infinity stack");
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
  expect(html).toContain("Flame Haze · first cast at 2 s");
  expect(html).not.toMatch(/\d\s*(k|M|B)?\s*DPS/);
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
  for (const text of ["summon at 8.6 s", "snapshots +25.0%", "Take hit", "Dodge", "Damage, Stun", "67.7%", "Buff duration 35 s", "Triggers"]) {
    expect(html).toContain(text);
  }
});

test("Bishop shows the scored haste interval and successful MP checks", () => {
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40}
    timeline={{end_ms: 40000, boss_ms: 0, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
      stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
      bishop: {haste_ms: [6100, 36000], pulses: 14, boosts_ms: [8000, 12000], unlimited: false}}} />);
  expect(html).toContain("2 of 14 MP pulses");
  expect(html).toContain("from 6.1 to 36 s");
  expect(html).toContain("refreshed at 8, 12 s");
});
