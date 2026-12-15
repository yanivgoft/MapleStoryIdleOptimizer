// Source skill → [base mm/s, lifetime ms, pulse ms]. These are movement
// parameters, not a guarantee of contact. Both 815440 variants move alike.
const motion: Record<number, [number, number, number]> = {
  43030: [1600, 10000, 2000], 44040: [1300, 6000, 500],
  54040: [1500, 1900, 100], 154020: [1200, 3000, 500],
  162030: [12000, 3000, 0], 804430: [1600, 10000, 2000],
  815440: [1200, 5000, 500], 816420: [12000, 3000, 0],
};

export function travel(id: number, gap: number) {
  if (!motion[id]) return undefined;
  const [speed, lifetime, pulse] = motion[id];
  const elapsed = Math.ceil(Math.max(0, gap) * 1000 / speed);
  return {speed, lifetime, pulse, elapsed: elapsed < lifetime ? elapsed : null};
}

// SkillOperationData.DistanceDelayMs by skill, in ms per 1000 mm.
// This is an extra delay on the affected operations, separate from motion.
const distanceRates = new Map<number, number>();
for (const [rate, ids] of [
  [40, [813410]],
  [50, [41010, 51010, 61010, 84010, 84020, 84021, 92010, 808410, 808440]],
  [60, [74020, 74021, 83010, 124040, 132020, 144020, 807440, 813420, 814440]],
  [70, [82010, 142020, 143020, 151010, 152010, 153010, 154010, 814420, 814430, 815410]],
  [80, [13020, 121010, 122020, 122040, 142010, 801430]],
  [100, [44010, 64020, 71010, 72020, 81010, 82020, 804410, 807420, 808420]],
  [130, [93020, 94020, 809430]],
] as const) {
  for (const id of ids) distanceRates.set(id, rate);
}

export function distanceDelay(id: number, gap: number) {
  const rate = distanceRates.get(id);
  if (rate === undefined) return undefined;
  return Math.trunc(Math.max(0, gap) * rate / 1000);
}
