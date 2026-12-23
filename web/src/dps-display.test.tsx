// GUARD (owner rule, 2026-12-23): the ONLY absolute DPS figures in the whole app are the boss DPS and the normal-monster DPS of the Calculator's results summary (both where the
// content blends the two, one figure in a boss fight / pack fight / PvP), each shown exactly once.  The dollar blend `total_dps` is never shown and the words "Total DPS" appear
// nowhere (rendered text, aria, titles, CSV headers, source).  Everywhere else a DPS amount is a % (of its own branch, or the time-weighted growth).  Every tab / section is
// rendered with the fixtures; the visible text AND every attribute (title, aria-label, data-*) must contain no absolute DPS: neither the formatted form (12.3Qa, 12,300,000,000,000,000)
// of any DPS-like number of that tab's fixtures, nor "<number> DPS".
import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { ALL, WITH_STAT_VALUES, fixtureFor } from "./test/fixtures";
import { sensFixture } from "./test/sensFixture";
import { cubesFixture } from "./test/cubesFixture";
import { WorldPeachPanel } from "./components/WorldPeachPanel";
import { initialState } from "./lib/schemaForm";
import { IDLE } from "./lib/sensitivityLoader";
import { IDLE_STATUS } from "./lib/liveRequest";
import { blankEquip } from "./lib/equipment";
import { IDLE_RUN, type RunState } from "./lib/cubesRunner";
import { blankRow, cubesCsv, gearKey, type CubesState } from "./lib/cubes";
import { emptyArtifacts, normalizeSlots, setLine, setStar } from "./lib/artifacts";
import { formatFull, formatNumber } from "./lib/format";
import type { ArtifactSchema, ArtifactsState, ComputeResult, FormState } from "./types";
import { Results } from "./components/Results";
import { CastPlanner } from "./components/CastPlanner";
import { dpsView, type DpsKind } from "./lib/dpsView";
import { KINDS, asKind } from "./test/dpsVariants";
import { ArtifactsPanel } from "./components/ArtifactsPanel";
import { ArtifactTableView } from "./components/ArtifactTable";
import { CompanionsView } from "./components/CompanionsPanel";
import { EquipmentView } from "./components/EquipmentPanel";
import { StatValuesView } from "./components/StatValues";
import { CubesView } from "./components/CubesPanel";
import { STATIC_POTENTIAL_TABLES, type PotentialsResult } from "./lib/artifactPotentials";

const noop = () => undefined;
const strip = (h: string) => h.replace(/<!-- -->/g, "");
const none = { loading: false, unsupported: false, error: null, fieldErrors: [] };

/** Numeric leaves of a fixture that are DPS amounts (keys like dps / gain / total / baseline / uplift / current_value / milestone_ev; never a % or a ratio). */
const DPS_KEY = /(dps|gain|total|baseline|uplift|current_value|milestone_ev)/i;
const NOT_DPS_KEY = /(pct|ratio|share|weight|rank|level|star|pity|_n$|smallest|^n_for)/i;
export function dpsNumbers(node: unknown, key = "", under = false, out = new Set<number>()): Set<number> {
  if (typeof node === "number") {
    if (under && Number.isFinite(node) && Math.abs(node) >= 1e6) out.add(Math.abs(node));
  } else if (Array.isArray(node)) {
    node.forEach((x) => dpsNumbers(x, key, under, out));
  } else if (node && typeof node === "object") {
    for (const [k, v] of Object.entries(node)) {
      if (NOT_DPS_KEY.test(k)) continue;
      dpsNumbers(v, k, under || DPS_KEY.test(k), out);
    }
  }
  return out;
}

/** The ways an absolute number can appear on screen. */
function renderings(v: number): string[] {
  return [formatNumber(v, 3), formatNumber(v, 4), formatFull(v), String(Math.round(v))];
}
const tokenRe = (s: string) => new RegExp(`(?<![\\d.,])${s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\d]|[.,]\\d)`, "g");
const count = (html: string, s: string) => (html.match(tokenRe(s)) ?? []).length;

/** "12 DPS", "3.4Qa DPS", "1,000 DPS" (a number directly followed by the word DPS; "+1% DPS" is a percentage and fine). */
const NUMBER_DPS = /\d\s*(?:K|M|B|T|Qa|Qi|Sx|Sp)?\s+(?:player\s+)?DPS\b/;

