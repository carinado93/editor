"""Person mask for "giant word behind me" – Carina's biggest point of criticism, so the rule is fixed:

  mask = minimum( isnet-general-use ,  blur( dilate( u2net_human_seg > 100 ) ) )   then   clip((m − 0.35) / 0.35)

isnet gives sharp hair edges but also keeps picture frames on the wall; u2net_human_seg knows what a person is but
is too soft (halo around the head, letters "smeared"). Together: sharp edge, only her.
Masks are computed only for the frames that need one, at 1920 px width, and cached as PNG per frame.
Models are downloaded once into modelle/ (like the thumbnail cut-out does).
"""
from __future__ import annotations

import urllib.request
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

from .. import fsutil, media
from ..config import MODELS_DIR
from ..errors import UserError
from . import analysis

U2NET_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
WORK_W = 1920
_U2 = None


def _u2_session():
    global _U2
    if _U2 is None:
        import onnxruntime as ort
        p = MODELS_DIR / "u2net_human_seg.onnx"
        if not p.exists():
            tmp = p.with_suffix(".part")
            try:
                urllib.request.urlretrieve(U2NET_URL, tmp)     # ~170 MB, only the first time
            except Exception as exc:  # noqa: BLE001
                raise UserError("The person-mask model (u2net_human_seg, 170 MB) could not be downloaded. Please "
                                "check the internet connection and try again.") from exc
            fsutil.replace(tmp, p)
        prov = [x for x in ("CUDAExecutionProvider", "CPUExecutionProvider") if x in ort.get_available_providers()]
        _U2 = ort.InferenceSession(str(p), providers=prov)
    return _U2


def u2net_mask(img: Image.Image) -> np.ndarray:
    """0..1 mask like rembg's u2net_human_seg session (320², ImageNet mean/std, min-max normalised)."""
    s = _u2_session()
    x = np.asarray(img.convert("RGB").resize((320, 320), Image.LANCZOS)).astype(np.float32)
    x = x / max(1.0, float(x.max()))
    x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    out = s.run(None, {s.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    mi, ma = float(out.min()), float(out.max())
    out = (out - mi) / max(1e-6, ma - mi)
    m = Image.fromarray((out * 255).astype(np.uint8)).resize(img.size, Image.LANCZOS)
    return np.asarray(m).astype(np.float32) / 255


def combine(isnet: np.ndarray, u2: np.ndarray) -> np.ndarray:
    """isnet, u2: 0..1 at the same size → uint8 mask (before the curve). Kernel 61 px / blur 12 px at 1920 wide."""
    import cv2
    r = isnet.shape[1] / 1920
    k = max(3, int(61 * r)) | 1
    wide = cv2.dilate((u2 * 255 > 100).astype(np.uint8) * 255, np.ones((k, k), np.uint8))
    wide = cv2.GaussianBlur(wide, (0, 0), max(1.0, 12 * r))
    return np.minimum((isnet * 255).astype(np.uint8), wide)


def curve(m8: np.ndarray) -> np.ndarray:
    return np.clip((m8.astype(np.float32) / 255.0 - 0.35) / 0.35, 0, 1)


def person_mask(rgb: np.ndarray) -> np.ndarray:
    """RGB frame (any size) → combined uint8 mask at that size."""
    from .. import thumb_cutout
    img = Image.fromarray(rgb)
    try:
        a = thumb_cutout.isnet_mask(img)
    except UserError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UserError("The person-mask model (isnet-general-use, 170 MB) could not be loaded or downloaded. "
                        "Please check the internet connection and try again.") from exc
    return combine(a, u2net_mask(img))


class MaskStore:
    """Masks per frame index in a folder (m_00123.png)."""

    def __init__(self, folder: Path, video: Path | None, info: dict | None, fn: Callable | None = None):
        self.dir, self.video, self.info = Path(folder), video, info
        self.fn = fn or person_mask
        self._last: tuple[int, int, int, np.ndarray] | None = None

    def size(self) -> tuple[int, int]:
        W, H = self.info["width"], self.info["height"]
        w = min(WORK_W, W)
        return w, int(round(H * w / W / 2)) * 2

    def path(self, fi: int) -> Path:
        return self.dir / f"m_{fi:05d}.png"

    def missing(self, frames: list[int]) -> list[int]:
        return [f for f in frames if not self.path(f).exists()]

    def ensure(self, frames: list[int], progress: Callable[[float], None] | None = None) -> None:
        """Compute the masks that are not cached yet. Consecutive frames are read in one go."""
        todo = sorted(set(self.missing(frames)))
        if not todo:
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        w, h = self.size()
        fps = self.info["fps"]
        runs: list[list[int]] = []
        for f in todo:
            if runs and f == runs[-1][-1] + 1:
                runs[-1].append(f)
            else:
                runs.append([f])
        done = 0
        for run in runs:
            src = analysis.frames(self.video, w, h, start=max(0.0, (run[0] - 0.5) / fps), n=len(run),
                                  src_fps=self.info.get("fps_rational"))
            for fi, fr in zip(run, src):
                media.check_cancel()
                m = self.fn(fr)
                tmp = self.dir / f"m_{fi:05d}.tmp.png"
                Image.fromarray(m).save(tmp)
                fsutil.replace(tmp, self.path(fi))
                done += 1
                if progress:
                    progress(done / len(todo))

    def get(self, fi: int, W: int, H: int) -> np.ndarray | None:
        """Mask for the frame as float H×W×1 (after the curve); nearest neighbour frame (±2) if one is missing."""
        import cv2
        if self._last and self._last[:3] == (fi, W, H):
            return self._last[3]
        for d in (0, 1, -1, 2, -2):
            p = self.path(fi + d)
            if p.exists():
                m = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
                if m is None:
                    continue
                m = curve(cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR))[..., None]
                self._last = (fi, W, H, m)
                return m
        return None
