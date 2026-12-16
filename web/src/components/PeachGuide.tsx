import { useState } from "react";
import data from "../lib/bossBuffs.json";

const modes: Record<string, Record<string, string>> = data.encounters;
const profiles: Record<string, typeof data.profiles[keyof typeof data.profiles]> = data.profiles;
const label = (s: string) => s.replaceAll("_", " ").replace(/([a-z])([A-Z])/g, "$1 $2");
const effectLabel = (s: string) => label(s.replace(/^RunSpeedMmsR? /, "Move Speed ").replace(/^(Attack|Defence)R /, "$1 "));
const seconds = (n: number) => Number((n / 1000).toFixed(3));
const stages = (mode: string) => Object.keys(modes[mode]).sort((a, b) => a.localeCompare(b, "en", {numeric: true}));

export function PeachGuide({mode, stage}: {mode: string; stage: string}) {
  const [picked, setPicked] = useState<[string, string]>();
  const [content, key] = picked ?? [mode, stage];
  const match = profiles[modes[content]?.[key]];
  return <details className="card">
    <summary>Peach Tree Herb Pouch · Boss buff guide</summary>
    <p>Each eligible attack has a 20% chance to apply Weakness for 5 s. Once per wave, an attack
      against a buffed target can also remove one random buff and apply a separate 5 s Weakness.
      Each effect refreshes independently. Stars 0–7 give {data.ranks.join(" / ")}% per effect.</p>
    <p>Browse encounters without changing the calculation. Timings are relative to boss appearance.
      Skill locks, interruptions and movement can delay a cast.</p>
    <label>Encounter <select value={modes[content] ? content : ""}
      onChange={e => setPicked([e.target.value, stages(e.target.value)[0]])}>
      {!modes[content] && <option value="" disabled>Choose a boss encounter</option>}
      {Object.keys(modes).map(name => <option key={name}>{name}</option>)}
    </select></label>{" "}
    {modes[content] && <label>Stage <select value={match ? key : ""} onChange={e => setPicked([content, e.target.value])}>
      {!match && <option value="" disabled>Choose a stage</option>}
      {stages(content).map(s => <option key={s}>{s}</option>)}
    </select></label>}
    {picked && <button type="button" onClick={() => setPicked(undefined)}>Current encounter</button>}
    {!match ? <p>No boss record for this selection.</p> : <>
      <h4>{/^\d+$/.test(match.name) ? "Monster " + match.name : label(match.name)}</h4>
      {match.buffs.length === 0 ? <p>No buff-tagged state found on this boss. The regular Peach roll still applies.</p>
        : <ul>{match.buffs.map((b, i) => {
          const linked = b.skill !== b.root;
          const offset = Number(b.ticks[0] ?? 0);
          const repeat = b.skill === 9107332 ? Number(b.cooldown) : 0;
          const earliest = Number(b.initial ?? 0) + offset + repeat;
          const latest = Number(b.maximum ?? b.initial) + offset + repeat;
          return <li key={i}><strong>{label(b.state)}</strong> · {b.effect ? effectLabel(b.effect) : "strength unverified"} · skill {b.skill}
            {linked && ` · branch of ${b.root}`}
            {b.initial != null &&
              ` · first effect about ${seconds(earliest)}${latest === earliest ? "" : "–" + seconds(latest)} s`}
            {b.duration != null && (b.duration >= 99999999 ? " · long-lived" : ` · lasts ${seconds(b.duration)} s`)}
            {!!b.cooldown && ` · ${seconds(Number(b.cooldown))} s cooldown`}
          </li>;
        })}</ul>}
      {match.buffs.some(b => b.root === 9106810) && <p>Chapter 17 assumes a retry for the boss's buff branch.</p>}
      {match.buffs.some(b => b.root === 9107330) && <p>Chapter 33 opens with Attack Up. Toughness first appears on the second cast.</p>}
      {match.buffs.some(b => b.state.includes("Toughness")) && <p>Toughness reduces timed player damage while active.
        Peach can remove it if the first qualifying attack lands during that buff. A later cast can restore it.</p>}
      {match.other.length > 0 && <p>Other states without the buff tag · {match.other.map(label).join(", ")}</p>}
      {content === "World Boss" && <p>Both buffs come from one cast. With only these two buffs, Peach can remove Attack Up or Defence Up.
        The cast also reduces Attack by 15% for 20 s on targets in range. Peach cannot cleanse that debuff.
        Scored rotations assume you retry until Peach removes Defence Up on its first qualifying attack.
        The separate Attack Down effect remains outside the score.</p>}
    </>}
    <p>Average uses the regular effect only. Scored rotations assume a retry to remove Defence Up or Toughness
      when present on the first qualifying attack. Other removals grant the extra Weakness without a separate DPS bonus.
      Regular Peach and Silver Pendant rolls stay probability-weighted.</p>
  </details>;
}
