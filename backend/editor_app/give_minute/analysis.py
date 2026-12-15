"""Looks at the video once: face box over time (smoothed), free areas left/right of the head, dark objects.

- Face: MediaPipe face landmarks (already used by the app) on 6 small frames per second; OpenCV Haar cascade as
  fallback. `FaceTrack.at(t)` = median of all boxes within ±0.5 s (so text does not jitter with her head).
- Dark objects (the black microphone): median brightness of ~16 frames on a coarse grid. Brown text is not placed
  where that grid is dark.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

import numpy as np

from .. import media

SAMPLE_FPS = 6.0
AW = 960                 # analysis width
VERSION = 1
GRID = (64, 36)
BOX_SCALE, BOX_DX, BOX_DY = 1.59, 0.05, -0.10
DARK_LEVEL = 62          # 0..255 – darker than this = "dark object"


def frames(video: Path, w: int, h: int, fps: float | None = None, start: float = 0.0, n: int | None = None,
           src_fps: str | None = None):
    """Yield RGB frames (numpy h×w×3) through ffmpeg. bt709 → RGB without any colour change."""
    args = [media.ffmpeg(), "-v", "error", "-nostdin"]
    if start > 0:
        args += ["-ss", f"{start:.4f}"]
    args += ["-i", str(video)]
    vf = []
    if fps:
        vf.append(f"fps={fps}")
    elif src_fps:
        vf.append(f"fps={src_fps}")
    vf.append(f"scale={w}:{h}:flags=bicubic:in_color_matrix=bt709:in_range=tv")
    args += ["-vf", ",".join(vf)]
    if n:
        args += ["-frames:v", str(n)]
    args += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=w * h * 3 * 2,
                         creationflags=media._NO_WINDOW)
    try:
        size = w * h * 3
        while True:
            buf = p.stdout.read(size)  # type: ignore[union-attr]
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()
    finally:
        p.kill()
        p.wait()


def frame_at(video: Path, t: float, w: int, h: int) -> np.ndarray | None:
    for fr in frames(video, w, h, start=max(0.0, t), n=1):
        return fr
    return None


class FaceTrack:
    """samples: [[t, x, y, w, h], …] in pixels of a W×H picture."""

    def __init__(self, samples: list, W: int, H: int, src_w: int | None = None):
        a = np.array(samples, np.float32).reshape(-1, 5) if samples else np.zeros((0, 5), np.float32)
        if len(a) and src_w and src_w != W:
            a[:, 1:] *= W / src_w
        self.a, self.W, self.H = a, W, H

    def __len__(self) -> int:
        return len(self.a)

    def at(self, t: float) -> tuple[float, float, float, float] | None:
        if not len(self.a):
            return None
        sel = self.a[np.abs(self.a[:, 0] - t) <= 0.5]
        if not len(sel):
            sel = self.a[[int(np.argmin(np.abs(self.a[:, 0] - t)))]]
        x, y, w, h = np.median(sel[:, 1:], axis=0)
        return float(x), float(y), float(w), float(h)

    def center(self, t: float) -> tuple[float, float] | None:
        f = self.at(t)
        return (f[0] + f[2] / 2, f[1] + f[3] / 2) if f else None


class DarkMap:
    def __init__(self, grid: list | np.ndarray):
        self.g = np.array(grid, np.float32)

    def fraction(self, x0: float, y0: float, x1: float, y1: float, W: int, H: int) -> float:
        """Share of the box (pixels of a W×H picture) that lies on a dark object."""
        gh, gw = self.g.shape
        a, b = int(max(0, x0) / W * gw), int(np.ceil(min(W, x1) / W * gw))
        c, d = int(max(0, y0) / H * gh), int(np.ceil(min(H, y1) / H * gh))
        if b <= a or d <= c:
            return 0.0
        return float((self.g[c:d, a:b] < DARK_LEVEL).mean())


def free_areas(face: tuple[float, float, float, float], W: int, H: int, k: float) -> dict:
    """Free width left/right of the head (pixels), with the approved 170 px gap (at 3840)."""
    x, y, w, h = face
    gap = 170 * k
    return {"left": max(0.0, x - gap - 60 * k), "right": max(0.0, W - 130 * k - (x + w + gap))}


def haar_like(x0: float, y0: float, x1: float, y1: float) -> list[float]:
    """The approved gaps (170 px next to the head …) were tuned on OpenCV Haar boxes, which are square and clearly
    larger than the landmark outline (they include hair and ears). Convert, calibrated on her two approved videos."""
    bw, bh = x1 - x0, y1 - y0
    side = BOX_SCALE * bw
    cx, cy = (x0 + x1) / 2 + BOX_DX * bw, (y0 + y1) / 2 + BOX_DY * bh
    return [cx - side / 2, cy - side / 2, side, side]


def _mediapipe_faces(video: Path, w: int, h: int, progress, total: int) -> list | None:
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        from .. import gaze
        opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(gaze.model_path())),
                                            running_mode=vision.RunningMode.VIDEO, num_faces=1)
        out = []
        with vision.FaceLandmarker.create_from_options(opts) as lm:
            for i, fr in enumerate(frames(video, w, h, fps=SAMPLE_FPS)):
                media.check_cancel()
                t = i / SAMPLE_FPS
                res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=fr), int(t * 1000))
                if res.face_landmarks:
                    pts = np.array([(p.x * w, p.y * h) for p in res.face_landmarks[0]])
                    x0, y0 = pts.min(axis=0)
                    x1, y1 = pts.max(axis=0)
                    out.append([round(t, 3), *haar_like(float(x0), float(y0), float(x1), float(y1))])
                if progress and total:
                    progress(min(1.0, i / total))
        return out
    except media.Cancelled:
        raise
    except Exception:  # noqa: BLE001 – MediaPipe/model not available → Haar cascade
        return None


def _haar_faces(video: Path, w: int, h: int, progress, total: int) -> list:
    import cv2
    xml = Path(getattr(getattr(cv2, "data", None), "haarcascades", "")) / "haarcascade_frontalface_default.xml"
    if not xml.is_file():          # newer OpenCV builds ship without the cascade files
        return []
    c = cv2.CascadeClassifier(str(xml))
    out = []
    for i, fr in enumerate(frames(video, w, h, fps=SAMPLE_FPS)):
        media.check_cancel()
        g = cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY)
        f = c.detectMultiScale(g, 1.1, 5, minSize=(w // 12, w // 12))
        if len(f):
            x, y, bw, bh = max(f, key=lambda r: r[2] * r[3])
            out.append([round(i / SAMPLE_FPS, 3), float(x), float(y), float(bw), float(bh)])
        if progress and total:
            progress(min(1.0, i / total))
    return out


def analyse(video: Path, info: dict, progress: Callable[[float], None] | None = None) -> dict:
    """→ {version, w, h, faces: [[t,x,y,w,h]…] (pixels at width `w`), face_source, dark: grid, warnings}."""
    W, H = info["width"], info["height"]
    w = min(AW, W)
    h = int(round(H * w / W / 2)) * 2
    total = int(info["duration"] * SAMPLE_FPS)
    warnings: list[str] = []
    faces = _mediapipe_faces(video, w, h, (lambda f: progress(f * 0.85)) if progress else None, total)
    source = "mediapipe"
    if faces is None:
        faces = _haar_faces(video, w, h, (lambda f: progress(f * 0.85)) if progress else None, total)
        source = "haar"
    if len(faces) < max(3, total * 0.2):
        warnings.append("Your face was found in only a few frames – text positions use the picture centre there. "
                        "Please check the test stills carefully.")
    # dark objects: median of evenly spread frames
    gs = []
    n = 16
    for k in range(n):
        fr = frame_at(video, info["duration"] * (k + 0.5) / n, GRID[0] * 4, GRID[1] * 4)
        if fr is not None:
            lum = fr.astype(np.float32) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
            gs.append(lum.reshape(GRID[1], 4, GRID[0], 4).mean(axis=(1, 3)))
        if progress:
            progress(0.85 + 0.15 * (k + 1) / n)
    dark = np.median(np.array(gs), axis=0) if gs else np.full((GRID[1], GRID[0]), 255.0)
    return {"version": VERSION, "w": w, "h": h, "faces": faces, "face_source": source,
            "dark": np.round(dark).astype(int).tolist(), "warnings": warnings}


def load(data: dict, W: int, H: int) -> tuple[FaceTrack, DarkMap]:
    return FaceTrack(data.get("faces") or [], W, H, data.get("w")), DarkMap(data.get("dark") or [[255]])
