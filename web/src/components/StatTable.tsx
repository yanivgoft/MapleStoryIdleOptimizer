import "./sensitivity.css";
import type { RowEntry, SensitivityMeta, StatRow } from "../lib/sensitivity";
import { formatUnits, hasValue, statLabel } from "../lib/sensitivity";

interface Props {
  rows?: StatRow[];
  /** while the rows are still arriving (`rowEntries`): every stat of the table in game order - arrived, stale (an older value being recalculated, dimmed) or still missing */
  entries?: RowEntry<StatRow>[];
  /** with `entries`: nothing more is coming (the stream stopped), so a missing row says "not calculated" instead of "calculating" */
  settled?: boolean;
  meta?: SensitivityMeta | null; // kept for callers; the table shows no prose from it
}

export function StatTable({ rows, entries, settled = false }: Props) {
  const list: RowEntry<StatRow>[] = entries ?? (rows ?? []).map((r) => ({ key: r.key, label: r.label, row: r, stale: false }));
  return (
    <div className="sens-wrap">
      <table className="sens-table stat-table">
        <caption className="sr-only">Stat values</caption>
        <thead>
          <tr>
            <th scope="col">Stat</th>
            <th scope="col" className="num">Units per +1% DPS</th>
          </tr>
        </thead>
        <tbody>
          {list.map((e) => {
            const r = e.row;
            if (r === null) {
              return (
                <tr key={e.key} className="dim pending" data-stat={e.key} data-state={settled ? "missing" : "pending"}>
                  <td>
                    <span className="label-main">{statLabel(e.label)}</span>
                  </td>
                  <td className="num">{settled ? "not calculated" : "calculating..."}</td>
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
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
