import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { type CutView } from "./api";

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

const MIN_CUT = 0.02;          // shortest manual cut (same as the engine)
const MAX_PX_PER_SEC = 1000;   // fully zoomed in: 1 pixel = 1 millisecond
// ruler: [seconds between labelled ticks, small ticks in between]
const TICKS: [number, number][] = [[0.01, 5], [0.02, 2], [0.05, 5], [0.1, 5], [0.2, 2], [0.5, 5], [1, 5], [2, 2], [5, 5], [10, 5],
  [15, 3], [30, 3], [60, 6], [120, 2], [300, 5], [600, 5], [1800, 6], [3600, 6]];

type Range = [number, number];
type Drag =
  | { kind: "select"; x0: number; t0: number; moved: boolean }
  | { kind: "edge"; target: "sel" | number; edge: 0 | 1; off: number };   // off: where inside the handle she grabbed it

/**
 * Cut timeline under the player (CapCut-style): removed parts in colour, zoom down to milliseconds with a time ruler,
 * mark a part by dragging (or split at the playhead and click the piece) and cut it out, adjust a cut with its handles,
 * exact fields / ±10 ms / ±1 frame buttons, restore, undo. Manual cuts are the project's `time_cuts`.
 */
export function CutTimeline({ cuts, duration, time, fps, keep, removed, busy, canUndo, onSeek, onCommit, onUndo, onTouch, children }: {
  cuts: CutView; duration: number; time: number; fps: number; keep: Range[];
  removed: { a: number; b: number; why: string }[]; busy: boolean; canUndo: boolean;
  onSeek: (t: number) => void; onCommit: (ranges: Range[]) => void; onUndo: () => void;
  onTouch?: () => void; children?: ReactNode;
}) {
  const ranges = useMemo<Range[]>(() => (cuts.cutlist.time_cuts ?? []).map(([a, b]) => [a, b]), [cuts.cutlist.time_cuts]);
  const frame = 1 / (fps > 1 ? fps : 25);
  const scroll = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const anchor = useRef<{ t: number; x: number } | null>(null);
  const [zoom, setZoom] = useState(1);
  const [view, setView] = useState({ left: 0, width: 0 });
  const [sel, setSel] = useState<Range | null>(null);            // marked part, not cut yet
  const [splits, setSplits] = useState<number[]>([]);            // split marks at the playhead
  const [activeAt, setActiveAt] = useState<number | null>(null); // a time inside the manual cut being adjusted
  const [draft, setDraft] = useState<{ k: number; r: Range } | null>(null);   // cut while its handle is dragged

  const active = activeAt == null ? -1 : ranges.findIndex(([a, b]) => activeAt >= a - 1e-6 && activeAt <= b + 1e-6);
  const maxZoom = Math.max(1, (MAX_PX_PER_SEC * duration) / Math.max(200, view.width || 600));
  const pxPerSec = ((view.width || 600) * zoom) / duration;

  // ---------- visible window (for the ruler) ----------
  const measure = useCallback(() => {
    const el = scroll.current;
    if (el) setView((v) => (v.left === el.scrollLeft && v.width === el.clientWidth ? v : { left: el.scrollLeft, width: el.clientWidth }));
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

  // ---------- zoom (keeps the anchor – playhead or mouse – at the same place on screen) ----------
  const zoomTo = useCallback((z: number, at?: { t: number; x: number }) => {
    const el = scroll.current;
    const next = Math.max(1, Math.min(maxZoom, z));
    if (el) {
      const w = el.clientWidth;
      const playX = (time / duration) * w * zoom - el.scrollLeft;
      anchor.current = at ?? { t: time, x: playX >= 0 && playX <= w ? playX : w / 2 };
    }
    setZoom(next);
  }, [maxZoom, time, duration, zoom]);
  useLayoutEffect(() => {
    const el = scroll.current;
    if (el && anchor.current) {
      el.scrollLeft = Math.max(0, (anchor.current.t / duration) * el.clientWidth * zoom - anchor.current.x);
      anchor.current = null;
    }
    measure();
  }, [zoom, duration, measure]);
  const zoomRef = useRef({ zoom, zoomTo, duration });
  zoomRef.current = { zoom, zoomTo, duration };
  useEffect(() => {   // Ctrl + mouse wheel zooms at the mouse position (needs a non-passive listener)
    const el = scroll.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const z = zoomRef.current;
      const x = e.clientX - el.getBoundingClientRect().left;
      const t = ((el.scrollLeft + x) / (el.clientWidth * z.zoom)) * z.duration;
      z.zoomTo(z.zoom * (e.deltaY < 0 ? 1.25 : 0.8), { t, x });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);
  // playhead stays in view while the video plays / when she jumps
  useEffect(() => {
    const el = scroll.current;
    if (!el || drag.current || zoom <= 1) return;
    const x = (time / duration) * el.clientWidth * zoom;
    if (x < el.scrollLeft || x > el.scrollLeft + el.clientWidth - 8) el.scrollLeft = Math.max(0, x - el.clientWidth * 0.15);
  }, [time, zoom, duration]);

  // ---------- pointer → time (exact also when zoomed and scrolled) ----------
  const timeAt = (clientX: number): number => {
    const rect = inner.current!.getBoundingClientRect();
    const t = ((clientX - rect.left) / rect.width) * duration;
    return Math.round(Math.max(0, Math.min(duration, t)) * 1000) / 1000;
  };
  const clampEdge = (r: Range, edge: 0 | 1, t: number): Range =>
    edge === 0 ? [Math.max(0, Math.min(t, r[1] - MIN_CUT)), r[1]] : [r[0], Math.min(duration, Math.max(t, r[0] + MIN_CUT))];
  const round = (r: Range): Range => [Math.round(r[0] * 1000) / 1000, Math.round(r[1] * 1000) / 1000];

  const commit = (next: Range[], keepActive: number | null) => {
    setActiveAt(keepActive);
    onCommit(next.map(round));
  };
  const cutOut = (r: Range) => {
    if (r[1] - r[0] < MIN_CUT) return;
    setSel(null);
    setSplits((s) => s.filter((x) => x < r[0] - 1e-3 || x > r[1] + 1e-3));
    commit([...ranges, r], (r[0] + r[1]) / 2);
  };
  const changeCut = (k: number, r: Range) => commit(ranges.map((x, j) => (j === k ? r : x)), (r[0] + r[1]) / 2);
  const restore = (k: number) => commit(ranges.filter((_, j) => j !== k), null);

  const down = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    onTouch?.();
    drag.current = { kind: "select", x0: e.clientX, t0: timeAt(e.clientX), moved: false };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const edgeDown = (target: "sel" | number, edge: 0 | 1) => (e: React.PointerEvent<HTMLElement>) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    onTouch?.();
    const r = target === "sel" ? sel : ranges[target];
    drag.current = { kind: "edge", target, edge, off: r ? timeAt(e.clientX) - r[edge] : 0 };
    if (typeof target === "number") { setActiveAt((ranges[target][0] + ranges[target][1]) / 2); setSel(null); }
    inner.current?.querySelector<HTMLElement>(".ctl-track")?.setPointerCapture(e.pointerId);
  };
  const move = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    const t = d.kind === "edge" ? Math.round((timeAt(e.clientX) - d.off) * 1000) / 1000 : timeAt(e.clientX);
    if (d.kind === "select") {
      if (!d.moved && Math.abs(e.clientX - d.x0) < 4) return;
      d.moved = true;
      setActiveAt(null);
      setSel([Math.min(d.t0, t), Math.max(d.t0, t)]);
    } else if (d.target === "sel") {
      setSel((s) => (s ? clampEdge(s, d.edge, t) : s));
      onSeek(t);
    } else {
      const base = draft?.k === d.target ? draft.r : ranges[d.target];
      const r = clampEdge(base, d.edge, t);
      setDraft({ k: d.target, r });
      onSeek(r[d.edge]);   // the big video shows the frame at the edge
    }
  };
  const up = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.kind === "select") {
      const t = timeAt(e.clientX);
      if (!d.moved) {   // a click: jump there; between split marks it also marks that piece
        onSeek(t);
        setSel(null);
        const marks = [0, duration, ...splits, ...ranges.flat()].sort((x, y) => x - y);
        const a = Math.max(...marks.filter((m) => m <= t)), b = Math.min(...marks.filter((m) => m > t));
        const inCut = ranges.some(([x, y]) => t >= x && t <= y);
        if (!inCut && Number.isFinite(b) && (splits.includes(a) || splits.includes(b)) && b - a >= MIN_CUT) setSel([a, b]);
        setActiveAt(null);
      } else {
        setSel((s) => (s && s[1] - s[0] >= MIN_CUT ? s : null));
        onSeek(Math.min(d.t0, t));
      }
    } else if (typeof d.target === "number" && draft) {
      const r = draft.r;   // the draft stays visible until the engine has answered
      if (r[0] !== ranges[d.target][0] || r[1] !== ranges[d.target][1]) changeCut(d.target, r);
      else setDraft(null);
    }
  };

  useEffect(() => { if (!drag.current) setDraft(null); }, [ranges, busy]);

  // Del cuts the marked part out, Esc drops the mark
  const keyState = useRef({ sel, cutOut });
  keyState.current = { sel, cutOut };
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const s = keyState.current;
      if (!s.sel) return;
      if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); e.stopImmediatePropagation(); s.cutOut(s.sel); }
      else if (e.key === "Escape") setSel(null);
    };
    window.addEventListener("keydown", on, true);
    return () => window.removeEventListener("keydown", on, true);
  }, []);

  // ---------- ruler: finer ticks the further she zooms in ----------
  const ticks = useMemo(() => {
    const [step, div] = TICKS.find(([s]) => s * pxPerSec >= 68) ?? TICKS[TICKS.length - 1];
    const minor = step / div;
    const t0 = (view.left / pxPerSec), t1 = ((view.left + (view.width || 600)) / pxPerSec);
    const out: { t: number; major: boolean }[] = [];
    for (let k = Math.max(0, Math.floor(t0 / minor) - 1); k * minor <= Math.min(duration, t1 + minor); k++) {
      const t = Math.round(k * minor * 1000) / 1000;
      const major = Math.abs(t / step - Math.round(t / step)) < 1e-6;
      out.push({ t, major });
    }
    return { step, list: out };
  }, [pxPerSec, view.left, view.width, duration]);
  const label = (t: number) => (ticks.step >= 1 ? formatMs(t).slice(0, -4) : ticks.step >= 0.1 ? formatMs(t).slice(0, -2) : formatMs(t));

  const pct = (t: number) => `${(t / duration) * 100}%`;
  const shown = (k: number): Range => (draft?.k === k ? draft.r : ranges[k]);
  const target: { r: Range; kind: "sel" | "cut" } | null = sel ? { r: sel, kind: "sel" } : active >= 0 ? { r: shown(active), kind: "cut" } : null;
  const setEdge = (edge: 0 | 1, t: number) => {
    if (!target) return;
    const r = clampEdge(target.r, edge, Math.round(t * 1000) / 1000);
    onSeek(r[edge]);
    if (target.kind === "sel") setSel(r);
    else changeCut(active, r);
  };
  const zoomSlider = maxZoom > 1 ? Math.round((Math.log(zoom) / Math.log(maxZoom)) * 100) : 0;

  return (
    <div className="ctl">
      <div className="ctl-bar small">
        <button className="btn ghost small-btn" disabled={busy} title="Split at the playhead – then click the piece you want to remove"
          onClick={() => { onTouch?.(); setSplits((s) => (s.some((x) => Math.abs(x - time) < 0.005) ? s : [...s, Math.round(time * 1000) / 1000].sort((x, y) => x - y))); }}>
          ✂ Split here
        </button>
        {!!splits.length && <button className="link" title="Remove the split marks (nothing is cut by a mark alone)" onClick={() => { setSplits([]); setSel(null); }}>clear marks</button>}
        <span className="ctl-step">
          <button className="btn ghost small-btn" title="One frame back" onClick={() => onSeek(Math.max(0, time - frame))}>◀</button>
          <span className="ctl-now" title="Playhead position">{formatMs(time)}</span>
          <button className="btn ghost small-btn" title="One frame forward" onClick={() => onSeek(Math.min(duration, time + frame))}>▶</button>
        </span>
        <button className="btn ghost small-btn" disabled={!canUndo || busy} onClick={onUndo} title="Undo the last step (Ctrl+Z)">↶ Undo</button>
        <span className="ctl-zoom" title="Zoom the timeline (also: Ctrl + mouse wheel)">
          <button className="btn ghost small-btn" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => zoomTo(zoom / 2)}>−</button>
          <input type="range" min={0} max={100} value={zoomSlider} aria-label="Timeline zoom"
            onChange={(e) => zoomTo(Math.pow(maxZoom, Number(e.target.value) / 100))} />
          <button className="btn ghost small-btn" aria-label="Zoom in" disabled={zoom >= maxZoom} onClick={() => zoomTo(zoom * 2)}>+</button>
          <button className="link" disabled={zoom <= 1} onClick={() => zoomTo(1)}>fit</button>
          <span className="muted ctl-scale">{pxPerSec >= 100 ? `1 px = ${(1000 / pxPerSec).toFixed(pxPerSec >= 500 ? 1 : 0)} ms` : `${zoom < 10 ? zoom.toFixed(1) : Math.round(zoom)}×`}</span>
        </span>
      </div>
      <div className="ctl-scroll" ref={scroll}>
        <div className="ctl-inner" ref={inner} style={{ width: `${zoom * 100}%` }}>
          <div className="ctl-ruler" aria-hidden="true">
            {ticks.list.map(({ t, major }) => (
              <span key={t} className={major ? "tick major" : "tick"} style={{ left: pct(t) }}>{major && <i>{label(t)}</i>}</span>
            ))}
          </div>
          <div className="timeline ctl-track" title="Click = jump there · drag = mark a part to cut out"
            onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
            {keep.map(([a, b], k) => (
              <span key={k} className="keep" style={{ left: pct(a), width: pct(b - a) }} />
            ))}
            {removed.map((r, k) => (
              <span key={`r${k}`} className={`rm rm-${r.why}`} style={{ left: pct(r.a), width: `max(2px, ${((r.b - r.a) / duration) * 100}%)` }} />
            ))}
            {ranges.map((_, k) => {
              const [a, b] = shown(k);
              return (
                <span key={`c${k}`} className={`tcut ${k === active ? "on" : ""}`} data-cut={k} style={{ left: pct(a), width: `max(3px, ${((b - a) / duration) * 100}%)` }}
                  title={`Cut out by you: ${formatMs(a)} – ${formatMs(b)} · click to adjust, drag the edges`}
                  onPointerDown={(e) => { e.stopPropagation(); onTouch?.(); setSel(null); setActiveAt((a + b) / 2); onSeek(a); }}>
                  <i className="handle l" onPointerDown={edgeDown(k, 0)} title="Drag: start of the cut" />
                  <i className="handle r" onPointerDown={edgeDown(k, 1)} title="Drag: end of the cut" />
                </span>
              );
            })}
            {splits.map((t) => <span key={`s${t}`} className="split" style={{ left: pct(t) }} />)}
            {sel && (
              <span className="tsel" style={{ left: pct(sel[0]), width: `max(3px, ${((sel[1] - sel[0]) / duration) * 100}%)` }}>
                <i className="handle l" onPointerDown={edgeDown("sel", 0)} />
                <i className="handle r" onPointerDown={edgeDown("sel", 1)} />
              </span>
            )}
            <span className="playhead" style={{ left: pct(time) }} />
          </div>
          {children}
        </div>
      </div>
      <div className="ctl-detail small">
        {target ? (
          <>
            <strong>{target.kind === "sel" ? "Marked part" : "Your cut"}</strong>
            <EdgeField label="Start" value={target.r[0]} frame={frame} disabled={busy} onChange={(t) => setEdge(0, t)} />
            <EdgeField label="End" value={target.r[1]} frame={frame} disabled={busy} onChange={(t) => setEdge(1, t)} />
            <span className="muted">{(target.r[1] - target.r[0]).toFixed(3)} s</span>
            {target.kind === "sel" ? (
              <>
                <button className="btn small-btn" disabled={busy} title="Remove this part from the video (Del)" onClick={() => cutOut(target.r)}>✂ Cut this part out</button>
                <button className="link" onClick={() => setSel(null)}>cancel</button>
              </>
            ) : (
              <>
                <button className="btn ghost small-btn" disabled={busy} title="Bring this part back into the video" onClick={() => restore(active)}>↺ Restore this part</button>
                <button className="link" onClick={() => setActiveAt(null)}>done</button>
              </>
            )}
          </>
        ) : (
          <span className="muted">
            ✂ Cut it yourself: <strong>drag</strong> over the timeline to mark a part, or press <strong>Split here</strong> twice and click the piece – then “Cut this part out”.
            Click one of your cuts to adjust or restore it. Zoom in for exact cuts.
          </span>
        )}
      </div>
    </div>
  );
}

