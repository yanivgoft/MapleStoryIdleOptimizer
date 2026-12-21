// Request controller of the Stat values tab, kept free of React so it can be unit-tested: asks the API only for the wanted parts that are not loaded yet for
// these inputs, aborts the in-flight request when newer INPUTS supersede it, merges the answers (a streamed answer part by part, its rows as they arrive), and turns
// 501 / 422 / other failures into a status.  Nothing that arrived is discarded on a failure.
import { ApiError } from "../api";
import type { InFlight, PartialRows, SensPart, SensProgress, SensitivityResult } from "./sensitivity";
import { loadedParts, mergeResult, missingParts } from "./sensitivity";
import type { SensEvent } from "./sensitivityStream";
import type { PoolStore } from "./poolStore";

export interface SensStatus {
  loading: boolean;
  unsupported: boolean; // 501: not modelled for this class
  error: string | null;
  fieldErrors: string[]; // 422 messages ("field: message")
  progress?: SensProgress | null; // the stream in flight (absent / null: nothing to show, or an old server that answers in one piece)
}

export interface Loaded {
  classId: string;
  key: string; // JSON of the inputs the result belongs to
  result: SensitivityResult; // COMPLETE parts only
}

export interface LoaderState {
  loaded: Loaded | null;
  inFlight: InFlight | null; // the rows of the part(s) being calculated (kept after an error: what arrived is still worth showing)
  status: SensStatus;
  unsupportedFor: string | null; // class the API answered 501 for (no point asking again)
}

/** One request: a promise of the whole answer (the plain API), or a stream of events (`api.sensitivityStream`). */
export type Fetcher = (classId: string, inputs: Record<string, unknown>, parts: SensPart[], signal: AbortSignal) => Promise<SensitivityResult> | AsyncIterable<SensEvent>;

export const IDLE: SensStatus = { loading: false, unsupported: false, error: null, fieldErrors: [], progress: null };

async function* single(answer: Promise<SensitivityResult>): AsyncGenerator<SensEvent> {
  yield { event: "result", result: await answer };
}

function isStream(x: unknown): x is AsyncIterable<SensEvent> {
  return typeof x === "object" && x !== null && Symbol.asyncIterator in x;
}

interface Run {
  classId: string;
  key: string;
  parts: SensPart[];
}

export class SensitivityLoader {
  state: LoaderState = { loaded: null, inFlight: null, status: IDLE, unsupportedFor: null };
  private ctl: AbortController | null = null;
  private run: Run | null = null; // the request in flight
  private target: { classId: string; key: string; wanted: SensPart[] } | null = null; // the latest thing asked for
  private followUp = false; // a part was asked for while another request for the same inputs was running: ask for it when that one ends
  requests = 0; // number of API calls made (tests)

  constructor(
    private fetcher: Fetcher,
    private onChange: (s: LoaderState) => void = () => undefined,
    /** the app's shared store of finished parts (lib/poolStore.ts): parts other tabs already loaded for identical inputs are not asked for again, what this loader finishes is put in */
    private pool: PoolStore | null = null,
  ) {}

  private set(patch: Partial<LoaderState>) {
    this.state = { ...this.state, ...patch };
    this.onChange(this.state);
  }

  /** Abort whatever is in flight (tab left, unmount).  What already arrived stays. */
  cancel() {
    this.ctl?.abort();
    this.ctl = null;
    this.run = null;
    this.followUp = false;
    if (this.state.status.loading) this.set({ status: { ...this.state.status, loading: false, progress: null } });
  }

  /** What the hook does on every change of its inputs: leave the tab (or no class / inputs yet) = abort and keep what arrived, else `load`.  A change of the WANTED parts alone must not abort a running
   *  stream (the hook therefore does not cancel in its effect cleanup, only on unmount). */
  sync(active: boolean, classId: string | null, key: string, wanted: SensPart[]) {
    if (!active || !classId || !key) this.cancel();
    else this.load(classId, key, wanted);
  }

  /** Make sure the `wanted` parts of `classId` / `key` (JSON inputs) are loaded; a no-op when they already are or when the running request will deliver them. */
  load(classId: string, key: string, wanted: SensPart[]) {
    if (this.state.unsupportedFor === classId) return;
    this.target = { classId, key, wanted };
    this.adopt(classId, key, wanted);
    const cur = this.state.loaded;
    const same = cur !== null && cur.classId === classId && cur.key === key;
    const todo = missingParts(same ? loadedParts(cur.result) : [], wanted);
    const run = this.run;
    if (run && run.classId === classId && run.key === key) {
      // the same inputs are already being calculated: never throw that work away for a new part - let it finish and ask for the rest afterwards
      if (todo.every((p) => run.parts.includes(p))) return;
      this.followUp = true;
      return;
    }
    if (!todo.length) {
      this.cancel();
      return;
    }
    this.start(classId, key, todo);
  }

  /** When the shared store holds EVERY wanted part that is not loaded yet (another tab loaded them for the same character / inputs), take them over: no request at all.  All or nothing: a
   *  part that is still missing means a request anyway, and the table that is there must not be replaced by a partial one. */
  private adopt(classId: string, key: string, wanted: SensPart[]) {
    if (!this.pool) return;
    const cur = this.state.loaded;
    const same = cur !== null && cur.classId === classId && cur.key === key;
    const todo = missingParts(same ? loadedParts(cur.result) : [], wanted);
    if (!todo.length) return;
    const inputs = JSON.parse(key) as Record<string, unknown>;
    const held = todo.map((p) => [p, this.pool!.getPart(classId, inputs, p)] as const);
    if (held.some(([, h]) => h === null)) return;
    let result = same ? cur.result : ({ ...held[0][1]!.header } as SensitivityResult);
    for (const [p, h] of held) result = { ...result, [p]: h!.data } as SensitivityResult;
    this.set({ loaded: { classId, key, result } });
  }

