// The two numbers of a cube row ("worth now" = current_value_pct, "loss if removed" = row_loss_pct / line_loss_pct): formatting, the per-line hover text, and that they never touch the ranking.
import { describe, expect, it } from "vitest";
import { cubesFixture } from "../test/cubesFixture";
import { LOSS_IF_REMOVED_TEXT, WORTH_NOW_TEXT, evPctAt, formatLossPct, lineLossText, rankRows, type CubeRow } from "./cubes";

const fx = cubesFixture();
const meta = fx.meta;
const rows = fx.cubes.result.rows;

describe("loss if removed: text", () => {
  it("formatLossPct is an unsigned percentage with the digits of the other cube percentages; a row without the number reads a dash", () => {
    expect(formatLossPct(4.7619)).toBe("4.76%");
    expect(formatLossPct(12.34)).toBe("12.3%");
    expect(formatLossPct(0.5)).toBe("0.500%");
    expect(formatLossPct(0)).toBe("0%");
    expect(formatLossPct(undefined)).toBe("–");
    expect(formatLossPct(null)).toBe("–");
    expect(formatLossPct(Number.NaN)).toBe("–");
  });
  it("lineLossText lists each held line with its own loss, only in % (no DPS amounts); rows without per-line numbers give nothing", () => {
    const r = { ...rows[0], lines: [["Final Damage %", 5], ["(none)", 0], ["Damage %", 12]] as [string, number][], line_loss_pct: [4.7619, null, 1.2] };
    const t = lineLossText(r as CubeRow);
    expect(t).toContain("Final Damage % 5: 4.76%");
    expect(t).toContain("Damage % 12: 1.20%");
    expect(t).not.toContain("(none)");
    expect(t).toContain("of today's DPS");
    expect(lineLossText({ ...r, line_loss_pct: undefined } as CubeRow)).toBe("");
    expect(lineLossText({ ...r, line_loss_pct: [null, null, null] } as CubeRow)).toBe("");
  });
  it("the two tooltips say what the numbers are", () => {
    expect(WORTH_NOW_TEXT).toMatch(/^Current value: what these lines add on top of the same gear without them/);
    expect(LOSS_IF_REMOVED_TEXT).toMatch(/^Loss if removed: what you lose of today's DPS if these lines were taken out/);
    expect(WORTH_NOW_TEXT).toContain("5% Final Damage line reads 5%");
    expect(LOSS_IF_REMOVED_TEXT).toContain("4.76%");
  });
});

describe("the new fields never change the ranking", () => {
  it("rankRows gives the same order whatever `current_value_pct`, `row_loss_pct` and `line_loss_pct` say (the EV curves rank the rows)", () => {
    const stripped = rows.map(({ row_loss_pct: _a, line_loss_pct: _b, ...r }) => ({ ...r, current_value_pct: 0 }) as CubeRow);
    const twisted = rows.map((r, i) => ({ ...r, current_value_pct: 100 - i, row_loss_pct: 50 + (i % 7), line_loss_pct: [i, null, 1] }) as CubeRow);
    for (const sort of ["ev", "smallest_n", "slot"] as const) {
      for (const n of [5, 86, 1000]) {
        const key = (rs: CubeRow[]) => rankRows(rs, sort, n, meta).map((r) => `${r.slot}|${r.potential_type}`);
        expect(key(stripped), `${sort} @${n}`).toEqual(key(rows));
        expect(key(twisted), `${sort} @${n}`).toEqual(key(rows));
      }
    }
    // and the EV a row is ranked by is untouched
    const r = rows[3];
    expect(evPctAt({ ...r, current_value_pct: 99, row_loss_pct: 99 }, 86)).toBe(evPctAt(r, 86));
  });
});
