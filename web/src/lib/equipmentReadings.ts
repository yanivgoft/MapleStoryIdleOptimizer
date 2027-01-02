import { ATTACK_STAT, blankSide, EQUIP_LINES } from "./equipment";

const names: Record<string, string> = {
  attack: ATTACK_STAT,
  atk: ATTACK_STAT,
  defense: "Defense (flat)",
  def: "Defense (flat)",
  mindamage: "Min Damage %",
  maxdamage: "Max Damage %",
  damagemin: "Min Damage %",
  damagemax: "Max Damage %",
  mindamagemultiplier: "Min Damage %",
  maxdamagemultiplier: "Max Damage %",
  mindamageratio: "Min Damage %",
  maxdamageratio: "Max Damage %",
  damage: "Damage %",
  criticalrate: "Critical Rate %",
  critrate: "Critical Rate %",
  criticaldamage: "Critical Damage %",
  critdamage: "Critical Damage %",
  bossmonsterdamage: "Boss Monster Damage %",
  bossdamage: "Boss Monster Damage %",
  normalmonsterdamage: "Normal Monster Damage %",
  normaldamage: "Normal Monster Damage %",
  defensepenetration: "Defense Penetration %",
  defpenetration: "Defense Penetration %",
  finaldamage: "Final Damage %",
  basicattackdamage: "Basic Attack Damage %",
  skilldamage: "Skill Damage %",
  attackspeed: "Attack Speed %",
  buffdurationincrease: "Buff Duration Increase %",
  companionsummoningdurationincrease: "Companion Summoning Time Increase %",
  companionsummoningtimeincrease: "Companion Summoning Time Increase %",
  skillcooldowndecrease: "Skill Cooldown Decrease (seconds)",
};
function statName(label: string, pct: boolean) {
  const id = label.toLowerCase().replace(/[^a-z0-9]/g, "");
  if (id === "mainstat" || id === "maxmp") return (id === "maxmp" ? "Max MP" : "Main Stat") + (pct ? " %" : " (flat)");
  const tier = id.match(/^(1st|2nd|3rd|4th)jobskill(?:lv|level)s?$/);
  if (tier) return "Skill Level Bonus — " + tier[1] + " Job";
  if (/^all(?:job)?skill(?:lv|level)s?$/.test(id)) return "Skill Level Bonus — All Skills";
  return Object.hasOwn(names, id) ? names[id] : null;
}

export function equipmentLine(text: string) {
  // Only one displayed amount is authoritative. Never take the last
  // number from a line containing an additional comparison delta.
  const parts = text.trim().match(/^(.+?)\s*\+?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(%|sec|s)?$/i);
  if (!parts) return null;
  const [, name, raw, unit] = parts;
  if (/[\d%,+-]/.test(name.trim().replace(/^(1st|2nd|3rd|4th)/i, ""))) return null;
  const stat = statName(name, unit === "%");
  if (!stat || stat.endsWith("%") !== (unit === "%")) return null;
  const seconds = stat.endsWith("(seconds)");
  if (seconds !== /^(s|sec)$/i.test(unit ?? "")) return null;
  const value = Number(raw.replaceAll(",", ""));
  if (!Number.isFinite(value) || value <= 0 || value > Number.MAX_SAFE_INTEGER) return null;
  if (!seconds && unit !== "%" && !Number.isInteger(value)) return null;
  return { stat, value };
}

export function equipmentDraft(texts: string[], stats: string[]) {
  const side = blankSide();
  const skipped: string[] = [];
  let index = 0;
  for (const text of texts) {
    const line = equipmentLine(text);
    if (!line || !stats.includes(line.stat)) {
      skipped.push(text);
    } else if (line.stat === ATTACK_STAT && side.attack === null) {
      side.attack = line.value;
    } else if (index < EQUIP_LINES) {
      side.lines[index++] = line;
    } else skipped.push(text);
  }
  return { side, skipped, count: index + Number(side.attack !== null) };
}
