import { displayName } from "./demo";
import { useEffect, useRef, useState } from "react";
import { api, type Project, type TmState, type TmVersion } from "./api";
import { ThumbGm1 } from "./ThumbGm1";

const LAYOUTS: [string, string][] = [
  ["auto", "Let the app choose"],
  ["top", "Top line – bold left, script right, me in the middle"],
  ["two", "Two lines – bold on top, big script over my chest"],
  ["side", "Side – me on one side, words stacked on the other"],
];

const PAIRS: [string, string][] = [
  ["bot:combo", "🌿 Botanical – lilac + yellow + green"],
  ["bot:lilac", "🌿 Botanical – lilac"],
  ["bot:yellow", "🌿 Botanical – yellow"],
  ["bot:green", "🌿 Botanical – green"],
  ["bot:pink", "🌿 Botanical – pink"],
  ["blur:own", "My own photo, blurred"],
  ["colours:lilac+pink", "My colours: lilac + pink"],
  ["colours:pink+yellow", "My colours: pink + yellow"],
  ["colours:yellow+lilac", "My colours: yellow + lilac"],
  ["colours:white+pink", "My colours: white + pink"],
  ["colours:lilac+white", "My colours: lilac + white"],
];
const DEFAULT_PAIRS = ["colours:lilac+pink", "colours:pink+yellow", "colours:yellow+lilac"];

/** Startseite des Thumbnail-Makers: YouTube-Projekt wählen oder ein eigenes Thumbnail ohne Video. */
export function ThumbMakerPage({ wid }: { wid?: string }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [own, setOwn] = useState<{ wid: string; name: string; count: number }[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const startWith = async (f?: File) => {
    setBusy(true);
    setErr(null);
    try {
      const s = await api.tmNew();
      if (f) await api.tmPhotoUpload(s.wid, f);
      window.location.hash = `#/thumbnail/${s.wid}`;
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  };
  useEffect(() => {
    if (wid) return;
    api.projects().then((p) => setProjects(p.filter((x) => x.mode === "youtube" && x.status === "fertig"))).catch(() => {});
    api.tmList().then((r) => setOwn(r.own)).catch(() => {});
  }, [wid]);
  if (wid) return <ThumbMaker wid={wid} />;
  return (
    <div className="page tm-page">
      <section className="card">
        <h2>Thumbnail maker</h2>
        <p className="small muted">
          Your “Give me 1 minute” look: your own photo on one side, on the other “give me 1 minute… / I'LL CHANGE HOW YOU FEEL
          ABOUT / YOUR TOPIC”. Upload a photo and the thumbnail is there – you only type the topic.
        </p>
        {err && <div className="banner error small">{err}</div>}
        <div className="row-buttons">
          <label className="btn">
            {busy ? "Preparing your photo …" : "⬆ Upload a photo – make a thumbnail"}
            <input type="file" accept="image/*" hidden disabled={busy} onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) void startWith(f);
            }} />
          </label>
        </div>
        <h4>From a YouTube project</h4>
        <div className="carousel-list small">
          {projects.map((p) => <a key={p.id} className="chip" href={`#/thumbnail/${p.id}`}>{displayName(p.name, p.original_name)}</a>)}
          {!projects.length && <span className="muted">No finished YouTube project yet.</span>}
        </div>
        <h4>Without a video (upload a photo)</h4>
        <div className="carousel-list small">
          <button className="btn ghost small-btn" disabled={busy} onClick={() => void startWith()}>
            + New thumbnail (choose the photo there)
          </button>
          {own.map((o) => <a title="Open – this thumbnail project" key={o.wid} className="chip" href={`#/thumbnail/${o.wid}`}>{o.name} · {o.wid.replace("own-", "").replace(/^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2}).*/, "$3.$2. $4:$5")}</a>)}
        </div>
      </section>
    </div>
  );
}

