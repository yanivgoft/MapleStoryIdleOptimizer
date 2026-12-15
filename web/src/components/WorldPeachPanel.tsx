import { useState } from "react";
import type { WorldPeach } from "../types";

const number = (n: number) => Math.round(n).toLocaleString("en-US");

export function WorldPeachPanel({world: w, saved}: {world: WorldPeach; saved: number}) {
  const [selected, setSelected] = useState(20);
  const gains = w.window_gains;
  const start = Math.min(selected, gains.length - 1);
  const best = gains.indexOf(Math.max(...gains));
  const delta = (gain: number) => w.regular_only > 0 ? (100 * gain / w.regular_only).toFixed(2) + "%" : "—";
  const outcomes = [
    ["Regular Peach only", w.regular_only],
    ["Remove Attack Up", w.remove_attack],
    ["Remove Defence Up · scored retry", w.remove_defense],
    ["Random average · comparison only", w.expected],
  ] as const;
  return <>
    <h4>World Boss dispel</h4>
    <p>Peach chooses randomly on the first qualifying attack. With both buffs present each has a 50% chance.
      Both outcomes apply Weakness. Removing Defence Up also avoids about {(saved / 1000).toFixed(2)} s
      of extra defence, which otherwise cuts modeled damage by {((1 - w.defense_factor) * 100).toFixed(2)}% while active.</p>
    <div className="table-wrap"><table aria-label="World Boss Peach outcomes">
      <thead><tr><th>Outcome</th><th>Player DPS</th><th>Gain over regular</th></tr></thead>
      <tbody>{outcomes.map(([title, value]) => <tr key={title}><td>{title}</td>
        <td>{number(value)}</td><td>{delta(value - w.regular_only)}</td></tr>)}</tbody>
    </table></div>
    <p>Weakness adds {number(w.weakness_gain)} player DPS over the fight.
      Removing Defence Up adds another {number(w.defense_gain)} if selected.
      These estimates adjust timed player hits. Companion damage, survival and Attack Down are excluded from the comparison.</p>
    {w.hex_step > 0 && <p>Expected Weakness time by Hexagon stack count · {w.overlap_ms.map((ms, i) =>
      `${i} stacks → ${(ms / 1000).toFixed(2)} s`).join(" · ")}</p>}
    {gains.length > 0 && <details>
      <summary>Compare a different five-second window</summary>
      <p>Move only the extra Weakness on this rotation. Defence Up stays in place. This comparison
        does not delay Peach in the game or change the score.</p>
      <label>Start at {start} s
        <input type="range" min={0} max={gains.length - 1} step={1} value={start}
          onChange={event => setSelected(Number(event.target.value))} />
      </label>
      <p>{start}–{start + 5} s · +{number(gains[start])} player DPS ({delta(gains[start])}).
        Best whole-second window · {best}–{best + 5} s · +{number(gains[best])} player DPS.</p>
    </details>}
  </>;
}
