import { useEffect, useState } from "react";
import { api, type Gm1Project, type Gm1Row } from "../api";
import { gm1Bus, useGm1Bus } from "./bus";
import { TimeRange, parseTime } from "../TimeRange";

const SOUND: [string, string, string][] = [
  ["none", "No sound added", "Your original sound stays exactly as it is."],
  ["music", "Music only", "A second file with quiet music under your voice."],
  ["music_sfx", "Music + sounds", "A second file with music and a few sounds on the big moments."],
];
const time = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;

/** "Give me 1 minute" inside a project (Effects tab): plan → test stills → your OK → render.
 *  The video is the project's cut video, the words are the project's transcript. */
export function GiveMinutePanel({ pid, cutKey, onClose }: { pid: string; cutKey: string; onClose: () => void }) {
  const sid = pid;
  const [st, setSt0] = useState<Gm1Project | null>(null);
  const setSt = (v: Gm1Project) => { setSt0(v); gm1Bus.setState(v); };       // the player on the left sees the same data
  const bus = useGm1Bus();
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [zoom, setZoom] = useState<string | null>(null);
  const running = !!st?.job && (st.job.status === "waiting" || st.job.status === "running");

  // cutKey changes with every cut in the Cut tab → ask again whether the plan still fits
  useEffect(() => { api.gm1Get(sid).then(setSt).catch((e) => setErr(e.message)); }, [sid, cutKey]);
  const pv = st?.preview ?? null;
  const pvBusy = !!pv && !pv.complete && !pv.error;
  useEffect(() => {
    if (!running && !pvBusy) return;
    const t = setInterval(() => api.gm1Get(sid).then(setSt).catch(() => {}), running ? 1200 : 900);
    return () => clearInterval(t);
  }, [sid, running, pvBusy]);
  // opening the panel (or coming back after a restart of the app): make sure the preview is being made
  useEffect(() => {
    if (pv && !pv.complete && !pv.working && !pv.error && !running) void api.gm1Preview(sid).then(setSt).catch(() => {});
  }, [sid, !!pv, pv?.complete, pv?.working, running]);
  useEffect(() => () => gm1Bus.reset(), []);
  // her own start / stop of a row (typed, "← now", nudged, or dragged on the strip under the player)
  const rowTime = (rid: string, body: { start?: number; end?: number; snap?: boolean }) => {
    setErr(null);
    api.gm1RowTime(sid, rid, body).then((v) => {
      setSt(v);
      const r = v.plan?.rows.find((x) => x.id === rid);
      if (r) gm1Bus.seek(body.end !== undefined && body.start === undefined ? r.still_t : Math.min(r.still_t, r.t0 + 0.6), false);
    }).catch((e) => setErr((e as Error).message));
  };
  useEffect(() => { gm1Bus.onRowTime(rowTime); return () => gm1Bus.onRowTime(null); });

  if (!st) return <section className="card gm1"><button className="link" onClick={onClose}>← Back to the effects</button><p className="small">{err ?? "Loading …"}</p></section>;
  const act = async (fn: () => Promise<Gm1Project>) => {
    setErr(null);
    try { setSt(await fn()); } catch (e) { setErr((e as Error).message); }
  };
  const plan = st.plan;
  const src = st.source;
  const stale = st.stale;
  const locked = running || stale;
  const live = plan?.rows.filter((r) => r.status !== "deleted") ?? [];
  const openRows = live.filter((r) => r.status === "proposed").length;
  const file = (name: string, download = false) => api.gm1File(sid, name, download);

  return (
    <div className="vs-page gm1">
      <section className="card">
        <div className="letter-head">
          <button title="Back to the normal effects of this project" className="link" onClick={onClose}>← Back to the effects</button>
          <h3 style={{ margin: 0 }}>Give me 1 minute</h3>
        </div>
        {err && <div className="banner error small">⚠ {err}</div>}
        {err && <div className="gm1-toast" role="alert">⚠ {err} <button className="link" onClick={() => setErr(null)}>OK</button></div>}
        <JobBar job={st.job} running={running} onCancel={() => act(() => api.gm1Cancel(sid))} />
        {running && <div className="gm1-job-float"><JobBar job={st.job} running onCancel={() => act(() => api.gm1Cancel(sid))} /></div>}
        {src.ready ? (
          <p className="small">
            <b>Video:</b> this project with your cuts – {src.duration!.toFixed(1)} s
            {src.cuts ? <> ({src.cuts} cut{src.cuts === 1 ? "" : "s"}, original {src.original_duration!.toFixed(1)} s)</> : " (no cuts)"} · {src.width}×{src.height}.{" "}
            <b>Words:</b> from this project's transcript, without the words you struck out.
          </p>
        ) : <div className="banner error small">⚠ {src.reason}</div>}
        {src.ready && src.too_long && <p className="small gm1-check">⚠ This mode is made for videos of about 1 minute (up to 3 minutes). Please cut the video shorter first.</p>}
        <details className="small gm1-combine" open={!plan || (src.other_effects ?? 0) > 0}>
          <summary>What is in this video – and what is not</summary>
          <p><b>In it:</b> {st.combined.join("; ")}, plus the Give-me-1-minute effects.</p>
          <p><b>Not in it:</b> {st.not_combined.join(" · ")}. The giant words behind you need the clean picture, so this mode
            works on your cut video without anything else on top.
            {(src.other_effects ?? 0) > 0 && <b> This project has {src.other_effects} other effect{src.other_effects === 1 ? "" : "s"} switched on – {src.other_effects === 1 ? "it stays" : "they stay"} in the normal render (Render tab) and {src.other_effects === 1 ? "is" : "are"} not in this video.</b>}
          </p>
          <p className="muted">Your original video is only read, never changed. No colour grading.</p>
        </details>
      </section>

      <section className="card">
        <h3>1 · Effect plan – watch it on the left</h3>
        <div className="row-buttons">
          <button className="btn" disabled={running || !src.ready || !!src.too_long}
            title="The app reads your words and suggests an effect for every sentence"
            onClick={() => { if (!plan || confirm("Make a new plan? Your changes to the current plan are replaced.")) void act(() => api.gm1Job(sid, "plan")); }}>
            {plan ? "Suggest a new plan" : "Suggest a plan"}
          </button>
          {plan && openRows > 0 && <button className="btn ghost" disabled={locked} onClick={() => act(() => api.gm1AcceptAll(sid))}>Accept all {openRows} open rows</button>}
        </div>
        {!plan && <p className="small muted">{src.ready ? "The first time this takes a few minutes: the app prepares your cut video and looks where your face is." : "The project is not ready yet."}</p>}
        {plan && stale && (
          <div className="banner error small gm1-stale">
            ⚠ You changed the cut after this plan was made{st.based_on ? ` (the plan is for a ${st.based_on.duration.toFixed(1)} s video with ${st.based_on.cuts} cut${st.based_on.cuts === 1 ? "" : "s"})` : ""}.
            Words and times no longer fit. Press “Suggest a new plan” – stills and render are locked until then.
          </div>
        )}
        {plan && (
          <>
            {plan.source === "claude" ? (
              <div className="banner small">
                This plan was written by Claude from your words, using your two approved videos as examples. Word times come from this project's transcript.
              </div>
            ) : (
              <div className="banner small gm1-warn gm1-llm">
                <b>Claude was not used for this plan.</b>{" "}
                {plan.llm?.reason
                  ? <>Reason: {plan.llm.reason}{plan.llm.attempts > 1 ? ` (tried ${plan.llm.attempts} times)` : ""}</>
                  : plan.llm?.code === "off" ? "It was switched off for this plan." : "The reason was not recorded (this plan is from an older version of the app)."}
                {" "}So the built-in rules made it – it is simpler, please check every row.
                <div className="row-buttons" style={{ marginTop: 6 }}>
                  {(plan.llm?.code === "auth" || plan.llm?.code === "no_key" || plan.llm?.code === "permission") &&
                    <a className="btn small-btn" href="#/einstellungen">Open Settings (Claude key)</a>}
                  {plan.llm?.code === "billing" &&
                    <a className="btn small-btn" href="https://console.anthropic.com/settings/billing" target="_blank" rel="noreferrer">Top up on console.anthropic.com</a>}
                  <button className="btn ghost small-btn" disabled={running || stale && !src.ready}
                    title="Makes a new plan and asks Claude again. Your changes to the current plan are replaced."
                    onClick={() => { if (confirm("Ask Claude again? Your changes to the current plan are replaced.")) void act(() => api.gm1Job(sid, "plan")); }}>
                    Try again with Claude
                  </button>
                </div>
              </div>
            )}
            {plan.notes.filter((n) => !n.startsWith("This plan was made by the built-in rules")).map((n, i) => <p key={i} className="small muted">ℹ {n}</p>)}
            {plan.checks.map((n, i) => <p key={i} className="small gm1-check">⚠ {n}</p>)}
            <TimerLine t={plan.timer} now={bus.time} busy={locked} onSet={(body) => void act(async () => {
              const v = await api.gm1Timer(sid, body);
              if (v.plan?.timer.t0 != null) gm1Bus.seek(v.plan.timer.t0 + 0.4, false);
              return v;
            })} />
            <div className="gm1-table-wrap">
              <table className="gm1-table">
                <thead><tr><th>Start – stop</th><th>You say</th><th>Effect</th><th>Text on screen</th><th>Why</th><th /></tr></thead>
                <tbody>
                  {plan.rows.map((r) => (
                    <PlanRow key={r.id} r={r} open={open === r.id} busy={locked} menu={plan.menu}
                      now={!stale && r.status !== "deleted" && bus.time >= r.t0 && bus.time < r.t1}
                      onPlay={stale ? undefined : () => gm1Bus.seek(r.t0, true, r.t1)}
                      time={bus.time} onTime={(body) => rowTime(r.id, body)}
                      onOpen={() => setOpen(open === r.id ? null : r.id)}
                      onLook={(body) => void act(async () => {
                        const v = await api.gm1RowLook(sid, r.id, body);
                        const nr = v.plan?.rows.find((x) => x.id === r.id);
                        if (nr) gm1Bus.seek(nr.still_t, false);
                        return v;
                      })}
                      onText={(text) => void act(async () => {
                        const v = await api.gm1RowText(sid, r.id, text);
                        const nr = v.plan?.rows.find((x) => x.id === r.id);
                        if (nr) gm1Bus.seek(nr.still_t, false);
                        return v;
                      })}
                      onAct={(action, type, variant) => {
                        setOpen(null);
                        void act(async () => {
                          const v = await api.gm1Row(sid, r.id, action, type, variant);
                          // show this row at once: a still of the new look now, the moving part as soon as it is ready
                          const nr = v.plan?.rows.find((x) => x.id === r.id);
                          if (nr && action !== "accept") gm1Bus.seek(action === "delete" ? nr.t0 + 0.3 : nr.still_t, false);
                          return v;
                        });
                      }} />
                  ))}
                </tbody>
              </table>
            </div>
            <div className="vs-inline small" style={{ marginTop: 10 }}>
              <input style={{ flex: "1 1 320px" }} value={note} placeholder='Anything to remember next time? e.g. "text gone too fast", "too many sounds"'
                onChange={(e) => setNote(e.target.value)} />
              <button className="btn ghost small-btn" disabled={!note.trim()} onClick={() => { void act(() => api.gm1Note(sid, note)); setNote(""); }}>Remember this</button>
            </div>
            <p className="small muted">What you swap, delete or write here is remembered and used for your next videos.</p>
          </>
        )}
      </section>

      {plan && (
        <section className="card">
          <h3>2 · Your OK and the full video</h3>
          <p className="small muted">Watch the preview on the left (▶ on a row plays just that row). When you like it, tick the box –
            only then the full-size video is rendered.</p>
          <b className="small">Sound</b>
          <div className="gm1-sound">
            {SOUND.map(([k, label, hint]) => (
              <label key={k} className={`chip ${st.sound === k ? "on" : ""}`} title={hint}>
                <input type="radio" name="gm1-sound" hidden checked={st.sound === k} disabled={running} onChange={() => act(() => api.gm1Sound(sid, k))} />
                {label}
              </label>
            ))}
          </div>
          <p className="small muted">{SOUND.find((x) => x[0] === st.sound)?.[2]} The first file always keeps your original sound.</p>
          <label className="check-line small" style={{ display: "flex", gap: 8, alignItems: "center", margin: "10px 0" }}>
            <input type="checkbox" checked={st.approved} disabled={locked || !(st.stills || pv?.complete)} onChange={(e) => act(() => api.gm1Approve(sid, e.target.checked))} />
            I have watched the preview – render the full video like this.
          </label>
          <div className="row-buttons">
            <button className="btn" disabled={locked || !st.approved} onClick={() => act(() => api.gm1Job(sid, "render"))}
              title={st.approved ? "Render the full video in the original size" : "Only possible after your OK"}>⬆ Render the full video</button>
            {!st.approved && <span className="small muted">{st.stills || pv?.complete ? "Tick the box above first." : "The preview on the left is still being made – one moment."}</span>}
          </div>
          {(st.job?.kind === "render" || st.job?.kind === "extras") && <JobBar job={st.job} running={running} onCancel={() => act(() => api.gm1Cancel(sid))} />}
          <details className="small gm1-stills-opt" open={!!st.stills}>
            <summary>Optional: 12 test stills, sharper than the preview (exact edges around your hair)</summary>
          <div className="row-buttons">
            <button className="btn" disabled={locked} title="12 pictures from the video with the effects, one at every change"
              onClick={() => act(() => api.gm1Job(sid, "stills"))}>{st.stills ? "Make the test stills again" : "Make test stills"}</button>
          </div>
          {!st.stills && <p className="small muted">Not needed for your OK. Useful when you want to check a giant word behind you very exactly.</p>}
          {st.stills && (
            <>
              <p className="small muted">Check: nothing over your face, nothing cut off, nothing behind the timer. Click a picture to see it bigger.</p>
              <div className="gm1-stills">
                {st.stills.frames.map((f) => (
                  <figure key={f.file} onClick={() => setZoom(f.file)}>
                    <img src={file(f.file)} alt={`Still at ${time(f.t)}`} loading="lazy" />
                    <figcaption>{time(f.t)}</figcaption>
                  </figure>
                ))}
              </div>
              <p className="small"><a className="link" href={file(st.stills.tile, true)} download>⬇ All stills as one picture</a></p>
              {st.stills.missing_masks > 0 && <p className="small gm1-check">⚠ For {st.stills.missing_masks} picture(s) you could not be cut out – the giant word is in front there.</p>}
            </>
          )}
          </details>
          {st.result && (
            <div className="gm1-result">
              <video controls preload="metadata" src={file(st.result.video)} />
              <div className="small">
                <p><a className="btn" href={file(st.result.video, true)} download>⬇ Download video (original sound)</a></p>
                {st.result.sound && <p><a className="btn ghost" href={file(st.result.sound.file, true)} download>
                  ⬇ Download version with {st.result.sound.mode === "music" ? "music" : `music + ${st.result.sound.sounds} sounds`}</a></p>}
                <ul className="gm1-checks">
                  {st.result.checks.map((c) => <li key={c.name}>{c.ok ? "✓" : "⚠"} {c.name}: {c.value}</li>)}
                </ul>
              </div>
            </div>
          )}
        </section>
      )}

      {plan && (
        <section className="card">
          <h3>3 · Thumbnail, title and description</h3>
          <div className="row-buttons">
            <label className="btn ghost small-btn">{st.photo ? `Photo: ${st.photo.name} – replace` : "Upload your own photo for the thumbnail"}
              <input type="file" accept="image/*" hidden disabled={running}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void act(() => api.gm1Photo(sid, f)); e.target.value = ""; }} />
            </label>
            <button className="btn" disabled={locked} onClick={() => act(() => api.gm1Job(sid, "extras"))}>{st.extras ? "Make them again" : "Make thumbnail and texts"}</button>
          </div>
          <p className="small muted">Without a photo the app takes a picture from this video. Only your own pictures are used.</p>
          {st.extras && (
            <div className="gm1-result">
              <div>
                <img src={`${file(st.extras.thumbnail)}&v=${st.extras.made}`} alt="Thumbnail" />
                <p className="small"><a className="link" href={file(st.extras.thumbnail, true)} download>⬇ Download thumbnail (1920×1080, {Math.round(st.extras.thumb.bytes / 1024)} KB)</a></p>
              </div>
              <div className="small">
                {st.extras.warnings.map((w, i) => <p key={i} className="gm1-check">ℹ {w}</p>)}
                <b>Title ideas</b>
                <ol>{st.extras.titles.map((t) => <li key={t}>{t}</li>)}</ol>
                <b>Description</b>
                <p style={{ whiteSpace: "pre-wrap" }}>{st.extras.description}</p>
                <b>Hashtags</b>
                <p>{st.extras.hashtags.join(" ")}</p>
                <b>YouTube tags</b>
                <p>{st.extras.tags.join(", ")}</p>
              </div>
            </div>
          )}
        </section>
      )}

      {zoom && (
        <div className="gm1-zoom" onClick={() => setZoom(null)} role="dialog" aria-label="Still, bigger">
          <img src={file(zoom)} alt="Still, bigger" />
        </div>
      )}
    </div>
  );
}

