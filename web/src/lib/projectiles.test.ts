import { expect, test } from "vitest";
import { distanceDelay, travel } from "./projectiles";

test("distance delays truncate fractional milliseconds and stay separate from flight", () => {
  expect(distanceDelay(124040, 2016)).toBe(120);
  expect(distanceDelay(124040, 2017)).toBe(121);
  expect(distanceDelay(814430, 2000)).toBe(140);
  expect(distanceDelay(94020, 0)).toBe(0);
  expect(distanceDelay(54040, 1000)).toBeUndefined();
  expect(travel(54040, 1000)?.elapsed).toBe(667);
  expect(distanceDelay(52030, 1000)).toBeUndefined();
});

test("base projectile motion is separate from direct attacks and delayed effects", () => {
  expect(travel(54040, 1500)?.elapsed).toBe(1000);
  expect(travel(54040, 3000)?.elapsed).toBeNull();
  expect(travel(815440, 1200)?.pulse).toBe(500);
  expect(travel(815430, 1200)).toBeUndefined();
  expect(travel(52030, 1200)).toBeUndefined();
});
