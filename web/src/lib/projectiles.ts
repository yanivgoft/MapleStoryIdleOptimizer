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
