// The Calculator's result per kind of fight (owner, 2026-12-23): a blended fight (Breakthrough, Hero Dungeon) shows the boss DPS and the normal-monster DPS side by side and
// two share columns ("Boss share" / "Normal share", each skill's share of ITS OWN branch, companion included); every other fight shows one figure and one "Share" column.
import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { ALL } from "../test/fixtures";
import { KINDS, asKind } from "../test/dpsVariants";
import { formatPercent } from "../lib/format";
import type { DpsKind } from "../lib/dpsView";
import { Results } from "./Results";

const strip = (h: string) => h.replace(/<!-- -->/g, "");
const esc = (t: string) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
const render = (result: Parameters<typeof asKind>[0], kind: DpsKind) => strip(renderToString(<Results result={asKind(result, kind)} busy={false} stale={false} />));
const headers = (html: string) => [...html.split("<thead>")[1].split("</thead>")[0].matchAll(/<th[^>]*>([^<]*)<\/th>/g)].map((m) => m[1]);
/** The cells of the breakdown row whose name is `name`. */
function cells(html: string, name: string): string[] {
  const body = html.split("<tbody>")[1].split("</tbody>")[0];
  const start = `<th scope="row">${esc(name)}`;
  const row = body.split("</tr>").find((r) => r.includes(`${start}</th>`) || r.includes(`${start} <`) || r.includes(`${start}<`)) ?? "";
  return [...row.matchAll(/<td class="num">([^<]*)<\/td>/g)].map((m) => m[1]);
}

describe("per-skill shares are shares of their own branch", () => {
  it.each(ALL.map((c) => [c.info.id, c] as const))("%s: blended fight = Boss share + Normal share columns", (_id, c) => {
    const html = render(c.result, "blended");
    expect(headers(html)).toEqual(["Skill", "Boss share", "Normal share"]);
    for (const s of c.result.skills.filter((x) => x.unlocked)) {
      expect(cells(html, s.name), s.key).toEqual([formatPercent(s.boss_dps / c.result.boss_dps), formatPercent(s.normal_dps / c.result.normal_dps)]);
    }
    const comp = c.result.companion!;
    expect(cells(html, `Companion damage: ${comp.choice}`)).toEqual([formatPercent(comp.own_boss_dps! / c.result.boss_dps), formatPercent(comp.own_normal_dps! / c.result.normal_dps)]);
    expect(cells(html, "Companion buffs to you")).toEqual([formatPercent(comp.effects_boss_dps! / c.result.boss_dps), formatPercent(comp.effects_normal_dps! / c.result.normal_dps)]);
  });
  it.each(ALL.map((c) => [c.info.id, c] as const))("%s: the rows of each column add up to 100% of that branch (companion included)", (_id, c) => {
    const html = render(c.result, "blended");
    const body = html.split("<tbody>")[1].split("</tbody>")[0];
    const sums = [0, 0];
    for (const row of body.split("</tr>")) [...row.matchAll(/<td class="num">([\d.]+)%<\/td>/g)].forEach((m, i) => (sums[i] += Number(m[1])));
    expect(sums[0]).toBeGreaterThan(99.5);
    expect(sums[0]).toBeLessThan(100.5);
    expect(sums[1]).toBeGreaterThan(99.5);
    expect(sums[1]).toBeLessThan(100.5);
  });
  it.each(ALL.map((c) => [c.info.id, c] as const))("%s: a single-branch fight has one Share column, of the branch that counts", (_id, c) => {
    for (const kind of ["boss", "duel", "pack"] as const) {
      const html = render(c.result, kind);
      expect(headers(html), kind).toEqual(["Skill", "Share"]);
      const branch = kind === "pack" ? "normal_dps" : "boss_dps";
      for (const s of c.result.skills.filter((x) => x.unlocked)) expect(cells(html, s.name), `${kind}/${s.key}`).toEqual([formatPercent(s[branch] / c.result[branch])]);
    }
  });
  it("the bar chart carries the same shares and no 'Total'", () => {
    const c = ALL[0];
    const top = [...c.result.skills].sort((a, b) => b.boss_dps - a.boss_dps)[0];
    const html = render(c.result, "boss");
    expect(html).toContain(`<title>${esc(top.name)}: ${formatPercent(top.boss_dps / c.result.boss_dps)}</title>`);
    expect(html).toContain("Share of DPS by skill");
    expect(html.split("Advanced: calculation details")[0]).not.toMatch(/Total/);
  });
  it("the header names the player's and the companion's share of each figure", () => {
    const c = ALL[0];
    const html = render(c.result, "blended");
    expect(html).toContain(`Player ${formatPercent(c.result.player_boss_dps / c.result.boss_dps, 0)}`);
    expect(html).toContain(`Player ${formatPercent(c.result.player_normal_dps / c.result.normal_dps, 0)}`);
    expect(html).toContain("Percent gains elsewhere count the boss 40% and the normal monsters 60%");
    expect(render(c.result, "boss")).not.toContain("Percent gains elsewhere");
  });
  it("a Breakthrough header names the progress of each goal and the weights derived from it (owner, 2026-12-23)", () => {
    const goals = { normal_progress: 90.4, boss_progress: 75.2, normal_weight: 0.4, boss_weight: 0.6, source: "replay" as const, margin: 120, reason: null };
    const html = strip(renderToString(<Results result={{ ...asKind(ALL[0].result, "blended", 0.4), goals }} busy={false} stale={false} />));
    expect(html).toContain("Normal goal 90%, boss goal 75%. Percent gains elsewhere count the boss 60% and the normal monsters 40%");
    expect(html).not.toMatch(/Total DPS/);
  });
  it("without replay data (progress unknown) or in Hero Dungeon the header names no goal", () => {
    const equal = { normal_progress: null, boss_progress: null, normal_weight: 0.5, boss_weight: 0.5, source: "equal" as const, margin: 120, reason: "the replay has no data for stage 12-3" };
    const html = strip(renderToString(<Results result={{ ...asKind(ALL[0].result, "blended", 0.5), goals: equal }} busy={false} stale={false} />));
    expect(html).toContain("Percent gains elsewhere count the boss 50% and the normal monsters 50%");
    expect(html).not.toContain("goal ");
    expect(render(ALL[0].result, "blended")).not.toContain("goal ");
  });
  it("every kind renders", () => {
    for (const k of KINDS) expect(render(ALL[0].result, k)).toContain("Breakdown");
  });
});
