import { useEffect, useState } from "react";
import { api, type Gm1Project, type Gm1Row } from "../api";

const CHUNK = 8 * 1024 * 1024;
const SOUND: [string, string, string][] = [
  ["none", "No sound added", "Your original sound stays exactly as it is."],
  ["music", "Music only", "A second file with quiet music under your voice."],
  ["music_sfx", "Music + sounds", "A second file with music and a few sounds on the big moments."],
];
const time = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;

/** "Give me 1 minute": list of videos, or one video (upload → plan → test stills → your OK → render). */
export function GiveMinutePage({ sid }: { sid?: string }) {
  const [list, setList] = useState<{ sid: string; name: string; has_video: boolean; done: boolean }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (!sid) api.gm1List().then((r) => setList(r.projects)).catch((e) => setErr(e.message)); }, [sid]);
  if (sid) return <GiveMinute sid={sid} />;
  return (
    <div className="page vs-page">
      <section className="card">
        <h2>Give me 1 minute</h2>
        <p className="small muted">
          Your 1-minute motivation videos in the look of the series: word pops next to your head, giant words behind you, brown
          cutaway cards, the countdown timer. Upload the video and its subtitle file – the app suggests the whole effect plan, shows
          you test stills, and only renders the full video after your OK.
        </p>
        {err && <div className="banner error small">⚠ {err}</div>}
        <div className="carousel-list small">
          <button className="btn" onClick={async () => {
            const name = prompt("Name of the video (e.g. Starting over)") ?? "";
            try {
              const p = await api.gm1New(name);
              window.location.hash = `#/gm1/${p.sid}`;
            } catch (e) { setErr((e as Error).message); }
          }}>+ New 1-minute video</button>
          {list.map((p) => (
            <a title="Open this video" key={p.sid} className="chip" href={`#/gm1/${p.sid}`}>{p.name}{p.done ? " · ✓" : ""}</a>
          ))}
        </div>
      </section>
    </div>
  );
}

