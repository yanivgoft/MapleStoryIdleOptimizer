import { it, expect } from "vitest";
import { equipmentLine, equipmentDraft } from "./equipmentReadings";
import meta from "../fixtures/fp_mage.cubes_meta.json";
const stats = meta.equipment.stats;
it("distinguishes attack, percentages, skill tiers, flat and percent MP", () => {
  const draft = equipmentDraft(
    [
      "Attack 20,826",
      "Max HP 10,345",
      "Main Stat 503",
      "Attack Speed +5.4%",
      "4th Job Skill Lv. 4",
      "All Skill Levels 2",
      "Max MP 12.1%",
    ],
    stats,
  );
  expect(draft.side.attack).toBe(20826);
  expect(draft.side.lines.map((x) => x.stat)).toEqual([
    "Main Stat (flat)",
    "Attack Speed %",
    "Skill Level Bonus — 4th Job",
    "Skill Level Bonus — All Skills",
    "Max MP %",
  ]);
  expect(draft.skipped).toEqual(["Max HP 10,345"]);
  expect(equipmentLine("Max MP 1,005")).toEqual({ stat: "Max MP (flat)", value: 1005 });
  expect(equipmentLine("Skill Cooldown Decrease 1.5 sec")?.value).toBe(1.5);
});
it("rejects ambiguous numbers, percent mismatches and comparison amounts", () => {
  for (const text of [
    "Attack 1,23",
    "Attack 4%",
    "Attack 500 +200",
    "Critical Rate 42",
    "Damage 3% 15%",
    "Damage -7%",
    "Attack Speed 2% (+3%)",
    "Attack Speed 4.2.1%",
    "4th Job Skill Lv. 1.4",
  ])
    expect(equipmentLine(text), text).toBeNull();
});
it("preserves repeated lines and reports overflow", () => {
  const draft = equipmentDraft(["Attack 100", "Attack 50", ...Array(5).fill("Boss Monster Damage 5%")], stats);
  expect(draft.count).toBe(6);
  expect(draft.side.lines[0]).toEqual({ stat: "Attack (flat)", value: 50 });
  expect(draft.skipped).toEqual(["Boss Monster Damage 5%"]);
});
