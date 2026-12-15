import { setDemo, useDemo } from "./demo";
import { useEffect, useState } from "react";
import { api, type ClaudeStatus, type ImageGenSettings } from "./api";

export function Settings() {
  const [st, setSt] = useState<ClaudeStatus | null>(null);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.claudeSettings().then(setSt).catch((e) => setErr(e.message));
  }, []);

  const save = async () => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      setSt(await api.claudeSaveKey(key));
      setKey("");
      setMsg("Key checked and saved ✓ – Claude is ready.");
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <h2>Settings</h2>
      <RecordingMode />
      <section className="card settings-card">
        <h3>Claude (best texts)</h3>
        {st?.configured ? (
          st.valid === false ? (
            <div className="banner error small claude-bad">
              ⚠ {st.code === "billing" ? "This key works, but there is no credit left" : "This key is no longer valid"} ({st.masked}).
              <br />{st.problem}
              {st.code !== "billing" && <> Then paste the new key below and press Save.</>}
            </div>
          ) : st.valid === null && st.problem ? (
            <p className="status">Claude key saved ({st.masked}) – it could not be checked right now: {st.problem}{" "}
              <button className="link" onClick={() => api.claudeSettings(true).then(setSt).catch((e) => setErr(e.message))}>check again</button></p>
          ) : (
            <p className="status ok">✓ Claude is set up ({st.masked}){st.valid ? " – checked just now, the key works." : "."}</p>
          )
        ) : (
          <p className="muted">Not set up yet. One time, about 5 minutes:</p>
        )}
        <ol className="small steps">
          <li>
            Sign in at <a href="https://console.anthropic.com/" target="_blank" rel="noreferrer">console.anthropic.com</a> (the same e-mail
            as on claude.ai works).
          </li>
          <li>
            On the left <strong>"Billing"</strong> → add credit, e.g. <strong>$10</strong> (enough for about 100–200 reels). No subscription.
          </li>
          <li>
            On the left <strong>"API Keys"</strong> → <strong>"Create Key"</strong> → name e.g. "Video editor" → copy the key (starts with
            "sk-ant-").
          </li>
          <li>Paste it here and save. The app checks it right away.</li>
        </ol>
        <div className="key-row">
          <input
            type="password"
            value={key}
            placeholder="sk-ant-…"
            onChange={(e) => setKey(e.target.value)}
            autoComplete="off"
          />
          <button title="Save – check and save your settings" className="btn" disabled={busy || !key.trim()} onClick={save}>
            {busy ? "Checking …" : "Save"}
          </button>
        </div>
        {msg && <div className="banner small">{msg}</div>}
        {err && <div className="banner error small">⚠ {err}</div>}
        {st?.configured && (
          <button
            className="link danger"
            onClick={async () => {
              if (confirm("Delete the Claude key from this PC?")) setSt(await api.claudeDeleteKey());
            }}
          >
            Delete key
          </button>
        )}
        <p className="small muted">
          The key stays only on your PC (file <code>.env</code> in the app folder); it is sent nowhere except to Claude itself.
          Cost: about $0.05–0.10 per reel text, roughly $3–8 per month. You can see your usage on console.anthropic.com.
        </p>
      </section>
      <ImageGenSettingsCard />
      <PublishSettings />
    </div>
  );
}

