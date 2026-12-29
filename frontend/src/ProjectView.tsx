import { displayName, useDemo } from "./demo";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { YoutubePackage } from "./YoutubePackage";
import { ReelPackage } from "./ReelPackage";
import { EffectsPanel } from "./EffectsPanel";
import { GiveMinutePanel } from "./give-minute/GiveMinutePanel";
import { GiveMinutePreview } from "./give-minute/GiveMinutePreview";
import { CutTimeline } from "./CutTimeline";
import { api, formatSize, formatTime, type CutType, type CutView, type Detection, type Project, type Transcript, type Word } from "./api";

interface FlatWord extends Word {
  i: number;
  seg: number;
}

const TYPE_LABEL: Record<CutType, string> = {
  retake: "Retake",
  signal: "Signal word",
  doppelt: "Doubled",
  fragment: "Broken off",
  fuellwort: "Filler word",
  blick: "Looking away",
  manuell: "Deleted by you",
};

const TEMPO_LABEL: Record<string, string> = { original: "keep all pauses", locker: "relaxed", normal: "normal", straff: "tight" };

const QUALITIES: Record<string, string> = {
  "1080": "1080p (recommended)",
  "2160": "4K (if the original is that big)",
  original: "Original resolution",
};

/** Index des letzten Elements mit start <= t (binäre Suche). */
function findAt<T>(list: T[], t: number, start: (x: T) => number): number {
  let lo = 0;
  let hi = list.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (start(list[mid]) <= t) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
}

