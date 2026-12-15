"""Frame renderer for "Give me 1 minute".

Per frame, in this order: 1. cutaway (replaces everything) – else 2. camera (blur push / punch-in / smash impact),
3. the "behind me" layer with the person mask, 4. foreground elements, 5. timer.

The original file is only read. Output: same size, frame rate, length and sound as the original
(H.264, about 11.5 Mbit/s at 4K, AAC, faststart). Colours are passed through unchanged (bt709 both ways).
"""
from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

from .. import fsutil, media
from ..errors import UserError
from . import analysis, effects
from .draw import Ctx

CUT_TYPES = ("cutaway",)
MASK_PAD = 2        # extra mask frames before/after a giant word


def _layer(fn, t: float, it: dict, ctx: Ctx, shape) -> tuple[np.ndarray, np.ndarray]:
    """What an effect draws, as a see-through layer: (colour already multiplied with alpha, alpha). Drawn once on
    black and once on white – the difference is the alpha. Works for every effect without touching it."""
    boxes, ctx.boxes = ctx.boxes, None
    try:
        k = np.zeros(shape, np.uint8)
        w = np.full(shape, 255, np.uint8)
        fn(k, t, it, ctx)
        fn(w, t, it, ctx)
    finally:
        ctx.boxes = boxes
    kf = k.astype(np.float32)
    a = 1.0 - (w.astype(np.float32) - kf).mean(axis=2, keepdims=True) / 255.0
    return kf, np.clip(a, 0.0, 1.0)


_anchors: dict[str, tuple[float, float]] = {}


def _region(a: np.ndarray, region) -> np.ndarray:
    """Alpha of the part of a layer that lies in a vertical band of the picture (x0, x1 as shares of the width)."""
    if not region:
        return a
    W = a.shape[1]
    m = np.zeros((1, W, 1), np.float32)
    m[:, int(round(region[0] * W)):int(round(region[1] * W))] = 1.0
    return a * m


def _anchor(fn, it: dict, ctx: Ctx, shape, region=None) -> tuple[float, float]:
    """The middle of the finished element (all words there) – it grows / shrinks around this point, so it does not
    wander while its words come in."""
    import json
    key = json.dumps([{**it, "adj": None}, shape[1], shape[0], region], sort_keys=True, default=str)
    if key not in _anchors:
        _k, a = _layer(fn, max(it["t0"], it["t1"] - 2.0 / ctx.fps), {**it, "adj": None}, ctx, shape)
        a = _region(a, region)
        ys, xs = np.flatnonzero(a[..., 0].max(axis=1) > 0.02), np.flatnonzero(a[..., 0].max(axis=0) > 0.02)
        _anchors[key] = ((xs[0] + xs[-1]) / 2.0, (ys[0] + ys[-1]) / 2.0) if len(xs) and len(ys) else (shape[1] / 2.0, shape[0] / 2.0)
        if len(_anchors) > 400:
            _anchors.pop(next(iter(_anchors)))
    return _anchors[key]


def draw_item(fn, out: np.ndarray, t: float, it: dict, ctx: Ctx) -> None:
    """Draw one element – with her own size / position for its row (`adj`: scale, dx and dy in % of the picture)."""
    adj = it.get("adj")
    if not adj:
        fn(out, t, it, ctx)
        return
    import cv2
    H, W = out.shape[:2]
    k0, a0 = _layer(fn, t, it, ctx, out.shape)
    if float(a0.max()) < 0.004:
        return
    # one entry = the whole element; several = its pieces (bands of the picture), each with her own size / place
    for e in (adj if isinstance(adj, list) else [adj]):
        region = e.get("region")
        s = float(e.get("scale") or 1.0)
        dx, dy = float(e.get("dx") or 0.0) * W / 100.0, float(e.get("dy") or 0.0) * H / 100.0
        a = _region(a0, region)
        k = k0 if not region else k0 * (a / np.maximum(a0, 1e-6))
        if (s, dx, dy) != (1.0, 0.0, 0.0):
            cx, cy = _anchor(fn, it, ctx, out.shape, region)
            M = np.float32([[s, 0, cx - s * cx + dx], [0, s, cy - s * cy + dy]])
            k = cv2.warpAffine(k, M, (W, H), flags=cv2.INTER_LINEAR)
            a = cv2.warpAffine(a, M, (W, H), flags=cv2.INTER_LINEAR)[..., None]
        rows = np.flatnonzero(a[..., 0].max(axis=1) > 0.003)
        if not len(rows):
            continue
        y0, y1 = int(rows[0]), int(rows[-1]) + 1
        reg = out[y0:y1].astype(np.float32) * (1.0 - a[y0:y1]) + k[y0:y1]
        out[y0:y1] = np.clip(reg, 0, 255).astype(np.uint8)


