import {expect, test} from "vitest";
import {planCompanions, replayWorldBoss, type Replay} from "./companionPlans";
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

test("World Boss compares the same plans, keeps own ties and skips locked companions", async () => {
  const part = {rows: ["Bishop", "Hero", "Locked"].map((name, i) =>
    ({name, level: i === 2 ? 0 : i + 1, unlocked: i < 2, rank_position: null}))} as CompanionsPart;
  const replay = (total_dps: number): Replay => ({total_dps, summon_time_s: 40, potion: 70,
    companion_dps: 4, boss_dps: 4, normal_dps: 0, casts: [["Meteor", 14]]});
  const plan = await replayWorldBoss(part, 100, async (source, _, levels) => {
    expect(levels).toEqual({Bishop: 1, Hero: 2});
    return {Hero: replay(110), Bishop: replay(source === "Hero" ? 120 : 105)};
  });
  expect(plan.ranking).toEqual(["Bishop", "Hero"]);
  expect(plan.rows[0].dps_gain).toBe(20);
  expect(plan.rows[0].replay?.source).toBe("Hero");
  expect(plan.rows[1].replay?.source).toBe("Hero");
  expect(plan.rows[2].replay).toBeUndefined();
  expect(part.rows[0].rank_position).toBeNull();
  await expect(replayWorldBoss(part, 100, async () => ({}))).rejects.toThrow("Incomplete");
});
