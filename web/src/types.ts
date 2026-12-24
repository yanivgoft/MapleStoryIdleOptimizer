type RushOutcome = {
  boss_fraction: number; boss_death_ms: number | null; clear_ms: number | null;
  killed: number; escaped: number; cleared: boolean; normal_fraction: number;
  /** When the boss was first hit (an outcome of how fast the normals ahead of him die; null = never) and how many damage lines reached him by kind. */
  boss_first_ms?: number | null; boss_hits?: { attack: number; stun: number; ally: number; field: number };
};

// Types mirroring the engine's JSON (see src/fixtures/*.json, dumped from engine/classes/fp_mage.py).
import type { CubeTrack, CubesState } from "./lib/cubes";
import type { EquipState } from "./lib/equipment";
import type { PotentialsState } from "./lib/artifactPotentials";
import type { CompanionsState } from "./lib/companions";

export type Scalar = string | number | null;
export type Values = Record<string, Scalar>;

export type FieldType = "int" | "float" | "text" | "enum";

export interface Field {
  key: string;
  label: string;
  group: string;
  type: FieldType;
  unit: string; // '%', 's', 'flat', ''
  default: Scalar;
  per_content: boolean; // the workbook keeps one value per content type
  applicable: string[] | null; // content types it applies to; null = all
  options: string[] | null; // dropdown values (enum)
  computed: boolean; // derived by the engine: read-only
  help: string | null;
  default_by_content: Record<string, Scalar> | null;
  min?: number | null; // inclusive numeric bounds from the schema (null / absent for enum, text, computed)
  max?: number | null;
  hidden?: boolean; // an engine / API parameter the form never shows (the rotation model: the user does not choose it)
}

export interface ArtifactInfo {
  key: string;
  name: string;
  rank: string;
  default_star: number | string | null;
  max_star?: number; // 7 for Legendary artifacts, 5 for the others (absent in older schema snapshots: the common 0..5)
  effect: "live" | "reference_only" | "no_dps_effect" | "zero"; // "zero" = legacy value of older schema snapshots (= no_dps_effect)
  no_dps_effect?: boolean; // genuinely no DPS effect in the model (stat not used / content not modelled)
  reason?: string | null; // why, when no_dps_effect
}

export interface ArtifactSchema {
  modelled: boolean;
  max_slots: number;
  none_label: string;
  star_options: (string | number)[];
  slot_options: string[];
  artifacts: ArtifactInfo[];
}

export interface ClassSchema {
  class_id: string;
  name: string;
  stat_identity: { main: string; sub: string };
  content_types: string[];
  companions: string[];
  fields: Field[];
  dps_rows: [string, string][];
  artifacts_modelled?: boolean;
  artifacts?: ArtifactSchema;
}

/** What the engine models for a class (GET /api/classes `status`). */
export interface ClassStatus {
  companions?: boolean;
  artifacts?: boolean;
  stat_values?: boolean; // marginal-DPS "Stat values" tab
}

export interface ClassInfo {
  id: string;
  name: string;
  family?: string; // job family: Warrior / Mage / Archer / Thief / Pirate
  stat_identity?: { main: string; sub: string };
  artifacts_modelled?: boolean;
  status?: ClassStatus;
}

export interface SkillResult {
  key: string;
  name: string;
  dps: number;
  share: number; // of the dollar blend of the two branches (not shown by the app), 0..1
  phase_share?: number; // each phase's own share, weighted by the phase's time share (the app computes its shares from boss_dps / normal_dps itself)
  boss_dps: number;
  normal_dps: number;
  unlocked: boolean;
}

export interface CompanionResult {
  choice: string;
  level: number;
  dps: number;
  boss_dps: number;
  normal_dps: number;
  share: number;
  phase_share?: number;
  own_phase_share?: number;
  effects_phase_share?: number;
  damage: number;
  uplift: number;
  // DPS split of `dps` (absent in older fixtures): the companion's own damage and what it does for the player (stun uplift, buff snapshots, boss-phase extension)
  own_dps?: number;
  own_boss_dps?: number;
  own_normal_dps?: number;
  effects_dps?: number;
  effects_boss_dps?: number;
  effects_normal_dps?: number;
  best_candidate: number;
  summon_time_s: number;
  window_s: number;
  details?: Record<string, number>;
}

export interface WorldPeach {
  regular_only: number; remove_attack: number; remove_defense: number; expected: number;
  weakness_gain: number; defense_gain: number; defense_factor: number;
  hex_step: number; overlap_ms: number[]; window_gains: number[];
}

