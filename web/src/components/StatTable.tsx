import "./sensitivity.css";
import type { RowEntry, SensitivityMeta, StatRow } from "../lib/sensitivity";
import { formatStatValue, formatUnits, gainPct, hasValue, relativeValues, statLabel, STEP_SHORT } from "../lib/sensitivity";

interface Props {
  rows?: StatRow[];
  /** while the rows are still arriving (`rowEntries`): every stat of the table in game order - arrived, stale (an older value being recalculated, dimmed) or still missing */
  entries?: RowEntry<StatRow>[];
  /** with `entries`: nothing more is coming (the stream stopped), so a missing row says "not calculated" instead of "calculating" */
  settled?: boolean;
  meta?: SensitivityMeta | null; // kept for callers; the table shows no prose from it
}

/** The stats in game stat order (no ranking: stats come in different quantities): units per +1% DPS right after the stat name (first thing visible on a phone), then current / after one step, % gain of one step, relative bar; no prose (the how-to-read text is in the About block). */
export function StatTable({ rows, entries, settled = false }: Props) {
  const complete = entries === undefined;
  const list: RowEntry<StatRow>[] = entries ?? (rows ?? []).map((r) => ({ key: r.key, label: r.label, row: r, stale: false }));
  const rel = relativeValues(list.flatMap((e) => (e.row && !e.stale ? [e.row] : [])));   // (bars only compare rows of the same calculation; while rows arrive they would keep resizing, so they wait for the full table)
  return (
    <div className="sens-wrap">
      <table className="sens-table stat-table">
        <caption className="sr-only">Stat values, one step of each stat</caption>
        <thead>
          <tr>
            <th scope="col">Stat</th>
            <th scope="col" className="num">Units per +1% DPS</th>
            <th scope="col" className="num">Current</th>
            <th scope="col" className="num">After one step</th>
            <th scope="col">Step</th>
            <th scope="col" className="num">% gained per step</th>
            <th scope="col">Relative value</th>
          </tr>
        </thead>
        <tbody>
          {list.map((e) => {
            const r = e.row;
            if (r === null) {
              // not arrived yet: the stat's name and a dash per column, marked for assistive technology
              return (
                <tr key={e.key} className="dim pending" data-stat={e.key} data-state={settled ? "missing" : "pending"}>
                  <td>
                    <span className="label-main">{statLabel(e.label)}</span>
                  </td>
                  <td className="num">{settled ? "not calculated" : "calculating..."}</td>
                  <td className="num" aria-hidden="true">–</td>
                  <td className="num" aria-hidden="true">–</td>
                  <td className="step" />
                  <td className="num" aria-hidden="true">–</td>
                  <td />
                </tr>
              );
            }
            const valued = hasValue(r);
            return (
              <tr key={r.key} className={`${valued ? "" : "dim"}${e.stale ? " recalculating" : ""}`} data-stat={r.key} data-state={e.stale ? "stale" : undefined}>
                <td>
                  <span className="label-main">{statLabel(r.label)}</span>
                </td>
                <td className="num">
                  <strong>{formatUnits(r.units_per_1pct)}</strong>
                </td>
                <td className="num">{formatStatValue(r.current)}</td>
                <td className="num">{formatStatValue(r.new)}</td>
                <td className="step">{STEP_SHORT[r.type] ?? ""}</td>
                <td className={`num${r.pct_gain < 100 ? " neg" : ""}`}>{gainPct(r.pct_gain)}</td>
                <td>
                  {complete && (
                    <span className="sens-bar" aria-hidden="true">
                      <span style={{ width: `${Math.round((rel.get(r.key) ?? 0) * 100)}%` }} />
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
