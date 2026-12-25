// What the Calculator shows as DPS (owner, 2026-12-23): the DPS of the boss phase and the DPS of the normal-monster phase, SEPARATELY, never the dollar blend of the two (the API's
// `total_dps`, which counts a cast among 15 normal monsters for far more than the same cast on the boss).  These figures are the only absolute DPS amounts of the app; every
// other DPS amount is a % (of its own branch, or the growth weighted by the content's time weights).
import type { ComputeResult, WeightsUsed } from "../types";

export type Branch = "boss" | "normal";
/** blended = both phases count (Breakthrough, Hero Dungeon); boss = a boss fight; pack = normal monsters only; duel = PvP (the opponent). */
export type DpsKind = "blended" | "boss" | "pack" | "duel";

export interface DpsView {
  kind: DpsKind;
  /** the time weights of the two branches (they add up to 1) */
  weights: Record<Branch, number>;
  /** the branches that count, in display order: both for a blended fight, one otherwise */
  shown: Branch[];
}

type Source = Pick<ComputeResult, "derived"> & { weights?: ComputeResult["weights"] };

/** The result's own time weights (`weights`), else the `derived` ones of older answers (`normal_weight`, `monster_type`). */
export function dpsView(r: Source): DpsView {
  const d = r.derived ?? {};
  const duel = d.monster_type === "pvp";
  const raw = r.weights?.normal ?? (typeof d.normal_weight === "number" ? d.normal_weight : 0);
  const normal = duel ? 0 : Math.min(1, Math.max(0, raw));
  const weights = { boss: 1 - normal, normal };
  if (normal > 0 && normal < 1) return { kind: "blended", weights, shown: ["boss", "normal"] };
  if (normal >= 1) return { kind: "pack", weights, shown: ["normal"] };
  return { kind: duel ? "duel" : "boss", weights, shown: ["boss"] };
}

/** The label of a shown figure: by what it is. */
export function figureLabel(view: DpsView, branch: Branch): string {
  if (branch === "normal") return "Normal monsters DPS";
  return view.kind === "duel" ? "PvP DPS" : "Boss DPS";
}

/** What the column of a branch's skill shares is called: "Boss share" / "Normal share" side by side in a blended fight, "Share" alone otherwise. */
export function shareHeader(view: DpsView, branch: Branch): string {
  if (view.kind !== "blended") return "Share";
  return branch === "boss" ? "Boss share" : "Normal share";
}

/** The DPS total of one branch of a result (companion included). */
export function branchTotal(r: Pick<ComputeResult, "boss_dps" | "normal_dps">, branch: Branch): number {
  return branch === "boss" ? r.boss_dps : r.normal_dps;
}

/** A part of a branch total as a fraction (null when the branch has no DPS). */
export function ofBranch(v: number | null | undefined, total: number): number | null {
  return v === null || v === undefined || !(total > 0) ? null : v / total;
}

/** A row's share over the whole fight: its share of each shown branch, weighted by the time weights (the share of the only branch in a single-branch fight). */
export function rowShare(view: DpsView, r: Pick<ComputeResult, "boss_dps" | "normal_dps">, part: { boss: number; normal: number }): number {
  return view.shown.reduce((sum, b) => sum + view.weights[b] * (ofBranch(part[b], branchTotal(r, b)) ?? 0), 0);
}

/** The time-weighted growth, in %, of a result over another one (the boss and the normal-monster DPS each grow on their own; the content's time weights blend the two ratios). */
export function weightedGainPct(view: DpsView, now: Pick<ComputeResult, "boss_dps" | "normal_dps">, before: Pick<ComputeResult, "boss_dps" | "normal_dps"> | null | undefined): number | null {
  if (!before) return null;
  let ratio = 0;
  for (const b of view.shown) {
    const base = branchTotal(before, b);
    if (!(base > 0)) return null;
    ratio += view.weights[b] * (branchTotal(now, b) / base);
  }
  // (weights of a single-branch fight are 1 on the shown branch; of a blended one they add up to 1)
  return (ratio - 1) * 100;
}

/** The sentence under every percentage that says what it is a percentage of (a hover text): there is no single DPS figure to take it of. */
export const WEIGHTED_NOTE =
  "The boss DPS and the normal-monster DPS each grow on their own; the two growths are blended by the content's time weights (Chapter Breakthrough: from how far your current setup is from each goal, " +
  "the pack cleared and the boss killed; Hero Dungeon: the Boss / Normal emphasis). " +
  "In a boss fight, a pack fight or PvP it is simply the growth of that one DPS.";

/** Header of a percentage column that is such a weighted growth. */
export const WEIGHTED_HEADER = "% DPS (time-weighted)";

/** The note of the long-term tabs (Cubes, Equipment compare, Artifact potentials) when their boss / pack weights were limited (owner, 2026-12-24: gear is a long-term decision, so a character that
 *  is very strong on one side is not priced as if the other side did not count); null when the weights were not changed (inside the band, single-branch content, older answers). */
export const SKILL_LEVEL_NOTE = "Skill level lines are priced as if you had unlimited MP: an MP shortage is fixed with MP, not with gear.";

/** The note of the tabs that price skill-level lines (Cubes, Equipment compare; the Artifact potentials have no skill-level stat) when the answer says it priced them by their damage alone (additive
 *  `skill_level_pricing: "unlimited_mp"`, a character with a Total MP; owner, 2026-12-25: 'we don't want the user to think he has a bad roll when he just has MP problems to fix').  The Stat values rows keep the MP price. */
export function skillLevelNote(pricing: string | null | undefined): string | null {
  return pricing === "unlimited_mp" ? SKILL_LEVEL_NOTE : null;
}

export function longTermNote(w: WeightsUsed | null | undefined): string | null {
  if (!w || !w.clamped) return null;
  const [lo] = w.band ?? [0.3, 0.7];
  const pct = (x: number) => Math.round(x * 100);
  return `Boss / pack weights are limited to ${pct(lo)}:${pct(1 - lo)} for long-term gear decisions (derived: ${pct(w.derived.boss)} / ${pct(w.derived.normal)}).`;
}
