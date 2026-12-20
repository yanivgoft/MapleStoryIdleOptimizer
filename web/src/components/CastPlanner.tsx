import { WorldPeachPanel } from "./WorldPeachPanel";
import { allies, kits } from "../lib/skillNames";

type Inputs = Record<string, unknown>;
type Props = {timeline?: import("../types").ComputeResult["timeline"]; classId: string; inputs: Inputs; duration: number; summonAt?: number};
const seconds = (ms: number) => Number((ms / 1000).toFixed(3));

/** The server's scored rotation (``timeline`` of the compute result): activation times, impacts, stuns, MP potions, Peach / Lava / artifact timings. */
export function CastPlanner(props: Props) {
  const t = props.timeline;
  // The game shows a COUNTDOWN: every point in time below is the time left on it (the fight length minus the time since the start); lengths of stuns / windows stay as they are.
  const end = t?.end_ms ?? 0;
  const left = (ms: number) => seconds(Math.max(0, end - ms));
  const names = [...(kits[props.classId] ?? []), ...(allies[String(props.inputs.companion_choice)] ?? [])];
  const rows = t ? [
    ...t.player_events.map(([id, at, events]) => ({id, at, events, actor: "Player"})),
    ...(t.ally_impacts ?? []).map(([id, at]) => ({id, at, events: [at], actor: "Companion"})),
  ].sort((a, b) => a.at - b.at) : [];
  // Which skills the plan lets you leave on auto and which need the manual setting: a skill whose cast is held (or put in a set order) is manual, the rest fire as soon as they are ready.
  const manualBy = new Map<number, {name: string; how: string[]}>();
  const addManual = (id: number, name: string, how: string) => manualBy.set(id, {name, how: [...(manualBy.get(id)?.how ?? []), how]});
  (t?.placement ?? []).forEach(p => addManual(p.skill, p.name, `cast ${p.cast} at ${left(p.start_ms)} s left`));
  (t?.cast_order ?? []).forEach((c, i) => addManual(c.skill, c.name, `number ${i + 1} in the order above`));
  const manual = [...manualBy.values()];
  const used = new Set((t?.player_events ?? []).map(e => e[0]));
  const auto = (kits[props.classId] ?? []).filter(k => !k.basic && used.has(k.id) && !manualBy.has(k.id)).map(k => k.name);
  return <>
    {t && <details className="sec cast-plan">
      <summary>Scored rotation · counts down from {seconds(t.end_ms)} s · {t.mp_spent} MP</summary>
      <p>Times are the time left on the countdown, like the timer in the game (it starts at {seconds(t.end_ms)} s). Player times show activation and events. Companion times show the first event.
        {props.inputs.content_type === "EXP Dungeon" && " The countdown includes the 20 seconds gained from killing the 5 monsters that give extra time (4 s each)."}
        {t.snapshot_speed != null && <> Estimated speed at summon +{Number(t.snapshot_speed.toFixed(2))}%.</>}
        {t.boss_ms > 0 && <> Boss appears with {left(t.boss_ms)} s left.</>}
        {t.down_windows.map(([from, to]) => <span key={from}> Knockdown {left(1000 * from)}–{left(1000 * to)} s left.</span>)}</p>
      {!!t.placement?.length && <details open>
        <summary>Held casts · {t.placement.length}</summary>
        <p>Each cast below waits past the earliest moment the rotation could use it, because its hits are worth more later (a stun or knockdown window, the boss on the field, a buff or stack that is up by then),
          or, for a buff, so that it is still up during such a window. The model keeps a wait only when it raises the score: the boss and normal-monster parts weighted by the time you spend on each
          (Boss / Normal emphasis), so a cast on the boss and the same cast among normal monsters count alike. Total DPS is the dollar blend of the two and can move the other way.</p>
        <ul>{t.placement.map(p => <li key={p.skill + "-" + p.cast}>{p.name} (cast {p.cast}) at {left(p.start_ms)} s left{p.natural_ms != null && <> instead of {left(p.natural_ms)} s left</>}{p.reason ? `: ${p.reason}` : ""}</li>)}</ul>
      </details>}
      {!!t.cast_order?.length && <details open>
        <summary>Cast order · {t.cast_order.length} skills</summary>
        <p>In a duel nothing waits, but the order you press the skills in decides which of them is cast first (buffs always come first, the basic attack fills the gaps). This order scores best:</p>
        <ol>{t.cast_order.map(c => <li key={c.skill}>{c.name}{c.first_ms != null && ` · first cast at ${left(c.first_ms)} s left`}</li>)}</ol>
      </details>}
      {(auto.length > 0 || manual.length > 0) && <details open>
        <summary>Auto or manual · {manual.length} to cast by hand</summary>
        {manual.length > 0 ? <>
          <p>Cast by hand (set to manual), because the plan casts them later than they would fire on their own, or in a set order:</p>
          <ul>{manual.map(m => <li key={m.name}>{m.name} · {m.how.join("; ")}</li>)}</ul>
        </> : <p>Nothing has to be cast by hand: the plan casts every skill the moment it is ready.</p>}
        {auto.length > 0 && <p>Can stay on full auto: {auto.join(", ")}. The plan casts each of them as soon as it is ready; if two are ready together the game picks the order (not modelled). The companion always casts by itself and the basic attack fills the gaps.</p>}
      </details>}
      {t.horn_window && <p>Horn Flute · player bonus from {left(t.horn_window[0])} to {left(t.horn_window[1])} s left.
        {props.inputs.content_type === "Chapter Boss" && " The bonus doubles after 0.1 s."}</p>}
      {t.watch_stacks && <details>
        <summary>Shiny Watch · up to {t.watch_stacks.length} stacks during this summon</summary>
        <p>Companion hits use the active stack count. Untimed effects use the average.</p>
        <ul>{t.watch_stacks.map(([at, n]) => <li key={at}>{left(at)} s left · {n} {n === 1 ? "stack" : "stacks"}</li>)}</ul>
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
            : "Shield bonus excluded: the boss shield lifetime is not known yet."}</p>}
      </details>}
      {t.peach && <details>
        <summary>Peach · {t.peach.attempts} boss attacks · {seconds(t.peach.extra_ms)} s expected extra Weakness</summary>
        <p>Each Weakness adds {t.peach.amount}% for 5 s. The regular roll is 20% per eligible attack.
          The extra effect requires a buffed target and resets each wave.</p>
        {!!t.peach.targets?.length && <p>One removal per wave · {t.peach.targets.map(s =>
          s.replaceAll("_", " ").replace(/([a-z])([A-Z])/g, "$1 $2")).join(" or ")}.
          The score assumes a retry for a defensive buff when available on the first qualifying attack.</p>}
        {t.peach.dispels.length ? <ul>{t.peach.dispels.map(([at, p]) =>
            <li key={at}>{left(at)}–{left(Math.min(t.end_ms, at + 5000))} s left · {(100 * p).toFixed(1)}% estimated chance of this window</li>)}</ul>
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
            <p>{hits.map(at => left(at) + " s left").join(" · ")}</p>
          </details>)}
      </details>}
      {!!t.delayed_hits?.length && <details><summary>Delayed damage events</summary>
      {t.delayed_hits.map(([key, launch, hit], i) => <p key={key + launch + "-" + i}>
        {key === "FLAME_HAZE_BURST" ? "Flame Haze burst" : key.replaceAll("_", " ").toLowerCase()} · launched at {left(launch)} s left · fires at {left(hit)} s left
      </p>)}</details>}
      {t.icy_stacks && <details>
        <summary>Icy Soul Rock · critical damage bonuses</summary>
        <p>The bonuses follow the simulated MP. Each bonus lasts 0.3 s and refreshes
          every 0.2 s at 50% or 75% MP. The stone also restores 1% of maximum MP every 2 s.
          Enter other MP recovery separately.</p>
        <ul>{t.icy_stacks.map(([at, stacks]) => <li key={at}>{left(at)} s left · {stacks} active {stacks === 1 ? "bonus" : "bonuses"}</li>)}</ul>
      </details>}
      {t.potions.length > 0 && <p>MP potions · {t.potions.map(([at, amount]) => `${left(at)} s left (+${amount})`).join(", ")}</p>}
      {t.stun_events.length > 0 && <>
        <h4>Boss stun attempts</h4>
        <ul>{t.stun_events.map(([actor, time, length, chance], i) =>
          <li key={i}>{actor} at {left(time)} s left · {seconds(length)} s after resistance
            {chance < 1 && <> · {Number((chance * 100).toFixed(1))}% chance</>}</li>)}</ul>
      </>}
      {!!t.pack_stun_events?.length && <>
        <h4>{t.boss_ms > 0 ? "Stun windows on the normal monsters" : "Stun windows on the opponent"}</h4>
        <ul>{t.pack_stun_events.map(([actor, time, length, chance], i) =>
          <li key={i}>{actor} at {left(time)} s left · {seconds(length)} s{chance < 1 && <> · {Number((chance * 100).toFixed(1))}% chance</>}</li>)}</ul>
      </>}
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Scored rotation table"><table><thead><tr><th>Time left (s)</th><th>Actor</th><th>Skill</th><th>Events (s left)</th></tr></thead>
        <tbody>{rows.map(({id, at, events, actor}, i) => <tr key={i}><td>{left(at)}</td><td>{actor}</td>
          <th>{names.find(s => s.id === id)?.name ?? id}</th><td>{events.map(left).join(", ")}</td></tr>)}</tbody></table></div>
      {t.expected_rows.length > 0 && <p>Rows using estimated rates — {t.expected_rows.map(k => k.replaceAll("_", " ").toLowerCase()).join(", ")}.</p>}
    </details>}
  </>;
}
