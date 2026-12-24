import { RushReplay } from "./RushReplay";
import { WorldPeachPanel } from "./WorldPeachPanel";
import { allies, kits } from "../lib/skillNames";
import { type DpsView } from "../lib/dpsView";
import { signedPct } from "../lib/sensitivity";

type Inputs = Record<string, unknown>;
type Props = {timeline?: import("../types").ComputeResult["timeline"]; classId: string; inputs: Inputs; duration: number; summonAt?: number;
  /** which DPS figures count in this fight (lib/dpsView.ts): decides which of the plan's gains are told; both when absent */
  view?: DpsView};
const seconds = (ms: number) => Number((ms / 1000).toFixed(3));

/** What following the plan buys over casting everything on cooldown: the boss and the normal-monster DPS each change on their own (a plan can trade one for the other), one number when a single branch counts. */
export function planGainText(plan: NonNullable<NonNullable<Props["timeline"]>["plan_vs_plain"]>, view?: DpsView): string | null {
  const parts: string[] = [];
  const kind = view?.kind;
  if (kind !== "pack" && plan.boss_pct != null) parts.push(`${kind === "duel" ? "PvP" : "Boss"} ${signedPct(plan.boss_pct)}`);
  if ((kind === undefined || kind === "blended" || kind === "pack") && plan.normal_pct != null) parts.push(`Normal monsters ${signedPct(plan.normal_pct)}`);
  return parts.length ? `Compared with casting everything on cooldown: ${parts.join(", ")}.` : null;
}

