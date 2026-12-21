// The server's signed pool hint (api/hint.py) on the client: kept from the answers that carry it, sent back with the cube / equipment / potentials requests of the SAME character only.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SensEvent } from "./lib/sensitivityStream";

const enc = new TextEncoder();
const line = (o: unknown) => JSON.stringify(o) + "\n";
const HINT = { v: 1, cls: "fp_mage", k: "abc", sig: "deadbeef" };
const INPUTS = { level: 122, flat_attack: 5, total_mp: 12000 };

async function realApi() {
  vi.stubEnv("VITE_MOCK", "");
  vi.stubEnv("VITE_API_URL", "http://api.test");
  vi.resetModules();
  const api = await import("./api");
  const pool = await import("./lib/poolStore");
  pool.appPool.clear();
  return { ...api, appPool: pool.appPool };
}
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function stubFetch(make: (req: { url: string; body: Record<string, unknown> }) => Response) {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const req = { url, body: JSON.parse(String(init.body)) as Record<string, unknown> };
    calls.push(req);
    return make(req);
  });
  return calls;
}
const json = (o: unknown) => new Response(JSON.stringify(o), { status: 200, headers: { "content-type": "application/json" } });
function ndjson(lines: unknown[]): Response {
  let i = 0;
  const body = new ReadableStream<Uint8Array>({
    pull(c) {
      if (i < lines.length) c.enqueue(enc.encode(line(lines[i++])));
      else c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "content-type": "application/x-ndjson" } });
}
async function drain(it: AsyncIterable<SensEvent>) {
  for await (const e of it) void e;
}
const DONE = { event: "done", done: 0, total: 0, cost_done: 0, cost_total: 0, t: 0 };
const EQ = { current: { attack: 0, lines: [] }, new: { attack: 0, lines: [] } };

describe("pool hint on the client", () => {
  it("the Stat values stream's done event hint is sent with the next equipment / potentials / cubes request of the same character", async () => {
    const { api } = await realApi();
    const calls = stubFetch((req) => (req.url.includes("stream=1") ? ndjson([{ event: "plan", parts: ["stats"], items: { stats: [] }, total: 0, cost: 0 }, { ...DONE, pool: HINT }]) : json({ rows: [], notes: [] })));
    await drain(api.sensitivityStream("fp_mage", { ...INPUTS, artifact_stars: { a: 5 } }, ["stats", "artifacts"]));
    await api.equipmentCompare("fp_mage", INPUTS, EQ);
    await api.artifactPotentials("fp_mage", INPUTS, {});
    await api.cubes("fp_mage", INPUTS, [], []);
    await drain(api.cubesPrepare("fp_mage", INPUTS, []));
    const sent = calls.slice(1).map((c) => c.body.pool_hint);
    expect(sent).toEqual([HINT, HINT, HINT, HINT]);
    expect(calls[0].body.pool_hint).toBeUndefined();
  });
  it("is not sent for another character (a changed input), nor before any server answer carried one", async () => {
    const { api } = await realApi();
    const calls = stubFetch((req) => (req.url.includes("stream=1") ? ndjson([{ ...DONE, pool: HINT }]) : json({})));
    await api.equipmentCompare("fp_mage", INPUTS, EQ);
    expect(calls[0].body.pool_hint).toBeUndefined();
    await drain(api.sensitivityStream("fp_mage", INPUTS, ["stats"]));
    await api.equipmentCompare("fp_mage", { ...INPUTS, flat_attack: 6 }, EQ);
    await api.equipmentCompare("hero", INPUTS, EQ);
    expect(calls[2].body.pool_hint).toBeUndefined();
    expect(calls[3].body.pool_hint).toBeUndefined();
    await api.equipmentCompare("fp_mage", INPUTS, EQ);
    expect(calls[4].body.pool_hint).toEqual(HINT);
  });
  it("an equipment / potentials answer's `pool` replaces the hint (the newest one wins) and the cube prepare stream's done event too", async () => {
    const { api, appPool } = await realApi();
    const NEW = { ...HINT, sig: "new" };
    stubFetch((req) => (req.url.includes("prepare") ? ndjson([{ ...DONE, pool: NEW }]) : json({ pool: HINT })));
    await api.equipmentCompare("fp_mage", INPUTS, EQ);
    expect(appPool.hintFor("fp_mage", INPUTS)).toEqual(HINT);
    await drain(api.cubesPrepare("fp_mage", INPUTS, []));
    expect(appPool.hintFor("fp_mage", INPUTS)).toEqual(NEW);
    await api.artifactPotentials("fp_mage", INPUTS, {});
    expect(appPool.hintFor("fp_mage", INPUTS)).toEqual(HINT);
  });
});
