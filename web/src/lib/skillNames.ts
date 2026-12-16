import players from "./playerCasts.json";
import companions from "./companionCasts.json";

/** Names of the cast table's skills, by class (the player's kit) and companion (the scored rotation lists ids). */
export interface Named {
  id: number;
  name: string;
}
export const kits: Record<string, Named[]> = players;
export const allies: Record<string, Named[]> = companions;
