import type { ComputeResult } from "../types";

type Replay = NonNullable<NonNullable<ComputeResult["timeline"]>["rush_replay"]>;
const percent = (x: number) => (100 * x).toFixed(2) + "%";

export function RushReplay({ data, left }: { data: Replay; left: (ms: number) => number }) {
  const next = data.plus_one;
  const outcome = (x: Replay["outcome"]) => x.clear_ms != null
    ? `Clear · ${left(x.clear_ms)} s left`
    : x.escaped ? "Missed a monster" : "No clear projected";
  const first = (x: Replay["outcome"]) => x.boss_first_ms != null ? `${left(x.boss_first_ms)} s left` : "never";
  const hits = (x: Replay["outcome"]) => x.boss_hits ? `${x.boss_hits.stun} / ${x.boss_hits.attack} / ${x.boss_hits.ally}` : "—";
  const last = Math.max(-1, ...data.deaths_ms.map(ms => ms ?? -1));
  return <details>
    <summary>Breakthrough · {data.killed} of {data.spawned} normal monsters defeated in the first 20 s (estimate)</summary>
    <p>Estimated using base HP and stage multipliers. Live monster HP is unverified.
      {data.killed === data.spawned && last >= 0 && <> All cleared with {left(last)} s left.</>}</p>
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Basic target comparison">
      <table><thead><tr><th>First 20 s</th><th>Current</th><th>+1 basic target</th></tr></thead>
        <tbody>
          <tr><th>Basic attack contacts</th><td>{data.basic_hits}</td><td>{next.basic_hits}</td></tr>
          <tr><th>HP removed</th><td>{percent(data.removed_fraction)}</td><td>{percent(next.removed_fraction)}</td></tr>
          <tr><th>Defeated by boss spawn</th><td>{data.killed_at_spawn}</td><td>{next.killed_at_spawn}</td></tr>
          <tr><th>Defeated by 20 s</th><td>{data.killed}</td><td>{next.killed}</td></tr>
          <tr><th>Reached the exit</th><td>{data.escaped}</td><td>{next.escaped}</td></tr>
          <tr><th>Still moving</th><td>{data.spawned - data.killed - data.escaped}</td>
            <td>{data.spawned - next.killed - next.escaped}</td></tr>
        </tbody>
      </table>
    </div>
    <div className="table-wrap">
      <table><thead><tr><th>Full rotation estimate</th><th>Current</th><th>+1 basic target</th></tr></thead>
        <tbody>
          <tr><th>Normals defeated</th><td>{data.outcome.killed}</td><td>{next.outcome.killed}</td></tr>
          <tr><th>Boss HP removed</th><td>{percent(data.outcome.boss_fraction)}</td><td>{percent(next.outcome.boss_fraction)}</td></tr>
          {data.outcome.boss_first_ms !== undefined && <tr><th>First hit on the boss</th><td>{first(data.outcome)}</td><td>{first(next.outcome)}</td></tr>}
          {data.outcome.boss_hits && <tr><th>Boss hits: stun skill / attacks / companion</th><td>{hits(data.outcome)}</td><td>{hits(next.outcome)}</td></tr>}
          <tr><th>Result</th><td>{outcome(data.outcome)}</td><td>{outcome(next.outcome)}</td></tr>
        </tbody>
      </table>
    </div>
    <p>One escape fails the run. Totals continue through the scheduled rotation to show potential damage.
      The comparison keeps casts fixed and adjusts supported passive chances for living targets. Damage beyond remaining HP is excluded.</p>
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Normal damage by skill">
      <table><thead><tr><th>Skill</th><th>Targets per impact</th><th>Pack HP removed</th><th>Overkill</th></tr></thead>
        <tbody>{[...data.rows].sort((a, b) => b.hp_fraction - a.hp_fraction).map(row =>
          <tr key={row.key}><th>{row.name}{!row.area_known && " *"}</th>
            <td>{row.mean_targets.toFixed(2)}</td><td>{percent(row.hp_fraction)}</td>
            <td>{row.raw_damage > 0 ? percent(Math.max(0, 1 - row.useful_damage / row.raw_damage)) : "—"}</td></tr>)}</tbody>
      </table>
    </div>
    <details>
      <summary>Wave by wave · time left in seconds</summary>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Normal monster defeats">
        <table><thead><tr><th>Spawn</th><th colSpan={3}>Defeat times or status at 20 s</th></tr></thead>
          <tbody>{Array.from({length: Math.ceil(data.spawned / 3)}, (_, i) =>
            <tr key={i}><th>{left(i * 1000)}</th>
              {data.deaths_ms.slice(3 * i, 3 * i + 3).map((ms, j) =>
                <td key={j}>{ms != null ? left(ms) : data.escaped_slots.includes(3 * i + j) ? "Exited" : "Moving"}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </details>
    <p>Assumes movement between unrestricted casts toward the leading monster, stepping into the pack for two-sided attacks. After the boss spawns the survivors stay the target:
      the boss is hit when an attack aimed at them covers him (a place in the line within its target cap), and by a stun skill, which jumps to him and back at once; the companion hits the line and the boss
      only when no normal is ahead of him. So the first hit on the boss comes from how fast the normals ahead of him are defeated.
      Each tick or strike counts separately. * Uses the target cap without a known attack area: such an attack hits the boss only when no normal is ahead of him.</p>
    <p>The planner favors faster projected clears among finalists. Boss and normal-monster DPS and stat pricing still use the phase weights. It excludes untimed damage and companion effects without a hit schedule.
      {data.omitted.length > 0 && <> Omitted player rows include {data.omitted.join(", ")}.</>}</p>
  </details>;
}
