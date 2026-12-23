// Stat values (sensitivity) logic: types of POST /api/classes/{id}/sensitivity, ranking / sorting, formatting and the lazy-loading plan.
// Pure functions only (the hook lives in lib/useSensitivity.ts); everything here is covered by sensitivity.test.ts.
import { formatNumber } from "./format";
import { plainText } from "./plainText";
import type { PlanItem, SensHeader, SensPlan } from "./sensitivityStream";

// ---- types (mirror engine/sensitivity.py's JSON; see src/fixtures/fp_mage.sensitivity.json) ---------------------------------------------------
export type SensPart = "stats" | "artifacts" | "companions" | "summon_time" | "cdr";
export const SENS_PARTS: SensPart[] = ["stats", "artifacts", "companions", "summon_time", "cdr"];

export type StatKind = "flat" | "pct" | "mult" | "dr150" | "dr100" | "level";

export interface StatRow {
  key: string;
  label: string;
  type: StatKind;
  current: number;
  new: number;
  baseline_total: number;
  new_total: number;
  dps_gain: number; // "DPS per +1": the DPS (dollar blend of the two branches, never shown) gained by ONE step of the stat
  pct_gain: number; // "100 + gain" convention (100 = no change)
  units_per_1pct: number | null; // units of the stat for +1% DPS; LOWER = more valuable per unit; null = n/a
  boss_ratio: number;
  normal_ratio: number;
  semantics: string | null;
  strip_reused: boolean; // the block reused the baseline Status Effect / KO timeline (workbook semantics)
  summon_time_pinned: boolean; // the block kept the baseline's companion summon-time choice
}

export interface StatsPart {
  baseline_total: number;
  baseline_boss_total: number;
  baseline_normal_total: number;
  normal_weight: number;
  rows: StatRow[];
}

export interface ArtifactRow {
  key: string;
  label: string;
  rank: string; // Epic / Unique / Legendary / Mystic
  effect: string; // live | reference_only | no_dps_effect
  no_dps_effect: boolean;
  reason: string | null;
  equipped: boolean;
  star: number;
  unlocked: boolean;
  potential_gain: number;
  baked_into_inputs: boolean;
  new_total: number;
  ratio: number;
  dps_gain: number;
  pct_gain: number; // 100 + gain
  rank_position: number | null;
  /** chance artifacts only (Silver Pendant, Peach Tree): the same gain in a run with better luck than 75% / 90% of the runs (absent = no chance component in the model) */
  gain_p75?: ArtifactLuckGain;
  gain_p90?: ArtifactLuckGain;
  rng?: ArtifactRng;
}

/** The row's gain at a better-luck percentile: same units and adding / removal convention as `pct_gain` / `dps_gain` of the row (the mean). */
export interface ArtifactLuckGain {
  pct_gain: number; // 100 + gain
  dps_gain: number;
  effect_ratio: number; // the percentile run's effect as a multiple of the mean effect
}

/** Dice-roll facts of an artifact row: `kind` is the artifact id of a chance artifact with a p75 / p90 gain. */
export interface ArtifactRng {
  kind: string;
  runs: number;
  weights?: string; // "impacts" (the model's own damage per impact) | "attacks"
  attacks?: number; // qualifying attacks of the run
  relative_sd?: number; // standard deviation of a run's effect / the mean effect
  quantiles?: Record<string, number>; // p5 .. p95 of the effect as a multiple of the mean
  effect?: Record<string, number>;
}

export interface ArtifactsPart {
  baseline_total: number;
  rows: ArtifactRow[];
  ranking: string[];
}

export interface CompanionRow {
  replay?: {source: string; casts: [string, number][]; potion: number | null};
  summon_time_s?: number;
  name: string;
  level: number;
  unlocked: boolean;
  dps_gain: number;
  pct_gain: number; // 100 + gain
  companion_dps: number;
  companion_boss_dps: number;
  companion_normal_dps: number;
  rank_position: number | null;
}

export interface CompanionsPart {
  baseline_total: number;
  chosen: string;
  chosen_level: number;
  current_companion_dps: number;
  rows: CompanionRow[];
  ranking: string[];
}

