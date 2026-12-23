// The Cooldown Decrease table shows the time-weighted growth (owner, 2026-12-23: the dollar blend of the boss and the normal-monster DPS is never shown); an answer cached before
// that day carries only the dollar blend and its relative numbers stand in.
import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { CdrPart } from "../lib/sensitivity";
import { CdrTable, shown } from "./SensitivitySections";

const strip = (h: string) => h.replace(/<!-- -->/g, "");
const part = (rows: CdrPart["rows"]): CdrPart => ({ baseline_total: 1000, current_cdr: 0.5, note: "", rows });

describe("CDR table", () => {
  it("shows pct_gain_weighted and step_gain_weighted_pct, not the dollar blend", () => {
    const html = strip(renderToString(<CdrTable part={part([
      { cdr: 0.5, total_dps: 1000, step_gain: 0, pct_gain: 0, pct_gain_weighted: 0, step_gain_weighted_pct: 0 },
      { cdr: 1, total_dps: 1430, step_gain: 430, pct_gain: 43, pct_gain_weighted: 34, step_gain_weighted_pct: 34 },
    ])} />));
    expect(html).toContain("+34.0%");
    expect(html).not.toContain("+43.0%");
  });
  it("falls back to the relative dollar numbers for an answer without the weighted ones", () => {
    expect(shown({ cdr: 1, total_dps: 1430, step_gain: 430, pct_gain: 43 }, 1000)).toEqual({ pct: 43, step: 43 });
    expect(shown({ cdr: 0.5, total_dps: 1000, step_gain: 0, pct_gain: 0 }, 1000)).toEqual({ pct: 0, step: null });
  });
});
