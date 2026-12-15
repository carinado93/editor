"""Drawing basics for "Give me 1 minute": colours, fonts, text sprites, alpha blend.

All sizes in the effect library are written for the approved 3840×2160 reference; `Ctx.s()` / `Ctx.x()` / `Ctx.y()`
scale them to the real video size. Frames are numpy RGB arrays (H, W, 3).
"""
from __future__ import annotations

import functools

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..config import ROOT

REF_W, REF_H = 3840, 2160
FONT_DIR = ROOT / "assets" / "fonts"

COLORS = {
    "lilac": (122, 100, 158),        # #7A649E main accent (instead of Dan's red)
    "lilac_light": (205, 191, 224),  # #CDBFE0 accent on brown, underlines
    "brown": (74, 58, 48),           # #4A3A30 text on light footage, cutaway background
    "cream": (244, 238, 228),        # #F4EEE4 text on brown, glow behind brown text
    "olive": (107, 111, 58),         # #6B6F3A small lines
    "paper": (250, 246, 238),
}
FONTS = ("inter", "anton", "ital", "serif")
SP = 0.28          # space between words = size × SP
GLOW_RADIUS = 22   # px at 3840 wide
GLOW_STRENGTH = 1.6


def col(c) -> tuple[int, int, int]:
    if isinstance(c, str):
        return COLORS.get(c, COLORS["brown"])
    return tuple(int(v) for v in c[:3])  # type: ignore[return-value]


@functools.lru_cache(maxsize=512)
def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    size = max(4, int(size))
    if kind == "anton":
        return ImageFont.truetype(str(FONT_DIR / "Anton-Regular.ttf"), size)
    if kind == "ital":
        return ImageFont.truetype(str(FONT_DIR / "CormorantGaramond-SemiBoldItalic.ttf"), size)
    if kind == "serif":
        return ImageFont.truetype(str(FONT_DIR / "CormorantGaramond-SemiBold.ttf"), size)
    try:   # Inter 750 (between Bold and ExtraBold), optical size 32
        f = ImageFont.truetype(str(FONT_DIR / "Inter-Variable.ttf"), size)
        f.set_variation_by_axes([32, 750])
        return f
    except Exception:  # noqa: BLE001 – FreeType without variation support: nearest static weight
        return ImageFont.truetype(str(FONT_DIR / "Inter-ExtraBold.ttf"), size)


def wlen(text: str, kind: str, size: float) -> float:
    return font(kind, int(size)).getlength(text)


