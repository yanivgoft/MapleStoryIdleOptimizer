import { expect, test } from "vitest";
import { allies, kits } from "./skillNames";

test("every scored cast has a readable name and one label per ID", () => {
  const names = new Map<number, string>();
  for (const rows of [...Object.values(kits), ...Object.values(allies)]) {
    for (const { id, name } of rows) {
      expect(name.trim(), String(id)).not.toBe("");
      expect(name, String(id)).not.toMatch(/^(?:skill\s*)?\d+$/i);
      if (names.has(id)) expect(name, String(id)).toBe(names.get(id));
      names.set(id, name);
    }
  }
});

test("companion casts use the corresponding player skill labels", () => {
  const playerNames = new Set(Object.values(kits).flat().map(s => s.name));
  for (const { id, name } of Object.values(allies).flat()) {
    expect(playerNames.has(name), `${id} ${name}`).toBe(true);
  }
});
