import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type CutView } from "./api";
import { formatMs, normalize, parseTime, round3, subtract, tlApi, union, type Filmstrip, type Range, type TimelineCutView } from "./timelineApi";

export { formatMs, parseTime };

const MIN_CUT = 0.02;          // shortest manual cut (same as the engine)
const MIN_PIECE = 0.05;        // shorter kept pieces are dropped by the engine
const MAX_PX_PER_SEC = 1000;   // fully zoomed in: 1 pixel = 1 millisecond
const FILM_H = 50;             // filmstrip row of a clip (px)
const WAVE_H = 26;             // waveform row under it (px)
const OVER = 300;              // drawn this far outside the visible part (px)
// ruler: [seconds between labelled ticks, small ticks in between]
const TICKS: [number, number][] = [[0.01, 5], [0.02, 2], [0.05, 5], [0.1, 5], [0.2, 2], [0.5, 5], [1, 5], [2, 2], [5, 5], [10, 5],
  [15, 3], [30, 3], [60, 6], [120, 2], [300, 5], [600, 5], [1800, 6], [3600, 6]];
const WHY: Record<string, string> = { pause: "Pause", slip: "Slip / retake", gaze: "No eye contact", filler: "Filler word", manual: "Removed by you" };

type Removed = { a: number; b: number; why: string; range?: boolean };
type Side = "L" | "R";   // left / right edge of a clip
type Piece = { kind: "keep" | "rm"; a: number; b: number; x: number; w: number; why: string; manual: boolean };
type Mode = "all" | "result";
type Drag =
  | { kind: "scrub"; x0: number; moved: boolean; piece: number }
  | { kind: "edge"; side: Side; p0: number; lo: number; hi: number; x0: number; s0: number; pps: number; moved: boolean; t: number };
export type TimelineFx = { id: string; start: number; end: number; type: string; lane: number };

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
const sum = (rs: Range[]) => rs.reduce((x, [a, b]) => x + (b - a), 0);
const isTyping = (el: EventTarget | null) => {
  const h = el as HTMLElement | null;
  return !!h && (h.tagName === "INPUT" || h.tagName === "TEXTAREA" || h.tagName === "SELECT" || h.isContentEditable);
};

// ---------- icons (thin strokes, like the CapCut toolbar) ----------
const Svg = ({ children }: { children: ReactNode }) => (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
);
const IUndo = () => <Svg><path d="M9 14 4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" /></Svg>;
const IRedo = () => <Svg><path d="m15 14 5-5-5-5" /><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" /></Svg>;
const ISplit = () => <Svg><path d="M12 3v18" /><path d="M8 7H4v10h4" /><path d="M16 7h4v10h-4" /></Svg>;
const IDelLeft = () => <Svg><path d="M13 3v18" /><path d="M17 7h3v10h-3" /><path d="m4 9 6 6M10 9l-6 6" /></Svg>;
const IDelRight = () => <Svg><path d="M11 3v18" /><path d="M7 7H4v10h3" /><path d="m14 9 6 6M20 9l-6 6" /></Svg>;
const ITrash = () => <Svg><path d="M4 7h16" /><path d="M9 7V4h6v3" /><path d="M6 7l1 13h10l1-13" /><path d="M10 11v6M14 11v6" /></Svg>;
const IRestore = () => <Svg><path d="M4 12a8 8 0 1 0 2.5-5.8" /><path d="M4 4v5h5" /></Svg>;
const IFit = () => <Svg><path d="M3 5v14M21 5v14" /><path d="M7 12h10" /><path d="m10 9-3 3 3 3M14 9l3 3-3 3" /></Svg>;

/**
 * Cut timeline under the player, built like the CapCut desktop timeline: dark panel, icon toolbar, time ruler with a
 * draggable playhead, a tall clip track (filmstrip + waveform). The video is shown as clips: split at the playhead,
 * click a clip to select it, Del removes it, Q / W remove what is left / right of the playhead, drag a clip edge to trim.
 * Two views: "All" (original time, removed parts stay visible, dimmed and hatched) and "Result" (removed parts
 * collapsed – the finished video). Everything she removes by hand is stored as the project's `time_cuts`.
 */
