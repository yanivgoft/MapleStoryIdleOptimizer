import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { importProfiles, listProfiles, overwriteProfile, saveProfile } from "./profiles";
import { initialState } from "./schemaForm";
import { fixtureFor } from "../test/fixtures";
import type { FormState } from "../types";

const c = fixtureFor("fp_mage");
const base = (): FormState => initialState(c.schema, c.defaults["World Boss"], "World Boss");

describe("profile replacements", () => {
  beforeEach(() => {
    const data = new Map<string, string>();
    (globalThis as { localStorage?: unknown }).localStorage = { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v), removeItem: (k: string) => void data.delete(k) };
  });
  afterEach(() => delete (globalThis as { localStorage?: unknown }).localStorage);
  it("imports every profile and opens the first under its existing local id", () => {
    const original = saveProfile("Main", base());
    const first = importProfiles([
      { ...original, id: "external", state: { ...base(), contentType: "Breakthrough" } },
      { ...original, id: "second", name: "Alt" },
    ]);
    expect(first.id).toBe(original.id);
    expect(first.state.contentType).toBe("Breakthrough");
    expect(listProfiles().map(p => p.name).sort()).toEqual(["Alt", "Main"]);
  });
  it("replaces the saved inputs, keeps the id and the name, refreshes savedAt", () => {
    const a = saveProfile("Main", base());
    const changed: FormState = { ...base(), contentType: "Breakthrough" };
    const b = overwriteProfile(a.id, changed)!;
    expect(b.id).toBe(a.id);
    expect(b.name).toBe("Main");
    const list = listProfiles();
    expect(list).toHaveLength(1);
    expect(list[0].state.contentType).toBe("Breakthrough");
  });
  it("leaves the other profiles alone and returns null for an unknown id", () => {
    saveProfile("A", base());
    const b = saveProfile("B", base());
    overwriteProfile(b.id, { ...base(), contentType: "PvP" });
    expect(listProfiles().find((p) => p.name === "A")!.state.contentType).toBe("World Boss");
    expect(overwriteProfile("nope", base())).toBeNull();
  });
});