/** The boss / normal-monster weights a LONG-TERM tab (Cubes, Equipment compare, Artifact potentials) blended with (additive `weights_used` of those answers; engine/common/weight_band.py): the derived
 *  weights of the character clamped into the long-term band where both phases count (each side keeps at least `band[0]`); `clamped` says whether the band changed them, `derived` what they were. */
export interface WeightsUsed {
  boss: number;
  normal: number;
  clamped: boolean;
  derived: { boss: number; normal: number };
  band?: [number, number];
}

export interface ComputeResult {
  /** The server's signed plan hint of this calculation (api/hint.py `issue_plan`): kept by `api.compute(..., main)` and sent back with the next requests; absent for a content without a placement plan */
  plan_hint?: unknown;
  /** Messages about inputs that could not apply or data that was missing (e.g. a boss walk in chapters 1-2, no Peach record for this stage); absent when there is none */
  notes?: string[];
  /** Total MP above which more MP adds no DPS (timed content: from the rotation; Chapter Hunt: from the steady state); null elsewhere */
  mp_sweet_spot?: { full: number | null; amp: number | null; icy: number | null } | null;
  timeline?: {
    rush_replay?: {
      spawned: number; killed: number; escaped: number; killed_at_spawn: number;
      spawn_ms: number; escaped_slots: number[]; deaths_ms: (number | null)[]; removed_fraction: number; basic_hits: number; omitted: string[];
      outcome: RushOutcome;
      plus_one: { outcome: RushOutcome; killed: number; killed_at_spawn: number; escaped: number; removed_fraction: number; basic_hits: number };
      rows: {key: string; name: string; mean_targets: number; hp_fraction: number;
        raw_damage: number; useful_damage: number; area_known: boolean}[];
    };
    end_ms: number; boss_ms: number; mp_spent: number; casts: Record<number, number>;
    potions: [number, number][];
    /** Total MP above which more MP adds no DPS: `full` (classes without Element Amplification), `amp` (mages: every attack stays at / above its 35 % MP), `icy` (Icy Soul Rock: stays at / above 75 %); null = not applicable / out of reach */
    mp_sweet_spot?: { full: number | null; amp: number | null; icy: number | null };
    peach?: {star: number; amount: number; boss: string; buffs: string[]; attempts: number;
      targets?: string[]; dispels: [number, number][]; extra_ms: number; defense_saved_ms?: number; world?: WorldPeach};
    lava?: {buff: number; debuff: number; shield: number; shield_ms: number; shield_durations_ms?: number[];
      shield_kind: "removable" | "fixed" | null; world: boolean};
    bishop?: {haste_ms: [number, number] | null; pulses: number; boosts_ms: number[]; unlimited: boolean};
    horn_window?: [number, number];
    watch_stacks?: [number, number][];
    icy_stacks?: [number, number][];
    periodic_hits?: Record<string, number[]>;
    expected_procs?: Record<string, {normal: number; boss: number}>;
    proc_target?: "normal" | "boss" | "breakthrough" | "pvp";
    delayed_hits: [string, number, number][];
    /** Value-window placement (engine/common/placement.py): casts the rotation holds past their earliest start because their impacts are worth more later; times in ms, no DPS figure */
    placement?: {skill: number; name: string; cast: number; natural_ms: number | null; start_ms: number; impact_ms: number; reason: string; note: string}[];
    /** PvP cast-order search (engine/common/placement.py): the non-buff attack skills in priority order with the time of their first cast; no DPS figure */
    cast_order?: {skill: number; name: string; first_ms: number | null}[];
    /** What following this plan buys over casting everything on cooldown (engine/common/plain_reference.py): the relative change, in %, of the boss-only and the normal-only DPS; a side is null when
     *  the plain rotation has no DPS there; absent without a plan (Average mode, nothing held, plan equal to the plain rotation) */
    plan_vs_plain?: {boss_pct: number | null; normal_pct: number | null};
    stun_events: [string, number, number, number][];
    /** the stun windows before the boss arrives (Breakthrough / Hero Dungeon normal-monster phase) or through a whole duel, same shape as ``stun_events`` */
    pack_stun_events?: [string, number, number, number][];
    boss_contacts?: {at_ms: number; skill: number; damage: boolean; states: string[];
      action: "expected" | "take" | "avoid"; proc: boolean}[];
    music_box?: {duration_ms: number; uptime: number; replay: boolean; summon_ms?: number; summon_selected?: boolean; snapshot_bonus?: number};
    down_windows: [number, number][]; expected_rows: string[]; basic_rate: number;
    snapshot_speed?: number; ally_impacts?: [number, number][]; player_events: [number, number, number[]][];
  };
  /** The dollar blend of the two branches below.  Internal: the app never shows it (it shows `boss_dps` / `normal_dps`, see lib/dpsView.ts). */
  total_dps: number;
  player_dps: number;
  boss_dps: number;
  normal_dps: number;
  /** The time weights of the two branches (absent in older answers: `derived.normal_weight` carries the normal one): both strictly between 0 and 1 = a blended fight (Breakthrough, Hero Dungeon),
   *  (1, 0) a boss fight or a PvP duel, (0, 1) a fight against normal monsters only */
  weights?: {boss: number; normal: number};
  /** Chapter Breakthrough (production engine) only: how far the character's baseline is from each goal (clear the pack = every normal monster dies, kill the boss; % of the damage the goal
   *  needs, the 20 % margin of 120 % included) and the weights derived from it.  `source` "equal" = no replay data for the stage (weights 50 / 50, `reason` says why), progress then null. */
  goals?: {normal_progress: number | null; boss_progress: number | null; normal_weight: number; boss_weight: number; source: "replay" | "equal"; margin: number; reason: string | null};
  player_boss_dps: number;
  player_normal_dps: number;
  skills: SkillResult[];
  companion: CompanionResult | null;
  engine_on: boolean;
  engine?: Record<string, unknown>;
  artifacts?: Record<string, unknown>;
  derived: Record<string, unknown>;
}

