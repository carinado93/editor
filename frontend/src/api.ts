// Verbindung zum Python-Motor.

export type Mode = "youtube" | "reel" | "idee" | "kombi";

export interface VideoInfo {
  duration: number;
  size: number;
  width: number;
  height: number;
  fps: number;
  video_codec: string;
  has_audio: boolean;
}

export interface Project {
  id: string;
  name: string;
  mode: Mode;
  created: number;
  original_name: string;
  size: number;
  uploaded: number;
  status: "hochladen" | "warteschlange" | "arbeitet" | "fertig" | "fehler";
  step: string;
  progress: number;
  message: string;
  error: string | null;
  info: VideoInfo | null;
  settings: { model: string; language: string };
  transcript: { language: string; model: string; device: string; words: number } | null;
  idea_note?: string;
  manual_cut?: boolean;
  preview_v?: number;
  clip_starts?: { n: number; t: number; name: string }[];
  from_idea?: boolean;
  render?: { status: "warteschlange" | "arbeitet" | "fertig" | "fehler" | "abgebrochen"; progress: number; message: string; error: string | null; quality: string; file?: string };
  thumbnails?: { file: string; t: number }[];
  exports?: { file: string; duration: number; segments: number; size: number; quality: string; created: number; fingerprint?: string }[];
}

export type CutType = "retake" | "signal" | "doppelt" | "fragment" | "fuellwort" | "blick" | "manuell";

export interface Detection {
  id: string;
  type: Exclude<CutType, "manuell">;
  start: number;
  end: number;
  sure: boolean;
  reason: string;
  active: boolean;
}

export interface CutSettings {
  tempo: "locker" | "normal" | "straff" | "original";
  max_gap: number;
  signal_words: string[];
  fillers: Record<string, boolean>;
}

export interface YoutubeMeta {
  titles: string[];
  chapters: { time: string; title: string; t?: number }[];
  description: string;
  tags: string[];
  hashtags: string[];
  warnings?: string[];
  source?: string;
  seo_keyword?: string;
  thumb_hooks?: string[];
  title_seo?: string[][];
  hook_seo?: string[][];
}

export interface Overlay {
  id: string;
  kind: string;
  start: number;
  end: number;
  text: string;
  on: boolean;
  anim?: "pop" | "karte" | "wort" | "slide";
  /** nur YouTube-Animationen (kind "yt") */
  style?: "label" | "sticker" | "check" | "quote" | "number" | "name";
  number?: string;
  list?: { text: string; t: number }[];
  /** nur große Effekte (kind "fx") */
  type?: string;
  place?: "scene" | "side";
  title?: string;
  items?: string[];
  item_t?: number[];
  why?: string;
  /** Stativ-Tricks: leerer Raum, Posen (Original-Zeit), Verschwinden oder Auftauchen */
  bg_t?: number | null;
  pose_t?: number[];
  mode?: "vanish" | "appear";
  /** Größe des Effekts (1 = normal) */
  scale?: number;
  pos_x?: "auto" | "left" | "center" | "right";
  pos_y?: "auto" | "top" | "middle" | "bottom";
  nudge_x?: number;
  nudge_y?: number;
  card?: { x?: number; y?: number; s?: number };
  line_xy?: number[][];
  /** Textfarbe: white | pink | yellow | lilac | green */
  color?: string;
}

export interface EffectType {
  key: string;
  group: "A" | "B" | "C" | "D" | "E" | "T" | "S" | "V";
  label: string;
  places: ("scene" | "side")[];
}

export interface SpeedRange {
  start: number;
  end: number;
  factor: number;
  mute: boolean;
}

export interface ReelTexts {
  caption: string;
  hashtags: string[];
  cover_text: string;
  shorts_title: string;
  scenes?: string[];
  warnings?: string[];
}

export interface Clip {
  id: string;
  title: string;
  hook_text: string;
  texts?: string[];
  fx?: Overlay[];
  parts: number[][];
  pads?: number[][];
  segments: [number, number][];
  duration: number;
  why: string;
  caption: string;
  hashtags: string[];
  shorts_title: string;
  text: string;
  warnings?: string[];
  status: "vorschlag" | "warteschlange" | "arbeitet" | "fertig" | "fehler";
  progress?: number;
  message?: string;
  error?: string | null;
  file?: string;
  size?: number;
  srt?: string;
  subs?: boolean;
  own?: boolean;
}

export interface RenderOptions {
  zoom: boolean;
  loudness: boolean;
  denoise: boolean;
  subtitles: "aus" | "srt" | "einbrennen";
  karaoke: boolean;
  declick?: boolean;
}

export interface Pause {
  after: number;
  start: number;
  end: number;
  length: number;
  kept: boolean;
  noise?: boolean;
}

export interface TranslateRow { key: string; src: string; dst: string }

export interface CutView {
  cutlist: {
    settings: CutSettings;
    detections: Detection[];
    manual: { cut: number[]; keep: number[] };
    pause_keep: number[];
    buzzwords: { start: number; end: number }[];
    overlays?: Overlay[];
    speed?: SpeedRange[];
    fx_allowed?: string[];
    render_options: RenderOptions;
    time_cuts?: [number, number][];
    cut_done?: boolean;
    text_language?: string;
    texts_original?: Overlay[];
  };
  evaluation: { flags: (CutType | null)[]; keep: [number, number][]; pauses: Pause[]; new_duration: number; old_duration: number };
  can_undo: boolean;
  /** state of cuts + effects + times; a finished video with another one is older than her changes */
  fingerprint?: string;
}

export interface Word {
  w: string;
  s: number;
  e: number;
  p: number;
}

export interface Segment {
  s: number;
  e: number;
  text: string;
  words: Word[];
}

export interface Transcript {
  language: string;
  model: string;
  device: string;
  duration: number;
  segments: Segment[];
}

export interface SystemInfo {
  ffmpeg: boolean;
  video_encoder: string;
  gpu: boolean;
  default_model: string;
  models: Record<string, string>;
  modes: Record<Mode, string>;
  disk_free_gb: number;
}