export function CutTimeline({ id, cuts, duration, time, fps, keep, removed: removedNow, busy, fx, fxNow, onFx, onSeek, run, onTouch, stripV }: {
  id: string; cuts: CutView; duration: number; time: number; fps: number; keep: Range[];
  /** every removed part (original time) with its reason; `range` = one of her own time cuts */
  removed: Removed[]; busy: boolean;
  fx?: TimelineFx[]; fxNow?: string; onFx?: (id: string, start: number) => void;
  onSeek: (t: number) => void; run: (fn: () => Promise<CutView>) => Promise<void>;
  onTouch?: () => void; stripV?: number;
}) {
  const view = cuts as TimelineCutView;
  const ranges = useMemo<Range[]>(() => (cuts.cutlist.time_cuts ?? []).map(([a, b]) => [a, b]), [cuts.cutlist.time_cuts]);
  const frame = 1 / (fps > 1 ? fps : 25);
  const depth = view.undo_depth ?? 0;
  // the page hands over a fresh list on every played frame; it only really changes together with the cuts
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const removed = useMemo(() => removedNow, [cuts, duration, removedNow.length]);

  const root = useRef<HTMLDivElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const drag = useRef<Drag | null>(null);
  const anchor = useRef<{ u: number; x: number } | null>(null);
  const switching = useRef(false);
  const [mode, setModeState] = useState<Mode>(() => { try { return localStorage.getItem("cct-view") === "result" ? "result" : "all"; } catch { return "all"; } });
  const [ppsWish, setPpsWish] = useState<number | null>(null);        // null = whole video fits
  const [dragPps, setDragPps] = useState<number | null>(null);        // scale stays fixed while an edge is dragged
  const [vw, setVw] = useState({ left: 0, width: 0 });
  const [splits, setSplits] = useState<number[]>([]);                 // split points (original time)
  const [splitHist, setSplitHist] = useState<{ t: number; depth: number }[]>([]);
  const [redoSplits, setRedoSplits] = useState<{ t: number; depth: number }[]>([]);
  const [sel, setSel] = useState<{ kind: "keep" | "rm"; t: number } | null>(null);   // a time inside the selected piece
  const [selEdge, setSelEdge] = useState<{ t: number; side: Side } | null>(null);
  const [draft, setDraft] = useState<{ side: Side; p0: number; t: number; done: boolean } | null>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [strip, setStrip] = useState<Extract<Filmstrip, { status: "ready" }> | null>(null);
  const [wave, setWave] = useState<{ rate: number; peaks: Uint8Array } | null>(null);

  // ---------- pictures + sound for the track (made by the engine in the background) ----------
  useEffect(() => {
    let stop = false, timer: ReturnType<typeof setTimeout> | undefined, tries = 0;
    setStrip(null);
    const poll = async () => {
      try {
        const s = await tlApi.filmstrip(id);
        if (stop) return;
        if (s.status === "ready") setStrip(s);
        else if (s.status === "working" && tries++ < 600) timer = setTimeout(poll, 1500);
      } catch { /* an extra: the timeline works without pictures */ }
    };
    void poll();
    tlApi.waveform(id).then((w) => { if (!stop) setWave(w.peaks.length ? w : null); }).catch(() => {});
    return () => { stop = true; clearTimeout(timer); };
  }, [id, stripV]);

  // ---------- the pieces of the track ----------
  // while an edge is dragged, the track already shows the new cut (the engine answers when she lets go)
  const { effKeep, effRemoved } = useMemo(() => {
    if (!draft || Math.abs(draft.t - draft.p0) < 0.0005) return { effKeep: keep, effRemoved: removed };
    const r: Range = [Math.min(draft.p0, draft.t), Math.max(draft.p0, draft.t)];
    const inward = draft.side === "L" ? draft.t > draft.p0 : draft.t < draft.p0;
    // (once the engine has answered, the same part is in `removed` already – never show it twice)
    const rest = removed.flatMap((m) => subtract([[m.a, m.b]], r).map(([a, b]) => ({ ...m, a, b })));
    if (inward) return { effKeep: subtract(keep, r), effRemoved: [...rest, { a: r[0], b: r[1], why: "manual", range: true }] };
    return { effKeep: union(keep, r), effRemoved: rest };
  }, [keep, removed, draft]);

  const width = vw.width || 600;
  const baseTotal = mode === "all" ? duration : Math.max(0.001, sum(keep));
  const fit = width / baseTotal;
  const maxPps = Math.max(fit, MAX_PX_PER_SEC);
  const pps = dragPps ?? clamp(ppsWish ?? fit, fit, maxPps);
  const total = mode === "all" ? duration : Math.max(0.001, sum(effKeep));
  const innerW = Math.max(width, total * pps);

  const pieces = useMemo<Piece[]>(() => {
    const out: Piece[] = [];
    let acc = 0;
    for (const [a, b] of effKeep) {
      const marks = [a, ...splits.filter((s) => s >= a + MIN_PIECE && s <= b - MIN_PIECE), b];
      for (let k = 0; k < marks.length - 1; k++) {
        const x = mode === "all" ? marks[k] * pps : acc * pps;
        out.push({ kind: "keep", a: marks[k], b: marks[k + 1], x, w: (marks[k + 1] - marks[k]) * pps, why: "", manual: false });
        acc += marks[k + 1] - marks[k];
      }
    }
    if (mode === "all") {
      for (const m of effRemoved) out.push({ kind: "rm", a: m.a, b: m.b, x: m.a * pps, w: (m.b - m.a) * pps, why: m.why, manual: !!m.range });
      out.sort((p, q) => p.a - q.a || p.b - q.b);
    }
    return out;
  }, [effKeep, effRemoved, splits, mode, pps]);

  /** original time → pixel on the track */
  const toX = useCallback((t: number): number => {
    if (mode === "all") return t * pps;
    let acc = 0;
    for (const [a, b] of effKeep) {
      if (t <= a) return acc * pps;
      if (t < b) return (acc + t - a) * pps;
      acc += b - a;
    }
    return acc * pps;
  }, [mode, pps, effKeep]);
  /** pixel on the track → original time (in the Result view always a moment that stays in the video) */
  const fromX = useCallback((x: number): number => {
    if (mode === "all") return round3(clamp(x / pps, 0, duration));
    let u = Math.max(0, x / pps);
    for (const [a, b] of effKeep) {
      if (u < b - a) return round3(a + u);
      u -= b - a;
    }
    return effKeep.length ? effKeep[effKeep.length - 1][1] : 0;
  }, [mode, pps, effKeep, duration]);

  // ---------- visible window ----------
  const measure = useCallback(() => {
    const el = scroll.current;
    if (el) setVw((v) => (v.left === el.scrollLeft && v.width === el.clientWidth ? v : { left: el.scrollLeft, width: el.clientWidth }));
  }, []);
  useEffect(() => {
    const el = scroll.current;
    if (!el) return;
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    el.addEventListener("scroll", measure, { passive: true });
    return () => { ro.disconnect(); el.removeEventListener("scroll", measure); };
  }, [measure]);
  const winLeft = Math.max(0, Math.floor(vw.left / OVER) * OVER - OVER);   // moves in steps: the track is not rebuilt on every scroll pixel
  const winRight = Math.min(innerW, winLeft + width + 3 * OVER);

  // ---------- zoom (keeps the anchor – playhead or mouse – at the same place on screen) ----------
  const zoomTo = useCallback((next: number | null, at?: { u: number; x: number }) => {
    const el = scroll.current;
    const target = next == null ? fit : clamp(next, fit, maxPps);
    if (el) {
      const px = toX(time) - el.scrollLeft;
      const x = at?.x ?? (px >= 0 && px <= el.clientWidth ? px : el.clientWidth / 2);
      anchor.current = { u: at?.u ?? (el.scrollLeft + x) / pps, x };
    }
    setPpsWish(target <= fit * 1.001 ? null : target);
  }, [fit, maxPps, pps, time, toX]);
  useLayoutEffect(() => {
    const el = scroll.current;
    if (el && anchor.current) {
      el.scrollLeft = Math.max(0, anchor.current.u * pps - anchor.current.x);
      anchor.current = null;
    }
    measure();
  }, [pps, measure]);
  const live = useRef({ pps, zoomTo });
  live.current = { pps, zoomTo };
  useEffect(() => {   // Ctrl + wheel zooms at the mouse, the plain wheel scrolls sideways (needs a non-passive listener)
    const el = scroll.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      const z = live.current;
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        const x = e.clientX - el.getBoundingClientRect().left;
        z.zoomTo(z.pps * (e.deltaY < 0 ? 1.25 : 0.8), { u: (el.scrollLeft + x) / z.pps, x });
      } else if (el.scrollWidth > el.clientWidth + 1) {
        const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
        const before = el.scrollLeft;
        el.scrollLeft += d;
        if (el.scrollLeft !== before) e.preventDefault();   // at the end of the track the page scrolls again
      }
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);
  // playhead stays in view while the video plays / when she jumps
  const playX = toX(time);
  const playXRef = useRef(playX);
  playXRef.current = playX;
  useEffect(() => {   // only when the time moves – zooming or scrolling away from the playhead is allowed
    const el = scroll.current, x = playXRef.current;
    if (!el || drag.current || el.scrollWidth <= el.clientWidth + 1) return;
    if (x < el.scrollLeft || x > el.scrollLeft + el.clientWidth - 8) el.scrollLeft = Math.max(0, x - el.clientWidth * 0.15);
  }, [time]);
  const setMode = (m: Mode) => {
    if (m === mode) return;
    const el = scroll.current;
    if (el) anchor.current = { u: 0, x: clamp(playX - el.scrollLeft, 40, el.clientWidth - 40) };   // filled in below
    switching.current = true;
    setModeState(m);
    try { localStorage.setItem("cct-view", m); } catch { /* private mode */ }
  };
  useLayoutEffect(() => {   // after switching the view the playhead is where it was on screen
    const el = scroll.current;
    if (el && switching.current && anchor.current) el.scrollLeft = Math.max(0, toX(time) - anchor.current.x);
    switching.current = false;
    anchor.current = null;
    measure();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);

  // ---------- selection ----------
  const edgeIdx = selEdge ? pieces.findIndex((p) => p.kind === "keep" && Math.abs((selEdge.side === "L" ? p.a : p.b) - selEdge.t) < 0.002) : -1;
  const selIdx = edgeIdx >= 0 ? edgeIdx : sel ? pieces.findIndex((p) => p.kind === sel.kind && sel.t > p.a && sel.t < p.b) : -1;
  const selPiece = selIdx >= 0 ? pieces[selIdx] : null;
  const playPiece = pieces.find((p) => p.kind === "keep" && time >= p.a - 0.0005 && time < p.b - 0.0005) ?? null;
  const say = (text: string) => { setHint(text); window.setTimeout(() => setHint((h) => (h === text ? null : h)), 3200); };

  // ---------- actions ----------
  const commit = (next: Range[]) => run(() => api.timeCuts(id, normalize(next).map(([a, b]) => [round3(a), round3(b)] as Range)));
  const split = () => {
    onTouch?.();
    const t = round3(time);
    if (!playPiece || t - playPiece.a < MIN_PIECE || playPiece.b - t < MIN_PIECE) { say("Put the white line onto a clip (not right at its edge) – then split."); return; }
    setSplits((s) => [...s, t].sort((x, y) => x - y));
    setSplitHist((h) => [...h, { t, depth }]);
    setRedoSplits([]);
    setSel(null); setSelEdge(null);
  };
  const removeRange = (a: number, b: number) => {
    if (busy || b - a < MIN_CUT) return;
    setSel(null); setSelEdge(null);
    void commit(union(ranges, [a, b]));
  };
  const deleteSelected = () => {
    if (!selPiece || selPiece.kind !== "keep") { say("Click a clip first – then delete it."); return; }
    removeRange(selPiece.a, selPiece.b);
  };
  const deleteSide = (side: Side) => {
    onTouch?.();
    const t = round3(time);
    if (!playPiece) { say("Put the white line onto a clip first."); return; }
    const [a, b] = side === "L" ? [playPiece.a, t] : [t, playPiece.b];
    if (b - a < MIN_CUT) { say(side === "L" ? "Nothing to the left of the white line in this clip." : "Nothing to the right of the white line in this clip."); return; }
    // a sliver that is too short to stay goes with it
    removeRange(side === "R" && a - playPiece.a < MIN_PIECE ? playPiece.a : a, side === "L" && playPiece.b - b < MIN_PIECE ? playPiece.b : b);
  };
  const restoreSelected = () => {
    if (busy || !selPiece || selPiece.kind !== "rm") return;
    const { a, b, manual } = selPiece;
    setSel(null);
    if (manual) void commit(subtract(ranges, [a, b]));
    else void run(() => tlApi.restoreRange(id, a, b));
  };
  /** how far the edge of a clip may go: inwards until the clip is almost gone, outwards only into her own cut */
  const edgeLimits = (p: Piece, side: Side): Range => {
    if (side === "L") return [ranges.find((r) => Math.abs(r[1] - p.a) < 0.002)?.[0] ?? p.a, p.b - MIN_PIECE];
    return [p.a + MIN_PIECE, ranges.find((r) => Math.abs(r[0] - p.b) < 0.002)?.[1] ?? p.b];
  };
  const edgeRanges = (side: Side, p0: number, t: number): Range[] | null => {
    if (Math.abs(t - p0) < 0.0005) return null;
    const inward = side === "L" ? t > p0 : t < p0;
    if (!inward) return subtract(ranges, [Math.min(p0, t), Math.max(p0, t)]);
    const grows = ranges.some((r) => Math.abs((side === "L" ? r[1] : r[0]) - p0) < 0.002);   // her cut next to it just gets longer
    const len = grows ? Math.abs(t - p0) : Math.max(MIN_CUT, Math.abs(t - p0));
    return union(ranges, side === "L" ? [p0, p0 + len] : [p0 - len, p0]);
  };
  const moveEdgeTo = (p: Piece, side: Side, t: number) => {
    const [lo, hi] = edgeLimits(p, side);
    const p0 = side === "L" ? p.a : p.b;
    const to = round3(clamp(t, lo, hi));
    const next = edgeRanges(side, p0, to);
    if (!next || busy) return;
    setDraft({ side, p0, t: to, done: true });
    setSelEdge({ t: to, side });
    onSeek(to);
    void commit(next);
  };

  // undo / redo: a split is a step too (it lives only in the timeline), everything else is a step of the engine
  const skipClearAt = useRef(-1);
  const lastDepth = useRef(depth);
  useEffect(() => {
    if (depth < lastDepth.current) setSplitHist((h) => h.map((s) => ({ ...s, depth: Math.min(s.depth, depth) })));
    else if (depth > lastDepth.current && skipClearAt.current !== depth) setRedoSplits([]);
    lastDepth.current = depth;
  }, [depth]);
  const topSplit = splitHist[splitHist.length - 1];
  const topRedo = redoSplits[redoSplits.length - 1];
  const canUndo = !!cuts.can_undo || !!topSplit;
  const canRedo = !!view.can_redo || !!topRedo;
  const undo = () => {
    if (busy) return;
    if (topSplit && (topSplit.depth >= depth || !cuts.can_undo)) {
      setSplitHist((h) => h.slice(0, -1));
      setSplits((s) => { const k = s.indexOf(topSplit.t); return k < 0 ? s : s.filter((_, j) => j !== k); });
      setRedoSplits((r) => [...r, { t: topSplit.t, depth }]);
    } else if (cuts.can_undo) void run(() => api.undo(id));
  };
  const redo = () => {
    if (busy) return;
    if (topRedo && (topRedo.depth <= depth || !view.can_redo)) {
      setRedoSplits((r) => r.slice(0, -1));
      setSplits((s) => [...s, topRedo.t].sort((x, y) => x - y));
      setSplitHist((h) => [...h, { t: topRedo.t, depth }]);
    } else if (view.can_redo) { skipClearAt.current = depth + 1; void run(() => tlApi.redo(id)); }
  };

  // the dragged edge stays where she left it until the engine has answered
  useEffect(() => { if (!busy && !drag.current && draft?.done) { setDraft(null); setDragPps(null); } }, [cuts, busy, draft]);
  // a click anywhere else (transcript, panels) drops the selection – the player may be used freely
  useEffect(() => {
    const down = (e: PointerEvent) => {
      const el = e.target as HTMLElement | null;
      if (!el || root.current?.contains(el) || el.closest(".video-wrap")) return;
      setSel(null); setSelEdge(null);
    };
    document.addEventListener("pointerdown", down, true);
    return () => document.removeEventListener("pointerdown", down, true);
  }, []);

  // ---------- pointer: scrub, select, trim ----------
  const xAt = (clientX: number) => clientX - inner.current!.getBoundingClientRect().left;
  const down = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = e.target as HTMLElement;
    if (e.button !== 0 || el.closest("button")) return;
    onTouch?.();
    const edge = el.closest<HTMLElement>("[data-edge]");
    const pieceEl = el.closest<HTMLElement>("[data-piece]");
    const k = pieceEl ? Number(pieceEl.dataset.piece) : -1;
    if (edge && pieces[k] && !busy) {
      const side = edge.dataset.edge as Side, p = pieces[k];
      const [lo, hi] = edgeLimits(p, side);
      const p0 = side === "L" ? p.a : p.b;
      drag.current = { kind: "edge", side, p0, lo, hi, x0: e.clientX, s0: scroll.current!.scrollLeft, pps, moved: false, t: p0 };
      setSel({ kind: "keep", t: (p.a + p.b) / 2 });
      setSelEdge({ t: p0, side });
      onSeek(p0);
    } else {
      drag.current = { kind: "scrub", x0: e.clientX, moved: false, piece: el.closest("[data-ruler],[data-head]") ? -2 : k };
      if (selPiece && selEdge) setSel({ kind: "keep", t: (selPiece.a + selPiece.b) / 2 });
      setSelEdge(null);   // moving the white line ends the fine-tuning of an edge (the arrow keys step the video again)
      if (!el.closest("[data-head]")) onSeek(fromX(xAt(e.clientX)));
    }
    inner.current!.setPointerCapture(e.pointerId);
  };
  const move = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    const sc = scroll.current!, box = sc.getBoundingClientRect();
    if (Math.abs(e.clientX - d.x0) >= 3) d.moved = true;
    if (!d.moved) return;
    if (e.clientX > box.right - 24) sc.scrollLeft += 14;          // near the border the track moves along
    else if (e.clientX < box.left + 24) sc.scrollLeft -= 14;
    if (d.kind === "scrub") { onSeek(fromX(xAt(e.clientX))); return; }
    // in the Result view the start of a clip stays where it is while it gets shorter (the rest moves up, like in CapCut)
    const dx = e.clientX - d.x0 + (mode === "all" || d.side === "R" ? sc.scrollLeft - d.s0 : 0);
    const t = round3(clamp(d.p0 + dx / d.pps, d.lo, d.hi));
    if (t === d.t) return;
    d.t = t;
    setDragPps(d.pps);
    setDraft({ side: d.side, p0: d.p0, t, done: false });
    setSelEdge({ t, side: d.side });
    onSeek(d.side === "R" ? Math.max(0, t - frame) : t);   // the big video shows the frame at the edge (the last one that stays)
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.kind === "scrub") {
      if (d.moved || d.piece === -2) return;
      const p = pieces[d.piece];
      setSelEdge(null);
      setSel(p ? { kind: p.kind, t: (p.a + p.b) / 2 } : null);
      return;
    }
    const next = d.moved ? edgeRanges(d.side, d.p0, d.t) : null;
    if (!next) { setDraft(null); setDragPps(null); return; }
    setDraft({ side: d.side, p0: d.p0, t: d.t, done: true });
    void commit(next);
  };

  // ---------- keyboard (only when she is not typing somewhere) ----------
  const stepped = useRef({ t: 0, at: 0 });
  const keys = useRef<(e: KeyboardEvent) => void>(() => {});
  keys.current = (e) => {
    if (isTyping(e.target) || e.altKey) return;
    const ctrl = e.ctrlKey || e.metaKey, key = e.key.toLowerCase();
    const take = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (ctrl && key === "b") { take(); split(); }
    else if (ctrl && ((key === "z" && e.shiftKey) || key === "y")) { take(); redo(); }
    else if (ctrl && key === "z") { take(); undo(); }
    else if (ctrl) return;
    else if (key === "q") { take(); deleteSide("L"); }
    else if (key === "w") { take(); deleteSide("R"); }
    else if ((key === "delete" || key === "backspace") && selPiece?.kind === "keep") { take(); deleteSelected(); }
    else if (key === "enter" && selPiece?.kind === "rm") { take(); restoreSelected(); }
    else if (key === "arrowleft" || key === "arrowright") {
      take();
      const step = (key === "arrowleft" ? -1 : 1) * frame * (e.shiftKey ? 10 : 1);
      if (edgeIdx >= 0 && selEdge) moveEdgeTo(pieces[edgeIdx], selEdge.side, selEdge.t + step);
      else {   // quick presses in a row count from the last step, not from the frame the player has reached so far
        const base = performance.now() - stepped.current.at < 500 ? stepped.current.t : time;
        stepped.current = { t: clamp(base + step, 0, duration), at: performance.now() };
        onSeek(stepped.current.t);
      }
    } else if (key === "escape" && (sel || selEdge)) { setSel(null); setSelEdge(null); }
  };
  useEffect(() => {
    const on = (e: KeyboardEvent) => keys.current(e);
    window.addEventListener("keydown", on, true);
    return () => window.removeEventListener("keydown", on, true);
  }, []);

  // ---------- waveform (one canvas over the visible part) ----------
  const canvasW = Math.max(1, Math.ceil(winRight - winLeft));
  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(canvasW * dpr);
    c.height = Math.round(WAVE_H * dpr);
    const g = c.getContext("2d");
    if (!g) return;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, canvasW, WAVE_H);
    if (!wave) return;
    const { rate, peaks } = wave;
    for (const p of pieces) {
      if (p.x + p.w < winLeft || p.x > winRight) continue;
      g.fillStyle = p.kind === "keep" ? "#bfa8ee" : "rgba(255,255,255,.3)";
      const x1 = Math.min(Math.round(p.x + p.w), winRight);
      for (let x = Math.max(Math.round(p.x), winLeft); x < x1; x++) {
        const t0 = p.a + (x - p.x) / pps;
        const i0 = Math.max(0, Math.floor(t0 * rate)), i1 = Math.min(peaks.length, Math.max(i0 + 1, Math.ceil((t0 + 1 / pps) * rate)));
        let m = 0;
        for (let i = i0; i < i1; i++) if (peaks[i] > m) m = peaks[i];
        const h = Math.max(1, (m / 255) * (WAVE_H - 5));
        g.fillRect(x - winLeft, WAVE_H - 2 - h, 1, h);
      }
    }
  }, [wave, pieces, winLeft, winRight, canvasW, pps]);

  // ---------- ruler: finer ticks the further she zooms in ----------
  const ticks = useMemo(() => {
    const [step, div] = TICKS.find(([s]) => s * pps >= 68) ?? TICKS[TICKS.length - 1];
    const minor = step / div;
    const out: { t: number; major: boolean }[] = [];
    for (let k = Math.max(0, Math.floor(winLeft / pps / minor) - 1); k * minor <= Math.min(total, winRight / pps + minor); k++) {
      const t = Math.round(k * minor * 1000) / 1000;
      out.push({ t, major: Math.abs(t / step - Math.round(t / step)) < 1e-6 });
    }
    return { step, list: out };
  }, [pps, winLeft, winRight, total]);
  const label = (t: number) => (ticks.step >= 1 ? formatMs(t).slice(0, -4) : ticks.step >= 0.1 ? formatMs(t).slice(0, -2) : formatMs(t));

  // ---------- the track (rebuilt only when something on it changes, not on every played frame) ----------
  const track = useMemo(() => {
    const tw = strip ? (strip.tile_w * FILM_H) / strip.tile_h : 0;
    const film = (p: Piece) => {
      if (!strip || p.w < 2) return null;
      const j0 = Math.max(0, Math.floor((winLeft - p.x) / tw)), j1 = Math.min(Math.ceil(p.w / tw), Math.ceil((winRight - p.x) / tw));
      const tiles = [];
      for (let j = j0; j < j1; j++) {
        const idx = clamp(Math.floor((p.a + (j * tw) / pps) / strip.step + 1e-6), 0, strip.count - 1);
        tiles.push(<i key={j} style={{ left: j * tw, width: tw + 0.5, backgroundPosition: `${-(idx % strip.cols) * tw}px ${-Math.floor(idx / strip.cols) * FILM_H}px` }} />);
      }
      return tiles;
    };
    return pieces.map((p, k) => {
      if (p.x + p.w < winLeft || p.x > winRight) return null;
      const on = k === selIdx;
      if (p.kind === "rm") {
        return (
          <div key={`r${k}:${p.a}`} data-piece={k} className={`cct-clip gone ${on ? "sel" : ""}`} style={{ left: p.x, width: Math.max(2, p.w) }}
            title={`${WHY[p.why] ?? "Removed"} · ${(p.b - p.a).toFixed(2)} s – not in your video. Click it to bring it back.`}>
            <div className="cct-film">{film(p)}</div>
            <i className={`cct-tint rm-${p.why}`} />
            <i className={`cct-hatch rm-${p.why}`} />
            {p.w >= 64 && <span className="cct-label">{WHY[p.why] ?? "Removed"}</span>}
          </div>
        );
      }
      const prev = pieces[k - 1], next = pieces[k + 1];
      // next to a wide removed part the edge can also be grabbed from just outside the clip
      const outL = prev?.kind === "rm" && p.a - prev.b < 0.002 && prev.w >= 30, outR = next?.kind === "rm" && next.a - p.b < 0.002 && next.w >= 30;
      const grip = Math.min(10, p.w / 3);
      return (
        <div key={`k${k}:${p.a}`} data-piece={k} className={`cct-clip keep ${on ? "sel" : ""}`} style={{ left: p.x, width: Math.max(1, p.w) }}>
          <div className="cct-film">{film(p)}</div>
          {p.w >= 70 && <span className="cct-label">{(p.b - p.a).toFixed(p.b - p.a < 10 ? 2 : 1)} s</span>}
          {p.w >= 16 && (
            <>
              <i data-edge="L" style={{ width: grip + (outL ? 5 : 0) }} className={`cct-edge l ${outL ? "out" : ""} ${on && selEdge?.side === "L" && edgeIdx === k ? "on" : ""}`} title="Drag to trim the start of this clip" />
              <i data-edge="R" style={{ width: grip + (outR ? 5 : 0) }} className={`cct-edge r ${outR ? "out" : ""} ${on && selEdge?.side === "R" && edgeIdx === k ? "on" : ""}`} title="Drag to trim the end of this clip" />
            </>
          )}
        </div>
      );
    });
  }, [pieces, winLeft, winRight, strip, selIdx, edgeIdx, selEdge?.side, pps]);
  const spriteVars = useMemo(() => {
    if (!strip) return {};
    const tw = (strip.tile_w * FILM_H) / strip.tile_h;
    return { "--cct-sprite": `url(${tlApi.filmstripUrl(id, strip.v)})`, "--cct-size": `${strip.cols * tw}px ${strip.rows * FILM_H}px` } as React.CSSProperties;
  }, [strip, id]);

  const lanes = Math.max(0, ...(fx ?? []).map((o) => o.lane + 1));
  const zoomSlider = maxPps > fit * 1.001 ? Math.round((Math.log(pps / fit) / Math.log(maxPps / fit)) * 100) : 0;
  const outTime = mode === "all" ? time : playX / pps;
  const dragging = draft && !draft.done ? draft : null;
  const removedShown = removed.length;

  return (
    <div className="cct" ref={root} data-view={mode}>
      <div className="cct-bar">
        <div className="cct-tools">
          <button className="cct-btn" disabled={!canUndo || busy} onClick={undo} title="Undo (Ctrl+Z)" aria-label="Undo"><IUndo /></button>
          <button className="cct-btn" disabled={!canRedo || busy} onClick={redo} title="Redo (Ctrl+Shift+Z)" aria-label="Redo"><IRedo /></button>
          <i className="cct-sep" />
          <button className="cct-btn" disabled={busy} onClick={split} title="Split the clip at the white line (Ctrl+B)" aria-label="Split"><ISplit /></button>
          <button className="cct-btn" disabled={busy} onClick={() => deleteSide("L")} title="Delete everything left of the white line in this clip (Q)" aria-label="Delete left"><IDelLeft /></button>
          <button className="cct-btn" disabled={busy} onClick={() => deleteSide("R")} title="Delete everything right of the white line in this clip (W)" aria-label="Delete right"><IDelRight /></button>
          <button className="cct-btn" disabled={busy || selPiece?.kind !== "keep"} onClick={deleteSelected} title="Delete the selected clip (Del)" aria-label="Delete"><ITrash /></button>
        </div>
        <span className="cct-now" title={mode === "all" ? "Position in your recording / its length" : "Position in the finished video / its length"}>
          <strong>{formatMs(outTime)}</strong> / {formatMs(total)}
        </span>
        <div className="cct-right">
          <span className="cct-seg" role="group" aria-label="What the timeline shows">
            <button className={mode === "all" ? "on" : ""} aria-pressed={mode === "all"} onClick={() => setMode("all")}
              title="All: your whole recording. Removed parts stay visible (dimmed, striped) – click one to bring it back.">All</button>
            <button className={mode === "result" ? "on" : ""} aria-pressed={mode === "result"} onClick={() => setMode("result")}
              title="Result: only what stays – the finished video, removed parts closed up.">Result</button>
          </span>
          <span className="cct-zoom" title="Zoom the timeline (also: Ctrl + mouse wheel)">
            <button className="cct-btn sm" aria-label="Zoom out" title="Zoom out" disabled={pps <= fit * 1.001} onClick={() => zoomTo(pps / 2)}>−</button>
            <input type="range" min={0} max={100} value={zoomSlider} aria-label="Timeline zoom"
              onChange={(e) => zoomTo(fit * Math.pow(maxPps / fit, Number(e.target.value) / 100))} />
            <button className="cct-btn sm" aria-label="Zoom in" title="Zoom in" disabled={pps >= maxPps * 0.999} onClick={() => zoomTo(pps * 2)}>+</button>
            <button className="cct-btn" aria-label="Fit" title="Show the whole video" disabled={pps <= fit * 1.001} onClick={() => zoomTo(null)}><IFit /></button>
          </span>
        </div>
      </div>

      <div className="cct-scroll" ref={scroll}>
        <div className="cct-inner" ref={inner} data-pps={pps} style={{ width: innerW }}
          onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
          <div className="cct-ruler" data-ruler="1" title="Click or drag: move the white line">
            {ticks.list.map(({ t, major }) => (
              <span key={t} className={major ? "tick major" : "tick"} style={{ left: t * pps }}>{major && <i>{label(t)}</i>}</span>
            ))}
          </div>
          <div className="cct-track" style={{ height: FILM_H + WAVE_H, ...spriteVars }}>
            {track}
            <canvas ref={canvas} className="cct-wave" style={{ left: winLeft, width: canvasW, height: WAVE_H }} />
            {selPiece?.kind === "rm" && (
              <button className="cct-pop" disabled={busy} style={{ left: clamp(selPiece.x + selPiece.w / 2, vw.left + 70, vw.left + width - 70) }}
                onClick={restoreSelected} title="Put this part back into your video (Enter)">
                <IRestore /> Bring back
              </button>
            )}
          </div>
          {!!fx?.length && (
            <div className="cct-fx" title="Your effects – click one to edit it" style={{ height: 6 + 14 * lanes }}>
              {fx.map((o) => {
                const x0 = toX(o.start), x1 = toX(o.end);
                return (
                  <button key={o.id} className={`cct-fx-block ${o.id === fxNow ? "now" : ""}`} title={`${o.type} · ${formatMs(o.start).slice(0, -4)}`}
                    style={{ left: x0, width: Math.max(6, x1 - x0), top: 3 + 14 * o.lane }} onClick={() => onFx?.(o.id, o.start)} />
                );
              })}
            </div>
          )}
          {dragging && (
            <span className="cct-tip" style={{ left: clamp(toX(dragging.t), vw.left + 72, Math.max(vw.left + 72, vw.left + width - 72)) }}>
              {formatMs(dragging.t)}
              <em>{dragging.t >= dragging.p0 ? "+" : "−"}{Math.abs(dragging.t - dragging.p0).toFixed(3)} s</em>
            </span>
          )}
          <div className="cct-playhead" data-head="1" style={{ transform: `translateX(${playX}px)` }} title="Drag the white line"><i /></div>
        </div>
      </div>

      <div className="cct-info">
        {hint ? (
          <span className="cct-hint">{hint}</span>
        ) : edgeIdx >= 0 && selEdge ? (
          <>
            <span>{selEdge.side === "L" ? "Clip starts at" : "Clip ends at"}</span>
            <EdgeTime value={selEdge.t} disabled={busy} onChange={(t) => moveEdgeTo(pieces[edgeIdx], selEdge.side, t)} />
            <span className="cct-dim"><kbd>←</kbd> <kbd>→</kbd> move it one frame · <kbd>Esc</kbd> done</span>
          </>
        ) : selPiece?.kind === "rm" ? (
          <>
            <i className={`rm-dot rm-${selPiece.why}`} />
            <span><strong>{WHY[selPiece.why] ?? "Removed"}</strong> · {(selPiece.b - selPiece.a).toFixed(2)} s · {selPiece.manual ? "cut out by you" : "removed automatically"}</span>
            <button className="cct-link" disabled={busy} onClick={restoreSelected}>↺ Bring back (Enter)</button>
          </>
        ) : selPiece ? (
          <>
            <span><strong>Clip</strong> {formatMs(selPiece.a)} – {formatMs(selPiece.b)} · {(selPiece.b - selPiece.a).toFixed(2)} s</span>
            <span className="cct-dim"><kbd>Del</kbd> removes it · drag its edges to trim</span>
          </>
        ) : (
          <span className="cct-dim">
            Click = select · <kbd>Ctrl</kbd>+<kbd>B</kbd> = split · drag an edge = trim
            {mode === "all" && removedShown > 0 ? " · striped = removed, click to bring it back" : ""}
          </span>
        )}
      </div>
    </div>
  );
}

/** Exact time of the selected clip edge (m:ss.mmm) – type a time and press Enter. */
function EdgeTime({ value, disabled, onChange }: { value: number; disabled: boolean; onChange: (t: number) => void }) {
  const [text, setText] = useState(formatMs(value));
  useEffect(() => setText(formatMs(value)), [value]);
  const apply = () => {
    const t = parseTime(text);
    if (t == null || Math.abs(t - value) < 0.0005) setText(formatMs(value));
    else onChange(t);
  };
  return (
    <input className="cct-time" value={text} disabled={disabled} aria-label="Exact time of this clip edge (minutes:seconds.milliseconds)" spellCheck={false}
      onChange={(e) => setText(e.target.value)} onBlur={apply}
      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); apply(); (e.target as HTMLInputElement).blur(); } else if (e.key === "Escape") setText(formatMs(value)); }} />
  );
}
