// The signed PLAN hint on the client (server: api/hint.py `issue_plan`, engine/common/warm.py): the answer of the page's own compute carries `plan_hint`; it is kept per profile + class + content type and
// sent back with the next compute and with every tab request, so the other tabs price the plan of the DISPLAYED compute.  A what-if compute of a panel never replaces it; another content type / profile
// never receives it; a different plan drops the cached stat parts.
import { afterEach, describe, expect, it, vi } from "vitest";

const HINT_A = { v: 1, kind: "plan", cls: "fp_mage", content: "Chapter Boss", structure: "s1", rev: "local", state: { plan: [[1, 0, 5000, "x"]] }, sig: "aaaa" };
const HINT_B = { ...HINT_A, sig: "bbbb", state: { plan: [[1, 0, 6000, "x"]] } };
const INPUTS = { content_type: "Chapter Boss", level: 122, flat_attack: 5, total_mp: 12000 };
const OTHER_CONTENT = { ...INPUTS, content_type: "World Boss" };

async function realApi() {
  vi.stubEnv("VITE_MOCK", "");
  vi.stubEnv("VITE_API_URL", "http://api.test");
  vi.resetModules();
  const api = await import("./api");
  const pool = await import("./lib/poolStore");
  pool.appPool.clear();
  pool.appPool.profile = "";
  return { ...api, appPool: pool.appPool, planIdOf: pool.planIdOf };
}
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function stubFetch(answer: (path: string) => unknown) {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    return new Response(JSON.stringify(answer(url)), { status: 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

describe("plan hint on the client", () => {
  it("a main compute keeps the hint of its answer and sends it with the next compute and with every tab request", async () => {
    const { api } = await realApi();
    let hint: unknown = HINT_A;
    const calls = stubFetch((url) => (url.endsWith("/compute") ? { total_dps: 1, plan_hint: hint } : { rows: [], notes: [] }));
    await api.compute("fp_mage", INPUTS, undefined, true);
    expect(calls[0].body.plan_hint).toBeUndefined(); // (nothing to send yet)
    await api.compute("fp_mage", { ...INPUTS, flat_attack: 6 }, undefined, true);
    expect(calls[1].body.plan_hint).toEqual(HINT_A);
    await api.equipmentCompare("fp_mage", INPUTS, { current: { attack: 0, lines: [] }, new: { attack: 0, lines: [] } } as never);
    await api.artifactPotentials("fp_mage", INPUTS, {});
    await api.cubes("fp_mage", INPUTS, [], []);
    await api.sensitivity("fp_mage", INPUTS, ["stats"]);
    expect(calls.slice(2).map((c) => c.body.plan_hint)).toEqual([HINT_A, HINT_A, HINT_A, HINT_A]);
    hint = HINT_B;
    await api.compute("fp_mage", INPUTS, undefined, true);
    await api.cubes("fp_mage", INPUTS, [], []);
    expect(calls[calls.length - 1].body.plan_hint).toEqual(HINT_B); // the newest hint replaces the old one
  });

  it("a what-if compute (not the main one) sends the hint but never replaces it; another content type gets none", async () => {
    const { api } = await realApi();
    let hint: unknown = HINT_A;
    const calls = stubFetch((url) => (url.endsWith("/compute") ? { total_dps: 1, plan_hint: hint } : { rows: [] }));
    await api.compute("fp_mage", INPUTS, undefined, true);
    hint = HINT_B;
    await api.compute("fp_mage", { ...INPUTS, companion_choice: "Wind Archer" }); // a panel's what-if
    expect(calls[1].body.plan_hint).toEqual(HINT_A);
    await api.cubes("fp_mage", INPUTS, [], []);
    expect(calls[2].body.plan_hint).toEqual(HINT_A);
    await api.cubes("fp_mage", OTHER_CONTENT, [], []);
    expect(calls[3].body.plan_hint).toBeUndefined();
    await api.cubes("wind_archer", INPUTS, [], []);
    expect(calls[4].body.plan_hint).toBeUndefined();
  });

  it("a hint belongs to the profile it was issued for", async () => {
    const { api, appPool } = await realApi();
    const calls = stubFetch((url) => (url.endsWith("/compute") ? { total_dps: 1, plan_hint: HINT_A } : { rows: [] }));
    appPool.profile = "p1";
    await api.compute("fp_mage", INPUTS, undefined, true);
    await api.cubes("fp_mage", INPUTS, [], []);
    expect(calls[1].body.plan_hint).toEqual(HINT_A);
    appPool.profile = "p2";
    await api.cubes("fp_mage", INPUTS, [], []);
    expect(calls[2].body.plan_hint).toBeUndefined();
  });

  it("an answer without a hint (a content with no plan) forgets the old one; a different plan drops the cached stat parts", async () => {
    const { api, appPool, planIdOf } = await realApi();
    const hints: unknown[] = [HINT_A, HINT_B, undefined];
    const calls = stubFetch((url) => (url.endsWith("/compute") ? { total_dps: 1, plan_hint: hints.shift() } : { rows: [] }));
    await api.compute("fp_mage", INPUTS, undefined, true);
    appPool.putPart("fp_mage", INPUTS, "stats", {}, { rows: [] });
    expect(appPool.getPart("fp_mage", INPUTS, "stats")).not.toBeNull();
    await api.compute("fp_mage", INPUTS, undefined, true); // another plan for the same inputs: rows priced under the first one are gone
    expect(planIdOf(HINT_A)).not.toBe(planIdOf(HINT_B));
    expect(appPool.getPart("fp_mage", INPUTS, "stats")).toBeNull();
    appPool.putPart("fp_mage", INPUTS, "stats", {}, { rows: [] });
    await api.compute("fp_mage", INPUTS, undefined, true);
    expect(appPool.planFor("fp_mage", INPUTS)).toBeUndefined();
    expect(calls.length).toBe(3);
  });
});