export interface LetterSlide {
  lines: string[];
  bg: "cream" | "sage";
  image: string | null;
  motif: string;
  zoom: number;
  fx: number;
  fy: number;
  wants_art?: boolean;
}

export interface LetterPart {
  text: string;
  style: "storyteller" | "painted";
  acrylic: number;
  time: string;
  caption: string;
  slides: LetterSlide[];
  auto_split: boolean;
  files: string[];
  scheduled: { ok: boolean; waiting?: boolean; error?: string | null; planner?: string | null } | null;
}

export interface Letter {
  id: string;
  title: string;
  number: string;
  langs: string[];
  parts: Record<string, LetterPart[]>;
}

export interface LetterSummary {
  id: string;
  title: string;
  number: string;
  langs: string[];
}

export interface CarouselSlide {
  title: string;
  lines: string[];
}

export interface Carousel {
  id: string;
  topic: string;
  language: string;
  theme: string;
  cover_title: string;
  teaser: string;
  slides: CarouselSlide[];
  caption: string;
  hashtags: string[];
  files: string[];
}

export interface CarouselSummary {
  id: string;
  topic: string;
  cover_title: string;
  created: number;
  files: string[];
}

export interface PlanItem {
  id: string;
  date: string;
  type: "reel" | "carousel" | "youtube" | "letter" | "story";
  title: string;
  idea: string;
  account: string;
  status: "idea" | "doing" | "done";
}

export interface FxStyle {
  id: string;
  name: string;
  allowed: string[];
  wish: string;
  sizes: Record<string, number>;
  outro: boolean;
  render: Partial<Record<"zoom" | "loudness" | "denoise" | "declick" | "karaoke", boolean> & { subtitles: string }>;
}

export interface CoverPhoto {
  file: string;
  face: number[] | null;
}

export interface TmSpec {
  title1: string; title2: string; layout: string; behind: boolean; doodles: boolean; doodle_text: string;
  person?: { dx?: number; dy?: number; s?: number }; text?: { dx?: number; dy?: number; s?: number };
}
export interface TmVersion {
  id: string; prompt: string; bg: string; spec: TmSpec; png: string; layout_used: string; warnings: string[]; size: number;
}
export interface TmGm1Opts {
  small: string; middle: string; topic: string; side: "auto" | "left" | "right";
  size: number; ypos: number; zoom: number; dx: number; dy: number; lighten: number | null;
}
export interface TmGm1 {
  opts: TmGm1Opts; preview?: string; small?: string;
  info?: {
    side: "left" | "right"; lighten: number; contrast: Record<string, number>; topic_px_small: number; placeholder: boolean;
    warnings: string[]; notes: string[]; lines: { kind: string; text: string; size: number; box: number[] }[];
  };
  final?: { file: string; bytes: number; width: number; height: number; topic: string };
}
export interface TmState {
  gm1?: TmGm1; gm1_hint?: { topic?: string; middle?: string };
  cut_warnings?: string[];
  wid: string; name: string; has_video: boolean; cost: string; provider: string;
  photo?: string; cutout?: string; photo_source?: string; photo_v?: number;
  versions?: TmVersion[]; ideas?: { backgrounds: string[]; titles: string[][] }; fallback_used?: boolean;
}
export interface ImageGenSettings {
  provider: string; higgsfield_key_set: boolean;
  providers: Record<string, { label: string; cost: string; needs_key: boolean }>;
}

export interface StudioClip { id: string; name: string; file: string; thumb: string; analysed: boolean; info: VideoInfo & { fps: number }; must?: number[][]; never?: number[][] }
export interface StudioShot {
  clip: string; src_in: number; src_dur: number; t0: number; dur: number; speed: number; score: number; hero: boolean; transit: boolean; ramp?: string;
  adjust?: Record<string, number | Record<string, number>>; fx?: Record<string, number | boolean>; look?: string; strength?: number;
  xpos?: number; ypos?: number; zoom?: number; zoom_end?: number; stabilize?: string; auto?: Record<string, number>;
  mask?: { shape?: string; x?: number; y?: number; size?: number; rot?: number; feather?: number; invert?: boolean; adjust?: Record<string, number> };
  ai?: { bg?: string; remove?: number[] | null; color?: number[] };
}
export interface StudioTitle { enabled: boolean; font: string; size: number; spacing: number; spacing_start: number; y: number; color: number[]; animate: boolean; start: number; duration: number; anim_in: string; anim_out: string; youtube_card: boolean }
export interface StudioPlan { format: string; shots: StudioShot[]; texts?: { tpl: string; text: string; t0: number; dur: number }[]; transitions: { id: string; dur: number }[]; duration: number; warnings?: string[]; music: { title?: string; bpm?: number; source?: string }; fps: number; edited?: boolean }
export interface StudioSettings {
  format: "reel" | "youtube" | "youtube4k" | "both"; yt4k: boolean; length: number; minutes: number; location: string; subtitle: string;
  outro: { enabled: boolean; text: string; duration: number }; ramps: boolean; speedup: boolean; smooth_slowmo: boolean;
  transition: string; transition_dur: number;
  title: StudioTitle; grade: { look: string; strength: number; protect_skin: boolean; match: boolean; fx: Record<string, number | boolean>; stabilize: string };
  normalize: boolean; captions: { enabled: boolean; style: string; language: string; drop_fillers: boolean };
  music: { mode: "auto" | "file" | "own" | "none"; mood: string; file: string; gain_db: number; duck: boolean };
  keep_audio: boolean; codec: "h264" | "h265"; seed: number;
}
export interface StudioRender { file: string; width: number; height: number; fps: number; duration: number; size: number }
export interface StudioJob { kind: string; status: "waiting" | "running" | "done" | "error" | "cancelled"; progress: number; message: string; error: string | null }
export interface StudioProject {
  sid: string; name: string; clips: StudioClip[]; settings: StudioSettings;
  plans: Record<string, StudioPlan>;
  renders: Record<string, { preview?: StudioRender; final?: StudioRender }>; job: StudioJob | null; own_music?: { title: string; bpm: number };
}
export interface StudioMeta { projects: { sid: string; name: string; clips: number; has_final: boolean }[]; fonts: string[]; looks: string[]; lengths: number[]; moods: string[];
  transitions: Record<string, string>; ramps: Record<string, string>; anims_in: Record<string, string>; anims_out: Record<string, string>; templates: Record<string, string> }
