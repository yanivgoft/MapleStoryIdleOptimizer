import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { sensFixture } from "../test/sensFixture";
import { formatNumber } from "../lib/format";
import type { InFlight, PartialRows, SensProgress, SensitivityResult } from "../lib/sensitivity";
import { rowEntries } from "../lib/sensitivity";
import { IDLE } from "../lib/sensitivityLoader";
import { StatValuesView } from "./StatValues";
import { StatTable } from "./StatTable";
import { SensProgress as ProgressBlock } from "./SensProgress";

const strip = (h: string) => h.replace(/<!-- -->/g, "");
const fx = sensFixture();
const rows = fx.result.stats!.rows;
const arts = fx.result.artifacts!.rows;

const flight = (stats: number[], over: Partial<InFlight> = {}, artifactIdx: number[] = []): InFlight => {
  const sRows = Array.from({ length: rows.length }, (_v, i) => (stats.includes(i) ? rows[i] : undefined));
  const aRows = Array.from({ length: arts.length }, (_v, i) => (artifactIdx.includes(i) ? { ...arts[i], rank_position: null } : undefined));
  const partial: PartialRows = { stats: sRows, ...(artifactIdx.length ? { artifacts: aRows } : {}) };
  return {
    classId: "fp_mage",
    key: "k",
    plan: {
      parts: ["stats", "artifacts"],
      items: { stats: rows.map((r) => ({ key: r.key, label: r.label, cost: 1 })), artifacts: arts.map((r) => ({ key: r.key, label: r.label, cost: 1 })) },
      total: rows.length + arts.length,
      cost: rows.length + arts.length,
    },
    header: { class_id: "fp_mage", content_type: fx.result.content_type, baseline_total: fx.result.baseline_total, baseline_boss_total: 1, baseline_normal_total: 1, normal_weight: fx.result.normal_weight, semantics: "workbook" },
    rows: partial,
    ...over,
  };
};
const progress = (over: Partial<SensProgress> = {}): SensProgress => ({ stage: "calculating", done: 12, total: 29, fraction: 0.4, part: "stats", label: "Crit Rate %", ...over });
const view = (over: Partial<Parameters<typeof StatValuesView>[0]> = {}) => strip(renderToString(<StatValuesView result={null} status={IDLE} meta={fx.meta} open={[]} {...over} />));
const empty: SensitivityResult | null = null;

describe("progress bar", () => {
  const html = view({ result: empty, inFlight: flight([0, 1, 2]), status: { ...IDLE, loading: true, progress: progress() } });
  it("is a labelled progressbar whose value is the row count, with a text alternative", () => {
    expect(html).toContain('role="progressbar"');
    expect(html).toContain('aria-valuemin="0"');
    expect(html).toContain('aria-valuemax="29"');
    expect(html).toContain('aria-valuenow="12"');
    expect(html).toContain('aria-valuetext="12 of 29 rows"');
    expect(html).toContain('aria-label="Progress of the stat values"');
    expect(html).toContain("Calculating stat values: 12 of 29 rows");
    expect(html).toContain("width:40%");                                 // the bar follows the estimated WORK (the fraction), not the row count
  });
  it("the live region is calm: one fixed sentence, no counts that change on every row", () => {
    const live = (h: string) => [...h.matchAll(/<span role="status"[^>]*>([^<]*)<\/span>/g)].map((m) => m[1]);
    expect(live(html)).toEqual(["Calculating stat values"]);
    const later = view({ result: empty, inFlight: flight([0, 1, 2, 3, 4, 5]), status: { ...IDLE, loading: true, progress: progress({ done: 20, fraction: 0.8 }) } });
    expect(live(later)).toEqual(live(html));
    expect(html.match(/aria-hidden="true"[^>]*>[^<]*<span class="spinner"/)).not.toBeNull();     // the visible counts are hidden from the live region
  });
  it("before the first row it is an indeterminate bar (no aria-valuenow) saying the character is being set up", () => {
    const prep = view({ result: empty, inFlight: null, status: { ...IDLE, loading: true, progress: progress({ stage: "preparing", done: 0, fraction: 0 }) } });
    expect(prep).toContain("Setting up your character...");
    expect(prep).toContain('role="progressbar"');
    expect(prep).not.toContain("aria-valuenow");
    expect(prep).toContain("progress indeterminate");
    expect(prep).toContain("Preparing stat values");
  });
  it("shows counts only: no DPS figure anywhere, no progress once the stream is over", () => {
    expect(html).not.toContain(formatNumber(fx.result.baseline_total));
    const done = view({ result: fx.result, status: IDLE });
    expect(done).not.toContain("progressbar");
  });
  it("the block is also usable alone (artifact ranking, other tabs)", () => {
    const h = strip(renderToString(<ProgressBlock progress={progress({ done: 3, total: 36 })} what="artifact ranking" />));
    expect(h).toContain("Calculating artifact ranking: 3 of 36 rows");
    expect(h).toContain('aria-label="Progress of the artifact ranking"');
  });
});