function ThumbMaker({ wid }: { wid: string }) {
  const [st, setSt] = useState<TmState | null>(null);
  const [frames, setFrames] = useState<{ k: number; t: number; file: string }[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [mode, setMode] = useState<"backgrounds" | "titles" | "colours" | "blur" | "botanical">("botanical");
  const [prompts, setPrompts] = useState<string[]>(["", "", ""]);
  const [pairs, setPairs] = useState<string[]>(DEFAULT_PAIRS);
  const [botPick, setBotPick] = useState<string[]>(["bot:combo", "bot:lilac", "bot:green"]);
  const [titles, setTitles] = useState<string[][]>([["", ""], ["", ""], ["", ""]]);
  const [layout, setLayout] = useState("auto");
  const [behind, setBehind] = useState(false);
  const [doodles, setDoodles] = useState(false);
  const [fixing, setFixing] = useState(false);
  const [design, setDesign] = useState<"gm1" | "other">("gm1");
  const [used, setUsed] = useState<{ src: string; name: string }[]>([]);

  useEffect(() => {
    api.tmGet(wid).then((s) => {
      setSt(s);
      if (s.has_video) api.tmFrames(wid).then((r) => setFrames(r.frames)).catch(() => {});
    }).catch((e) => setErr(e.message));
    api.tmPhotos(wid).then((r) => setUsed(r.photos)).catch(() => {});
  }, [wid]);

  const act = async (label: string, fn: () => Promise<TmState>) => {
    setBusy(label);
    setErr(null);
    try {
      setSt(await fn());
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  if (!st) return <div className="page">{err ?? "Loading …"}</div>;
  const v = (n: string) => api.tmFileUrl(wid, n);
  const ideas = st.ideas ?? { backgrounds: [], titles: [] };

  return (
    <div className="page tm-page">
      <section className="card">
        <div className="letter-head">
          <a title="Back – to all thumbnails" className="link" href={st.has_video ? `#/p/${wid}` : "#/thumbnail"}>← back</a>
          <h2 style={{ margin: 0 }}>{st.has_video ? `Thumbnail · ${displayName(st.name)}` : "Thumbnail maker"}</h2>
        </div>
        {err && <div className="banner error small">{err}</div>}

        <h3>1 · Your photo</h3>
        {st.has_video && !!frames.length && (
          <>
            <p className="small muted">Click a frame from your video (or upload a photo below).</p>
            <div className="tm-frames">
              {frames.map((f) => (
                <button key={f.k} className="tm-frame" disabled={!!busy} onClick={() => act("photo", () => api.tmPhotoFrame(wid, f.k))}>
                  <img src={api.tmFrameUrl(wid, f.file)} alt={`Frame at ${f.t}s`} loading="lazy" />
                </button>
              ))}
            </div>
          </>
        )}
        <div className="row-buttons">
          <label className="btn ghost">
            {busy === "photo" ? "Preparing your photo …" : st.photo ? "Upload another photo" : "Upload a photo"}
            <input type="file" accept="image/*" hidden disabled={!!busy} onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) void act("photo", () => api.tmPhotoUpload(wid, f));
            }} />
          </label>
          {busy === "photo" && <span className="small muted">Finding you in the photo (a few seconds) …</span>}
        </div>
        {!!used.length && (
          <>
            <p className="small muted">… or take a photo you used before:</p>
            <div className="tm-used">
              {used.map((u) => (
                <button key={u.src} className="tm-frame" disabled={!!busy} title={`Use this photo again (${u.name})`}
                  onClick={() => act("photo", () => api.tmPhotoUse(wid, u.src))}>
                  <img src={api.tmPhotoThumbUrl(u.src)} alt={`Photo used before – ${u.name}`} loading="lazy" />
                </button>
              ))}
            </div>
          </>
        )}
        {design === "other" && st.cutout && (
          <div className="tm-cut">
            <img className="checker" src={`${v(st.cutout)}?v=${st.photo_v ?? 0}`} alt="You, cut out" />
            <span className="small muted">Your cut-out ({st.photo_source}). Your photo is never colour-graded.
              <br />Something from the room came along (a chair, a plant)?{" "}
              <button title="Fix the cut-out – erase or bring back parts around you" className="link" onClick={() => setFixing(!fixing)}>{fixing ? "close the eraser" : "🧽 Fix the cut-out"}</button>
            </span>
          </div>
        )}
        {design === "other" && st.cutout && fixing && (
          <CutoutFixer wid={wid} v={st.photo_v ?? 0} onState={(s) => setSt(s)} onErr={setErr} onDone={() => setFixing(false)} />
        )}
      </section>

      <section className="card">
        <div className="carousel-head">
          <h3>2 · Your thumbnail</h3>
          <span className="tm-move small">
            <span className="seg">
              <button className={design === "gm1" ? "on" : ""} onClick={() => setDesign("gm1")}>Give me 1 minute</button>
              <button className={design === "other" ? "on" : ""} title="The older designs: botanical, blurred photo, my colours, AI backgrounds"
                onClick={() => setDesign("other")}>Other designs</button>
            </span>
          </span>
        </div>
        {design === "gm1" && <ThumbGm1 key={wid} wid={wid} st={st} onState={setSt} onErr={setErr} />}
      </section>

      {design === "other" && <section className="card">
        <h3>Other designs · background &amp; title</h3>
        <div className="row-buttons small">
          <button className={`btn small-btn ${mode === "botanical" ? "" : "ghost"}`} onClick={() => setMode("botanical")}>🌿 My channel look (cream · leaves · lilac/yellow/green)</button>
          <button className={`btn small-btn ${mode === "blur" ? "" : "ghost"}`} onClick={() => setMode("blur")}>My own photo, blurred</button>
          <button className={`btn small-btn ${mode === "colours" ? "" : "ghost"}`} onClick={() => setMode("colours")}>
            <span className="tm-swatch" style={{ background: "linear-gradient(90deg,#FEF8F3,#C9B3EC,#E8B9B7,#FAE8A5)" }} /> My colours (lilac · pink · yellow · white)
          </button>
          <span className="muted">AI (costs):</span>
          <button className={`btn small-btn ${mode === "backgrounds" ? "" : "ghost"}`} onClick={() => setMode("backgrounds")}>🤖 AI: 3 backgrounds, same title</button>
          <button className={`btn small-btn ${mode === "titles" ? "" : "ghost"}`} onClick={() => setMode("titles")}>🤖 AI: 1 background, 3 titles</button>
          <button className="btn ghost small-btn" disabled={!!busy} onClick={() => act("suggest", () => api.tmSuggest(wid))}>
            {busy === "suggest" ? "Claude is thinking …" : "✨ Suggest backgrounds + titles"}
          </button>
        </div>
        {!!ideas.backgrounds.length && (
          <div className="hook-chips small">
            <span className="muted">Background ideas (click to use):</span>
            {ideas.backgrounds.map((b, k) => (
              <button key={k} className="chip" onClick={() => {
                const next = [...prompts];
                const slot = mode === "titles" ? 0 : Math.max(0, next.findIndex((x) => !x.trim()));
                next[slot === -1 ? 0 : slot] = b;
                setPrompts(next);
              }}>{b}</button>
            ))}
          </div>
        )}
        {!!ideas.titles.length && (
          <div className="hook-chips small">
            <span className="muted">Title ideas (only proposals – click to use, then edit):</span>
            {ideas.titles.map((t, k) => (
              <button title="Colour pair – use these colours for the background" key={k} className="chip" onClick={() => {
                const next = titles.map((x) => [...x]);
                next[mode === "titles" ? k : 0] = [...t];
                setTitles(next);
              }}>{t[0]} ▸ {t[1]}</button>
            ))}
          </div>
        )}
        {mode === "colours" && (
          <div className="tm-prompts small">
            <span className="muted">3 versions, each with 2 of your colours. Made by the app – free, no AI.</span>
            {[0, 1, 2].map((k) => (
              <label key={k}>Version {k + 1}{" "}
                <select value={pairs[k]} onChange={(e) => setPairs(pairs.map((p, j) => (j === k ? e.target.value : p)))}>
                  {PAIRS.filter(([val]) => val.startsWith("colours:")).map(([val, label]) => <option key={val} value={val}>{label.replace("My colours: ", "")}</option>)}
                </select>
              </label>
            ))}
          </div>
        )}
        {mode === "botanical" && (
          <div className="tm-prompts small">
            <span className="muted">Your channel look: cream background, watercolour leaves, big text on the left, you on the right. 3 versions – pick the colours (combined or just one). Free, no AI.</span>
            {[0, 1, 2].map((k) => (
              <label key={k}>Version {k + 1}{" "}
                <select value={botPick[k]} onChange={(e) => setBotPick(botPick.map((p, j) => (j === k ? e.target.value : p)))}>
                  {PAIRS.filter(([val]) => val.startsWith("bot:")).map(([val, label]) => <option key={val} value={val}>{label.replace("🌿 Botanical – ", "")}</option>)}
                </select>
              </label>
            ))}
            <span className="muted">Title: word 1 = dark green, word 2 = highlighted colour. Several rows: put a line break with | (e.g. “Sei|so”).</span>
          </div>
        )}
        {mode === "blur" && (
          <p className="small muted">Your own photo, heavily blurred – calm and soft like a real room, you stay sharp in front.
            With “Let the app choose”: 3 versions – you on the right, in the middle and on the left. Free, no AI.</p>
        )}
        {mode !== "colours" && mode !== "blur" && mode !== "botanical" && <div className="tm-prompts">
          {(mode === "titles" ? [0] : [0, 1, 2]).map((k) => (
            <label key={k} className="small">Background {mode === "titles" ? "" : k + 1} – describe it in your words
              <textarea rows={2} value={prompts[k]} placeholder="e.g. cosy home office at night, lilac neon light, two monitors"
                onChange={(e) => setPrompts(prompts.map((p, j) => (j === k ? e.target.value : p)))} />
            </label>
          ))}
        </div>}
        <div className="tm-titles small">
          {(mode === "titles" ? [0, 1, 2] : [0]).map((k) => (
            <div key={k} className="tm-title-row">
              <span className="muted">Title {mode === "titles" ? k + 1 : ""}</span>
              <input value={titles[k][0]} placeholder="word 1 (bold)" onChange={(e) => setTitles(titles.map((t, j) => (j === k ? [e.target.value, t[1]] : t)))} />
              <span className="tm-tag-mini">▶</span>
              <input className="script" value={titles[k][1]} placeholder="word 2 (script)" onChange={(e) => setTitles(titles.map((t, j) => (j === k ? [t[0], e.target.value] : t)))} />
            </div>
          ))}
        </div>
        <div className="tm-opts small">
          <label>Layout
            <select value={layout} onChange={(e) => setLayout(e.target.value)}>
              {LAYOUTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </label>
          <label className="check-line"><input type="checkbox" checked={behind} onChange={(e) => setBehind(e.target.checked)} /> Text behind me</label>
          <label className="check-line"><input type="checkbox" checked={doodles} onChange={(e) => setDoodles(e.target.checked)} /> Lilac doodles</label>
        </div>
        <p className="small muted">Cost: <strong>{mode === "colours" || mode === "blur" || mode === "botanical" ? "free" : mode === "titles" ? st.cost.replace("3 images", "1 image") : st.cost}</strong> · change the image service in Settings.</p>
        <button className="btn" disabled={!!busy || !st.cutout} onClick={() => act("gen", () => api.tmGenerate(wid, { mode, prompts: mode === "colours" ? pairs : mode === "botanical" ? botPick : prompts, titles, layout, behind, doodles }))}>
          {busy === "gen" ? "Making the versions … (up to a minute per background)" : !st.cutout ? "Choose your photo first" : "✨ Make versions"}
        </button>
        {!!st.cut_warnings?.length && <div className="banner error small">{st.cut_warnings.join(" ")}</div>}
        {st.fallback_used && (
          <div className="banner error small">
            The image service could not be reached, so a blurred frame of your own photo was used as background. Check your internet
            or the image service in Settings, then press “New background”.
          </div>
        )}
      </section>}

      {design === "other" && !!st.versions?.length && (
        <section className="card">
          <div className="carousel-head">
            <h3>3 · Your versions</h3>
            <a title="Download – all 3 thumbnails" className="btn" href={api.tmZipUrl(wid)} download>⬇ Download all 3</a>
          </div>
          <p className="small muted">Left: full size. Right: how it looks in the phone feed (360 px). Saved in the project folder and on your Desktop (SOCIAL MEDIA APP › Thumbnails).</p>
          <div className="tm-versions">
            {st.versions.map((ver) => (
              <VersionCard key={ver.id} wid={wid} v={ver} busy={!!busy} onState={setSt} onErr={setErr} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function VersionCard({ wid, v, busy, onState, onErr }: {
  wid: string; v: TmVersion; busy: boolean; onState: (s: TmState) => void; onErr: (m: string) => void;
}) {
  const [working, setWorking] = useState<string | null>(null);
  const [t1, setT1] = useState(v.spec.title1);
  const [t2, setT2] = useState(v.spec.title2);
  const [bgPrompt, setBgPrompt] = useState(v.prompt);
  const [drag, setDrag] = useState<"me" | "text">("me");
  const imgRef = useRef<HTMLImageElement>(null);
  const start = useRef<{ x: number; y: number } | null>(null);
  useEffect(() => { setT1(v.spec.title1); setT2(v.spec.title2); }, [v.spec.title1, v.spec.title2]);

  const save = async (patch: Partial<TmVersion["spec"]>, label = "save") => {
    setWorking(label);
    try {
      onState(await api.tmUpdate(wid, v.id, patch));
    } catch (e) {
      onErr((e as Error).message);
    } finally {
      setWorking(null);
    }
  };
  const p = v.spec.person ?? {};
  const tx = v.spec.text ?? {};
  const move = (what: "me" | "text", dx: number, dy: number) => {
    const cur = what === "me" ? p : tx;
    const r = (n: number) => Math.round(n * 1000) / 1000;
    const next = { ...cur, dx: r((cur.dx ?? 0) + dx), dy: r((cur.dy ?? 0) + dy) };
    void save(what === "me" ? { person: next } : { text: next });
  };
  const url = `${api.tmFileUrl(wid, v.png)}`;

  return (
    <div className="tm-version">
      <div className="tm-previews">
        <div className="tm-big" title={`Drag to move ${drag === "me" ? "yourself" : "the title"}`}>
          <img ref={imgRef} src={url} alt={`Version ${v.id}`} draggable={false}
            onPointerDown={(e) => { start.current = { x: e.clientX, y: e.clientY }; (e.target as HTMLElement).setPointerCapture(e.pointerId); }}
            onPointerUp={(e) => {
              const s = start.current;
              start.current = null;
              const r = imgRef.current?.getBoundingClientRect();
              if (!s || !r) return;
              const dx = (e.clientX - s.x) / r.width, dy = (e.clientY - s.y) / r.height;
              if (Math.abs(dx) + Math.abs(dy) > 0.01) move(drag, dx, dy);
            }} />
          {working && <span className="tm-working small">updating …</span>}
        </div>
        <div className="tm-phone"><img src={url} alt="Phone feed size" /><span className="small muted">phone feed</span></div>
      </div>
      {!!v.warnings?.length && <div className="banner error small">⚠ {v.warnings.join(" ")}</div>}
      <div className="tm-edit small">
        <div className="tm-title-row">
          <input value={t1} onChange={(e) => setT1(e.target.value)} onBlur={() => t1 !== v.spec.title1 && save({ title1: t1 })} />
          <span className="tm-tag-mini">▶</span>
          <input className="script" value={t2} onChange={(e) => setT2(e.target.value)} onBlur={() => t2 !== v.spec.title2 && save({ title2: t2 })} />
        </div>
        <div className="tm-opts">
          <select value={v.spec.layout} disabled={busy || !!working} onChange={(e) => save({ layout: e.target.value, person: {}, text: {} })}>
            {LAYOUTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <label className="check-line"><input type="checkbox" checked={v.spec.behind} onChange={(e) => save({ behind: e.target.checked })} /> Text behind me</label>
          <label className="check-line"><input type="checkbox" checked={v.spec.doodles} onChange={(e) => save({ doodles: e.target.checked })} /> Doodles</label>
          {v.spec.doodles && (
            <input className="tm-doodle" defaultValue={v.spec.doodle_text} placeholder="little note"
              onBlur={(e) => e.target.value !== v.spec.doodle_text && save({ doodle_text: e.target.value })} />
          )}
        </div>
        <div className="tm-move">
          <span className="seg">
            <button className={drag === "me" ? "on" : ""} onClick={() => setDrag("me")}>move me</button>
            <button className={drag === "text" ? "on" : ""} onClick={() => setDrag("text")}>move the title</button>
          </span>
          <span className="muted">drag on the picture, or:</span>
          <span className="nudge">
            {([["←", -1, 0], ["↑", 0, -1], ["↓", 0, 1], ["→", 1, 0]] as const).map(([l, ddx, ddy]) => (
              <button key={l} disabled={!!working} onClick={(e) => move(drag, ddx * (e.shiftKey ? 0.05 : 0.015), ddy * (e.shiftKey ? 0.05 : 0.015))}>{l}</button>
            ))}
          </span>
          <label>size
            <input type="range" min={0.5} max={1.5} step={0.05} defaultValue={(drag === "me" ? p.s : tx.s) ?? 1} key={drag}
              onMouseUp={(e) => {
                const s = Number((e.target as HTMLInputElement).value);
                void save(drag === "me" ? { person: { ...p, s } } : { text: { ...tx, s } });
              }} />
          </label>
          <button className="link" onClick={() => save({ person: {}, text: {} })}>reset position</button>
        </div>
        <div className="tm-bg">
          {bgPrompt.startsWith("colours:") || bgPrompt.startsWith("blur:") || bgPrompt.startsWith("bot:") ? (
            <select value={bgPrompt} onChange={(e) => setBgPrompt(e.target.value)}>
              {PAIRS.map(([val, label]) => <option key={val} value={val}>{label}</option>)}
              <option value="">… or describe an AI background instead</option>
            </select>
          ) : (
            <input value={bgPrompt} onChange={(e) => setBgPrompt(e.target.value)} placeholder="describe a new background" />
          )}
          <button className="btn ghost small-btn" disabled={busy || !!working} onClick={async () => {
            setWorking("bg");
            try {
              onState(await api.tmNewBackground(wid, v.id, bgPrompt));
            } catch (er) {
              onErr((er as Error).message);
            } finally {
              setWorking(null);
            }
          }}>{working === "bg" ? "Making the background …" : "New background"}</button>
          <a title="Download – this thumbnail as PNG" className="btn small-btn" href={`${url}?download=1`} download={`thumbnail_${v.id}.png`}>⬇ PNG</a>
          <span className="muted">{Math.round((v.size ?? 0) / 1024)} KB · {v.layout_used}</span>
        </div>
      </div>
    </div>
  );
}

type Stroke = { x: number; y: number; r: number; mode: string };

/** Radierer/Pinsel für den Ausschnitt: dunkel = weg, hell = sie. Malen, dann "Apply". */
function CutoutFixer({ wid, v, onState, onErr, onDone }: {
  wid: string; v: number; onState: (s: TmState) => void; onErr: (m: string) => void; onDone: () => void;
}) {
  const view = useRef<HTMLCanvasElement>(null);
  const maskC = useRef<HTMLCanvasElement | null>(null);
  const photo = useRef<HTMLImageElement | null>(null);
  const [mode, setMode] = useState<"erase" | "restore">("erase");
  const [size, setSize] = useState(0.025);
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [busy, setBusy] = useState(false);
  const drawing = useRef(false);

  const redraw = () => {
    const c = view.current, m = maskC.current, p = photo.current;
    if (!c || !m || !p) return;
    const g = c.getContext("2d")!;
    g.globalCompositeOperation = "source-over";
    g.drawImage(p, 0, 0, c.width, c.height);
    const o = document.createElement("canvas");
    o.width = c.width; o.height = c.height;
    const og = o.getContext("2d")!;
    og.fillStyle = "rgba(35, 20, 60, 0.72)";
    og.fillRect(0, 0, o.width, o.height);
    og.globalCompositeOperation = "destination-out";
    og.drawImage(m, 0, 0);
    g.drawImage(o, 0, 0);
  };

  useEffect(() => {
    const p = new Image(), mi = new Image();
    let n = 0;
    const ready = () => {
      if (++n < 2 || !view.current) return;
      const w = Math.min(760, view.current.parentElement?.clientWidth ?? 760);
      const h = Math.round((w * p.naturalHeight) / p.naturalWidth);
      view.current.width = w; view.current.height = h;
      const m = document.createElement("canvas");
      m.width = w; m.height = h;
      const mg = m.getContext("2d")!;
      mg.drawImage(mi, 0, 0, w, h);
      const d = mg.getImageData(0, 0, w, h);
      for (let i = 0; i < d.data.length; i += 4) { d.data[i + 3] = d.data[i]; d.data[i] = d.data[i + 1] = d.data[i + 2] = 255; }
      mg.putImageData(d, 0, 0);
      maskC.current = m; photo.current = p;
      redraw();
    };
    p.onload = ready; mi.onload = ready;
    p.src = `${api.tmFileUrl(wid, "photo.png")}?v=${v}`;
    mi.src = `${api.tmFileUrl(wid, "mask.png")}?v=${v}`;
    setStrokes([]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wid, v]);

  const paint = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const c = view.current, m = maskC.current;
    if (!c || !m) return;
    const r = c.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    const g = m.getContext("2d")!;
    g.globalCompositeOperation = mode === "erase" ? "destination-out" : "source-over";
    g.fillStyle = "#fff";
    g.beginPath();
    g.arc(x * m.width, y * m.height, size * m.width, 0, Math.PI * 2);
    g.fill();
    setStrokes((s) => [...s, { x: Math.round(x * 10000) / 10000, y: Math.round(y * 10000) / 10000, r: size, mode }]);
    redraw();
  };
  const send = async (reset: boolean) => {
    setBusy(true);
    try {
      onState(await api.tmFixCutout(wid, reset ? [] : strokes, reset));
      if (!reset) onDone();
    } catch (er) {
      onErr((er as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="tm-fix">
      <p className="small muted">Paint over what does not belong to you (dark = gone, bright = you). Your photo itself is not changed.</p>
      <div className="tm-move small">
        <span className="seg">
          <button title="Erase – paint over parts that should go away" className={mode === "erase" ? "on" : ""} onClick={() => setMode("erase")}>🧽 erase</button>
          <button title="Bring back – paint over parts that should come back" className={mode === "restore" ? "on" : ""} onClick={() => setMode("restore")}>🖌 bring back</button>
        </span>
        <label>brush
          <input type="range" min={0.006} max={0.08} step={0.002} value={size} onChange={(e) => setSize(Number(e.target.value))} />
        </label>
        <button className="btn small-btn" disabled={busy || !strokes.length} onClick={() => send(false)}>
          {busy ? "Saving …" : "✓ Apply (also updates your versions)"}
        </button>
        <button className="link" disabled={busy} onClick={() => send(true)}>undo all (back to the automatic cut-out)</button>
      </div>
      <canvas ref={view} className="tm-fix-canvas"
        onPointerDown={(e) => { drawing.current = true; (e.target as HTMLElement).setPointerCapture(e.pointerId); paint(e); }}
        onPointerMove={(e) => { if (drawing.current) paint(e); }}
        onPointerUp={() => { drawing.current = false; }} />
    </div>
  );
}
