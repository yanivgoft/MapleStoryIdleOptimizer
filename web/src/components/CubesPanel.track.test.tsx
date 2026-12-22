// The Cubes tab's track choice (a radio group next to Calculate) and the 'not recalculated' marking of rows an earlier run left in the table.
import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { cubesFixture } from "../test/cubesFixture";
import { IDLE_STATUS } from "../lib/liveRequest";
import { IDLE_RUN, type RunState } from "../lib/cubesRunner";
import { CUBE_TRACKS, NOT_RECALCULATED_TEXT, blankRow, gearKey, rowKey, rowsToCalculate, type CubesState } from "../lib/cubes";
import { CubeResults, CubesPanel, CubesView, TrackChoice } from "./CubesPanel";

const strip = (h: string) => h.replace(/<!-- -->/g, "");
const fx = cubesFixture();
const meta = fx.meta;
const [first, second] = meta.potential_types;
const noop = () => undefined;
const state: CubesState = Object.fromEntries(meta.slots.flatMap((s) => meta.potential_types.map((t) => [gearKey(s.key, t), { ...blankRow(), rarity: "epic" as const }])));
const rows = fx.cubes.result.rows;
const doneRun: RunState = { ...IDLE_RUN, phase: "done", done: rows.length, total: rows.length, rows, baseline: fx.cubes.result.baseline_total, notes: [], key: "k" };
const view = (over: Partial<Parameters<typeof CubesView>[0]> = {}) =>
  strip(renderToString(<CubesView meta={meta} metaStatus={IDLE_STATUS} state={state} onState={noop} run={IDLE_RUN} countText="100" onCountText={noop} cubes={100} sort="ev" onSort={noop} includeBlank={false} onIncludeBlank={noop} outdated={false} onCalculate={noop} onCancel={noop} {...over} />));
