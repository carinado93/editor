"""Pictures and sound for the CapCut-style cut timeline.

filmstrip: ONE sprite picture (cache/filmstrip.jpg) with small frames of the 720p preview video, one every `step`
seconds, laid out in a grid. It is made in the background (ffmpeg) so the editor never waits for it.
waveform: loudness peaks of the project's ton.wav, 100 values per second, as bytes (base64) – cached too.

Both only read the preview video / the sound track of the project. The original media is never touched.
"""
from __future__ import annotations

import base64
import json
import math
import threading
import wave
from pathlib import Path

import numpy as np

from . import fsutil, media, projects
from .errors import UserError

VERSION = 1
TILE_H = 72          # height of one small frame in the sprite (pixels)
MAX_TILES = 900      # longer videos get a bigger step instead of more frames
COLS = 30
STEPS = (1, 2, 3, 5, 10, 15, 30, 60, 120)
PEAKS_PER_SEC = 100  # waveform resolution: one value per 10 ms

_lock = threading.Lock()
_running: dict[str, str] = {}   # pid → "working" | error text of the last try


def _cache(pid: str) -> Path:
    return projects.path(pid, "cache")


def image(pid: str) -> Path:
    return _cache(pid) / "filmstrip.jpg"


def layout(duration: float, width: int, height: int) -> dict:
    """Grid of the sprite for a video of this length and shape."""
    duration = max(0.1, float(duration))
    step = next((s for s in STEPS if duration / s <= MAX_TILES), STEPS[-1])
    count = max(1, min(MAX_TILES, math.ceil(duration / step)))
    tile_w = int(round(TILE_H * (width or 16) / (height or 9) / 2)) * 2
    tile_w = max(32, min(160, tile_w))
    cols = min(COLS, count)
    return {"step": step, "count": count, "cols": cols, "rows": math.ceil(count / cols),
            "tile_w": tile_w, "tile_h": TILE_H}


def _stamp(proxy: Path) -> list:
    st = proxy.stat()
    return [VERSION, st.st_size, int(st.st_mtime)]


def _meta(pid: str) -> dict | None:
    f = _cache(pid) / "filmstrip.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() and image(pid).exists() else None
    except (OSError, ValueError):
        return None


def build(pid: str) -> dict:
    """Makes the sprite now (blocking). Used by the background thread and by the tests."""
    proxy = projects.path(pid, "vorschau.mp4")
    if not proxy.exists():
        raise UserError("Preview video not ready yet.")
    info = media.probe(proxy)
    lay = layout(info["duration"], info["width"], info["height"])
    out = image(pid)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"filmstrip.{threading.get_ident()}.tmp.jpg")
    # tpad: repeat the last frame a little, so the last tile is never left black
    vf = (f"tpad=stop_mode=clone:stop_duration={2 * lay['step']},fps=1/{lay['step']},scale={lay['tile_w']}:{lay['tile_h']},"
          f"tile={lay['cols']}x{lay['rows']}:nb_frames={lay['count']}")
    tail = ["-i", str(proxy), "-an", "-vf", vf, "-frames:v", "1", "-q:v", "6", str(tmp)]
    head = [media.ffmpeg(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error"]
    # the preview has a key frame every second: reading only those is many times faster
    r = media.run([*head, "-skip_frame", "nokey", *tail])
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        r = media.run([*head, *tail])
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise UserError("The timeline pictures could not be made: " + (r.stderr or "").strip()[-300:])
    fsutil.replace(tmp, out)
    meta = {**lay, "duration": round(float(info["duration"]), 3), "stamp": _stamp(proxy)}
    fsutil.write_text(_cache(pid) / "filmstrip.json", json.dumps(meta))
    return meta


def _work(pid: str) -> None:
    try:
        build(pid)
        with _lock:
            _running.pop(pid, None)
    except Exception as e:  # noqa: BLE001 – an extra, must never disturb the editor
        with _lock:
            _running[pid] = f"error: {e}"


def status(pid: str) -> dict:
    """{"status": "ready", step, count, cols, rows, tile_w, tile_h, v} – or "working" / "error" (made in the background)."""
    proxy = projects.path(pid, "vorschau.mp4")
    if not proxy.exists():
        return {"status": "missing"}
    meta = _meta(pid)
    stamp = _stamp(proxy)
    if meta and meta.get("stamp") == stamp:
        return {"status": "ready", **{k: meta[k] for k in ("step", "count", "cols", "rows", "tile_w", "tile_h")},
                "v": f"{stamp[1]}-{stamp[2]}"}
    with _lock:
        state = _running.get(pid)
        if state and state != "working":
            return {"status": "error", "message": state}
        if not state:
            _running[pid] = "working"
            threading.Thread(target=_work, args=(pid,), daemon=True, name=f"filmstrip-{pid}").start()
    return {"status": "working"}


def peaks(path: Path, per_sec: int = PEAKS_PER_SEC) -> np.ndarray:
    """Loudness peaks 0..255 (one per 1/per_sec s) of a WAV file – any sample rate, mono or stereo, 16 bit."""
    with wave.open(str(path), "rb") as w:
        sr, ch, width, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        if width != 2:
            raise UserError("The sound track has an unusual format.")
        data = np.frombuffer(w.readframes(n), dtype=np.int16)
    if ch > 1:
        data = data[: len(data) // ch * ch].reshape(-1, ch).mean(axis=1)
    a = np.abs(data.astype(np.float32)) / 32768.0
    win = max(1, int(round(sr / per_sec)))
    if not len(a):
        return np.zeros(0, dtype=np.uint8)
    pad = (-len(a)) % win
    if pad:
        a = np.concatenate([a, np.zeros(pad, dtype=np.float32)])
    pk = a.reshape(-1, win).max(axis=1)
    top = float(np.percentile(pk, 99.5)) or float(pk.max()) or 1.0
    # square root: quiet speech stays visible next to loud parts (like the waveform in CapCut)
    return (np.sqrt(np.clip(pk / top, 0.0, 1.0)) * 255).astype(np.uint8)


def waveform(pid: str) -> dict:
    """{"rate": 100, "count": n, "peaks": base64 of n bytes} – {"rate": 100, "count": 0, "peaks": ""} without sound."""
    wav = projects.path(pid, "ton.wav")
    if not wav.exists():
        return {"rate": PEAKS_PER_SEC, "count": 0, "peaks": ""}
    st = wav.stat()
    stamp = [VERSION, st.st_size, int(st.st_mtime)]
    f = _cache(pid) / "waveform.json"
    try:
        if f.exists():
            cached = json.loads(f.read_text(encoding="utf-8"))
            if cached.get("stamp") == stamp:
                return {k: cached[k] for k in ("rate", "count", "peaks")}
    except (OSError, ValueError, KeyError):
        pass
    try:
        pk = peaks(wav)
    except (wave.Error, EOFError, OSError):
        return {"rate": PEAKS_PER_SEC, "count": 0, "peaks": ""}
    out = {"rate": PEAKS_PER_SEC, "count": int(len(pk)), "peaks": base64.b64encode(pk.tobytes()).decode("ascii")}
    f.parent.mkdir(parents=True, exist_ok=True)
    fsutil.write_text(f, json.dumps({**out, "stamp": stamp}))
    return out
