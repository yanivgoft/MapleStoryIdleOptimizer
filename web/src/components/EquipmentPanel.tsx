import { EquipmentImport } from "./EquipmentImport";
import { useMemo } from "react";
import "./sensitivity.css";
import "./cubes.css";
import { api } from "../api";
import { NONE_STAT, type CubesMeta } from "../lib/cubes";
import { ATTACK_STAT, blankEquip, equipPayload, equipVerdict, pctLabel, sideHasContent, type EquipResult, type EquipSide, type EquipSideResult, type EquipState } from "../lib/equipment";
import { formatNumber } from "../lib/format";
import { WEIGHTED_NOTE, longTermNote, skillLevelNote } from "../lib/dpsView";
import type { RequestStatus } from "../lib/liveRequest";
import { useLive } from "../lib/useLive";
import { usePooledStats } from "../lib/useSensitivity";
import type { SensProgress as Progress } from "../lib/sensitivity";
import { SensProgress } from "./SensProgress";
import { NumInput } from "./NumInput";
import { StatSelect } from "./CubesPanel";
import { AboutTab, NOT_AVAILABLE_TEXT, Unavailable } from "./TabNotes";

export const EQUIP_UNSUPPORTED_TEXT = NOT_AVAILABLE_TEXT;

/** Unsigned percentage text; a tiny value reads "<0.01%" (never exponent notation). */
const pct = (v: number) => pctLabel(Math.abs(v));

function SideEditor({ replacement = false, title, side, meta, onChange }: { replacement?: boolean; title: string; side: EquipSide; meta: CubesMeta; onChange: (s: EquipSide) => void }) {
  const stats = meta.equipment.stats;
  const fields = (title: string, side: EquipSide, onChange: (s: EquipSide) => void) => (
    <>
      <div className="equip-line">
        <span className="label-fixed">{ATTACK_STAT}</span>
        <NumInput value={side.attack} label={`${title} attack`} onChange={(v) => onChange({ ...side, attack: v })} />
      </div>
      {side.lines.map((l, i) => (
        <div key={i} className="equip-line">
          <StatSelect value={l.stat} label={`${title} line ${i + 1} stat`} primary={stats} onChange={(stat) => onChange({ ...side, lines: side.lines.map((x, j) => (j === i ? { stat, value: stat === NONE_STAT ? null : x.value } : x)) })} />
          <NumInput value={l.value} label={`${title} line ${i + 1} value`} disabled={l.stat === NONE_STAT} onChange={(v) => onChange({ ...side, lines: side.lines.map((x, j) => (j === i ? { ...x, value: v } : x)) })} />
        </div>
      ))}
    </>
  );
  return (
    <div className="card" aria-label={title}>
      <h2>{title}</h2>
      <EquipmentImport replacement={replacement} title={title} stats={stats} side={side} onChange={onChange}
        editor={(draft, edit) => fields("Review " + title, draft, edit)} />
      {fields(title, side, onChange)}
    </div>
  );
}