export interface SummonRow {
  total_pct: number;
  summon_time_increase_pct: number;
  companion_dps: number;
  best_candidate: number;
  summon_time_s: number;
  window_s: number;
  avg_boss_dps_change: number | null; // fractions (0.05 = +5%); null outside boss-phase contents
  boss_phase_time_factor: number | null;
  boss_damage_change: number | null;
  normal_dps_change: number;
  weighted_dps_change: number;
  /** the whole model at this total (the player's own DPS moves too, e.g. a 2nd stun); preferred when present */
  exact_weighted_dps_change?: number;
}

export interface SummonPart {
  b0: number;
  companion: string;
  companion_level: number;
  boss_phase_content: boolean;
  rows: SummonRow[];
}

export interface CdrRow {
  cdr: number;
  total_dps: number;
  step_gain: number;
  pct_gain: number; // already a percentage (7.2 = +7.2%); the dollar blend of the two branches, which the app does not show (see `pct_gain_weighted`)
  /** the same two numbers as the time-weighted growth (what the app shows; absent in answers cached before 2026-12-23): % over the baseline, and the % points gained over the previous milestone */
  pct_gain_weighted?: number;
  step_gain_weighted_pct?: number;
}

export interface CdrPart {
  baseline_total: number;
  current_cdr: number;
  rows: CdrRow[];
  note: string;
}

export interface SensitivityResult {
  class_id: string;
  content_type: string;
  baseline_total: number;
  baseline_boss_total: number;
  baseline_normal_total: number;
  normal_weight: number;
  semantics: string;
  stats?: StatsPart;
  artifacts?: ArtifactsPart;
  companions?: CompanionsPart;
  summon_time?: SummonPart;
  cdr?: CdrPart;
}

export interface SensitivityMeta {
  class_id: string;
  parts: SensPart[];
  stats: { key: string; label: string; type: StatKind; step: string; semantics: string | null }[];
  artifacts: { key: string; label: string; rank: string; effect: string; no_dps_effect: boolean; reason: string | null }[];
  cdr_values: number[];
  metric: Record<string, string>;
}

// ---- formatting ------------------------------------------------------------------------------------------------------------------------------
const MINUS = "−";

/** The step of one test per stat type, shown as a small muted column ("+1", "+1%", "×1.01"); no sentences. */
export const STEP_SHORT: Record<StatKind, string> = { flat: "+1", pct: "+1%", level: "+1", mult: "×1.01", dr150: "+1", dr100: "+1" };

/** Significant-digit number without exponent and without trailing zeros ("0.0123", "1.5", "1000"). */
export function sig(value: number, digits = 3): string {
  if (!Number.isFinite(value)) return "–";
  if (value === 0) return "0";
  const abs = Math.abs(value);
  if (abs >= 10 ** digits) return Math.round(value).toLocaleString("en-US");
  return String(Number(value.toPrecision(digits)));
}

/** "Units per +1% DPS": "n/a" when the stat gives no gain (null, or <= 0: the engine reports a negative value for a stat that lowers DPS). */
export function formatUnits(units: number | null | undefined): string {
  if (units === null || units === undefined || !Number.isFinite(units) || units <= 0) return "n/a";
  if (units >= 1e6) return formatNumber(units, 3);
  return sig(units, 3);
}

/** Signed percentage points: "+0.020%", "−2.50%", "+135%" (input is a percent value, not a fraction). */
export function signedPct(pp: number | null | undefined): string {
  if (pp === null || pp === undefined || !Number.isFinite(pp)) return "–";
  const abs = Math.abs(pp);
  if (abs === 0) return "0%";
  if (abs < 0.001) return "≈0%";
  const body = abs >= 100 ? abs.toFixed(0) : abs >= 10 ? abs.toFixed(1) : abs >= 1 ? abs.toFixed(2) : abs.toPrecision(2);
  return `${pp < 0 ? MINUS : "+"}${body}%`;
}

/** A "100 + gain" value (a % of the baseline, 100 = no change) as a signed gain: 105.94 -> "+5.94%". */
export function gainPct(pct100: number | null | undefined): string {
  return pct100 === null || pct100 === undefined ? "–" : signedPct(pct100 - 100);
}

