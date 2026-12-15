// Calls and small time-range helpers for the CapCut-style cut timeline (CutTimeline.tsx).
import { type CutView } from "./api";

export type Range = [number, number];

/** What the engine adds to a CutView for the timeline (older answers simply lack these). */
export type TimelineCutView = CutView & { can_redo?: boolean; undo_depth?: number };

export type Filmstrip =
  | { status: "working" | "missing" | "error"; message?: string }
  | { status: "ready"; step: number; count: number; cols: number; rows: number; tile_w: number; tile_h: number; v: string };

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new Error("No connection to the engine. Is the black start.bat window still open?");
  }
  if (!res.ok) {
    let msg = `Error ${res.status}`;
    try {
      const body = await res.json();
      msg = body.fehler || body.detail || msg;
    } catch { /* no JSON answer */ }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const post = (body?: unknown): RequestInit =>
  body === undefined ? { method: "POST" } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };

export const tlApi = {
  redo: (id: string) => call<CutView>(`/api/projects/${id}/cuts/redo`, post()),
  /** bring back one automatically removed part (pause, slip, filler, looking away) – one undo step */
  restoreRange: (id: string, a: number, b: number) => call<CutView>(`/api/projects/${id}/cuts/restore-range`, post({ a, b })),
  filmstrip: (id: string) => call<Filmstrip>(`/api/projects/${id}/timeline/filmstrip`),
  filmstripUrl: (id: string, v: string) => `/api/projects/${id}/timeline/filmstrip.jpg?v=${v}`,
  /** loudness peaks 0..255, `rate` values per second */
  waveform: async (id: string): Promise<{ rate: number; peaks: Uint8Array }> => {
    const r = await call<{ rate: number; count: number; peaks: string }>(`/api/projects/${id}/timeline/waveform`);
    const bin = atob(r.peaks);
    const peaks = new Uint8Array(bin.length);
    for (let k = 0; k < bin.length; k++) peaks[k] = bin.charCodeAt(k);
    return { rate: r.rate, peaks };
  },
};

// ---------- time ranges (seconds, original time) ----------
export const round3 = (t: number) => Math.round(t * 1000) / 1000;
const EPS = 0.0015;   // ranges that touch within 1.5 ms count as one

/** sorted, overlapping / touching ranges joined */
export function normalize(ranges: Range[]): Range[] {
  const out: Range[] = [];
  for (const [a, b] of [...ranges].filter(([a, b]) => b - a > 1e-6).sort((x, y) => x[0] - y[0])) {
    const last = out[out.length - 1];
    if (last && a <= last[1] + EPS) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
}

export const union = (ranges: Range[], r: Range): Range[] => normalize([...ranges, r]);

export function subtract(ranges: Range[], [c, d]: Range): Range[] {
  const out: Range[] = [];
  for (const [a, b] of ranges) {
    if (b <= c || a >= d) { out.push([a, b]); continue; }
    if (a < c - 1e-6) out.push([a, c]);
    if (b > d + 1e-6) out.push([d, b]);
  }
  return out;
}

/** 83.4567 → "1:23.457" (always with milliseconds, for exact cutting) */
export function formatMs(sec: number): string {
  const ms = Math.max(0, Math.round(sec * 1000));
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  const r = String(ms % 1000).padStart(3, "0");
  return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + `:${String(s).padStart(2, "0")}.${r}`;
}

/** "1:23.456", "83.456", "1:02:03,5" → seconds (null when it is not a time) */
export function parseTime(text: string): number | null {
  const parts = text.trim().replace(",", ".").split(":");
  if (!parts.length || parts.length > 3 || parts.some((p) => p.trim() === "" || !/^\d+(\.\d*)?$/.test(p.trim()))) return null;
  return parts.reduce((acc, p) => acc * 60 + parseFloat(p), 0);
}
