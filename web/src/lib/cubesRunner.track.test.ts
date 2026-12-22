// CubesRunner and the track choice: a run covers the chosen rows only; rows of an earlier run for the SAME inputs + gear that it does not cover stay ("kept", not recalculated).
import { describe, expect, it } from "vitest";
import { ApiError } from "../api";
import { CubesRunner, type CubesFetcher, type PrepareFetcher } from "./cubesRunner";
import { CUBES_CHUNK_ROWS, rowKey, rowsToCalculate, blankRow, gearKey, type CubeRow, type CubesState, type GearPayloadRow, type RowRef } from "./cubes";
import { cubesFixture } from "../test/cubesFixture";

const meta = cubesFixture().meta;
const [first, second] = meta.potential_types as ["Potential", "Bonus Potential"];
const state: CubesState = Object.fromEntries(meta.slots.flatMap((s) => meta.potential_types.map((t) => [gearKey(s.key, t), { ...blankRow(), rarity: "epic" as const }])));
const track = (t: "Potential" | "Bonus Potential" | "both") => rowsToCalculate(meta, state, false, t);
const POT = track(first), BONUS = track(second), BOTH = track("both");
const mk = (r: RowRef): CubeRow => ({ ...r, rarity: "epic", pity: 0, lines: [], current_value: 0, current_value_pct: 0, smallest_n: 1, n_for_50pct: 2, n_for_75pct: 3, milestone_ev: {}, milestone_ev_pct: {} });
const GEAR: GearPayloadRow[] = [];
const keys = (rs: { slot: string; potential_type: string }[]) => rs.map(rowKey);

function fetcher(log: RowRef[][] = [], notes: (only: RowRef[]) => string[] = () => []): CubesFetcher {
  return async (_c, _i, _g, only) => {
    log.push(only);
    return { class_id: "fp_mage", baseline_total: 1000, milestones: [], csv_columns: [], backend: "python", rows: only.map(mk), notes: notes(only) };
  };
}

