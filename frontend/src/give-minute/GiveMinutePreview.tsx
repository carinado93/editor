import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { gm1Bus, useGm1Bus } from "./bus";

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
    if (v && file) resume.current = { t: v.currentTime, play: !v.paused };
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
  const jump = (t: number) => { until.current = null; gm1Bus.seek(Math.max(0, Math.min(dur - 0.05, t)), false); };

  return (
    <div className="gm1-pv">
      <div className="video-wrap">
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
      <div className="gm1-pv-strip" title="Your plan: one block per row. Click to jump there."
        onClick={(e) => { const b = e.currentTarget.getBoundingClientRect(); jump(((e.clientX - b.left) / b.width) * dur); }}>
        {plan.rows.map((r) => (
          <i key={r.id} className={`gm1-pv-row ${r.status} ${row?.id === r.id ? "now" : ""}`} title={`${clock(r.t0)} · ${r.effect}`}
            style={{ left: `${(r.t0 / dur) * 100}%`, width: `${Math.max(0.4, ((r.t1 - r.t0) / dur) * 100)}%`, background: COLOR[r.type] ?? "#9b8cb8" }} />
        ))}
        {pv.windows.filter((w) => !w.shown).map((w) => (
          <i key={w.t0} className={`gm1-pv-old ${pv.now !== null && pv.windows[pv.now ?? -1] === w ? "working" : ""}`}
            style={{ left: `${(w.t0 / dur) * 100}%`, width: `${((w.t1 - w.t0) / dur) * 100}%` }} />
        ))}
        <i className="gm1-pv-head" style={{ left: `${(now / Math.max(0.1, dur)) * 100}%` }} />
      </div>
      <div className="gm1-pv-line small">
        <span className="muted">{clock(now)} / {clock(dur)}{row ? <> · <b>{row.effect}</b></> : null}</span>
        {pv.error ? <span className="gm1-check">⚠ {pv.error} <button className="link" onClick={() => void api.gm1Preview(pid, now).then(gm1Bus.setState)}>try again</button></span>
          : left > 0 ? <span className="gm1-pv-prog"><span className="vs-bar"><span style={{ width: `${Math.round((pv.done / pv.total) * 100)}%` }} /></span> Preview updating … {pv.done} of {pv.total} parts ready{st.job?.status === "running" ? " (waiting for the other job)" : ""}</span>
            : !pv.complete ? <span className="muted">Preview updating …</span>
              : <span className="gm1-ok">✓ Preview shows the current plan</span>}
      </div>
      <p className="small muted">Preview: your cut video with the plan's effects, small ({pv.width}×{pv.height}) and a little rougher around your hair than
        the finished video. Hatched parts of the bar are not updated yet. The full-size video is only rendered after your OK.</p>
    </div>
  );
}