function GiveMinute({ sid }: { sid: string }) {
  const [st, setSt] = useState<Gm1Project | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [up, setUp] = useState<{ sent: number; size: number } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [zoom, setZoom] = useState<string | null>(null);
  const running = !!st?.job && (st.job.status === "waiting" || st.job.status === "running");

  useEffect(() => { api.gm1Get(sid).then(setSt).catch((e) => setErr(e.message)); }, [sid]);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => api.gm1Get(sid).then(setSt).catch(() => {}), 1200);
    return () => clearInterval(t);
  }, [sid, running]);

  if (!st) return <div className="page">{err ?? "Loading …"}</div>;
  const act = async (fn: () => Promise<Gm1Project>) => {
    setErr(null);
    try { setSt(await fn()); } catch (e) { setErr((e as Error).message); }
  };
  const uploadVideo = async (f: File) => {
    const uid = `u${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
    setErr(null);
    setUp({ sent: 0, size: f.size });
    try {
      let off = 0;
      while (off < f.size) {
        off = (await api.gm1Chunk(sid, uid, off, f.slice(off, off + CHUNK))).uploaded;
        setUp({ sent: off, size: f.size });
      }
      setSt(await api.gm1Finish(sid, uid, f.name));
    } catch (e) { setErr(`${f.name}: ${(e as Error).message}`); } finally { setUp(null); }
  };
  const plan = st.plan;
  const info = st.video?.info;
  const live = plan?.rows.filter((r) => r.status !== "deleted") ?? [];
  const openRows = live.filter((r) => r.status === "proposed").length;
  const file = (name: string, download = false) => api.gm1File(sid, name, download);

  return (
    <div className="page vs-page gm1">
      <section className="card">
        <div className="letter-head">
          <a title="Back to all 1-minute videos" className="link" href="#/gm1">← Give me 1 minute</a>
          <h2 style={{ margin: 0 }}>{st.name}</h2>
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
      </section>

      <section className="card">
        <h3>1 · Your video and its subtitles</h3>
        <div className="vs-grid">
          <div>
            <b>Video</b>
            <p className="small muted">
              {info ? <>✓ {st.video!.name} · {info.width}×{info.height} · {info.duration.toFixed(1)} s</> : "The finished talking video, about 1 minute."}
            </p>
            {up ? <div className="vs-bar big"><span style={{ width: `${Math.round((up.sent / Math.max(1, up.size)) * 100)}%` }} /></div> : (
              <label className="btn ghost small-btn">{info ? "Replace video" : "Upload video"}
                <input type="file" accept="video/*,.mp4,.mov,.m4v,.mkv" hidden disabled={running}
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) void uploadVideo(f); e.target.value = ""; }} />
              </label>
            )}
          </div>
          <div>
            <b>Subtitle file (.srt)</b>
            <p className="small muted">
              {st.srt ? <>✓ {st.srt.name} · {st.n_words} words</> : "The words you say – only these appear on screen."}
            </p>
            <label className="btn ghost small-btn">{st.srt ? "Replace subtitles" : "Upload .srt"}
              <input type="file" accept=".srt,text/plain" hidden disabled={running}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void act(() => api.gm1Srt(sid, f)); e.target.value = ""; }} />
            </label>
          </div>
        </div>
        <p className="small muted">Your original video is only read, never changed. No colour grading.</p>
      </section>

      <section className="card">
        <h3>2 · Effect plan</h3>
        <div className="row-buttons">
          <button className="btn" disabled={running || !st.video || !st.srt}
            title="The app reads your words and suggests an effect for every sentence"
            onClick={() => { if (!plan || confirm("Make a new plan? Your changes to the current plan are replaced.")) void act(() => api.gm1Job(sid, "plan")); }}>
            {plan ? "Suggest a new plan" : "Suggest a plan"}
          </button>
          {plan && openRows > 0 && <button className="btn ghost" disabled={running} onClick={() => act(() => api.gm1AcceptAll(sid))}>Accept all {openRows} open rows</button>}
        </div>
        {!plan && <p className="small muted">{st.video && st.srt ? "Ready – press the button." : "Upload the video and the subtitle file first."}</p>}
        {plan && (
          <>
            <div className={`banner small ${plan.source === "claude" ? "" : "gm1-warn"}`}>
              {plan.source === "claude"
                ? "This plan was written by Claude from your words, using your two approved videos as examples."
                : "This plan was made by the built-in rules – Claude was not used. It is simpler, so please check every row."}
              {st.words_source === "heard" ? " Word times come from the sound of your video." : " Word times are estimated from the subtitle file."}
            </div>
            {plan.notes.filter((n) => !n.startsWith("This plan was made by the built-in rules")).map((n, i) => <p key={i} className="small muted">ℹ {n}</p>)}
            {plan.checks.map((n, i) => <p key={i} className="small gm1-check">⚠ {n}</p>)}
            <div className="gm1-table-wrap">
              <table className="gm1-table">
                <thead><tr><th>Time</th><th>You say</th><th>Effect</th><th>Text on screen</th><th>Why</th><th /></tr></thead>
                <tbody>
                  {plan.rows.map((r) => (
                    <PlanRow key={r.id} r={r} open={open === r.id} busy={running} menu={plan.menu}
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
          <h3>3 · Test stills</h3>
          <div className="row-buttons">
            <button className="btn" disabled={running} title="12 pictures from the video with the effects, one at every change"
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
          <h3>4 · Your OK and the full video</h3>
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
            <input type="checkbox" checked={st.approved} disabled={running || !st.stills} onChange={(e) => act(() => api.gm1Approve(sid, e.target.checked))} />
            I have looked at the test stills – render the full video like this.
          </label>
          <div className="row-buttons">
            <button className="btn" disabled={running || !st.approved} onClick={() => act(() => api.gm1Job(sid, "render"))}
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
          <h3>5 · Thumbnail, title and description</h3>
          <div className="row-buttons">
            <label className="btn ghost small-btn">{st.photo ? `Photo: ${st.photo.name} – replace` : "Upload your own photo for the thumbnail"}
              <input type="file" accept="image/*" hidden disabled={running}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void act(() => api.gm1Photo(sid, f)); e.target.value = ""; }} />
            </label>
            <button className="btn" disabled={running} onClick={() => act(() => api.gm1Job(sid, "extras"))}>{st.extras ? "Make them again" : "Make thumbnail and texts"}</button>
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
        <td>{r.spoken}</td>
        <td><b>{r.effect}</b>{r.alts.length > 0 && !deleted && <span className="gm1-alt-n" title="Other ideas for this spot"> · {r.alts.length} other ideas</span>}</td>
        <td className="gm1-text">{deleted ? "–" : r.text}</td>
        <td className="muted">{r.why}</td>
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