/** Zu einem Schritt scrollen (ohne die #/p/…-Adresse der App zu ändern). */
export function ProjectView({ id }: { id: string }) {
  const [project, setProject] = useState<Project | null>(null);
  const demo = useDemo();
  const srcToOutRef = useRef<(t: number) => number>((t) => t);
  const [panel, setPanel] = useState<string>(() => { try { return localStorage.getItem("cc-panel") || "cut"; } catch { return "cut"; } });
  const [gm1Open, setGm1Open] = useState(false);
  useEffect(() => { try { localStorage.setItem("cc-panel", panel); } catch { /* egal */ } }, [panel]);
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [cuts, setCuts] = useState<CutView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState(-1);
  const [time, setTime] = useState(0);
  const [outTime, setOutTime] = useState<number | null>(null);   // Zeit im fertigen Video (unten), falls dort pausiert
  const [follow, setFollow] = useState(true);
  const [preview, setPreview] = useState(true);
  const [sel, setSel] = useState<[number, number] | null>(null);
  const [busy, setBusy] = useState(false);
  const [quality, setQuality] = useState("1080");
  const [faceBox, setFaceBox] = useState<number[] | null>(null);
  // Fertiges Video gleich herunterladen (wie bei den Reels) – abschaltbar
  const [autoDl, setAutoDl] = useState(() => {
    try { return localStorage.getItem("final-browser-download") === "1"; } catch { return false; }
  });
  const [doneMsg, setDoneMsg] = useState<string | null>(null);
  const [makingReel, setMakingReel] = useState(false);
  const [previewBroken, setPreviewBroken] = useState(false);
  const [fixing, setFixing] = useState(false);
  const lastRender = useRef<string | undefined>(undefined);
  useEffect(() => {
    const r = project?.render;
    const before = lastRender.current;
    lastRender.current = r?.status;
    if ((before === "warteschlange" || before === "arbeitet") && r?.status === "fertig" && r.file) {
      if (autoDl) {
        const a = document.createElement("a");
        a.href = api.exportUrl(id, r.file);
        a.download = r.file;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setDoneMsg("Your video is ready ✓ – saved on your Desktop in SOCIAL MEDIA APP and downloaded in the browser.");
      } else {
        setDoneMsg(`Your video is ready ✓ – saved on your Desktop: SOCIAL MEDIA APP › ${project?.mode === "reel" ? "Reels" : "YouTube videos"}.`);
      }

    }
  }, [project?.render?.status, project?.render?.file, autoDl, id]);
  const [busyWith, setBusyWith] = useState<string | null>(null);
  // Beim Warten zeigen, womit die App gerade beschäftigt ist
  useEffect(() => {
    const waiting = project?.status === "warteschlange" || project?.render?.status === "warteschlange";
    if (!waiting) {
      setBusyWith(null);
      return;
    }
    const KIND: Record<string, string> = { rendern: "rendering", clip: "rendering a reel of", vorbereiten: "preparing" };
    const load = () =>
      api.queue().then((q) => {
        const main = q.running.find((r) => r.lane === "main" && r.project !== id);
        setBusyWith(main ? `${KIND[main.kind] ?? main.kind} "${main.name}" (since ${Math.floor(main.seconds / 60)} min)` : null);
      }).catch(() => {});
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [project?.status, project?.render?.status, id]);
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => { setOutTime(preview && cutMode ? srcToOutRef.current(time) : null); }, [time, preview]);  // eslint-disable-line react-hooks/exhaustive-deps
  // tell the reel timeline where the big video is (for "split here" / "add from here")
  useEffect(() => { window.dispatchEvent(new CustomEvent("cc-time", { detail: time })); }, [time]);
  // Reels: play only the reel's parts in the big video (no rendering) – sent by ClipsPanel
  useEffect(() => {
    let stop = false;
    const on = (e: Event) => {
      const segs = ((e as CustomEvent).detail?.segments ?? []) as number[][];
      const v = video.current;
      if (!v || !segs.length) return;
      stop = false;
      setPreview(false);
      let k = 0;
      v.currentTime = segs[0][0];
      void v.play();
      const tick = () => {
        if (stop || v.paused) return;
        if (v.currentTime >= segs[k][1] - 0.02) {
          k += 1;
          if (k >= segs.length) { v.pause(); return; }
          v.currentTime = segs[k][0];
        }
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    };
    window.addEventListener("cc-play-segments", on);
    return () => { stop = true; window.removeEventListener("cc-play-segments", on); };
  }, []);
  const textBox = useRef<HTMLDivElement>(null);
  const previewRef = useRef(preview);
  previewRef.current = preview;

  // ---------- Laden ----------
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    let haveTranscript = false;
    const load = async () => {
      try {
        const p = await api.project(id);
        if (!alive) return;
        setProject(p);
        if (p.status === "fertig" && !haveTranscript) {
          haveTranscript = true;
          setTranscript(await api.transcript(id));
          if (p.mode === "youtube" || p.mode === "reel") {
            setCuts(await api.cuts(id));
            api.blick(id).then((b) => setFaceBox(b.face_box)).catch(() => {});
          }
        }
        const rendering = p.render && (p.render.status === "warteschlange" || p.render.status === "arbeitet");
        if (p.status !== "fertig" && p.status !== "fehler") timer = setTimeout(load, 1500);
        else if (rendering) timer = setTimeout(load, 1000);
      } catch (e) {
        if (alive) setError((e as Error).message);
        timer = setTimeout(load, 3000);
      }
    };
    load();
    const kick = () => {
      clearTimeout(timer);
      load();
    };
    window.addEventListener("projekt-neu-laden", kick);
    return () => {
      alive = false;
      clearTimeout(timer);
      window.removeEventListener("projekt-neu-laden", kick);
    };
  }, [id]);

  const words = useMemo<FlatWord[]>(() => {
    if (!transcript) return [];
    const out: FlatWord[] = [];
    transcript.segments.forEach((s, seg) => s.words.forEach((w) => out.push({ ...w, i: out.length, seg })));
    return out;
  }, [transcript]);

  const flags = cuts?.evaluation.flags;
  const keep = cuts?.evaluation.keep;
  const cutMode = project?.mode === "youtube" && !!cuts;
  const reelMode = project?.mode === "reel" && !!cuts;
  const editMode = cutMode || reelMode;
  // Erst schneiden, dann Texte und Effekte: im Schnitt-Reiter ist das Bild sauber, die anderen Reiter öffnen sich
  // erst nach "My cut is finished"
  const cutDone = !cutMode || cuts?.cutlist.cut_done !== false;
  const cutting = cutMode && panel === "cut";
  const locked = (k: string) => !cutDone && (k === "effects" || k === "package");
  const gm1Live = gm1Open && panel === "effects" && cutDone && !!editMode && !!cuts;     // its live preview is the player then
  useEffect(() => { if (gm1Live) video.current?.pause(); }, [gm1Live]);

  // Wort → Erkennung (für Tooltip und "Schnitt zurücknehmen")
  const detOf = useMemo(() => {
    const m = new Map<number, Detection>();
    cuts?.cutlist.detections.forEach((d) => {
      for (let k = d.start; k < d.end; k++) if (!m.has(k) || d.active) m.set(k, d);
    });
    return m;
  }, [cuts]);

  // Buzzwords sind jetzt Effekte: Wörter markieren, die in einem Buzzword-Effekt stehen
  const buzzOf = useMemo(() => {
    const m = new Map<number, { start: number; end: number }>();
    const bz = (cuts?.cutlist.overlays ?? []).filter((o) => o.kind === "fx" && o.type === "buzzword");
    words.forEach((w) => {
      if (bz.some((o) => w.s >= o.start - 0.05 && w.s < o.start + 0.6)) m.set(w.i, { start: w.i, end: w.i + 1 });
    });
    return m;
  }, [cuts, words]);

  // Untertitel-Zeilen für die Vorschau (gleiche Regeln wie beim Rendern)
  const subLines = useMemo(() => {
    if (!flags || !words.length) return [] as { start: number; end: number; text: string }[];
    const maxChars = project?.info && project.info.height > project.info.width ? 26 : 42;
    const out: { start: number; end: number; text: string }[] = [];
    let cur: FlatWord[] = [];
    const push = () => {
      if (cur.length) out.push({ start: cur[0].s, end: cur[cur.length - 1].e + 0.15, text: cur.map((w) => w.w).join(" ") });
      cur = [];
    };
    for (const w of words) {
      if (flags[w.i]) continue;
      const text = [...cur, w].map((x) => x.w).join(" ");
      if (cur.length && text.length > maxChars) push();
      cur.push(w);
      if (/[.!?…]$/.test(w.w) || (/[,;:]$/.test(w.w) && text.length > maxChars * 0.6)) push();
    }
    push();
    return out;
  }, [flags, words, project?.info]);

  const pauseAfter = useMemo(() => {
    const m = new Map<number, CutView["evaluation"]["pauses"][number]>();
    cuts?.evaluation.pauses.forEach((p) => m.set(p.after, p));
    return m;
  }, [cuts]);

  // ---------- Abspielen: aktuelles Wort, Schnitte überspringen ----------
  useEffect(() => {
    const v = video.current;
    if (!v) return;
    let raf = 0;
    const tick = () => {
      let t = v.currentTime;
      if (previewRef.current && keep && keep.length && !v.paused) {
        const k = findAt(keep, t + 0.001, (x) => x[0]);
        const inside = k >= 0 && t < keep[k][1];
        if (!inside) {
          const next = keep[k + 1];
          if (next) {
            v.currentTime = next[0];
            t = next[0];
          } else {
            v.pause();
          }
        }
      }
      setTime(t);
      if (!v.paused) setOutTime(null);   // oberes Video läuft: dessen Zeit gilt
      if (words.length) {
        const f = findAt(words, t, (w) => w.s);
        setCurrent(f >= 0 && t <= words[f].e + 0.3 ? f : -1);
      }
      if (!v.paused) raf = requestAnimationFrame(tick);
    };
    const start = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(tick);
    };
    v.addEventListener("play", start);
    v.addEventListener("seeked", tick);
    v.addEventListener("timeupdate", tick);
    return () => {
      cancelAnimationFrame(raf);
      v.removeEventListener("play", start);
      v.removeEventListener("seeked", tick);
      v.removeEventListener("timeupdate", tick);
    };
  }, [words, keep, project?.step]);

  useEffect(() => {
    if (!follow || current < 0 || !textBox.current) return;
    const el = textBox.current.querySelector<HTMLElement>(`[data-i="${current}"]`);
    if (!el) return;
    const box = textBox.current.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    if (r.top < box.top + 40 || r.bottom > box.bottom - 40) el.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [current, follow]);

  const seek = (t: number, play = true) => {
    const v = video.current;
    if (!v) return;
    v.currentTime = Math.max(0, t - 0.05);
    if (play) void v.play();
  };

  // ---------- Schnitte ändern ----------
  const run = useCallback(
    async (fn: () => Promise<CutView>) => {
      setBusy(true);
      try {
        // Sicherung: antwortet der Motor nicht, wird der Editor nach 45 s wieder freigegeben (nichts bleibt grau)
        const timeout = new Promise<never>((_, rej) => setTimeout(() => rej(new Error(
          "The engine did not answer. Please look at the black window for an error, then press F5 and try again.")), 45000));
        setCuts(await Promise.race([fn(), timeout]));
        setError(null);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  const selWords = sel ? Array.from({ length: sel[1] - sel[0] + 1 }, (_, k) => sel[0] + k) : [];
  const selHasCut = !!flags && selWords.some((k) => flags[k]);
  const selDet = sel && sel[0] === sel[1] ? detOf.get(sel[0]) : sel ? detOf.get(sel[0]) : undefined;
  // nur wenn genau der ganze Vorschlag markiert ist – ein einzelnes Wort darin wird nur als Wort behandelt
  const selDetExact = selDet && sel && sel[0] === selDet.start && sel[1] === selDet.end - 1 ? selDet : undefined;

  const deleteSel = () => sel && run(() => api.cutWords(id, selWords, true));
  const restoreSel = () => {
    if (!sel) return;
    if (selDetExact && selDetExact.active) return run(() => api.toggleCut(id, selDetExact.id, false));
    return run(() => api.cutWords(id, selWords, false));
  };

  /** ganzer Satz um Wort i: bis zum letzten Satzzeichen davor / bis zum nächsten Satzzeichen (innerhalb des Absatzes) */
  const sentenceOf = (i: number): [number, number] => {
    const end = /[.!?…]["»”)]*$/;
    let a = i, b = i;
    while (a > 0 && words[a - 1].seg === words[i].seg && !end.test(words[a - 1].w)) a--;
    while (b < words.length - 1 && words[b + 1].seg === words[i].seg && !end.test(words[b].w)) b++;
    return [a, b];
  };
  const paragraphOf = (seg: number): [number, number] | null => {
    const idx = words.filter((w) => w.seg === seg).map((w) => w.i);
    return idx.length ? [idx[0], idx[idx.length - 1]] : null;
  };
  /** Text mit der Maus markiert (über mehrere Wörter/Sätze ziehen) → diese Wörter auswählen */
  const onTextMouseUp = () => {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !textBox.current) return;
    const spanOf = (n: Node | null): HTMLElement | null => {
      let el: Node | null = n;
      while (el && !(el instanceof HTMLElement && el.dataset.i)) el = el.parentNode;
      return el as HTMLElement | null;
    };
    let a = spanOf(selection.anchorNode), b = spanOf(selection.focusNode);
    if (!a || !b) {   // Markierung beginnt/endet zwischen Wörtern: nächstgelegene Wörter im markierten Bereich
      const spans = Array.from(textBox.current.querySelectorAll<HTMLElement>("span[data-i]")).filter((el) => selection.containsNode(el, true));
      if (!spans.length) return;
      a = spans[0];
      b = spans[spans.length - 1];
    }
    const i = Number(a.dataset.i), j = Number(b.dataset.i);
    if (i === j) return;
    setSel([Math.min(i, j), Math.max(i, j)]);
    selection.removeAllRanges();
  };

  const onWordClick = (w: FlatWord, ev: React.MouseEvent) => {
    if (ev.detail >= 2) {   // Doppelklick: ganzer Satz
      setSel(sentenceOf(w.i));
      window.getSelection()?.removeAllRanges();
      return;
    }
    if (window.getSelection && !window.getSelection()!.isCollapsed) return;   // gerade mit der Maus markiert
    if (ev.shiftKey && sel) {
      setSel([Math.min(sel[0], w.i), Math.max(sel[1], w.i)]);
      return;
    }
    setSel([w.i, w.i]);  // immer nur dieses eine Wort; ganze Vorschläge über den Link in der Leiste
    seek(w.s, false);
  };

  // Tastatur: Entf = löschen, Strg+Z = rückgängig, Leertaste = abspielen
  useEffect(() => {
    if (!cutMode) return;
    const on = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if ((e.key === "Delete" || e.key === "Backspace") && sel) {
        e.preventDefault();
        if (selHasCut) void restoreSel();
        else void deleteSel();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (cuts?.can_undo) void run(() => api.undo(id));
      } else if (e.key === " " && video.current) {
        e.preventDefault();
        if (video.current.paused) void video.current.play();
        else video.current.pause();
      } else if (e.key === "Escape") setSel(null);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  });

  /** Zeit im fertigen (geschnittenen) Video → Zeit im Original (über die behaltenen Stellen und Tempo-Bereiche) */
  const outToSrc = (t: number): number => {
    const keep = cuts?.evaluation.keep ?? [];
    const speed = cuts?.cutlist.speed ?? [];
    let acc = 0;
    for (const [a, b] of keep) {
      // Stück in Teilstücke mit eigenem Tempo zerlegen
      const marks = [a, b, ...speed.flatMap((r) => [r.start, r.end]).filter((x) => x > a && x < b)].sort((x, y) => x - y);
      for (let k = 0; k < marks.length - 1; k++) {
        const s0 = marks[k], s1 = marks[k + 1];
        const f = speed.find((r) => s0 >= r.start - 1e-6 && s1 <= r.end + 1e-6)?.factor ?? 1;
        const len = (s1 - s0) / f;
        if (t <= acc + len) return s0 + (t - acc) * f;
        acc += len;
      }
    }
    return keep.length ? keep[keep.length - 1][1] : t;
  };

  /** Zeit im Original → Zeit im fertigen Video (Gegenstück zu outToSrc) */
  const srcToOut = (t: number): number => {
    const keep = cuts?.evaluation.keep ?? [];
    const speed = cuts?.cutlist.speed ?? [];
    let acc = 0;
    for (const [a, b] of keep) {
      const marks = [a, b, ...speed.flatMap((r) => [r.start, r.end]).filter((x) => x > a && x < b)].sort((x, y) => x - y);
      for (let k = 0; k < marks.length - 1; k++) {
        const s0 = marks[k], s1 = marks[k + 1];
        const f = speed.find((r) => s0 >= r.start - 1e-6 && s1 <= r.end + 1e-6)?.factor ?? 1;
        if (t <= s1) return acc + Math.max(0, t - s0) / f;
        acc += (s1 - s0) / f;
      }
    }
    return acc;
  };

  srcToOutRef.current = srcToOut;
  // ---- live effects in the big video (no rendering): the saved effects are drawn on the cut video by the server
  const hashOf = (x: unknown) => { const str = JSON.stringify(x); let h = 0; for (let k = 0; k < str.length; k++) h = (h * 31 + str.charCodeAt(k)) | 0; return (h >>> 0).toString(36); };
  const fxItems = (cuts?.cutlist.overlays ?? []).filter((o) => o.on && o.kind === "fx");
  // effects that overlap in time get their own row in the effect track (none hides another)
  const fxLanes = (() => {
    const ends: number[] = [];
    const lane: Record<string, number> = {};
    for (const o of [...fxItems].sort((a, b) => a.start - b.start)) {
      let k = ends.findIndex((e) => e <= o.start + 0.01);
      if (k < 0) { k = ends.length; ends.push(0); }
      ends[k] = o.end;
      lane[o.id] = k;
    }
    return { lane, n: Math.max(1, ends.length) };
  })();
  const liveNow = fxItems.filter((o) => time >= o.start && time < o.end).pop();
  const liveFx = liveNow ? { id: liveNow.id, start: liveNow.start, v: hashOf([liveNow, cuts?.evaluation.keep]) } : null;
  const liveRef = useRef<HTMLVideoElement>(null);
  const syncLive = () => {
    const lv = liveRef.current, v = video.current;
    if (!lv || !v || !liveFx) return;
    const want = srcToOut(time) - srcToOut(liveFx.start);
    if (Math.abs(lv.currentTime - want) > 0.3) lv.currentTime = Math.max(0, want);
    if (v.paused && !lv.paused) lv.pause();
    if (!v.paused && lv.paused) void lv.play().catch(() => {});
  };
  useEffect(syncLive);
  // build the live previews in the background so they are ready when you get there
  const fxKey = hashOf([fxItems, cuts?.evaluation.keep]);
  useEffect(() => {
    let stop = false;
    (async () => {
      for (const o of fxItems) {
        if (stop) return;
        try { await fetch(`/api/projects/${id}/effects/live/${o.id}?v=${hashOf([o, cuts?.evaluation.keep])}`); } catch { /* egal */ }
      }
    })();
    return () => { stop = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fxKey]);

  // ---------- Rendern ----------
  const startRender = async () => {
    if (reelMode && !(cuts?.cutlist.overlays ?? []).some((o) => o.on)) {
      if (!confirm("No hook and no text in the video. Tip: \"Create with Claude\" in the reel package below. Render anyway?")) return;
    }
    try {
      const p = await api.render(id, quality);
      setProject(p);
      window.dispatchEvent(new Event("projekt-neu-laden"));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (error && !project)
    return (
      <div className="page">
        <div className="banner error">{error}</div>
      </div>
    );
  if (!project) return <div className="page muted">Loading …</div>;

  const ready = project.status === "fertig";
  const portrait = project.info ? project.info.height > project.info.width : false;
  const counts: Partial<Record<CutType, number>> = {};
  cuts?.cutlist.detections.forEach((d) => d.active && (counts[d.type] = (counts[d.type] ?? 0) + 1));
  if (cuts?.cutlist.manual.cut.length) counts.manuell = cuts.cutlist.manual.cut.length;
  const suggestions = cuts?.cutlist.detections.filter((d) => !d.active).length ?? 0;
  const pausesCut = cuts?.evaluation.pauses.filter((p) => !p.kept && !p.noise).length ?? 0;
  const noisesCut = cuts?.evaluation.pauses.filter((p) => !p.kept && p.noise).length ?? 0;
  const oldDur = cuts?.evaluation.old_duration ?? project.info?.duration ?? 0;
  const newDur = cuts?.evaluation.new_duration ?? 0;
  // removed parts with their reason (pause / slip of the tongue / no eye contact / filler / by you) – display only
  const removed = (() => {
    const keepL = cuts?.evaluation.keep ?? [];
    const flags = cuts?.evaluation.flags ?? [];
    const duration = project.info?.duration ?? 0;
    if (!keepL.length || !duration) return [] as { a: number; b: number; why: string; range?: boolean }[];
    const gaps: [number, number][] = [];
    let t = 0;
    for (const [a, b] of keepL) { if (a - t > 0.05) gaps.push([t, a]); t = b; }
    if (duration - t > 0.05) gaps.push([t, duration]);
    // parts she cut out by time are "by you" (range), the rest of each gap keeps its automatic reason
    const mine = cuts?.cutlist.time_cuts ?? [];
    const out: { a: number; b: number; why: string; range?: boolean }[] = [];
    for (const [g0, g1] of gaps) {
      let parts: [number, number][] = [[g0, g1]];
      for (const [m0, m1] of mine) {
        if (m1 <= g0 || m0 >= g1) continue;
        out.push({ a: Math.max(g0, m0), b: Math.min(g1, m1), why: "manual", range: true });
        parts = parts.flatMap(([a, b]) => [[a, Math.min(b, m0)], [Math.max(a, m1), b]] as [number, number][]).filter(([a, b]) => b - a > 0.03);
      }
      for (const [a, b] of parts) {
        const fl = words.filter((w) => (w.s + w.e) / 2 >= a && (w.s + w.e) / 2 <= b).map((w) => flags[w.i]).filter(Boolean) as string[];
        const why = fl.includes("blick") ? "gaze" : fl.some((f) => ["retake", "doppelt", "fragment", "signal"].includes(f)) ? "slip"
          : fl.includes("fuellwort") ? "filler" : fl.includes("manuell") ? "manual" : "pause";
        out.push({ a, b, why });
      }
    }
    return out;
  })();
  const removedSum = (k: string) => removed.filter((r) => r.why === k).reduce((x, r) => x + (r.b - r.a), 0);
  const duration = project.info?.duration ?? 0;
  const r = project.render;
  const rendering = r && (r.status === "warteschlange" || r.status === "arbeitet");

  // Position in der neuen (geschnittenen) Zeit
  let newTime = 0;
  if (keep) {
    for (const [a, b] of keep) {
      if (time >= b) newTime += b - a;
      else {
        if (time > a) newTime += time - a;
        break;
      }
    }
  }

  return (
    <div className={`page review ${editMode && cuts ? "cc-page" : ""}`}>
      <div className="review-head">
        <a title="Back – to all projects" href="#/" className="link">
          ← All projects
        </a>
        <h2>{displayName(project.name, project.original_name, demo)}</h2>
        {project.info && (
          <span className="muted small">
            {formatTime(project.info.duration)} · {project.info.width}×{project.info.height} · {Math.round(project.info.fps)} fps
          </span>
        )}
      </div>
      {project.from_idea && project.idea_note && <div className="banner error small">⚠ {project.idea_note}</div>}
      {project.from_idea && project.status === "fertig" && !project.idea_note && (
        <div className="banner small">✓ Claude wrote the texts from your idea and added text effects – watch the preview, change anything below, then “Render reel”.</div>
      )}

      {error && <div className="banner error">{error}</div>}

      {!ready && (
        <div className={`banner ${project.status === "fehler" ? "error" : ""}`}>
          {project.status === "fehler" ? (
            <>
              ⚠ {project.error}{" "}
              <button className="link" onClick={() => api.retry(id).then(setProject)}>
                try again
              </button>
            </>
          ) : (
            <>
              <progress value={project.progress} max={1} /> {project.message} · total {Math.round(project.progress * 100)} %
              {busyWith && <div className="small">The app is first finishing: {busyWith}. Your video starts right after.</div>}
            </>
          )}
        </div>
      )}

      <div className={`review-grid ${portrait ? "portrait" : ""} ${editMode && cuts ? "cc-workspace" : ""}`}>
        <div className="player card">
          {/* "Give me 1 minute" open: its live preview takes the place of the normal player and timeline (both stay mounted) */}
          {gm1Live && <GiveMinutePreview pid={id} />}
          <div style={{ display: gm1Live ? "none" : "contents" }}>
          {project.step !== "pruefen" && project.step !== "ton" && project.step !== "vorschau" && project.info ? (
            <div className="video-wrap">
              {liveFx && !cutting && (
                <video key={liveFx.id + liveFx.v} ref={liveRef} className="fx-live" src={`/api/projects/${id}/effects/live/${liveFx.id}?v=${liveFx.v}`}
                  muted playsInline preload="auto" style={{ opacity: 0 }}
                  onLoadedData={(e) => { syncLive(); e.currentTarget.style.opacity = "1"; }}
                  onError={(e) => { e.currentTarget.style.display = "none"; }} />
              )}
              <video ref={video} src={api.proxyUrl(id, project.preview_v)} controls preload="auto" playsInline
                onError={() => setPreviewBroken(true)} onLoadedMetadata={() => setPreviewBroken(false)} />
              {previewBroken && (
                <div className="banner error small">
                  ⚠ The browser can't play the preview of this video.{" "}
                  <button className="btn small-btn" disabled={fixing} onClick={async () => {
                    setFixing(true);
                    try {
                      setProject(await api.rebuildPreview(id));
                      setPreviewBroken(false);
                    } catch (e) {
                      setError((e as Error).message);
                    } finally {
                      setFixing(false);
                    }
                  }}>{fixing ? "Rebuilding the preview … (about a minute)" : "Fix preview"}</button>
                </div>
              )}
              {editMode && (preview || reelMode) && cuts && !cutting && <TextOverlay time={time} cuts={cuts} words={words} subLines={subLines} faceBox={faceBox} portrait={portrait} />}
            </div>
          ) : (
            <div className="player-placeholder muted">Creating preview video …</div>
          )}

          {cutMode && keep && duration > 0 && (
            <>
              <label className="preview-toggle small">
                <input type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} /> Play preview with cuts
                <span className="muted"> · {preview ? `${formatTime(newTime)} / ${formatTime(newDur)}` : `${formatTime(time)} / ${formatTime(duration)}`}</span>
              </label>
              <CutTimeline id={id} cuts={cuts!} duration={duration} time={time} fps={project.info?.fps ?? 25} keep={keep}
                removed={removed} busy={busy} run={run} stripV={project.preview_v}
                onSeek={(t) => { if (video.current) { video.current.pause(); video.current.currentTime = Math.max(0, Math.min(duration, t)); } }}
                onTouch={() => setSel(null)} fx={cutting ? [] : fxItems.map((o) => ({ id: o.id, start: o.start, end: o.end, type: o.type ?? "", lane: fxLanes.lane[o.id] ?? 0 }))} fxNow={liveFx?.id}
                onFx={(fid, start) => { setPanel("effects"); seek(start, false); window.dispatchEvent(new CustomEvent("cc-select-fx", { detail: fid })); }} />
              <div className="rm-legend small">
                {([["pause", "Pauses"], ["slip", "Slips / retakes"], ["gaze", "No eye contact"], ["filler", "Filler words"], ["manual", "Removed by you"]] as const)
                  .filter(([k]) => removedSum(k) > 0).map(([k, label]) => (
                    <span key={k}><i className={`rm-dot rm-${k}`} /> {label} <span className="muted">−{removedSum(k) < 60 ? `${removedSum(k).toFixed(1)} s` : formatTime(removedSum(k))}</span></span>
                  ))}
              </div>
              {demo && oldDur > 0 && (
                <div className="demo-compare">
                  <div><span className="muted small">Before</span><strong>{formatTime(oldDur)}</strong></div>
                  <span className="demo-arrow">→</span>
                  <div><span className="muted small">After</span><strong className="after">{formatTime(newDur)}</strong></div>
                  <span className="demo-save">−{Math.round((1 - newDur / oldDur) * 100)} %</span>
                  <a className="btn small-btn" href={`#/thumbnail/${id}`}>Make the thumbnail →</a>
                </div>
              )}
            </>
          )}

          {transcript && (
            <p className="small muted facts-line">
              {transcript.language === "de" ? "German" : transcript.language === "en" ? "English" : transcript.language}
              {" · "}{words.length} words{" · "}{words.filter((w) => w.p < 0.5).length} unsure
              {" · "}speech recognition: {transcript.model} ({transcript.device})
              {" · "}<button className="link" disabled={fixing} title="Makes the preview video sharper (720p). Takes a few minutes – the finished render is always full quality."
                onClick={async () => { setFixing(true); try { setProject(await api.rebuildPreview(id)); } catch (e) { setError((e as Error).message); } finally { setFixing(false); } }}>
                {fixing ? "making a sharper preview …" : "preview blurry? make it sharper"}</button>
            </p>
          )}
          </div>

        </div>

        <div className="cc-side">
          {editMode && cuts && (
            <div className="cc-tabs" role="tablist">
              {([["cut", cutMode ? "✂ Cut" : "📝 Texts"], ["effects", "✨ Effects"], ["render", "🎬 Render"],
                 ...(cutMode || reelMode ? [["package", cutMode ? "📦 Reels & texts" : "📦 Reel package"]] : [])] as [string, string][]).map(([k, label]) => (
                <button key={k} role="tab" aria-selected={panel === k} className={`${panel === k ? "on" : ""} ${locked(k) ? "locked" : ""}`}
                  title={locked(k) ? "Finish your cut first" : undefined} onClick={() => setPanel(k)}>{label}{locked(k) ? " 🔒" : ""}</button>
              ))}
            </div>
          )}
          <div className="cc-panel" hidden={!!editMode && !!cuts && panel !== "cut"}>
            {editMode && cuts && <AskClaude id={id} onCuts={setCuts} canUndo={cuts.can_undo} />}
            {cutMode && cuts && (
              <div className={`cut-step ${cutDone ? "done" : ""}`}>
                {cutDone ? (
                  <>
                    <span><strong>✓ Cut finished.</strong> <span className="muted small">Texts and effects sit on this cut. You can still change the cut.</span></span>
                    <button className="link" disabled={busy} onClick={() => void run(() => api.cutDone(id, false))}>cut again without texts</button>
                  </>
                ) : (
                  <>
                    <span><strong>Step 1: cut.</strong> <span className="muted small">Texts and effects come after the cut is finished, so nothing is in your way here.</span></span>
                    <button className="btn" disabled={busy} onClick={() => void run(async () => { const v = await api.cutDone(id, true); setPanel("effects"); [15000, 45000, 90000].forEach((ms) => setTimeout(() => { void api.cuts(id).then(setCuts).catch(() => {}); }, ms)); return v; })}>
                      ✓ My cut is finished → texts &amp; effects
                    </button>
                  </>
                )}
              </div>
            )}
            {cutMode && cuts && (
              <div className="card cut-bar">
                <div className="cut-stats">
                  <span className="big">
                    {formatTime(oldDur)} → <strong>{formatTime(newDur)}</strong>
                  </span>
                  <span className="muted small">{oldDur ? `${Math.round((1 - newDur / oldDur) * 100)} % shorter` : ""}</span>
                </div>
                <div className="legend small">
                  {(Object.keys(TYPE_LABEL) as CutType[]).map((t) =>
                    counts[t] ? (
                      <span key={t} className={`chip cut-${t}`}>
                        {TYPE_LABEL[t]}: {counts[t]}
                      </span>
                    ) : null,
                  )}
                  {pausesCut > 0 && <span className="chip cut-pause">Pauses shortened: {pausesCut}</span>}
                  {noisesCut > 0 && <span className="chip cut-fuellwort">Sounds without words: {noisesCut}</span>}
                  {suggestions > 0 && <span className="chip suggestion">Suggestions: {suggestions}</span>}
                </div>
                {cutMode && <TimeCutBox id={id} cuts={cuts} time={time} clips={project.clip_starts ?? []} busy={busy}
                  onSeek={(t) => seek(t, false)} run={run} />}
                <div className="tempo" role="radiogroup" aria-label="Tempo">
                  <span className="small muted">Tempo</span>
                  {(["original", "locker", "normal", "straff"] as const).map((t) => (
                    <button
                      key={t}
                      role="radio"
                      aria-checked={cuts.cutlist.settings.tempo === t}
                      className={cuts.cutlist.settings.tempo === t ? "on" : ""}
                      disabled={busy}
                      onClick={() => run(() => api.cutSettings(id, { tempo: t }))}
                    >
                      {TEMPO_LABEL[t]}
                    </button>
                  ))}
                </div>
                <div className="cut-actions">
                  <button className="btn ghost" disabled={!cuts.can_undo || busy} onClick={() => run(() => api.undo(id))} title="Ctrl+Z">
                    ↶ Undo
                  </button>
                </div>
              </div>
            )}

        <div className="card transcript-card" id="step-cut">
          <div className="transcript-toolbar">
            <h3>Transcript</h3>
            <label className="small">
              <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> follow along
            </label>
          </div>
          {cutMode ? (
            <p className="muted small hint">
              <span className="demo cut-retake">Struck through</span> = gets cut, <span className="demo suggestion">dashed</span> = suggestion.
              Click a word to select it. <strong>Drag with the mouse</strong> over several sentences, <strong>double-click</strong> for a whole
              sentence, <strong>✂</strong> next to the time cuts a whole paragraph. <kbd>Del</kbd> deletes, <kbd>Ctrl+Z</kbd> undoes.
            </p>
          ) : reelMode ? (
            <p className="muted small hint">
              Nothing gets cut here. Click a word → <strong>"★ Make buzzword"</strong>: it pops up in the reel.
              You set the hook card in the "Reel package" below.
            </p>
          ) : (
            <p className="muted small hint">
              Click a word to jump there in the video. <span className="unsure">Dotted</span> = speech recognition was unsure.
            </p>
          )}

          {editMode && sel && (
            <div className="action-bar">
              <div className="small">
                <strong>"{selWords.slice(0, 12).map((k) => words[k]?.w).join(" ")}{selWords.length > 12 ? " …" : ""}"</strong>
                {selDetExact && <div className="muted">{selDetExact.active ? selDetExact.reason : `Suggestion: ${selDetExact.reason}`}</div>}
                {cutMode && (
                  <div className="muted">
                    Select: <button title="Whole sentence – select the complete sentence" className="link" onClick={() => {
                      const a2 = sentenceOf(sel[0])[0], b2 = sentenceOf(sel[1])[1];
                      setSel([a2, b2]);
                    }}>whole sentence{sel[0] !== sel[1] ? "s" : ""}</button>
                    {" · "}<button className="link" onClick={() => {
                      const p1 = paragraphOf(words[sel[0]].seg), p2 = paragraphOf(words[sel[1]].seg);
                      if (p1 && p2) setSel([p1[0], p2[1]]);
                    }}>whole paragraph</button>
                    {" · "}{selWords.length} words, {Math.round(words[sel[1]].e - words[sel[0]].s)} s
                  </div>
                )}
                {!selDetExact && selDet && cutMode && selDet.end - selDet.start > 1 && (
                  <div className="muted">
                    Part of a {selDet.active ? "cut" : "suggestion"} ({selDet.end - selDet.start} words).{" "}
                    <button className="link" onClick={() => setSel([selDet.start, selDet.end - 1])}>select the whole part</button>
                  </div>
                )}
              </div>
              <div className="action-buttons">
                {!cutMode ? null : selDetExact && !selDetExact.active ? (
                  <button className="btn" disabled={busy} onClick={() => run(() => api.toggleCut(id, selDetExact.id, true))}>
                    Accept suggestion (cut)
                  </button>
                ) : selHasCut ? (
                  <button className="btn" disabled={busy} onClick={restoreSel}>
                    Undo this cut
                  </button>
                ) : (
                  <button className="btn danger" disabled={busy} onClick={deleteSel}>
                    Delete
                  </button>
                )}
                {!selHasCut && (
                  <button
                    className="btn ghost"
                    disabled={busy}
                    onClick={() => run(() => api.buzzword(id, sel[0], sel[1] + 1, !buzzOf.has(sel[0])))}
                    title="Shown in the video as an animated text pop-up"
                  >
                    {buzzOf.has(sel[0]) ? "★ Remove buzzword" : "★ Make buzzword"}
                  </button>
                )}
                <button title="Listen – play this part" className="btn ghost" onClick={() => seek(words[sel[0]].s)}>
                  ▶ Listen
                </button>
                {cutMode && (
                  <button className="btn ghost" disabled={busy || makingReel}
                    title="A reel from exactly this part (rounded to whole sentences). Claude writes hook, texts and caption."
                    onClick={async () => {
                      setMakingReel(true);
                      try {
                        const r = await api.ownClip(id, sel[0], sel[1]);
                        window.dispatchEvent(new CustomEvent("clips-updated", { detail: r.new }));
                        setTimeout(() => document.getElementById(`clip-${r.new}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 400);
                        if (r.note) setError(`The reel is made, but Claude could not write the texts: ${r.note}`);
                      } catch (e) {
                        setError((e as Error).message);
                      } finally {
                        setMakingReel(false);
                      }
                    }}>
                    {makingReel ? "Making the reel …" : `🎬 Make a reel from this (${Math.round(words[sel[1]].e - words[sel[0]].s)} s)`}
                  </button>
                )}
                <span className="speed-btns small" title="Time-lapse / slow motion for the selected words">
                  Speed:
                  {[0.25, 0.5, 2, 4, 8].map((f) => (
                    <button title="Speed – play slower or faster to check the cut" key={f} className="link" disabled={busy} onClick={() => {
                      const a = words[sel[0]].s, b = words[sel[1]].e;
                      const rest = (cuts?.cutlist.speed ?? []).filter((r) => r.end <= a || r.start >= b);
                      run(() => api.setSpeed(id, [...rest, { start: a, end: b, factor: f, mute: f > 2 }]));
                    }}>{f < 1 ? (f === 0.25 ? "¼×" : "½×") : `${f}×`}</button>
                  ))}
                </span>
                <button className="link" onClick={() => setSel(null)}>
                  close
                </button>
              </div>
            </div>
          )}

          <div className={`transcript ${cutMode ? "editing" : ""}`} ref={textBox} onMouseUp={editMode ? onTextMouseUp : undefined}>
            {!transcript && <p className="muted">The transcript appears here as soon as it is ready.</p>}
            {transcript && !transcript.segments.length && (
              <p className="muted">Nobody speaks in this clip. Write your idea in the reel package below – the texts are made from it.</p>
            )}
            {transcript?.segments.map((s, si) => (
              <p key={si} className="segment">
                <button className="time" onClick={() => seek(s.s)} title="Jump here">
                  {formatTime(s.s)}
                </button>
                {cutMode && (() => {
                  const pr = paragraphOf(si);
                  if (!pr) return null;
                  const allCut = !!flags && words.filter((w) => w.seg === si).every((w) => flags[w.i]);
                  return (
                    <button className="para-cut" disabled={busy} title={allCut ? "Bring this whole paragraph back" : "Cut this whole paragraph"}
                      onClick={() => run(() => api.cutWords(id, Array.from({ length: pr[1] - pr[0] + 1 }, (_, k) => pr[0] + k), !allCut))}>
                      {allCut ? "↺" : "✂"}
                    </button>
                  );
                })()}
                {words
                  .filter((w) => w.seg === si)
                  .map((w) => {
                    const f = flags?.[w.i] ?? null;
                    const d = detOf.get(w.i);
                    const isSugg = !f && d && !d.active;
                    const pause = pauseAfter.get(w.i);
                    const cls = [
                      "word",
                      w.i === current ? "current" : "",
                      !cutMode && w.p < 0.5 ? "unsure" : "",
                      f ? `cut cut-${f}` : "",
                      isSugg ? "suggestion" : "",
                      sel && w.i >= sel[0] && w.i <= sel[1] ? "selected" : "",
                      buzzOf.has(w.i) && !f ? "buzz" : "",
                      (cuts?.cutlist.speed ?? []).some((r) => w.s >= r.start - 0.01 && w.e <= r.end + 0.01) ? "speed" : "",
                    ].join(" ");
                    const title = f
                      ? f === "manuell"
                        ? "Deleted by you"
                        : d?.reason ?? TYPE_LABEL[f]
                      : isSugg
                        ? `Suggestion: ${d!.reason}`
                        : `${formatTime(w.s)} · confidence: ${Math.round(w.p * 100)} %`;
                    return (
                      <Fragment key={w.i}>
                        <span data-i={w.i} className={cls} onClick={(e) => onWordClick(w, e)} title={title}>
                          {w.w}
                        </span>{" "}
                        {cutMode && pause && (
                          <button
                            className={`pause ${pause.kept ? "kept" : ""}`}
                            disabled={busy}
                            title={
                              pause.noise
                                ? pause.kept
                                  ? "Sound (e.g. \"mh\") stays. Click: cut it out"
                                  : "Sound without a word (e.g. \"mh\", \"meah\") gets cut out. Click: keep"
                                : pause.kept
                                  ? "Pause stays. Click: shorten"
                                  : "Pause gets shortened. Click: keep"
                            }
                            onClick={() => run(() => api.setPause(id, pause.after, !pause.kept))}
                          >
                            {pause.noise ? "🔊 Sound" : "⏸"} {pause.length.toFixed(1)} s
                          </button>
                        )}
                      </Fragment>
                    );
                  })}
              </p>
            ))}
          </div>

          {cutMode && cuts && (
            <CutSettingsPanel
              settings={cuts.cutlist.settings}
              busy={busy}
              onSave={(s) => run(() => api.cutSettings(id, s))}
              onReset={() => confirm("Discard all your changes and detect again?") && run(() => api.resetCuts(id))}
            />
          )}
        </div>
          </div>
          {editMode && cuts && (
            <>
              {!cutDone && (panel === "effects" || panel === "package") && (
                <div className="cc-panel">
                  <section className="card cut-first">
                    <h3>First finish your cut</h3>
                    <p className="muted">Texts, effects and reels are placed on the finished cut. That way nothing shifts when you still remove a pause or a sentence.</p>
                    <div className="row">
                      <button className="btn" disabled={busy} onClick={() => void run(() => api.cutDone(id, true))}>✓ My cut is finished</button>
                      <button className="link" onClick={() => setPanel("cut")}>← back to the cut</button>
                    </div>
                  </section>
                </div>
              )}
              <div className="cc-panel" hidden={panel !== "effects" || !cutDone}>
                {gm1Open ? (
                  <GiveMinutePanel pid={id} cutKey={JSON.stringify([cuts.evaluation.keep, cuts.evaluation.flags.map((f) => (f ? 1 : 0)).join("")])} onClose={() => setGm1Open(false)} />
                ) : (
                  <section className="card gm1-entry">
                    <div>
                      <h3>Give me 1 minute</h3>
                      <p className="small muted">Your 1-minute motivation look for this video: word pops next to your head, giant words behind you,
                        brown cutaway cards, the countdown timer. The app suggests the whole plan from your words, shows test stills and
                        renders only after your OK.</p>
                    </div>
                    <button className="btn" onClick={() => setGm1Open(true)}>Open “Give me 1 minute”</button>
                  </section>
                )}
                <div hidden={gm1Open}>
                {<EffectsPanel id={id} cuts={cuts} onCuts={setCuts} time={time} outTime={outTime} toSrc={cutMode ? outToSrc : undefined} toOut={cutMode ? srcToOut : undefined} onSeek={(t) => seek(t, false)}
                  keep={cutMode ? cuts.evaluation.keep : undefined} />}
                </div>
                    </div>
              <div className="cc-panel" hidden={panel !== "package" || !cutDone}>
          {cutMode && <YoutubePackage id={id} />}
                {reelMode && cuts && <ReelPackage id={id} cuts={cuts} onCuts={setCuts} time={time} duration={duration} />}
              </div>
              <div className="cc-panel" hidden={panel !== "render"}>
          {editMode && (
            <div className="render-box" id="step-render">
              <h3>{reelMode ? "Render reel" : "Final render"}</h3>
              <p className="small muted">
                {reelMode
                  ? "Length, pace, format and sound stay exactly as in the original. Only your texts are added. Under 30 MB."
                  : "The finished video is only created when you click here. Your original stays unchanged."}
              </p>
              {cuts && (
                <div className="render-options small">
                  {!reelMode && (
                  <>
                  <label>
                    <input type="checkbox" checked={cuts.cutlist.render_options.zoom} disabled={busy} onChange={(e) => run(() => api.renderOptions(id, { zoom: e.target.checked }))} />{" "}
                    Zoom change at cuts (100/108/115 %)
                  </label>
                  <label>
                    <input type="checkbox" checked={cuts.cutlist.render_options.loudness} disabled={busy} onChange={(e) => run(() => api.renderOptions(id, { loudness: e.target.checked }))} />{" "}
                    Even out loudness (−14 LUFS for YouTube)
                  </label>
                  <label>
                    <input type="checkbox" checked={cuts.cutlist.render_options.denoise} disabled={busy} onChange={(e) => run(() => api.renderOptions(id, { denoise: e.target.checked }))} />{" "}
                    Reduce noise
                  </label>
                  <label>
                    <input type="checkbox" checked={!!cuts.cutlist.render_options.declick} disabled={busy} onChange={(e) => run(() => api.renderOptions(id, { declick: e.target.checked }))} />{" "}
                    Remove mouth clicks (lip smacks, "Schmatzen")
                  </label>
                  </>
                  )}
                  <label>
                    Subtitles{" "}
                    <select value={cuts.cutlist.render_options.subtitles} disabled={busy} onChange={(e) => run(() => api.renderOptions(id, { subtitles: e.target.value as "aus" }))}>
                      <option value="aus">none</option>
                      <option value="srt">only as SRT file</option>
                      <option value="einbrennen">burn into the video (+ SRT)</option>
                    </select>
                  </label>
                  {cuts.cutlist.render_options.subtitles === "einbrennen" && (
                    <label>
                      <input type="checkbox" checked={cuts.cutlist.render_options.karaoke} disabled={busy} onChange={(e) => run(() => api.renderOptions(id, { karaoke: e.target.checked }))} />{" "}
                      Karaoke (spoken word turns purple)
                    </label>
                  )}
                </div>
              )}
              <div className="render-row">
                {!reelMode && (
                <select value={quality} onChange={(e) => setQuality(e.target.value)} disabled={!!rendering}>
                  {Object.entries(QUALITIES).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
                )}
                <button className="btn" onClick={startRender} disabled={!!rendering || busy || !newDur}>
                  {reelMode ? "Render reel" : "Final render"}
                </button>
              </div>
              {rendering && r && (
                <div className="small">
                  <progress value={r.progress} max={1} /> {r.message}{" "}
                  <button className="link danger" onClick={async () => {
                    if (!confirm("Cancel this render? The half-finished video is deleted.")) return;
                    try { setProject(await api.cancelRender(id)); } catch (e) { setError((e as Error).message); }
                  }}>✕ Cancel</button>
                </div>
              )}
              {r?.status === "abgebrochen" && <div className="small muted">Render cancelled.</div>}
              {doneMsg && !rendering && <div className="banner small">{doneMsg}</div>}
              <label className="small check-line">
                <input type="checkbox" checked={autoDl} onChange={(e) => {
                  setAutoDl(e.target.checked);
                  try { localStorage.setItem("final-browser-download", e.target.checked ? "1" : "0"); } catch { /* egal */ }
                }} />{" "}
                Also download it in the browser (it is always saved on your Desktop in “SOCIAL MEDIA APP”)
              </label>
              <button className="link" onClick={() => api.openOutbox(reelMode ? "reels" : "youtube").catch(() => {})}>
                📁 Open the {reelMode ? "Reels" : "YouTube videos"} folder
              </button>
              {r?.status === "fehler" && <div className="small error-text">⚠ {r.error}</div>}
              {!!project.exports?.length && (
                <ul className="exports small">
                  {[...project.exports].reverse().map((x) => (
                    <li key={x.file}>
                      <a className="link" href={api.exportWatchUrl(id, x.file)} target="_blank" rel="noreferrer">▶ watch</a>{" "}
                      <a href={api.exportUrl(id, x.file)} download>
                        ⬇ {x.file}
                      </a>
                      <span className="muted">
                        {" "}
                        · {formatTime(x.duration)} · {formatSize(x.size)}
                      </span>
                      {x.fingerprint && cuts?.fingerprint && x.fingerprint !== cuts.fingerprint && (
                        <div className="export-old">⚠ Made before your last changes (cuts, effects or their times) – render again to get them.</div>
                      )}
                    </li>
                  ))}
                  <li>
                    <button className="link" onClick={() => api.openFolder(id).catch((e) => setError(e.message))}>
                      Open export folder
                    </button>
                  </li>
                </ul>
              )}
            </div>
          )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function TextOverlay({
  time,
  cuts,
  words,
  subLines,
  faceBox,
  portrait,
}: {
  time: number;
  cuts: CutView;
  words: FlatWord[];
  subLines: { start: number; end: number; text: string }[];
  faceBox: number[] | null;
  portrait: boolean;
}) {
  const o = cuts.cutlist.render_options;
  const sub = o.subtitles === "einbrennen" ? subLines.find((l) => time >= l.start && time <= l.end) : undefined;
  const buzz = cuts.cutlist.buzzwords.find((b) => {
    const s = words[b.start]?.s ?? 0;
    const e = Math.max(s + 1.8, (words[b.end - 1]?.e ?? 0) + 0.8);
    return time >= s && time <= e;
  });
  const fb = faceBox ?? [0.3, 0.1, 0.7, 0.5];
  const hook = (cuts.cutlist.overlays ?? []).find((h) => h.on && h.kind !== "yt" && h.kind !== "fx" && time >= h.start && time <= h.end);
  const yt = (cuts.cutlist.overlays ?? []).find((h) => h.on && h.kind === "yt" && time >= h.start && time <= h.end);
  const fxNow = (cuts.cutlist.overlays ?? []).find((h) => h.on && h.kind === "fx" && time >= h.start && time <= h.end);
  const right = (fb[0] + fb[2]) / 2 < 0.55;
  const sideStyle: React.CSSProperties = right
    ? { left: `${Math.min(80, (fb[2] + 0.05) * 100)}%`, top: `${Math.max(18, ((fb[1] + fb[3]) / 2) * 100)}%` }
    : { right: `${100 - Math.max(20, (fb[0] - 0.05) * 100)}%`, top: `${Math.max(18, ((fb[1] + fb[3]) / 2) * 100)}%`, alignItems: "flex-end" };
  const chestStyle: React.CSSProperties = { left: `${((fb[0] + fb[2]) / 2) * 100}%`, top: `${Math.min(80, Math.max(56, (fb[3] + 0.26) * 100))}%` };
  const accent = (t: string) =>
    t.split(/(\*[^*]+\*)/).map((part, k) =>
      part.startsWith("*") && part.endsWith("*") ? <em key={k}>{part.slice(1, -1)}</em> : <span key={k}>{part}</span>,
    );
  const hookTop = !faceBox || fb[1] * 1920 > 280 + 300 ? 300 / 19.2 : Math.min(1250 - 300, fb[3] * 1920 + 40) / 19.2;
  const buzzStyle: React.CSSProperties = portrait
    ? { left: "50%", top: `${Math.min(62, Math.max((fb[3] + 0.04) * 100, 50))}%` }
    : { left: (fb[0] + fb[2]) / 2 < 0.5 ? "76%" : "24%", top: "42%" };
  const buzzText = buzz ? words.slice(buzz.start, buzz.end).map((w) => w.w.replace(/[.,!?;:…]+$/, "")).join(" ") : "";
  return (
    <div className="text-overlay" aria-hidden>
      {hook && (
        <span key={hook.id} className={`ov-hook anim-${hook.anim ?? "karte"}`} style={{ top: `${hookTop}%` }}>
          {hook.text.split(/(\*[^*]+\*)/).map((part, k) =>
            part.startsWith("*") && part.endsWith("*") ? <em key={k}>{part.slice(1, -1)}</em> : <span key={k}>{part}</span>,
          )}
        </span>
      )}
      {fxNow && (
        <span className="ov-fx-badge" title="Only a note while editing – the effect itself is in the final video. See its preview video in Effects.">
          ✦ effect here: {fxNow.type} (only a note – see preview in Effects)
        </span>
      )}
      {yt && (yt.style === "label" || yt.style === "quote") && (
        <span key={yt.id} className={`ov-yt ov-yt-${yt.style}`} style={chestStyle}>
          {yt.style === "label" ? yt.text.toUpperCase() : accent(yt.text)}
        </span>
      )}
      {yt && yt.style !== "label" && yt.style !== "quote" && (
        <div key={yt.id} className="ov-yt-side" style={sideStyle}>
          {yt.style === "number" && (
            <>
              <span className="ov-yt ov-yt-label">{yt.text.toUpperCase()}</span>
              <span className="ov-yt ov-yt-number">{yt.number}</span>
            </>
          )}
          {yt.style === "name" && (
            <>
              <span className="ov-yt ov-yt-name">{yt.text.split("|")[0]}</span>
              {yt.text.includes("|") && <span className="ov-yt ov-yt-title">{yt.text.split("|")[1]}</span>}
            </>
          )}
          {(yt.style === "sticker" || yt.style === "check") &&
            (yt.list ?? [])
              .filter((p) => time >= p.t)
              .map((p, k) => (
                <span key={k} className={`ov-yt ov-yt-sticker ${yt.style === "check" ? "check" : ""}`} style={{ rotate: k % 2 ? "1.5deg" : "-2deg" }}>
                  {yt.style === "sticker" ? p.text.toUpperCase() : p.text}
                </span>
              ))}
        </div>
      )}
      {buzz && !hook && !yt && (
        <span key={buzz.start} className="ov-buzz" style={buzzStyle}>
          {buzzText}
        </span>
      )}
      {sub && (
        <span className="ov-sub" style={{ top: portrait ? "70%" : "90%" }}>
          {sub.text}
        </span>
      )}
    </div>
  );
}

function CutSettingsPanel({
  settings,
  busy,
  onSave,
  onReset,
}: {
  settings: CutView["cutlist"]["settings"];
  busy: boolean;
  onSave: (s: Partial<CutView["cutlist"]["settings"]>) => void;
  onReset: () => void;
}) {
  const [signal, setSignal] = useState(settings.signal_words.join(", "));
  const [gap, setGap] = useState(settings.max_gap);
  useEffect(() => {
    setSignal(settings.signal_words.join(", "));
    setGap(settings.max_gap);
  }, [settings]);

  return (
    <details className="settings cut-settings">
      <summary>Settings for cut detection</summary>
      <div className="settings-grid">
        <div>
          <h4>Filler words</h4>
          <p className="small muted">Ticked = gets cut.</p>
          <div className="filler-list">
            {Object.entries(settings.fillers).map(([f, on]) => (
              <label key={f} className="small">
                <input type="checkbox" checked={on} disabled={busy} onChange={(e) => onSave({ fillers: { ...settings.fillers, [f]: e.target.checked } })} />{" "}
                {f}
              </label>
            ))}
          </div>
        </div>
        <div>
          <h4>Signal words for retakes</h4>
          <p className="small muted">If you say one of these on its own, the sentence before it gets removed. Separate with commas.</p>
          <textarea value={signal} onChange={(e) => setSignal(e.target.value)} rows={3} />
          <h4>Retake distance</h4>
          <p className="small muted">At most this many seconds of speaking may lie between the first attempt and the restart (thinking pauses do not count).</p>
          <input type="number" min={1} max={15} step={0.5} value={gap} onChange={(e) => setGap(Number(e.target.value))} /> seconds
          <div className="settings-buttons">
            <button className="btn" disabled={busy} onClick={() => onSave({ signal_words: signal.split(","), max_gap: gap })}>
              Apply
            </button>
            <button className="link danger" disabled={busy} onClick={onReset}>
              Reset everything
            </button>
          </div>
        </div>
      </div>
    </details>
  );
}

/** Selbst schneiden nach Zeit (auch Stellen ohne Sprechen) + Sprungmarken zu den einzelnen Clips. */
function TimeCutBox({ id, cuts, time, clips, busy, onSeek, run }: {
  id: string; cuts: CutView; time: number; clips: { n: number; t: number; name: string }[]; busy: boolean;
  onSeek: (t: number) => void; run: (fn: () => Promise<CutView>) => Promise<void>;
}) {
  const [from, setFrom] = useState<number | null>(null);
  const ranges = cuts.cutlist.time_cuts ?? [];
  return (
    <div className="time-cut small">
      {clips.length > 1 && (
        <span className="clip-marks">
          Clips:{" "}
          {clips.map((c) => (
            <button key={c.n} className="chip" onClick={() => onSeek(c.t)} title={`Jump to the start of video ${c.n}`}>
              ▶ {c.n} · {formatTime(c.t)}
            </button>
          ))}
        </span>
      )}
      <span>
        Cut by time (also parts without speech):{" "}
        {from == null ? (
          <button title="Start cut – the cut starts at the current position" className="btn ghost small-btn" disabled={busy} onClick={() => setFrom(time)}>✂ start cut here ({formatTime(time)})</button>
        ) : (
          <>
            from <strong>{formatTime(from)}</strong>{" "}
            <button title="End cut – the cut ends at the current position" className="btn small-btn" disabled={busy || time <= from} onClick={() => {
              const a = from;
              setFrom(null);
              void run(() => api.timeCuts(id, [...ranges, [a, time]]));
            }}>✂ cut until here ({formatTime(time)})</button>{" "}
            <button className="link" onClick={() => setFrom(null)}>cancel</button>
          </>
        )}
      </span>
      {!!ranges.length && (
        <span className="time-cut-list">
          {ranges.map(([a, b], k) => (
            <span key={k} className="chip cut-pause">
              <button title="Cut part – click to jump there" className="link" onClick={() => onSeek(a)}>{formatTime(a)}–{formatTime(b)}</button>{" "}
              <button className="link danger" disabled={busy} title="Bring this part back"
                onClick={() => run(() => api.timeCuts(id, ranges.filter((_, j) => j !== k)))}>✕</button>
            </span>
          ))}
        </span>
      )}
    </div>
  );
}

/** "Tell Claude what to change": in eigenen Worten – Claude ändert Effekte, Schnitte, Tempo direkt in der App. */
function AskClaude({ id, onCuts, canUndo }: { id: string; onCuts: (c: CutView) => void; canUndo: boolean }) {
  const [wish, setWish] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ message: string; done: string[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const go = async () => {
    setBusy(true);
    setErr(null);
    setRes(null);
    try {
      const r = await api.assistant(id, wish);
      onCuts(r.view);
      setRes({ message: r.message, done: r.done });
      setWish("");
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card ask-claude">
      <strong>✨ Tell Claude what to change</strong>
      <div className="ask-row">
        <textarea rows={2} value={wish} onChange={(e) => setWish(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && wish.trim() && !busy) { e.preventDefault(); void go(); } }}
          placeholder={'e.g. "a checklist when I list the 3 signs, on the right" · "cut the first 3 seconds" · "statement card MYTH 2 at 1:20" · "slow motion when I sit down" · "remove the purple label"'} />
        <button title="Do it – Claude changes the cut as you wrote" className="btn" disabled={busy || !wish.trim()} onClick={go}>{busy ? "Claude is working …" : "Do it"}</button>
      </div>
      {err && <div className="banner error small">{err}</div>}
      {res && (
        <div className="banner small">
          {res.message && <div>{res.message}</div>}
          {!!res.done.length && <div className="muted">Done: {res.done.join(" · ")}</div>}
          {!res.done.length && !res.message && <div>Nothing to change.</div>}
          {canUndo && !!res.done.length && (
            <button title="Undo – go back one step (press again for more)" className="link" onClick={async () => onCuts(await api.undo(id))}>↶ undo (press again for each step)</button>
          )}
        </div>
      )}
    </section>
  );
}
