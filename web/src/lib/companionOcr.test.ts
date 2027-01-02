import { expect, it } from "vitest";
import { classify, roster } from "./companionOcr";
import schema from "../fixtures/fp_mage.schema.json";

it("uses the game's card positions independently of schema and rank order", () => {
  expect([...roster].sort()).toEqual([...schema.companions].sort());
  expect([roster[0], roster[3], roster[6], roster[12], roster[15]]).toEqual([
    "Hero",
    "IL Mage",
    "Bow Master",
    "Night Walker",
    "Dawn Warrior",
  ]);
});
it("skips weak, ambiguous and uncertain tens digits", () => {
  const scores = Array(18).fill(0);
  scores[2] = 0.31;
  expect(classify(scores, 10)).toBeNull();
  scores[2] = 0.6;
  scores[12] = 0.59;
  expect(classify(scores, 10)).toBe(3);
  expect(classify(scores, 110)).toBe(13);
  expect(classify(scores, 88)).toBeNull();
  scores[7] = 0.59;
  expect(classify(scores, 10)).toBeNull();
});
