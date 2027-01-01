import { expect, test } from "vitest";
import { fixtureFor } from "../test/fixtures";
import { overview, details, needsDecimalCheck, recoverDecimal } from "./presetReadings";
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

test("hidden zero suggestions require section evidence and explicit confirmation", () => {
  const damage = [
    { key: "def_pen", value: 40 },
    { key: "min_damage", value: 200 },
  ];
  const skills = ["2nd", "3rd", "4th", "all"].map((t) => ({ key: "skill_lvl_" + t, value: 5 }));
  const rows = review(fp.schema, content, [damage, skills]);
  const hidden = rows.filter((r) => r.warning);
  expect(hidden.map((r) => r.field.key)).toEqual(["status_effect_damage", "skill_lvl_1st"]);
  expect(hidden.every((r) => !r.selected && r.text === "0")).toBe(true);
  const initial = initialState(fp.schema, fp.defaults[content], content);
  const previous = applyReviewed(
    initial,
    hidden.map((r) => ({ ...r, selected: true, text: "9" })),
  );
  expect(applyReviewed(previous, hidden)).toBe(previous);
  const confirmed = applyReviewed(
    previous,
    hidden.map((r) => ({ ...r, selected: true })),
  );
  expect(buildInputs(fp.schema, confirmed)).toMatchObject({ status_effect_damage: 0, skill_lvl_1st: 0 });
  const actual = review(fp.schema, content, [skills, [{ key: "skill_lvl_1st", value: 12 }]]);
  expect(actual.find((r) => r.field.key === "skill_lvl_1st")).toMatchObject({ text: "12", selected: true });
});

test("checks whole percentages, seconds and MP recovery even when in range", () => {
  for (const s of ["431%", "35%", "43%", "05%", "36,1602%", "15sec"]) expect(needsDecimalCheck(s)).toBe(true);
  for (const s of ["43.1%", "5", "76", "35.8sec", "1,468,764", "0%"]) expect(needsDecimalCheck(s)).toBe(false);
  expect(needsDecimalCheck("15", true)).toBe(true);
});
test("requires two matching decimal reads with identical digits and unit", () => {
  for (const [s, d] of [
    ["431%", "43.1%"],
    ["43%", "4.3%"],
    ["05%", "0.5%"],
    ["36,1602%", "36,160.2%"],
    ["15sec", "1.5sec"],
    ["25", "2.5"],
  ]) {
    expect(recoverDecimal(s, [d, d])).toEqual({ text: d });
  }
  expect(recoverDecimal("35%", ["35%", "35 %"])).toEqual({ text: "35%" });
  for (const retries of [["43.1%"], ["43.1%", "431%"], ["43.7%", "43.7%"], ["43.1", "43.1"]]) {
    expect(recoverDecimal("431%", retries)).toMatchObject({ text: "431%", warning: expect.any(String) });
  }
});
