import { WorldPeachPanel } from "./WorldPeachPanel";
import { distanceDelay, travel } from "../lib/projectiles";
import { useState } from "react";
import { allies, cost, effectiveLevel, kits } from "../lib/mana";
import { canInterrupt, cooldown, simulate, summonSpeed } from "../lib/rotation";

type Inputs = Record<string, unknown>;
type Numbers = Record<number, number>;
type Props = {timeline?: import("../types").ComputeResult["timeline"]; classId: string; inputs: Inputs; duration: number; summonAt?: number};
const seconds = (ms: number) => Number((ms / 1000).toFixed(3));
const bound = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n));

function field(label: string, value: number, change: (n: number) => void, max = 10000000, min = 0, step = 1) {
  return <label>{label}<input type="number" value={value} min={min} max={max} step={step}
    onChange={e => change(bound(Number(e.target.value), min, max))} /></label>;
}

export function CastPlanner(props: Props) {
  const [open, setOpen] = useState(false);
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
        {t.peach.unresolved ? <p>Buff timing depends on a skill branch. No dispel assumed.</p>
          : t.peach.dispels.length ? <ul>{t.peach.dispels.map(([at, p]) =>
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
        {field("Distance (mm)", gap, setGap, 100000)}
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
      <div className="table-wrap"><table><thead><tr><th>Time (s)</th><th>Actor</th><th>Skill</th><th>Events (s)</th></tr></thead>
        <tbody>{rows.map(({id, at, events, actor}, i) => <tr key={i}><td>{seconds(at)}</td><td>{actor}</td>
          <th>{names.find(s => s.id === id)?.name ?? id}</th><td>{events.map(seconds).join(", ")}</td></tr>)}</tbody></table></div>
      {t.expected_rows.length > 0 && <p>Rows using estimated rates — {t.expected_rows.map(k => k.replaceAll("_", " ").toLowerCase()).join(", ")}.</p>}
    </details>}
    <details className="sec cast-plan" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>MP and cast timing{t && " · separate preview"}</summary>
    {open && <Schedule {...props} />}
  </details></>;
}

export function Schedule({ classId, inputs, duration, summonAt }: Props) {
  const [levels, setLevels] = useState<Numbers>({});
  const [selected, setSelected] = useState<Record<number, boolean>>({});
  const [order, setOrder] = useState<Numbers>({});
  const [overrides, setOverrides] = useState<Numbers>({});
  const [cooldowns, setCooldowns] = useState<Numbers>({});
  const [pool, setPool] = useState(1000);
  const [initial, setInitial] = useState(1000);
  const [restore, setRestore] = useState(0);
  const [interval, setInterval] = useState(1);
  const [ratio, setRatio] = useState(0);
  const [flat, setFlat] = useState(0);
  const [cdr, setCdr] = useState(0);
  const [speed, setSpeed] = useState<number>();
  const [length, setLength] = useState<number>();
  const [summonOverride, setSummon] = useState<number>();
  const summon = summonOverride ?? Math.max(6, summonAt ?? 6);
  const level = Number(inputs.level ?? 1);
  const horizon = length ?? (duration > 0 ? duration : Number(inputs.pvp_fight_length || 60));
  const end = Math.round(horizon * 1000);
  const haste = speed ?? bound(Number(inputs.attack_speed || 0), 0, 150);
  const kit = kits[classId] ?? [];
  const defaultBasic = kit.filter(s => s.basic && s.unlock <= level).at(-1);
  const rows = kit.map((s, index) => {
    const learned = effectiveLevel(s, levels, inputs);
    const base = cooldowns[s.id] ?? (s.id === 53020 && level >= 90 ? 24500 :
      [41030, 51030, 61030].includes(s.id) && level >= 21 ? 21000 : s.cd);
    const beforeModifiers = cost(s, learned);
    return { ...s, learned, beforeModifiers, base, cost: cost(s, learned, ratio, flat, overrides[s.id]),
      cd: cooldown(base, cdr, Number(inputs.skill_cooldown_decrease || 0)),
      active: s.unlock <= level && (selected[s.id] ?? (s.basic ? s === defaultBasic : !s.optional)),
      priority: order[s.id] ?? index + 1 };
  });
  const actions = rows.filter(r => r.active).sort((a, b) => a.priority - b.priority);
  // A manually enabled action with no known reuse timer is allowed once.
  const configured = actions.map(s => !s.basic && !s.cd ? {...s, cd: end} : s);
  const [cancelAt, setCancelAt] = useState(1);
  const [tryCancel, setTryCancel] = useState(false);
  const interrupt = rows.find(r => canInterrupt(r.id, true) && r.unlock <= level);
  const manual = tryCancel && interrupt ? {action: interrupt, at: Math.round(cancelAt * 1000)} : undefined;
  const rotation = configured.filter(r => r.id !== manual?.action.id);
  const demand = simulate(rotation, end, haste, undefined, 0, manual);
  const limited = simulate(rotation, end, haste, {capacity: pool, initial, restore, interval: Math.round(interval * 1000)}, 0, manual);
  const companion = String(inputs.companion_choice ?? "");
  const allyKit = (allies[companion] ?? []).filter(s => s.unlock <= Number(inputs.companion_level ?? 0));
  const allyEnd = Math.min(end, summon * 1000 + 30000 * (1 + Number(inputs.companion_summon_time_increase_pct || 0) / 100));
  const inherited = summonSpeed(haste, limited.casts, summon * 1000, Number(inputs.buff_duration_increase_pct || 0));
  const ally = simulate(allyKit.map(s => ({...s, cost: 0, group: s.id, basic: !s.cd})), allyEnd, inherited, undefined, summon * 1000 + 300);
  const name = (id: number) => [...kit, ...allyKit].find(s => s.id === id)?.name ?? id;
  const trace = [...limited.casts, ...ally.casts].sort((a,b) => a.start - b.start);
  return <>
    <p>Check MP demand for a proposed rotation. Lower priority numbers cast first. A basic fills gaps.
      Learned levels start at 1 and include your job and all-skill bonuses in the cost. Confirm the selected skills and variants.</p>
    <div className="cast-fields">
      {field("Fight (s)", horizon, setLength, 300, 1, .1)}
      {field("Base speed bonus (%)", haste, setSpeed, 150, 0, .1)}
      {field("Cooldown reduction (%)", cdr, setCdr, 99.9, 0, .1)}
      {field("Maximum MP", pool, setPool)}
      {field("Starting MP", initial, setInitial)}
      {field("MP restored per tick", restore, setRestore)}
      {field("Tick interval (s)", interval, setInterval, 300, .1, .1)}
      {field("Cost change (%)", ratio, setRatio, 500, -100, .1)}
      {field("Flat cost change", flat, setFlat, 10000, -10000)}
      {allyKit.length > 0 && field("Summon at (s)", summon, setSummon, 300, 6, .1)}
    </div>
    {interrupt && <details><summary>Manual interruption preview</summary>
      <label><input type="checkbox" checked={tryCancel} onChange={e => setTryCancel(e.target.checked)} /> Try {interrupt.name} once</label>
      {field("Manual activation (s)", cancelAt, setCancelAt, horizon, 0, .001)}
      <p>This replaces repeat casts of that skill in the preview. We assume the target is valid, keep spent MP and cooldowns,
        and drop animation events at or after interruption. Previously launched projectiles are separate.</p>
      {manual && !limited.manualUsed && <p>Manual cast unavailable. Check MP and the fight cutoff.</p>}
    </details>}
    <p aria-live="polite"><strong>{demand.spent.toLocaleString()} MP needed</strong> · {(demand.spent/horizon).toFixed(1)} MP/s · {limited.spent.toLocaleString()} MP spent.
      {limited.shortage ? <> First shortage at {seconds(limited.shortage.time)} s on {name(limited.shortage.id)} ({limited.shortage.missing} MP short).</> : " No shortage."}</p>
    <div className="table-wrap"><table aria-label="Player skill costs">
      <thead><tr>{["Skill", "Priority", "Learned", "MP/use", "CD (s)", "First event (s)", "Release (s)", "Casts funded / planned"].map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows.map(r => <tr key={r.id} className={r.active ? "" : "locked"}>
        <th><label><input type="checkbox" checked={r.active} disabled={level < r.unlock}
          onChange={e => {
            const next = {...selected, [r.id]: e.target.checked};
            if (e.target.checked) for (const other of rows) {
              if (other.id !== r.id && ((other.basic && r.basic) || other.group === r.group)) next[other.id] = false;
            }
            setSelected(next);
          }} /> {r.name}</label><small>#{r.id} · {r.basic ? "Basic" : "Active"} · Lv {r.unlock}</small></th>
        <td>{r.basic ? "Last" : field(r.name + " priority", r.priority, v => setOrder({...order, [r.id]: v}), 99, 1)}</td>
        <td>{r.fixed ? "Fixed" : field(r.name + " level", levels[r.levelId] ?? 1, v => setLevels({...levels, [r.levelId]: Math.trunc(v)}), 1000, 1)}</td>
        <td>{r.cost}</td><td>{seconds(r.cd)}</td>
        <td>{r.events.length ? seconds(r.events[0] / (1 + haste / 100)) : "—"}</td>
        <td>{seconds(r.duration / (1 + haste / 100))}</td>
        <td>{limited.casts.filter(c => c.id === r.id).length} / {demand.casts.filter(c => c.id === r.id).length}</td>
      </tr>)}</tbody>
    </table></div>
    <details><summary>Skill overrides</summary>
      <p>Adjust a cost before general MP modifiers or a cooldown before general reductions.
        A zero cooldown on a non-basic skill allows one use. Overrides stay fixed when learned levels change.</p>
      <button type="button" onClick={() => { setOverrides({}); setCooldowns({}); }}>Clear overrides</button>
      <div className="cast-fields">{actions.map(r => <div key={r.id}>
        {field(r.name + " MP", overrides[r.id] ?? r.beforeModifiers, v => setOverrides({...overrides, [r.id]: Math.trunc(v)}))}
        {!r.basic && field(r.name + " CD (s)", seconds(r.base), v => setCooldowns({...cooldowns, [r.id]: Math.round(v * 1000)}), 600, 0, .1)}
      </div>)}</div>
    </details>
    <details><summary>Cast timeline · {trace.length} activations</summary>
      <div className="table-wrap"><table><thead><tr>{["Start (s)", "Skill", "Actor", "Ready (s)", "Release (s)", "Events (s)", "MP left"].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{trace.map(c => <tr key={c.id + "-" + c.start}><td>{seconds(c.start)}</td><th>{name(c.id)}</th>
          <td>{Number.isFinite(c.remaining) ? "Player" : companion}</td>
          <td>{seconds(c.ready)}</td><td>{seconds(c.release)}{c.interrupted && " · interrupted"}</td><td>{c.events.map(seconds).join(", ") || "—"}</td>
          <td>{Number.isFinite(c.remaining) ? c.remaining : "Free"}</td></tr>)}</tbody>
      </table></div>
    </details>
    <p>Cooldown starts at activation. When MP runs short the planner tries the next affordable action.
      Starting MP is capped by maximum MP. The selected speed scales all player events and animations. Breakthrough starts with the optimizer’s estimated stun extension. Changing the plan does not recalculate that extension.
      {allyKit.length > 0 && <>Companion speed is estimated at +{Number(inherited.toFixed(2))}% at summon, including
        Nimble Feet if active in the MP-limited rotation. This assumes the bonus lasts for the summon with a 0.3 s startup. </>} Events can precede projectile hits.
      This estimate omits automatic potions, movement, conditional triggers and most mastery overrides.
      It leaves DPS and equipment rankings unchanged. Planner settings reset when closed.</p>
  </>;
}