function expectNoAbsolute(label: string, html: string, fixtures: unknown[], allowed: Map<string, number> = new Map()) {
  const numbers = new Set<number>();
  for (const f of fixtures) dpsNumbers(f, "", false, numbers);
  const seen = new Set<string>();
  for (const v of numbers) {
    for (const s of renderings(v)) {
      if (seen.has(s) || s.length < 4) continue;
      seen.add(s);
      expect(count(html, s), `${label}: absolute DPS "${s}" (from ${v}) is shown`).toBe(allowed.get(s) ?? 0);
    }
  }
  expect(html.match(NUMBER_DPS)?.[0], `${label}: a number followed by DPS`).toBeUndefined();
  expect(html.match(/total\s+dps/i)?.[0], `${label}: the words Total DPS`).toBeUndefined();
  expect(html.match(/\d{1,3}(?:,\d{3}){2,}/)?.[0], `${label}: a full number with thousands separators`).toBeUndefined();
}

describe("the guard itself", () => {
  const c = ALL[0];
  it("finds the DPS numbers of the fixtures and flags every way of printing one", () => {
    const nums = dpsNumbers(c.result);
    expect(nums.size).toBeGreaterThan(3);
    const v = c.result.skills.find((x) => x.dps > 1e6)!.dps;
    for (const html of [`<td>${formatNumber(v)}</td>`, `<td title="${formatFull(v)}">x</td>`, "<td>12.5Qa DPS</td>", "<td>1,234,567,890</td>"])
      expect(() => expectNoAbsolute("probe", html, [c.result]), html).toThrow();
    expect(() => expectNoAbsolute("probe", "<td>+12.5% DPS</td>", [c.result])).not.toThrow();
  });
});

/** Which DPS figures each kind of fight shows (boss DPS / normal-monster DPS), by the result's own weights. */
const SHOWN: Record<DpsKind, ("boss" | "normal")[]> = { boss: ["boss"], blended: ["boss", "normal"], pack: ["normal"], duel: ["boss"] };

describe("Calculator results: the boss DPS and the normal-monster DPS are the only absolute DPS, each shown exactly once", () => {
  const cases = ALL.flatMap((c) => KINDS.map((k) => [c.info.id, k, c] as const));
  it.each(cases)("%s / %s", (id, kind, c) => {
    const result = asKind(c.result, kind);
    expect(dpsView(result).shown).toEqual(SHOWN[kind]);
    const html = strip(renderToString(<Results result={result} busy={false} stale={false} />));
    const shown = new Map<string, number>();
    for (const b of SHOWN[kind]) {
      const text = formatNumber(b === "boss" ? result.boss_dps : result.normal_dps);
      shown.set(text, (shown.get(text) ?? 0) + 1);
    }
    for (const [text, n] of shown) expect(count(html, text), `${id}/${kind}: the figure ${text}`).toBe(n);
    // the figure of a branch that does not count is not shown, and neither is the dollar blend of the two
    const hidden = SHOWN[kind].includes("boss") ? result.normal_dps : result.boss_dps;
    if (!shown.has(formatNumber(hidden))) expect(count(html, formatNumber(hidden)), `${id}/${kind}: the branch that does not count`).toBe(0);
    if (!shown.has(formatNumber(result.total_dps))) expect(count(html, formatNumber(result.total_dps)), `${id}/${kind}: the dollar blend`).toBe(0);
    expect(html).toContain("DPS updated"); // the live region carries no number
    expect(html.match(/<div class="label">[^<]*DPS/g)?.length, `${id}/${kind}: one label per figure`).toBe(SHOWN[kind].length);
    expectNoAbsolute(`${id}/${kind}`, html, [result], shown);
    // the Advanced block holds no DPS entry either (an Attack stat is not DPS)
    const adv = html.split("Advanced: calculation details")[1] ?? "";
    expect(adv).not.toMatch(/(dps|damage uplift)/i);
  });
  it("the figures are labelled by what they are", () => {
    const c = ALL[0];
    const text = (k: DpsKind) => strip(renderToString(<Results result={asKind(c.result, k)} busy={false} stale={false} />));
    expect(text("boss")).toContain("Boss DPS");
    expect(text("boss")).not.toContain("Normal monsters DPS");
    expect(text("pack")).toContain("Normal monsters DPS");
    expect(text("pack")).not.toContain("Boss DPS");
    expect(text("duel")).toContain("PvP DPS");
    const both = text("blended");
    expect(both).toContain("Boss DPS");
    expect(both).toContain("Normal monsters DPS");
  });
  it("busy / stale render still shows no second figure", () => {
    const c = ALL[0];
    const result = asKind(c.result, "blended");
    const html = strip(renderToString(<Results result={result} busy stale />));
    expect(count(html, formatNumber(result.boss_dps))).toBe(1);
    expect(count(html, formatNumber(result.normal_dps))).toBe(1);
  });
  it("what following the plan buys is a % per branch, no DPS amount", () => {
    const timeline = {
      end_ms: 40000, boss_ms: 19000, mp_spent: 0, casts: {}, potions: [], delayed_hits: [], stun_events: [], down_windows: [], expected_rows: [], basic_rate: 0, player_events: [],
      plan_vs_plain: { boss_pct: 12.8, normal_pct: -1.5 },
    };
    const html = strip(renderToString(<CastPlanner classId="fp_mage" inputs={{}} duration={40} timeline={timeline} view={dpsView(asKind(ALL[0].result, "blended"))} />));
    expect(html).toContain("Compared with casting everything on cooldown: Boss +12.8%, Normal monsters");
    expect(html).not.toMatch(NUMBER_DPS);
    expect(html).not.toMatch(/total\s+dps/i);
  });
});

