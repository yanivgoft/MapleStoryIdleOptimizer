import { useState } from "react";
import type { WorldPeach } from "../types";

export function WorldPeachPanel({world: w, saved}: {world: WorldPeach; saved: number}) {
  const [selected, setSelected] = useState(20);
  const gains = w.window_gains;
  const start = Math.min(selected, gains.length - 1);
  const best = gains.indexOf(Math.max(...gains));
  // Only the Calculator's boss / normal-monster DPS are shown as absolute numbers in the app: every other amount is a % (here of the player's DPS with regular Peach only).
  const delta = (gain: number) => w.regular_only > 0 ? (100 * gain / w.regular_only).toFixed(2) + "%" : "—";
  const outcomes = [
    ["Regular Peach only", w.regular_only],
    ["Remove Attack Up", w.remove_attack],
    ["Remove Defence Up · scored (you reset until it lands)", w.remove_defense],
    ["Random average · comparison only", w.expected],
  ] as const;
  return <>
    <h4>World Boss dispel</h4>
    <p>The score is the best case: Peach removes Defence Up. In the game the choice is random (50% each when both buffs are present) and cannot be re-rolled
      inside a fight, so you reach the best case by resetting the fight until it lands, the same “fish for the one outcome you need” rule used for Chalice procs.
      The random average is shown for comparison only and does not enter the DPS shown.
      Both outcomes apply Weakness. Removing Defence Up also avoids about {(saved / 1000).toFixed(2)} s
      of extra defence, which otherwise cuts modeled damage by {((1 - w.defense_factor) * 100).toFixed(2)}% while active.</p>
    <div className="table-wrap" tabIndex={0} role="region" aria-label="World Boss Peach outcomes table"><table aria-label="World Boss Peach outcomes">
      <thead><tr><th>Outcome</th><th>Gain over regular Peach</th></tr></thead>
      <tbody>{outcomes.map(([title, value]) => <tr key={title}><td>{title}</td>
        <td>{delta(value - w.regular_only)}</td></tr>)}</tbody>
    </table></div>
    <p>Weakness adds {delta(w.weakness_gain)} to the player's DPS over the fight.
      Removing Defence Up adds another {delta(w.defense_gain)} if selected.
      These estimates adjust timed player hits. Companion damage, survival and Attack Down are excluded from the comparison.</p>
    {w.hex_step > 0 && <p>Expected Weakness time by Hexagon stack count · {w.overlap_ms.map((ms, i) =>
      `${i} stacks → ${(ms / 1000).toFixed(2)} s`).join(" · ")}</p>}
    {gains.length > 0 && <details>
      <summary>Compare a different five-second window</summary>
      <p>Move only the extra Weakness on this rotation. Defence Up stays in place. This comparison
        does not delay Peach in the game or change the score.</p>
      <label>Start at {start} s
        <input type="range" min={0} max={gains.length - 1} step={1} value={start}
          aria-valuetext={`${start} to ${start + 5} seconds, +${delta(gains[start])} of the player's DPS`}
          onChange={event => setSelected(Number(event.target.value))} />
      </label>
      <p aria-live="polite">{start}–{start + 5} s · +{delta(gains[start])} of the player's DPS.
        Best whole-second window · {best}–{best + 5} s · +{delta(gains[best])}.</p>
    </details>}
  </>;
}