/** A stat's current / new value for the table (flat values compact, percentages with up to 2 decimals). */
export function formatStatValue(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  if (Math.abs(v) >= 1000) return formatNumber(v, 4);
  return String(Number(v.toFixed(2)));
}

// ---- stats table -----------------------------------------------------------------------------------------------------------------------------
/** Exact display names for the few engine labels that are not a plain tidy-up of themselves. */
const STAT_LABEL_OVERRIDE: Record<string, string> = { "DEF_PEN %": "Defense Penetration %" };

/**
 * The stat's name as shown in the table: the engine label without its explanatory tail ("(diminishing returns, factor 150)", "(multiplicative source)",
 * "- Invincible converts a level-scaling % ...") and without SNAKE_CASE ("BOSS_DAMAGE %" -> "Boss Damage %"; the 3-letter main stats stay upper case).
 */
export function statLabel(raw: string): string {
  let s = raw.replace(/\s*\(seconds\)/i, " (s)").replace(/\s*\((?!s\))[^)]*\)/g, "").replace(/\s+—\s+[^—]*converts[^—]*$/i, "").trim();
  if (s in STAT_LABEL_OVERRIDE) return STAT_LABEL_OVERRIDE[s];
  if (/^[A-Z]{2,}(_[A-Z]+)*( %)?$/.test(s) && !/^[A-Z]{3}( %)?$/.test(s)) {
    s = s.replace(/[A-Z]+/g, (w) => w[0] + w.slice(1).toLowerCase()).replace(/_/g, " ");
  }
  return s;
}

/** Percentage points one step adds (pct_gain - 100); this is what "units per +1%" inverts. */
export function stepGainPp(r: Pick<StatRow, "pct_gain">): number {
  return r.pct_gain - 100;
}

/** A row's value per unit is meaningful only when one step helps. */
export function hasValue(r: Pick<StatRow, "pct_gain" | "units_per_1pct">): boolean {
  return r.units_per_1pct !== null && r.units_per_1pct > 0 && stepGainPp(r) > 0;
}

/** Bar length 0..1 per stat key: the step gain relative to the best stat's (0 for stats without gain). */
export function relativeValues(rows: StatRow[]): Map<string, number> {
  const best = Math.max(0, ...rows.map((r) => (hasValue(r) ? stepGainPp(r) : 0)));
  return new Map(rows.map((r) => [r.key, best > 0 && hasValue(r) ? stepGainPp(r) / best : 0]));
}

/** Chips / tooltip lines explaining how the workbook's block differs from a plain re-run of the stat. */
export function statNotes(r: StatRow): string[] {
  const out: string[] = [];
  if (r.semantics) out.push(plainText(r.semantics));
  if (r.strip_reused) out.push("reuses the baseline Status Effect / KO timeline (exact: this stat does not move timing)");
  else out.push("re-runs the timeline (this stat moves cooldowns, buff values or damage weights)");
  if (r.summon_time_pinned) out.push("keeps the baseline's companion summon-time choice");
  else out.push("searches the companion summon-time candidates again");
  return out;
}

/**
 * Visible chips of a row.  A block either reuses the baseline's Status / KO timeline or re-solves it (`strip_reused`; when NO row reuses it the content has
 * no timeline, so nothing is flagged), and either keeps the baseline's companion summon-time choice or searches again (`summon_time_pinned`, same rule).
 */
export function statFlags(r: StatRow, all: StatRow[]): string[] {
  const out: string[] = [];
  if (!r.strip_reused && all.some((x) => x.strip_reused)) out.push("timing re-run");
  if (!r.summon_time_pinned && all.some((x) => x.summon_time_pinned)) out.push("summon time re-searched");
  return out;
}

// ---- artifact equip ranking ------------------------------------------------------------------------------------------------------------------
export type EquipGroup = "ranked" | "no_effect" | "locked";

/** What the artifact ranking is ordered by: the mean gain (the engine's rank), or the gain in a run with better luck than 75% / 90% of the runs. */
export type LuckSort = "mean" | "p75" | "p90";