  private start(classId: string, key: string, todo: SensPart[]) {
    this.ctl?.abort();
    const ctl = (this.ctl = new AbortController());
    this.run = { classId, key, parts: todo };
    this.followUp = false;
    this.requests++;
    const prev = this.state.inFlight;
    const keep = prev !== null && prev.classId === classId && prev.key === key; // a retry resumes with the rows it already has
    this.set({ status: { ...IDLE, loading: true }, inFlight: keep ? prev : null });
    const answer = this.fetcher(classId, JSON.parse(key), todo, ctl.signal);
    void this.consume(isStream(answer) ? answer : single(answer), ctl, classId, key);
  }

  private async consume(source: AsyncIterable<SensEvent>, ctl: AbortController, classId: string, key: string) {
    try {
      for await (const ev of source) {
        if (ctl.signal.aborted) return;
        this.apply(ev, classId, key);
      }
      if (ctl.signal.aborted) return;
      this.run = null;
      this.ctl = null;
      this.set({ status: IDLE, inFlight: null });
      const t = this.target;
      if (this.followUp && t) {
        this.followUp = false;
        this.load(t.classId, t.key, t.wanted);
      }
    } catch (e: unknown) {
      if ((e as Error).name === "AbortError" || ctl.signal.aborted) return;
      this.run = null;
      this.ctl = null;
      this.followUp = false;
      if (e instanceof ApiError && e.status === 501) this.set({ unsupportedFor: classId, status: IDLE, inFlight: null });
      else if (e instanceof ApiError && e.status === 422) {
        this.set({
          status: { ...IDLE, error: "Some inputs are invalid - fix them on the Calculator tab.", fieldErrors: e.fieldErrors.map((f) => (f.field ? `${f.field}: ${f.message}` : f.message)) },
          inFlight: null,
        });
      } else this.set({ status: { ...IDLE, error: friendlyError(e) } }); // (the rows that arrived stay: `loaded` for finished parts, `inFlight` for the rest)
    }
  }

  private apply(ev: SensEvent, classId: string, key: string) {
    const s = this.state;
    switch (ev.event) {
      case "plan": {
        const prev = s.inFlight !== null && s.inFlight.classId === classId && s.inFlight.key === key ? s.inFlight : null;
        const rows: PartialRows = {};
        for (const p of ev.parts) if (prev?.rows[p]) (rows as Record<string, unknown>)[p] = prev.rows[p];
        const { event: _e, ...plan } = ev;
        this.set({
          inFlight: { classId, key, plan, header: prev?.header ?? null, rows },
          status: { ...s.status, progress: { stage: "preparing", done: 0, total: ev.total, fraction: 0, part: null, label: null } },
        });
        return;
      }
      case "base": {
        if (!s.inFlight) return;
        const { event: _e, t: _t, ...header } = ev;
        this.set({ inFlight: { ...s.inFlight, header }, status: { ...s.status, progress: s.status.progress ? { ...s.status.progress, stage: "calculating" } : s.status.progress } });
        return;
      }
      case "row": {
        const f = s.inFlight;
        if (!f) return;
        const list = [...((f.rows[ev.part] as unknown[] | undefined) ?? new Array(f.plan.items[ev.part]?.length ?? 0).fill(undefined))];
        list[ev.index] = ev.row;
        const progress: SensProgress = {
          stage: "calculating",
          done: ev.done,
          total: ev.total,
          fraction: ev.cost_total > 0 ? Math.min(1, ev.cost_done / ev.cost_total) : ev.total > 0 ? ev.done / ev.total : 0,
          part: ev.part,
          label: f.plan.items[ev.part]?.[ev.index]?.label ?? null,
        };
        this.set({ inFlight: { ...f, rows: { ...f.rows, [ev.part]: list } }, status: { ...s.status, progress } });
        return;
      }
      case "part": {
        const f = s.inFlight;
        const header = f?.header ?? null;
        const prev = s.loaded;
        const merge = prev !== null && prev.classId === classId && prev.key === key;
        const base = merge ? prev.result : header ? ({ ...header } as SensitivityResult) : null;
        if (!base) return; // (a part before the baseline: the server never does that)
        const result = { ...base, [ev.part]: ev.data } as SensitivityResult;
        this.pool?.putPart(classId, JSON.parse(key), ev.part, header ?? base, ev.data);
        const rows = f ? { ...f.rows } : {};
        delete rows[ev.part];
        this.set({ loaded: { classId, key, result }, inFlight: f ? { ...f, rows } : null });
        return;
      }
      case "result": {
        const prev = s.loaded;
        const merge = prev !== null && prev.classId === classId && prev.key === key;
        this.pool?.putResult(classId, JSON.parse(key), ev.result, loadedParts(ev.result));
        this.set({ loaded: { classId, key, result: merge ? mergeResult(prev.result, ev.result) : ev.result } });
        return;
      }
      case "error":
        throw new ApiError(ev.status, ev.detail);
      default:
        return; // done / ping: the end of the iteration is what finishes a request
    }
  }
}

/** Message of a failed request (429 / 504 get a hint; everything else shows the API's own text). */
export function friendlyError(e: unknown): string {
  if (e instanceof ApiError && e.status === 429) return `Too many stat-value requests in a short time (${e.message}). Wait a few seconds and try again.`;
  if (e instanceof ApiError && e.status === 504) return `${e.message}.`;
  return (e as Error).message || "Request failed.";
}