def ease(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return 1 - (1 - u) ** 3


class Sprite:
    """RGBA image of one piece of text. (ox, oy) = where the text origin (left, top of the line) sits in it."""
    __slots__ = ("a", "ox", "oy", "tw", "th")

    def __init__(self, a: np.ndarray, ox: int, oy: int, tw: float, th: float):
        self.a, self.ox, self.oy, self.tw, self.th = a, ox, oy, tw, th


@functools.lru_cache(maxsize=1500)
def text_sprite(text: str, kind: str, size: int, color: tuple, blur: int = 0, glow: int = 0,
                glow_color: tuple = COLORS["cream"]) -> Sprite:
    """One line of text. glow = blur radius in px of the soft cream glow (0 = none). Brown text on footage always
    gets it (MaxFilter + blur), otherwise it cannot be read on bright windows."""
    f = font(kind, size)
    tw = f.getlength(text)
    asc, _ = f.getmetrics()
    pad = int(max(12, size * 0.35, glow * 3.2, blur * 3))
    lh = int(size * 1.15)
    img = Image.new("RGBA", (int(tw) + 2 * pad + 2, lh + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((pad, pad + asc), text, font=f, fill=tuple(color) + (255,), anchor="ls")
    if glow:
        k = max(3, int(round(glow * 9 / GLOW_RADIUS)) | 1)
        g = img.split()[3].filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.GaussianBlur(glow))
        g = g.point(lambda v: min(255, int(v * GLOW_STRENGTH)))
        gl = Image.new("RGBA", img.size, tuple(glow_color) + (0,))
        gl.putalpha(g)
        gl.alpha_composite(img)
        img = gl
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    return Sprite(np.asarray(img), pad, pad, tw, lh)


def blend(dst: np.ndarray, rgba, x: float, y: float, op: float = 1.0) -> None:
    """Alpha-blend an RGBA array (or PIL image) onto the RGB frame, top-left at (x, y). Clipped at the edges."""
    a = rgba if isinstance(rgba, np.ndarray) else np.asarray(rgba)
    h, w = a.shape[:2]
    x, y = int(round(x)), int(round(y))
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0 or op <= 0:
        return
    s = a[y0 - y:y1 - y, x0 - x:x1 - x]
    al = s[..., 3:4].astype(np.float32) * (op / 255.0)
    reg = dst[y0:y1, x0:x1].astype(np.float32)
    reg += (s[..., :3].astype(np.float32) - reg) * al
    dst[y0:y1, x0:x1] = reg.astype(np.uint8)


def scaled(a: np.ndarray, sc: float) -> np.ndarray:
    import cv2
    if abs(sc - 1) < 0.004:
        return a
    return cv2.resize(a, (max(1, int(a.shape[1] * sc)), max(1, int(a.shape[0] * sc))), interpolation=cv2.INTER_LINEAR)


def rotated(a: np.ndarray, deg: float) -> np.ndarray:
    if abs(deg) < 0.3:
        return a
    return np.asarray(Image.fromarray(a).rotate(deg, expand=True, resample=Image.BILINEAR))


class Ctx:
    """Everything an effect needs to know about the video it is drawn on."""

    def __init__(self, W: int, H: int, fps: float = 30.0, duration: float = 60.0, faces=None, dark=None,
                 timer_start: float | None = None, timeline: list | None = None):
        self.W, self.H, self.fps, self.duration = W, H, fps, duration
        self.k = min(W / REF_W, H / REF_H)
        self.faces = faces
        self.dark = dark                     # analysis.DarkMap or None
        self.timer_start = timer_start       # None = no timer in this video
        self.timeline = timeline or []
        self.boxes: list | None = None       # when a list: every placed text box is recorded (layout tests)
        self.cache: dict = {}                # per-item layout cache

    def s(self, v: float) -> int:
        return int(round(v * self.k))

    def x(self, v: float) -> float:
        return v * self.W / REF_W

    def y(self, v: float) -> float:
        return v * self.H / REF_H

    def face(self, t: float) -> tuple[float, float, float, float]:
        """(x, y, w, h) in pixels; picture-centre default when no face was found."""
        if self.faces is not None:
            f = self.faces.at(t)
            if f:
                return f
        return self.x(1650), self.y(520), self.x(560), self.y(620)

    def glow(self) -> int:
        return max(2, self.s(GLOW_RADIUS))

    def timer_box(self) -> tuple[float, float, float, float] | None:
        """Corner kept free for the timer pill (x0, y0, x1, y1); None without a timer."""
        if self.timer_start is None:
            return None
        w = wlen("58 sec", "anton", self.s(150)) + self.s(120)
        return self.W - w - self.s(110) - self.s(30), self.H - self.s(230) - self.s(110) - self.s(30), self.W, self.H

    def note(self, tag: str, x0: float, y0: float, x1: float, y1: float) -> None:
        if self.boxes is not None:
            self.boxes.append((tag, x0, y0, x1, y1))

    # ---- text helpers ----
    def word(self, text: str, kind: str, size: int, color, blur: int = 0, glow: bool = True) -> Sprite:
        return text_sprite(text, kind, int(size), col(color), int(blur), self.glow() if glow else 0)

    def put(self, fr: np.ndarray, sp: Sprite, x: float, y: float, op: float = 1.0, tag: str = "text") -> None:
        blend(fr, sp.a, x - sp.ox, y - sp.oy, op)
        if op > 0.5:
            self.note(tag, x, y + sp.th * 0.12, x + sp.tw, y + sp.th * 0.95)

    def pop(self, fr: np.ndarray, t: float, ta: float, text: str, kind: str, size: int, color, x: float, y: float,
            style: str = "blur", op: float = 1.0, glow: bool = True, tag: str = "text") -> None:
        """A word appears at time ta with its text origin at (x, y). Styles: blur (14→0 px in 0.16 s, slightly
        from below), drop (from above), rise (from below), smash (scale 1.9→1.0 in 0.12 s), none."""
        if t < ta:
            return
        k = self.k
        u = 1.0 if ta <= 0 else min(1.0, (t - ta) / 0.16)
        e = ease(u)
        if style == "blur":
            b = int(round((1 - u) * 14 * k / 2)) * 2
            sp = self.word(text, kind, size, color, b, glow)
            blend(fr, sp.a, x - sp.ox, y - sp.oy + (1 - e) * 25 * k, op * e)
        elif style == "drop":
            sp = self.word(text, kind, size, color, 0, glow)
            blend(fr, sp.a, x - sp.ox, y - sp.oy - (1 - e) * 120 * k, op * e)
        elif style == "rise":
            sp = self.word(text, kind, size, color, 0, glow)
            blend(fr, sp.a, x - sp.ox, y - sp.oy + (1 - e) * 140 * k, op * e)
        elif style == "smash":
            uu = 1.0 if ta <= 0 else min(1.0, (t - ta) / 0.12)
            sc = 1.9 - 0.9 * ease(uu)
            sp = self.word(text, kind, size, color, 0, glow)
            a = scaled(sp.a, sc)
            cx, cy = x - sp.ox + sp.a.shape[1] / 2, y - sp.oy + sp.a.shape[0] / 2
            blend(fr, a, cx - a.shape[1] / 2, cy - a.shape[0] / 2, op * min(1.0, uu * 2))
        else:
            sp = self.word(text, kind, size, color, 0, glow)
            blend(fr, sp.a, x - sp.ox, y - sp.oy, op)
        if u >= 1 and op > 0.5:
            self.note(tag, x, y + sp.th * 0.12, x + sp.tw, y + sp.th * 0.95)


def row_image(ctx: Ctx, parts: list[tuple], glow: bool = False, gap: float | None = None) -> tuple[np.ndarray, int, float, float]:
    """Several (text, kind, size, color) parts on one baseline as one RGBA image (for rotating/scaling a line).
    Returns (image, pad, width, height)."""
    sizes = [int(p[2]) for p in parts]
    big = max(sizes)
    pad = int(big * 0.5) + (ctx.glow() * 3 if glow else 0)
    widths = [wlen(p[0], p[1], p[2]) for p in parts]
    gaps = [(sizes[i] * SP if gap is None else gap) for i in range(len(parts) - 1)]
    tw = sum(widths) + sum(gaps)
    asc = max(font(p[1], int(p[2])).getmetrics()[0] for p in parts)
    th = int(big * 1.25)
    img = Image.new("RGBA", (int(tw) + 2 * pad, th + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = pad
    for i, (tx, kind, size, color) in enumerate(parts):
        d.text((x, pad + asc), tx, font=font(kind, int(size)), fill=col(color) + (255,), anchor="ls")
        x += widths[i] + (gaps[i] if i < len(gaps) else 0)
    return np.asarray(img), pad, tw, th