/** Progress of the running job (plan / stills / full video): bar, per cent, time so far and about how long still. */
function JobBar({ job, running, onCancel }: { job: Gm1Project["job"] | undefined; running: boolean; onCancel: () => void }) {
  const [t0, setT0] = useState<{ at: number; p: number } | null>(null);
  const [, tick] = useState(0);
  const key = running ? `${job?.kind}` : "";
  useEffect(() => { setT0(running ? { at: Date.now(), p: job?.progress ?? 0 } : null); }, [key]);
  useEffect(() => { if (!running) return; const i = setInterval(() => tick((n) => n + 1), 1000); return () => clearInterval(i); }, [running]);
  if (!job?.status || job.status === "done") return null;
  const pct = Math.round((job.progress ?? 0) * 100);
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const sec = t0 ? (Date.now() - t0.at) / 1000 : 0;
  const gained = t0 ? (job.progress ?? 0) - t0.p : 0;
  const left = gained > 0.02 && sec > 8 ? (sec / gained) * (1 - (job.progress ?? 0)) : null;
  return (
    <div className="gm1-job small" role="status">
      {running && <div className="vs-bar big"><span style={{ width: `${Math.max(2, pct)}%` }} /></div>}
      <span className={job.status === "error" ? "banner error" : ""}>
        {job.error ?? <>{running && <span className="gm1-spin" aria-hidden />}<b>{job.status === "waiting" ? "Waiting to start …" : job.message}</b>{running ? ` ${pct} %` : ""}
          {running && <span className="muted"> · running for {mmss(sec)}{left !== null ? ` · about ${mmss(left)} left` : ""}</span>}</>}
      </span>
      {running && <button className="link" onClick={onCancel}> Cancel</button>}
    </div>
  );
}