class Renderer:
    def __init__(self, timeline: list[dict], W: int, H: int, fps: float, duration: float, faces=None, dark=None,
                 masks=None):
        self.timeline = sorted([it for it in timeline if it.get("type") in effects.TYPES and it.get("on", True)],
                               key=lambda it: (it["t0"], it["t1"]))
        tm = [it for it in self.timeline if it["type"] == "timer"]
        self.ctx = Ctx(W, H, fps, duration, faces, dark, tm[0]["t0"] if tm else None, self.timeline)
        self.masks = masks
        self.cuts = [it for it in self.timeline if it["type"] == "cutaway"]
        self.giants = [it for it in self.timeline if it["type"] == "giant_behind"]
        self.fronts = [it for it in self.timeline if it["type"] in effects.FRONT]
        self.timers = tm
        self.missing_masks = 0

    # ---- which frames need a person mask
    def mask_frames(self, t0: float = 0.0, t1: float | None = None) -> list[int]:
        fps, n = self.ctx.fps, int(round(self.ctx.duration * self.ctx.fps))
        out: set[int] = set()
        for g in self.giants:
            a, b = max(g["t0"], t0), min(g["t1"], t1 if t1 is not None else g["t1"])
            if b <= a:
                continue
            for fi in range(max(0, int(a * fps) - MASK_PAD), min(n, int(np.ceil(b * fps)) + MASK_PAD)):
                if not any(c["t0"] <= fi / fps < c["t1"] for c in self.cuts):
                    out.add(fi)
        return sorted(out)

    def frame(self, fr: np.ndarray, fi: int) -> np.ndarray:
        import cv2
        ctx = self.ctx
        t = fi / ctx.fps
        for c in self.cuts:
            if c["t0"] <= t < c["t1"]:
                out = effects.topo(ctx.W, ctx.H).copy()
                draw_item(effects.cutaway, out, t, c, ctx)
                for tm in self.timers:
                    effects.timer(out, t, tm, ctx)
                return out
        cam = effects.camera(self.timeline, t, ctx)
        out = fr
        if cam:
            z, px, py, bl = cam
            out = effects.blurry(effects.zoom_about(fr, z, px, py), bl)
        act = [g for g in self.giants if g["t0"] <= t < g["t1"]]
        if act:
            comp = out.copy()
            for g in act:
                draw_item(effects.giant_behind, comp, t, g, ctx)
            m = self.masks.get(fi, ctx.W, ctx.H) if self.masks is not None else None
            if m is None:
                self.missing_masks += 1
                out = comp
            else:
                if cam:                                   # the mask moves with the camera
                    z, px, py, _ = cam
                    M = np.float32([[z, 0, px - z * px], [0, z, py - z * py]])
                    m = cv2.warpAffine(m, M, (ctx.W, ctx.H), flags=cv2.INTER_LINEAR)[..., None]
                rows = np.flatnonzero(m.max(axis=1) > 0.003)
                if len(rows):
                    a, b = int(rows[0]), int(rows[-1]) + 1
                    mm = m[a:b]
                    reg = comp[a:b].astype(np.float32)
                    reg += (out[a:b].astype(np.float32) - reg) * mm
                    comp[a:b] = reg.astype(np.uint8)
                out = comp
        elif out is fr:
            out = fr.copy()
        for it in self.fronts:
            if it["t0"] <= t < it["t1"]:
                draw_item(effects.FRONT[it["type"]], out, t, it, ctx)
        for tm in self.timers:
            effects.timer(out, t, tm, ctx)
        return out


# ---------------------------------------------------------------- stills

def still(video: Path, info: dict, r: Renderer, t: float) -> np.ndarray | None:
    fi = int(round(t * info["fps"]))
    fr = analysis.frame_at(video, (fi - 0.5) / info["fps"], info["width"], info["height"])
    if fr is None:
        return None
    return r.frame(fr, fi)


def still_times(timeline: list[dict], duration: float, n: int = 12) -> list[float]:
    """Moments where something has just fully appeared: shortly before each element ends / changes."""
    cand: list[tuple[float, int]] = []
    for it in timeline:
        if it["type"] in ("timer", "punch"):
            continue
        end = min(it["t1"], duration) - 0.12
        if end > it["t0"]:
            cand.append((round(end, 2), 2 if it["type"] in ("cutaway", "giant_behind", "blur_push") else 1))
    cand.sort()
    times: list[float] = []
    for tt, _ in cand:
        if not times or tt - times[-1] > 0.8:
            times.append(tt)
    if len(times) > n:
        idx = np.linspace(0, len(times) - 1, n).round().astype(int)
        times = [times[i] for i in sorted(set(idx.tolist()))]
    if 0.0 not in times and (not times or times[0] > 0.5):
        times = [0.0] + times[: n - 1]            # frame 0 already has text – always show it
    return times


