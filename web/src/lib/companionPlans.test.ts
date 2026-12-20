import {expect, test} from "vitest";
import {planCompanions} from "./companionPlans";
import type {ComputeResult} from "../types";
import type {CompanionsPart} from "./sensitivity";

test("independent rotations include the neutral baseline and use phase weights", async () => {
  const part = {rows: ["Bishop", "Hero", "Locked"].map((name, i) =>
    ({name, level: i === 2 ? 0 : i + 1, unlocked: i < 2, rank_position: null}))} as CompanionsPart;
  const calls: string[] = [];
  const plan = await planCompanions(part, .25, async (name, level) => {
    calls.push(name + level);
    return {total_dps: 100, boss_dps: name === "Bishop" ? 120 : 100,
      normal_dps: name === "Hero" ? 140 : 100, companion: {summon_time_s: 14}} as ComputeResult;
  });
  expect(calls).toEqual(["None0", "Bishop1", "Hero2"]);
  expect(plan.ranking).toEqual(["Bishop", "Hero"]);
  expect(plan.rows[0].pct_gain).toBeCloseTo(115);
  expect(plan.rows[0].summon_time_s).toBe(14);
  expect(part.rows[0].rank_position).toBeNull();
});