type Look = { scale?: number; dx?: number; dy?: number; reset?: boolean; piece?: string };

/** Size − / + and the four arrows – for a whole row or one piece of it. */
function LookLine({ label, adj, busy, reset, onLook }: { label: string; adj: { scale: number; dx: number; dy: number }; busy: boolean; reset: boolean; onLook: (b: Look) => void }) {
  return (
    <div className="gm1-look small">
      <span className="gm1-look-what" title={label}>{label}</span>
      <span className="muted">Size</span>
      <button className="gm1-step" disabled={busy || adj.scale <= 0.4} aria-label="Smaller" title="Smaller" onClick={() => onLook({ scale: Math.round((adj.scale - 0.1) * 10) / 10 })}>−</button>
      <b className="gm1-pct">{Math.round(adj.scale * 100)} %</b>
      <button className="gm1-step" disabled={busy || adj.scale >= 2.5} aria-label="Bigger" title="Bigger" onClick={() => onLook({ scale: Math.round((adj.scale + 0.1) * 10) / 10 })}>+</button>
      <span className="muted gm1-look-gap">Position</span>
      <button className="gm1-step" disabled={busy} aria-label="Move left" title="Left" onClick={() => onLook({ dx: adj.dx - 3 })}>←</button>
      <button className="gm1-step" disabled={busy} aria-label="Move right" title="Right" onClick={() => onLook({ dx: adj.dx + 3 })}>→</button>
      <button className="gm1-step" disabled={busy} aria-label="Move up" title="Up" onClick={() => onLook({ dy: adj.dy - 3 })}>↑</button>
      <button className="gm1-step" disabled={busy} aria-label="Move down" title="Down" onClick={() => onLook({ dy: adj.dy + 3 })}>↓</button>
      {reset && <button className="link" disabled={busy} title="Size and position as designed" onClick={() => onLook({ reset: true })}>↺ as designed</button>}
    </div>
  );
}

