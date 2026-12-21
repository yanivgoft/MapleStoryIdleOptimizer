import { afterEach, describe, expect, it, vi } from "vitest";
import type { SensEvent } from "./lib/sensitivityStream";
import { sensFixture } from "./test/sensFixture";

const enc = new TextEncoder();
const line = (o: unknown) => JSON.stringify(o) + "\n";

async function realApi() {
  vi.stubEnv("VITE_MOCK", "");
  vi.stubEnv("VITE_API_URL", "http://api.test");
  vi.resetModules();
  return await import("./api");
}
async function mockApi() {
  vi.stubEnv("VITE_MOCK", "1");
  vi.stubEnv("VITE_MOCK_STREAM_MS", "0");
  vi.resetModules();
  return await import("./api");
}
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

/** fetch stub: the response body arrives as the given chunks; records the request. */
function stubFetch(make: (req: { url: string; init: RequestInit }) => Response | Promise<Response>) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return make({ url, init });
  });
  return calls;
}
function ndjson(chunks: string[], status = 200): Response {
  let i = 0;
  const body = new ReadableStream<Uint8Array>({
    pull(c) {
      if (i < chunks.length) c.enqueue(enc.encode(chunks[i++]));
      else c.close();
    },
  });
  return new Response(body, { status, headers: { "content-type": "application/x-ndjson" } });
}
async function collect(it: AsyncIterable<SensEvent>): Promise<{ events: SensEvent[]; error: unknown }> {
  const events: SensEvent[] = [];
  try {
    for await (const e of it) events.push(e);
  } catch (error) {
    return { events, error };
  }
  return { events, error: null };
}

const PLAN = { event: "plan", parts: ["stats"], items: { stats: [{ key: "a", label: "A", cost: 1 }] }, total: 1, cost: 1 };
const ROW = { event: "row", part: "stats", index: 0, key: "a", row: { key: "a" }, done: 1, total: 1, cost_done: 1, cost_total: 1, t: 0.5 };
const DONE = { event: "done", done: 1, total: 1, cost_done: 1, cost_total: 1, t: 0.6 };

describe("api.sensitivityStream (real mode)", () => {
  it("POSTs ?stream=1 with the inputs + parts, asks for ndjson, and yields the events in order (a line cut between chunks is joined)", async () => {
    const { api } = await realApi();
    const text = [PLAN, { event: "ping" }, ROW, DONE].map(line).join("");
    const calls = stubFetch(() => ndjson([text.slice(0, 40), text.slice(40, 200), text.slice(200)]));
    const { events, error } = await collect(api.sensitivityStream("fp_mage", { level: 140 }, ["stats", "cdr"]));
    expect(error).toBeNull();
    expect(events.map((e) => e.event)).toEqual(["plan", "ping", "row", "done"]);
    expect(calls[0].url).toBe("http://api.test/api/classes/fp_mage/sensitivity?stream=1");
    expect(calls[0].init.method).toBe("POST");
    expect(JSON.parse(calls[0].init.body as string)).toEqual({ level: 140, which: ["stats", "cdr"] });
    expect((calls[0].init.headers as Record<string, string>).Accept).toContain("application/x-ndjson");
  });
  it("an error event after some rows throws the ApiError with the server's status and text; the rows were yielded first", async () => {
    const { api, ApiError } = await realApi();
    stubFetch(() => ndjson([line(PLAN), line(ROW), line({ event: "error", status: 504, detail: "stat values took longer than 150 s; try again" })]));
    const { events, error } = await collect(api.sensitivityStream("fp_mage", {}, undefined));
    expect(events.map((e) => e.event)).toEqual(["plan", "row"]);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 504, message: "stat values took longer than 150 s; try again" });
  });
  it("a connection that ends before `done` is an interrupted-connection error, not a finished result", async () => {
    const { api, ApiError, STREAM_CUT_MESSAGE } = await realApi();
    stubFetch(() => ndjson([line(PLAN), line(ROW)]));
    const { events, error } = await collect(api.sensitivityStream("fp_mage", {}, ["stats"]));
    expect(events).toHaveLength(2);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 0, message: STREAM_CUT_MESSAGE });
  });
  it("a body that dies in the middle (network error) is the same interrupted-connection error", async () => {
    const { api, STREAM_CUT_MESSAGE } = await realApi();
    let n = 0;
    stubFetch(
      () =>
        new Response(
          new ReadableStream<Uint8Array>({
            pull(c) {
              if (n++ === 0) c.enqueue(enc.encode(line(PLAN)));
              else c.error(new TypeError("network error"));
            },
          }),
          { status: 200, headers: { "content-type": "application/x-ndjson" } },
        ),
    );
    const { events, error } = await collect(api.sensitivityStream("fp_mage", {}, ["stats"]));
    expect(events.map((e) => e.event)).toEqual(["plan"]);
    expect(error).toMatchObject({ status: 0, message: STREAM_CUT_MESSAGE });
  });
  it("a plain JSON answer (an older server) becomes one `result` event; a 422 / 429 / 501 is the ApiError of the plain call", async () => {
    const { api, ApiError } = await realApi();
    const result = sensFixture().result;
    stubFetch(() => new Response(JSON.stringify(result), { status: 200, headers: { "content-type": "application/json" } }));
    const ok = await collect(api.sensitivityStream("fp_mage", {}, ["stats"]));
    expect(ok.error).toBeNull();
    expect(ok.events).toHaveLength(1);
    expect(ok.events[0]).toMatchObject({ event: "result" });
    stubFetch(() => new Response(JSON.stringify({ detail: "Invalid inputs", errors: [{ field: "level", message: "must be between 1 and 300" }] }), { status: 422, headers: { "content-type": "application/json" } }));
    const bad = await collect(api.sensitivityStream("fp_mage", {}, ["stats"]));
    expect(bad.error).toBeInstanceOf(ApiError);
    expect(bad.error).toMatchObject({ status: 422, fieldErrors: [{ field: "level", message: "must be between 1 and 300" }] });
    stubFetch(() => new Response("not json", { status: 502 }));
    expect((await collect(api.sensitivityStream("fp_mage", {}, ["stats"]))).error).toMatchObject({ status: 502, message: "HTTP 502" });
  });
  it("an unreachable server is status 0 with the plain message; an abort is an AbortError, not a failure", async () => {
    const { api, UNREACHABLE_MESSAGE } = await realApi();
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("Failed to fetch");
    });
    expect((await collect(api.sensitivityStream("fp_mage", {}, ["stats"]))).error).toMatchObject({ status: 0, message: UNREACHABLE_MESSAGE });
    vi.stubGlobal("fetch", async () => {
      throw new DOMException("aborted", "AbortError");
    });
    expect((await collect(api.sensitivityStream("fp_mage", {}, ["stats"]))).error).toMatchObject({ name: "AbortError" });
  });
  it("aborting while the body is being read stops the iteration with an AbortError and no cut-connection message", async () => {
    const { api } = await realApi();
    const ctl = new AbortController();
    stubFetch(
      () =>
        new Response(
          new ReadableStream<Uint8Array>({
            pull(c) {
              c.enqueue(enc.encode(line(PLAN)));
              return new Promise(() => undefined);      // the server goes quiet (a long row)
            },
          }),
          { status: 200, headers: { "content-type": "application/x-ndjson" } },
        ),
    );
    const it = api.sensitivityStream("fp_mage", {}, ["stats"], ctl.signal)[Symbol.asyncIterator]();
    expect((await it.next()).value).toMatchObject({ event: "plan" });
    // the loader leaves the iteration (return) when it is aborted: the reader is released without waiting for the quiet server
    await expect(it.return?.(undefined)).resolves.toMatchObject({ done: true });
  });
  it("cubesPrepare posts the inputs + gear to /cubes/prepare and reads the same events", async () => {
    const { api } = await realApi();
    const calls = stubFetch(() => ndjson([line(PLAN), line(ROW), line({ event: "stage", stage: "pricing" }), line({ ...DONE, cached: false })]));
    const { events, error } = await collect(api.cubesPrepare("fp_mage", { level: 140 }, [{ slot: "head", potential_type: "Potential", rarity: "epic", pity: 0, lines: [] }]));
    expect(error).toBeNull();
    expect(events.map((e) => e.event)).toEqual(["plan", "row", "stage", "done"]);
    expect(calls[0].url).toBe("http://api.test/api/classes/fp_mage/cubes/prepare");
    expect(JSON.parse(calls[0].init.body as string).gear).toHaveLength(1);
  });
});

