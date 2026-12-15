import timedEffects from "./timedEffects.json";
import type { Timing } from "./mana";

export interface Action extends Timing {
  group: number;
  cost: number;
  basic: boolean;
}
interface Budget {
  capacity: number;
  initial: number;
  restore: number;
  interval: number;
}
interface Cast {
  id: number;
  start: number;
  release: number;
  ready: number;
  events: number[];
  remaining: number;
  interrupted?: boolean;
}

export function cooldown(ms: number, ratio: number, seconds: number) {
  const reduced = Math.trunc(ms * (1000 - Math.trunc(ratio * 10)) / 1000);
  if (reduced <= 4000) return reduced;
  const flat = Math.round(seconds * 1000);
  const full = Math.min(flat, Math.max(0, reduced - 7000));
  return Math.max(4000, reduced - full - Math.trunc((flat - full) / 2));
}

// Times in milliseconds. Activation registers cooldown. The animation occupies only its own actor.
// When short of MP, try the next ready action and retry after a recovery tick or cooldown.
// SkillTriggerFlagExtension.CanCancelUsingSkillExt checks the incoming action.
const cancelUsing = new Set([41040, 51040, 61040, 92030, 112020, 122040]);
export function canInterrupt(id: number, manual: boolean) {
  return cancelUsing.has(id) || (manual && id === 164030);
}

interface ManualUse { at: number; action: Action }

export function simulate(actions: Action[], end: number, speed: number, budget?: Budget, start = 0, manual?: ManualUse) {
  const casts: Cast[] = [];
  const ready = new Map<number, number>();
  let mana = budget ? Math.min(budget.initial, budget.capacity) : Infinity;
  const interval = Math.max(1, budget?.interval ?? Infinity);
  let tick = budget && budget.restore > 0 ? interval : Infinity;
  let shortage: { time: number; id: number; missing: number } | undefined;
  let spent = 0;
  const scale = 1 + Math.max(0, Math.min(150, speed)) / 100;
  const ordered = [...actions].sort((a, b) => Number(a.basic) - Number(b.basic));
  let time = start;
  let pending = manual && manual.at >= start && canInterrupt(manual.action.id, true) ? manual : undefined;
  let manualUsed = false;
  while (time < end && (ordered.length || pending)) {
    if (budget && tick <= time) {
      const ticks = Math.floor((time - tick) / interval) + 1;
      mana = Math.min(budget.capacity, mana + budget.restore * ticks);
      tick += interval * ticks;
    }
    const previous = casts.at(-1);
    const request = pending?.at === time ? pending.action : undefined;
    if (request) pending = undefined;
    const availableManual = request && mana >= request.cost && (ready.get(request.group) ?? 0) <= time;
    if (previous && previous.release > time) {
      if (!availableManual) {
        time = previous.release;
        continue;
      }
      previous.interrupted = true;
      previous.release = time;
      previous.events = previous.events.filter(t => t < time);
    }
    if (availableManual) manualUsed = true;
    let next = Math.min(tick, pending?.at ?? Infinity);
    const action = availableManual ? request : ordered.find(a => {
      const at = ready.get(a.group) ?? 0;
      if (at > time) {
        next = Math.min(next, at);
        return false;
      }
      if (mana >= a.cost) return true;
      shortage ??= { time, id: a.id, missing: a.cost - mana };
      return false;
    });
    if (!action) {
      time = next;
      continue;
    }
    const release = time + Math.max(1, Math.round(action.duration / scale));
    const available = time + action.cd;
    ready.set(action.group, available);
    spent += action.cost;
    mana -= action.cost;
    casts.push({
      id: action.id, start: time, release, ready: available, remaining: mana,
      events: action.events.map(t => time + Math.round(t / scale)).filter(t => t < end),
    });
    time = Math.min(release, pending?.at ?? Infinity);
  }
  return { casts, spent, shortage, manualUsed };
}

// The preview and scored rotation read the same duration and speed values.
const speedBuffs = new Map(Object.entries(timedEffects).flatMap(([id, effect]) =>
  "AttackSpeed" in effect ? [[Number(id), effect.AttackSpeed] as const] : []));

export function summonSpeed(base: number, casts: Pick<Cast, "id" | "events">[], at: number, buffDurationPct: number) {
  let speed = base;
  for (const [id, [bonus, duration]] of speedBuffs) {
    const active = casts.some(c => c.id === id && c.events.some(t =>
      t <= at && at < t + Math.round(duration * (1 + buffDurationPct / 100))));
    if (active) speed += (150 - speed) * bonus / 150;
  }
  return speed;
}
