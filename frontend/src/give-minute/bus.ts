import { useSyncExternalStore } from "react";
import type { Gm1Project } from "../api";

/** Tiny shared state between the plan (right side) and the live preview player (left side) of "Give me 1 minute".
 *  The panel owns the data and publishes it; the player publishes the playhead and takes "show me this moment". */
export interface Gm1Seek { t: number; until?: number; play: boolean; n: number }
interface Shared { st: Gm1Project | null; time: number; playing: boolean; seek: Gm1Seek | null }

let shared: Shared = { st: null, time: 0, playing: false, seek: null };
const subs = new Set<() => void>();
const set = (patch: Partial<Shared>) => { shared = { ...shared, ...patch }; subs.forEach((f) => f()); };

export const gm1Bus = {
  setState: (st: Gm1Project | null) => set({ st }),
  setTime: (time: number, playing: boolean) => {
    if (Math.abs(time - shared.time) > 0.05 || playing !== shared.playing) set({ time, playing });
  },
  /** Jump to a moment; with `until` the player stops there (play one row). */
  seek: (t: number, play: boolean, until?: number) => set({ seek: { t, until, play, n: (shared.seek?.n ?? 0) + 1 } }),
  reset: () => set({ st: null, time: 0, playing: false, seek: null }),
};

export function useGm1Bus(): Shared {
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => shared);
}
