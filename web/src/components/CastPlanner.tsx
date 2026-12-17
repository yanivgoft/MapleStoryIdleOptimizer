import { WorldPeachPanel } from "./WorldPeachPanel";
import { distanceDelay, travel } from "../lib/projectiles";
import { useState } from "react";
import { allies, kits } from "../lib/skillNames";

type Inputs = Record<string, unknown>;
type Props = {timeline?: import("../types").ComputeResult["timeline"]; classId: string; inputs: Inputs; duration: number; summonAt?: number};
const seconds = (ms: number) => Number((ms / 1000).toFixed(3));
const bound = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n));

/** A number input that keeps what the user types (no clamping per keystroke): the value is clamped where it is USED and the box is tidied on blur. */
function Field({label, value, onCommit, max = 10000000, min = 0, step = 1}:
  {label: string; value: number; onCommit: (n: number) => void; max?: number; min?: number; step?: number}) {
  const [draft, setDraft] = useState(String(value));
  const apply = (text: string) => { const n = text.trim() === "" || Number.isNaN(Number(text)) ? min : bound(Number(text), min, max); onCommit(n); return n; };
  return <label>{label}<input type="number" value={draft} min={min} max={max} step={step}
    onChange={e => { setDraft(e.target.value); apply(e.target.value); }}
    onBlur={e => setDraft(String(apply(e.target.value)))} /></label>;
}

