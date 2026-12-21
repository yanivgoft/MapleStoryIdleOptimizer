import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { useDebounced } from "../hooks";
import type { SensPart } from "./sensitivity";
import { SENS_PARTS } from "./sensitivity";
import { SensitivityLoader, type Fetcher, type LoaderState } from "./sensitivityLoader";
import { appPool, characterInputs, type PoolStore } from "./poolStore";

export type { SensStatus } from "./sensitivityLoader";
export const SENS_DEBOUNCE_MS = 600; // one call costs ~0.5 s on the server

const apiFetcher: Fetcher = (classId, inputs, parts, signal) => api.sensitivityStream(classId, inputs, parts, signal);

/**
 * Stat values for the current inputs.  Requests only while `active` (the tab is visible), debounced by 600 ms, aborts the in-flight request when the inputs /
 * class / wanted parts change or the tab is left, and asks the server only for the `wanted` parts that are not loaded yet for these inputs (stats first, the
 * rest when asked; see `SensitivityLoader`).  The previous result stays available (`stale`) while a new one loads.  The answer is a stream (rows as the server finishes
 * them): `result` holds the COMPLETE parts, `inFlight` the rows of the parts still being calculated and `status.progress` how far the stream is.
 */
export function useSensitivity(opts: { classId: string | null; inputs: Record<string, unknown> | null; active: boolean; wanted: SensPart[]; debounceMs?: number; fetcher?: Fetcher; pool?: PoolStore | null }) {
  const { classId, inputs, active, wanted, debounceMs = SENS_DEBOUNCE_MS, fetcher = apiFetcher, pool = appPool } = opts;
  const inputsKey = inputs ? JSON.stringify(inputs) : "";
  const key = useDebounced(inputsKey, debounceMs);
  const [state, setState] = useState<LoaderState | null>(null);
  const loader = useRef<SensitivityLoader | null>(null);
  if (loader.current === null) loader.current = new SensitivityLoader(fetcher, setState, pool);
  const [attempt, setAttempt] = useState(0);
  const wantedKey = SENS_PARTS.filter((p) => wanted.includes(p)).join(",");

  useEffect(() => {
    // (no cleanup that cancels: a newer request supersedes an older one inside the loader, but a change of the wanted parts alone must not throw a running stream away)
    loader.current!.sync(active, classId, key, wantedKey ? (wantedKey.split(",") as SensPart[]) : []);
  }, [active, classId, key, wantedKey, attempt]);
  useEffect(() => {
    const l = loader.current!;
    return () => l.cancel();
  }, []);

  const s = state ?? loader.current.state;
  const result = s.loaded && s.loaded.classId === classId ? s.loaded.result : null;
  const inFlight = s.inFlight && s.inFlight.classId === classId ? s.inFlight : null;
  const stale = !!s.loaded && s.loaded.key !== inputsKey;
  const pending = inputsKey !== key; // typing: the request waits for the inputs to settle
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { result, inFlight, status: { ...s.status, unsupported: classId !== null && s.unsupportedFor === classId }, stale, pending, retry };
}

/**
 * The character's stat rows, for the tabs that price things on them on the server (Equipment compare, Artifact potentials): the same streamed request and progress as the Stat values page
 * (`status.progress`), served from the shared store / the server's pool when the rows exist.  `ready` = the tab may send its own request now (the rows are in, or the stream failed: that request
 * then reports the error itself, or answers 501 for a class without stat values).
 */
export function usePooledStats(opts: { classId: string | null; inputs: Record<string, unknown> | null; active: boolean; fetcher?: Fetcher; pool?: PoolStore | null; debounceMs?: number }) {
  const { classId, inputs, active, fetcher, pool, debounceMs } = opts;
  const wanted = useMemo<SensPart[]>(() => ["stats"], []);
  const own = useMemo(() => (inputs ? characterInputs(inputs) : null), [inputs]);
  const s = useSensitivity({ classId, inputs: own, active, wanted, fetcher, pool, debounceMs: debounceMs ?? POOLED_STATS_DEBOUNCE_MS });
  return { ready: statsReady(active, s), loading: s.status.loading && !!s.status.progress, progress: s.status.progress ?? null };
}

export const POOLED_STATS_DEBOUNCE_MS = 100; // (the inputs are settled when a tab is opened: the 600 ms of typing is not needed)

/** May the tab send its own request?  Its tab is not shown (nothing to wait for), the character's stat rows are in for exactly these inputs, or the stream failed / the class has none (that request
 *  then reports the problem itself). */
export function statsReady(active: boolean, s: { result: { stats?: unknown } | null; stale: boolean; pending: boolean; status: { error: string | null; unsupported: boolean } }): boolean {
  return !active || (s.result?.stats !== undefined && !s.stale && !s.pending) || !!s.status.error || s.status.unsupported;
}