function SideResult({ title, r, total }: { title: string; r: EquipSideResult; total: number }) {
  return (
    <div className="card" aria-label={`${title} result`}>
      <h2>{title}</h2>
      <div className="equip-total" title={WEIGHTED_NOTE}>
        {r.pct >= 0.01 ? "+" : r.pct <= -0.01 ? "-" : ""}{pct(r.pct)} DPS
      </div>
      <table className="sens-table" aria-label={`${title} lines`}>
        <thead>
          <tr>
            <th scope="col">Line</th>
            <th scope="col" className="num">Value</th>
            <th scope="col" className="num" title={WEIGHTED_NOTE}>% DPS (time-weighted)</th>
          </tr>
        </thead>
        <tbody>
          {r.rows
            .filter((x) => x.stat !== NONE_STAT)
            .map((x, i) => (
              <tr key={i} className={x.first ? undefined : "dim"}>
                <td>
                  {x.stat}
                  {!x.first && <span className="sub">same stat</span>}
                </td>
                <td className="num">{formatNumber(x.value)}</td>
                <td className="num">{total > 0 ? `${x.gain >= 0 ? "+" : "-"}${pct((x.gain / total) * 100)}` : "–"}</td>
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
}

/** Presentational part (render tests): editors + result of the compare. */
export function EquipmentView(p: {
  meta: CubesMeta | null;
  metaStatus: RequestStatus;
  state: EquipState;
  onState: (s: EquipState) => void;
  result: EquipResult | null;
  status: RequestStatus;
  stale?: boolean;
  pending?: boolean;
  /** the character's stat values are being calculated first (the prices of the lines come from them): the same progress bar as the Stat values page instead of a plain spinner */
  prepare?: Progress | null;
  onRetry?: () => void;
  /** opens the Help tab ("See Help" next to the not-available line) */
  onOpenHelp?: () => void;
}) {
  const { meta, result, status } = p;
  if (status.unsupported || p.metaStatus.unsupported) {
    return <Unavailable onOpenHelp={p.onOpenHelp} text={EQUIP_UNSUPPORTED_TEXT} />;
  }
  const err = status.error ? status : p.metaStatus.error ? p.metaStatus : null;
  return (
    <div className="equipment-tab">
      <section className="card" aria-label="Equipment compare">
        <h2>Equipment compare</h2>
      </section>
      {err && (
        <div className="banner error" role="alert">
          {err.error}
          {err.fieldErrors.length > 0 && (
            <ul>
              {err.fieldErrors.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          )}
          {p.onRetry && (
            <p>
              <button type="button" onClick={p.onRetry}>
                Try again
              </button>
            </p>
          )}
        </div>
      )}
      {!meta && !err && (
        <p className="empty" role="status">
          <span className="spinner" aria-hidden="true" /> Loading the equipment tables...
        </p>
      )}
      {meta && (
        <>
          <div className="equip-grid">
            <SideEditor title="Current equip" side={p.state.current} meta={meta} onChange={(s) => p.onState({ ...p.state, current: s })} />
            <SideEditor replacement title="New equip" side={p.state.new} meta={meta} onChange={(s) => p.onState({ ...p.state, new: s })} />
          </div>
          <div className={p.stale || p.pending ? "sens-stale" : undefined} aria-busy={status.loading}>
            {p.prepare && <SensProgress progress={p.prepare} what="stat values of your character" />}
            {!p.prepare && (status.loading || p.pending) && (
              <div className="sens-loading" role="status">
                <span className="spinner" aria-hidden="true" /> Comparing...
              </div>
            )}
            {result ? (
              <section aria-label="Comparison result">
                <div className="card" role="status">
                  <h2>New vs current</h2>
                  <div className="equip-total" data-better={result.better} title={WEIGHTED_NOTE}>
                    {result.better === "equal" ? "No difference" : `${Math.abs(result.delta_pct) >= 0.01 ? (result.delta_pct > 0 ? "+" : "-") : ""}${pct(result.delta_pct)} DPS`}
                  </div>
                  <div className="note">
                    {equipVerdict(result)}
                  </div>
                  {!sideHasContent(p.state.current) && !sideHasContent(p.state.new) && <p className="note">Both equips are empty - fill in some lines.</p>}
                  {longTermNote(result.weights_used) && (
                    <p className="note" data-testid="long-term-weights">
                      {longTermNote(result.weights_used)}
                    </p>
                  )}
                  {skillLevelNote(result.skill_level_pricing) && (
                    <p className="note" data-testid="skill-level-pricing">
                      {skillLevelNote(result.skill_level_pricing)}
                    </p>
                  )}
                </div>
                <div className="equip-grid">
                  <SideResult title="Current equip" r={result.current} total={result.baseline_total} />
                  <SideResult title="New equip" r={result.new} total={result.baseline_total} />
                </div>
              </section>
            ) : (
              !err && <p className="empty">{status.loading || p.pending ? "Comparing..." : "Waiting for the first comparison..."}</p>
            )}
          </div>
        </>
      )}
      <AboutTab>
        <ul>
          <li>
            Each equip is a fixed Attack line plus up to 5 lines (pick the stat, type the value). Your calculator stats already contain the equip you wear, so it is taken out and each item is put in on your
            whole character (caps, Ring of Cycles, Book of Ancient, whole casts and the like count). The result is the difference in % DPS, time-weighted: {WEIGHTED_NOTE}
          </li>
          <li>The number next to a line is what that line alone adds to its item (what you would lose without it). A same-stat line shows &quot;same stat&quot; in the result because it is merged into the first line of that stat. The result updates as you type and is saved with the profile.</li>
        </ul>
      </AboutTab>
    </div>
  );
}

interface Props {
  classId: string | null;
  inputs: Record<string, unknown> | null;
  supported?: boolean;
  active: boolean;
  meta: CubesMeta | null;
  metaStatus: RequestStatus;
  state: EquipState | undefined;
  onState: (s: EquipState) => void;
  /** opens the Help tab ("See Help" next to the not-available line) */
  onOpenHelp?: () => void;
}

/** The "Equipment compare" tab: live (debounced) because the call is cheap once the character's stat prices are cached on the server. */
export function EquipmentPanel({ classId, inputs, supported, active, meta, metaStatus, state, onState, onOpenHelp }: Props) {
  const eq = state ?? blankEquip();
  const on = active && supported !== false && !!meta;
  // the character's stat rows first (one stream, the same progress as the Stat values page; the server's shared pool makes them once for every tab): the compare then answers at once
  const stats = usePooledStats({ classId, inputs, active: on });
  const key = useMemo(() => (inputs && classId ? JSON.stringify({ inputs, body: equipPayload(eq) }) : ""), [inputs, classId, eq]);
  const live = useLive<EquipResult>({
    key: on && stats.ready ? key : "",
    group: classId ?? "",
    active: on,
    what: "equipment compare",
    fetcher: (k, signal) => {
      const { inputs: inp, body } = JSON.parse(k);
      return api.equipmentCompare(classId!, inp, body, signal);
    },
  });
  if (supported === false) return <EquipmentView meta={null} metaStatus={{ ...metaStatus, unsupported: true }} state={eq} onState={onState} result={null} status={live.status} onOpenHelp={onOpenHelp} />;
  return <EquipmentView meta={meta} metaStatus={metaStatus} state={eq} onState={onState} result={live.result} status={live.status} stale={live.stale || (on && !stats.ready && !!live.result)} pending={live.pending} prepare={stats.loading ? stats.progress : null} onRetry={live.retry} onOpenHelp={onOpenHelp} />;
}