/** Zugangsdaten zum Veröffentlichen der Brief-Karussells (GitHub für die Bild-Links, Metricool zum Planen). */
function PublishSettings() {
  const [st, setSt] = useState<Record<string, string>>({});
  const [vals, setVals] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.publishSettings().then(setSt).catch(() => {});
  }, []);
  const field = (k: string, label: string, secret: boolean, placeholder: string) => (
    <label className="small" key={k}>
      {label} {st[k] ? <span className="status ok">✓ {secret ? st[k] : "set"}</span> : null}
      <input type={secret ? "password" : "text"} value={vals[k] ?? (secret ? "" : st[k] ?? "")} placeholder={placeholder}
        autoComplete="off" onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
    </label>
  );
  return (
    <section className="card settings-card">
      <h3>Publishing (letter carousels)</h3>
      <p className="small muted">
        The app puts the finished slides into your GitHub repo <code>carinado93/app</code> (branch <code>carousel-media</code>, folder
        <code> media/letters/</code>, like before). Claude then schedules them with your Metricool connection and makes pictures with your
        Canva connection – no Metricool API plan needed. The token stays only on your PC in the <code>.env</code> file.
      </p>
      <ol className="small steps">
        <li>GitHub → Settings → Developer settings → <strong>Fine-grained tokens</strong> → Generate: only repository <code>carinado93/app</code>,
          permission <strong>Contents: Read and write</strong>. Copy the token.</li>
      </ol>
      <div className="publish-fields">
        {field("GITHUB_TOKEN", "GitHub token", true, "github_pat_…")}
        {field("GITHUB_MEDIA_BRANCH", "Branch in carinado93/app (optional)", false, "carousel-media")}
      </div>
      <button className="btn" onClick={async () => {
        setErr(null);
        try {
          setSt(await api.publishSettingsSave(vals));
          setVals({});
          setMsg("Saved ✓");
        } catch (e) {
          setErr((e as Error).message);
        }
      }}>Save</button>
      {msg && <div className="banner small">{msg}</div>}
      {err && <div className="banner error small">⚠ {err}</div>}
    </section>
  );
}

/** Welcher Dienst die KI-Hintergründe für den Thumbnail-Maker macht. Schlüssel bleibt nur in .env auf ihrem PC. */
function ImageGenSettingsCard() {
  const [st, setSt] = useState<ImageGenSettings | null>(null);
  const [key, setKey] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.imageGenSettings().then(setSt).catch((e) => setErr(e.message));
  }, []);
  const save = async (body: { provider?: string; higgsfield_key?: string }) => {
    setErr(null);
    try {
      setSt(await api.saveImageGenSettings(body));
      setMsg("Saved ✓");
      setKey("");
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  if (!st) return err ? <div className="banner error small">⚠ {err}</div> : null;
  return (
    <section className="card settings-card">
      <h3>Thumbnail backgrounds (AI images)</h3>
      <p className="small muted">Which service makes the backgrounds in the Thumbnail maker. Without internet the app always uses a blurred frame of your video.</p>
      {Object.entries(st.providers).map(([k, p]) => (
        <label key={k} className="check-line small">
          <input type="radio" name="imgprov" checked={st.provider === k} onChange={() => save({ provider: k })} />
          <strong>{p.label}</strong> <span className="muted">– {p.cost}</span>
        </label>
      ))}
      {st.provider === "higgsfield" && (
        <div className="publish-fields">
          <label className="small">
            Higgsfield API key (KEY-ID:SECRET from cloud.higgsfield.ai → API keys){" "}
            {st.higgsfield_key_set && <span className="status ok">✓ set</span>}
            <input type="password" autoComplete="off" value={key} placeholder="key-id:secret" onChange={(e) => setKey(e.target.value)} />
          </label>
          <button className="btn" disabled={!key.trim()} onClick={() => save({ higgsfield_key: key })}>Save key</button>
          {st.higgsfield_key_set && <button className="btn ghost" onClick={() => confirm("Delete the Higgsfield key from this PC?") && save({ higgsfield_key: "" })}>Delete key</button>}
        </div>
      )}
      <p className="small muted">The key stays only on your PC in the <code>.env</code> file. The price is shown before every generation.</p>
      {msg && <div className="banner small">{msg}</div>}
      {err && <div className="banner error small">⚠ {err}</div>}
    </section>
  );
}

/** Aufnahme-Modus für Bildschirmaufnahmen (nur Anzeige, nichts an Dateien oder Projekten wird geändert). */
function RecordingMode() {
  const on = useDemo();
  return (
    <section className="card settings-card">
      <h3>🎥 Recording mode (Aufnahme-Modus)</h3>
      <label className="check-line">
        <input type="checkbox" checked={on} onChange={(e) => setDemo(e.target.checked)} />{" "}
        <strong>Recording mode on</strong>
      </label>
      <p className="small muted">
        For screen recordings of the app: file paths, folder names, file names and your name are replaced by neutral
        names (e.g. “mein-video.mp4”), technical info and console output are hidden, steps fade in calmly.
        Only the display changes – your files, projects and settings stay exactly as they are.
        Also works with the address: <code>http://127.0.0.1:8000/?demo=1</code> (on) and <code>?demo=0</code> (off).
      </p>
    </section>
  );
}