/** The countdown pill bottom right ("49 sec"): when it starts, or off. */
function TimerLine({ t, now, busy, onSet }: { t: { t0: number | null; off: boolean; own: boolean; auto: number | null }; now: number; busy: boolean;
  onSet: (body: { t0?: number; off?: boolean; reset?: boolean }) => void }) {
  const shown = t.t0 ?? t.auto ?? 0;
  const [txt, setTxt] = useState(time(shown));
  useEffect(() => { setTxt(time(shown)); }, [shown]);
  const save = () => { const v = parseTime(txt); if (v === null) setTxt(time(shown)); else if (Math.abs(v - shown) > 0.04 || t.off) onSet({ t0: v }); };
  return (
    <div className="gm1-timer small">
      <b>⏱ Countdown</b> <span className="muted">(the seconds bottom right)</span>
      {t.off ? <span className="muted">is off.</span> : (
        <>
          <label htmlFor="gm1-timer-t0">starts at</label>
          <input id="gm1-timer-t0" value={txt} disabled={busy} onChange={(e) => setTxt(e.target.value)} onBlur={save}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); e.stopPropagation(); }} />
          <button className="link" disabled={busy} title="Start where the player is right now" onClick={() => onSet({ t0: Math.round(now * 100) / 100 })}>← now</button>
          {t.own ? <button className="link" disabled={busy} onClick={() => onSet({ reset: true })}>↺ right after the hook</button>
            : <span className="muted">= right after your hook sentence</span>}
        </>
      )}
      <button className="link" disabled={busy} onClick={() => onSet({ off: !t.off })}>{t.off ? "Switch on" : "Switch off"}</button>
    </div>
  );
}