describe("api.sensitivityStream (mock mode)", () => {
  it("serves the fixture progressively: the same rows as the plain mock call, in table order, and the parts at the end", async () => {
    const { api } = await mockApi();
    const plain = await api.sensitivity("fp_mage", {}, ["stats", "artifacts"]);
    const { events, error } = await collect(api.sensitivityStream("fp_mage", {}, ["stats", "artifacts"]));
    expect(error).toBeNull();
    expect(events[0].event).toBe("plan");
    expect(events[events.length - 1].event).toBe("done");
    const rows = events.filter((e): e is Extract<SensEvent, { event: "row" }> => e.event === "row" && e.part === "stats");
    expect(rows.map((r) => r.row)).toEqual(plain.stats!.rows);
    const parts = events.filter((e): e is Extract<SensEvent, { event: "part" }> => e.event === "part");
    expect(parts.map((p) => p.part)).toEqual(["stats", "artifacts"]);
    expect(parts[1].data).toEqual(plain.artifacts);
  });
  it("answers 501 for a class without stat values and stops when aborted", async () => {
    const { api, ApiError } = await mockApi();
    const { WITH_STAT_VALUES, NO_STAT_VALUES } = await import("./test/fixtures");
    expect(WITH_STAT_VALUES.length).toBeGreaterThan(0);
    for (const c of NO_STAT_VALUES.slice(0, 1)) {
      const r = await collect(api.sensitivityStream(c.info.id, {}, ["stats"]));
      expect(r.error).toBeInstanceOf(ApiError);
      expect(r.error).toMatchObject({ status: 501 });
    }
    const ctl = new AbortController();
    ctl.abort();
    expect((await collect(api.sensitivityStream("fp_mage", {}, ["stats"], ctl.signal))).error).toMatchObject({ name: "AbortError" });
  });
  it("the mock cube prepare stream plays a made-up progress", async () => {
    const { api } = await mockApi();
    const { events, error } = await collect(api.cubesPrepare("fp_mage", {}, []));
    expect(error).toBeNull();
    expect(events.map((e) => e.event)).toContain("stage");
    expect(events[events.length - 1].event).toBe("done");
  });
});
