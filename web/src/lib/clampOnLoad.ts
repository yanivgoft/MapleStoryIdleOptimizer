// Values a SAVED profile, a draft or an Excel workbook may hold above what the calculator accepts today, and that are clamped to the schema maximum on load
// instead of being rejected: Defense Penetration used to reach 100 (the engine's cap is 99.9 %, positive defense always reduces damage), so a profile or workbook
// saved with 100 would otherwise open with a validation error on a field the user did not touch.  The user is told what was changed (a message per field).
import type { ClassSchema, Field, FormState, Scalar, Values } from "../types";

/** Engine keys that are clamped to the schema maximum on load (everything else keeps the old "kept as typed + flagged" behaviour). */
export const CLAMP_TO_MAX_KEYS: readonly string[] = ["def_pen"];

const fmt = (n: number): string => String(Math.round(n * 1e6) / 1e6);

/** The message for a value that was clamped. */
export function clampMessage(field: Pick<Field, "label" | "unit">, value: number, max: number): string {
  const unit = field.unit === "%" ? "%" : "";
  return `${field.label} was ${fmt(value)}${unit}, above the maximum of ${fmt(max)}${unit}; set to ${fmt(max)}${unit}.`;
}

/** ``value`` clamped to the field's schema maximum when the field is one of ``CLAMP_TO_MAX_KEYS`` and the value is a number above it; else null (no change). */
export function clampedValue(field: Pick<Field, "key" | "max" | "type">, value: Scalar): number | null {
  if (!CLAMP_TO_MAX_KEYS.includes(field.key) || (field.type !== "int" && field.type !== "float")) return null;
  if (typeof value !== "number" || !Number.isFinite(value) || field.max == null) return null;
  return value > field.max ? field.max : null;
}

function clampValues(schema: ClassSchema, values: Values, notes: string[], where: string): Values {
  let out = values;
  for (const f of schema.fields) {
    if (f.computed || !(f.key in values)) continue;
    const to = clampedValue(f, values[f.key]);
    if (to === null) continue;
    if (out === values) out = { ...values };
    notes.push(`${where}${clampMessage(f, values[f.key] as number, to)}`);
    out[f.key] = to;
  }
  return out;
}

/** The state with every clamped field fixed and the messages (one per changed field and content type; the shared values once). Unchanged state objects are returned as they are. */
export function clampToMax(schema: ClassSchema, state: FormState): { state: FormState; notes: string[] } {
  const notes: string[] = [];
  const shared = clampValues(schema, state.shared, notes, "");
  let perContent = state.perContent;
  for (const [ct, values] of Object.entries(state.perContent)) {
    const fixed = clampValues(schema, values, notes, `${ct}: `);
    if (fixed !== values) {
      if (perContent === state.perContent) perContent = { ...state.perContent };
      perContent[ct] = fixed;
    }
  }
  if (!notes.length) return { state, notes };
  return { state: { ...state, shared, perContent }, notes };
}
