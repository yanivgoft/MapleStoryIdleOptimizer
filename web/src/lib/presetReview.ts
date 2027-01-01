import type { ClassSchema, Field, FormState } from "../types";
import { groupFields, visibleGroups, parseNumber, setValue } from "./schemaForm";
import type { Reading } from "./presetReadings";

export interface Proposal {
  field: Field;
  text: string;
  selected: boolean;
  source: string;
  warning?: string;
}

export function checked(field: Field, text: string) {
  if (field.type !== "int" && field.type !== "float") return null;
  const result = parseNumber(text, field.type, field.min, field.max);
  return result.ok ? result.value : null;
}

export function review(schema: ClassSchema, content: string, photos: Reading[][]): Proposal[] {
  const fields = visibleGroups(groupFields(schema), content).flatMap((g) => g.fields);
  const proposals: Proposal[] = [];
  for (const field of fields) {
    // Non-converters in PvP need total defense, not the detail's flat component.
    if (field.key === "defense" && !fields.some((f) => f.key === "defense_pct")) continue;
    const hits = photos.flatMap((photo, i) =>
      photo.filter((r) => r.key === field.key).map((r) => ({ ...r, photo: i + 1 })),
    );
    if (!hits.length) continue;
    const values = [...new Set(hits.map((h) => h.value))];
    const text = values.length === 1 ? String(values[0]) : "";
    const warning =
      values.length > 1 ? "Different readings: " + values.join(" / ") : hits.find((h) => h.warning)?.warning;
    proposals.push({
      field,
      text,
      warning,
      source: hits.map((h) => h.photo).join(", "),
      selected: !warning && checked(field, text) !== null,
    });
  }
  return proposals;
}

export function applyReviewed(state: FormState, rows: Proposal[]) {
  let next = state;
  for (const { field, selected, text } of rows) {
    if (!selected) continue;
    const value = checked(field, text);
    if (value === null) throw new Error("Invalid value for " + field.label);
    next = setValue(next, field, value);
  }
  return next;
}
