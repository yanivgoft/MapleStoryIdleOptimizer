import { expect, test } from "vitest";
import { kits } from "./mana";
import { cooldown, simulate } from "./rotation";

const raid = { ...kits.night_lord.find(s => s.id === 94030)!, cost: 244 };
const basic = { ...kits.night_lord.find(s => s.id === 91010)!, cost: 22 };

test("release and cooldown start at activation, event on the cutoff is excluded", () => {
  expect(cooldown(10000, 10, 3)).toBe(6500);
  expect(cooldown(3000, 0, 3)).toBe(3000);
  const { casts } = simulate([basic, raid], 2000, 0);
  expect(casts.map(c => c.start)).toEqual([0, 1300]);
  expect(casts[0]).toMatchObject({ ready: 19000, events: [700] });
  expect(simulate([raid], 700, 0).casts[0].events).toEqual([]);
  expect(simulate([raid], 20000, 100).casts.map(c => c.start)).toEqual([0, 19000]);
  expect(simulate([raid], 20000, 100).casts[0].release).toBe(650);
});

test("shared cooldown, recovery while idle and fallback basic", () => {
  const budget = { capacity: 244, initial: 22, interval: 2000, restore: 244 };
  const r = simulate([raid, basic], 4000, 0, budget);
  expect(r.shortage).toEqual({ time: 0, id: 94030, missing: 222 });
  expect(r.casts.map(c => c.start)).toEqual([0, 2000]);
  expect(r.spent).toBe(266);
  expect(simulate([raid, {...raid, id: 1}], 19000, 0).casts).toHaveLength(1);
  expect(simulate([raid], 20000, 0, {...budget, restore: 0}).casts).toHaveLength(0);
});

test("channel counts individual events in the available time", () => {
  const storm = kits.bowmaster.find(s => s.id === 74020)!;
  expect(simulate([{ ...storm, cost: 0 }], 1000, 0).casts[0].events).toEqual([600, 800]);
});