/** the radio inputs of the track group as {value, checked}, whatever order React writes their attributes in */
const radios = (html: string) => [...html.matchAll(/<input type="radio" name="cube-track"([^>]*)\/>/g)].map((m) => ({ value: /value="([^"]*)"/.exec(m[1])![1], checked: /checked=""/.test(m[1]) }));
const nWord = (n: number) => `Calculate (${n} ${n === 1 ? "row" : "rows"})`;

describe("Cubes tab: track to calculate", () => {
  it("a radio group named 'Track to calculate' with Potential / Bonus Potential / Both next to the Calculate button; Potential is selected by default", () => {
    const html = view();
    expect(html).toContain('role="radiogroup" aria-label="Track to calculate"');
    expect(radios(html).map((r) => r.value)).toEqual(CUBE_TRACKS.map((t) => t.id));
    expect(radios(html).filter((r) => r.checked).map((r) => r.value)).toEqual(["Potential"]);
    for (const t of CUBE_TRACKS) expect(html).toContain(`/>${t.label}</label>`);
    // next to the Calculate button: the same controls row, before the button
    const controls = html.slice(html.lastIndexOf('<div class="cube-controls">', html.indexOf("Calculate (")));
    expect(controls.indexOf('role="radiogroup"')).toBeGreaterThanOrEqual(0);
    expect(controls.indexOf('role="radiogroup"')).toBeLessThan(controls.indexOf("Calculate ("));
  });
  it("the chosen option is the selected one", () => {
    for (const t of CUBE_TRACKS) expect(radios(view({ track: t.id })).filter((r) => r.checked).map((r) => r.value)).toEqual([t.id]);
    expect(radios(strip(renderToString(<TrackChoice track="both" onTrack={noop} />)))).toContainEqual({ value: "both", checked: true });
  });
  it("the Calculate button counts the rows of the chosen track(s), data-driven", () => {
    const per = (t: string) => rowsToCalculate(meta, state, false, t as never).length;
    expect(view()).toContain(nWord(per(first)));
    expect(view({ track: second as "Bonus Potential" })).toContain(nWord(per(second)));
    expect(view({ track: "both" })).toContain(nWord(per("both")));
    expect(per("both")).toBe(per(first) + per(second));
  });
  it("with nothing on the chosen track the button is off and says why; with nothing at all it keeps the old line", () => {
    const onlyBonus: CubesState = { [gearKey(meta.slots[0].key, second)]: { ...blankRow(), rarity: "epic" } };
    const h = view({ state: onlyBonus });
    expect(h).toMatch(/<button[^>]*disabled[^>]*>Calculate \(0 rows\)/);
    expect(h).toContain("No rows to calculate on this track");
    expect(view({ state: onlyBonus, track: second as "Bonus Potential" })).toContain(nWord(1));
    expect(view({ state: {} })).toContain("Fill in at least one row");
  });
  it("the panel works without App's props (own state, default Potential) and takes the saved choice from App", () => {
    const props = { classId: "fp_mage", inputs: {}, active: true, meta, metaStatus: IDLE_STATUS, state, onState: noop, supported: true };
    expect(radios(strip(renderToString(<CubesPanel {...props} />))).filter((r) => r.checked).map((r) => r.value)).toEqual(["Potential"]);
    expect(radios(strip(renderToString(<CubesPanel {...props} track="both" onTrack={noop} />))).filter((r) => r.checked).map((r) => r.value)).toEqual(["both"]);
  });
  it("the progress line counts only the chosen rows", () => {
    const chosen = rowsToCalculate(meta, state, false, first as "Potential").length;
    const running: RunState = { ...IDLE_RUN, phase: "running", total: chosen, done: 4 };
    expect(view({ run: running, track: first as "Potential" })).toContain(`4 / ${chosen} rows`);
  });
});

describe("Cubes tab: rows an earlier run left in the table", () => {
  const keptKeys = rows.filter((r) => r.potential_type === second).map(rowKey);
  it("are dimmed and marked 'not recalculated' with the explaining title; the rows of this run are not", () => {
    const html = strip(renderToString(<CubeResults rows={rows} meta={meta} cubes={100} sort="ev" kept={keptKeys} />));
    const trs = html.split("<tr ").filter((t) => t.includes("data-verdict="));
    expect(trs).toHaveLength(rows.length);
    for (const tr of trs) {
      const key = tr.match(/data-row="([^"]+)"/)![1];
      if (keptKeys.includes(key)) {
        expect(tr).toContain('class="not-recalculated"');
        expect(tr).toContain('data-recalculated="false"');
        expect(tr).toContain(`title="${NOT_RECALCULATED_TEXT}"`);
        expect(tr).toContain("not recalculated</span>");
      } else {
        expect(tr).not.toContain("not-recalculated");
        expect(tr).toContain('data-recalculated="true"');
        expect(tr).not.toContain("not recalculated");
      }
    }
    expect(NOT_RECALCULATED_TEXT).toBe("Calculated earlier for the same inputs; press Calculate with this track to refresh.");
  });
  it("without a kept list nothing is marked (the old behaviour); the ranking is the same either way", () => {
    const plain = strip(renderToString(<CubeResults rows={rows} meta={meta} cubes={100} sort="ev" />));
    const marked = strip(renderToString(<CubeResults rows={rows} meta={meta} cubes={100} sort="ev" kept={keptKeys} />));
    expect(plain).not.toContain("not recalculated");
    const order = (h: string) => [...h.matchAll(/data-row="([^"]+)"/g)].map((m) => m[1]);
    expect(order(marked)).toEqual(order(plain));
  });
  it("the whole tab hands the run's kept rows to the table", () => {
    const html = view({ run: { ...doneRun, kept: keptKeys } });
    expect((html.match(/class="not-recalculated"/g) ?? []).length).toBe(keptKeys.length);
    expect(html).toContain("not recalculated");
  });
  it("the About block explains the track choice", () => {
    const about = view({ run: doneRun });
    const text = about.slice(about.indexOf('class="about-tab"'));
    expect(text).toContain("Track to calculate");
    expect(text).toContain("not recalculated");
  });
});
