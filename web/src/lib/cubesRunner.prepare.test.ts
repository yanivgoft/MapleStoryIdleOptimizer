import { describe, expect, it } from "vitest";
import { ApiError } from "../api";
import { CubesRunner, type CubesFetcher, type PrepareFetcher, type RunState } from "./cubesRunner";
import type { CubeRow, GearPayloadRow, RowRef } from "./cubes";
import type { SensEvent } from "./sensitivityStream";

const ALL: RowRef[] = ["head", "cape", "chest", "ring"].map((slot) => ({ slot, potential_type: "Potential" as const }));
const row = (r: RowRef): CubeRow => ({ ...r, rarity: "normal", pity: 0, lines: [], current_value: 0, current_value_pct: 0, smallest_n: 1, n_for_50pct: 2, n_for_75pct: 3, milestone_ev: {}, milestone_ev_pct: {} });
const GEAR: GearPayloadRow[] = [];
const ok: CubesFetcher = async (_c, _i, _g, only) => ({ class_id: "fp_mage", baseline_total: 1000, milestones: [], csv_columns: [], backend: "python", rows: only.map(row), notes: [] });

const counters = (done: number, total: number, cost = done) => ({ done, total, cost_done: cost, cost_total: total, t: 0 });
async function* prepareEvents(total = 3, withStage = true): AsyncGenerator<SensEvent> {
  yield { event: "plan", parts: ["stats"], items: { stats: Array.from({ length: total }, (_v, i) => ({ key: `r${i}`, label: `R${i}`, cost: 1 })) }, total, cost: total };
  for (let i = 0; i < total; i++) yield { event: "row", part: "stats", index: i, key: `r${i}`, row: {}, ...counters(i + 1, total) };
  if (withStage) yield { event: "stage", stage: "pricing" };
  yield { event: "done", ...counters(total, total), cached: false };
}

describe("CubesRunner prepares the prices first", () => {
  it("prepare stage (counted rows, then the pricing model) comes before the first chunk, then the usual row progress", async () => {
    const order: string[] = [];
    const seen: RunState[] = [];
    const prepare: PrepareFetcher = (classId, inputs, gear) => {
      order.push(`prepare:${classId}:${Object.keys(inputs).join(",")}:${gear.length}`);
      return prepareEvents();
    };
    const fetcher: CubesFetcher = async (c, i, g, only, s) => {
      order.push(`chunk:${only.length}`);
      expect(seen[seen.length - 1].prepare).toBeNull();             // by then the preparing stage is over
      return ok(c, i, g, only, s);
    };
    const r = new CubesRunner(fetcher, (s) => seen.push(s), prepare);
    await r.run("fp_mage", { level: 1 }, GEAR, ALL, "k", 3);
    expect(order).toEqual(["prepare:fp_mage:level:0", "chunk:3", "chunk:1"]);
    const stages = seen.filter((s) => s.prepare).map((s) => `${s.prepare!.stage}:${s.prepare!.done}/${s.prepare!.total}`);
    expect(stages).toEqual(["starting:0/0", "rows:0/3", "rows:1/3", "rows:2/3", "rows:3/3", "pricing:3/3"]);
    expect(seen.filter((s) => s.prepare).every((s) => s.phase === "running" && s.done === 0 && s.rows.length === 0)).toBe(true);
    expect(seen.find((s) => s.prepare?.stage === "rows" && s.prepare.done === 2)!.prepare!.fraction).toBeCloseTo(2 / 3);
    expect(r.state).toMatchObject({ phase: "done", prepare: null, done: 4, total: 4 });
  });

  it("a failed preparation stops the run like a failed chunk (error status, no rows asked for)", async () => {
    let chunks = 0;
    const failing: PrepareFetcher = async function* () {
      yield { event: "plan", parts: ["stats"], items: { stats: [] }, total: 0, cost: 0 };
      throw new ApiError(504, "cube prices took longer than 150 s; try again");
    };
    const r = new CubesRunner(async (...a) => (chunks++, ok(...a)), undefined, failing);
    await r.run("fp_mage", {}, GEAR, ALL, "k");
    expect(chunks).toBe(0);
    expect(r.state).toMatchObject({ phase: "error", prepare: null });
    expect(r.state.status.error).toBe("cube prices took longer than 150 s; try again.");
  });

  it("a server without the preparing step (404 / 405) is skipped: the first chunk builds the prices as before", async () => {
    for (const status of [404, 405]) {
      const missing: PrepareFetcher = async function* () {
        throw new ApiError(status, "Not Found");
      };
      const r = new CubesRunner(ok, undefined, missing);
      await r.run("fp_mage", {}, GEAR, ALL, "k");
      expect(r.state).toMatchObject({ phase: "done", prepare: null, done: 4 });
    }
  });

  it("an unsupported class (501) is shown as such, cancel during the preparing stops everything, an empty run prepares nothing", async () => {
    const unsupported: PrepareFetcher = async function* () {
      throw new ApiError(501, "not modelled");
    };
    const a = new CubesRunner(ok, undefined, unsupported);
    await a.run("hero", {}, GEAR, ALL, "k");
    expect(a.state.status.unsupported).toBe(true);

    let release: () => void = () => undefined;
    const slow: PrepareFetcher = async function* (_c, _i, _g, signal) {
      yield { event: "plan", parts: ["stats"], items: { stats: [] }, total: 5, cost: 5 };
      await new Promise<void>((r) => (release = r));
      if (signal.aborted) throw new DOMException("aborted", "AbortError");
      yield { event: "done", ...counters(5, 5) };
    };
    let chunks = 0;
    const b = new CubesRunner(async (...x) => (chunks++, ok(...x)), undefined, slow);
    const running = b.run("fp_mage", {}, GEAR, ALL, "k");
    await new Promise((r) => setTimeout(r, 0));
    expect(b.state.prepare).toMatchObject({ stage: "rows", total: 5 });
    b.cancel();
    release();
    await running;
    expect(b.state).toMatchObject({ phase: "cancelled", prepare: null });
    expect(chunks).toBe(0);

    let prepared = 0;
    const c = new CubesRunner(ok, undefined, () => (prepared++, prepareEvents()));
    await c.run("fp_mage", {}, GEAR, [], "k");
    expect(prepared).toBe(0);
    expect(c.state.phase).toBe("done");
  });

  it("a newer run supersedes a run that is still preparing", async () => {
    const gates: (() => void)[] = [];
    const prepare: PrepareFetcher = async function* (_c, _i, _g, signal) {
      await new Promise<void>((r) => gates.push(r));
      if (signal.aborted) throw new DOMException("aborted", "AbortError");
      yield { event: "done", ...counters(0, 0) };
    };
    const asked: string[] = [];
    const r = new CubesRunner(async (c, i, g, only, s) => (asked.push(only.map((x) => x.slot).join(",")), ok(c, i, g, only, s)), undefined, prepare);
    const first = r.run("fp_mage", {}, GEAR, ALL, "one");
    await new Promise((x) => setTimeout(x, 0));
    const second = r.run("fp_mage", {}, GEAR, ALL.slice(0, 1), "two");
    await new Promise((x) => setTimeout(x, 0));
    gates.forEach((g) => g());
    await Promise.all([first, second]);
    expect(asked).toEqual(["head"]);
    expect(r.state).toMatchObject({ phase: "done", key: "two", done: 1 });
  });

  it("without a prepare fetcher nothing changes (the runner as it was)", async () => {
    const r = new CubesRunner(ok);
    await r.run("fp_mage", {}, GEAR, ALL, "k");
    expect(r.state).toMatchObject({ phase: "done", prepare: null, done: 4 });
  });
});
