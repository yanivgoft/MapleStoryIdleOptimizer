import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { listProfiles, overwriteProfile, saveProfile } from "./profiles";
import { initialState } from "./schemaForm";
import { fixtureFor } from "../test/fixtures";
import type { FormState } from "../types";

const c = fixtureFor("fp_mage");
const base = (): FormState => initialState(c.schema, c.defaults["World Boss"], "World Boss");

describe("overwriteProfile", () => {
  beforeEach(() => {
    const data = new Map<string, string>();
    (globalThis as { localStorage?: unknown }).localStorage = { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v), removeItem: (k: string) => void data.delete(k) };
  });
  afterEach(() => delete (globalThis as { localStorage?: unknown }).localStorage);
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
