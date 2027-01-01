import { expect, test } from "vitest";
import { fixtureFor } from "../test/fixtures";
import { overview, details } from "./presetReadings";
import { applyReviewed, review } from "./presetReview";
import { initialState, buildInputs } from "./schemaForm";

const line = (text: string, y: number) => ({ text, y });
const fp = fixtureFor("fp_mage");
const content = "Chapter Boss";
test("aligns wrapped captions and ignores overview attack and the cooldown percentage", () => {
  const hits = overview(
    [
      line("Attack (i)", 17),
      line("Buff Duration 0", 40),
      line("Increase", 56),
      line("Skill Cooldown", 80),
      line("Decrease", 96),
      line("Skill Cooldown Decrease", 120),
      line("All Skill Levels", 145),
    ],
    [line("532M 122K", 17), line("22.8%", 48), line("8%", 88), line("Osec", 120), line("55", 145)],
  );
  expect(hits).toEqual([
    { key: "buff_duration_increase_pct", value: 22.8 },
    { key: "skill_cooldown_decrease", value: 0 },
    { key: "skill_lvl_all", value: 55 },
  ]);
});
test("does not mistake comparison values, a missing percent or an invalid comma for a number", () => {
  for (const text of ["1,2%", "7% +2%", "95.5", "%", "1.1.1%"])
    expect(overview([line("Damage", 40)], [line(text, 40)])).toEqual([]);
});
test("checks flat and percent against the displayed total, including abbreviated attack", () => {
  const lines = [line("Attack", 20), line("| Current Stats", 180), line("Total : 532M 122K", 248)];
  const hits = details(lines, [line("1,467,512", 205), line(":36,160.2%", 222)]);
  expect(hits.map((h) => h.value)).toEqual([1467512, 36160.2]);
  expect(hits[0].warning).toBeUndefined();
  expect(details(lines, [line("1,467,512", 205), line("3,160.2%", 222)])[0].warning).toBeTruthy();
});
test("filters by class and content, merges duplicates and requires resolving a conflict", () => {
  const data = [
    [
      { key: "crit_rate", value: 201.4 },
      { key: "dex", value: 700 },
      { key: "normal_damage", value: 100 },
      { key: "flat_int", value: 82849 },
    ],
    [
      { key: "crit_rate", value: 201.4 },
      { key: "flat_int", value: 8284 },
    ],
  ];
  const rows = review(fp.schema, content, data);
  expect(rows.map((r) => [r.field.key, r.selected])).toEqual([
    ["crit_rate", true],
    ["flat_int", false],
  ]);
  const state = initialState(fp.schema, fp.defaults[content], content);
  const before = buildInputs(fp.schema, state);
  const after = applyReviewed(state, rows);
  expect(buildInputs(fp.schema, after)).toEqual({ ...before, crit_rate: 201.4 });
  expect(buildInputs(fp.schema, state)).toEqual(before);
  expect(review(fp.schema, "Breakthrough", data).some((r) => r.field.key === "normal_damage")).toBe(true);
});
test("does not save an out-of-range reading or apply it as zero", () => {
  const rows = review(fp.schema, content, [[{ key: "crit_rate", value: 9999 }]]);
  expect(rows[0].selected).toBe(false);
  const state = initialState(fp.schema, fp.defaults[content], content);
  expect(() => applyReviewed(state, [{ ...rows[0], selected: true }])).toThrow();
});
test("only classes that use a defense split receive its flat component", () => {
  const photo = details(
    [line("Defense", 18), line("Current Stats", 180), line("Total : 100,661", 238)],
    [line("45,548", 205), line("121%", 222)],
  );
  expect(review(fp.schema, "PvP", [photo])).toEqual([]);
  expect(review(fixtureFor("bishop").schema, content, [photo]).map((r) => r.text)).toEqual(["45548", "121"]);
});