/** The server's scored rotation (``timeline`` of the compute result): activation times, impacts, stuns, MP potions, Peach / Lava / artifact timings. */
export function CastPlanner(props: Props) {
  const [gap, setGap] = useState(1000);
  const t = props.timeline;
  const names = [...(kits[props.classId] ?? []), ...(allies[String(props.inputs.companion_choice)] ?? [])];
  const rows = t ? [
    ...t.player_events.map(([id, at, events]) => ({id, at, events, actor: "Player"})),
    ...(t.ally_impacts ?? []).map(([id, at]) => ({id, at, events: [at], actor: "Companion"})),
  ].sort((a, b) => a.at - b.at) : [];
  return <>
    {t && <details className="sec cast-plan">
      <summary>Scored rotation · {seconds(t.end_ms)} s · {t.mp_spent} MP</summary>
      <p>{String(props.inputs.timeline_mode)}. Player times show activation and events. Companion times show the first event.
        {t.snapshot_speed != null && <> Estimated speed at summon +{Number(t.snapshot_speed.toFixed(2))}%.</>}
        {t.boss_ms > 0 && <> Boss appears at {seconds(t.boss_ms)} s.</>}
        {t.down_windows.map(([start, end]) => <span key={start}> Knockdown {start}–{end} s.</span>)}</p>
      {!!t.placement?.length && <details open>
        <summary>Held casts · {t.placement.length}</summary>
        <p>Each cast below waits past the earliest moment the rotation could use it, because its hits are worth more later (a stun or knockdown window, the boss on the field, a buff or stack that is up by then).
          The model keeps a wait only when Total DPS rises.</p>
        <ul>{t.placement.map(p => <li key={p.skill + "-" + p.cast}>{p.note}</li>)}</ul>
      </details>}
      {t.horn_window && <p>Horn Flute · player bonus from {seconds(t.horn_window[0])} to {seconds(t.horn_window[1])} s.
        {props.inputs.content_type === "Chapter Boss" && " The bonus doubles after 0.1 s."}</p>}
      {t.watch_stacks && <details>
        <summary>Shiny Watch · up to {t.watch_stacks.length} stacks during this summon</summary>
        <p>Companion hits use the active stack count. Untimed effects use the average.</p>
        <ul>{t.watch_stacks.map(([at, n]) => <li key={at}>{seconds(at)} s · {n} {n === 1 ? "stack" : "stacks"}</li>)}</ul>
      </details>}
      {t.lava && <details>
        <summary>Flaming Lava · boss conditions</summary>
        <p>Final Damage increases independently for a non-shield buff (+{t.lava.buff}%), a debuff (+{t.lava.debuff}%)
          and a shield (+{t.lava.shield}%). Debuff uptime uses modeled sources and can miss other effects.</p>
        {t.lava.world && <p>Removing Defence Up leaves Attack Up active, so the buff bonus continues until the cast expires.</p>}
        {t.lava.shield_kind && <p>{t.lava.shield_kind === "removable"
          ? "Peach can remove this shield before the triggering hit."
          : "This shield activates Flaming Lava even though Peach cannot remove it."}{" "}
          {t.lava.shield_ms ? `Assumed shield lifetime before any dispel · ${seconds(t.lava.shield_ms)} s.`
            : "Shield bonus excluded. Enter the measured boss shield lifetime in Combat timeline to include it."}</p>}
      </details>}
      {t.peach && <details>
        <summary>Peach · {t.peach.attempts} boss attacks · {seconds(t.peach.extra_ms)} s expected extra Weakness</summary>
        <p>Each Weakness adds {t.peach.amount}% for 5 s. The regular roll is 20% per eligible attack.
          The extra effect requires a buffed target and resets each wave.</p>
        {!!t.peach.targets?.length && <p>One removal per wave · {t.peach.targets.map(s =>
          s.replaceAll("_", " ").replace(/([a-z])([A-Z])/g, "$1 $2")).join(" or ")}.
          The score assumes a retry for a defensive buff when available on the first qualifying attack.</p>}
        {t.peach.dispels.length ? <ul>{t.peach.dispels.map(([at, p]) =>
            <li key={at}>{seconds(at)}–{seconds(Math.min(t.end_ms, at + 5000))} s · {(100 * p).toFixed(1)}% estimated chance of this window</li>)}</ul>
          : <p>No qualifying buff window reached.</p>}
        {t.peach.world && <WorldPeachPanel world={t.peach.world} saved={t.peach.defense_saved_ms ?? 0} />}
      </details>}
      {Object.entries(t.expected_procs ?? {}).map(([key, count]) => <p key={key}>
        {key === "IGNITE" ? "Expected wall ticks" : key === "ELEMENTAL_DRAIN" ? "Expected poison stack ticks"
          : key === "CREEPING_TOXIN" ? "Expected toxin activations" : "Expected passive hits"} · {key.replaceAll("_", " ").toLowerCase()} · {t.proc_target === "breakthrough"
          ? `${count.normal.toFixed(2)} before boss, ${count.boss.toFixed(2)} on boss`
          : (t.proc_target === "normal" ? count.normal : count.boss).toFixed(2)}
      </p>)}
      {t.periodic_hits && <details>
        <summary>Persistent damage timing</summary>
        <p>Assumes targets stay within range. The Mist Eruption schedule shows timed explosions.
          Extra explosions from normal monster deaths are estimated separately.</p>
        {Object.entries(t.periodic_hits).filter(([, hits]) => hits.length).map(([key, hits]) =>
          <details key={key}>
            <summary>{key.replaceAll("_", " ").toLowerCase()} · {hits.length} events
              {t.boss_ms > 0 && ` · ${hits.filter(at => at >= t.boss_ms).length} on boss`}</summary>
            <p>{hits.map(at => seconds(at) + " s").join(" · ")}</p>
          </details>)}
      </details>}
      {!!t.delayed_hits?.length && <details><summary>Delayed damage events</summary>
      {t.delayed_hits.map(([key, launch, hit], i) => <p key={key + launch + "-" + i}>
        {key === "FLAME_HAZE_BURST" ? "Flame Haze burst" : key.replaceAll("_", " ").toLowerCase()} · launched at {seconds(launch)} s · fires at {seconds(hit)} s
      </p>)}</details>}
      {rows.some(r => travel(r.id, gap) || distanceDelay(r.id, gap) !== undefined) && <details>
        <summary>Projectile travel and distance delays</summary>
        <p>For moving projectiles, enter distance along the path. For distance delays, use the gap
          to the target ignoring the Z axis. Delays shown are added to the affected hits only.
          Hit area, turns, retargeting and pulse timing can change contact. This distance does not change DPS.</p>
        <Field label="Distance (mm)" value={gap} onCommit={setGap} max={100000} />
        <ul>{[...new Set(rows.map(r => r.id))].map(id => {
          const path = travel(id, gap);
          const delay = distanceDelay(id, gap);
          if (delay !== undefined) return <li key={id}>{names.find(s => s.id === id)?.name ?? id} · +{delay} ms distance delay</li>;
          return path && <li key={id}>{names.find(s => s.id === id)?.name ?? id} · {path.speed} mm/s ·
            {path.elapsed === null ? " expires before arrival" : ` ${seconds(path.elapsed)} s travel`}
            {path.pulse > 0 && ` · checks every ${seconds(path.pulse)} s`}</li>;
        })}</ul>
      </details>}
      {t.icy_stacks && <details>
        <summary>Icy Soul Rock · critical damage bonuses</summary>
        <p>With an MP limit, Estimated average follows current MP. Each bonus lasts 0.3 s and refreshes
          every 0.2 s at 50% or 75% MP. The stone also restores 1% of maximum MP every 2 s.
          Enter other MP recovery separately. Choose a fixed MP band to override these bonuses.</p>
        <ul>{t.icy_stacks.map(([at, stacks]) => <li key={at}>{seconds(at)} s · {stacks} active {stacks === 1 ? "bonus" : "bonuses"}</li>)}</ul>
      </details>}
      {t.potions.length > 0 && <p>MP potions · {t.potions.map(([at, amount]) => `${seconds(at)} s (+${amount})`).join(", ")}</p>}
      {t.stun_events.length > 0 && <>
        <h4>Boss stun attempts</h4>
        <ul>{t.stun_events.map(([actor, time, length, chance], i) =>
          <li key={i}>{actor} at {seconds(time)} s · {seconds(length)} s after resistance
            {chance < 1 && <> · {Number((chance * 100).toFixed(1))}% chance</>}</li>)}</ul>
      </>}
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Scored rotation table"><table><thead><tr><th>Time (s)</th><th>Actor</th><th>Skill</th><th>Events (s)</th></tr></thead>
        <tbody>{rows.map(({id, at, events, actor}, i) => <tr key={i}><td>{seconds(at)}</td><td>{actor}</td>
          <th>{names.find(s => s.id === id)?.name ?? id}</th><td>{events.map(seconds).join(", ")}</td></tr>)}</tbody></table></div>
      {t.expected_rows.length > 0 && <p>Rows using estimated rates — {t.expected_rows.map(k => k.replaceAll("_", " ").toLowerCase()).join(", ")}.</p>}
    </details>}
  </>;
}