export interface StudioTrack { file: string; title: string; bpm: number; duration: number; mood: string; license: string }

export interface Gm1Row {
  id: string; t0: number; t1: number; spoken: string; type: string; variant: string; effect: string; text: string; why: string;
  /** best moment to look at this row (shortly before it ends) */
  still_t: number;
  /** when its words are really spoken (cut timeline) – t0/t1 differ from this only when she moved the row */
  spoken_t0: number; spoken_t1: number;
  /** what appears on screen, in the order it appears; big = the giant / emphasised word(s) */
  screen: { t: number; text: string; big: boolean }[];
  /** problems found by the speech check (words not spoken here, too early, overlap …) */
  flags: string[]; moved: boolean; end_set: boolean;
  /** the words this effect is built from, as she can edit them (*word* = the big word); own_text = she changed them */
  say: string; own_text: boolean;
  /** her own size / position: scale (1 = as designed), dx / dy in % of the picture */
  adj: { scale: number; dx: number; dy: number }; own_look: boolean;
  /** the single pieces of the row (word block left / right, giant word, the two sides of a split card …) */
  pieces: { id: string; label: string; adj: { scale: number; dx: number; dy: number }; own: boolean }[];
  status: "proposed" | "accepted" | "deleted"; alts: { type: string; variant: string; why: string; label: string }[];
}
/** valid: true = checked and works, false = expired / deleted / no credit (see code + problem), null = not checked (e.g. no internet). */
export interface ClaudeStatus { configured: boolean; masked: string; model: string; valid: boolean | null; code: string; problem: string }
export interface Gm1Project {
  sid: string;
  video: { file: string; name: string; info: { width: number; height: number; duration: number; fps: number } } | null;
  n_words: number; words_source: string; sound: string; approved: boolean; claude: boolean; stale: boolean;
  source: { ready: boolean; reason?: string; duration?: number; cuts?: number; original_duration?: number; width?: number; height?: number;
    too_long?: boolean; other_effects?: number };
  based_on: { sig: string; cuts: number; duration: number; made: number } | null;
  combined: string[]; not_combined: string[];
  plan: { /** the countdown pill ("49 sec"): t0 = start (null = none), own = she set it, auto = end of the hook */
    timer: { t0: number | null; off: boolean; own: boolean; auto: number | null };
    rows: Gm1Row[]; source: string; notes: string[]; topic: string; checks: string[];
    /** why Claude was (not) used: code = no_key | auth | billing | network | timeout | unreadable | too_few | build | cut | … */
    llm?: { asked: boolean; ok: boolean; code: string; reason: string; attempts: number; filled: number } | null; menu: { type: string; variant: string; label: string }[] } | null;
  stills: { tile: string; frames: { t: number; file: string }[]; missing_masks: number; made: number } | null;
  /** live preview of the current plan: `file` = joined video; a window with shown=false is not up to date in it */
  preview: { file: string | null; version: number; width: number; height: number; duration: number; fps: number;
    windows: { t0: number; t1: number; ready: boolean; shown: boolean; key: string }[]; done: number; total: number; complete: boolean;
    working: boolean; now: number | null; error: string | null; detail?: string | null; last_seconds: number | null } | null;
  result: { video: string; checks: { name: string; ok: boolean; value: string }[]; missing_masks: number;
    sound: { file: string; mode: string; sounds: number; per_minute: number } | null } | null;
  extras: { thumbnail: string; thumb_source: string; thumb: { bytes: number }; made: number; titles: string[]; description: string;
    hashtags: string[]; tags: string[]; source: string; warnings: string[] } | null;
  photo: { file: string; name: string } | null;
  job: { kind?: string; status?: string; progress: number; message?: string; error?: string | null };
}

