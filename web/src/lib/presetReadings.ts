export type Line = { text: string; y: number };
export type Reading = { key: string; value: number; warning?: string };

// Names are from English Stat Info, not necessarily the calculator labels.
// Only secondary stats can use the summary totals. Primary stats need + and %.
const rows: Record<string, string> = {
  maxmp: "total_mp",
  criticalrate: "crit_rate",
  criticaldamage: "crit_damage",
  attackspeed: "attack_speed",
  str: "str",
  dex: "dex",
  int: "int",
  luk: "luk",
  mprecoverypersec: "mp_regen",
  damage: "damage",
  damageamplification: "damage_amp",
  basicattackdamage: "basic_attack_damage",
  skilldamage: "skill_damage",
  defensepenetration: "def_pen",
  bossmonsterdamage: "boss_damage",
  normalmonsterdamage: "normal_damage",
  statuseffectdamage: "status_effect_damage",
  mindamagemultiplier: "min_damage",
  maxdamagemultiplier: "max_damage",
  finaldamage: "final_damage",
  companionsummoningdurationincrease: "companion_summon_time_increase_pct",
  buffdurationincrease: "buff_duration_increase_pct",
  basicattacktargetincrease: "basic_attack_target_increase",
  skillcooldowndecrease: "skill_cooldown_decrease",
  "1stjobskilllv": "skill_lvl_1st",
  "2ndjobskilllv": "skill_lvl_2nd",
  "3rdjobskilllv": "skill_lvl_3rd",
  "4thjobskilllv": "skill_lvl_4th",
  allskilllevels: "skill_lvl_all",
};
const plain = new Set(["total_mp", "mp_regen", "str", "dex", "int", "luk", "basic_attack_target_increase"]);
const digits = (s: string) => (/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$/.test(s) ? Number(s.replaceAll(",", "")) : NaN);
const label = (s: string) =>
  s
    .toLowerCase()
    .replace(/\s+[‘’(|©i0][^a-z]*i?[^a-z]*$/, "")
    .replace(/[^a-z0-9]/g, "");

export function overview(labels: Line[], values: Line[]): Reading[] {
  const result: Reading[] = [];
  for (const { text, y } of values) {
    // Two-line captions straddle the number by about 8 normalized pixels.
    const nearby = labels.filter((l) => Math.abs(l.y - y) <= 11);
    if (!nearby.length || nearby.length > 2) continue;
    const name = nearby.map((l) => label(l.text)).join("");
    // A trailing information icon may appear as an extra character.
    const key = rows[name.replace(/^(min|max)damagemultiplierh$/, "$1damagemultiplier")];
    if (typeof key !== "string") continue;
    const s = text.replace(/\s+(?=%|sec$)/g, "");
    let value: number;
    if (key === "skill_cooldown_decrease") {
      if (!s.endsWith("sec")) continue; // A separate row reports a percentage.
      value = digits(s.slice(0, -3).replace(/^O$/, "0"));
    } else if (plain.has(key) || key.startsWith("skill_lvl_")) value = digits(s);
    else if (s.endsWith("%")) value = digits(s.slice(0, -1));
    else continue;
    if (Number.isFinite(value)) result.push({ key, value });
  }
  return result;
}

export function details(lines: Line[], numbers: Line[]): Reading[] {
  const title = lines[0]?.text.trim().toLowerCase();
  if (!["attack", "defense", "str", "int", "dex", "luk"].includes(title)) return [];
  const anchor = lines.find((l) => /current stats/i.test(l.text));
  if (!anchor) return [];
  const token = (dy: number) => numbers.find((l) => Math.abs(l.y - anchor.y - dy) < 6)?.text.replace(/^:\s*/, "") ?? "";
  const flat = digits(token(25));
  const pctText = token(42);
  const pct = pctText.endsWith("%") ? digits(pctText.slice(0, -1)) : NaN;
  if (!Number.isFinite(flat) || !Number.isFinite(pct)) return [];
  const total = lines.find((l) => /^total\b/i.test(l.text))?.text.replace(/^total\s*:?\s*/i, "") ?? "";
  const short = total.match(/^(\d+)M\s+(\d+)K$/);
  const displayed = short ? Number(short[1]) * 1e6 + Number(short[2]) * 1e3 : digits(total);
  const computed = flat * (1 + pct / 100);
  const warning = !(Math.abs(computed - displayed) < (short ? 1000 : 1)) ? "Check the total in Stat Info" : undefined;
  return [
    { key: title === "defense" ? "defense" : "flat_" + title, value: flat, warning },
    { key: title + "_pct", value: pct, warning },
  ];
}

// Preserve leading zeroes and grouping commas until the decimal check is done.
// A legitimate whole number and a missing decimal can both be in range.
function compact(text: string) {
  return text
    .trim()
    .replace(/^:\s*/, "")
    .replace(/\s+(?=%|sec$)/, "");
}

export function needsDecimalCheck(text: string, unitless = false) {
  const token = compact(text);
  return /^\d[\d,]*\d(?:%|sec)$/.test(token) || (unitless && /^\d{2,}$/.test(token));
}

export function recoverDecimal(original: string, retries: string[]) {
  const first = compact(original);
  const unit = first.match(/(%|sec)$/)?.[0] ?? "";
  const candidates = retries.map(compact);
  const decimal = candidates.find((s) => s.includes("."));
  if (!decimal) return { text: original };
  const number = decimal.slice(0, decimal.length - unit.length);
  if (
    candidates.length === 2 &&
    candidates.every((s) => s === decimal) &&
    decimal.endsWith(unit) &&
    Number.isFinite(digits(number)) &&
    decimal.replace(".", "").replaceAll(",", "") === first.replaceAll(",", "")
  ) {
    return { text: decimal };
  }
  return { text: original, warning: "Decimal unclear. Check the photo before applying." };
}
