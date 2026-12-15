import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { gm1Bus, useGm1Bus } from "./bus";

const fine = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;
interface Drag { id: string; mode: "move" | "start" | "end"; x0: number; w: number; a0: number; b0: number; t0: number; t1: number; moved: boolean }
const clock = (t: number) => `${Math.floor(t / 60)}:${Math.floor(t % 60).toString().padStart(2, "0")}`;
const COLOR: Record<string, string> = {
  hook: "#5b3f8c", cutaway: "#4a3728", giant_behind: "#7a5cb0", blur_push: "#8d7aa8", smash: "#a8456b", stamp: "#a8456b",
  wordpop: "#b9a6d6", typewriter_low: "#c9bfae", counter: "#6c8f7a", loading: "#6c8f7a", checklist: "#6c8f7a",
};

/** The big player on the left while "Give me 1 minute" is open: the cut video WITH the layers of the current plan.
 *  It is built from short parts; after a swap or delete only the changed parts are rendered again. While a part is
 *  not up to date the player says so and shows a still of the new look when the video is paused. */
export function GiveMinutePreview({ pid }: { pid: string }) {
  const { st, seek } = useGm1Bus();
  const video = useRef<HTMLVideoElement>(null);
  const until = useRef<number | null>(null);
  const resume = useRef<{ t: number; play: boolean } | null>(null);
  const [file, setFile] = useState<string | null>(null);
  const [now, setNow] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [stillOk, setStillOk] = useState<string | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [hoverEdge, setHoverEdge] = useState<string | null>(null);
  const dragged = useRef(false);
  const pv = st?.preview ?? null;
  const plan = st?.plan ?? null;
  const dur = pv?.duration ?? 0;
  const win = pv?.windows.find((w) => now >= w.t0 && now < w.t1) ?? pv?.windows[pv.windows.length - 1];
  const row = plan?.rows.find((r) => r.status !== "deleted" && now >= r.t0 && now < r.t1);
  const outdated = !!win && !win.shown;

  // a newer joined file: take it at once when paused, when it brings the part under the playhead, or when all is done
  useEffect(() => {
    if (!pv?.file || pv.file === file) return;
    const v = video.current;
    if (file && v && !v.paused && !pv.complete && !(win && win.shown)) return;
    // keep the place (a jump that is still waiting for the last file wins over the playhead of a file that is loading)
    if (v && file && !(resume.current && v.readyState < 1)) resume.current = { t: v.currentTime, play: !v.paused };
    setFile(pv.file);
  }, [pv?.file, pv?.complete, win?.shown, file]);
  useEffect(() => { if (!pv?.file) setFile(null); }, [pv?.file]);

  // "show me this moment" from the plan rows
  useEffect(() => {
    const v = video.current;
    if (!seek || !v) return;
    until.current = seek.until ?? null;
    const go = () => {
      v.currentTime = Math.max(0, Math.min(seek.t + 0.02, (v.duration || dur) - 0.05));
      setNow(seek.t);
      if (seek.play) void v.play().catch(() => {}); else v.pause();
    };
    if (v.readyState >= 1) go(); else resume.current = { t: seek.t, play: seek.play };
  }, [seek?.n]);

  // playhead → shared (the plan highlights the row), and stop at the end of a played row
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const v = video.current;
      if (v) {
        if (until.current !== null && !v.paused && v.currentTime >= until.current - 0.03) { v.pause(); until.current = null; }
        setNow(v.currentTime);
        setPlaying(!v.paused);
        gm1Bus.setTime(v.currentTime, !v.paused);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  if (!st) return <div className="player-placeholder muted">Loading …</div>;
  if (!plan) return <div className="player-placeholder muted gm1-pv-empty">Press “Suggest a plan” on the right – then your video with the effects plays here.</div>;
  if (st.stale) return <div className="player-placeholder muted gm1-pv-empty">The cut changed after this plan was made. Press “Suggest a new plan” on the right – then the preview comes back.</div>;
  if (!pv) return <div className="player-placeholder muted gm1-pv-empty">The preview is being prepared …</div>;

  const stillUrl = win ? api.gm1Frame(pid, Math.round(now * 20) / 20, win.key) : null;
  const showStill = outdated && !playing && !!stillUrl;
  const left = pv.total - pv.done;
  const locked = st.job?.status === "running" || st.job?.status === "waiting";
  const jump = (t: number) => { until.current = null; gm1Bus.seek(Math.max(0, Math.min(dur - 0.05, t)), false); };

  return (
    <div className="gm1-pv">
      <div className="video-wrap" onClick={(e) => {
        // the still picture of a not-yet-updated part lies over the video and hides its controls: a click anywhere plays / pauses
        const v = video.current;
        if (!v || (e.target as HTMLElement).tagName === "VIDEO") return;
        until.current = null;
        if (v.paused) void v.play().catch(() => {}); else v.pause();
      }}>
        {file ? (
          <video ref={video} key="gm1-pv" src={api.gm1PreviewFile(pid, file)} controls playsInline preload="auto"
            onLoadedMetadata={(e) => {
              const r = resume.current;
              if (r) { e.currentTarget.currentTime = Math.min(r.t, e.currentTarget.duration - 0.05); if (r.play) void e.currentTarget.play().catch(() => {}); resume.current = null; }
            }} />
        ) : <div className="player-placeholder muted">Preparing the preview … the first pictures come in a few seconds.</div>}
        {showStill && <img key={stillUrl} className={`gm1-pv-still ${stillOk === stillUrl ? "on" : ""}`} src={stillUrl!} alt="" onLoad={() => setStillOk(stillUrl)} />}
        {outdated && file && (
          <div className="gm1-pv-badge">
            {playing ? "This part is not updated yet – you see it without the new effect"
              : stillOk === stillUrl ? "Still picture of the new look – the moving preview of this part is being made" : "Updating this part …"}
          </div>
        )}
      </div>
      <div className="gm1-pv-stripwrap">
      {drag?.moved && <span className="gm1-pv-tip" style={{ left: `${(((drag.t0 + drag.t1) / 2) / dur) * 100}%` }}>{fine(drag.t0)} – {fine(drag.t1)}</span>}
      <div className="gm1-pv-strip" title="Your plan: one block per row. Click to jump there. Drag a block to move it, drag its edge to change start or stop."
        onClick={(e) => {
          if (dragged.current) { dragged.current = false; return; }
          const b = e.currentTarget.getBoundingClientRect(); jump(((e.clientX - b.left) / b.width) * dur);
        }}>
        {plan.rows.map((r) => {
          const fixed = r.type === "hook" || r.status === "deleted" || locked;
          const d = drag?.id === r.id && drag.moved ? drag : null;
          const a = d ? d.t0 : r.t0, b = d ? d.t1 : r.t1;
          const edge = (e: React.PointerEvent<HTMLElement>): Drag["mode"] => {
            const box = e.currentTarget.getBoundingClientRect();
            if (box.width < 12) return "move";
            const z = Math.min(6, box.width / 3);
            return e.clientX - box.left < z ? "start" : box.right - e.clientX < z ? "end" : "move";
          };
          return (
            <i key={r.id} className={`gm1-pv-row ${r.status} ${fixed ? "fixed" : ""} ${row?.id === r.id ? "now" : ""} ${d ? "drag" : ""} ${hoverEdge === r.id && !d ? "edge" : ""}`}
              title={`${fine(r.t0)} – ${fine(r.t1)} · ${r.effect}`}
              style={{ left: `${(a / dur) * 100}%`, width: `${Math.max(0.4, ((b - a) / dur) * 100)}%`, background: COLOR[r.type] ?? "#9b8cb8" }}
              onPointerDown={fixed ? undefined : (e) => {
                if (e.button !== 0) return;
                const strip = e.currentTarget.parentElement!.getBoundingClientRect();
                e.currentTarget.setPointerCapture(e.pointerId);
                setDrag({ id: r.id, mode: edge(e), x0: e.clientX, w: strip.width, a0: r.t0, b0: r.t1, t0: r.t0, t1: r.t1, moved: false });
              }}
              onPointerMove={fixed ? undefined : (e) => {
                if (!drag || drag.id !== r.id) { setHoverEdge(edge(e) === "move" ? null : r.id); return; }
                const dx = e.clientX - drag.x0;
                if (!drag.moved && Math.abs(dx) < 4) return;
                const dt = (dx / drag.w) * dur, len = drag.b0 - drag.a0;
                let t0 = drag.a0, t1 = drag.b0;
                if (drag.mode === "move") { t0 = Math.max(0, Math.min(dur - 0.3, drag.a0 + dt)); t1 = Math.min(dur, t0 + len); }
                else if (drag.mode === "start") t0 = Math.max(0, Math.min(drag.b0 - 0.3, drag.a0 + dt));
                else t1 = Math.max(drag.a0 + 0.3, Math.min(dur, drag.b0 + dt));
                setDrag({ ...drag, t0: Math.round(t0 * 20) / 20, t1: Math.round(t1 * 20) / 20, moved: true });
              }}
              onPointerLeave={() => setHoverEdge(null)}
              onPointerUp={fixed ? undefined : () => {
                if (drag?.moved) {
                  dragged.current = true;
                  window.setTimeout(() => { dragged.current = false; }, 50);
                  // moved as a whole: her own stop keeps its length, else the stop follows the rule; an edge sets start or stop
                  gm1Bus.rowTime(r.id, drag.mode === "end" ? { end: drag.t1 }
                    : drag.mode === "start" ? { start: drag.t0, end: drag.b0 }
                      : r.end_set ? { start: drag.t0, end: drag.t1 } : { start: drag.t0 });
                }
                setDrag(null);
              }}
              onPointerCancel={() => setDrag(null)} />
          );
        })}
        {pv.windows.filter((w) => !w.shown).map((w) => (
          <i key={w.t0} className={`gm1-pv-old ${pv.now !== null && pv.windows[pv.now ?? -1] === w ? "working" : ""}`}
            style={{ left: `${(w.t0 / dur) * 100}%`, width: `${((w.t1 - w.t0) / dur) * 100}%` }} />
        ))}
        <i className="gm1-pv-head" style={{ left: `${(now / Math.max(0.1, dur)) * 100}%` }} />
      </div>
      </div>
      <div className="gm1-pv-line small">
        <span className="gm1-pv-ctl">
          <button className="gm1-pv-play" disabled={!file} title={file ? "Play / pause (Space)" : "The preview video is being prepared …"}
            onClick={() => { const v = video.current; if (!v) return; until.current = null; if (v.paused) void v.play().catch(() => {}); else v.pause(); }}>
            {playing ? "❚❚ Pause" : "▶ Play"}
          </button>
          <span className="muted">{clock(now)} / {clock(dur)}{row ? <> · <b>{row.effect}</b></> : null}{!file ? " · video is being prepared, one moment …" : ""}</span>
        </span>
        {pv.error ? <span className="gm1-check">⚠ {pv.error} <button className="link" onClick={() => void api.gm1Preview(pid, now).then(gm1Bus.setState)}>try again</button></span>
          : left > 0 ? <span className="gm1-pv-prog"><span className="vs-bar"><span style={{ width: `${Math.round((pv.done / pv.total) * 100)}%` }} /></span> Preview updating … {pv.done} of {pv.total} parts ready{st.job?.status === "running" ? " (waiting for the other job)" : ""}{pv.detail ? <span className="muted"> · {pv.detail}</span> : null}
            <span className="muted"> · You can already play the video – parts that are not ready show without effects.</span></span>
            : !pv.complete ? <span className="muted">Preview updating …</span>
              : <span className="gm1-ok">✓ Preview shows the current plan</span>}
      </div>
      <p className="small muted">Preview: your cut video with the plan's effects, small ({pv.width}×{pv.height}) and a little rougher around your hair than
        the finished video. Hatched parts of the bar are not updated yet. Drag a block on the bar to move a row, drag its edge to change start or stop. The full-size video is only rendered after your OK.</p>
    </div>
  );
}