/** Phone access, start with the PC, automatic updates (Settings). */
export interface RemoteSettings {
  phone: boolean; has_password: boolean; auto_update: boolean; keep_awake: boolean;
  autostart: { possible: boolean; on: boolean };
  /** the engine really listens on the home network right now */
  listening: boolean; addresses: { kind: "home" | "everywhere"; url: string }[];
  /** false = this page is open on the phone: settings are read-only there */
  on_this_pc: boolean;
}

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new Error("No connection to the engine. Is the black start.bat window still open?");
  }
  if (res.status === 401 && !url.startsWith("/api/remote/login")) {      // on the phone: the login has run out
    window.location.href = "/login";
    throw new Error("Please log in again.");
  }
  if (!res.ok) {
    let msg = `Error ${res.status}`;
    try {
      const body = await res.json();
      msg = body.fehler || body.detail || msg;
    } catch {
      /* keine JSON-Antwort */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  system: () => call<SystemInfo>("/api/system"),
  claudeSettings: (force = false) => call<ClaudeStatus>(`/api/einstellungen/claude${force ? "?force=1" : ""}`),
  claudeSaveKey: (key: string) =>
    call<ClaudeStatus>("/api/einstellungen/claude", { ...json({ key }), method: "PUT" }),
  claudeDeleteKey: () => call<ClaudeStatus>("/api/einstellungen/claude", { method: "DELETE" }),
  claudeChat: (messages: { role: string; content: string }[], language: string) =>
    call<{ text: string }>("/api/claude/chat", json({ messages, language })),
  reelTextsClaude: (id: string, idea: string, language: string) =>
    call<{ texts: ReelTexts; full_caption: string; cuts?: CutView & { warnings?: string[] } }>(`/api/projects/${id}/reel-texte/claude`, json({ idea, language })),
  youtubeTextsClaude: (id: string) =>
    call<{ prompt: string; meta: YoutubeMeta; full_description: string }>(`/api/projects/${id}/youtube-texte/claude`, { method: "POST" }),
  updateStatus: (force = false) =>
    call<{ current: string; available: boolean; behind: number; can_update: boolean; reason: string }>(`/api/update/status${force ? "?force=true" : ""}`),
  updateNow: () => call<{ ok: boolean; version: string }>("/api/update", { method: "POST" }),
  version: () => call<{ version: string }>("/api/version"),
  projects: () => call<Project[]>("/api/projects"),
  ideaReelNew: () => call<{ draft: string }>("/api/idea-reel", { method: "POST" }),
  ideaReelPhoto: (draft: string, k: number, file: File) => call<{ ok: boolean }>(`/api/idea-reel/${draft}/photo/${k}`, { method: "PUT", body: file }),
  ideaReelBuild: (draft: string, body: { name: string; idea: string; seconds: number; language: string }) =>
    call<Project>(`/api/idea-reel/${draft}/build`, json(body)),
  plan: () => call<{ items: PlanItem[] }>("/api/plan"),
  planAdd: (it: Partial<PlanItem>) => call<{ items: PlanItem[] }>("/api/plan", json(it)),
  planUpdate: (id: string, patch: Partial<PlanItem>) => call<{ items: PlanItem[] }>(`/api/plan/${id}`, { ...json(patch), method: "PUT" }),
  planDelete: (id: string) => call<{ items: PlanItem[] }>(`/api/plan/${id}`, { method: "DELETE" }),
  planWeek: (engine: string, body: { start: string; focus: string; counts: Record<string, number>; language: string }) =>
    call<{ items: PlanItem[] }>(`/api/plan/week/${engine}`, json(body)),
  planExtract: (engine: string, text: string, language: string) => call<{ items: PlanItem[] }>(`/api/plan/extract/${engine}`, json({ text, language })),
  styles: () => call<{ styles: FxStyle[] }>("/api/styles"),
  styleSave: (st: Omit<FxStyle, "id">) => call<{ styles: FxStyle[] }>("/api/styles", json(st)),
  styleDelete: (sid: string) => call<{ styles: FxStyle[] }>(`/api/styles/${sid}`, { method: "DELETE" }),
  openOutbox: (kind = "") => call<{ folder: string }>(`/api/outbox/open?kind=${kind}`, { method: "POST" }),
  letters: () => call<{ letters: LetterSummary[] }>("/api/letters"),
  letterNew: (title: string, number: string, langs: string[]) => call<Letter>("/api/letters", json({ title, number, langs })),
  letter: (lid: string) => call<Letter>(`/api/letter/${lid}`),
  letterMeta: (lid: string, patch: { title?: string; number?: string }) => call<Letter>(`/api/letter/${lid}`, { ...json(patch), method: "PUT" }),
  letterDelete: (lid: string) => call<{ letters: LetterSummary[] }>(`/api/letter/${lid}`, { method: "DELETE" }),
  letterPart: (lid: string, lang: string, idx: number, patch: Partial<LetterPart>) =>
    call<Letter>(`/api/letter/${lid}/${lang}/${idx}`, { ...json(patch), method: "PUT" }),
  letterPreviewUrl: (lid: string, lang: string, idx: number, k: number, v: string) => `/api/letter/${lid}/${lang}/${idx}/preview/${k}?v=${encodeURIComponent(v)}`,
  letterImage: (lid: string, lang: string, idx: number, k: number, file: File) =>
    call<Letter>(`/api/letter/${lid}/${lang}/${idx}/image/${k}`, { method: "PUT", body: file }),
  letterImageDelete: (lid: string, lang: string, idx: number, k: number) =>
    call<Letter>(`/api/letter/${lid}/${lang}/${idx}/image/${k}`, { method: "DELETE" }),
  letterPrompt: (lid: string, lang: string, idx: number, k: number) => call<{ prompt: string }>(`/api/letter/${lid}/${lang}/${idx}/prompt/${k}`),
  letterSuggest: (lid: string, lang: string, engine: string) => call<Letter>(`/api/letter/${lid}/suggest/${engine}?lang=${lang}`, { method: "POST" }),
  letterRender: (lid: string) => call<Letter>(`/api/letter/${lid}/render`, { method: "POST" }),
  letterZip: (lid: string) => `/api/letter/${lid}/zip`,
  letterSend: (lid: string) => call<{ letter: Letter; sentence: string }>(`/api/letter/${lid}/send`, { method: "POST" }),
  letterPictures: (lid: string) => call<{ letter: Letter; sentence: string }>(`/api/letter/${lid}/pictures`, { method: "POST" }),
  letterSync: (lid: string) => call<{ letter: Letter; pictures: number; scheduled: number }>(`/api/letter/${lid}/sync`, { method: "POST" }),
  publishSettings: () => call<Record<string, string>>("/api/einstellungen/publish"),
  publishSettingsSave: (values: Record<string, string>) => call<Record<string, string>>("/api/einstellungen/publish", { ...json({ values }), method: "PUT" }),
  carousels: () => call<{ carousels: CarouselSummary[] }>("/api/carousels"),
  carouselDraft: (engine: string, body: { topic: string; points: number; language: string; project: string }) =>
    call<Carousel>(`/api/carousels/${engine}`, json(body)),
  carousel: (cid: string) => call<Carousel>(`/api/carousel/${cid}`),
  carouselEdit: (cid: string, patch: Partial<Carousel>) => call<Carousel>(`/api/carousel/${cid}`, { ...json(patch), method: "PUT" }),
  carouselDelete: (cid: string) => call<{ carousels: CarouselSummary[] }>(`/api/carousel/${cid}`, { method: "DELETE" }),
  carouselFile: (cid: string, name: string) => `/api/carousel/${cid}/file/${encodeURIComponent(name)}`,
  carouselZip: (cid: string) => `/api/carousel/${cid}/zip`,
  project: (id: string) => call<Project>(`/api/projects/${id}`),
  transcript: (id: string) => call<Transcript>(`/api/projects/${id}/transcript`),
  create: (body: { name: string; mode: Mode; filename: string; size: number; model: string; language: string }) =>
    call<Project>("/api/projects", json(body)),
  combineNew: () => call<{ draft: string }>("/api/combine", { method: "POST" }),
  combineChunk: (draft: string, k: number, name: string, offset: number, chunk: Blob) =>
    call<{ uploaded: number }>(`/api/combine/${draft}/clip/${k}?name=${encodeURIComponent(name)}&offset=${offset}`, { method: "PUT", body: chunk }),
  combinePlan: (description: string, names: string[]) =>
    call<{ transitions: string[]; note: string }>("/api/combine/plan/claude", json({ description, names })),
  remote: () => call<RemoteSettings>("/api/remote"),
  remoteSave: (body: { phone?: boolean; password?: string; auto_update?: boolean; keep_awake?: boolean; autostart?: boolean }) =>
    call<RemoteSettings & { restarting?: boolean; restart_needed?: boolean }>("/api/remote", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  combineProgress: (draft: string) => call<{ progress: number; message: string; building: boolean }>(`/api/combine/${draft}/progress`),
  combineStop: (draft: string) => call<{ stopped: boolean }>(`/api/combine/${draft}/stop`, { method: "POST" }),
  combineBuild: (draft: string, body: { name: string; manual: boolean; language: string; model: string; transitions: string[] }) =>
    call<Project>(`/api/combine/${draft}/build`, json(body)),
  assistant: (id: string, wish: string) =>
    call<{ view: CutView; message: string; done: string[] }>(`/api/projects/${id}/assistant/claude`, json({ wish })),
  timeCuts: (id: string, ranges: [number, number][]) => call<CutView>(`/api/projects/${id}/cuts/time`, { ...json({ ranges }), method: "PUT" }),
  uploadChunk: (id: string, offset: number, chunk: Blob) =>
    call<{ uploaded: number }>(`/api/projects/${id}/upload?offset=${offset}`, { method: "PUT", body: chunk }),
  uploadDone: (id: string) => call<Project>(`/api/projects/${id}/upload/done`, { method: "POST" }),
  retry: (id: string) => call<Project>(`/api/projects/${id}/retry`, { method: "POST" }),
  remove: (id: string) => call<{ ok: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),
  cuts: (id: string) => call<CutView>(`/api/projects/${id}/cuts`),
  toggleCut: (id: string, det: string, active: boolean) => call<CutView>(`/api/projects/${id}/cuts/toggle`, json({ id: det, active })),
  fxVersions: (id: string) => call<{ versions: { key: string; ts: number | null; label: string; count: number; fx: number; summary: string[] }[] }>(`/api/projects/${id}/effects/versions`),
  fxRestore: (id: string, index: number) => call<CutView>(`/api/projects/${id}/effects/versions/${index}/restore`, { method: "POST" }),
  cutWords: (id: string, indices: number[], cut: boolean) => call<CutView>(`/api/projects/${id}/cuts/words`, json({ indices, cut })),
  setPause: (id: string, after: number, keep: boolean) => call<CutView>(`/api/projects/${id}/cuts/pause`, json({ after, keep })),
  cutSettings: (id: string, settings: Partial<CutSettings>) =>
    call<CutView>(`/api/projects/${id}/cuts/settings`, { ...json(settings), method: "PUT" }),
  resetCuts: (id: string) => call<CutView>(`/api/projects/${id}/cuts/reset`, { method: "POST" }),
  cutDone: (id: string, done: boolean) =>
    call<CutView>(`/api/projects/${id}/cuts/done`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ done }) }),
  undo: (id: string) => call<CutView>(`/api/projects/${id}/cuts/undo`, { method: "POST" }),
  renderOptions: (id: string, o: Partial<RenderOptions>) =>
    call<CutView>(`/api/projects/${id}/cuts/render-options`, { ...json(o), method: "PUT" }),
  buzzword: (id: string, start: number, end: number, on: boolean) => call<CutView>(`/api/projects/${id}/cuts/buzzword`, json({ start, end, on })),
  queue: () => call<{ running: { lane: string; project: string; name: string; kind: string; seconds: number }[] }>(`/api/queue`),
  effectTypes: () => call<{ types: EffectType[] }>(`/api/effects/types`),
  translatePropose: (id: string, engine: "claude" | "ollama", lang: string) =>
    call<{ lang: string; rows: TranslateRow[] }>(`/api/projects/${id}/translate/${engine}`, json({ lang })),
  translateApply: (id: string, lang: string, rows: TranslateRow[]) =>
    call<CutView>(`/api/projects/${id}/translate`, { ...json({ lang, rows }), method: "PUT" }),
  translateRestore: (id: string) => call<CutView>(`/api/projects/${id}/translate`, { method: "DELETE" }),
  suggestEffects: (id: string, engine: "claude" | "ollama", allowed: string[], wish: string) =>
    call<CutView>(`/api/projects/${id}/effects/${engine}`, json({ allowed, wish })),
  effectPreviewUrl: (id: string, fid: string, v: number) => `/api/projects/${id}/effects/preview/${fid}?v=${v}`,
  /** Beispielbild eines Effekt-Typs auf dem eigenen Video (für die Auswahl-Kacheln) */
  effectExampleUrl: (id: string, type: string) => `/api/projects/${id}/effects/example/${encodeURIComponent(type)}`,
  /** Beispielbild einer Text-Vorlage im Video Studio */
  studioTemplateExample: (tpl: string, reel: boolean) => `/api/studio/template-example/${encodeURIComponent(tpl)}?reel=${reel}`,
  /** Vorschau-Bild eines Effekts, so wie er gerade im Formular steht (ohne Speichern) */
  effectPreviewLive: async (id: string, item: Overlay, signal?: AbortSignal): Promise<string> => {
    const r = await fetch(`/api/projects/${id}/effects-preview`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ item }), signal,
    });
    if (!r.ok) throw new Error("Preview not possible");
    return URL.createObjectURL(await r.blob());
  },
  setClipEffects: (id: string, cid: string, items: Overlay[]) =>
    call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}/effects`, { ...json({ items }), method: "PUT" }),
  suggestClipEffects: (id: string, cid: string, engine: "claude" | "ollama", allowed: string[], wish: string) =>
    call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}/effects/${engine}`, json({ allowed, wish })),
  clipEffectPreview: async (id: string, cid: string, item: Overlay, signal?: AbortSignal): Promise<string> => {
    const r = await fetch(`/api/projects/${id}/clips/${cid}/effects-preview`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ item }), signal,
    });
    if (!r.ok) throw new Error("Preview not possible");
    return URL.createObjectURL(await r.blob());
  },
  exportWatchUrl: (id: string, file: string) => `/api/projects/${id}/export/${encodeURIComponent(file)}?inline=1`,
  setSpeed: (id: string, ranges: SpeedRange[]) =>
    call<CutView>(`/api/projects/${id}/cuts/speed`, { ...json({ ranges }), method: "PUT" }),
  suggestAnimations: (id: string, engine: "claude" | "ollama") =>
    call<CutView>(`/api/projects/${id}/animations/${engine}`, { method: "POST" }),
  suggestBuzz: (id: string) => call<CutView>(`/api/projects/${id}/cuts/buzzwords-suggest`, { method: "POST" }),
  blick: (id: string) => call<{ events: { start: number; end: number }[]; face_box: number[] | null; ready: boolean }>(`/api/projects/${id}/blick`),
  youtubeTexts: (id: string) => call<{ prompt: string; meta: YoutubeMeta | null; full_description: string; timing_from?: string | null }>(`/api/projects/${id}/youtube-texte`),
  youtubeTextsOllama: (id: string) =>
    call<{ prompt: string; meta: YoutubeMeta; full_description: string }>(`/api/projects/${id}/youtube-texte/ollama`, { method: "POST" }),
  importYoutubeTexts: (id: string, text: string) =>
    call<{ meta: YoutubeMeta; full_description: string }>(`/api/projects/${id}/youtube-texte/import`, json({ text })),
  saveYoutubeTexts: (id: string, m: YoutubeMeta) =>
    call<{ meta: YoutubeMeta; full_description: string }>(`/api/projects/${id}/youtube-texte`, {
      ...json({ titles: m.titles, chapters: m.chapters, description: m.description, tags: m.tags, hashtags: m.hashtags,
        seo_keyword: m.seo_keyword ?? "", thumb_hooks: m.thumb_hooks ?? [] }),
      method: "PUT",
    }),
  thumbnails: (id: string) => call<{ thumbnails: { file: string; t: number }[] }>(`/api/projects/${id}/thumbnails`, { method: "POST" }),
  thumbnailUrl: (id: string, file: string) => `/api/projects/${id}/thumbnails/${encodeURIComponent(file)}`,
  coverDefaults: (id: string) =>
    call<{ youtube: { text: string; pill: string }; meditation: Record<string, string>; reel: { text: string; color: string }; next_color: string }>(
      `/api/projects/${id}/cover-vorschlag`,
    ),
  coverPhotos: (id: string) => call<{ photos: CoverPhoto[] }>(`/api/projects/${id}/cover-photos`),
  addCoverPhoto: (id: string, file: File) =>
    call<{ photos: CoverPhoto[] }>(`/api/projects/${id}/cover-photos`, { method: "PUT", body: file }),
  deleteCoverPhoto: (id: string, name: string) =>
    call<{ photos: CoverPhoto[] }>(`/api/projects/${id}/cover-photos/${encodeURIComponent(name)}`, { method: "DELETE" }),
  coverPhotoUrl: (id: string, name: string) => `/api/projects/${id}/cover-photos/${encodeURIComponent(name)}`,
  covers: (id: string, body: Record<string, string | string[]>) => call<{ files: string[]; color: string | null }>(`/api/projects/${id}/covers`, json(body)),
  coverUrl: (id: string, file: string) => `/api/projects/${id}/cover/${encodeURIComponent(file)}`,
  coverColorUsed: (used: string) => call<{ next: string }>(`/api/cover-farbe/verwendet`, json({ used })),
  setOverlays: (id: string, overlays: Overlay[]) =>
    call<CutView>(`/api/projects/${id}/cuts/overlays`, { ...json({ overlays }), method: "PUT" }),
  reelTexts: (id: string) =>
    call<{ texts: ReelTexts | null; full_caption: string; silent: boolean; language: string; idea: string }>(`/api/projects/${id}/reel-texte`),
  reelPrompt: (id: string, idea: string, language: string) => call<{ prompt: string }>(`/api/projects/${id}/reel-texte/auftrag`, json({ idea, language })),
  reelTextsOllama: (id: string, idea: string, language: string) =>
    call<{ texts: ReelTexts; full_caption: string; cuts?: CutView & { warnings?: string[] } }>(`/api/projects/${id}/reel-texte/ollama`, json({ idea, language })),
  importReelTexts: (id: string, text: string, idea: string, language: string) =>
    call<{ texts: ReelTexts; full_caption: string }>(`/api/projects/${id}/reel-texte/import`, json({ text, idea, language })),
  applyScenes: (id: string) => call<CutView & { warnings: string[] }>(`/api/projects/${id}/reel-texte/szenen-uebernehmen`, { method: "POST" }),
  saveReelTexts: (id: string, t: ReelTexts) =>
    call<{ texts: ReelTexts; full_caption: string }>(`/api/projects/${id}/reel-texte`, {
      ...json({ caption: t.caption, hashtags: t.hashtags, cover_text: t.cover_text, shorts_title: t.shorts_title }),
      method: "PUT",
    }),
  clips: (id: string) => call<{ clips: Clip[]; feedback: string[] }>(`/api/projects/${id}/clips`),
  suggestClips: (id: string, engine: string, feedback: string) =>
    call<{ clips: Clip[]; feedback: string[] }>(`/api/projects/${id}/clips/vorschlagen`, json({ engine, feedback })),
  editClip: (id: string, cid: string, patch: Partial<Clip>) =>
    call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}`, { ...json(patch), method: "PUT" }),
  clipSentences: (id: string) => call<{ sentences: { id: number; text: string; dur: number; t: number }[] }>(`/api/projects/${id}/clip-sentences`),
  ownClip: (id: string, start: number, end: number, engine = "claude") =>
    call<{ clips: Clip[]; new: string; note: string }>(`/api/projects/${id}/clips/own`, json({ start, end, engine })),
  setClipParts: (id: string, cid: string, parts: number[][], pads?: number[][]) =>
    call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}/parts`, { ...json({ parts, pads }), method: "PUT" }),
  setClipSegments: (id: string, cid: string, segments: number[][]) =>
    call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}/segments`, { ...json({ segments }), method: "PUT" }),
  refineClip: (id: string, cid: string, engine: string, wish: string) =>
    call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}/refine/${engine}`, json({ wish })),
  deleteClip: (id: string, cid: string) => call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}`, { method: "DELETE" }),
  renderClip: (id: string, cid: string) => call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}/render`, { method: "POST" }),
  cancelRender: (id: string) => call<Project>(`/api/projects/${id}/render/cancel`, { method: "POST" }),
  cancelClip: (id: string, cid: string) => call<{ clips: Clip[] }>(`/api/projects/${id}/clips/${cid}/cancel`, { method: "POST" }),
  render: (id: string, quality: string) => call<Project>(`/api/projects/${id}/render`, json({ quality })),
  openFolder: (id: string) => call<{ ok: boolean }>(`/api/projects/${id}/open-folder`, { method: "POST" }),
  exportUrl: (id: string, file: string) => `/api/projects/${id}/export/${encodeURIComponent(file)}`,
  proxyUrl: (id: string, v?: number) => `/api/projects/${id}/vorschau.mp4${v ? `?v=${v}` : ""}`,
  rebuildPreview: (id: string) => call<Project>(`/api/projects/${id}/rebuild-preview`, { method: "POST" }),
  thumbUrl: (id: string) => `/api/projects/${id}/bild.jpg`,
  gm1Get: (sid: string) => call<Gm1Project>(`/api/projects/${sid}/gm1`),
  gm1Photo: (sid: string, f: File) => call<Gm1Project>(`/api/projects/${sid}/gm1/photo?name=${encodeURIComponent(f.name)}`, { method: "PUT", body: f }),
  gm1Job: (sid: string, kind: "plan" | "stills" | "render" | "extras") => call<Gm1Project>(`/api/projects/${sid}/gm1/job/${kind}`, { method: "POST" }),
  gm1Cancel: (sid: string) => call<Gm1Project>(`/api/projects/${sid}/gm1/cancel`, { method: "POST" }),
  gm1Row: (sid: string, rid: string, action: string, type = "", variant = "") =>
    call<Gm1Project>(`/api/projects/${sid}/gm1/row/${rid}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, type, variant }) }),
  gm1AcceptAll: (sid: string) => call<Gm1Project>(`/api/projects/${sid}/gm1/accept-all`, { method: "POST" }),
  gm1Note: (sid: string, note: string) => call<Gm1Project>(`/api/projects/${sid}/gm1/note`, json({ note })),
  gm1Sound: (sid: string, mode: string) =>
    call<Gm1Project>(`/api/projects/${sid}/gm1/sound`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode }) }),
  gm1Approve: (sid: string, approved: boolean) =>
    call<Gm1Project>(`/api/projects/${sid}/gm1/approve`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ approved }) }),
  gm1RowTime: (sid: string, rid: string, body: { start?: number; end?: number; snap?: boolean }) =>
    call<Gm1Project>(`/api/projects/${sid}/gm1/row/${rid}/time`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  gm1Timer: (sid: string, body: { t0?: number; off?: boolean; reset?: boolean }) =>
    call<Gm1Project>(`/api/projects/${sid}/gm1/timer`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  gm1RowLook: (sid: string, rid: string, body: { scale?: number; dx?: number; dy?: number; reset?: boolean; piece?: string }) =>
    call<Gm1Project>(`/api/projects/${sid}/gm1/row/${rid}/look`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  gm1RowText: (sid: string, rid: string, text: string) =>
    call<Gm1Project>(`/api/projects/${sid}/gm1/row/${rid}/text`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) }),
  gm1Preview: (sid: string, focus?: number) => call<Gm1Project>(`/api/projects/${sid}/gm1/preview`, json({ focus: focus ?? null })),
  gm1PreviewFile: (sid: string, name: string) => `/api/projects/${sid}/gm1/preview/${encodeURIComponent(name)}`,
  gm1Frame: (sid: string, t: number, key: string) => `/api/projects/${sid}/gm1/frame?t=${t.toFixed(3)}&k=${key}`,
  gm1File: (sid: string, name: string, download = false) => `/api/projects/${sid}/gm1/file/${encodeURIComponent(name)}?download=${download ? 1 : 0}`,
  studioMeta: () => call<StudioMeta>("/api/studio"),
  studioNew: (name: string) => call<StudioProject>("/api/studio", json({ name })),
  studioGet: (sid: string) => call<StudioProject>(`/api/studio/${sid}`),
  studioDelete: (sid: string) => call<{ ok: boolean }>(`/api/studio/${sid}`, { method: "DELETE" }),
  studioMusic: () => call<{ tracks: StudioTrack[]; folder: string; content_id_note: string }>("/api/studio/music"),
  studioChunk: (sid: string, uid: string, offset: number, blob: Blob) =>
    call<{ uploaded: number }>(`/api/studio/${sid}/upload/${uid}?offset=${offset}`, { method: "PUT", body: blob }),
  studioFinish: (sid: string, uid: string, name: string) =>
    call<StudioProject>(`/api/studio/${sid}/upload/${uid}/finish?name=${encodeURIComponent(name)}`, { method: "POST" }),
  studioOrder: (sid: string, order: string[]) =>
    call<StudioProject>(`/api/studio/${sid}/order`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ order }) }),
  studioDeleteClip: (sid: string, cid: string) => call<StudioProject>(`/api/studio/${sid}/clips/${cid}`, { method: "DELETE" }),
  studioSettings: (sid: string, s: Record<string, unknown>) =>
    call<StudioProject>(`/api/studio/${sid}/settings`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(s) }),
  studioOwnMusic: (sid: string, f: File) =>
    call<StudioProject>(`/api/studio/${sid}/music?name=${encodeURIComponent(f.name)}`, { method: "PUT", body: f }),
  studioGenerate: (sid: string, newVariant = false) => call<StudioProject>(`/api/studio/${sid}/generate?new_variant=${newVariant ? 1 : 0}`, { method: "POST" }),
  studioFinal: (sid: string) => call<StudioProject>(`/api/studio/${sid}/final`, { method: "POST" }),
  studioShot: (sid: string, fmt: string, k: number, action: string, value?: string | number | Record<string, unknown>) =>
    call<StudioProject>(`/api/studio/${sid}/plan/${fmt}/shot/${k}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, value }) }),
  studioShotThumb: (sid: string, fmt: string, k: number, v: string) => `/api/studio/${sid}/shot-thumb/${fmt}/${k}?v=${encodeURIComponent(v)}`,
  studioLooks: (sid: string, fmt: string, k: number, strength: number) =>
    call<{ looks: { look: string; file: string }[]; categories?: Record<string, string[]> }>(`/api/studio/${sid}/looks/${fmt}/${k}?strength=${strength}`),
  studioLut: (sid: string, f: File) => call<StudioProject>(`/api/studio/${sid}/lut?name=${encodeURIComponent(f.name)}`, { method: "PUT", body: f }),
  studioRanges: (sid: string, cid: string, must: number[][], never: number[][]) =>
    call<StudioProject>(`/api/studio/${sid}/clips/${cid}/ranges`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ must, never }) }),
  studioSuggestions: (sid: string, cid: string) =>
    call<{ suggestions: { start: number; end: number; score: number; hero: boolean; direction: string }[] }>(`/api/studio/${sid}/clips/${cid}/suggestions`),
  studioFrameUrl: (sid: string, cid: string, t: number) => `/api/studio/${sid}/frame/${cid}?t=${t.toFixed(1)}`,
  studioAnalyse: (sid: string) => call<StudioProject>(`/api/studio/${sid}/analyse`, { method: "POST" }),
  studioPreview: (sid: string) => call<StudioProject>(`/api/studio/${sid}/preview`, { method: "POST" }),
  studioCancel: (sid: string) => call<StudioProject>(`/api/studio/${sid}/cancel`, { method: "POST" }),
  studioFile: (sid: string, sub: string, name: string, download = false) => `/api/studio/${sid}/file/${sub}/${encodeURIComponent(name)}${download ? "?download=1" : ""}`,
  tmList: () => call<{ own: { wid: string; name: string; count: number }[] }>("/api/thumbmaker"),
  tmNew: () => call<TmState>("/api/thumbmaker", { method: "POST" }),
  tmGet: (wid: string) => call<TmState>(`/api/thumbmaker/${wid}`),
  tmFrames: (wid: string) => call<{ frames: { k: number; t: number; file: string }[] }>(`/api/thumbmaker/${wid}/frames`),
  tmFrameUrl: (wid: string, name: string) => `/api/thumbmaker/${wid}/frame/${encodeURIComponent(name)}`,
  tmPhotoFrame: (wid: string, k: number) => call<TmState>(`/api/thumbmaker/${wid}/photo/frame/${k}`, { method: "POST" }),
  tmPhotoUpload: (wid: string, f: File) => call<TmState>(`/api/thumbmaker/${wid}/photo`, { method: "PUT", body: f }),
  tmPhotos: (skip = "") => call<{ photos: { src: string; name: string }[] }>(`/api/thumbmaker/photos?skip=${encodeURIComponent(skip)}`),
  tmPhotoThumbUrl: (src: string) => `/api/thumbmaker/photos/${encodeURIComponent(src)}/thumb`,
  tmPhotoUse: (wid: string, src: string) => call<TmState>(`/api/thumbmaker/${wid}/photo/use`, json({ src })),
  tmGm1: (wid: string, opts: Partial<TmGm1Opts>) =>
    call<TmState>(`/api/thumbmaker/${wid}/gm1`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(opts) }),
  tmGm1Final: (wid: string, opts: Partial<TmGm1Opts>) => call<TmState>(`/api/thumbmaker/${wid}/gm1/final`, json(opts)),
  tmFixCutout: (wid: string, strokes: { x: number; y: number; r: number; mode: string }[], reset = false) =>
    call<TmState>(`/api/thumbmaker/${wid}/photo/fix`, json({ strokes, reset })),
  tmSuggest: (wid: string, engine = "claude") => call<TmState>(`/api/thumbmaker/${wid}/suggest/${engine}`, { method: "POST" }),
  tmGenerate: (wid: string, body: { mode: string; prompts: string[]; titles: string[][]; layout: string; behind: boolean; doodles: boolean }) =>
    call<TmState>(`/api/thumbmaker/${wid}/generate`, json(body)),
  tmUpdate: (wid: string, vid: string, spec: Partial<TmSpec>) =>
    call<TmState>(`/api/thumbmaker/${wid}/version/${vid}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(spec) }),
  tmNewBackground: (wid: string, vid: string, prompt: string) => call<TmState>(`/api/thumbmaker/${wid}/version/${vid}/background`, json({ prompt })),
  tmFileUrl: (wid: string, name: string) => `/api/thumbmaker/${wid}/file/${encodeURIComponent(name)}`,
  tmZipUrl: (wid: string) => `/api/thumbmaker/${wid}/zip`,
  imageGenSettings: () => call<ImageGenSettings>("/api/einstellungen/image-gen"),
  saveImageGenSettings: (body: { provider?: string; higgsfield_key?: string }) =>
    call<ImageGenSettings>("/api/einstellungen/image-gen", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
};

export function formatTime(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const mm = h ? String(m).padStart(2, "0") : String(m);
  return (h ? `${h}:` : "") + `${mm}:${String(r).padStart(2, "0")}`;
}

export function formatSize(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  return `${Math.round(bytes / 1e6)} MB`;
}
