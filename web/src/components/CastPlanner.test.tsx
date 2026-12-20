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
    placement: [{skill: 54030, name: "Meteor", cast: 1, natural_ms: 3466, start_ms: 14783, impact_ms: 15083, reason: "Infinity stack",
      note: "Meteor (cast 1) is held until 14.8 s (plain rotation: 3.5 s): Infinity stack"}],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={timeline} />);
  expect(html).toContain("Held casts");
  expect(html).toContain("Meteor (cast 1) at 25.217 s left instead of 36.534 s left: Infinity stack");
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
  expect(html).toContain("<td>36.5</td>");                        // Meteor activated 3.5 s after the start
  expect(html).toContain("includes the 20 seconds gained from killing the 5 monsters that give extra time (4 s each)");
  const other = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{content_type: "Chapter Boss"}} duration={40} timeline={timeline} />);
  expect(other).not.toContain("seconds gained from killing");
});

test("auto or manual: held casts and a set order are manual, everything else the plan casts on time can stay on auto", () => {
  const events = [[52030, 1000, [1500]], [54030, 4000, [5000]], [53020, 6000, [6500]], [54010, 100, [600]]] as [number, number, number[]][];
  const timeline = {
    end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [], stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: events,
    placement: [{skill: 54030, name: "Meteor", cast: 1, natural_ms: 3466, start_ms: 14783, impact_ms: 15083, reason: "Infinity stack", note: ""}],
  };
  const html = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={timeline} />);
  expect(html).toContain("Auto or manual");
  expect(html).toContain("Meteor · cast 1 at 25.217 s left");
  expect(html).toMatch(/Can stay on full auto: [^<]*Poison Breath/);
  expect(html).toMatch(/Can stay on full auto: [^<]*Poison Mist/);
  expect(html).not.toMatch(/Can stay on full auto: [^<]*Meteor/);
  expect(html).not.toMatch(/Can stay on full auto: [^<]*(Energy Bolt|Flame Orb)/);             // the basic attack is not a skill to set
  const duel = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={15} timeline={{...timeline, placement: undefined, cast_order: [{skill: 53020, name: "Poison Mist", first_ms: 1300}]}} />);
  expect(duel).toContain("Poison Mist · number 1 in the order above");
  const none = renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={{...timeline, placement: undefined}} />);
  expect(none).toContain("Nothing has to be cast by hand");
});
