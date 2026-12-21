import { describe, expect, it } from "vitest";
import { ApiError } from "../api";
import type { SensPart, StatRow } from "./sensitivity";
import { sensFixture } from "../test/sensFixture";
import { SensitivityLoader, type Fetcher, type LoaderState } from "./sensitivityLoader";
import type { SensEvent } from "./sensitivityStream";

const { result: FX } = sensFixture();
const tick = () => new Promise((r) => setTimeout(r, 0));
const K1 = JSON.stringify({ level: 140 });
const K2 = JSON.stringify({ level: 141 });

const ITEMS = FX.stats!.rows.slice(0, 4).map((r) => ({ key: r.key, label: r.label, cost: 1 }));
const ART = FX.artifacts!.rows.slice(0, 3).map((r) => ({ key: r.key, label: r.label, cost: 1 }));
const header = { class_id: "fp_mage", content_type: "World Boss", baseline_total: 1, baseline_boss_total: 1, baseline_normal_total: 1, normal_weight: 0, semantics: "workbook" };
const statRow = (i: number) => FX.stats!.rows[i] as StatRow;

/** A stream the test feeds by hand: `push` an event, `end` / `fail` it. */
function hand() {
  const calls: { classId: string; inputs: Record<string, unknown>; parts: SensPart[]; signal: AbortSignal; push: (e: SensEvent) => void; end: () => void; fail: (e: unknown) => void }[] = [];
  const fetcher: Fetcher = (classId, inputs, parts, signal) => {
    const queue: SensEvent[] = [];
    let wake: (() => void) | null = null;
    let closed = null as { error?: unknown } | null;
    const notify = () => {
      wake?.();
      wake = null;
    };
    calls.push({
      classId,
      inputs,
      parts,
      signal,
      push: (e) => (queue.push(e), notify()),
      end: () => ((closed = {}), notify()),
      fail: (e) => ((closed = { error: e }), notify()),
    });
    signal.addEventListener("abort", () => ((closed = { error: new DOMException("aborted", "AbortError") }), notify()));
    return (async function* () {
      for (;;) {
        if (queue.length) yield queue.shift()!;
        else if (closed) {
          if (closed.error) throw closed.error;
          return;
        } else await new Promise<void>((r) => (wake = r));
      }
    })();
  };
  return { calls, fetcher };
}

const plan = (parts: SensPart[] = ["stats"]): SensEvent => ({
  event: "plan",
  parts,
  items: { ...(parts.includes("stats") ? { stats: ITEMS } : {}), ...(parts.includes("artifacts") ? { artifacts: ART } : {}) },
  total: (parts.includes("stats") ? ITEMS.length : 0) + (parts.includes("artifacts") ? ART.length : 0),
  cost: 10,
});
const base = (): SensEvent => ({ event: "base", ...header, t: 1 });
const row = (part: SensPart, index: number, done: number, total = 4, costDone = done, row: unknown = statRow(index)): SensEvent => ({
  event: "row",
  part,
  index,
  key: ITEMS[index]?.key ?? "k",
  row,
  done,
  total,
  cost_done: costDone,
  cost_total: 10,
  t: 2,
});
const part = (p: SensPart, data: unknown, done: number, total = 4): SensEvent => ({ event: "part", part: p, data, done, total, cost_done: done, cost_total: 10, t: 3 });
const done = (n = 4): SensEvent => ({ event: "done", done: n, total: n, cost_done: 10, cost_total: 10, t: 4 });

