import { useEffect, useRef, useState } from "react";
import { api, type TmGm1Opts, type TmState } from "./api";

const MIDDLES = ["I'LL CHANGE HOW YOU FEEL ABOUT", "I'LL CHANGE YOUR PERCEPTION ABOUT"];
const DEFAULTS: TmGm1Opts = {
  small: "give me 1 minute…", middle: MIDDLES[0], topic: "", side: "auto",
  size: 1, ypos: 0, zoom: 1, dx: 0, dy: 0, lighten: null,
};

/** The main design: her photo on one side, "give me 1 minute… / I'LL CHANGE HOW YOU FEEL ABOUT / TOPIC" on the other.
 *  Every change draws a new preview (big + feed size); the JPG is made on "Download". */
export function ThumbGm1({ wid, st, onState, onErr }: {
  wid: string; st: TmState; onState: (s: TmState) => void; onErr: (m: string | null) => void;
}) {
  const [o, setO] = useState<TmGm1Opts>(() => ({ ...DEFAULTS, ...(st.gm1_hint ?? {}), ...(st.gm1?.opts ?? {}) }));
  const [drawing, setDrawing] = useState(false);
  const [saving, setSaving] = useState(false);
  const seq = useRef(0);
  const g = st.gm1;
  const info = g?.info;
  const set = (patch: Partial<TmGm1Opts>) => setO((cur) => ({ ...cur, ...patch }));

  // live preview: a moment after the last change (and when the photo changes)
  useEffect(() => {
    if (!st.photo) return;
    const mine = ++seq.current;
    const t = window.setTimeout(async () => {
      setDrawing(true);
      try {
        const s = await api.tmGm1(wid, o);
        if (mine === seq.current) { onState(s); onErr(null); }
      } catch (e) {
        if (mine === seq.current) onErr((e as Error).message);
      } finally {
        if (mine === seq.current) setDrawing(false);
      }
    }, 280);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wid, o, st.photo, st.photo_v]);

  const download = async () => {
    setSaving(true);
    try {
      seq.current++;                                   // a preview still on its way must not overwrite the result
      const s = await api.tmGm1Final(wid, o);
      onState(s);
      onErr(null);
      const f = s.gm1?.final;
      if (f) {
        const a = document.createElement("a");
        a.href = `${api.tmFileUrl(wid, f.file)}?download=1`;
        a.download = f.file;
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
    } catch (e) {
      onErr((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  if (!st.photo) return <p className="small muted">Choose your photo above – the thumbnail appears right away.</p>;
  const side = info?.side ?? "left";
  const url = (n?: string) => (n ? api.tmFileUrl(wid, n) : undefined);
  const slider = (label: string, key: "size" | "ypos" | "zoom" | "dx" | "dy", min: number, max: number, step: number, title: string) => (
    <label className="gm1-slider" title={title}>
      <span>{label}</span>
      <input type="range" min={min} max={max} step={step} value={o[key]} onChange={(e) => set({ [key]: Number(e.target.value) })} />
    </label>
  );

  return (
    <div className="gm1">
      <div className="gm1-previews">
        <div className="gm1-big">
          {g?.preview ? <img src={url(g.preview)} alt="Thumbnail preview" /> : <div className="gm1-wait">Drawing your thumbnail …</div>}
          {drawing && <span className="tm-working small">updating …</span>}
        </div>
        <div className="gm1-small">
          {g?.small && <img src={url(g.small)} width={320} height={180} alt="Thumbnail in feed size" />}
          <span className="small muted">In the YouTube feed (320 px). Can you read the topic at a glance?</span>
          {g?.small && <img className="gm1-tiny" src={url(g.small)} width={168} height={94} alt="Thumbnail in sidebar size" />}
          <span className="small muted">Next to another video (168 px)</span>
        </div>
      </div>
      {!!info?.warnings.length && <div className="banner error small">⚠ {info.warnings.join(" ")}</div>}
      {!!info?.notes.length && <div className="small muted">ℹ {info.notes.join(" ")}</div>}

      <div className="gm1-form small">
        <label className="gm1-topic">Topic (the big lilac word)
          <input autoFocus value={o.topic} placeholder="e.g. ANXIETY or STARTING OVER" maxLength={40}
            onChange={(e) => set({ topic: e.target.value.toUpperCase() })} />
          <span className="muted">Short is best: 1–2 words. Write “/” where it should break.</span>
        </label>
        <label>Middle line (brown)
          <input value={o.middle} maxLength={80} onChange={(e) => set({ middle: e.target.value.toUpperCase() })} />
          <span className="hook-chips">
            {MIDDLES.map((m) => (
              <button key={m} type="button" className={`chip ${o.middle === m ? "on" : ""}`} onClick={() => set({ middle: m })}>{m}</button>
            ))}
          </span>
        </label>
        <label>Small line (italic)
          <input value={o.small} maxLength={60} onChange={(e) => set({ small: e.target.value })} />
        </label>
      </div>

      <div className="gm1-tune small">
        <div className="tm-move">
          <span>Text side</span>
          <span className="seg">
            {(["auto", "left", "right"] as const).map((k) => (
              <button key={k} type="button" className={o.side === k ? "on" : ""} onClick={() => set({ side: k })}>
                {k === "auto" ? `automatic (${side})` : k}
              </button>
            ))}
          </span>
          <button type="button" className="btn ghost small-btn" title="Flip – text to the other side, you to the other side"
            onClick={() => set({ side: side === "left" ? "right" : "left", dx: 0 })}>⇄ Flip sides</button>
        </div>
        <div className="gm1-sliders">
          {slider("Text size", "size", 0.6, 1.4, 0.02, "Text smaller / bigger – it never touches you and never leaves the picture")}
          {slider("Text up / down", "ypos", -1, 1, 0.02, "Move the text block up or down")}
          {slider("Photo zoom", "zoom", 0.7, 2.5, 0.02, "Make yourself bigger or smaller")}
          {slider("Photo left / right", "dx", -0.3, 0.3, 0.005, "Move your photo sideways")}
          {slider("Photo up / down", "dy", -0.3, 0.3, 0.005, "Move your photo up or down")}
          <label className="gm1-slider" title="A soft light veil behind the text only – never on you">
            <span>Lighten behind text{" "}
              <label className="check-line"><input type="checkbox" checked={o.lighten === null}
                onChange={(e) => set({ lighten: e.target.checked ? null : info?.lighten ?? 0 })} /> automatic</label>
            </span>
            <input type="range" min={0} max={0.85} step={0.05} disabled={o.lighten === null} value={o.lighten ?? info?.lighten ?? 0}
              onChange={(e) => set({ lighten: Number(e.target.value) })} />
          </label>
        </div>
        <button type="button" className="link" onClick={() => setO((cur) => ({ ...DEFAULTS, topic: cur.topic, middle: cur.middle, small: cur.small }))}>
          reset position and sizes
        </button>
      </div>

      <div className="row-buttons">
        <button className="btn" disabled={saving || !o.topic.trim()} onClick={download}>
          {saving ? "Making the JPG …" : !o.topic.trim() ? "Type your topic first" : "⬇ Download JPG (1920 × 1080)"}
        </button>
        {g?.final && (
          <span className="small muted">
            Saved: {g.final.width} × {g.final.height} · {Math.round(g.final.bytes / 1024)} KB (YouTube allows 2 MB) · also on your Desktop
            (SOCIAL MEDIA APP › Thumbnails). <a className="link" href={`${api.tmFileUrl(wid, g.final.file)}?download=1`} download={g.final.file}>download again</a>
          </span>
        )}
      </div>
      <p className="small muted">Your photo is only moved and cropped – colours and your face stay as they are.</p>
    </div>
  );
}
