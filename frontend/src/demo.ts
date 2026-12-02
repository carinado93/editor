import { useEffect, useState } from "react";

/** Recording mode ("Aufnahme-Modus") for screen recordings of the app.
 *
 * Only changes what is SHOWN – no request, no file and no saved setting of a project is touched:
 *  - file paths, user names, folder names and file names on screen are replaced by neutral names
 *    (only visible text; links, downloads and form values keep the real names, so everything still works)
 *  - console output is silenced, technical lines (engine info, model names, versions) are hidden
 *  - calm fade-ins between steps (CSS, body.demo)
 * On/off: Settings › "Recording mode", or the URL parameter ?demo=1 / ?demo=0 (remembered in this browser).
 */

const KEY = "recording-mode";

export function isDemo(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setDemo(on: boolean): void {
  try {
    localStorage.setItem(KEY, on ? "1" : "0");
  } catch {
    /* private window: only for this page */
  }
  apply(on);
}

// names that must never be visible in a recording (plus every e-mail address)
const NAMES = ["Carina Dorca", "Carina", "Dorca", "carinado93", "Cary-redet", "@Cary-redet"];
const NEUTRAL_NAME = "Creator";

const WIN_PATH = /\b[A-Za-z]:\\[^\s"'<>|*?]*/g;
const NIX_PATH = /(?:~|\/(?:home|Users|root|mnt|media|tmp|var|opt))\/[^\s"'<>]*/g;
const EMAIL = /[\w.+-]+@[\w-]+\.[\w.]+/g;
const FILE = /[^\s"'<>/\\|:*?]*[\w)\]]\.(mp4|mov|m4v|mkv|avi|webm|mts|wav|mp3|m4a|srt|png|jpe?g|webp|zip|cube)\b/gi;

function neutralFile(ext: string): string {
  const e = ext.toLowerCase();
  if (["png", "jpg", "jpeg", "webp"].includes(e)) return `mein-bild.${e}`;
  if (["wav", "mp3", "m4a"].includes(e)) return `mein-ton.${e}`;
  if (e === "srt") return "mein-video.srt";
  if (e === "zip") return "meine-dateien.zip";
  if (e === "cube") return "mein-look.cube";
  return `mein-video.${e}`;
}

function baseOf(path: string): string {
  const m = path.match(/\.(\w{2,4})$/);
  return m ? neutralFile(m[1]) : "mein-ordner";
}

export function anonymize(text: string): string {
  if (!text || !/[\\/@.]|carina|dorca|cary/i.test(text)) return text;
  let t = text
    .replace(WIN_PATH, (p) => `C:\\Videos\\${baseOf(p)}`)
    .replace(NIX_PATH, (p) => `/Videos/${baseOf(p)}`)
    .replace(EMAIL, "creator@example.com")
    .replace(FILE, (_m, ext: string) => neutralFile(ext));
  for (const n of NAMES) t = t.split(n).join(NEUTRAL_NAME);
  return t;
}

let observer: MutationObserver | null = null;
const original = new WeakMap<Text, string>();
const saved: Partial<Record<"log" | "info" | "debug" | "warn" | "error", (...a: unknown[]) => void>> = {};

function fixNode(n: Node): void {
  if (n.nodeType === Node.TEXT_NODE) {
    const tn = n as Text;
    const p = tn.parentElement;
    if (!p || p.closest("textarea, input, [contenteditable], script, style")) return;
    const v = tn.nodeValue ?? "";
    const out = anonymize(v);
    if (out !== v) {
      if (!original.has(tn)) original.set(tn, v);
      tn.nodeValue = out;
    }
    return;
  }
  if (n.nodeType === Node.ELEMENT_NODE) {
    const el = n as HTMLElement;
    if (el.title) {
      const tt = anonymize(el.title);
      if (tt !== el.title) el.title = tt;
    }
    n.childNodes.forEach(fixNode);
  }
}

function restoreAll(root: Node): void {
  if (root.nodeType === Node.TEXT_NODE) {
    const o = original.get(root as Text);
    if (o !== undefined) (root as Text).nodeValue = o;
    return;
  }
  root.childNodes.forEach(restoreAll);
}

function apply(on: boolean): void {
  document.body.classList.toggle("demo", on);
  if (on) {
    document.title = "Video-Editor";
    fixNode(document.body);
    if (!observer) {
      observer = new MutationObserver((list) => {
        for (const m of list) {
          if (m.type === "characterData") fixNode(m.target);
          m.addedNodes.forEach(fixNode);
        }
      });
      observer.observe(document.body, { subtree: true, childList: true, characterData: true });
    }
    // no debug output while recording (the browser's own developer tools are not part of the page)
    for (const k of ["log", "info", "debug", "warn", "error"] as const) {
      if (!saved[k]) {
        saved[k] = console[k];
        console[k] = () => {};
      }
    }
  } else {
    observer?.disconnect();
    observer = null;
    restoreAll(document.body);
    for (const k of ["log", "info", "debug", "warn", "error"] as const) {
      if (saved[k]) {
        console[k] = saved[k]!;
        delete saved[k];
      }
    }
  }
  window.dispatchEvent(new CustomEvent("demo-mode", { detail: on }));
}

/** Call once at start: reads ?demo=1 / ?demo=0 from the URL, then applies the stored mode. */
export function initDemo(): void {
  try {
    const q = new URLSearchParams(window.location.search).get("demo");
    if (q === "1" || q === "0") localStorage.setItem(KEY, q);
  } catch {
    /* egal */
  }
  const go = () => apply(isDemo());
  if (document.body) go();
  else window.addEventListener("DOMContentLoaded", go);
}


/** React: re-render when the recording mode is switched. */
export function useDemo(): boolean {
  const [on, setOn] = useState(isDemo());
  useEffect(() => {
    const f = (e: Event) => setOn(!!(e as CustomEvent).detail);
    window.addEventListener("demo-mode", f);
    return () => window.removeEventListener("demo-mode", f);
  }, []);
  return on;
}

/** Project name on screen: in recording mode a name that is just the uploaded file name becomes "Mein Video". */
export function displayName(name: string, originalName?: string, on = isDemo()): string {
  if (!on) return name;
  const stem = (originalName ?? "").replace(/\.[^.]+$/, "");
  const fileLike = /[_-]\d{6,}|\.(mp4|mov)$|_/i.test(name) && !/\s/.test(name.trim());
  if (!name || (stem && name.trim() === stem.trim()) || fileLike) return "Mein Video";
  return anonymize(name);
}