/** One edge of a cut: exact time field (m:ss.mmm) and small steps (±10 ms, ±1 frame). */
function EdgeField({ label, value, frame, disabled, onChange }: {
  label: string; value: number; frame: number; disabled: boolean; onChange: (t: number) => void;
}) {
  const [text, setText] = useState(formatMs(value));
  useEffect(() => setText(formatMs(value)), [value]);
  const apply = () => {
    const t = parseTime(text);
    if (t == null || Math.abs(t - value) < 0.0005) setText(formatMs(value));
    else onChange(t);
  };
  return (
    <span className="ctl-edge">
      <span className="muted">{label}</span>
      <button className="nudge" disabled={disabled} title="One frame earlier" onClick={() => onChange(value - frame)}>−1f</button>
      <button className="nudge" disabled={disabled} title="10 milliseconds earlier" onClick={() => onChange(value - 0.01)}>−10ms</button>
      <input value={text} disabled={disabled} aria-label={`${label} of the cut (minutes:seconds.milliseconds)`} spellCheck={false}
        onChange={(e) => setText(e.target.value)} onBlur={apply}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); apply(); } else if (e.key === "Escape") setText(formatMs(value)); }} />
      <button className="nudge" disabled={disabled} title="10 milliseconds later" onClick={() => onChange(value + 0.01)}>+10ms</button>
      <button className="nudge" disabled={disabled} title="One frame later" onClick={() => onChange(value + frame)}>+1f</button>
    </span>
  );
}
