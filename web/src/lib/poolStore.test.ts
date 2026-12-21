import { describe, expect, it } from "vitest";
import { POOL_MAX_PARTS, PoolStore, TAB_EXTRA_KEYS, characterInputs, characterKey, stableJson } from "./poolStore";

const INPUTS = { level: 122, flat_attack: 5, total_mp: 12000, artifacts: [{ key: "a", star: 5 }], typed_includes_artifacts: true };
const HEADER = { class_id: "fp_mage", content_type: "Chapter Boss", baseline_total: 100, baseline_boss_total: 100, baseline_normal_total: 0, normal_weight: 0, semantics: "workbook" };

describe("character key", () => {
  it("ignores the extras other tabs add and the order of the keys, but not a real input change or Max MP % lines", () => {
    const k = characterKey("fp_mage", INPUTS);
    const extras = { artifact_stars: { a: 3 }, artifact_lines: { a: { lines: [] } }, companion_levels: { x: 1 }, companion_potential_lines_pct: 4 };
    expect(characterKey("fp_mage", { ...INPUTS, ...extras })).toBe(k);
    expect(characterKey("fp_mage", Object.fromEntries(Object.entries(INPUTS).reverse()))).toBe(k);
    expect(characterKey("fp_mage", { ...INPUTS, flat_attack: 6 })).not.toBe(k);
    expect(characterKey("fp_mage", { ...INPUTS, mp_pct_potentials: 12 })).not.toBe(k); // moves the two MP rows of the stat values
    expect(characterKey("hero", INPUTS)).not.toBe(k);
    expect(Object.keys(characterInputs({ ...INPUTS, ...extras }))).toEqual(Object.keys(INPUTS));
    expect(TAB_EXTRA_KEYS).toEqual(["artifact_stars", "artifact_lines", "companion_levels", "companion_potential_lines_pct"]);
  });
  it("stableJson sorts keys at every depth and drops undefined", () => {
    expect(stableJson({ b: 1, a: { d: [3, { y: 1, x: 2 }], c: undefined } })).toBe('{"a":{"d":[3,{"x":2,"y":1}]},"b":1}');
  });
});

describe("shared parts", () => {
  it("the stats part is shared by every tab of the same character; other parts only by identical inputs", () => {
    const pool = new PoolStore();
    const stats = { rows: [1] };
    pool.putPart("fp_mage", { ...INPUTS, artifact_stars: { a: 5 } }, "stats", HEADER, stats);
    expect(pool.getPart("fp_mage", INPUTS, "stats")?.data).toBe(stats); // the Equipment tab's inputs (no extras)
    expect(pool.getPart("fp_mage", { ...INPUTS, companion_levels: { x: 1 } }, "stats")?.data).toBe(stats);
    expect(pool.getPart("fp_mage", { ...INPUTS, flat_attack: 9 }, "stats")).toBeNull();
    const arts = { rows: [2] };
    pool.putPart("fp_mage", { ...INPUTS, artifact_stars: { a: 5 } }, "artifacts", HEADER, arts);
    expect(pool.getPart("fp_mage", { ...INPUTS, artifact_stars: { a: 5 } }, "artifacts")?.data).toBe(arts);
    expect(pool.getPart("fp_mage", { ...INPUTS, artifact_stars: { a: 4 } }, "artifacts")).toBeNull(); // the ranking depends on the stars
    expect(pool.getPart("fp_mage", INPUTS, "artifacts")).toBeNull();
    expect(pool.hits).toBe(3);
  });
  it("keeps the header of the result a part came from, never the other parts", () => {
    const pool = new PoolStore();
    pool.putPart("fp_mage", INPUTS, "stats", { ...HEADER, artifacts: { rows: [] } } as never, { rows: [] });
    expect(pool.getPart("fp_mage", INPUTS, "stats")?.header).toEqual(HEADER);
  });
  it("is bounded and drops the least recently used part", () => {
    const pool = new PoolStore();
    for (let i = 0; i < POOL_MAX_PARTS + 3; i++) pool.putPart("fp_mage", { ...INPUTS, flat_attack: i }, "stats", HEADER, i);
    expect(pool.getPart("fp_mage", { ...INPUTS, flat_attack: 0 }, "stats")).toBeNull();
    expect(pool.getPart("fp_mage", { ...INPUTS, flat_attack: POOL_MAX_PARTS + 2 }, "stats")?.data).toBe(POOL_MAX_PARTS + 2);
    pool.getPart("fp_mage", { ...INPUTS, flat_attack: 3 }, "stats"); // touched: survives the next eviction
    pool.putPart("fp_mage", { ...INPUTS, flat_attack: 999 }, "stats", HEADER, 0);
    expect(pool.getPart("fp_mage", { ...INPUTS, flat_attack: 3 }, "stats")).not.toBeNull();
    expect(pool.getPart("fp_mage", { ...INPUTS, flat_attack: 4 }, "stats")).toBeNull();
  });
  it("putResult stores every part of a plain answer", () => {
    const pool = new PoolStore();
    pool.putResult("fp_mage", INPUTS, { ...HEADER, stats: { rows: [] }, artifacts: { rows: [] } } as never, ["stats", "artifacts", "cdr"]);
    expect(pool.getPart("fp_mage", INPUTS, "stats")).not.toBeNull();
    expect(pool.getPart("fp_mage", INPUTS, "cdr")).toBeNull();
  });
});

describe("server hint", () => {
  it("is handed back for the character it was issued for, not for another one", () => {
    const pool = new PoolStore();
    const hint = { sig: "x" };
    pool.rememberHint("fp_mage", { ...INPUTS, artifact_stars: {} }, hint);
    expect(pool.hintFor("fp_mage", INPUTS)).toBe(hint);
    expect(pool.hintFor("fp_mage", { ...INPUTS, flat_attack: 6 })).toBeUndefined();
    expect(pool.hintFor("hero", INPUTS)).toBeUndefined();
    pool.rememberHint("fp_mage", INPUTS, null); // nothing to remember
    expect(pool.hintFor("fp_mage", INPUTS)).toBe(hint);
    pool.clear();
    expect(pool.hintFor("fp_mage", INPUTS)).toBeUndefined();
  });
});
