// Calculate-button controller of the Cubes tab (React-free, unit-tested): first PREPARES the character's prices (one streamed request that reports progress; the server
// builds the shared pricing there instead of inside the first chunk), then sends the rows chunk by chunk (each request = a few slots), merging the answers as they arrive
// so the ranking fills in progressively, and supports cancel.  A failure keeps the rows received so far.  A run covers the rows it is given (the chosen track(s)); rows of an
// EARLIER run for the very same inputs + gear (`key`) that are not part of this run stay in the result, marked `kept` ("not recalculated"): they are still valid.
import { ApiError } from "../api";
import { type RequestStatus, IDLE_STATUS, isAbort, statusOf } from "./liveRequest";
import type { SensEvent } from "./sensitivityStream";
import type { CubeRow, CubesResult, GearPayloadRow, RowRef } from "./cubes";
import { CUBES_CHUNK_ROWS, chunk, gearKey, rowKey } from "./cubes";
import type { WeightsUsed } from "../types";

export type RunPhase = "idle" | "running" | "done" | "cancelled" | "error";

/** The preparing stage of a run: `rows` = the character's stat values are being calculated (counts), `pricing` = the pricing model is being built, `starting` = nothing reported yet. */
export interface PrepareProgress {
  stage: "starting" | "rows" | "pricing";
  done: number;
  total: number;
  fraction: number; // 0..1 of the estimated work of the rows
}

export interface RunState {
  phase: RunPhase;
  prepare: PrepareProgress | null; // while the prices are being prepared (before the first cube row is asked for)
  done: number; // rows received
  total: number; // rows asked for
  rows: CubeRow[]; // in arrival order (rank them with rankRows): the rows carried over from an earlier run for the same key (`kept`), then this run's
  /** `rowKey`s of the rows in `rows` that this run did NOT calculate: carried over from an earlier run with the same `key` (inputs + gear), still valid but not refreshed */
  kept: string[];
  baseline: number | null; // the DPS the EVs are measured against (the pricing's baseline; never shown)
  /** the boss / pack weights the pricing blended with (the long-term band: `longTermNote`); absent until a chunk arrived / in older answers */
  weights?: WeightsUsed | null;
  /** `skill_level_pricing` of the answer (`skillLevelNote`); absent until a chunk arrived / in older answers */
  skillLevels?: string | null;
  notes: string[];
  status: RequestStatus; // error / 501 / 422 of a failed chunk
  key: string | null; // JSON of what this run was computed for (inputs + gear): compare with the current one to show "outdated"
}

export const IDLE_RUN: RunState = { phase: "idle", prepare: null, done: 0, total: 0, rows: [], kept: [], baseline: null, notes: [], status: IDLE_STATUS, key: null };

/** The row a tagged note ("cdr_lines_exceed_inputs:head/Potential") is about, as a `rowKey`; null for a note about the whole result. */
function noteRowKey(note: string): string | null {
  const m = /:([a-z0-9-]+)\/([A-Za-z ]+)$/.exec(note);
  return m ? gearKey(m[1], m[2]) : null;
}

export type CubesFetcher = (classId: string, inputs: Record<string, unknown>, gear: GearPayloadRow[], only: RowRef[], signal: AbortSignal) => Promise<CubesResult>;

/** The preparing request: a stream of events (`api.cubesPrepare`); optional - without it the first chunk builds the prices, as before. */
export type PrepareFetcher = (classId: string, inputs: Record<string, unknown>, gear: GearPayloadRow[], signal: AbortSignal) => AsyncIterable<SensEvent>;

export class CubesRunner {
  state: RunState = IDLE_RUN;
  requests = 0; // API calls made (tests)
  private ctl: AbortController | null = null;

  constructor(
    private fetcher: CubesFetcher,
    private onChange: (s: RunState) => void = () => undefined,
    private prepare: PrepareFetcher | null = null,
  ) {}

  private set(patch: Partial<RunState>) {
    this.state = { ...this.state, ...patch };
    this.onChange(this.state);
  }

