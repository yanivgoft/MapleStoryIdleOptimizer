// The track the Cubes tab calculates: Potential (default), Bonus Potential or Both.
import { describe, expect, it } from "vitest";
import { cubesFixture } from "../test/cubesFixture";
import { CUBE_TRACKS, DEFAULT_CUBE_TRACK, blankRow, gearKey, gearPayload, isConfigured, normalizeCubeTrack, rowsToCalculate, typesOfTrack, type CubesState } from "./cubes";

const meta = cubesFixture().meta;
const [first, second] = meta.potential_types as ["Potential", "Bonus Potential"];

const sheet = (): CubesState => {
  const out: CubesState = {};
  meta.slots.forEach((s, i) => {
    out[gearKey(s.key, first)] = { ...blankRow(), rarity: "epic" };
    if (i % 2 === 0) out[gearKey(s.key, second)] = { ...blankRow(), rarity: "unique", pity: 3 };
  });
  return out;
};

describe("track choice", () => {
  it("three options, 'Potential' first and the default; an unknown stored value is repaired to the default", () => {
    expect(CUBE_TRACKS.map((t) => t.label)).toEqual(["Potential", "Bonus Potential", "Both"]);
    expect(DEFAULT_CUBE_TRACK).toBe("Potential");
    for (const t of CUBE_TRACKS) expect(normalizeCubeTrack(t.id)).toBe(t.id);
    for (const junk of [undefined, null, "", "potential", "Bonus", 3, {}, ["both"], "BOTH"]) expect(normalizeCubeTrack(junk)).toBe("Potential");
  });
  it("typesOfTrack is data-driven from the meta: one type, or all of them", () => {
    expect(typesOfTrack("Potential", meta.potential_types)).toEqual([first]);
    expect(typesOfTrack("Bonus Potential", meta.potential_types)).toEqual([second]);
    expect(typesOfTrack("both", meta.potential_types)).toEqual(meta.potential_types);
    expect(typesOfTrack("Bonus Potential", [first])).toEqual([]);
  });
  it("rowsToCalculate: each track's configured rows, and Both is their union in sheet order (also with 'rows I left blank')", () => {
    const state = sheet();
    const key = (r: { slot: string; potential_type: string }) => gearKey(r.slot, r.potential_type);
    for (const includeBlank of [false, true]) {
      const a = rowsToCalculate(meta, state, includeBlank, first);
      const b = rowsToCalculate(meta, state, includeBlank, second);
      const both = rowsToCalculate(meta, state, includeBlank, "both");
      expect(a.every((r) => r.potential_type === first)).toBe(true);
      expect(b.every((r) => r.potential_type === second)).toBe(true);
      expect(new Set([...a, ...b].map(key))).toEqual(new Set(both.map(key)));
      expect(both).toHaveLength(a.length + b.length);
      expect(rowsToCalculate(meta, state, includeBlank)).toEqual(both);                          // (no track argument = every row, as before)
      const slotOrder = (rs: typeof both) => rs.map((r) => meta.slots.findIndex((s) => s.key === r.slot));
      expect([...slotOrder(both)].sort((x, y) => x - y)).toEqual(slotOrder(both));                   // sheet order
    }
    expect(rowsToCalculate(meta, state, true, first)).toHaveLength(meta.slots.length);
    expect(rowsToCalculate(meta, state, false, first)).toHaveLength(Object.keys(state).filter((k) => k.endsWith(`|${first}`)).length);
    expect(rowsToCalculate(meta, undefined, false, "both")).toEqual([]);
  });
  it("the request's `gear` still carries EVERY configured row whatever the track (the other rows' lines are cross-row baselines)", () => {
    const state = sheet();
    const payload = gearPayload(meta, state);
    expect(payload).toHaveLength(Object.values(state).filter(isConfigured).length);
    expect(new Set(payload.map((g) => g.potential_type))).toEqual(new Set(meta.potential_types));
  });
});
