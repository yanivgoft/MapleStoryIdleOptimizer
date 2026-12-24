import { useMemo } from "react";
import type { ComputeResult } from "../types";
import { BarChart, type Bar } from "./BarChart";
import { formatNumber, formatPercent } from "../lib/format";
import { WEIGHTED_NOTE, branchTotal, dpsView, figureLabel, ofBranch, rowShare, shareHeader, type Branch } from "../lib/dpsView";

/** Breakthrough: "Normal goal 90%, boss goal 75%. " (the progress of the baseline towards each goal; nothing without replay data for the stage: the notes say why the weights are 50 / 50). */
function goalsNote(g: ComputeResult["goals"]): string {
  if (!g || g.normal_progress === null || g.boss_progress === null) return "";
  return `Normal goal ${Math.round(g.normal_progress)}%, boss goal ${Math.round(g.boss_progress)}%. `;
}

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
      {spot.full != null && <p>More than <strong>{mp(spot.full)}</strong> Total MP adds no DPS: every cast is paid for, with the potion drunk as soon as its 12 s cooldown allows.{mine}</p>}
      {spot.amp != null && <p>More than <strong>{mp(spot.amp)}</strong> Total MP adds no DPS: every attack is cast with the pool at 35% (Element Amplification) or more.{mine}</p>}
      {spot.icy != null && <p>Staying at 75% MP or more for Icy Soul Rock takes <strong>{mp(spot.icy)}</strong> Total MP.</p>}
    </div>
  );
}

type Part = { boss: number; normal: number };
const partOf = (x: { boss_dps: number; normal_dps: number }): Part => ({ boss: x.boss_dps, normal: x.normal_dps });