  get running() {
    return this.state.phase === "running";
  }

  cancel() {
    if (!this.ctl) return;
    this.ctl.abort();
    this.ctl = null;
    if (this.state.phase === "running") this.set({ phase: "cancelled", prepare: null });
  }

  reset() {
    this.cancel();
    this.set({ ...IDLE_RUN });
  }

  private onPrepareEvent(ev: SensEvent) {
    const p = this.state.prepare ?? { stage: "starting" as const, done: 0, total: 0, fraction: 0 };
    if (ev.event === "plan") this.set({ prepare: { stage: "rows", done: 0, total: ev.total, fraction: 0 } });
    else if (ev.event === "row") this.set({ prepare: { stage: "rows", done: ev.done, total: ev.total, fraction: ev.cost_total > 0 ? Math.min(1, ev.cost_done / ev.cost_total) : 0 } });
    else if (ev.event === "stage") this.set({ prepare: { ...p, stage: "pricing", fraction: 1 } });
  }

  /** Start a run (an unfinished one is cancelled).  Resolves when it finishes, fails or is cancelled. */
  async run(classId: string, inputs: Record<string, unknown>, gear: GearPayloadRow[], rows: RowRef[], key: string, chunkRows = CUBES_CHUNK_ROWS): Promise<void> {
    this.ctl?.abort();
    const ctl = (this.ctl = new AbortController());
    // rows of the other track from a run for the SAME inputs + gear stay (not recalculated); with any other key everything is dropped, as before
    const asked = new Set(rows.map(rowKey));
    const carried = this.state.key === key ? this.state.rows.filter((r) => !asked.has(rowKey(r))) : [];
    const carriedKeys = new Set(carried.map(rowKey));
    const carriedNotes = carried.length ? this.state.notes.filter((n) => { const k = noteRowKey(n); return k === null || carriedKeys.has(k); }) : [];
    this.set({ phase: "running", prepare: null, done: 0, total: rows.length, rows: carried, kept: [...carriedKeys], baseline: carried.length ? this.state.baseline : null, weights: carried.length ? this.state.weights ?? null : null, skillLevels: carried.length ? this.state.skillLevels ?? null : null, notes: carriedNotes, status: IDLE_STATUS, key });
    if (this.prepare && rows.length > 0) {
      this.set({ prepare: { stage: "starting", done: 0, total: 0, fraction: 0 } });
      try {
        for await (const ev of this.prepare(classId, inputs, gear, ctl.signal)) {
          if (ctl.signal.aborted) return;
          this.onPrepareEvent(ev);
        }
      } catch (e) {
        if (ctl.signal.aborted || isAbort(e)) return;
        // a server without the preparing step (404 / 405): the first chunk builds the prices as it always did.  Any other failure stops the run like a failed chunk.
        if (!(e instanceof ApiError && (e.status === 404 || e.status === 405))) {
          this.ctl = null;
          this.set({ phase: "error", prepare: null, status: statusOf(e, "cube") });
          return;
        }
      }
      if (ctl.signal.aborted) return;
      this.set({ prepare: null });
    }
    const byKey = new Map<string, CubeRow>();
    for (const part of chunk(rows, chunkRows)) {
      let res: CubesResult;
      try {
        this.requests++;
        res = await this.fetcher(classId, inputs, gear, part, ctl.signal);
      } catch (e) {
        if (ctl.signal.aborted || isAbort(e)) return;
        this.ctl = null;
        this.set({ phase: "error", status: statusOf(e, "cube") });
        return;
      }
      if (ctl.signal.aborted) return;
      for (const r of res.rows) byKey.set(rowKey(r), r);
      const notes = new Set([...this.state.notes, ...res.notes]);
      this.set({ rows: [...carried, ...byKey.values()], done: byKey.size, baseline: res.baseline_total, weights: res.weights_used ?? this.state.weights ?? null, skillLevels: res.skill_level_pricing ?? this.state.skillLevels ?? null, notes: [...notes] });
    }
    this.ctl = null;
    this.set({ phase: "done" });
  }
}