def tile(images: list[np.ndarray], labels: list[str], cols: int = 4, cell_w: int = 960) -> Image.Image:
    from PIL import ImageDraw

    from .draw import font
    if not images:
        raise UserError("No stills could be rendered.")
    h0, w0 = images[0].shape[:2]
    ch = int(round(cell_w * h0 / w0))
    bar = max(24, cell_w // 22)                       # time label under each picture – never on top of it
    rows = (len(images) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * (ch + bar)), (30, 24, 20))
    d = ImageDraw.Draw(sheet)
    f = font("inter", int(bar * 0.62))
    for i, (im, lb) in enumerate(zip(images, labels)):
        x, y = (i % cols) * cell_w, (i // cols) * (ch + bar)
        sheet.paste(Image.fromarray(im).resize((cell_w, ch), Image.LANCZOS), (x, y))
        d.text((x + 12, y + ch + bar * 0.12), lb, font=f, fill=(244, 238, 228))
    return sheet


# ---------------------------------------------------------------- full render

def bitrate(W: int, H: int) -> int:
    """About 11.5 Mbit/s at 4K (85–100 MB per minute); 8 Mbit/s at 1080p; in between by pixel count."""
    px, hd, uhd = W * H, 1920 * 1080, 3840 * 2160
    if px >= hd:
        return int(8_000_000 + (11_500_000 - 8_000_000) * min(1.0, (px - hd) / (uhd - hd)))
    return int(max(2_500_000, 8_000_000 * px / hd))


def _encoder(br: int) -> list[str]:
    if "h264_nvenc" in media.h264_encoder():
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-b:v", str(br), "-maxrate", str(int(br * 1.4)),
                "-bufsize", str(br * 2)]
    return ["-c:v", "libx264", "-preset", "veryfast", "-b:v", str(br), "-maxrate", str(int(br * 1.4)),
            "-bufsize", str(br * 2)]


def render(video: Path, out: Path, info: dict, r: Renderer, progress: Callable[[float], None] | None = None,
           start: float = 0.0, end: float | None = None, workers: int = 4, log: Path | None = None) -> dict:
    """Render the video (or the part start…end) with the timeline. Returns {frames, missing_masks}."""
    W, H, fps = info["width"], info["height"], info["fps"]
    rate = info.get("fps_rational") or f"{fps}"
    f0 = int(round(start * fps))
    total = int(round(((end if end is not None else info["duration"]) - start) * fps))
    tmp = out.with_name(out.stem + ".part.mp4")
    args = [media.ffmpeg(), "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
            "-r", rate, "-i", "-"]
    if info.get("has_audio"):
        if start > 0:
            args += ["-ss", f"{f0 / fps:.4f}"]
        if end is not None:
            args += ["-t", f"{total / fps:.4f}"]
        args += ["-i", str(video), "-map", "0:v", "-map", f"1:{info['audio_index']}"]
        # original sound, untouched when it already is AAC
        args += ["-c:a", "copy"] if info.get("audio_codec") == "aac" and start == 0 and end is None \
            else ["-c:a", "aac", "-b:a", "256k"]
    args += ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", *_encoder(bitrate(W, H)),
             *media.SDR_TAGS, "-movflags", "+faststart", str(tmp)]
    errf = open(log or out.with_suffix(".log"), "w", encoding="utf-8", errors="replace")
    enc = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=errf, creationflags=media._NO_WINDOW)
    src = analysis.frames(video, W, H, start=max(0.0, (f0 - 0.5) / fps) if f0 else 0.0, n=total, src_fps=rate)
    done = 0
    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            pending: list = []

            def flush(limit: int):
                nonlocal done
                while len(pending) > limit:
                    o = pending.pop(0).result()
                    enc.stdin.write(np.ascontiguousarray(o).tobytes())  # type: ignore[union-attr]
                    done += 1
                    if progress and done % 5 == 0:
                        progress(min(1.0, done / max(1, total)))
            for i, fr in enumerate(src):
                media.check_cancel()
                pending.append(pool.submit(r.frame, fr, f0 + i))
                flush(workers * 2)
            flush(0)
        enc.stdin.close()  # type: ignore[union-attr]
        if enc.wait() != 0:
            errf.close()
            raise UserError("The video could not be written: " + Path(errf.name).read_text(errors="replace")[-400:])
    except BaseException:
        enc.kill()
        enc.wait()
        errf.close()
        tmp.unlink(missing_ok=True)
        raise
    errf.close()
    fsutil.replace(tmp, out)
    if progress:
        progress(1.0)
    return {"frames": done, "missing_masks": r.missing_masks}