export function Results({ result, busy, stale, totalMp = 0 }: { result: ComputeResult; busy: boolean; stale: boolean; totalMp?: number }) {
  // No companion chosen: the block can still carry a stun effect (e.g. Hero's Rush lengthening the boss phase); it is not a companion.
  const c = result.companion;
  const hasCompanion = !!c && c.choice !== "None";
  const split = hasCompanion && c!.own_dps !== undefined && c!.effects_dps !== undefined;       // own damage and buffs to you, reported separately
  // DPS display rule (owner, 2026-12-23): the DPS of the boss and of the normal monsters are shown SEPARATELY (one figure when only one of them counts); the dollar blend of the two is
  // never shown.  Every share below is a share of its own branch's DPS (companion included).
  const view = useMemo(() => dpsView(result), [result]);
  const total = (b: Branch) => branchTotal(result, b);
  const share = (part: Part, b: Branch) => ofBranch(part[b], total(b));
  const rows = useMemo(() => {
    const out = result.skills.map((s) => ({ key: s.key, name: s.name, unlocked: s.unlocked, dps: s.dps, part: partOf(s) }));
    return out.map((r) => ({ ...r, whole: rowShare(view, result, r.part) }));
  }, [result, view]);
  const companionRows = useMemo(() => {
    if (!c) return [];
    if (split) {
      return [
        { key: "damage", name: `Companion ${c.choice}: damage`, part: { boss: c.own_boss_dps!, normal: c.own_normal_dps! } },
        { key: "buffs", name: `Companion ${c.choice}: buffs to you`, part: { boss: c.effects_boss_dps!, normal: c.effects_normal_dps! } },
      ];
    }
    return [{ key: "companion", name: !hasCompanion ? "Stun effect" : `Companion: ${c.choice}`, part: partOf(c) }];
  }, [c, split, hasCompanion]);
  const bars = useMemo<Bar[]>(() => {
    const list: Bar[] = rows.filter((r) => r.unlocked && r.dps > 0).map((r) => ({ label: r.name, value: r.whole, share: r.whole }));
    for (const r of companionRows) {
      const whole = rowShare(view, result, r.part);
      if (c && c.dps > 0) list.push({ label: r.name, value: whole, share: whole, highlight: true });
    }
    return list.sort((a, b) => b.share - a.share);
  }, [rows, companionRows, view, result]);

  const sortedSkills = useMemo(() => [...rows].sort((a, b) => b.whole - a.whole), [rows]);
  const derivedRows = Object.entries(result.derived).filter(([k]) => !HIDDEN_DERIVED.has(k));
  const colHeads = view.shown.map((b) => ({ branch: b, text: shareHeader(view, b) }));
  const cells = (part: Part) => colHeads.map(({ branch }) => <td key={branch} className="num">{formatPercent(share(part, branch))}</td>);

  return (
    <section className={`results${busy || stale ? " busy" : ""}`} aria-busy={busy}>
      <span className="sr-only" aria-live="polite" role="status">
        DPS updated
      </span>
      <div className="total card">
        <div className="dps-figures">
          {view.shown.map((b, i) => (
            <div key={b} className="dps-figure" data-testid={`dps-${b}`}>
              <div className="label">
                {figureLabel(view, b)}
                {busy && i === 0 && <span className="updating"> Updating...</span>}
              </div>
              <div className="big">{formatNumber(total(b))}</div>
              <div className="sub">
                <span>Player {formatPercent(share({ boss: result.player_boss_dps, normal: result.player_normal_dps }, b), 0)}</span>
                {c && !split && c.dps > 0 && <span>{hasCompanion ? "Companion" : "Stun effect"} {formatPercent(share(partOf(c), b), 0)}</span>}
                {c && split && <span>Companion damage {formatPercent(share({ boss: c.own_boss_dps!, normal: c.own_normal_dps! }, b), 0)}</span>}
                {c && split && <span>Companion buffs to you {formatPercent(share({ boss: c.effects_boss_dps!, normal: c.effects_normal_dps! }, b), 0)}</span>}
              </div>
            </div>
          ))}
        </div>
        {(result.engine_on || view.kind === "blended") && (
          <div className="sub">
            {result.engine_on && (
              <span className="pill on" title="Buffs, stuns and KO phases are placed second by second over the fight">
                Detailed simulation
              </span>
            )}
            {view.kind === "blended" && (
              <span className="weights-note" title={WEIGHTED_NOTE}>
                {goalsNote(result.goals)}Percent gains elsewhere count the boss {formatPercent(view.weights.boss, 0)} and the normal monsters {formatPercent(view.weights.normal, 0)}
              </span>
            )}
          </div>
        )}
      </div>
      {!!result.notes?.length && (
        <div className="card result-notes" data-testid="result-notes">
          {result.notes.map((n) => <p key={n} className="note">{n}</p>)}
        </div>
      )}
      <MpSweetSpot spot={result.mp_sweet_spot ?? result.timeline?.mp_sweet_spot} totalMp={totalMp} />

      <div className="card">
        <h2>{view.kind === "blended" ? "Share of DPS by skill (boss and normal monsters, weighted by time)" : "Share of DPS by skill"}</h2>
        <BarChart bars={bars} title={view.kind === "blended" ? "Share of DPS by skill, boss and normal monsters weighted by time, highest first" : "Share of DPS by skill, highest first"} />
      </div>

      <div className="card">
        <h2>Breakdown</h2>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Skill breakdown table">
          <table>
            <thead>
              <tr>
                <th scope="col">Skill</th>
                {colHeads.map(({ branch, text }) => <th key={branch} scope="col" className="num">{text}</th>)}
              </tr>
            </thead>
            <tbody>
              {sortedSkills.map((s) => (
                <tr key={s.key} className={s.unlocked ? "" : "locked"}>
                  <th scope="row">
                    {s.name}
                    {!s.unlocked && <span className="tag">locked</span>}
                  </th>
                  {cells(s.part)}
                </tr>
              ))}
              {c && split && companionRows.map((r, i) => (
                <tr key={r.key} className="companion">
                  <th scope="row">
                    {i === 0 ? <>Companion damage: {c.choice} <span className="tag">Lv {c.level}</span></> : "Companion buffs to you"}
                  </th>
                  {cells(r.part)}
                </tr>
              ))}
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
                  {cells(partOf(c))}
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
