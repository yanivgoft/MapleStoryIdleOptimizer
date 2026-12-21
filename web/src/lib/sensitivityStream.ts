// Streamed stat values (POST .../sensitivity?stream=1, NDJSON): event types, the NDJSON reader and the mock-mode event source.  React-free, covered by
// sensitivityStream.test.ts.  The wire format is documented in api/README.md "Streamed stat values".
import type { SensPart, SensitivityResult } from "./sensitivity";
import { SENS_PARTS } from "./sensitivity";

export interface PlanItem {
  key: string | number; // the row's key: stat key / artifact id / companion name / summon total % / CDR value
  label: string;
  cost: number; // estimated work, relative units (a progress bar only)
}

export interface SensPlan {
  parts: SensPart[];
  items: Partial<Record<SensPart, PlanItem[]>>; // every row of every part in TABLE order
  total: number; // rows in all
  cost: number;
}

export type SensHeader = Pick<SensitivityResult, "class_id" | "content_type" | "baseline_total" | "baseline_boss_total" | "baseline_normal_total" | "normal_weight" | "semantics"> & {
  typed_notes?: string[];
};

export interface Counters {
  done: number; // rows finished, all parts
  total: number;
  cost_done: number;
  cost_total: number;
  t: number; // seconds since the stream started
}

export type SensEvent =
  | ({ event: "plan" } & SensPlan)
  | ({ event: "base" } & SensHeader & { t: number })
  | ({ event: "row"; part: SensPart; index: number; key: string | number; row: unknown } & Counters)
  | ({ event: "part"; part: SensPart; data: unknown } & Counters)
  | ({ event: "done"; cached?: boolean; pool?: unknown } & Counters) // `pool`: the server's signed hint of the finished character (lib/poolStore.ts), kept by api.ts
  | { event: "stage"; stage: "pricing" } // POST .../cubes/prepare only: the stat values are in, the pricing model is being built
  | { event: "ping" }
  | { event: "error"; status: number; detail: string }
  | { event: "result"; result: SensitivityResult }; // client-side only: the server answered with the plain (non-streamed) JSON

const KINDS = new Set(["plan", "base", "row", "part", "done", "stage", "ping", "error"]);

/** A parsed NDJSON line as an event; null for a line that is not one of ours (a newer server's event type is ignored, not fatal). */
export function toEvent(obj: unknown): SensEvent | null {
  if (typeof obj !== "object" || obj === null) return null;
  const e = obj as { event?: unknown; part?: unknown };
  if (typeof e.event !== "string" || !KINDS.has(e.event)) return null;
  if ((e.event === "row" || e.event === "part") && !SENS_PARTS.includes(e.part as SensPart)) return null;
  return obj as SensEvent;
}

/** The JSON lines of an NDJSON byte stream, as they complete: a line split across two chunks is joined, a last line without a newline is still read, blank lines are skipped.
 *  A line that is not valid JSON throws (a broken stream must not be taken for a finished one). */
export async function* readNdjson(body: ReadableStream<Uint8Array>): AsyncGenerator<unknown> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let nl = buffer.indexOf("\n");
      while (nl >= 0) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        if (line) yield JSON.parse(line);
        nl = buffer.indexOf("\n");
      }
      if (done) break;
    }
    const rest = buffer.trim();
    if (rest) yield JSON.parse(rest);
  } finally {
    reader.cancel().catch(() => undefined); // (a no-op once the stream ended; stops the download when the consumer leaves early)
    reader.releaseLock();
  }
}

/** Row keys / labels of the parts of a finished result, the way the server's plan lists them (mock mode and tests). */
export function planOfResult(result: SensitivityResult, parts: SensPart[]): SensPlan {
  const items: SensPlan["items"] = {};
  const take = (part: SensPart, rows: { key: string | number; label: string }[]) => (items[part] = rows.map((r) => ({ ...r, cost: 1 })));
  if (parts.includes("stats") && result.stats) take("stats", result.stats.rows.map((r) => ({ key: r.key, label: r.label })));
  if (parts.includes("artifacts") && result.artifacts) take("artifacts", result.artifacts.rows.map((r) => ({ key: r.key, label: r.label })));
  if (parts.includes("companions") && result.companions) take("companions", result.companions.rows.map((r) => ({ key: r.name, label: r.name })));
  if (parts.includes("summon_time") && result.summon_time) take("summon_time", result.summon_time.rows.map((r) => ({ key: r.total_pct, label: `+${r.total_pct}%` })));
  if (parts.includes("cdr") && result.cdr) take("cdr", result.cdr.rows.map((r) => ({ key: r.cdr, label: `${r.cdr}%` })));
  const have = SENS_PARTS.filter((p) => items[p]);
  const total = have.reduce((n, p) => n + items[p]!.length, 0);
  return { parts: have, items, total, cost: total };
}

/** The events of a finished result as a stream (what the mock API serves): plan, base, every row (with `delayMs` between them, abortable), every part, done. */
export async function* eventsOfResult(result: SensitivityResult, parts: SensPart[], delayMs = 0, signal?: AbortSignal): AsyncGenerator<SensEvent> {
  const plan = planOfResult(result, parts);
  const { class_id, content_type, baseline_total, baseline_boss_total, baseline_normal_total, normal_weight, semantics } = result;
  const pause = () => new Promise<void>((r) => setTimeout(r, delayMs));
  const check = () => {
    if (signal?.aborted) throw new DOMException("aborted", "AbortError");
  };
  yield { event: "plan", ...plan };
  yield { event: "base", class_id, content_type, baseline_total, baseline_boss_total, baseline_normal_total, normal_weight, semantics, t: 0 };
  let done = 0;
  const order = plan.parts.flatMap((part) => (plan.items[part] ?? []).map((_item, index) => ({ part, index })));
  const rows = (part: SensPart) => (result[part] as { rows: unknown[] }).rows;
  const left: Record<string, number> = Object.fromEntries(plan.parts.map((p) => [p, plan.items[p]!.length]));
  for (const { part, index } of order) {
    if (delayMs > 0) await pause();
    check();
    done++;
    const c = { done, total: plan.total, cost_done: done, cost_total: plan.cost, t: 0 };
    yield { event: "row", part, index, key: plan.items[part]![index].key, row: rows(part)[index], ...c };
    if (--left[part] === 0) yield { event: "part", part, data: result[part], ...c };
  }
  yield { event: "done", done, total: plan.total, cost_done: done, cost_total: plan.cost, t: 0 };
}

/** A short made-up `cubes/prepare` stream for mock mode: 12 rows, the pricing stage, done. */
export async function* eventsOfPrepare(delayMs = 0, signal?: AbortSignal): AsyncGenerator<SensEvent> {
  const total = 12;
  const pause = () => new Promise<void>((r) => setTimeout(r, delayMs));
  const check = () => {
    if (signal?.aborted) throw new DOMException("aborted", "AbortError");
  };
  const items = Array.from({ length: total }, (_v, i) => ({ key: `row${i}`, label: `Row ${i + 1}`, cost: 1 }));
  yield { event: "plan", parts: ["stats"], items: { stats: items }, total, cost: total };
  for (let i = 0; i < total; i++) {
    if (delayMs > 0) await pause();
    check();
    yield { event: "row", part: "stats", index: i, key: items[i].key, row: {}, done: i + 1, total, cost_done: i + 1, cost_total: total, t: 0 };
  }
  yield { event: "stage", stage: "pricing" };
  if (delayMs > 0) await pause();
  check();
  yield { event: "done", done: total, total, cost_done: total, cost_total: total, t: 0, cached: false };
}
