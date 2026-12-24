// The client side of the shared character pool (server: api/pool.py, api/hint.py; KNOWN_GAPS "Shared character pool"): ONE store that every tab reads, so switching tabs never asks again
// for what is already in hand for identical inputs.
//
// * finished PARTS of the stat values, by what they really depend on: the `stats` part by the CHARACTER (the inputs without the extras other tabs add: artifact stars / potential lines /
//   companion levels - the server's `NON_MODEL_KEYS`; the Cubes tab's Max MP % lines stay: they move the two MP rows), every other part by the full request inputs;
// * the signed pool HINT of the server (`done` event of the stat-value / cube streams, `pool` of the equipment / potentials answers): the compact, HMAC-signed result of the character's
//   build that lets ANY server instance skip the stat rows when a later cube / equipment / potentials request carries it back (`pool_hint`).  Only valid for the character it was
//   issued for: `hintFor` returns it for identical character inputs only (the server checks the same binding again, with its own key).
//
// * the signed PLAN hint of the server's `compute` answer (`plan_hint`; api/hint.py `issue_plan`, engine/common/warm.py): the plan the displayed compute played, kept per profile + class + content type
//   and sent back with the next compute (the warm start of the placement search) and with every tab request (they price the plan of the DISPLAYED compute).  The server verifies it and ignores
//   anything it did not issue for this class and content type.  A CHANGE of the plan drops the cached stat parts (they were priced under the plan before).
//
// React-free; `appPool` is the app's singleton (tests make their own `PoolStore`).
import type { SensPart, SensitivityResult } from "./sensitivity";
import { SENS_PARTS } from "./sensitivity";

/** Request keys that only the Stat values / Artifacts / Companions layers read: they never move a stat row (api/pool.py `character_inputs`, engine/common/memokey.py). */
export const TAB_EXTRA_KEYS = ["artifact_stars", "artifact_lines", "companion_levels", "companion_potential_lines_pct"] as const;

/** JSON with sorted keys (two builders of the same inputs may order the keys differently). */
export function stableJson(x: unknown): string {
  if (Array.isArray(x)) return `[${x.map(stableJson).join(",")}]`;
  if (x !== null && typeof x === "object") {
    const o = x as Record<string, unknown>;
    return `{${Object.keys(o)
      .filter((k) => o[k] !== undefined)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${stableJson(o[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(x) ?? "null";
}

/** The character of a request: its inputs without the tab extras. */
export function characterInputs(inputs: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(inputs)) if (!(TAB_EXTRA_KEYS as readonly string[]).includes(k)) out[k] = v;
  return out;
}

export function characterKey(classId: string, inputs: Record<string, unknown>): string {
  return `${classId}|${stableJson(characterInputs(inputs))}`;
}

/** The parts of a result and the header they hang on. */
export type SensHeaderFields = Omit<SensitivityResult, SensPart>;

interface Held {
  header: SensHeaderFields;
  data: unknown;
}

/** Identity of the plan a signed plan hint carries (its signature): what changes when the displayed plan changes. */
export function planIdOf(hint: unknown): string {
  const sig = (hint as { sig?: unknown } | null)?.sig;
  return typeof sig === "string" ? sig : "";
}

export const POOL_MAX_PARTS = 24; // finished parts kept (least recently used out): a Stat values page is two parts, a session a handful of characters

export class PoolStore {
  private parts = new Map<string, Held>();
  private hints = new Map<string, { character: string; hint: unknown }>(); // per class: the last hint and the character it belongs to
  private plans = new Map<string, { hint: unknown; id: string }>(); // per profile | class | content type: the plan hint of the last MAIN compute
  profile = ""; // the saved profile the page works on ("" = none): a hint belongs to the profile it was issued for
  hits = 0; // parts handed out (tests / diagnostics)

  private partKey(classId: string, inputs: Record<string, unknown>, part: SensPart): string {
    return part === "stats" ? `${characterKey(classId, inputs)}|stats` : `${classId}|${stableJson(inputs)}|${part}`;
  }

  /** A finished part of these inputs (and the header of the result it came from), or null. */
  getPart(classId: string, inputs: Record<string, unknown>, part: SensPart): Held | null {
    const key = this.partKey(classId, inputs, part);
    const held = this.parts.get(key);
    if (!held) return null;
    this.parts.delete(key);
    this.parts.set(key, held); // most recently used last
    this.hits++;
    return held;
  }

  putPart(classId: string, inputs: Record<string, unknown>, part: SensPart, header: SensHeaderFields | Partial<SensitivityResult>, data: unknown): void {
    const key = this.partKey(classId, inputs, part);
    const bare = { ...header } as Record<string, unknown>;
    for (const p of SENS_PARTS) delete bare[p]; // (the header is what a result has besides its parts)
    this.parts.delete(key);
    this.parts.set(key, { header: bare as unknown as SensHeaderFields, data });
    while (this.parts.size > POOL_MAX_PARTS) this.parts.delete(this.parts.keys().next().value as string);
  }

  /** Every part of a finished result. */
  putResult(classId: string, inputs: Record<string, unknown>, result: SensitivityResult, parts: readonly SensPart[]): void {
    const { stats: _s, artifacts: _a, companions: _c, summon_time: _t, cdr: _d, ...header } = result;
    for (const p of parts) if (result[p] !== undefined) this.putPart(classId, inputs, p, header, result[p]);
  }

  rememberHint(classId: string, inputs: Record<string, unknown>, hint: unknown): void {
    if (hint && typeof hint === "object") this.hints.set(classId, { character: characterKey(classId, inputs), hint });
  }

  /** The hint to send with a request for these inputs: only the one issued for the same character (anything else would just be ignored by the server). */
  hintFor(classId: string, inputs: Record<string, unknown>): unknown | undefined {
    const held = this.hints.get(classId);
    return held && held.character === characterKey(classId, inputs) ? held.hint : undefined;
  }

  private planKey(classId: string, inputs: Record<string, unknown>): string {
    return `${this.profile}|${classId}|${String(inputs.content_type ?? "")}`;
  }

  /** Keep the plan hint a MAIN compute answer carries (`plan_hint`), or forget the old one when the answer has none (a content without a plan).  A different plan drops the cached stat parts. */
  rememberPlan(classId: string, inputs: Record<string, unknown>, hint: unknown): void {
    const key = this.planKey(classId, inputs);
    const had = this.plans.get(key);
    if (!hint || typeof hint !== "object") {
      this.plans.delete(key);
      if (had) this.parts.clear();
      return;
    }
    const id = planIdOf(hint);
    if (had && had.id !== id) this.parts.clear(); // (rows priced under the plan before are not the rows of this one)
    this.plans.set(key, { hint, id });
  }

  /** The plan hint to send with a request about these inputs (any inputs of the same profile, class and content type: the server tells a neighbour from the very same character), or undefined. */
  planFor(classId: string, inputs: Record<string, unknown>): unknown | undefined {
    return this.plans.get(this.planKey(classId, inputs))?.hint;
  }

  clear(): void {
    this.parts.clear();
    this.hints.clear();
    this.plans.clear();
    this.hits = 0;
  }
}

export const appPool = new PoolStore();