function PlanRow({ r, open, busy, menu, now, time: playhead, onPlay, onOpen, onAct, onTime, onText, onLook }: {
  onText: (text: string) => void; onLook: (body: Look) => void;
  r: Gm1Row; open: boolean; busy: boolean; menu: { type: string; variant: string; label: string }[];
  now: boolean; time: number; onPlay?: () => void; onOpen: () => void; onAct: (action: string, type?: string, variant?: string) => void;
  onTime: (body: { start?: number; end?: number; snap?: boolean }) => void;
}) {
  const hook = r.type === "hook";
  const warn = (r.flags ?? []).filter((f) => !f.startsWith("Moved by you"));
  const parts = r.screen ?? [];
  // TimeRange hands back (start, end); a moved start keeps her own stop at the same length, else the stop follows the rule
  const change = (a: number, b: number) => {
    const sa = Math.abs(a - r.t0) > 0.06, sb = Math.abs((b - a) - (r.t1 - r.t0)) > 0.06;
    if (sa) onTime(r.end_set ? { start: a, end: a + (r.t1 - r.t0) } : { start: a });
    else if (sb) onTime({ end: b });
  };
  const deleted = r.status === "deleted";
  const [say, setSay] = useState(r.say);
  useEffect(() => { setSay(r.say); }, [r.say]);
  const saveText = () => { if (say.trim() !== r.say) onText(say.trim()); };
  return (
    <>
      <tr className={`gm1-row ${r.status} ${now ? "now" : ""}`}>
        <td className="gm1-time">
          {onPlay && !deleted && <button className="gm1-play" title="Play just this row in the preview on the left" aria-label={`Play the row at ${time(r.t0)}`} onClick={onPlay}>▶</button>}
          {time(r.t0)}<span className="gm1-stop"> – {time(r.t1)}</span>
          {warn.length > 0 && !deleted && <span className="gm1-flag" title={warn.join("\n")}> ⚠</span>}
        </td>
        <td data-l="You say">{r.spoken}</td>
        <td data-l="Effect"><b>{r.effect}</b>{r.alts.length > 0 && !deleted && <span className="gm1-alt-n" title="Other ideas for this spot"> · {r.alts.length} other ideas</span>}</td>
        <td className="gm1-text" data-l="On screen">
          {deleted ? "–" : parts.length === 0 ? r.text : parts.map((p, i) => (
            <span key={i}>{i > 0 && <span className="muted"> · </span>}
              {p.big ? <b className="gm1-big" title="The giant / emphasised word of this row">{p.text}</b> : p.text}</span>
          ))}
          {!deleted && parts.some((p) => p.big) && <span className="gm1-big-note"> (dark = the giant word)</span>}
        </td>
        <td className="muted" data-l="Why">{r.why}</td>
        <td className="gm1-actions">
          {deleted ? <button className="link" disabled={busy} onClick={() => onAct("restore")}>Bring back</button> : (
            <>
              {r.status === "accepted" ? <span className="gm1-ok" title="Accepted">✓</span>
                : <button className="link" disabled={busy} title="Keep this row as it is" onClick={() => onAct("accept")}>Accept</button>}
              {!hook && <button className="link" disabled={busy} title="Take another effect for these words" onClick={onOpen}>{open ? "Close" : "Swap"}</button>}
              {!hook && <button className="link danger" disabled={busy} title="No effect for these words" onClick={() => onAct("delete")}>Delete</button>}
            </>
          )}
        </td>
      </tr>
      {!deleted && (
        <tr className={`gm1-times ${now ? "now" : ""}`}>
          <td />
          <td colSpan={5}>
            {(
              <>
                <div className="gm1-say">
                  <label className="small muted" htmlFor={`gm1-say-${r.id}`}>Text</label>
                  <input id={`gm1-say-${r.id}`} value={say} disabled={busy} spellCheck={false}
                    title="The words this effect shows. Delete or change words as you like. *word* = the big word. A slash / starts a new line, note or side. Enter saves."
                    onChange={(e) => setSay(e.target.value)} onBlur={saveText}
                    onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); if (e.key === "Escape") setSay(r.say); e.stopPropagation(); }} />
                  {r.own_text
                    ? <button className="link small" disabled={busy} title="Show exactly the words you say again" onClick={() => onText("")}>↺ my spoken words</button>
                    : <span className="small muted" title="Some effects pick their big word by their own rule (for example the last word on a brown card).">*word* = big word · / = new line / note</span>}
                </div>
                <LookLine label="All of it" adj={r.adj} busy={busy} onLook={onLook} reset={r.own_look} />
                {r.pieces.length > 1 && (
                  <details className="gm1-pieces" open={r.pieces.some((x) => x.own)}>
                    <summary className="small">Move or resize single pieces ({r.pieces.length})</summary>
                    {r.pieces.map((x) => (
                      <LookLine key={x.id} label={`“${x.label}”`} adj={x.adj} busy={busy} reset={x.own} onLook={(b) => onLook({ ...b, piece: x.id })} />
                    ))}
                  </details>
                )}
                <TimeRange start={r.t0} end={r.t1} now={playhead} disabled={busy} onChange={change} />
                <span className="gm1-nudge small" title="Move the start a little earlier / later">
                  <button className="link" disabled={busy || r.t0 <= 0.001} aria-label="Start 0.1 seconds earlier" onClick={() => change(Math.max(0, r.t0 - 0.1), 0)}>−0.1 s</button>
                  <button className="link" disabled={busy} aria-label="Start 0.1 seconds later" onClick={() => change(r.t0 + 0.1, 0)}>+0.1 s</button>
                </span>
                {r.moved || r.end_set ? (
                  <span className="small gm1-moved">
                    {r.moved ? `You moved the start (your words are spoken at ${time(r.spoken_t0)}).` : "You set your own stop time."}{" "}
                    <button className="link" disabled={busy} title="Start exactly when the first word is spoken again; the stop time follows the rule again" onClick={() => onTime({ snap: true })}>↺ snap to the words</button>
                  </span>
                ) : <span className="small muted gm1-onwords" title="Each word appears when you say it. The row stays until the next one starts.">✓ on your words</span>}
              </>
            )}
            {warn.map((f, i) => <div key={i} className="small gm1-check">⚠ {f}</div>)}
          </td>
        </tr>
      )}
      {open && !deleted && (
        <tr className="gm1-swap">
          <td />
          <td colSpan={5}>
            {r.alts.length > 0 && (
              <div className="gm1-alts">
                <b className="small">Other ideas for this spot</b>
                {r.alts.map((a) => (
                  <button key={a.type + a.variant} className="chip" disabled={busy} onClick={() => onAct("swap", a.type, a.variant)} title={a.why}>
                    {a.label}<span className="muted"> – {a.why}</span>
                  </button>
                ))}
              </div>
            )}
            <label className="small vs-inline">Or any effect:
              <select defaultValue="" disabled={busy} onChange={(e) => { const m = menu[Number(e.target.value)]; if (m) onAct("swap", m.type, m.variant); }}>
                <option value="" disabled>Choose …</option>
                {menu.map((m, i) => <option key={m.type + m.variant} value={i}>{m.label}</option>)}
              </select>
            </label>
          </td>
        </tr>
      )}
    </>
  );
}
