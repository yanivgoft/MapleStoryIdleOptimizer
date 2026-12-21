import type { ComputeResult } from "../types";
import type { CompanionsPart } from "./sensitivity";

/** Each compute call selects its own potion, summon and player holds.
 * Keep the same phase weighting as the quick comparison. */
export async function planCompanions(
  part: CompanionsPart, weight: number,
  compute: (name: string, level: number) => Promise<ComputeResult>,
) {
  const baseline = await compute("None", 0);
  const rows = [];
  for (const row of part.rows) {
    if (!row.unlocked) {
      rows.push(row);
      continue;
    }
    const run = await compute(row.name, row.level);
    const boss = baseline.boss_dps ? run.boss_dps / baseline.boss_dps : 1;
    const normal = baseline.normal_dps ? run.normal_dps / baseline.normal_dps : 1;
    const ratio = (1 - weight) * boss + weight * normal;
    rows.push({...row, pct_gain: 100 * ratio, dps_gain: baseline.total_dps * (ratio - 1),
      companion_dps: run.companion?.dps ?? 0, companion_boss_dps: run.companion?.boss_dps ?? 0,
      companion_normal_dps: run.companion?.normal_dps ?? 0, summon_time_s: run.companion?.summon_time_s});
  }
  const ranked = rows.filter(r => r.unlocked).sort((a, b) => b.pct_gain - a.pct_gain);
  ranked.forEach((r, i) => { r.rank_position = i + 1; });
  return {...part, rows, ranking: ranked.map(r => r.name)};
}

export interface Replay {
  total_dps: number;
  companion_dps: number;
  boss_dps: number;
  normal_dps: number;
  summon_time_s: number;
  potion: number | null;
  casts: [string, number][];
}

/** World Boss is a single phase. Rebuild every candidate on every owned plan.
 * Keep the candidate's own plan on ties, independent of request order. */
export async function replayWorldBoss(
  part: CompanionsPart, baseline: number,
  replay: (name: string, level: number, levels: Record<string, number>) => Promise<Record<string, Replay>>,
): Promise<CompanionsPart> {
  const owned = part.rows.filter(row => row.unlocked);
  const levels = Object.fromEntries(owned.map(row => [row.name, row.level]));
  const best = new Map<string, {source: string; run: Replay}>();
  for (const donor of owned) {
    const results = await replay(donor.name, donor.level, levels);
    for (const row of owned) {
      const run = results[row.name];
      if (!run || !Number.isFinite(run.total_dps)) throw new Error("Incomplete World Boss replay");
      const prior = best.get(row.name);
      if (!prior || run.total_dps > prior.run.total_dps ||
          (run.total_dps === prior.run.total_dps && (donor.name === row.name ||
            (prior.source !== row.name && donor.name < prior.source)))) {
        best.set(row.name, {source: donor.name, run});
      }
    }
  }
  const rows = part.rows.map(row => {
    const winner = best.get(row.name);
    if (!winner) return row;
    const {run, source} = winner;
    return {...row, dps_gain: run.total_dps - baseline, pct_gain: baseline ? 100 * run.total_dps / baseline : 100,
      companion_dps: run.companion_dps, companion_boss_dps: run.boss_dps, companion_normal_dps: run.normal_dps,
      summon_time_s: run.summon_time_s, replay: {source, casts: run.casts, potion: run.potion}};
  });
  const ranked = rows.filter(r => r.unlocked).sort((a, b) => b.dps_gain - a.dps_gain);
  ranked.forEach((r, i) => { r.rank_position = i + 1; });
  return {...part, rows, ranking: ranked.map(r => r.name)};
}
