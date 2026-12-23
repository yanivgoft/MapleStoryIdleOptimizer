import { useState } from "react";
import "./sensitivity.css";
import type { ArtifactRow, LuckSort } from "../lib/sensitivity";
import { gainPct, hasLuckSpread, luckNote, rankEquip } from "../lib/sensitivity";

/** The one name of this table everywhere (Artifacts tab, Stat values tab). */
export const ARTIFACT_RANKING_TITLE = "Artifact ranking (% DPS gain if equipped)";

/** Why the p75 / p90 columns exist (shown under the table and as the column tooltips, only when a row has them). */
export const LUCK_EXPLANATION =
  "p75 / p90 = the gain in a run with better luck than 75% / 90% of runs. % gain is the mean (the default order). Only artifacts that are a dice roll per attack vary from run to run; the others show a dash because their gain is the same every run.";

interface Props {
  rows: ArtifactRow[];
  /** show only the first N entries (default: all) */
  limit?: number;
  /** list artifacts that are not unlocked (greyed, unranked; their numbers are what-ifs at star 0) - default true */
  showLocked?: boolean;
  /** list unlocked artifacts without any DPS effect in the model (greyed, tagged "no DPS effect"; the reason is not shown) - default true */
  showNoEffect?: boolean;
  /** caption above the table */
  title?: string;
  /** the rows are still arriving: the numbers are ranked among the rows that have arrived so far, so the # column counts positions so far */
  provisional?: boolean;
}

/**
 * Equip-toggle ranking of the stat-values result (`SensitivityResult.artifacts.rows`): what each artifact is worth in DPS (time-weighted growth), best first.  Equipped ones are
 * marked (their gain is the value of keeping them: same % in both directions), no-DPS-effect artifacts and locked ones are greyed.  Self-contained (imports its own
 * stylesheet), so the Artifacts tab can reuse it as `<EquipRanking rows={sensitivity.artifacts.rows} />`.
 */
export function EquipRanking({ rows, limit, showLocked = true, showNoEffect = true, title, provisional = false }: Props) {
  const [sortBy, setSortBy] = useState<LuckSort>("mean");
  const luck = hasLuckSpread(rows);
  let entries = rankEquip(rows, { includeLocked: showLocked, includeNoEffect: showNoEffect, sortBy: luck ? sortBy : "mean" });
  if (limit !== undefined) entries = entries.slice(0, limit);
  const bestPp = Math.max(0, ...rows.filter((r) => r.unlocked && !r.no_dps_effect).map((r) => r.pct_gain - 100));
  const position = new Map(entries.filter((e) => e.group === "ranked").map((e, i) => [e.row.key, i + 1]));      // (the position in the shown order; the mean order is the engine's rank)
  return (
    <div className="sens-wrap equip-ranking">
      {luck && (
        <div className="luck-sort" role="group" aria-label="Order the artifact ranking by">
          Order by{" "}
          {(["mean", "p75", "p90"] as LuckSort[]).map((level) => (
            <button key={level} type="button" className={`link${sortBy === level ? " on" : ""}`} aria-pressed={sortBy === level} onClick={() => setSortBy(level)}>
              {level === "mean" ? "mean gain" : `${level} gain`}
            </button>
          ))}
        </div>
      )}
      <table className="sens-table">
        {title && <caption className="sr-only">{title}</caption>}
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">Artifact</th>
            <th scope="col" className="num">% gain</th>
            {luck && (
              <>
                <th scope="col" className="num luck" title={LUCK_EXPLANATION}>p75</th>
                <th scope="col" className="num luck" title={LUCK_EXPLANATION}>p90</th>
              </>
            )}
            <th scope="col">Relative</th>
          </tr>
        </thead>
        <tbody>
          {entries.map(({ group, row }) => {
            const dim = group !== "ranked";
            const pp = row.pct_gain - 100;
            const frac = !dim && bestPp > 0 && pp > 0 ? pp / bestPp : 0;
            return (
              <tr key={row.key} className={`${dim ? "dim" : ""}${row.equipped ? " current" : ""}`} data-group={group}>
                <td className="rank">{group === "ranked" ? (!provisional && (sortBy === "mean" || !luck) ? row.rank_position : position.get(row.key)) : "–"}</td>
                <td>
                  <span className="label-main">{row.label}</span> <span className="chip">{row.rank}</span>
                  {row.equipped && <span className="chip ok">equipped</span>}
                  {row.baked_into_inputs && <span className="chip">typed in Calculator</span>}
                  {group === "no_effect" && <span className="sub">no DPS effect</span>}
                  {group === "locked" && <span className="sub">not unlocked</span>}
                </td>
                <td className={`num${pp < 0 ? " neg" : ""}`}>{group === "no_effect" ? "–" : gainPct(row.pct_gain)}</td>
                {luck && (
                  <>
                    <td className="num luck" title={luckNote(row) ?? undefined}>{group === "no_effect" || !row.gain_p75 ? "–" : gainPct(row.gain_p75.pct_gain)}</td>
                    <td className="num luck" title={luckNote(row) ?? undefined}>{group === "no_effect" || !row.gain_p90 ? "–" : gainPct(row.gain_p90.pct_gain)}</td>
                  </>
                )}
                <td>
                  {!dim && (
                    <span className="sens-bar" aria-hidden="true">
                      <span style={{ width: `${Math.round(frac * 100)}%` }} />
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {luck && <p className="hint luck-hint">{LUCK_EXPLANATION}</p>}
    </div>
  );
}
