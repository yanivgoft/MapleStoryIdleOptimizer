import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { WorldPeachPanel } from "./WorldPeachPanel";

test("compares conditional outcomes and isolates hypothetical Weakness timing", () => {
  const html = renderToStaticMarkup(<WorldPeachPanel saved={14100} world={{
    regular_only: 1000, remove_attack: 1020, remove_defense: 1050, expected: 1035,
    weakness_gain: 20, defense_gain: 30, defense_factor: .88,
    hex_step: 20, overlap_ms: [5000, 0], window_gains: [0, 20, 45, 30],
  }} />);
  expect(html).toContain("Remove Defence Up · scored (you reset until it lands)");
  expect(html).toContain("3.50%");
  expect(html).not.toMatch(/\d\s*(?:K|M|B|T|Qa|Qi)?\s+(?:player )?DPS\b/);
  expect(html).toContain("14.10 s");
  expect(html).toContain("2–7 s");
  expect(html).toContain("0 stacks → 5.00 s");
});
