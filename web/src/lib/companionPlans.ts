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
