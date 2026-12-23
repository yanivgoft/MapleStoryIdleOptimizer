// Test-only: a compute result of the fixtures seen as each kind of fight (the fixtures are Chapter Boss results: a boss fight).  Only what decides which DPS figures
// count changes (the time weights and the monster type); the numbers stay the fixture's own.
import type { ComputeResult } from "../types";
import type { DpsKind } from "../lib/dpsView";

export const KINDS: DpsKind[] = ["boss", "blended", "pack", "duel"];

/** The weights the engine reports for each kind (engine/common/content.py: a blended fight counts the normal monsters 60 % at the default emphasis). */
const NORMAL_WEIGHT: Record<DpsKind, number> = { boss: 0, blended: 0.6, pack: 1, duel: 0 };
const MONSTER: Record<DpsKind, string> = { boss: "boss", blended: "breakthrough", pack: "normal", duel: "pvp" };

export function asKind(result: ComputeResult, kind: DpsKind, normal = NORMAL_WEIGHT[kind]): ComputeResult {
  return {
    ...result,
    weights: { boss: 1 - normal, normal },
    derived: { ...result.derived, monster_type: MONSTER[kind], normal_weight: normal },
  };
}
