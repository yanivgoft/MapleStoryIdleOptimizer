import { describe, expect, it } from "vitest";
import { ALL } from "../test/fixtures";
import { asKind } from "../test/dpsVariants";
import { SKILL_LEVEL_NOTE, branchTotal, dpsView, figureLabel, longTermNote, ofBranch, rowShare, shareHeader, skillLevelNote, weightedGainPct } from "./dpsView";

const base = ALL[0].result;

describe("which DPS figures count", () => {
  it("a blended fight shows both, a boss fight / PvP duel the boss, a pack fight the normal monsters", () => {
    expect(dpsView(asKind(base, "blended"))).toMatchObject({ kind: "blended", shown: ["boss", "normal"] });
    expect(dpsView(asKind(base, "boss"))).toMatchObject({ kind: "boss", shown: ["boss"], weights: { boss: 1, normal: 0 } });
    expect(dpsView(asKind(base, "duel"))).toMatchObject({ kind: "duel", shown: ["boss"] });
    expect(dpsView(asKind(base, "pack"))).toMatchObject({ kind: "pack", shown: ["normal"], weights: { boss: 0, normal: 1 } });
  });
  it("any weight strictly between 0 and 1 is blended (the emphasis choices of Breakthrough / Hero Dungeon)", () => {
    for (const w of [0.3, 0.4, 0.5, 0.6, 0.7]) {
      const v = dpsView(asKind(base, "blended", w));
      expect(v.kind).toBe("blended");
      expect(v.weights.normal).toBe(w);
      expect(v.weights.boss + v.weights.normal).toBeCloseTo(1, 12);
    }
  });
  it("older answers without `weights` fall back to derived.normal_weight / monster_type", () => {
    const { weights: _w, ...old } = asKind(base, "blended", 0.7);
    void _w;
    expect(dpsView(old).kind).toBe("blended");
    const pvp = { ...old, derived: { ...old.derived, monster_type: "pvp", normal_weight: 0 } };
    expect(dpsView(pvp).kind).toBe("duel");
    expect(dpsView({ derived: {} }).kind).toBe("boss");
  });
  it("a PvP duel never blends, whatever the weight says", () => {
    const odd = { ...asKind(base, "duel"), weights: { boss: 0.5, normal: 0.5 } };
    expect(dpsView(odd).kind).toBe("duel");
    expect(dpsView(odd).weights).toEqual({ boss: 1, normal: 0 });
  });
});

describe("labels", () => {
  it("name the figure by what it is", () => {
    expect(figureLabel(dpsView(asKind(base, "boss")), "boss")).toBe("Boss DPS");
    expect(figureLabel(dpsView(asKind(base, "duel")), "boss")).toBe("PvP DPS");
    expect(figureLabel(dpsView(asKind(base, "pack")), "normal")).toBe("Normal monsters DPS");
  });
  it("two share columns in a blended fight, one otherwise", () => {
    expect(shareHeader(dpsView(asKind(base, "blended")), "boss")).toBe("Boss share");
    expect(shareHeader(dpsView(asKind(base, "blended")), "normal")).toBe("Normal share");
    for (const k of ["boss", "pack", "duel"] as const) expect(shareHeader(dpsView(asKind(base, k)), dpsView(asKind(base, k)).shown[0])).toBe("Share");
  });
});

describe("shares and gains", () => {
  const r = { boss_dps: 200, normal_dps: 1000 };
  it("a share is a part of its own branch's DPS", () => {
    expect(ofBranch(50, branchTotal(r, "boss"))).toBe(0.25);
    expect(ofBranch(50, branchTotal(r, "normal"))).toBe(0.05);
    expect(ofBranch(50, 0)).toBeNull();
  });
  it("the whole-fight share weights the branches by time", () => {
    const view = dpsView(asKind(base, "blended", 0.6));
    expect(rowShare(view, r, { boss: 100, normal: 100 })).toBeCloseTo(0.4 * 0.5 + 0.6 * 0.1, 12);
    expect(rowShare(dpsView(asKind(base, "boss")), r, { boss: 100, normal: 900 })).toBe(0.5);
    expect(rowShare(dpsView(asKind(base, "pack")), r, { boss: 100, normal: 900 })).toBe(0.9);
  });
  it("the gain is the time-weighted growth of the two branches, never the dollar blend", () => {
    const view = dpsView(asKind(base, "blended", 0.6));
    // boss +10 %, normal +50 %: 0.4 * 1.1 + 0.6 * 1.5 = 1.34 (the dollar blend would give (220 + 1500) / 1200 = +43 %)
    expect(weightedGainPct(view, { boss_dps: 220, normal_dps: 1500 }, r)).toBeCloseTo(34, 9);
    expect(weightedGainPct(dpsView(asKind(base, "boss")), { boss_dps: 220, normal_dps: 5 }, r)).toBeCloseTo(10, 9);
    expect(weightedGainPct(dpsView(asKind(base, "pack")), { boss_dps: 5, normal_dps: 1500 }, r)).toBeCloseTo(50, 9);
    expect(weightedGainPct(view, r, null)).toBeNull();
    expect(weightedGainPct(view, r, { boss_dps: 0, normal_dps: 10 })).toBeNull();
  });
});

describe("the long-term weight band note (Cubes, Equipment compare, Artifact potentials)", () => {
  const used = (derivedNormal: number, normal: number, clamped: boolean) => ({ boss: 1 - normal, normal, clamped, derived: { boss: 1 - derivedNormal, normal: derivedNormal }, band: [0.3, 0.7] as [number, number] });
  it("says what the weights were limited to and what they were derived as, in the owner's words", () => {
    expect(longTermNote(used(0.92, 0.7, true))).toBe("Boss / pack weights are limited to 30:70 for long-term gear decisions (derived: 8 / 92).");
    expect(longTermNote(used(0.02, 0.3, true))).toBe("Boss / pack weights are limited to 30:70 for long-term gear decisions (derived: 98 / 2).");
  });
  it("is silent when nothing was limited: inside the band, a single-branch content, an older answer", () => {
    expect(longTermNote(used(0.5, 0.5, false))).toBeNull();
    expect(longTermNote(used(0, 0, false))).toBeNull();
    expect(longTermNote(undefined)).toBeNull();
    expect(longTermNote(null)).toBeNull();
  });
  it("follows the band the answer names, and never says 'Total DPS'", () => {
    const w = { ...used(0.05, 0.2, true), band: [0.2, 0.8] as [number, number] };
    expect(longTermNote(w)).toContain("limited to 20:80");
    expect(longTermNote(used(0.9, 0.7, true))).not.toMatch(/total\s+dps/i);
  });
});

describe("skillLevelNote (the skill-level lines of Cubes / Equipment compare are priced as if the MP were unlimited, owner 2026-12-25)", () => {
  it("is said only when the answer says 'unlimited_mp', and never names a Total DPS", () => {
    expect(skillLevelNote("unlimited_mp")).toBe(SKILL_LEVEL_NOTE);
    expect(SKILL_LEVEL_NOTE).toBe("Skill level lines are priced as if you had unlimited MP: an MP shortage is fixed with MP, not with gear.");
    expect(skillLevelNote(undefined)).toBeNull();
    expect(skillLevelNote(null)).toBeNull();
    expect(skillLevelNote("something else")).toBeNull();
    expect(SKILL_LEVEL_NOTE).not.toMatch(/total\s+dps/i);
  });
});
