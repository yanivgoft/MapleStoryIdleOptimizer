import { expect, test } from "vitest";
import { travel } from "./projectiles";

test("base projectile motion is separate from direct attacks and delayed effects", () => {
  expect(travel(54040, 1500)?.elapsed).toBe(1000);
  expect(travel(54040, 3000)?.elapsed).toBeNull();
  expect(travel(815440, 1200)?.pulse).toBe(500);
  expect(travel(815430, 1200)).toBeUndefined();
  expect(travel(52030, 1200)).toBeUndefined();
});