export interface FieldError {
  field: string;
  message: string;
}

/** Form state: shared fields (not per content type) + one resolved value set per visited content type. */
export interface FormState {
  classId: string;
  contentType: string;
  shared: Values;
  perContent: Record<string, Values>;
  // Artifacts tab: ONE record per artifact (all 36, keyed by artifact id): star level + 3 potential lines (shared by every content type).  Profiles saved before the
  // table (a slots LIST + `potentials`) are migrated by normalizeState (lib/artifacts.ts `normalizeArtifacts`).
  artifacts: ArtifactsState;
  // Equipped artifacts PER CONTENT TYPE (the Inputs page's "Equipped artifacts" section, like the workbook's slot rows).  Absent in profiles saved before
  // (those had one global `artifacts[key].equipped` flag per artifact): normalizeState seeds every content type from the old flags (lib/artifacts.ts `normalizeEquipped`).
  equippedArtifacts?: EquippedState;
  // Content types the user edited, most recent first (decides which sibling a first-time content type is seeded from, lib/schemaForm.ts `seedSource`); absent in older profiles
  editOrder?: string[];
  // Companions tab: level of every companion owned + boots lines already in the summoning-time input (absent in profiles saved before the tab existed:
  // normalizeState migrates the old shared companion level)
  companions?: CompanionsState;
  // cube tabs (saved with the profile; absent in profiles saved before they existed)
  cubes?: CubesState; // PotentialCubes sheet: rarity / pity / 3 lines per (slot, potential type)
  cubeTrack?: CubeTrack; // Cubes tab: which roll track(s) Calculate covers ("Potential" when absent; an unknown value is repaired on load, lib/profiles.ts)
  equipment?: EquipState; // Equipment Compare: current vs new equip
  /** LEGACY (profiles saved before the Artifacts table): per-artifact potential lines; migrated into `artifacts` by normalizeState and dropped */
  potentials?: PotentialsState;
}

/** The engine's request entry of one equipped artifact (`inputs.artifacts = [{key, star}]`). */
export interface ArtifactSlot {
  key: string; // artifact id or none label
  star: number | string | null;
}

/** One potential line of an artifact: rarity + stat ("(none)" = empty). */
export interface ArtifactLine {
  rarity: string;
  stat: string;
}

/** Equipped artifact slots per content type: content type -> `max_slots` entries, each an artifact key or "" (empty slot); an artifact appears at most once. */
export type EquippedState = Record<string, string[]>;

/** One row of the Artifacts table (the workbook's ArtifactsInput row; whether it is equipped is per content type, see `FormState.equippedArtifacts`). */
export interface ArtifactEntry {
  star: number | null; // 0..7 (the artifact's own limit: `max_star`); null = "Not Unlocked" (acts as star 0 when equipped)
  lines: ArtifactLine[]; // always 3 (line 3 only counts for Legendary artifacts; the others keep a blank one)
}
export type ArtifactsState = Record<string, ArtifactEntry>;

export interface Profile {
  id: string;
  name: string;
  savedAt: string; // ISO
  state: FormState;
}
