// The results table's two numbers: "Worth now" (what the lines add over the same gear without them) and "Loss if removed" (what leaving them out costs of today's DPS).
import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { cubesFixture } from "../test/cubesFixture";
import { IDLE_STATUS } from "../lib/liveRequest";
import { IDLE_RUN, type RunState } from "../lib/cubesRunner";
import { LOSS_IF_REMOVED_TEXT, WORTH_NOW_TEXT, formatEvPct, formatLossPct, type CubeRow, type CubesState } from "../lib/cubes";
import { CubeResults, CubesView } from "./CubesPanel";
import { WEIGHTED_NOTE } from "../lib/dpsView";
import { HOW_TO_USE } from "../content/help";

const strip = (h: string) => h.replace(/<!-- -->/g, "");
const fx = cubesFixture();
const meta = fx.meta;
const noop = () => undefined;
const rows = fx.cubes.result.rows;
const state: CubesState = {};
const doneRun: RunState = { ...IDLE_RUN, phase: "done", done: rows.length, total: rows.length, rows, baseline: fx.cubes.result.baseline_total, notes: [], key: "k" };
const view = (over: Partial<Parameters<typeof CubesView>[0]> = {}) =>
  strip(renderToString(<CubesView meta={meta} metaStatus={IDLE_STATUS} state={state} onState={noop} run={doneRun} countText="100" onCountText={noop} cubes={100} sort="ev" onSort={noop} includeBlank onIncludeBlank={noop} outdated={false} onCalculate={noop} onCancel={noop} {...over} />));

/** a row with known numbers: a 5% Final Damage line (worth 5.00% over the gear without it, 4.76% of today's DPS) */
const fd: CubeRow = { ...rows[0], slot: "cape", potential_type: "Potential", lines: [["Final Damage %", 5], ["(none)", 0], ["(none)", 0]], current_value_pct: 5, row_loss_pct: 4.7619, line_loss_pct: [4.7619, null, null] };

describe("Cubes results table: worth now and loss if removed", () => {
  it("two columns with their own header and tooltip; a 5% Final Damage line reads 5% worth now and 4.76% loss if removed", () => {
    const html = strip(renderToString(<CubeResults rows={[fd]} meta={meta} cubes={100} sort="ev" />));
    expect(html).toContain("Worth now (gain over the same gear without these lines)");
    expect(html).toContain("Loss if removed (% DPS, time-weighted)");
    expect(html).toContain(`title="${WORTH_NOW_TEXT}"`);
    expect(html).toContain(`title="${`${LOSS_IF_REMOVED_TEXT} ${WEIGHTED_NOTE}`.replace(/'/g, "&#x27;")}"`);
    const cells = [...html.matchAll(/<td class="num"[^>]*>([^<]*)<\/td>/g)].map((m) => m[1]);
    expect(cells[0]).toBe(formatEvPct(5)); // "+5.00%"
    expect(cells[0]).toBe("+5.00%");
    expect(cells[1]).toBe("4.76%");
    expect(html).toContain("Final Damage % 5: 4.76%");   // the hover text of the loss cell: each line on its own, % only
    expect(html).toContain('colSpan="9"');            // (react renders the attribute as written) the group row spans every column
    expect((html.match(/<th scope="col"/g) ?? []).length).toBe(9);
  });
  it("every row of the real fixture shows a loss cell; an old cached row without the numbers shows a dash and does not crash", () => {
    const html = strip(renderToString(<CubeResults rows={rows} meta={meta} cubes={100} sort="ev" />));
    expect((html.match(/data-verdict="/g) ?? []).length).toBe(meta.slots.length * meta.potential_types.length);
    const old = rows.map(({ row_loss_pct: _a, line_loss_pct: _b, ...r }) => r as CubeRow);
    const oldHtml = strip(renderToString(<CubeResults rows={old} meta={meta} cubes={100} sort="ev" />));
    expect(oldHtml).toContain("–");
    for (const r of rows.slice(0, 3)) expect(html).toContain(formatLossPct(r.row_loss_pct));
  });
  it("only percentages are shown: no absolute DPS amount anywhere in the table (the DPS display rule)", () => {
    const html = view();
    const text = html.replace(/<[^>]+>/g, " ");
    expect(text).not.toMatch(/\d(\.\d+)?\s?[KMBT]\b(?!\w)/);   // no 8.6K / 1.2M style amounts
    for (const r of rows) if (Math.abs(r.current_value) >= 10000) expect(text).not.toContain(String(Math.round(r.current_value)));
    expect(html).not.toMatch(/total\s+dps/i);
  });
  it("the About block and the Help text define the two numbers in plain words", () => {
    const html = view();
    const about = html.slice(html.indexOf('class="about-tab"'));
    expect(about).toContain("Worth now");
    expect(about).toContain("Loss if removed");
    expect(about).toContain("a 5% Final Damage line reads 5%");
    expect(about).toContain("4.76%");
    const help = strip(renderToString(<>{HOW_TO_USE.body}</>)).replace(/<[^>]+>/g, " ").replace(/&#x27;|&quot;/g, "'");
    for (const t of ["Worth now", "Loss if removed", "CurrentValue%", "5% Final Damage line reads 5%", "4.76%", "track to calculate", "not recalculated"]) expect(help).toContain(t);
  });
});