describe("SensitivityLoader with a stream", () => {
  it("plan -> preparing, baseline -> calculating, rows land in table order with progress, the part event completes the table", async () => {
    const m = hand();
    const seen: LoaderState[] = [];
    const l = new SensitivityLoader(m.fetcher, (s) => seen.push(s));
    l.load("fp_mage", K1, ["stats"]);
    expect(l.state.status).toMatchObject({ loading: true, progress: null });
    m.calls[0].push(plan());
    await tick();
    expect(l.state.status.progress).toMatchObject({ stage: "preparing", done: 0, total: 4, fraction: 0 });
    expect(l.state.inFlight!.plan.items.stats).toHaveLength(4);
    m.calls[0].push(base());
    await tick();
    expect(l.state.status.progress!.stage).toBe("calculating");
    expect(l.state.inFlight!.header).toMatchObject({ class_id: "fp_mage", content_type: "World Boss" });
    m.calls[0].push(row("stats", 2, 1, 4, 2.5));      // rows may arrive in any order (cheap ones first)
    await tick();
    expect(l.state.inFlight!.rows.stats![2]).toEqual(statRow(2));
    expect(l.state.inFlight!.rows.stats![0]).toBeUndefined();
    expect(l.state.status.progress).toMatchObject({ stage: "calculating", done: 1, total: 4, fraction: 0.25, part: "stats", label: ITEMS[2].label });
    m.calls[0].push(row("stats", 0, 2, 4, 5));
    await tick();
    expect(l.state.status.progress!.fraction).toBe(0.5);
    expect(l.state.loaded).toBeNull();                                  // nothing is COMPLETE yet
    m.calls[0].push(part("stats", { rows: FX.stats!.rows.slice(0, 4) }, 4));
    await tick();
    expect(l.state.loaded!.result.stats!.rows).toHaveLength(4);
    expect(l.state.loaded!.result.content_type).toBe("World Boss");
    expect(l.state.inFlight!.rows.stats).toBeUndefined();               // the rows moved into the complete part
    m.calls[0].push(done());
    m.calls[0].end();
    await tick();
    expect(l.state.status).toMatchObject({ loading: false, error: null, progress: null });
    expect(l.state.inFlight).toBeNull();
    expect(l.requests).toBe(1);
    expect(seen.filter((s) => s.status.progress).length).toBeGreaterThan(3);
  });

  it("an error keeps every row and finished part that arrived, shows the error, and a retry resumes the same inputs", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats", "artifacts"]);
    m.calls[0].push(plan(["stats", "artifacts"]));
    m.calls[0].push(base());
    m.calls[0].push(row("stats", 1, 1, 7));
    m.calls[0].push(part("stats", { rows: FX.stats!.rows.slice(0, 4) }, 4, 7));
    m.calls[0].push(row("artifacts", 0, 5, 7, 6, FX.artifacts!.rows[0]));
    await tick();
    m.calls[0].fail(new ApiError(504, "stat values took longer than 150 s; try again"));
    await tick();
    expect(l.state.status).toMatchObject({ loading: false, error: "stat values took longer than 150 s; try again.", progress: null });
    expect(l.state.loaded!.result.stats).toBeDefined();                  // the finished part stays
    expect(l.state.inFlight!.rows.artifacts![0]).toEqual(FX.artifacts!.rows[0]);       // and the rows of the unfinished one
    // retry (the hook calls load again): only what is missing is asked for, the old rows stay until the new ones replace them
    l.load("fp_mage", K1, ["stats", "artifacts"]);
    expect(m.calls[1].parts).toEqual(["artifacts"]);
    expect(l.state.status.error).toBeNull();
    expect(l.state.inFlight!.rows.artifacts![0]).toEqual(FX.artifacts!.rows[0]);
    m.calls[1].push(plan(["artifacts"]));
    await tick();
    expect(l.state.inFlight!.rows.artifacts![0]).toEqual(FX.artifacts!.rows[0]);
  });

  it("a cut connection (status 0) before any row also leaves the status with the message and no rows", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats"]);
    m.calls[0].push(plan());
    await tick();
    m.calls[0].fail(new ApiError(0, "The connection to the calculator server was interrupted before the stat values finished."));
    await tick();
    expect(l.state.status.error).toContain("interrupted");
    expect(l.state.loaded).toBeNull();
    expect(Object.keys(l.state.inFlight!.rows)).toEqual([]);
  });

  it("changed inputs abort the stream, drop its rows and ignore whatever the old stream still delivers; the previous COMPLETE result stays (stale) meanwhile", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats"]);
    m.calls[0].push(plan());
    m.calls[0].push(base());
    m.calls[0].push(part("stats", { rows: FX.stats!.rows.slice(0, 4) }, 4));
    m.calls[0].push(done());
    m.calls[0].end();
    await tick();
    expect(l.state.loaded!.key).toBe(K1);
    l.load("fp_mage", K2, ["stats"]);
    expect(m.calls[0].signal.aborted).toBe(false);                       // (already finished: nothing to abort)
    m.calls[1].push(plan());
    m.calls[1].push(base());
    m.calls[1].push(row("stats", 0, 1));
    await tick();
    expect(l.state.loaded!.key).toBe(K1);                                // the old table is still there ...
    expect(l.state.inFlight!.key).toBe(K2);                              // ... and the new rows are arriving next to it
    l.load("fp_mage", K1 + " ", ["stats"]);                              // yet another change while the second stream runs
    expect(m.calls[1].signal.aborted).toBe(true);
    expect(l.state.inFlight).toBeNull();
    m.calls[1].push(row("stats", 1, 2));                                  // a late row of the aborted stream
    await tick();
    expect(l.state.inFlight).toBeNull();
    expect(l.requests).toBe(3);
  });

  it("asking for another part while the same inputs are being calculated does not throw the work away: it is requested after the first stream ends", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats"]);
    m.calls[0].push(plan());
    m.calls[0].push(base());
    m.calls[0].push(row("stats", 0, 1));
    await tick();
    l.load("fp_mage", K1, ["stats", "cdr"]);                             // the user opened a section
    l.load("fp_mage", K1, ["stats", "cdr"]);                              // (a repeated call changes nothing)
    expect(m.calls).toHaveLength(1);
    expect(m.calls[0].signal.aborted).toBe(false);
    expect(l.state.inFlight!.rows.stats![0]).toEqual(statRow(0));
    m.calls[0].push(part("stats", { rows: FX.stats!.rows.slice(0, 4) }, 4));
    m.calls[0].push(done());
    m.calls[0].end();
    await tick();
    await tick();
    expect(m.calls).toHaveLength(2);
    expect(m.calls[1].parts).toEqual(["cdr"]);
    expect(l.state.status.loading).toBe(true);
    expect(l.state.loaded!.result.stats).toBeDefined();
  });

  it("closing the section again before the stream ends cancels the follow-up request", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats"]);
    m.calls[0].push(plan());
    m.calls[0].push(base());
    await tick();
    l.load("fp_mage", K1, ["stats", "cdr"]);
    l.load("fp_mage", K1, ["stats"]);                                     // the section was closed again: its part is not wanted any more
    m.calls[0].push(part("stats", { rows: FX.stats!.rows.slice(0, 4) }, 4));
    m.calls[0].push(done());
    m.calls[0].end();
    await tick();
    await tick();
    expect(m.calls).toHaveLength(1);
  });

  it("a request for a part that is inside the running stream is a no-op; leaving the tab aborts and keeps what arrived", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats", "artifacts"]);
    m.calls[0].push(plan(["stats", "artifacts"]));
    m.calls[0].push(base());
    m.calls[0].push(row("stats", 0, 1, 7));
    await tick();
    l.load("fp_mage", K1, ["artifacts"]);
    expect(l.requests).toBe(1);
    l.cancel();
    expect(m.calls[0].signal.aborted).toBe(true);
    expect(l.state.status).toMatchObject({ loading: false, progress: null, error: null });
    expect(l.state.inFlight!.rows.stats![0]).toEqual(statRow(0));
  });

  it("sync (what the hook runs on every change): a change of the wanted parts alone keeps the stream, leaving the tab aborts it, coming back resumes with the rows it has", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.sync(true, "fp_mage", K1, ["stats", "artifacts"]);
    m.calls[0].push(plan(["stats", "artifacts"]));
    m.calls[0].push(base());
    m.calls[0].push(row("stats", 0, 1, 7));
    await tick();
    l.sync(true, "fp_mage", K1, ["stats", "artifacts", "cdr"]);           // a section was opened
    expect(m.calls[0].signal.aborted).toBe(false);
    expect(m.calls).toHaveLength(1);
    l.sync(false, "fp_mage", K1, ["stats", "artifacts"]);                 // the tab was left
    expect(m.calls[0].signal.aborted).toBe(true);
    expect(l.state.inFlight!.rows.stats![0]).toEqual(statRow(0));
    l.sync(true, "fp_mage", K1, ["stats", "artifacts"]);                  // and entered again
    expect(m.calls).toHaveLength(2);
    expect(l.state.inFlight!.rows.stats![0]).toEqual(statRow(0));
    l.sync(true, null, K1, ["stats"]);                                    // no class yet
    expect(m.calls[1].signal.aborted).toBe(true);
    l.sync(true, "fp_mage", "", ["stats"]);                               // no inputs yet
    expect(m.calls).toHaveLength(2);
  });

  it("a plain (non-streamed) answer is merged like before: one `result` event", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats"]);
    m.calls[0].push({ event: "result", result: { ...FX, artifacts: undefined, companions: undefined, summon_time: undefined, cdr: undefined } });
    m.calls[0].end();
    await tick();
    expect(l.state.loaded!.result.stats).toBeDefined();
    expect(l.state.status).toMatchObject({ loading: false, error: null });
  });

  it("422 and 501 on a stream: the field list / the unsupported mark, nothing kept", async () => {
    const m = hand();
    const l = new SensitivityLoader(m.fetcher);
    l.load("fp_mage", K1, ["stats"]);
    m.calls[0].fail(new ApiError(422, "Invalid inputs", [{ field: "level", message: "must be between 1 and 300" }]));
    await tick();
    expect(l.state.status.fieldErrors).toEqual(["level: must be between 1 and 300"]);
    l.load("hero", K1, ["stats"]);
    m.calls[1].fail(new ApiError(501, "stat values are not modelled for this class yet"));
    await tick();
    expect(l.state.unsupportedFor).toBe("hero");
    expect(l.state.inFlight).toBeNull();
  });
});
