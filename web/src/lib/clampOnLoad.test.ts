import { describe, expect, it } from "vitest";
import { xlsxBytes } from "../test/xlsxFiles";
import { fixtureFor } from "../test/fixtures";
import { XlsxBook } from "./xlsx_read";
import { XLSX_MAP, importWorkbook } from "./importXlsx";
import { clampMessage, clampToMax, clampedValue } from "./clampOnLoad";
import { initialState, normalizeState } from "./schemaForm";
import { isProfile, withArtifacts } from "./profiles";

const { schema, defaults } = fixtureFor("hero");
const field = schema.fields.find((f) => f.key === "def_pen")!;

describe("Defense Penetration above its cap is clamped on load, with a message", () => {
  it("the schema cap is 99.9 and only def_pen is clamped", () => {
    expect(field.max).toBe(99.9);
    expect(clampedValue(field, 100)).toBe(99.9);
    expect(clampedValue(field, 99.9)).toBeNull();
    expect(clampedValue(field, 50)).toBeNull();
    expect(clampedValue(field, null)).toBeNull();
    expect(clampedValue(field, "100")).toBeNull();
    const crit = schema.fields.find((f) => f.key === "crit_rate")!;
    expect(clampedValue({ ...crit, max: 100 }, 500)).toBeNull();          // other fields keep the old "kept as typed + flagged"
    expect(clampMessage(field, 100, 99.9)).toBe("Defense Penetration was 100%, above the maximum of 99.9%; set to 99.9%.");
  });

  it("a saved profile with 100 loads as 99.9 (every content type) and says so", () => {
    let st = initialState(schema, defaults["Chapter Boss"], "Chapter Boss");
    const where = field.per_content ? "perContent" : "shared";
    if (where === "shared") st = { ...st, shared: { ...st.shared, def_pen: 100 } };
    else st = { ...st, perContent: { ...st.perContent, "Chapter Boss": { ...st.perContent["Chapter Boss"], def_pen: 100 }, "World Boss": { def_pen: 100 } } };
    const { state, notes } = clampToMax(schema, st);
    expect(notes.length).toBeGreaterThan(0);
    for (const n of notes) expect(n).toMatch(/Defense Penetration was 100%, above the maximum of 99\.9%; set to 99\.9%\./);
    const loaded = normalizeState(schema, st);
    const values = where === "shared" ? [loaded.shared.def_pen] : [loaded.perContent["Chapter Boss"].def_pen, loaded.perContent["World Boss"].def_pen];
    expect(values.every((v) => v === 99.9)).toBe(true);
    expect(state).not.toBe(st);
    expect(JSON.stringify(st)).toContain("100");                           // the input object itself is not mutated
  });

  it("a value inside the range is left alone (same object, no notes)", () => {
    const st = initialState(schema, defaults["Chapter Boss"], "Chapter Boss");
    const r = clampToMax(schema, st);
    expect(r.notes).toEqual([]);
    expect(r.state).toBe(st);
  });

  it("goes through the stored-profile reader: a profile JSON saved with 100 normalises to 99.9", () => {
    const base = initialState(schema, defaults["Chapter Boss"], "Chapter Boss");
    const key = field.per_content ? null : "shared";
    const state = key
      ? { ...base, shared: { ...base.shared, def_pen: 100 } }
      : { ...base, perContent: { ...base.perContent, "Chapter Boss": { ...base.perContent["Chapter Boss"], def_pen: 100 } } };
    const p = { id: "x", name: "old", savedAt: "2026-01-01", state };
    expect(isProfile(p)).toBe(true);
    const out = normalizeState(schema, withArtifacts(p).state);
    const v = key ? out.shared.def_pen : out.perContent["Chapter Boss"].def_pen;
    expect(v).toBe(99.9);
  });
});

describe("Excel import clamps Defense Penetration and warns", () => {
  it("hero workbook with 100 typed into Def Pen", () => {
    const book = XlsxBook.open(xlsxBytes("edge_hero.xlsx"), "edge_hero.xlsx");
    const m = XLSX_MAP.hero.inputs;
    const sheet = book.sheet(m.sheet)!;
    sheet.put(m.perContent.def_pen, m.firstCol, { value: 100, formula: false });          // the first content type's column (Chapter Boss)
    const r = importWorkbook(book, schema);
    expect(r.state.perContent["Chapter Boss"].def_pen).toBe(99.9);
    const w = r.warnings.find((x) => x.field === "def_pen");
    expect(w?.message).toMatch(/Defense Penetration: was 100%, above the maximum of 99\.9%; set to 99\.9%\./);
    expect(w?.where).toBe("C19");
  });
});
