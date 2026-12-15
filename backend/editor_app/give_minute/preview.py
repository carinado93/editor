"""Live preview for "Give me 1 minute": the cut video WITH the layers of the current plan, small and fast.

Carina edits the plan row by row (accept / swap / delete) and wants to see the result at once in the big player.
A full render after every click would take minutes, so the preview is built from short pieces:

- The cut video is split into windows of 4 s. Every window has a key = hash of everything that can change its
  pictures: the timeline entries that touch it (and entries touching those, e.g. a punch-in under a text), the
  timer, the cut (signature of the cut video), the preview size and this module's version.
- A window is rendered only when no file with its key exists (`c_007_<key>.mp4`). After a swap or delete only
  the windows of that row get a new key – everything else is reused. A new cut changes every key.
- Before a window is rendered it is shown "plain" (the cut video without effects), so the whole video can be
  played from the first seconds on; the UI marks those parts.
- After every finished window all pieces are joined with stream copy (no re-encoding, well under a second) into
  `pv_<n>.mp4` together with the sound of the cut video.
- Person masks (giant words behind her) are the slow part. The preview computes them for every 3rd frame only and
  uses the nearest one in between; they go into the same cache as the masks of the final render, which later
  only has to fill in the frames in between.

Everything lives in <project>/gm1/preview/. The original video is never touched; the cut video is only read.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import numpy as np

from .. import fsutil, media
from . import analysis

VERSION = 1
CHUNK_S = 4.0            # length of one window
WIDTH = 960              # preview width (the final render is always full size)
MASK_STEP = 3            # person mask for every 3rd frame; MaskStore.get takes the nearest one (±2 frames)
KEEP_OLD = 3             # older versions of a window that stay (swap back = instant)
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-bf", "0", "-pix_fmt", "yuv420p"]


class Aborted(Exception):
    """The plan changed while this window was being rendered."""


# ---------------------------------------------------------------- windows and their keys (pure functions)

def size(info: dict) -> tuple[int, int]:
    w = min(WIDTH, info["width"])
    w -= w % 2
    return w, int(round(info["height"] * w / info["width"] / 2)) * 2


def windows(duration: float, fps: float) -> list[tuple[int, int]]:
    """[(first frame, number of frames)] – whole frames, the last window takes the rest."""
    total = max(1, int(round(duration * fps)))
    n = max(1, int(round(CHUNK_S * fps)))
    return [(f, min(n, total - f)) for f in range(0, total, n)]


def base_sig(cut_sig: str, info: dict) -> str:
    """Everything that is the same for all windows: the cut video, the preview size, how the preview is made."""
    w, h = size(info)
    return hashlib.sha1(json.dumps([VERSION, cut_sig, w, h, round(info["fps"], 4), MASK_STEP, ENC]).encode()).hexdigest()[:12]


def _overlap(it: dict, a: float, b: float) -> bool:
    return it["t0"] < b and it["t1"] > a


def window_items(timeline: list[dict], a: float, b: float) -> list[dict]:
    """Timeline entries that can change the pictures between a and b: the ones visible there, plus entries that
    overlap those (a text looks at the punch-in running under it, also when that started in the window before)."""
    direct = [it for it in timeline if _overlap(it, a, b)]
    out = list(direct)
    for it in timeline:
        if it not in out and any(_overlap(it, d["t0"], d["t1"]) for d in direct if d["type"] != "timer"):
            out.append(it)
    return sorted(out, key=lambda it: (it["t0"], it["t1"], it["type"]))


def keys(timeline: list[dict], base: str, duration: float, fps: float) -> list[str]:
    """One key per window. Same key = same pictures, so the rendered file can be reused."""
    out = []
    for f0, n in windows(duration, fps):
        a, b = f0 / fps, (f0 + n) / fps
        blob = json.dumps([base, f0, n, window_items(timeline, a, b)], sort_keys=True, ensure_ascii=False)
        out.append(hashlib.sha1(blob.encode()).hexdigest()[:14])
    return out


def pick(missing: list[int], wins: list[tuple[int, int]], fps: float, focus: float | None, mask_cost) -> int:
    """Which window is rendered next: the one under her playhead (and its neighbours), then windows that need no
    new person masks (seconds each), then the slow ones – each group in the order of the video."""
    fi = None if focus is None else min(len(wins) - 1, max(0, int(focus * fps) // wins[0][1]))

    def rank(i: int):
        f0, n = wins[i]
        near = 0 if fi is not None and i == fi else 1 if fi is not None and abs(i - fi) == 1 else 2
        return (near, 1 if near == 2 and mask_cost(f0 / fps, (f0 + n) / fps) else 0, i)
    return min(missing, key=rank)


def mask_subset(need: list[int], have: Callable[[int], bool]) -> list[int]:
    """Which masks the preview really computes: every MASK_STEP-th frame, and any frame that would otherwise have
    no mask within ±2 frames."""
    pick = {f for f in need if f % MASK_STEP == 0}
    for f in need:
        if not any((f + d) in pick or have(f + d) for d in (0, 1, -1, 2, -2)):
            pick.add(f)
    return sorted(f for f in pick if not have(f))


# ---------------------------------------------------------------- files

def folder(sid: str) -> Path:
    from . import store
    return store.pdir(sid) / "preview"


def chunk_file(d: Path, i: int, key: str) -> Path:
    return d / f"c_{i:03d}_{key}.mp4"


def plain_file(d: Path, i: int, base: str) -> Path:
    return d / f"p_{i:03d}_{base}.mp4"


def _meta(d: Path) -> dict:
    try:
        return json.loads((d / "preview.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def encode(frames, W: int, H: int, rate: str, out: Path, fn=None, workers: int = 4, abort=None, progress=None) -> int:
    """RGB frames → one preview piece (video only, starts with a key frame). `fn(frame, k)` draws the effects."""
    tmp = out.with_name(out.stem + ".part.mp4")
    args = [media.ffmpeg(), "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
            "-r", rate, "-i", "-", "-an", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", *ENC,
            *media.SDR_TAGS, str(tmp)]
    enc = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=media._NO_WINDOW)
    done = 0
    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            pending: list = []

            def flush(limit: int):
                nonlocal done
                while len(pending) > limit:
                    o = pending.pop(0)
                    o = o.result() if hasattr(o, "result") else o
                    enc.stdin.write(np.ascontiguousarray(o).tobytes())  # type: ignore[union-attr]
                    done += 1
                    if progress:
                        progress(done)
            for k, fr in enumerate(frames):
                if abort and k % 8 == 0 and abort():
                    raise Aborted()
                pending.append(pool.submit(fn, fr, k) if fn else fr)
                flush(workers * 2)
            flush(0)
        enc.stdin.close()  # type: ignore[union-attr]
        err = enc.stderr.read().decode(errors="replace") if enc.stderr else ""
        if enc.wait() != 0 or done == 0:
            raise RuntimeError("preview piece could not be written: " + err[-300:])
    except BaseException:
        enc.kill()
        enc.wait()
        tmp.unlink(missing_ok=True)
        raise
    fsutil.replace(tmp, out)
    return done


def audio_file(d: Path, video: Path, info: dict, base: str) -> Path | None:
    """The sound of the cut video, once per cut (copied when it is AAC)."""
    if not info.get("has_audio"):
        return None
    out = d / f"audio_{base}.m4a"
    if not out.exists():
        tmp = d / f"audio_{base}.part.m4a"
        codec = ["-c:a", "copy"] if info.get("audio_codec") == "aac" else ["-c:a", "aac", "-b:a", "160k"]
        media.run([media.ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(video), "-vn", "-map",
                   f"0:{info.get('audio_index', 'a:0')}", *codec, str(tmp)])
        fsutil.replace(tmp, out)
    return out


def join(d: Path, parts: list[Path], audio: Path | None, out: Path) -> None:
    """All pieces in a row + the sound → one file, without re-encoding."""
    lst = d / "join.txt"
    fsutil.write_text(lst, "".join(f"file '{p.name}'\n" for p in parts))
    tmp = out.with_name(out.stem + ".part.mp4")
    args = [media.ffmpeg(), "-v", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if audio:
        args += ["-i", str(audio), "-map", "0:v", "-map", "1:a"]
    args += ["-c", "copy", "-movflags", "+faststart", str(tmp)]
    media.run(args)
    fsutil.replace(tmp, out)


def clean(d: Path, base: str, current: list[str], keep_joined: list[str], keep: set | None = None) -> None:
    """Remove pieces of older cuts, all but the newest few versions of every window, and old joined files."""
    for f in d.glob("*"):
        try:
            name = f.name
            if name.startswith(("p_", "audio_")) and base not in name:
                f.unlink()
            elif name.startswith("pv_") and name not in keep_joined:
                f.unlink()
            elif name.endswith(".part.mp4") and time.time() - f.stat().st_mtime > 600:
                f.unlink()
        except OSError:
            pass                                    # still open in the browser (Windows) – next time
    by_win: dict[str, list[Path]] = {}
    for f in list(d.glob("c_*.mp4")) + list(d.glob("s_*.jpg")):
        by_win.setdefault(f.name[:5], []).append(f)
    for i_name, files in by_win.items():
        try:
            i = int(i_name[2:5])
        except ValueError:
            continue
        cur = current[i] if i < len(current) else ""
        old = sorted([f for f in files if cur not in f.name and not any(k in f.name for k in (keep or ()) if k != "plain")],
                     key=lambda f: f.stat().st_mtime, reverse=True)
        for f in old[KEEP_OLD * (2 if i_name[0] == "s" else 1):]:
            try:
                f.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------- what the UI sees

def _context(sid: str, st: dict | None = None):
    """(state, cut signature state, timeline, base, keys) for the current plan – or None when there is nothing
    to preview (no plan, or the plan belongs to an older cut)."""
    from . import planner, source, store
    st = st or store.load(sid)
    plan = st.get("plan")
    if not plan or not st.get("video") or not st.get("based_on"):
        return None
    try:
        cur = source.state(sid)
    except Exception:  # noqa: BLE001
        return None
    if cur["sig"] != st["based_on"]["sig"]:
        return None
    info = st["video"]["info"]
    tl = planner.timeline(plan["rows"], info["duration"], planner.timer_start(plan))
    base = base_sig(cur["cut_sig"], info)
    return st, info, tl, base, keys(tl, base, info["duration"], info["fps"])


def status(sid: str, st: dict | None = None) -> dict | None:
    """For the player: the joined file, which windows are up to date in it, and how far the update is."""
    ctx = _context(sid, st)
    if ctx is None:
        return None
    st, info, _tl, base, ks = ctx
    d = folder(sid)
    meta = _meta(d)
    fps = info["fps"]
    shown = meta.get("keys") if meta.get("base") == base else None
    wins = []
    for i, ((f0, n), k) in enumerate(zip(windows(info["duration"], fps), ks)):
        wins.append({"t0": round(f0 / fps, 3), "t1": round((f0 + n) / fps, 3), "ready": chunk_file(d, i, k).exists(), "key": k,
                     "shown": bool(shown and i < len(shown) and shown[i] == k)})
    w, h = size(info)
    with _cv:
        job = _jobs.get(sid) or {}
    file = meta.get("file") if shown and (d / str(meta.get("file"))).exists() else None
    return {"file": file, "version": meta.get("version", 0) if file else 0,
            "width": w, "height": h, "duration": round(info["duration"], 3), "fps": fps, "windows": wins,
            "done": sum(1 for x in wins if x["ready"]), "total": len(wins),
            "complete": all(x["ready"] and x["shown"] for x in wins),
            "working": bool(job.get("working")), "now": job.get("now"), "error": job.get("error"),
            "detail": job.get("detail"),
            "last_seconds": meta.get("last_seconds")}


def complete(sid: str, st: dict | None = None) -> bool:
    s = status(sid, st)
    return bool(s and s["complete"])


# ---------------------------------------------------------------- the worker

_cv = threading.Condition()
_jobs: dict[str, dict] = {}        # sid → {gen, focus, working, now, error}
_thread: threading.Thread | None = None


def request(sid: str, focus: float | None = None) -> None:
    """Bring the preview up to date in the background. `focus` = the moment she is looking at (rendered first)."""
    global _thread
    with _cv:
        j = _jobs.setdefault(sid, {"gen": 0})
        j["gen"] = j.get("gen", 0) + 1
        j["want"] = True
        j["error"] = None
        if focus is not None:
            j["focus"] = float(focus)
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, daemon=True, name="give-minute-preview")
            _thread.start()
        _cv.notify_all()


def _loop() -> None:
    while True:
        with _cv:
            sid = next((s for s, j in _jobs.items() if j.get("want")), None)
            if sid is None:
                _cv.wait(timeout=30)
                continue
            _jobs[sid]["want"] = False
            _jobs[sid]["working"] = True
        try:
            update(sid)
        except Exception as exc:  # noqa: BLE001 – a broken preview must never stop the app
            print(f"[give-minute] preview of {sid} failed:", file=sys.stderr, flush=True)
            traceback.print_exc()
            with _cv:
                _jobs[sid]["error"] = f"The preview could not be made: {str(exc)[:200]}"
        finally:
            with _cv:
                _jobs[sid]["working"] = False
                _jobs[sid]["now"] = None
                _jobs[sid]["detail"] = None


def _busy_elsewhere(sid: str) -> bool:
    """True while the plan / stills / final render job of this project runs – the preview waits for it."""
    from . import store
    job = store.load(sid).get("job") or {}
    return job.get("status") in ("waiting", "running") and store.worker_alive()


def update(sid: str, wait_for_jobs: bool = True) -> dict:
    """Render what is missing, most wanted window first, and join after every window. Returns timings."""
    from . import store
    t_start = time.time()
    rendered, masks_made = 0, 0
    first_join = None
    while True:
        while wait_for_jobs and _busy_elsewhere(sid):
            time.sleep(0.5)
        ctx = _context(sid)
        if ctx is None:
            break
        st, info, tl, base, ks = ctx
        d = folder(sid)
        d.mkdir(parents=True, exist_ok=True)
        video = store.pdir(sid) / st["video"]["file"]
        fps = info["fps"]
        rate = info.get("fps_rational") or f"{fps}"
        W, H = size(info)
        wins = windows(info["duration"], fps)
        with _cv:
            gen = (_jobs.get(sid) or {}).get("gen", 0)
            focus = (_jobs.get(sid) or {}).get("focus")
        audio = audio_file(d, video, info, base)
        # 1. something to look at for every window: the plain cut video where no rendered piece exists yet
        for i, (f0, n) in enumerate(wins):
            if not chunk_file(d, i, ks[i]).exists() and not plain_file(d, i, base).exists():
                src = analysis.frames(video, W, H, start=max(0.0, (f0 - 0.5) / fps) if f0 else 0.0, n=n, src_fps=rate)
                encode(src, W, H, rate, plain_file(d, i, base))
        # 2. join when that shows more of the current plan than the joined file does. A window whose new piece is
        #    not ready keeps the piece it had (the old look, marked as outdated in the UI), or the plain cut video.
        meta = _meta(d)
        have = meta.get("base") == base and (d / str(meta.get("file"))).exists()
        before = list(meta.get("keys") or []) if have else []
        parts, shown = [], []
        for i, k in enumerate(ks):
            old = before[i] if i < len(before) else "plain"
            if chunk_file(d, i, k).exists():
                parts.append(chunk_file(d, i, k))
                shown.append(k)
            elif old != "plain" and chunk_file(d, i, old).exists():
                parts.append(chunk_file(d, i, old))
                shown.append(old)
            else:
                parts.append(plain_file(d, i, base))
                shown.append("plain")
        fresh = sum(1 for a, k in zip(shown, ks) if a == k)
        if not have or fresh > sum(1 for a, k in zip(before, ks) if a == k) or len(before) != len(ks):
            version = int(meta.get("version", 0)) + 1
            out = d / f"pv_{version:05d}.mp4"
            join(d, parts, audio, out)
            fsutil.write_text(d / "preview.json", json.dumps({
                "base": base, "keys": shown, "file": out.name, "version": version,
                "last_seconds": round(time.time() - t_start, 1) if fresh == len(ks) else meta.get("last_seconds")}))
            clean(d, base, ks, [out.name, str(meta.get("file"))], keep=set(shown))
            if first_join is None:
                first_join = time.time() - t_start
        missing = [i for i, k in enumerate(ks) if not chunk_file(d, i, k).exists()]
        if not missing:
            break
        # 3. the next window: the one she is looking at; then the quick ones (no person mask to compute), in order
        _video, _inf, _tl, ms, r = store._renderer(sid, st, W)
        i = pick(missing, wins, fps, focus, lambda a, b: len(mask_subset(r.mask_frames(a, b), lambda f: ms.path(f).exists())))
        f0, n = wins[i]
        key = ks[i]
        def say(text: str | None) -> None:          # what is being done right now, in her words (shown under the player)
            with _cv:
                _jobs.setdefault(sid, {})["detail"] = text
        with _cv:
            _jobs.setdefault(sid, {})["now"] = i

        def abort() -> bool:
            with _cv:
                if (_jobs.get(sid) or {}).get("gen", 0) == gen:
                    return False
            c = _context(sid)                       # the plan changed: is this window still wanted like this?
            return c is None or c[4][i] != key

        try:
            need = r.mask_frames(f0 / fps, (f0 + n) / fps)
            todo = mask_subset(need, lambda f: ms.path(f).exists())
            if todo:
                step = [0]

                say(f"Finding you in the picture (so text can go behind you): 0 of {len(todo)} pictures. "
                    "The very first time this also loads a helper file (about 170 MB) – that can take some minutes.")

                def mp(_f, step=step, total=len(todo)):
                    step[0] += 1
                    say(f"Finding you in the picture (so text can go behind you): {step[0]} of {total} pictures")
                    if step[0] % 4 == 0 and abort():
                        raise Aborted()
                ms.ensure(todo, mp)
                masks_made += len(todo)
            say("Drawing the effects of this part")
            src = analysis.frames(video, W, H, start=max(0.0, (f0 - 0.5) / fps) if f0 else 0.0, n=n, src_fps=rate)
            encode(src, W, H, rate, chunk_file(d, i, key), fn=lambda fr, k: r.frame(fr, f0 + k), abort=abort)
            rendered += 1
        except Aborted:
            continue
    return {"seconds": round(time.time() - t_start, 2), "rendered": rendered, "masks": masks_made,
            "first_join": round(first_join, 2) if first_join is not None else None}


# ---------------------------------------------------------------- one picture at once

def still(sid: str, t: float) -> Path:
    """One frame of the current plan at preview size (a second at most) – shown while the moving preview of that
    part is still being rendered, so she never looks at an outdated picture."""
    from PIL import Image

    from ..errors import UserError
    from . import store
    ctx = _context(sid)
    if ctx is None:
        raise UserError("There is no plan for the current cut – please press \"Suggest a plan\".")
    st, info, _tl, _base, ks = ctx
    fps = info["fps"]
    fi = max(0, min(int(round(t * fps)), int(round(info["duration"] * fps)) - 1))
    wins = windows(info["duration"], fps)
    i = min(len(wins) - 1, fi // wins[0][1])
    d = folder(sid)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"s_{i:03d}_{ks[i]}_{fi:05d}.jpg"
    if out.exists():
        return out
    W, _H = size(info)
    video, inf, _tl2, ms, r = store._renderer(sid, st, W)
    if fi in set(r.mask_frames(fi / fps, (fi + 1) / fps)) and not any(ms.path(fi + k).exists() for k in (0, 1, -1, 2, -2)):
        ms.ensure([fi])
    fr = analysis.frame_at(video, max(0.0, (fi - 0.5) / fps), inf["width"], inf["height"])
    if fr is None:
        raise UserError("This moment could not be read from the video.")
    tmp = d / f"s_{i:03d}_{ks[i]}_{fi:05d}.part.jpg"
    Image.fromarray(r.frame(fr, fi)).save(tmp, quality=85)
    fsutil.replace(tmp, out)
    return out
