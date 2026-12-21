// One shared store, many loaders (the Stat values page, the Artifacts ranking, the Equipment / Potentials stat step): a part that is in hand for identical inputs is never asked for again.
import { describe, expect, it } from "vitest";
import type { SensPart } from "./sensitivity";
import { sensFixture } from "../test/sensFixture";
import { PoolStore } from "./poolStore";
import { SensitivityLoader, type Fetcher } from "./sensitivityLoader";
import { statsReady } from "./useSensitivity";
import type { SensEvent } from "./sensitivityStream";

const { result: FX } = sensFixture();
const tick = () => new Promise((r) => setTimeout(r, 0));
const INPUTS = { level: 140, flat_attack: 5 };
const header = { class_id: "fp_mage", content_type: "World Boss", baseline_total: 1, baseline_boss_total: 1, baseline_normal_total: 1, normal_weight: 0, semantics: "workbook" };

/** A fetcher that answers every request with the whole requested parts at once and counts the calls. */
function server() {
  const calls: { inputs: Record<string, unknown>; parts: SensPart[] }[] = [];
  const fetcher: Fetcher = async function* (_classId, inputs, parts) {
    calls.push({ inputs, parts });
    yield { event: "plan", parts, items: {}, total: 0, cost: 0 } as SensEvent;
    yield { event: "base", ...header, t: 0 } as SensEvent;
    for (const p of parts) yield { event: "part", part: p, data: FX[p], done: 1, total: 1, cost_done: 1, cost_total: 1, t: 0 } as SensEvent;
    yield { event: "done", done: 1, total: 1, cost_done: 1, cost_total: 1, t: 0 } as SensEvent;
  };
  return { calls, fetcher };
}

describe("loaders sharing one pool store", () => {
  it("the Equipment tab's stat step finds the stats the Stat values page loaded (other extras, same character): no request", async () => {
    const pool = new PoolStore();
    const s = server();
    const statValues = new SensitivityLoader(s.fetcher, undefined, pool);
    statValues.load("fp_mage", JSON.stringify({ ...INPUTS, artifact_stars: { a: 5 } }), ["stats", "artifacts"]);
    await tick();
    expect(s.calls.length).toBe(1);
    const equip = new SensitivityLoader(s.fetcher, undefined, pool);
    equip.load("fp_mage", JSON.stringify(INPUTS), ["stats"]);
    await tick();
    expect(s.calls.length).toBe(1);
    expect(equip.state.loaded?.result.stats).toBe(FX.stats);
    expect(equip.state.loaded?.result.baseline_total).toBe(1);
    expect(equip.state.status.loading).toBe(false);
  });
  it("the other direction: what the stat step loaded is not asked for again by the Stat values page ... unless a wanted part is missing (all or nothing)", async () => {
    const pool = new PoolStore();
    const s = server();
    const equip = new SensitivityLoader(s.fetcher, undefined, pool);
    equip.load("fp_mage", JSON.stringify(INPUTS), ["stats"]);
    await tick();
    const statValues = new SensitivityLoader(s.fetcher, undefined, pool);
    statValues.load("fp_mage", JSON.stringify({ ...INPUTS, artifact_stars: { a: 5 } }), ["stats"]);
    await tick();
    expect(s.calls.length).toBe(1); // stats only: shared
    statValues.load("fp_mage", JSON.stringify({ ...INPUTS, artifact_stars: { a: 5 } }), ["stats", "artifacts"]);
    await tick();
    expect(s.calls.length).toBe(2); // the artifact ranking was never loaded for these stars: one request, the table that is there is not replaced by a partial one
    expect(statValues.state.loaded?.result.artifacts).toBe(FX.artifacts);
  });
  it("the artifact ranking of the Artifacts tab is the Stat values page's for identical inputs, not for other stars", async () => {
    const pool = new PoolStore();
    const s = server();
    const stars = { ...INPUTS, artifact_stars: { a: 5 } };
    const statValues = new SensitivityLoader(s.fetcher, undefined, pool);
    statValues.load("fp_mage", JSON.stringify(stars), ["stats", "artifacts"]);
    await tick();
    const ranking = new SensitivityLoader(s.fetcher, undefined, pool);
    ranking.load("fp_mage", JSON.stringify(stars), ["artifacts"]);
    await tick();
    expect(s.calls.length).toBe(1);
    expect(ranking.state.loaded?.result.artifacts).toBe(FX.artifacts);
    ranking.load("fp_mage", JSON.stringify({ ...INPUTS, artifact_stars: { a: 4 } }), ["artifacts"]);
    await tick();
    expect(s.calls.length).toBe(2);
  });
  it("a new character is not served from the store, and a loader without a store asks every time", async () => {
    const pool = new PoolStore();
    const s = server();
    const a = new SensitivityLoader(s.fetcher, undefined, pool);
    a.load("fp_mage", JSON.stringify(INPUTS), ["stats"]);
    await tick();
    a.load("fp_mage", JSON.stringify({ ...INPUTS, flat_attack: 6 }), ["stats"]);
    await tick();
    expect(s.calls.length).toBe(2);
    const plain = new SensitivityLoader(s.fetcher);
    plain.load("fp_mage", JSON.stringify(INPUTS), ["stats"]);
    await tick();
    expect(s.calls.length).toBe(3);
  });
  it("a plain (non-streamed) answer fills the store too", async () => {
    const pool = new PoolStore();
    let n = 0;
    const l = new SensitivityLoader(async () => (n++, { ...FX }), undefined, pool);
    l.load("fp_mage", JSON.stringify(INPUTS), ["stats"]);
    await tick();
    new SensitivityLoader(async () => (n++, { ...FX }), undefined, pool).load("fp_mage", JSON.stringify({ ...INPUTS, artifact_stars: {} }), ["stats"]);
    await tick();
    expect(n).toBe(1);
  });
});

describe("when may the Equipment / Potentials tab send its own request (statsReady)", () => {
  const idle = { error: null, unsupported: false };
  it("only once the character's stat rows are in for exactly these inputs, or the stream failed / does not exist", () => {
    expect(statsReady(false, { result: null, stale: false, pending: false, status: idle })).toBe(true); // tab not shown: nothing to wait for
    expect(statsReady(true, { result: null, stale: false, pending: true, status: idle })).toBe(false); // first request not started
    expect(statsReady(true, { result: { stats: {} }, stale: false, pending: false, status: idle })).toBe(true);
    expect(statsReady(true, { result: { stats: {} }, stale: true, pending: false, status: idle })).toBe(false); // the inputs changed: wait for the new rows
    expect(statsReady(true, { result: { stats: {} }, stale: false, pending: true, status: idle })).toBe(false);
    expect(statsReady(true, { result: null, stale: false, pending: false, status: { error: "x", unsupported: false } })).toBe(true); // that request reports the error itself
    expect(statsReady(true, { result: null, stale: false, pending: false, status: { error: null, unsupported: true } })).toBe(true); // 501: no stat values for this class
  });
});
