// The Cubes tab's track choice is saved with the profile like the cube gear: export / import, load, draft, repair.
import { describe, expect, it } from "vitest";
import { exportJson, parseImport, withArtifacts } from "./profiles";
import { initialState, normalizeState } from "./schemaForm";
import { fixtureFor } from "../test/fixtures";
import { CUBE_TRACKS, type CubeTrack } from "./cubes";
import type { FormState, Profile } from "../types";

const c = fixtureFor("fp_mage");
const base = (): FormState => initialState(c.schema, c.defaults["World Boss"], "World Boss");
const profile = (state: FormState): Profile => ({ id: "p1", name: "mine", savedAt: "2026-12-22T00:00:00Z", state });

describe("cubeTrack travels with the profile", () => {
  it("export -> import round-trips every option", () => {
    for (const t of CUBE_TRACKS) {
      const back = parseImport(exportJson([profile({ ...base(), cubeTrack: t.id })]))[0].state;
      expect(back.cubeTrack).toBe(t.id);
    }
  });
  it("loading a profile into the form keeps it", () => {
    for (const t of CUBE_TRACKS) expect(normalizeState(c.schema, withArtifacts(profile({ ...base(), cubeTrack: t.id })).state).cubeTrack).toBe(t.id);
  });
  it("profiles saved before the choice existed have none (the tab then uses Potential)", () => {
    expect(withArtifacts(profile(base())).state.cubeTrack).toBeUndefined();
    expect(parseImport(exportJson([profile(base())]))[0].state.cubeTrack).toBeUndefined();
  });
  it("an unknown stored value is repaired to Potential", () => {
    for (const junk of ["potential", "Bonus", 3, null, {}, ["both"], ""]) {
      const s = withArtifacts(profile({ ...base(), cubeTrack: junk as unknown as CubeTrack })).state;
      expect(s.cubeTrack, JSON.stringify(junk)).toBe("Potential");
    }
  });
});
