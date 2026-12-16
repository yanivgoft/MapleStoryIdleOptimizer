import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { CastPlanner, Schedule } from "./CastPlanner";
import { kits } from "../lib/mana";

test("every class can render its MP and activation plan with a companion", () => {
  for (const classId of Object.keys(kits)) {
    const inputs = {level: 200, companion_choice: "Buccaneer", companion_level: 2};
    const html = renderToStaticMarkup(<Schedule classId={classId} inputs={inputs} duration={37} />);
    expect(html).toContain("MP needed");
    expect(html).toContain("Buccaneer");
    expect(html).not.toMatch(/NaN|>Infinity<\/td>|value="Infinity"/);
  }
});

test("passive estimates distinguish wave hits from alternate target scenarios", () => {
  const timeline = {
    end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [],
    stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
    periodic_hits: {IFRIT: [5000, 19000, 23000]},
    expected_procs: {METEOR_PROC: {normal: 6.5, boss: 3.25}},
  };
  function render(target: "breakthrough" | "boss" | "normal") {
    return renderToStaticMarkup(<CastPlanner classId="fp_mage" inputs={{}} duration={40}
      timeline={{...timeline, proc_target: target}} />);
  }
  expect(render("breakthrough")).toContain("ifrit · 3 events · 2 on boss");
  expect(render("breakthrough")).toContain("6.50 before boss, 3.25 on boss");
  expect(render("boss")).not.toContain("6.50");
  expect(render("normal")).not.toContain("3.25");
});
