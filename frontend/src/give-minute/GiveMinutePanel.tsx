import { useEffect, useState } from "react";
import { api, type Gm1Project, type Gm1Row } from "../api";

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
  const [st, setSt] = useState<Gm1Project | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [zoom, setZoom] = useState<string | null>(null);
  const running = !!st?.job && (st.job.status === "waiting" || st.job.status === "running");

  // cutKey changes with every cut in the Cut tab → ask again whether the plan still fits
  useEffect(() => { api.gm1Get(sid).then(setSt).catch((e) => setErr(e.message)); }, [sid, cutKey]);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => api.gm1Get(sid).then(setSt).catch(() => {}), 1200);
    return () => clearInterval(t);
  }, [sid, running]);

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
        {st.job?.status && st.job.status !== "done" && (
          <div className="small" style={{ margin: "8px 0" }}>
            {running && <div className="vs-bar big"><span style={{ width: `${Math.round(st.job.progress * 100)}%` }} /></div>}
            <span className={st.job.status === "error" ? "banner error" : "muted"}>
              {st.job.error ?? `${st.job.message} ${running ? Math.round(st.job.progress * 100) + " %" : ""}`}
            </span>
            {running && <button className="link" onClick={() => act(() => api.gm1Cancel(sid))}> Cancel</button>}
          </div>
        )}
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
        <h3>1 · Effect plan</h3>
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
            <div className="gm1-table-wrap">
              <table className="gm1-table">
                <thead><tr><th>Time</th><th>You say</th><th>Effect</th><th>Text on screen</th><th>Why</th><th /></tr></thead>
                <tbody>
                  {plan.rows.map((r) => (
                    <PlanRow key={r.id} r={r} open={open === r.id} busy={locked} menu={plan.menu}
                      onOpen={() => setOpen(open === r.id ? null : r.id)}
                      onAct={(action, type, variant) => { setOpen(null); void act(() => api.gm1Row(sid, r.id, action, type, variant)); }} />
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
          <h3>2 · Test stills</h3>
          <div className="row-buttons">
            <button className="btn" disabled={locked} title="12 pictures from the video with the effects, one at every change"
              onClick={() => act(() => api.gm1Job(sid, "stills"))}>{st.stills ? "Make the test stills again" : "Make test stills"}</button>
          </div>
          {!st.stills && <p className="small muted">No stills yet{plan && " – or the plan was changed since the last ones"}. Look at them before the full render.</p>}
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
        </section>
      )}

      {plan && (
        <section className="card">
          <h3>3 · Your OK and the full video</h3>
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
            <input type="checkbox" checked={st.approved} disabled={locked || !st.stills} onChange={(e) => act(() => api.gm1Approve(sid, e.target.checked))} />
            I have looked at the test stills – render the full video like this.
          </label>
          <div className="row-buttons">
            <button className="btn" disabled={locked || !st.approved} onClick={() => act(() => api.gm1Job(sid, "render"))}
              title={st.approved ? "Render the full video in the original size" : "Only possible after your OK"}>⬆ Render the full video</button>
            {!st.approved && <span className="small muted">{st.stills ? "Tick the box above first." : "Make the test stills first."}</span>}
          </div>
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
          <h3>4 · Thumbnail, title and description</h3>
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

function PlanRow({ r, open, busy, menu, onOpen, onAct }: {
  r: Gm1Row; open: boolean; busy: boolean; menu: { type: string; variant: string; label: string }[];
  onOpen: () => void; onAct: (action: string, type?: string, variant?: string) => void;
}) {
  const hook = r.type === "hook";
  const deleted = r.status === "deleted";
  return (
    <>
      <tr className={`gm1-row ${r.status}`}>
        <td className="gm1-time">{time(r.t0)}</td>
        <td data-l="You say">{r.spoken}</td>
        <td data-l="Effect"><b>{r.effect}</b>{r.alts.length > 0 && !deleted && <span className="gm1-alt-n" title="Other ideas for this spot"> · {r.alts.length} other ideas</span>}</td>
        <td className="gm1-text" data-l="On screen">{deleted ? "–" : r.text}</td>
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
