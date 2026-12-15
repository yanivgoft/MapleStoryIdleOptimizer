import { expect, test } from "vitest";
import { allies, kits } from "./mana";
import { canInterrupt, cooldown, simulate, summonSpeed } from "./rotation";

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

test("Blaze Wizard snapshots active Nimble Feet for the 39-2 rotation", () => {
  const opening = [{id: 9000, events: [0]}];
  const speed = summonSpeed(57.3, opening, 6000, 0);
  expect(speed).toBeCloseTo(66.57);
  expect(summonSpeed(57.3, [], 6000, 0)).toBe(57.3);
  expect(summonSpeed(57.3, opening, 15000, 0)).toBe(57.3);
  expect(summonSpeed(57.3, opening, 15000, 10)).toBeCloseTo(66.57);
  const kit = allies["Blaze Wizard"].filter(s => s.unlock <= 4)
    .map(s => ({...s, cost: 0, group: s.id, basic: !s.cd}));
  const hits = simulate(kit, 42140, speed, undefined, 6300).casts
    .filter(c => c.id === 815430).map(c => c.events[0]);
  expect(hits).toEqual([7020, 23460, 39540]);
});

test("one attack can spend the last MP while every other action is cooling down", () => {
  const r = simulate([raid], 90000, 0, {capacity: 244, initial: 244, restore: 0, interval: 1000});
  expect(r.casts).toHaveLength(1);
  expect(r.shortage?.time).toBe(19000);
  expect(summonSpeed(57.3, [{id: 9001, events: [0]}], 6000, 0)).toBeCloseTo(66.57);
});

test("a manual cancel requires permission and MP, and preserves the interrupted cooldown", () => {
  const teleport = {...kits.fp_mage.find(s => s.id === 51040)!, cost: 20};
  const use = {at: 500, action: teleport};
  const budget = {capacity: 264, initial: 264, restore: 0, interval: 1000};
  const result = simulate([raid], 20000, 0, budget, 0, use);
  expect(result.casts[0]).toMatchObject({interrupted: true, release: 500, events: [], ready: 19000});
  expect(result.casts[1].start).toBe(500);
  expect(result.spent).toBe(264);
  const poor = simulate([raid], 2000, 0, {...budget, initial: 244}, 0, use);
  expect(poor.manualUsed).toBe(false);
  expect(poor.casts[0].release).toBe(raid.duration);
  expect(canInterrupt(164030, false)).toBe(false);
  expect(canInterrupt(164030, true)).toBe(true);
  expect(canInterrupt(52030, true)).toBe(false);
  expect(canInterrupt(51040, false)).toBe(true);
});
