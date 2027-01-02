import { pityCap, rollValueOptions, type CubesMeta, type GearRowState } from "./cubes";
import type { PotentialTables } from "./artifactPotentials";
import type { ArtifactLine } from "../types";

const key = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
const aliases: Record<string, string> = {
  companionsummoningdurationincrease: "companionsummoningtimeincrease",
  allskilllevels: "allskilllevel",
  mainstatper1level: "mainstatperlevel",
  skillcooldowndecrease: "skillcooldowndecreaseseconds",
};
export function parseRoll(text: string, stats: string[]) {
  const m = text.trim().match(/^(.+?)\s*\+?\s*([0-9]+(?:,[0-9]{3})*(?:\.\d+)?)\s*(%|sec|s)?$/i);
  if (!m) return null;
  const id = key(m[1]);
  const stat = stats.find(
    (s) =>
      key(s) === (aliases[id] ?? id) &&
      (s.includes("%") || s === "Defense Penetration") === (m[3] === "%") &&
      s.endsWith("(seconds)") === /^(sec|s)$/i.test(m[3] ?? ""),
  );
  return stat ? { stat, value: Number(m[2].replaceAll(",", "")) } : null;
}
export interface TrackText {
  rarity: string;
  pity: string;
  lines: string[];
}
export function gearReading(meta: CubesMeta, slot: string, type: string, raw: TrackText): GearRowState | null {
  const rarity = meta.rarities.find(
    (r) => key(r.label) === key(raw.rarity) || (r.key === "epic" && key(raw.rarity) === "epi"),
  )?.key;
  if (!rarity) return null;
  const cap = pityCap(meta, type, rarity);
  const counter = raw.pity.replace(/\s/g, "").match(/^(\d+)\/(\d[\d/]*)$/);
  const pity = cap === 0 ? 0 : counter && Number(counter[2].replaceAll("/", "")) === cap ? Number(counter[1]) : null;
  if (pity === null || (cap > 0 && pity >= cap) || raw.lines.length !== 3) return null;
  const lines = [];
  for (const [i, text] of raw.lines.entries()) {
    const line = parseRoll(text, meta.stats);
    if (!line || !rollValueOptions(meta, slot, rarity, i, line.stat).some((o) => o.value === line.value)) return null;
    lines.push(line);
  }
  return { rarity, pity, lines };
}
export function artifactReading(tables: PotentialTables, text: string): ArtifactLine | null {
  const line = parseRoll(text, tables.stats);
  if (!line) return null;
  const matches = tables.rarities.filter((r) => tables.values[line.stat]?.[r] === line.value);
  return matches.length === 1 ? { stat: line.stat, rarity: matches[0] } : null;
}
export function sameArtifact(label: string, title: string) {
  return key(label) === key(title) || key(label) + "i" === key(title);
}
