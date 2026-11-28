import { useEffect, useRef, useState } from "react";
import { api, type YoutubeMeta } from "./api";
import { CoverStudio } from "./CoverStudio";
import { Status } from "./ReelPackage";
import { ClipsPanel } from "./ClipsPanel";

function copy(text: string, done: (msg: string) => void) {
  navigator.clipboard.writeText(text).then(
    () => done("Copied ✓"),
    () => done("Copying did not work – please select the text and press Ctrl+C."),
  );
}

export function YoutubePackage({ id }: { id: string }) {
  const [meta, setMeta] = useState<YoutubeMeta | null>(null);
  const [fullDesc, setFullDesc] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [thumbs, setThumbs] = useState<{ file: string; t: number }[]>([]);
  const [timingFrom, setTimingFrom] = useState<string | null>(null);

  useEffect(() => {
    api
      .youtubeTexts(id)
      .then((r) => {
        setMeta(r.meta);
        setFullDesc(r.full_description);
        setTimingFrom(r.timing_from ?? null);
      })
      .catch((e) => setErr(e.message));
    api.project(id).then((p) => setThumbs(p.thumbnails ?? []));
  }, [id]);

  const act = async (label: string, fn: () => Promise<void>) => {
    setBusy(label);
    setErr(null);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const save = (m: YoutubeMeta) =>
    act("speichern", async () => {
      const r = await api.saveYoutubeTexts(id, m);
      setMeta(r.meta);
      setFullDesc(r.full_description);
      window.dispatchEvent(new Event("meta-updated"));  // Thumbnail-Hooks im Thumbnail-Bereich auffrischen
      setMsg("Saved ✓");
    });

  return (
    <section className="package">
      <h2>YouTube package</h2>


      <div id="step-reels"><ClipsPanel id={id} /></div>
      <div className="package-grid">
        <div className="card" id="step-texts">
          <h3>Title, description, chapters, tags</h3>
          <p className="small muted">
            {timingFrom
              ? <>The chapter times come from your <strong>last rendered video</strong> ({timingFrom}) – incl. time-lapse/slow motion. Render again after changes, then make the texts again.</>
              : <>No rendered video yet – the chapter times match the current edit. Best: press “Final render” first.</>}
          </p>
          <div className="row-buttons">
            <button className="btn ghost" disabled={!!busy} onClick={() => act("ollama", async () => {
              const r = await api.youtubeTextsOllama(id);
              setMeta(r.meta);
              setFullDesc(r.full_description);
            })}>
              {busy === "ollama" ? "Local AI is writing … (1–3 min)" : "Free with Ollama"}
            </button>
            <button className="btn" disabled={!!busy} onClick={() => act("claude", async () => {
              const r = await api.youtubeTextsClaude(id);
              setMeta(r.meta);
              setFullDesc(r.full_description);
              setMsg("Done ✓ – Claude's suggestions are below.");
            })}>
              {busy === "claude" ? "Claude is writing … (about 20–60 s)" : "Create with Claude"}
            </button>
          </div>
          <Status busy={busy} err={err} msg={msg} />
          {err?.includes("Settings") && <a title="Go to Settings – add your AI key there" className="small" href="#/einstellungen">→ go to Settings</a>}
          {meta && (
            <MetaEditor meta={meta} fullDesc={fullDesc} busy={!!busy} onSave={save} onCopy={(t) => copy(t, setMsg)} />
          )}
        </div>

        <div className="card" id="step-thumb">
          <div className="carousel-head">
            <h3>Thumbnail suggestions</h3>
            <a title="Thumbnail maker – make a thumbnail with AI background and title" className="btn" href={`#/thumbnail/${id}`}>🎨 Thumbnail maker (AI background + title)</a>
          </div>
          <p className="small muted">Frames where your eyes are open, you look into the camera and smile. Click = open full size.</p>
          <button className="btn" disabled={!!busy} onClick={() => act("thumbs", async () => setThumbs((await api.thumbnails(id)).thumbnails))}>
            {busy === "thumbs" ? "Finding the best frames …" : thumbs.length ? "Search again" : "Suggest frames"}
          </button>
          <div className="thumb-grid">
            {thumbs.map((t) => (
              <a key={t.file} href={api.thumbnailUrl(id, t.file)} target="_blank" rel="noreferrer" download>
                <img src={api.thumbnailUrl(id, t.file)} alt={`Frame at ${t.t} s`} loading="lazy" />
              </a>
            ))}
          </div>
          <h3 style={{ marginTop: 24 }}>Design a thumbnail</h3>
          <p className="small muted">In the style of your previous thumbnails, from the best frames above.</p>
          <CoverStudio id={id} kinds={["youtube", "center", "meditation", "reel"]} />

          <p className="small muted" style={{ marginTop: 16 }}>
            For CapCut: use the rendered MP4 and the subtitle file (.srt) from the export folder.
          </p>
        </div>
      </div>
    </section>
  );
}

function MetaEditor({
  meta,
  fullDesc,
  busy,
  onSave,
  onCopy,
}: {
  meta: YoutubeMeta;
  fullDesc: string;
  busy: boolean;
  onSave: (m: YoutubeMeta) => void;
  onCopy: (t: string) => void;
}) {
  const [m, setM] = useState(meta);
  useEffect(() => setM(meta), [meta]);
  const chaptersText = m.chapters.map((c) => `${c.time} ${c.title}`).join("\n");

  return (
    <div className="meta">
      {!!meta.warnings?.length && (
        <div className="banner error small">
          {meta.warnings.map((w) => (
            <div key={w}>⚠ {w}</div>
          ))}
        </div>
      )}
      {m.seo_keyword && (
        <p className="small">
          🔎 Search term people type on YouTube: <strong>{m.seo_keyword}</strong>
        </p>
      )}
      <h4>Titles (pick one)</h4>
      {m.titles.map((t, i) => {
        const notes = (t === meta.titles[i] ? meta.title_seo?.[i] : undefined) ?? [];
        return (
          <div key={i}>
            <div className="copy-row">
              <input
                value={t}
                onChange={(e) => setM({ ...m, titles: m.titles.map((x, j) => (j === i ? e.target.value : x)) })}
              />
              <span className={`small ${t.length > 60 ? "error-text" : "muted"}`} title="YouTube shows about 60 characters">{t.length}</span>
              <button className="link" onClick={() => onCopy(t)}>copy</button>
            </div>
            {meta.title_seo && t === meta.titles[i] && (
              <div className={`small seo-note ${notes.length ? "warn" : "ok"}`}>
                {notes.length ? `SEO: ${notes.join(" · ")}` : "✓ SEO ok – search term early, short enough"}
              </div>
            )}
          </div>
        );
      })}
      {!!m.thumb_hooks?.length && (
        <>
          <h4>Thumbnail hooks (text on the thumbnail)</h4>
          <p className="small muted">They add to the title instead of repeating it. Click "use" and the text goes into the thumbnail designer.</p>
          {m.thumb_hooks.map((h, i) => (
            <div key={i}>
              <div className="copy-row">
                <input value={h} onChange={(e) => setM({ ...m, thumb_hooks: m.thumb_hooks!.map((x, j) => (j === i ? e.target.value : x)) })} />
                <button className="link" onClick={() => {
                  window.dispatchEvent(new CustomEvent("use-thumb-hook", { detail: h }));
                  document.getElementById("step-thumb")?.scrollIntoView({ behavior: "smooth" });
                }}>use</button>
              </div>
              {!!meta.hook_seo?.[i]?.length && h === meta.thumb_hooks?.[i] && (
                <div className="small seo-note warn">{meta.hook_seo[i].join(" · ")}</div>
              )}
            </div>
          ))}
        </>
      )}
      <h4>Description</h4>
      <textarea rows={6} value={m.description} onChange={(e) => setM({ ...m, description: e.target.value })} />
      <h4>Chapters</h4>
      <textarea
        rows={Math.min(10, m.chapters.length + 1)}
        value={chaptersText}
        onChange={(e) =>
          setM({
            ...m,
            chapters: e.target.value
              .split("\n")
              .map((l) => l.match(/^\s*(\d+:\d{2}(?::\d{2})?)\s+(.*)$/))
              .filter(Boolean)
              .map((x) => ({ time: x![1], title: x![2] })),
          })
        }
      />
      <h4>Tags</h4>
      <AutoArea value={m.tags.join(", ")} onChange={(v) => setM({ ...m, tags: v.split(",").map((x) => x.trimStart()) })} />
      <h4>Hashtags</h4>
      <AutoArea value={m.hashtags.join(" ")} onChange={(v) => setM({ ...m, hashtags: v.split(/\s+/).filter(Boolean) })} />
      <div className="row-buttons">
        <button className="btn" disabled={busy} onClick={() => onSave(m)}>
          Save changes
        </button>
        <button className="btn ghost" onClick={() => onCopy(fullDesc)}>
          Copy description + chapters
        </button>
        <button className="btn ghost" onClick={() => onCopy(m.tags.join(", "))}>
          Copy tags
        </button>
      </div>
    </div>
  );
}

/** Textfeld, das so hoch wird wie sein Inhalt – alles sichtbar, nichts zum Scrollen. */
function AutoArea({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = `${el.scrollHeight + 2}px`;
    }
  }, [value]);
  return <textarea ref={ref} className="auto-area" rows={1} value={value} onChange={(e) => onChange(e.target.value)} />;
}