/** The server's scored rotation (``timeline`` of the compute result): activation times, impacts, stuns, MP potions, Peach / Lava / artifact timings. */
export function CastPlanner(props: Props) {
  const t = props.timeline;
  // The game shows a COUNTDOWN: every point in time below is the time left on it (the fight length minus the time since the start); lengths of stuns / windows stay as they are.
  const end = t?.end_ms ?? 0;
  const left = (ms: number) => seconds(Math.max(0, end - ms));
  const kit = kits[props.classId] ?? [];
  const names = new Map([...kit, ...(allies[String(props.inputs.companion_choice)] ?? [])].map(s => [s.id, s.name]));
  const label = (id: number, fallback: string) => names.get(id) ?? fallback;
  const rows = t ? [
    ...t.player_events.map(([id, at, events]) => ({id, at, events, actor: "Player"})),
    ...(t.ally_impacts ?? []).map(([id, at]) => ({id, at, events: [at], actor: "Companion"})),
  ].sort((a, b) => a.at - b.at) : [];
  // Which skills the plan lets you leave on auto and which need the manual setting: a skill whose cast is held (or put in a set order) is manual, the rest fire as soon as they are ready.
  // Different cast IDs can use the same skill button (e.g. Snipe).
  const manualBy = new Map<string, string[]>();
  const addManual = (name: string, how: string) => manualBy.set(name, [...(manualBy.get(name) ?? []), how]);
  const held = [...(t?.placement ?? [])].sort((a, b) => a.start_ms - b.start_ms);
  held.forEach(p => addManual(label(p.skill, p.name), `cast ${p.cast} at ${left(p.start_ms)} s left`));
  (t?.cast_order ?? []).forEach((c, i) => addManual(label(c.skill, c.name), `number ${i + 1} in the order above`));
  const manual = Array.from(manualBy, ([name, how]) => ({name, how}));
  const planGain = t?.plan_vs_plain ? planGainText(t.plan_vs_plain, props.view) : null;
  const used = new Set((t?.player_events ?? []).map(e => e[0]));
  const auto = [...new Set(kit.filter(k => !k.basic && used.has(k.id) && !manualBy.has(k.name)).map(k => k.name))];
  return <>
    {planGain && <p className="note plan-vs-plain" data-testid="plan-vs-plain" title="The relative change of the DPS of each part of the fight when you follow the scored rotation below instead of casting every skill the moment it is ready.">
      <strong>{planGain}</strong> Follow the scored rotation below to get it.</p>}
    {t && <details className="sec cast-plan">
      <summary>Scored rotation · counts down from {seconds(t.end_ms)} s · {t.mp_spent} MP</summary>
      <p>Times are the time left on the countdown, like the timer in the game (it starts at {seconds(t.end_ms)} s). The two tables also show the time past since the start of the fight, so read whichever is easier. Player times show activation and events. Companion times show the first event.
        {props.inputs.content_type === "EXP Dungeon" && " The countdown includes the 20 seconds gained from killing the 5 monsters that give extra time (4 s each)."}
        {t.snapshot_speed != null && <> Estimated speed at summon +{Number(t.snapshot_speed.toFixed(2))}%.</>}
        {t.rush_replay ? <> Boss spawns with {left(t.rush_replay.spawn_ms)} s left.
          {t.boss_ms !== t.rush_replay.spawn_ms && <> Boss in range with {left(t.boss_ms)} s left.</>}
          {t.rush_replay.outcome.boss_first_ms != null && <> First hit on the boss with {left(t.rush_replay.outcome.boss_first_ms)} s left: the survivors are hit first, he is reached when no normal stands ahead of him or an attack covers him.</>}</>
          : t.boss_ms > 0 && <> Boss appears with {left(t.boss_ms)} s left.</>}
        {t.down_windows.map(([from, to]) => <span key={from}> Knockdown {left(1000 * from)}–{left(1000 * to)} s left.</span>)}</p>
      {t.rush_replay && <RushReplay data={t.rush_replay} left={left} />}
      {t.bishop && <details>
        <summary>Bishop support · {t.bishop.boosts_ms.length} of {t.bishop.pulses} MP pulses granted Final Damage</summary>
        {t.bishop.haste_ms && <p>Player attack speed buff (+20% at full HP) from {left(t.bishop.haste_ms[0])} to {left(t.bishop.haste_ms[1])} s left. Cast times include this bonus.</p>}
        <p>Every 2 s Bishop restores 3% of maximum MP. At 50% MP or more after recovery, +8% Final Damage lasts 5 s. Further pulses refresh the duration.
          {t.bishop.unlimited && " Unlimited MP is assumed."}</p>
        {!!t.bishop.boosts_ms.length && <p>Buff applied or refreshed at {t.bishop.boosts_ms.map(left).join(", ")} s left.</p>}
      </details>}
      {held.length > 0 && <details>
        <summary>Held casts · {held.length}</summary>
        <p>These delays improve the rotation score. In mixed fights, the boss and normal-monster weights (Breakthrough: from how far your setup is from each goal; Hero Dungeon: the Boss / Normal emphasis) determine how much each phase counts, so the boss DPS and the normal-monster DPS can move in opposite directions.</p>
        <ul>{held.map(p => <li key={p.skill + "-" + p.cast}>{label(p.skill, p.name)} (cast {p.cast}) at {left(p.start_ms)} s left{p.natural_ms != null && <> instead of {left(p.natural_ms)} s left</>}{p.reason ? `: ${p.reason}` : ""}</li>)}</ul>
      </details>}
      {!!t.cast_order?.length && <details open>
        <summary>Cast order · {t.cast_order.length} skills</summary>
        <p>{props.inputs.content_type === "PvP" ? "In a duel nothing waits, but the order" : "When several skills are ready together the order"} you press the skills in decides which of them is cast first (buffs always come first, the basic attack fills the gaps). This order scores best:</p>
        <ol>{t.cast_order.map(c => <li key={c.skill}>{label(c.skill, c.name)}{c.first_ms != null && ` · first cast at ${left(c.first_ms)} s left`}</li>)}</ol>
      </details>}
      {(auto.length > 0 || manual.length > 0) && <details open>
        <summary>Auto or manual · {manual.length} to cast by hand</summary>
        {manual.length > 0 ? <>
          <p>Set these skills to manual. Follow the countdown or the cast order above.</p>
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
      {t.music_box?.summon_selected && t.music_box.summon_ms != null && <p>
        <strong>Companion · summon at {left(t.music_box.summon_ms)} s left</strong>{" "}
        {(t.music_box.snapshot_bonus ?? 0) > 0
          ? <>The companion snapshots +{t.music_box.snapshot_bonus?.toFixed(1)}% expected Attack from Music Box.</>
          : <>This timing scored higher even without a Music Box bonus at summon.</>}
      </p>}
      {!!t.boss_contacts?.length && <details>
        <summary>Boss attacks{t.music_box && <> · Old Music Box active {(t.music_box.uptime * 100).toFixed(1)}% of the fight</>}</summary>
        <p>Times are estimates. Expected hits are treated as unavoidable. Movement and interruptions can change the schedule.</p>
        {t.music_box && <p>Buff duration {seconds(t.music_box.duration_ms)} s · cooldown 20 s.
          {t.music_box.replay ? " Using recorded applications." : " Take each marked hit as soon as the box is ready (20 s after the last one). Dodge other avoidable attacks."}</p>}
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Boss attack schedule">
          <table><thead><tr><th>Time left (s)</th><th>Time past (s)</th><th>Skill ID</th><th>Effect on you</th><th>Plan</th><th>Music Box</th></tr></thead>
            <tbody>{t.boss_contacts.map((c, i) => <tr key={i}>
              <td>{left(c.at_ms)}</td><td>{seconds(c.at_ms)}</td><td>{c.skill}</td>
              <td>{[...(c.damage ? ["Damage"] : []), ...c.states.map(s => s.replaceAll("_", " ").replace(/([a-z])([A-Z])/g, "$1 $2"))].join(", ")}</td>
              <td>{{take: "Take hit", avoid: "Dodge", expected: "Expected"}[c.action]}</td>
              <td>{c.proc ? "Triggers" : "—"}</td>
            </tr>)}</tbody>
          </table>
        </div>
      </details>}
      {t.lava && <details>
        <summary>Flaming Lava · boss conditions</summary>
        <p>Final Damage increases independently for a non-shield buff (+{t.lava.buff}%), a debuff (+{t.lava.debuff}%)
          and a shield (+{t.lava.shield}%). Debuff uptime uses modeled sources and can miss other effects.</p>
        {t.lava.world && <p>Removing Defence Up leaves Attack Up active, so the buff bonus continues until the cast expires.</p>}
        {t.lava.shield_kind && <p>{t.lava.shield_kind === "removable"
          ? "Peach can remove this shield before the triggering hit."
          : "This shield activates Flaming Lava even though Peach cannot remove it."}{" "}
          {t.lava.shield_durations_ms?.length
            ? `Shield lifetimes before dispel · ${t.lava.shield_durations_ms.map(ms => seconds(ms) + " s").join(", ")}.`
            : t.lava.shield_ms ? `Assumed shield lifetime before any dispel · ${seconds(t.lava.shield_ms)} s.`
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
      <p>Travel times use estimated target positions. Fixed delays and projectile flight affect when damage lands. They do not extend the cast.</p>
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
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Scored rotation table"><table><thead><tr><th>Time left (s)</th><th>Time past (s)</th><th>Actor</th><th>Skill</th><th>Events (s left)</th><th>Events (s past)</th></tr></thead>
        <tbody>{rows.map(({id, at, events, actor}, i) => <tr key={i}><td>{left(at)}</td><td>{seconds(at)}</td><td>{actor}</td>
          <th>{names.get(id) ?? id}</th><td>{events.map(left).join(", ")}</td><td>{events.map(seconds).join(", ")}</td></tr>)}</tbody></table></div>
      {t.expected_rows.length > 0 && <p>Rows using estimated rates — {t.expected_rows.map(k => k.replaceAll("_", " ").toLowerCase()).join(", ")}.</p>}
    </details>}
  </>;
}
