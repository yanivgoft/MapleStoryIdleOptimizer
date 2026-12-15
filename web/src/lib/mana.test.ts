import { expect, test } from "vitest";
import { allies, cost, effectiveLevel, kits } from "./mana";

test("all 16 kits use graph 20 except fixed costs and zero-cost supporters", () => {
  expect(Object.keys(kits)).toHaveLength(16);
  expect(Object.values(kits).flat()).toHaveLength(223);
  expect(Object.values(allies).flat()).toHaveLength(63);
  const find = (id: number) => kits.night_lord.find(s => s.id === id)!;
  expect([94030, 91010, 92030].map(id => cost(find(id), 50))).toEqual([244, 22, 10]);
  expect(cost(find(91010), 50, 25, 2)).toBe(22);
  expect(cost(find(94030), 50, 25, 2, 11)).toBe(15);
  expect(cost(find(94030), 1001)).toBe(cost(find(94030), 1000));
  expect(cost(find(94030), 1, -100, -1)).toBe(0);
  const alternate = kits.bowmaster.find(s => s.id === 74021)!;
  expect(effectiveLevel(alternate, {74020: 40}, {skill_lvl_4th: 7, skill_lvl_all: 3})).toBe(50);
});