describe("rows that have arrived", () => {
  const some = [3, 5, 6, 12];
  const html = view({ result: empty, inFlight: flight(some), status: { ...IDLE, loading: true, progress: progress() } });
  it("the stat table lists EVERY stat in game order: arrived rows with their numbers, the rest marked as calculating", () => {
    expect([...html.matchAll(/data-stat="([^"]+)"/g)].map((m) => m[1])).toEqual(rows.map((r) => r.key));
    expect((html.match(/data-state="pending"/g) ?? []).length).toBe(rows.length - some.length);
    expect(html).toContain("calculating...");
    const arrivedRow = html.split("<tr ").find((r) => r.includes(`data-stat="${rows[3].key}"`))!;
    expect(arrivedRow).not.toContain("pending");
    expect(arrivedRow).toContain("%");                                // (gain per step, like the final table)
    expect(html).not.toContain("sens-bar");                           // the relative bars wait for the whole table (they would keep resizing)
  });
  it("the content type shows already (the baseline is built)", () => {
    expect(html).toContain(fx.result.content_type);
  });
  it("a stopped stream marks the missing rows 'not calculated' and offers a retry, keeping the rows that arrived", () => {
    const err = view({ result: empty, inFlight: flight(some), status: { ...IDLE, error: "stat values took longer than 150 s; try again.", loading: false }, onRetry: () => undefined });
    expect(err).toContain("stat values took longer than 150 s; try again.");
    expect(err).toContain('role="alert"');
    expect(err).toContain("Try again");
    expect((err.match(/data-state="missing"/g) ?? []).length).toBe(rows.length - some.length);
    expect(err).toContain("not calculated");
    expect(err).not.toContain("calculating...");
    expect(err).toContain(`data-stat="${rows[3].key}"`);
    expect(err).not.toContain("progressbar");
  });
  it("while new inputs are being calculated the old complete rows stay (dimmed, marked) until the new row arrives", () => {
    const stale = view({ result: fx.result, stale: true, inFlight: flight([0, 1]), status: { ...IDLE, loading: true, progress: progress() } });
    expect((stale.match(/data-state="stale"/g) ?? []).length).toBe(rows.length - 2);
    expect(stale).not.toContain("calculating...");                    // every row has SOME value to show
    expect(stale).toContain("sens-stale");
    expect(stale).toContain("recalculating");
  });
  it("the artifact ranking shows the artifacts calculated so far, ranked among themselves, with a note", () => {
    const part = view({ result: empty, inFlight: flight(some, {}, [0, 1, 2, 3]), status: { ...IDLE, loading: true, progress: progress() } });
    expect((part.match(/data-group="/g) ?? []).length).toBeGreaterThan(0);
    expect((part.match(/data-group="/g) ?? []).length).toBeLessThanOrEqual(4);
    expect(part).toMatch(/of \d+ artifacts calculated so far/);
    const stopped = view({ result: empty, inFlight: flight(some, {}, [0, 1]), status: { ...IDLE, error: "x" } });
    expect(stopped).toContain("Ranked among the 2 artifacts that were calculated.");
  });
  it("a finished part is the normal table again (no placeholders, bars back)", () => {
    const h = view({ result: { ...fx.result, artifacts: undefined, companions: undefined, summon_time: undefined, cdr: undefined }, inFlight: flight([], {}, [0, 1]), status: { ...IDLE, loading: true, progress: progress() } });
    expect(h).not.toContain("data-state=");
    expect(h).toContain("sens-bar");
  });
  it("the sections show their rows so far too (a stream with only part of the cooldown milestones)", () => {
    const cdrPlan = { key: "k", classId: "fp_mage" };
    const inflight: InFlight = {
      ...flight([]),
      ...cdrPlan,
      plan: { parts: ["cdr"], items: { cdr: fx.result.cdr!.rows.map((r) => ({ key: r.cdr, label: `${r.cdr}%`, cost: 1 })) }, total: 10, cost: 10 },
      rows: { cdr: fx.result.cdr!.rows.map((r, i) => (i < 3 ? r : undefined)) },
    };
    const h = view({ result: { ...fx.result, cdr: undefined }, inFlight: inflight, open: ["cdr"], status: { ...IDLE, loading: true, progress: progress() } });
    expect((h.split('class="sens-table cdr-table"')[1].split("</table>")[0].match(/<tr/g) ?? []).length).toBe(1 + 3);
    expect(h).toContain("More rows are being calculated...");
  });
});

describe("rowEntries", () => {
  const items = [{ key: "a", label: "A", cost: 1 }, { key: "b", label: "B", cost: 1 }, { key: "c", label: "C", cost: 1 }];
  const r = (key: string, v: number) => ({ key, v });
  it("fresh rows win, then the old row of the same key (stale), then nothing - always in table order", () => {
    const e = rowEntries(items, [undefined, r("b", 2), undefined], [r("a", 10), r("b", 20)], (x) => x.key);
    expect(e.map((x) => [x.key, x.row?.v ?? null, x.stale])).toEqual([["a", 10, true], ["b", 2, false], ["c", null, false]]);
    expect(rowEntries(items, undefined, undefined, (x: { key: string }) => x.key).every((x) => x.row === null)).toBe(true);
  });
  it("the table renders entries without crashing on an all-missing list", () => {
    const h = strip(renderToString(<StatTable entries={rowEntries(items, undefined, undefined, (x: { key: string }) => x.key) as never} />));
    expect((h.match(/data-state="pending"/g) ?? []).length).toBe(3);
  });
});