/** `pct_gain` (100 + gain) of a row at a luck level: the mean row's own for "mean" and for artifacts without a chance component (their effect does not vary from run to run). */
export function luckPct(r: ArtifactRow, level: LuckSort): number {
  return (level === "p75" ? r.gain_p75?.pct_gain : level === "p90" ? r.gain_p90?.pct_gain : undefined) ?? r.pct_gain;
}

/** Does any row carry a better-luck gain (so the p75 / p90 columns are worth showing)? */
export function hasLuckSpread(rows: ArtifactRow[]): boolean {
  return rows.some((r) => r.gain_p75 !== undefined || r.gain_p90 !== undefined);
}

/** "Luck" text of a row for its tooltip: the relative spread of one run's effect. */
export function luckNote(r: ArtifactRow): string | null {
  const g = r.rng;
  if (!g) return null;
  return g.relative_sd === undefined ? null : `The effect is a dice roll per attack: one run's effect varies by about ±${Math.round(g.relative_sd * 100)}% around the mean (the % gain).`;
}

export interface EquipEntry {
  group: EquipGroup;
  row: ArtifactRow;
}

/**
 * Display order of the equip toggles: unlocked artifacts with an effect first (by the engine's rank_position, best % gain first), then unlocked artifacts
 * with no DPS effect (greyed, with their reason), then not-unlocked ones (greyed; their values are what-ifs at star 0 and unranked).
 */
export function rankEquip(rows: ArtifactRow[], opts: { includeLocked?: boolean; includeNoEffect?: boolean; sortBy?: LuckSort } = {}): EquipEntry[] {
  const { includeLocked = true, includeNoEffect = true, sortBy = "mean" } = opts;
  const idx = new Map(rows.map((r, i) => [r.key, i]));
  const byOrder = (a: ArtifactRow, b: ArtifactRow) => idx.get(a.key)! - idx.get(b.key)!;
  const ranked = rows
    .filter((r) => r.unlocked && !r.no_dps_effect)
    .sort(
      sortBy === "mean"
        ? (a, b) => (a.rank_position ?? 1e9) - (b.rank_position ?? 1e9) || b.pct_gain - a.pct_gain || byOrder(a, b)
        : (a, b) => luckPct(b, sortBy) - luckPct(a, sortBy) || b.pct_gain - a.pct_gain || byOrder(a, b),
    );
  const noEffect = rows.filter((r) => r.unlocked && r.no_dps_effect).sort(byOrder);
  const locked = rows.filter((r) => !r.unlocked).sort(byOrder);
  return [
    ...ranked.map((row) => ({ group: "ranked" as const, row })),
    ...(includeNoEffect ? noEffect.map((row) => ({ group: "no_effect" as const, row })) : []),
    ...(includeLocked ? locked.map((row) => ({ group: "locked" as const, row })) : []),
  ];
}

/** Why a row reads the way it does ("equipped: value of keeping it" / what-if notes), for the row tooltip. */
export function equipNote(r: ArtifactRow): string {
  const parts: string[] = [];
  if (r.no_dps_effect) parts.push(plainText(r.reason) || "no DPS effect");
  if (!r.unlocked) parts.push("not unlocked: what-if at star 0, not ranked");
  if (r.equipped) parts.push("equipped: the gain is what you lose if you remove it (same % either direction)");
  if (r.baked_into_inputs) parts.push("its bonus is already in the stats you typed: the gain is a what-if on top of your typed values");
  if (r.potential_gain) parts.push("includes the gain from its potential lines");
  return parts.join(". ");
}

// ---- companions / summon time / cdr ----------------------------------------------------------------------------------------------------------
/** Companion rows best first (engine rank_position); companions at level 0 (not unlocked) last in table order. */
export function sortCompanions(rows: CompanionRow[]): CompanionRow[] {
  const idx = new Map(rows.map((r, i) => [r.name, i]));
  return [...rows].sort((a, b) => {
    if (a.unlocked !== b.unlocked) return a.unlocked ? -1 : 1;
    return (a.rank_position ?? 1e9) - (b.rank_position ?? 1e9) || idx.get(a.name)! - idx.get(b.name)!;
  });
}

