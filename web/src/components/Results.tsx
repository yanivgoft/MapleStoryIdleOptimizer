import { useMemo } from "react";
import type { ComputeResult } from "../types";
import { BarChart, type Bar } from "./BarChart";
import { formatNumber, formatPercent } from "../lib/format";

const HIDDEN_DERIVED = new Set(["monster_type", "chapter", "stage", "breakthrough_normal_weight_pct", "breakthrough_stage_index", "monster_defense", "fight_duration"]);

function derivedText(v: unknown): string {
  if (typeof v === "number") return formatNumber(v, 4);
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (v && typeof v === "object") {
    return Object.entries(v as Record<string, unknown>)
      .map(([k, x]) => `${k} ${typeof x === "number" ? formatNumber(x, 4) : String(x)}`)
      .join(" · ");
  }
  return v === null || v === undefined ? "–" : String(v);
}

function titleCase(key: string) {
  return key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

const mp = (n: number) => Math.round(n).toLocaleString("en-US");       // MP amounts (not DPS) are shown in full

/** The Total MP after which more MP adds no DPS (the rotation's own search, see engine/common/timeline.py ``sweet_spots``). */
export function MpSweetSpot({ spot, totalMp }: { spot?: { full: number | null; amp: number | null; icy: number | null }; totalMp: number }) {
  if (!spot || (spot.full == null && spot.amp == null && spot.icy == null)) return null;
  const mine = totalMp > 0 ? ` You have ${mp(totalMp)}.` : "";
  return (
    <div className="card mp-sweet" data-testid="mp-sweet-spot">
      <div className="label">MP sweet spot</div>
      {spot.full != null && <p>More than <strong>{mp(spot.full)}</strong> Total MP adds no DPS: the pool is just empty when the potion is used.{mine}</p>}
      {spot.amp != null && <p>More than <strong>{mp(spot.amp)}</strong> Total MP adds no DPS: the pool goes down to exactly 35% (Element Amplification) before the next potion.{mine}</p>}
      {spot.icy != null && <p>Staying at 75% MP or more for Icy Soul Rock takes <strong>{mp(spot.icy)}</strong> Total MP.</p>}
    </div>
  );
}

export function Results({ result, busy, stale, totalMp = 0 }: { result: ComputeResult; busy: boolean; stale: boolean; totalMp?: number }) {
  // No companion chosen: the block can still carry a stun effect (e.g. Hero's Rush lengthening the boss phase); it is not a companion.
  const c = result.companion;
  const hasCompanion = !!c && c.choice !== "None";
  const split = hasCompanion && c!.own_dps !== undefined && c!.effects_dps !== undefined;       // own damage and buffs to you, reported separately
  const bars = useMemo<Bar[]>(() => {
    const rows: Bar[] = result.skills.filter((s) => s.unlocked && s.dps > 0).map((s) => ({ label: s.name, value: s.dps, share: s.phase_share ?? s.share }));
    const comp = result.companion;
    if (comp && comp.dps > 0) {
      if (comp.choice !== "None" && comp.own_dps !== undefined && comp.effects_dps !== undefined) {
        // the companion's own damage and what it does for you (stun uplift, buffs) are two different things: two bars
        const t = result.total_dps;
        if (comp.own_dps > 0) rows.push({ label: `Companion ${comp.choice}: damage`, value: comp.own_dps, share: comp.own_phase_share ?? (t > 0 ? comp.own_dps / t : 0), highlight: true });
        if (comp.effects_dps > 0) rows.push({ label: `Companion ${comp.choice}: buffs to you`, value: comp.effects_dps, share: comp.effects_phase_share ?? (t > 0 ? comp.effects_dps / t : 0), highlight: true });
      } else rows.push({ label: comp.choice === "None" ? "Stun effect" : `Companion: ${comp.choice}`, value: comp.dps, share: comp.phase_share ?? comp.share, highlight: true });
    }
    return rows.sort((a, b) => b.share - a.share);
  }, [result]);

  const sortedSkills = useMemo(() => [...result.skills].sort((a, b) => (b.phase_share ?? b.share) - (a.phase_share ?? a.share)), [result]);
  const ofTotal = (v: number) => (result.total_dps > 0 ? v / result.total_dps : null);
  const branchShare = (v: number, branchTotal: number) => (branchTotal > 0 ? formatPercent(v / branchTotal) : "–");
  const derivedRows = Object.entries(result.derived).filter(([k]) => !HIDDEN_DERIVED.has(k));

  return (
    <section className={`results${busy || stale ? " busy" : ""}`} aria-busy={busy}>
      <span className="sr-only" aria-live="polite" role="status">
        Total DPS updated
      </span>
      <div className="total card">
        <div className="label">
          Total DPS
          {busy && <span className="updating"> Updating...</span>}
        </div>
        <div className="big">{formatNumber(result.total_dps)}</div>
        <div className="sub">
          {result.engine_on && (
            <span className="pill on" title="Buffs, stuns and KO phases are placed second by second over the fight">
              Detailed simulation
            </span>
          )}
          <span>Player {formatPercent(ofTotal(result.player_dps), 0)}</span>
          {c && c.dps > 0 && !split && <span>{hasCompanion ? "Companion" : "Stun effect"} {formatPercent(ofTotal(c.dps), 0)}</span>}
          {c && split && <span>Companion damage {formatPercent(ofTotal(c.own_dps!), 0)}</span>}
          {c && split && <span>Companion buffs to you {formatPercent(ofTotal(c.effects_dps!), 0)}</span>}
        </div>
      </div>
      {!!result.notes?.length && (
        <div className="card result-notes" data-testid="result-notes">
          {result.notes.map((n) => <p key={n} className="note">{n}</p>)}
        </div>
      )}
      <MpSweetSpot spot={result.mp_sweet_spot ?? result.timeline?.mp_sweet_spot} totalMp={totalMp} />
      <div className="split">
        <div className="card">
          <div className="label">Boss only (% of Total DPS)</div>
          <div className="mid">{formatPercent(ofTotal(result.boss_dps), 0)}</div>
        </div>
        <div className="card">
          <div className="label">Normal monsters only (% of Total DPS)</div>
          <div className="mid">{result.normal_dps > 0 ? formatPercent(ofTotal(result.normal_dps), 0) : result.derived.monster_type === "pvp" ? "n/a (PvP)" : "n/a (boss fight)"}</div>
        </div>
      </div>

      <div className="card">
        <h2>Share of Total DPS by skill</h2>
        <BarChart bars={bars} title="Share of Total DPS by skill, highest first" />
      </div>

      <div className="card">
        <h2>Breakdown</h2>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Skill breakdown table">
          <table>
            <thead>
              <tr>
                <th scope="col">Skill</th>
                <th scope="col" className="num">Share</th>
                <th scope="col" className="num">Boss share</th>
                <th scope="col" className="num">Normal share</th>
              </tr>
            </thead>
            <tbody>
              {sortedSkills.map((s) => (
                <tr key={s.key} className={s.unlocked ? "" : "locked"}>
                  <th scope="row">
                    {s.name}
                    {!s.unlocked && <span className="tag">locked</span>}
                  </th>
                  <td className="num">{formatPercent(s.phase_share ?? s.share)}</td>
                  <td className="num">{branchShare(s.boss_dps, result.boss_dps)}</td>
                  <td className="num">{branchShare(s.normal_dps, result.normal_dps)}</td>
                </tr>
              ))}
              {c && split && (
                <>
                  <tr className="companion">
                    <th scope="row">
                      Companion damage: {c.choice} <span className="tag">Lv {c.level}</span>
                    </th>
                    <td className="num">{formatPercent(ofTotal(c.own_dps!))}</td>
                    <td className="num">{branchShare(c.own_boss_dps!, result.boss_dps)}</td>
                    <td className="num">{branchShare(c.own_normal_dps!, result.normal_dps)}</td>
                  </tr>
                  <tr className="companion">
                    <th scope="row">Companion buffs to you</th>
                    <td className="num">{formatPercent(ofTotal(c.effects_dps!))}</td>
                    <td className="num">{branchShare(c.effects_boss_dps!, result.boss_dps)}</td>
                    <td className="num">{branchShare(c.effects_normal_dps!, result.normal_dps)}</td>
                  </tr>
                </>
              )}
              {c && !split && (hasCompanion || c.dps > 0) && (
                <tr className="companion">
                  <th scope="row">
                    {hasCompanion ? (
                      <>
                        Companion: {c.choice} <span className="tag">Lv {c.level}</span>
                      </>
                    ) : (
                      "Stun effect (no companion)"
                    )}
                  </th>
                  <td className="num">{formatPercent(c.phase_share ?? c.share)}</td>
                  <td className="num">{branchShare(c.boss_dps, result.boss_dps)}</td>
                  <td className="num">{branchShare(c.normal_dps, result.normal_dps)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {c && hasCompanion && (
          <p className="note">
            Companion summoned every {formatNumber(c.summon_time_s)}s for {formatNumber(c.window_s)}s.
          </p>
        )}
      </div>

      <details className="card">
        <summary>Advanced: calculation details</summary>
        <dl className="derived">
          {derivedRows.map(([k, v]) => (
            <div key={k}>
              <dt>{titleCase(k)}</dt>
              <dd>{derivedText(v)}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}