describe("CubesRunner: choosing a track", () => {
  it("progress counts only the chosen rows, and only they are sent", async () => {
    const log: RowRef[][] = [];
    const seen: number[] = [];
    const r = new CubesRunner(fetcher(log), (s) => s.phase === "running" && seen.push(s.total));
    await r.run("fp_mage", {}, GEAR, POT, "k");
    expect(r.state).toMatchObject({ phase: "done", done: POT.length, total: POT.length });
    expect(new Set(seen)).toEqual(new Set([POT.length]));
    expect(log.flat().every((x) => x.potential_type === first)).toBe(true);
    expect(log.flat()).toHaveLength(POT.length);
    expect(log.map((c) => c.length)).toEqual(Array.from({ length: Math.ceil(POT.length / CUBES_CHUNK_ROWS) }, (_v, i) => Math.min(CUBES_CHUNK_ROWS, POT.length - i * CUBES_CHUNK_ROWS)));
    expect(r.state.kept).toEqual([]);
  });
  it("the other track's rows of an earlier run for the identical key stay, marked kept; this run's rows are fresh", async () => {
    const r = new CubesRunner(fetcher());
    await r.run("fp_mage", {}, GEAR, POT, "same");
    await r.run("fp_mage", {}, GEAR, BONUS, "same");
    expect(keys(r.state.rows).sort()).toEqual(keys(BOTH).sort());
    expect(r.state.kept.sort()).toEqual(keys(POT).sort());                                    // the Potential rows were not refreshed by the Bonus Potential run
    expect(r.state).toMatchObject({ phase: "done", done: BONUS.length, total: BONUS.length, baseline: 1000, key: "same" });
    await r.run("fp_mage", {}, GEAR, POT, "same");                                            // and the other way round
    expect(r.state.kept.sort()).toEqual(keys(BONUS).sort());
    await r.run("fp_mage", {}, GEAR, BOTH, "same");                                            // Both refreshes everything: nothing is kept
    expect(r.state.kept).toEqual([]);
    expect(r.state.rows).toHaveLength(BOTH.length);
  });
  it("kept rows are visible from the start of the run (before its first chunk arrives)", async () => {
    const earlier = new CubesRunner(fetcher());
    await earlier.run("fp_mage", {}, GEAR, POT, "same");
    let release!: () => void;
    const gate = new Promise<void>((res) => (release = res));
    const r = new CubesRunner(async (_c, _i, _g, only) => (await gate, { class_id: "x", baseline_total: 1, milestones: [], csv_columns: [], backend: "python", rows: only.map(mk), notes: [] }));
    r.state = earlier.state;
    const p = r.run("fp_mage", {}, GEAR, BONUS, "same");
    expect(r.state.phase).toBe("running");
    expect(r.state.rows).toHaveLength(POT.length);
    expect(r.state.kept).toHaveLength(POT.length);
    expect(r.state.done).toBe(0);
    release();
    await p;
    expect(r.state.rows).toHaveLength(BOTH.length);
  });
  it("a changed key (other inputs or lines) drops every row of the earlier run, as before", async () => {
    const r = new CubesRunner(fetcher());
    await r.run("fp_mage", {}, GEAR, POT, "inputs A");
    await r.run("fp_mage", {}, GEAR, BONUS, "inputs B");
    expect(keys(r.state.rows).sort()).toEqual(keys(BONUS).sort());
    expect(r.state.kept).toEqual([]);
    const idle = new CubesRunner(fetcher());
    await idle.run("fp_mage", {}, GEAR, BONUS, "first run ever");
    expect(idle.state.kept).toEqual([]);
  });
  it("cancel and failure keep both the carried rows and what arrived", async () => {
    const r = new CubesRunner(fetcher());
    await r.run("fp_mage", {}, GEAR, POT, "same");
    let n = 0;
    const failing = new CubesRunner(async (_c, _i, _g, only) => {
      if (++n === 2) throw new ApiError(504, "cube calculation took longer than 45 s; try again", []);
      return { class_id: "x", baseline_total: 1000, milestones: [], csv_columns: [], backend: "python", rows: only.map(mk), notes: [] };
    });
    failing.state = r.state;
    await failing.run("fp_mage", {}, GEAR, BONUS, "same");
    expect(failing.state.phase).toBe("error");
    expect(failing.state.rows).toHaveLength(POT.length + CUBES_CHUNK_ROWS);
    expect(failing.state.kept).toHaveLength(POT.length);
    expect(failing.state.done).toBe(CUBES_CHUNK_ROWS);
    // cancel mid-run
    let release!: () => void;
    let m = 0;
    const slow: CubesFetcher = (_c, _i, _g, only, signal) => {
      if (++m === 1) return Promise.resolve({ class_id: "x", baseline_total: 1000, milestones: [], csv_columns: [], backend: "python", rows: only.map(mk), notes: [] });
      return new Promise((_res, rej) => {
        release = () => rej(Object.assign(new Error("a"), { name: "AbortError" }));
        signal.addEventListener("abort", release);
      });
    };
    const c = new CubesRunner(slow);
    c.state = r.state;
    const p = c.run("fp_mage", {}, GEAR, BONUS, "same");
    await new Promise((res) => setTimeout(res, 0));
    c.cancel();
    await p;
    expect(c.state.phase).toBe("cancelled");
    expect(c.state.rows).toHaveLength(POT.length + CUBES_CHUNK_ROWS);
    expect(c.state.kept).toHaveLength(POT.length);
  });
  it("the preparing stream is still made once per run, whatever the track", async () => {
    let prepares = 0;
    const prepare: PrepareFetcher = async function* () {
      prepares++;
      yield { event: "done" } as never;
    };
    const r = new CubesRunner(fetcher(), () => undefined, prepare);
    await r.run("fp_mage", {}, GEAR, POT, "same");
    await r.run("fp_mage", {}, GEAR, BONUS, "same");
    await r.run("fp_mage", {}, GEAR, BOTH, "same");
    expect(prepares).toBe(3);
    expect(r.requests).toBe(Math.ceil(POT.length / CUBES_CHUNK_ROWS) + Math.ceil(BONUS.length / CUBES_CHUNK_ROWS) + Math.ceil(BOTH.length / CUBES_CHUNK_ROWS));
  });
  it("notes: a note about a row that is carried over stays, one about a row this run recalculates (or a dropped one) goes, general notes stay", async () => {
    const slot = meta.slots[0].key;
    const notes = (only: RowRef[]) => (only.some((x) => x.potential_type === first) ? [`cdr_lines_exceed_inputs:${slot}/${first}`, "above"] : [`buff_lines_exceed_inputs:${slot}/${second}`]);
    const r = new CubesRunner(fetcher([], notes));
    await r.run("fp_mage", {}, GEAR, POT, "same");
    expect(r.state.notes).toEqual([`cdr_lines_exceed_inputs:${slot}/${first}`, "above"]);
    await r.run("fp_mage", {}, GEAR, BONUS, "same");
    expect(r.state.notes.sort()).toEqual([`buff_lines_exceed_inputs:${slot}/${second}`, `cdr_lines_exceed_inputs:${slot}/${first}`, "above"].sort());
    await r.run("fp_mage", {}, GEAR, POT, "same");
    expect(r.state.notes.sort()).toEqual([`buff_lines_exceed_inputs:${slot}/${second}`, `cdr_lines_exceed_inputs:${slot}/${first}`, "above"].sort());
  });
});
