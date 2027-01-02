import { it, expect } from "vitest";
import { artifactReading, gearReading, sameArtifact } from "./slotReadings";
import fixture from "../fixtures/fp_mage.cubes_meta.json";
import type { CubesMeta } from "./cubes";
const meta = fixture as unknown as CubesMeta;
it("keeps flat and percent stats distinct, including a wrapped label and a split pity denominator", () => {
  const raw = {
    rarity: "Legendary",
    pity: "40/7/14",
    lines: ["Companion Summoning Duration Increase 12%", "INT 600", "INT 400"],
  };
  const row = gearReading(meta, "boots", "Bonus Potential", raw);
  expect(row?.pity).toBe(40);
  expect(row?.lines.map((l) => l.stat)).toEqual(["Companion Summoning Time Increase %", "Int", "Int"]);
  expect(gearReading(meta, "head", "Bonus Potential", raw)).toBeNull();
  expect(gearReading(meta, "boots", "Bonus Potential", { ...raw, pity: "40/14" })).toBeNull();
});
it("rejects a dropped decimal and retains repeated rolls", () => {
  const raw = { rarity: "Epic", pity: "68/150", lines: ["Min Damage Multiplier 8%", "INT 6%", "INT 4.5%"] };
  expect(gearReading(meta, "head", "Bonus Potential", raw)?.lines.map((l) => l.value)).toEqual([8, 6, 4.5]);
  raw.lines[2] = "INT 45%";
  expect(gearReading(meta, "head", "Bonus Potential", raw)).toBeNull();
});
it("uses the exact artifact value for rarity and checks the title", () => {
  const t = meta.artifact_potentials;
  expect(sameArtifact("Hexagon Necklace", "Hexagon Necklace i")).toBe(true);
  expect(sameArtifact("Chalice", "Hexagon Necklace i")).toBe(false);
  expect(artifactReading(t, "Main Stat 10%")?.rarity).toBe("Mystic");
  expect(artifactReading(t, "Critical Rate 7%")?.rarity).toBe("Legendary");
  expect(artifactReading(t, "Defense Penetration 10%")?.rarity).toBe("Mystic");
  expect(artifactReading(t, "Critical Rate 70%")).toBeNull();
});
