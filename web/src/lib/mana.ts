import factors from "./mpFactors.json";
import players from "./playerCasts.json";
import companions from "./companionCasts.json";

export interface Timing {
  id: number;
  name: string;
  events: number[];
  duration: number;
  cd: number;
  unlock: number;
}
export interface Skill extends Timing {
  mp: number;
  fixed: boolean;
  levelId: number;
  group: number;
  job: number;
  basic: boolean;
  optional: boolean;
}

export const kits: Record<string, Skill[]> = players;
export const allies: Record<string, Timing[]> = companions;

export function cost(skill: Skill, level: number, percent = 0, flat = 0, override?: number): number {
  const index = Math.max(1, Math.min(1000, Math.trunc(level))) - 1;
  const scaled = skill.fixed ? skill.mp : Math.trunc(skill.mp * factors[index] / 1000);
  const base = override ?? scaled;
  if (skill.basic) return base;
  return Math.max(0, Math.trunc(base * (1000 + Math.trunc(percent * 10)) / 1000) + Math.trunc(flat));
}

export function effectiveLevel(skill: Skill, learned: Record<number, number>, inputs: Record<string, unknown>) {
  const tier = ["", "1st", "2nd", "3rd", "4th"][skill.job];
  return (learned[skill.levelId] ?? 1) + Number(inputs.skill_lvl_all ?? 0)
    + Number(inputs["skill_lvl_" + tier] ?? 0);
}