describe("the words Total DPS are nowhere in the app's source (texts, labels, aria, help, CSV headers, messages)", () => {
  const files = import.meta.glob(["./**/*.ts", "./**/*.tsx"], { eager: true, query: "?raw", import: "default" }) as Record<string, string>;
  it("no user-facing source file mentions it", () => {
    const sources = Object.entries(files).filter(([f]) => !/\.test\.tsx?$|\/test\/|\/fixtures\//.test(f));
    expect(sources.length).toBeGreaterThan(50);
    const hits = sources.filter(([, text]) => /total\s+dps/i.test(text)).map(([f]) => f);
    expect(hits).toEqual([]);
  });
});

describe("every other tab shows no absolute DPS", () => {
  it.each(WITH_STAT_VALUES.map((c) => [c.info.id] as const))("%s: Stat values, Companions, Equipment compare, Cubes, Artifacts", async (id) => {
    const c = fixtureFor(id);
    const sens = sensFixture(id);
    const cubes = cubesFixture(id);
    const state = initialState(c.schema, c.defaults["World Boss"], "World Boss");

    const stat = strip(
      renderToString(<StatValuesView result={sens.result} status={IDLE} meta={sens.meta} open={["companions", "summon_time", "cdr"]} onOpenHelp={noop} />),
    );
    expectNoAbsolute(`${id}/stat values`, stat, [sens.result]);
    expect(stat).not.toMatch(/total\s+dps/i);
    // the better-luck gains (p75 / p90 of the chance artifacts) carry absolute DPS in the data too: only their % is shown
    const luck = (sens.result.artifacts?.rows ?? []).filter((r) => r.gain_p75 && r.gain_p90);
    if (luck.length) expect(stat).toContain(">p75<");
    for (const r of luck) {
      for (const g of [r.gain_p75!, r.gain_p90!]) {
        expect(Math.abs(g.dps_gain)).toBeGreaterThan(1e6);
        for (const text of renderings(g.dps_gain)) expect(count(stat, text), `${id}/${r.key}: better-luck DPS "${text}" is shown`).toBe(0);
      }
    }

    const comp = strip(
      renderToString(
        <CompanionsView schema={c.schema} state={state} onState={noop} onOpenCalculator={noop} onOpenHelp={noop} supported status={IDLE} result={sens.result} />,
      ),
    );
    expectNoAbsolute(`${id}/companions`, comp, [sens.result]);

    const eq = { current: { attack: 1500, lines: [{ stat: "Damage %", value: 14 }, ...blankEquip().current.lines.slice(1)] }, new: blankEquip().new };
    const equip = strip(
      renderToString(<EquipmentView meta={cubes.meta} metaStatus={IDLE_STATUS} state={eq} onState={noop} status={IDLE_STATUS} onOpenHelp={noop} result={cubes.equipment.result} />),
    );
    expectNoAbsolute(`${id}/equipment`, equip, [cubes.equipment.result]);

    const baseline = cubes.cubes.result.baseline_total;
    const rows = cubes.cubes.result.rows;
    const run: RunState = { ...IDLE_RUN, phase: "done", done: rows.length, total: rows.length, rows, baseline, notes: [], key: "k" };
    const cubeState: CubesState = { [gearKey("head", "Potential")]: { ...blankRow(), rarity: "epic" } };
    const cubesHtml = strip(
      renderToString(
        <CubesView meta={cubes.meta} metaStatus={IDLE_STATUS} state={cubeState} onState={noop} run={run} countText="100" onCountText={noop} cubes={100} sort="ev" onSort={noop} includeBlank={false}
          onIncludeBlank={noop} outdated={false} onCalculate={noop} onCancel={noop} onCsv={noop} />,
      ),
    );
    expectNoAbsolute(`${id}/cubes`, cubesHtml, [cubes.cubes.result]);
    expect(cubesHtml).not.toMatch(/total\s+dps/i);

    if (c.schema.artifacts_modelled) {
      const art = c.schema.artifacts as ArtifactSchema;
      const kase = (await import(`./fixtures/${id}.artifacts_case.json`)).default as { result: ComputeResult };
      let t: ArtifactsState = emptyArtifacts(art);
      t = setStar(art, t, "book_of_ancient", 5);
      const panelState: FormState = { ...state, artifacts: t, equippedArtifacts: { "World Boss": normalizeSlots(["alliance_badge", "arwens_glass_shoes", "book_of_ancient", "pigs_ribbon"], art) } };
      const panel = strip(
        renderToString(
          <ArtifactsPanel schema={c.schema} classInfo={c.info} state={panelState} onState={noop} result={kase.result} busy={false} stale={false} onOpenCompanion={noop} onOpenInputs={noop} onOpenHelp={noop} />,
        ),
      );
      expectNoAbsolute(`${id}/artifacts`, panel, [kase.result, sens.result.artifacts]);

      // the potential lines table with the gains of every line and the artifact total
      const pot = cubes.potentials;
      let pt = emptyArtifacts(art);
      for (const [key, p] of Object.entries(pot.request.potentials)) {
        pt = setStar(art, pt, key, p.star ?? 0);
        p.lines.forEach((l, i) => (pt = setLine(art, pt, key, i, { rarity: l.rarity, stat: l.stat })));
      }
      const table = strip(
        renderToString(
          <ArtifactTableView art={art} state={pt} onState={noop} tables={STATIC_POTENTIAL_TABLES} result={pot.result as PotentialsResult} status={none} onOpenCompanion={noop} equipped={[]} />,
        ),
      );
      expectNoAbsolute(`${id}/artifact potentials`, table, [pot.result]);
      expect(table).toMatch(/\+\d+\.\d\d%/); // the artifact's potential total is a %
    }
  });

  it("the cubes CSV exports percentages only (no CurrentValue / EV@n columns)", () => {
    const { meta, cubes } = cubesFixture();
    const lines = cubesCsv(cubes.result.rows, meta.milestones, meta.csv_columns).trim().split("\n");
    const header = lines[0].split(",");
    expect(header).not.toContain("CurrentValue");
    expect(header.filter((h) => /^EV@/.test(h))).toEqual([]);
    expect(header).toContain("CurrentValue%");
    expect(lines.join("\n")).not.toMatch(/total\s+dps/i);
    expect(header.filter((h) => /^EV%@/.test(h)).length).toBe(meta.milestones.length);
    for (const l of lines.slice(1)) expect(l.split(",").length, l).toBe(header.length);
    const nums = new Set<number>();
    dpsNumbers(cubes.result, "", false, nums);
    for (const v of nums) expect(lines.join("\n")).not.toContain(String(v));
  });

  it("the World Boss Peach panel shows percentages only", () => {
    const world = { regular_only: 807211, remove_attack: 830000, remove_defense: 851234, expected: 840617, weakness_gain: 23456, defense_gain: 44023, defense_factor: 0.88,
                    hex_step: 20, overlap_ms: [5000, 0], window_gains: [0, 20500, 45123, 30999] };
    const html = strip(renderToString(<WorldPeachPanel world={world} saved={14100} />));
    expectNoAbsolute("World Boss Peach panel", html, [world]);
    expect(html).toMatch(/\+?\d+\.\d\d%/);
  });

});
