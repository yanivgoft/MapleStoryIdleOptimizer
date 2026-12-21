import { describe, expect, it } from "vitest";
import { sensFixture } from "../test/sensFixture";
import { eventsOfPrepare, eventsOfResult, planOfResult, readNdjson, toEvent, type SensEvent } from "./sensitivityStream";

const enc = new TextEncoder();
/** A byte stream that delivers the given chunks one by one (a chunk may cut a line, even a character, in two). */
function chunks(parts: Uint8Array[]): ReadableStream<Uint8Array> {
  let i = 0;
  return new ReadableStream({
    pull(controller) {
      if (i < parts.length) controller.enqueue(parts[i++]);
      else controller.close();
    },
  });
}
async function all<T>(it: AsyncIterable<T>): Promise<T[]> {
  const out: T[] = [];
  for await (const x of it) out.push(x);
  return out;
}

describe("readNdjson", () => {
  it("yields every complete line as it arrives, joins a line split across chunks and reads a last line without a newline", async () => {
    const text = '{"a":1}\n{"b":"two"}\n\n{"c":[3]}';
    const bytes = enc.encode(text);
    const seen: unknown[] = [];
    const out = await all(readNdjson(chunks([bytes.slice(0, 5), bytes.slice(5, 11), bytes.slice(11, 20), bytes.slice(20)])));
    seen.push(...out);
    expect(seen).toEqual([{ a: 1 }, { b: "two" }, { c: [3] }]);
  });
  it("a multi-byte character cut in the middle of its bytes is not corrupted", async () => {
    const bytes = enc.encode('{"label":"Stärke – 攻撃"}\n');
    for (let cut = 1; cut < bytes.length; cut++) {
      const out = await all(readNdjson(chunks([bytes.slice(0, cut), bytes.slice(cut)])));
      expect(out, `cut at ${cut}`).toEqual([{ label: "Stärke – 攻撃" }]);
    }
  });
  it("delivers a line before the rest of the stream exists (incremental)", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => (release = r));
    const body = new ReadableStream<Uint8Array>({
      async pull(controller) {
        if (!(controller as unknown as { sent?: boolean }).sent) {
          (controller as unknown as { sent?: boolean }).sent = true;
          controller.enqueue(enc.encode('{"first":1}\n'));
          return;
        }
        await gate;
        controller.enqueue(enc.encode('{"second":2}\n'));
        controller.close();
      },
    });
    const it = readNdjson(body)[Symbol.asyncIterator]();
    expect((await it.next()).value).toEqual({ first: 1 });       // before `release()`: the second line does not exist yet
    release();
    expect((await it.next()).value).toEqual({ second: 2 });
    expect((await it.next()).done).toBe(true);
  });
  it("a line that is not JSON throws (a broken stream is not a finished one)", async () => {
    await expect(all(readNdjson(chunks([enc.encode('{"ok":1}\n{broken\n')])))).rejects.toBeInstanceOf(SyntaxError);
  });
  it("an empty body is an empty stream", async () => {
    expect(await all(readNdjson(chunks([])))).toEqual([]);
  });
});

describe("toEvent", () => {
  it("accepts the server's event kinds and ignores anything else (a newer server must not break an older page)", () => {
    for (const event of ["plan", "base", "done", "stage", "ping", "error"]) expect(toEvent({ event })).not.toBeNull();
    expect(toEvent({ event: "row", part: "stats" })).not.toBeNull();
    expect(toEvent({ event: "row", part: "bogus" })).toBeNull();
    expect(toEvent({ event: "something-new" })).toBeNull();
    expect(toEvent(null)).toBeNull();
    expect(toEvent("x")).toBeNull();
    expect(toEvent({})).toBeNull();
  });
});

describe("the events of a finished result (mock mode)", () => {
  const { result } = sensFixture();
  it("plan = every row of every part in table order", () => {
    const plan = planOfResult(result, ["stats", "artifacts", "cdr"]);
    expect(plan.parts).toEqual(["stats", "artifacts", "cdr"]);
    expect(plan.items.stats!.map((i) => i.key)).toEqual(result.stats!.rows.map((r) => r.key));
    expect(plan.total).toBe(result.stats!.rows.length + result.artifacts!.rows.length + result.cdr!.rows.length);
    expect(planOfResult(result, ["companions"]).items.companions!.map((i) => i.key)).toEqual(result.companions!.rows.map((r) => r.name));
  });
  it("plays plan, baseline, rows with counters, finished parts, done", async () => {
    const ev = await all(eventsOfResult(result, ["stats", "cdr"]));
    expect(ev[0].event).toBe("plan");
    expect(ev[1].event).toBe("base");
    expect(ev[ev.length - 1].event).toBe("done");
    const rows = ev.filter((e): e is Extract<SensEvent, { event: "row" }> => e.event === "row");
    expect(rows.map((r) => r.done)).toEqual(rows.map((_r, i) => i + 1));
    expect(rows[0]).toMatchObject({ part: "stats", index: 0, key: result.stats!.rows[0].key, row: result.stats!.rows[0] });
    const parts = ev.filter((e): e is Extract<SensEvent, { event: "part" }> => e.event === "part");
    expect(parts.map((p) => p.part)).toEqual(["stats", "cdr"]);
    expect(parts[0].data).toBe(result.stats);
    expect(ev.indexOf(parts[0])).toBe(1 + 1 + result.stats!.rows.length);        // right after the last stats row
  });
  it("can be aborted between rows", async () => {
    const ctl = new AbortController();
    const seen: string[] = [];
    await expect(
      (async () => {
        for await (const e of eventsOfResult(result, ["stats"], 1, ctl.signal)) {
          seen.push(e.event);
          if (e.event === "row") ctl.abort();
        }
      })(),
    ).rejects.toMatchObject({ name: "AbortError" });
    expect(seen.filter((e) => e === "row")).toHaveLength(1);
  });
  it("the made-up prepare stream ends with the pricing stage and done", async () => {
    const ev = await all(eventsOfPrepare());
    expect(ev.map((e) => e.event)).toEqual(["plan", ...Array(12).fill("row"), "stage", "done"]);
  });
});