// ---- lazy loading plan -----------------------------------------------------------------------------------------------------------------------
/** Parts still to request: wanted but not loaded yet (canonical order). */
export function missingParts(loaded: Iterable<SensPart>, wanted: Iterable<SensPart>): SensPart[] {
  const have = new Set(loaded);
  const want = new Set(wanted);
  return SENS_PARTS.filter((p) => want.has(p) && !have.has(p));
}

/** Parts of a result actually present. */
export function loadedParts(result: Partial<SensitivityResult> | null | undefined): SensPart[] {
  return result ? SENS_PARTS.filter((p) => result[p] !== undefined) : [];
}

/** Merge a (partial) answer into what is already loaded for the same inputs. */
export function mergeResult(prev: SensitivityResult | null, next: SensitivityResult): SensitivityResult {
  return prev ? { ...prev, ...next } : next;
}

/** Request body of POST /sensitivity: the compute inputs + `which`. */
export function sensitivityBody(inputs: Record<string, unknown>, which: SensPart[]): Record<string, unknown> {
  return { ...inputs, which };
}

// ---- streamed tables: what has arrived so far ------------------------------------------------------------------------------------------------
/** The rows that have arrived of the parts still being calculated, by table position (`undefined` = not arrived yet). */
export interface PartialRows {
  stats?: (StatRow | undefined)[];
  artifacts?: (ArtifactRow | undefined)[];
  companions?: (CompanionRow | undefined)[];
  summon_time?: (SummonRow | undefined)[];
  cdr?: (CdrRow | undefined)[];
}

/** A stream in flight (or one that ended in an error): its plan, header and the rows that arrived. */
export interface InFlight {
  classId: string;
  key: string; // JSON of the inputs it was started for
  plan: SensPlan;
  header: SensHeader | null; // null until the baseline is built
  rows: PartialRows;
}

/** Progress of the stream in flight (counts are rows, `fraction` is the share of the estimated WORK done: a few rows cost much more than the others). */
export interface SensProgress {
  stage: "preparing" | "calculating"; // preparing = the baseline model is being built (no rows yet)
  done: number;
  total: number;
  fraction: number; // 0..1
  part: SensPart | null; // the part of the last finished row
  label: string | null; // its label
}

/** A table row as shown while its part is still being calculated: arrived (`row`), an older value of the same row that is being recalculated (`stale`), or nothing yet. */
export interface RowEntry<R> {
  key: string | number;
  label: string;
  row: R | null;
  stale: boolean;
}

/** The rows of a part in TABLE order from the plan: the arrived ones, else the previous (stale) value of the same key, else an empty entry. */
export function rowEntries<R>(items: PlanItem[], fresh: (R | undefined)[] | undefined, old: R[] | undefined, keyOf: (r: R) => string | number): RowEntry<R>[] {
  const oldBy = new Map((old ?? []).map((r) => [keyOf(r), r]));
  return items.map((item, i) => {
    const f = fresh?.[i];
    if (f !== undefined) return { key: item.key, label: item.label, row: f, stale: false };
    const o = oldBy.get(item.key);
    return { key: item.key, label: item.label, row: o ?? null, stale: o !== undefined };
  });
}

/** Rows that have arrived, in table order. */
export function arrived<R>(rows: (R | undefined)[] | undefined): R[] {
  return (rows ?? []).filter((r): r is R => r !== undefined);
}

/** The tables of the sections while their rows are still arriving (their summary fields are only known once the part is complete). */
export function provisionalCompanions(rows: CompanionRow[], baseline_total: number): CompanionsPart {
  return { baseline_total, chosen: "", chosen_level: 0, current_companion_dps: 0, rows, ranking: [] };
}
export function provisionalSummon(rows: SummonRow[]): SummonPart {
  return { b0: 0, companion: "", companion_level: 0, boss_phase_content: rows.some((r) => r.avg_boss_dps_change !== null), rows };
}
export function provisionalCdr(rows: CdrRow[], baseline_total: number): CdrPart {
  return { baseline_total, current_cdr: -1, rows, note: "" };
}

/** Worded progress of a stream: "12 of 29 rows". */
export function progressText(p: Pick<SensProgress, "done" | "total">): string {
  return `${p.done} of ${p.total} rows`;
}
