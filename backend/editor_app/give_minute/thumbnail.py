"""The "Give me 1 minute" thumbnail – ONE renderer for the Thumbnail tab and for the Give-me-1-minute mode.

Look (her two published thumbnails "STARTING OVER" and "ANXIETY"): her own photo on one side, the other side is
the same photo's wall/curtain strip, stretched and blurred (only a strip that does not contain her – blurring the
whole picture gives ghost faces). On that calm side one left-aligned text block: a small italic line
("give me 1 minute…"), one or two condensed brown lines ("I'LL CHANGE HOW YOU / FEEL ABOUT") and the topic huge
in lilac on one or two lines. No boxes, no decoration; brown text only has the soft cream glow of the series.

Everything is measured in layout units of a 1920×1080 picture (`U` scales them to the real size):
her face ends up at about 3/4 of the width, the text is auto-fitted so that it never touches her (person mask),
never leaves the picture, and the topic is as large as fits. Her photo is only scaled, moved and cropped – never
recoloured; the optional light veil lies on the text side only and never on her.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from . import draw

LW, LH = 1920, 1080              # layout units
MARGIN = 66                      # text to the picture edge
TOP = 150                        # top of the italic line
BOTTOM = 985                     # the text block ends above this
GAP = 44                         # free space between text and her
MAX_BLOCK = 930                  # the block never gets wider than this
SMALL, MIDDLE, TOPIC_MAX, TOPIC_MIN = 115, 108, 330, 70
FACE_X, FACE_Y, FACE_H = 0.75, 0.30, 0.24     # where her face goes and how tall it is (fractions of the picture)
STRIP = 0.12                     # part of the photo's width that is stretched behind the text
FADE = 150                       # soft join between strip and photo
VEIL = (252, 250, 247)
MIN_CONTRAST = {"brown": 4.5, "lilac": 2.6}
SMALL_W = 320                    # "how it looks in the feed"
SMALL_TOPIC_PX = 22              # the topic's letter height at 320 px wide should be at least this

DEFAULT_SMALL = "give me 1 minute…"
MIDDLES = ["I'LL CHANGE HOW YOU FEEL ABOUT", "I'LL CHANGE YOUR PERCEPTION ABOUT"]
PLACEHOLDER = "YOUR TOPIC"


@dataclass
class Options:
    small: str = DEFAULT_SMALL
    middle: str = MIDDLES[0]
    topic: str = ""
    side: str = "auto"           # where the TEXT goes: auto | left | right
    size: float = 1.0            # text size 0.6 … 1.4
    ypos: float = 0.0            # text up (−1) … down (+1)
    zoom: float = 1.0            # photo zoom 1 … 2.5 (below 1 only as far as the photo still fills the height)
    dx: float = 0.0              # photo shift, fractions of the picture width (+ = to the right)
    dy: float = 0.0              # photo shift, fractions of the picture height (+ = down)
    lighten: float | None = None  # None = automatic (only when the text would be hard to read), else 0 … 0.85

    @classmethod
    def from_dict(cls, d: dict | None) -> "Options":
        d = d or {}

        def num(k, lo, hi, default):
            try:
                return float(min(hi, max(lo, float(d.get(k, default)))))
            except (TypeError, ValueError):
                return default
        lighten = d.get("lighten")
        return cls(small=str(d.get("small", DEFAULT_SMALL))[:60], middle=str(d.get("middle", MIDDLES[0]))[:80],
                   topic=str(d.get("topic", ""))[:40], side=d.get("side") if d.get("side") in ("left", "right") else "auto",
                   size=num("size", 0.6, 1.4, 1.0), ypos=num("ypos", -1, 1, 0.0), zoom=num("zoom", 0.5, 2.5, 1.0),
                   dx=num("dx", -1, 1, 0.0), dy=num("dy", -1, 1, 0.0),
                   lighten=None if lighten in (None, "", "auto") else num("lighten", 0, 0.85, 0.0))


@dataclass
class Result:
    image: Image.Image
    side: str                                  # where the text is: left | right
    lines: list[dict] = field(default_factory=list)   # kind, text, size, box [x0, y0, x1, y1] in 1920×1080 units
    face_box: list[int] | None = None          # in 1920×1080 units
    person_box: list[int] | None = None
    person: np.ndarray | None = None           # her mask on the picture (LH/4 × LW/4, 0…255)
    lighten: float = 0.0
    contrast: dict = field(default_factory=dict)
    topic_px_small: float = 0.0                # letter height of the topic at 320 px wide
    placeholder: bool = False
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def small(self) -> Image.Image:
        return self.image.resize((SMALL_W, SMALL_W * 9 // 16), Image.LANCZOS)

    def info(self) -> dict:
        return {"side": self.side, "lines": self.lines, "face_box": self.face_box, "person_box": self.person_box,
                "lighten": round(self.lighten, 2), "contrast": self.contrast,
                "topic_px_small": round(self.topic_px_small, 1), "placeholder": self.placeholder,
                "warnings": self.warnings, "notes": self.notes}


def _lum(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float32) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


# ---------------------------------------------------------------- where she is

def face_from_mask(mask: np.ndarray) -> list[float] | None:
    """Rough face box (0…1) from the person mask when no face was found (sunglasses, hat, far away)."""
    m = mask > 127
    rows = np.where(m.any(axis=1))[0]
    if rows.size < 8:
        return None
    h, w = m.shape
    top, bh = int(rows[0]), int(rows[-1] - rows[0] + 1)
    band = m[top:top + max(4, int(bh * 0.14))]
    cols = np.where(band.any(axis=0))[0]
    if cols.size < 2:
        return None
    hw = float(np.median(band.sum(axis=1)[band.sum(axis=1) > 0]))
    cx = (cols[0] + cols[-1]) / 2
    fw, fh = 0.8 * hw, 1.1 * hw
    y0 = top + 0.3 * hw
    return [max(0.0, (cx - fw / 2) / w), max(0.0, y0 / h), min(1.0, (cx + fw / 2) / w), min(1.0, (y0 + fh) / h)]


def _edge_calm(photo: Image.Image, face: list[float] | None) -> tuple[float, float]:
    """How bright and calm the left / right edge of the photo is (that strip gets stretched behind the text):
    luminance of its darker tenth, in the rows that will be visible."""
    small = photo.convert("RGB").resize((240, max(8, round(240 * photo.height / photo.width))), Image.BILINEAR)
    lum = _lum(np.asarray(small))
    h, w = lum.shape
    r0, r1 = 0, h
    if face:
        win = (face[3] - face[1]) * h / FACE_H
        cy = (face[1] + face[3]) / 2 * h
        r0, r1 = int(max(0, cy - FACE_Y * win)), int(min(h, cy + (1 - FACE_Y) * win))
        if r1 - r0 < 8:
            r0, r1 = 0, h
    k = max(2, int(STRIP * w))
    return float(np.percentile(lum[r0:r1, :k], 10)), float(np.percentile(lum[r0:r1, -k:], 10))


def detect_side(photo: Image.Image | None, face: list[float] | None, mask: np.ndarray | None) -> str:
    """Where the text goes. She clearly on one side → the other side. She near the middle (most portraits) →
    the side whose photo edge is brighter and calmer (in her two thumbnails: the curtain, not the cushions /
    the red chair); no clear difference → away from where she is; nothing known → left."""
    cx = None
    if face:
        cx = (face[0] + face[2]) / 2
    elif mask is not None and (mask > 127).any():
        cx = float(np.where(mask > 127)[1].mean()) / mask.shape[1]
    if cx is not None and abs(cx - 0.5) > 0.15:
        return "right" if cx < 0.5 else "left"
    if photo is not None:
        left, right = _edge_calm(photo, face)
        if abs(left - right) > 0.03 and abs(left - right) > 0.15 * max(left, right):
            return "left" if left > right else "right"
    if cx is None:
        return "left"
    return "right" if cx < 0.5 else "left"


# ---------------------------------------------------------------- background

def _background(photo: Image.Image, mask: Image.Image | None, face: list[float] | None, o: Options, W: int, H: int,
                flipped: bool) -> tuple[Image.Image, Image.Image, list[float] | None, list[str]]:
    """Text on the LEFT, she on the right (the caller mirrors for the other side).
    → picture, her mask on the picture (L, W/4·U … see `MASK_DIV`), face box in picture pixels, warnings."""
    U = W / LW
    pw, ph = photo.size
    warnings: list[str] = []
    s_cover = H / ph
    if face:
        s_face = FACE_H * H / max(1.0, (face[3] - face[1]) * ph)
        s_fit = W / pw
        s = s_fit if (pw / ph >= 1.2 and s_fit >= s_cover and 0.8 <= s_fit / s_face <= 1.25) else s_face
        s = min(s, 1.2 * U * max(1.0, 1920 / max(pw, ph)))       # do not blow a small face up into mush
    else:
        s = max(s_cover, W / pw) if pw >= ph else max(s_cover, 0.55 * W / pw)
    s = max(s_cover, s * o.zoom)
    sw, sh = max(1, round(pw * s)), max(1, round(ph * s))
    dx = (-o.dx if flipped else o.dx) * W
    if face:
        x0 = FACE_X * W - s * pw * (face[0] + face[2]) / 2
        y0 = FACE_Y * H - s * ph * (face[1] + face[3]) / 2
    else:
        x0 = W - sw if sw < W else (W - sw) / 2
        y0 = (H - sh) * 0.2
    x0 = round(min(W * 0.75, max(W - sw, x0 + dx)))
    y0 = round(min(0, max(H - sh, y0 + o.dy * H)))
    big = photo.resize((sw, sh), Image.LANCZOS)
    mbig = mask.resize((sw, sh), Image.BILINEAR) if mask is not None else None
    # where the photo starts: at its own edge, or – when it reaches far behind the text – a bit before her
    person_left = None
    if mbig is not None:
        cols = np.where((np.asarray(mbig.crop((max(0, -x0), -y0, min(sw, W - x0), -y0 + H))) > 127).any(axis=0))[0]
        if cols.size:
            person_left = max(0, x0) + int(cols[0])
    elif face:
        person_left = int(x0 + s * pw * (face[0] - 0.9 * (face[2] - face[0])))
    cut = max(x0, 0)
    if person_left is not None:
        cut = max(cut, min(person_left - int(0.22 * W), int(0.5 * W)))
    cut = max(0, cut)
    canvas = Image.new("RGB", (W, H))
    canvas.paste(big, (x0, y0))
    if cut > 0:
        fade = int(FADE * U)
        a = max(0, min(sw - 2, cut - x0 - int(STRIP * sw)))        # strip = the columns just before the cut
        b = max(a + 2, min(sw, a + int(STRIP * sw)))
        if mbig is not None:                                       # never a strip with her in it
            rows = np.asarray(mbig.crop((a, -y0, b, -y0 + H))) > 127
            hit = np.where(rows.any(axis=0))[0]
            if hit.size:
                b = max(a + 2, a + int(hit[0]) - int(8 * U))
                if b - a < 0.03 * sw:
                    warnings.append("You are very close to the edge of the photo on the text side – a photo with "
                                    "more room next to you (or the other text side) looks calmer.")
        strip = big.crop((a, -y0, b, -y0 + H)).resize((cut + fade, H), Image.BICUBIC)
        strip = strip.filter(ImageFilter.GaussianBlur(15 * U))
        ramp = np.clip((np.arange(W, dtype=np.float32) - cut) / max(1, fade), 0, 1)
        alpha = Image.fromarray(np.tile((ramp * 255).astype(np.uint8), (H, 1)))
        back = canvas.copy()
        back.paste(strip, (0, 0))
        canvas = Image.composite(canvas, back, alpha)
    mcan = Image.new("L", (W, H), 0)
    if mbig is not None:
        mcan.paste(mbig, (x0, y0))
        if cut > 0:   # what is hidden behind the strip is not "her" any more
            keep = np.clip((np.arange(W, dtype=np.float32) - cut) / max(1, int(FADE * U)) * 2, 0, 1)
            mcan = Image.fromarray((np.asarray(mcan) * keep[None, :]).astype(np.uint8))
    fbox = None
    if face:
        fbox = [x0 + s * pw * face[0], y0 + s * ph * face[1], x0 + s * pw * face[2], y0 + s * ph * face[3]]
    return canvas, mcan, fbox, warnings


# ---------------------------------------------------------------- text fit

def middle_lines(text: str) -> list[str]:
    """'I'LL CHANGE HOW YOU' / 'FEEL ABOUT': the last two words go on the second line. "/" or a new line = her break."""
    text = text.strip().upper()
    if "/" in text or "\n" in text:
        return [" ".join(p.split()) for p in text.replace("\n", "/").split("/") if p.strip()][:2]
    w = text.split()
    if len(w) <= 3:
        return [" ".join(w)] if w else []
    cut = max(2, len(w) - 2)
    return [" ".join(w[:cut]), " ".join(w[cut:])]


def topic_splits(topic: str) -> list[list[str]]:
    """All ways to write the topic: on one line, or on two (break between any two words; "/" = her break)."""
    t = topic.strip().upper()
    if "/" in t or "\n" in t:
        return [[" ".join(p.split()) for p in t.replace("\n", "/").split("/") if p.strip()][:2]]
    w = t.split()
    if not w:
        return []
    return [[" ".join(w)]] + [[" ".join(w[:k]), " ".join(w[k:])] for k in range(1, len(w))]


def _ink(text: str, kind: str, size: int) -> tuple[float, float, float, float]:
    """Ink box of a line relative to its origin on the baseline: left, top (negative), right, bottom."""
    return draw.font(kind, size).getbbox(text, anchor="ls")


class _Fit:
    """Free columns per row band, from her mask (in layout units)."""

    def __init__(self, person: np.ndarray, side: str):
        self.m = person > 110                   # (LH/4, LW/4)
        self.side = side
        self.k = LW / self.m.shape[1]

    def limits(self, y0: float, y1: float) -> tuple[float, float]:
        r0 = max(0, int(y0 / self.k) - 2)
        r1 = min(self.m.shape[0], int(y1 / self.k) + 3)
        cols = np.where(self.m[r0:r1].any(axis=0))[0] if r1 > r0 else np.array([])
        if self.side == "left":
            hi = MARGIN + MAX_BLOCK
            if cols.size:
                hi = min(hi, cols[0] * self.k - GAP)
            return MARGIN, hi
        lo = LW - MARGIN - MAX_BLOCK
        if cols.size:
            lo = max(lo, (cols[-1] + 1) * self.k + GAP)
        return lo, LW - MARGIN


def _block(small: str, mids: list[str], topic: list[str], s1: int, s2: int, s3: int, top: float,
           centre_mids: bool = False) -> list[dict]:
    """Lines top-down with their baselines (gaps as in her two thumbnails)."""
    out, y = [], top
    if small:
        l, t, r, b = _ink("gim", "ital", s1)        # same line height whatever she writes
        base = y - t
        out.append({"kind": "small", "text": small, "font": "ital", "size": s1, "color": "brown", "base": base})
        y = base + 0.58 * s1
    for i, ln in enumerate(mids):
        base = y + 0.87 * s2
        out.append({"kind": "middle", "text": ln, "font": "anton", "size": s2, "color": "brown", "base": base})
        y = base + 0.14 * s2
    if mids:
        y += 38 - 0.14 * s2
    elif small:
        y += 10
    for ln in topic:
        base = y + 0.87 * s3
        out.append({"kind": "topic", "text": ln, "font": "anton", "size": s3, "color": "lilac", "base": base})
        y = base + 0.125 * s3
    for ln in out:
        l, t, r, b = _ink(ln["text"], ln["font"], ln["size"])
        ln["ink"] = (l, ln["base"] + t, r, ln["base"] + b)
        ln["dx"] = 0.0
    mid = [ln for ln in out if ln["kind"] == "middle"]
    if centre_mids and len(mid) > 1:
        # text on the right (her Anxiety thumbnail): the brown lines are centred to each other
        widest = max(ln["ink"][2] - ln["ink"][0] for ln in mid)
        for ln in mid:
            l, t, r, b = ln["ink"]
            ln["dx"] = (widest - (r - l)) / 2
            ln["ink"] = (l + ln["dx"], t, r + ln["dx"], b)
    return out


def _place(lines: list[dict], fit: _Fit) -> tuple[float, bool, list[bool]]:
    """→ x of the block (origin of every line), fits?, per line fits?"""
    lim = [fit.limits(ln["ink"][1], ln["ink"][3]) for ln in lines]
    if fit.side == "left":
        x = MARGIN
    else:
        widest = max(ln["ink"][2] for ln in lines)
        x = max(max(lo for lo, _ in lim), LW - MARGIN - widest)
    ok = [x + ln["ink"][0] >= lo - 6 and x + ln["ink"][2] <= hi + 0.5 for ln, (lo, hi) in zip(lines, lim)]
    bottom = max(ln["ink"][3] for ln in lines)
    return x, all(ok) and bottom <= BOTTOM, ok


def layout(o: Options, person: np.ndarray, side: str) -> tuple[list[dict], float, list[str]]:
    """Sizes and line breaks so that nothing touches her or leaves the picture; topic as large as fits."""
    fit = _Fit(person, side)
    warnings: list[str] = []
    small = " ".join(o.small.split())
    mids = middle_lines(o.middle)
    splits = topic_splits(o.topic) or [[]]
    top = TOP + o.ypos * 150
    best = None
    for k in (1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.65, 0.6, 0.55, 0.5):
        s1, s2 = int(SMALL * o.size * k), int(MIDDLE * o.size * k)
        cand = None
        for sp in splits:
            if not sp:
                lines = _block(small, mids, [], s1, s2, 0, top, side == "right")
                cand = (0, lines) if lines else None
                break
            lo, hi = TOPIC_MIN, int(TOPIC_MAX * max(o.size, 0.6))
            got = None
            while lo <= hi:                      # largest topic size that fits
                mid = (lo + hi) // 2
                lines = _block(small, mids, sp, s1, s2, mid, top, side == "right")
                _x, ok, per = _place(lines, fit)
                topic_ok = all(p for p, ln in zip(per, lines) if ln["kind"] == "topic") and \
                    max(ln["ink"][3] for ln in lines) <= BOTTOM
                if topic_ok:
                    got, lo = (mid, lines), mid + 1
                else:
                    hi = mid - 1
            if got and (cand is None or got[0] > cand[0] * 1.04):
                cand = got
        if cand is None:
            continue
        x, ok, per = _place(cand[1], fit)
        best = (cand[1], x, ok)
        if ok:
            break
    if best is None:
        sp = splits[-1]
        lines = _block(small, mids, sp, int(SMALL * 0.5), int(MIDDLE * 0.5), TOPIC_MIN if sp else 0, top, side == "right")
        if not lines:
            return [], MARGIN, warnings
        x, ok, _ = _place(lines, fit)
        best = (lines, x, ok)
    lines, x, ok = best
    if not ok:
        warnings.append("The text does not fit next to you. Use a shorter topic, put the text on the other side, "
                        "or make the photo smaller / move it away from the text.")
    return lines, x, warnings


# ---------------------------------------------------------------- contrast

def contrast_ratio(a: float, b: float) -> float:
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _line_contrast(bg: np.ndarray, lines: list[dict], x: float, U: float) -> dict:
    """Worst contrast per colour: text colour against the darker third of what lies behind the line."""
    out: dict = {}
    for ln in lines:
        l, t, r, b = ln["ink"]
        reg = bg[max(0, int(t * U)):max(1, int(b * U)), max(0, int((x + l) * U)):max(1, int((x + r) * U))]
        if reg.size == 0:
            continue
        back = float(np.percentile(_lum(reg[::2, ::2]), 35))
        c = contrast_ratio(float(_lum(np.array(draw.COLORS[ln["color"]], np.uint8))), back)
        out[ln["color"]] = round(min(out.get(ln["color"], 99.0), c), 2)
    return out


def _veil(W: int, H: int, lines: list[dict], x: float, side: str, person: Image.Image, U: float) -> np.ndarray:
    """0…1: full behind the text block, fading out towards her, nothing on her."""
    x0 = min(x + ln["ink"][0] for ln in lines) * U
    x1 = max(x + ln["ink"][2] for ln in lines) * U
    cols = np.arange(W, dtype=np.float32)
    soft = 260 * U
    ramp = np.clip(1 - (cols - (x1 + 50 * U)) / soft, 0, 1) if side == "left" else np.clip(1 - ((x0 - 50 * U) - cols) / soft, 0, 1)
    ramp = ramp * ramp * (3 - 2 * ramp)
    small = person.resize((LW // 4, LH // 4), Image.BILINEAR).point(lambda v: 255 if v > 24 else 0)
    wide = small.filter(ImageFilter.MaxFilter(11)).filter(ImageFilter.GaussianBlur(1.6)).resize((W, H), Image.BILINEAR)
    return ramp[None, :] * (1 - np.asarray(wide).astype(np.float32) / 255)


# ---------------------------------------------------------------- compose

def compose(photo: Image.Image, opts: Options | dict | None = None, face: list[float] | None = None,
            mask: Image.Image | np.ndarray | None = None, width: int = LW, face_cx: float | None = None) -> Result:
    """photo = her own picture. face = [x0, y0, x1, y1] 0…1 in the photo (or None). mask = she in the photo
    (any size, 0…255, or None). width = 1920 for the final, smaller for the live preview."""
    o = opts if isinstance(opts, Options) else Options.from_dict(opts)
    photo = ImageOps.exif_transpose(photo).convert("RGB")
    W, H = int(width), int(width) * 9 // 16
    U = W / LW
    mimg = None
    if mask is not None:
        mimg = mask if isinstance(mask, Image.Image) else Image.fromarray(np.asarray(mask).astype(np.uint8))
        mimg = mimg.convert("L")
        if max(mimg.size) > 1200:
            mimg = mimg.resize((round(mimg.width * 1200 / max(mimg.size)), round(mimg.height * 1200 / max(mimg.size))))
    notes: list[str] = []
    if not face and mimg is not None:
        face = face_from_mask(np.asarray(mimg))
    if not face and face_cx is not None:
        face = [max(0.0, face_cx - 0.07), 0.18, min(1.0, face_cx + 0.07), 0.44]
    side = o.side if o.side in ("left", "right") else detect_side(photo, face, None if mimg is None else np.asarray(mimg))
    flipped = side == "right"
    if flipped:
        photo_f = ImageOps.mirror(photo)
        mask_f = ImageOps.mirror(mimg) if mimg is not None else None
        face_f = [1 - face[2], face[1], 1 - face[0], face[3]] if face else None
    else:
        photo_f, mask_f, face_f = photo, mimg, face
    canvas, mcan, fbox, warnings = _background(photo_f, mask_f, face_f, o, W, H, flipped)
    if flipped:
        canvas, mcan = ImageOps.mirror(canvas), ImageOps.mirror(mcan)
        if fbox:
            fbox = [W - fbox[2], fbox[1], W - fbox[0], fbox[3]]
    person = np.asarray(mcan.resize((LW // 4, LH // 4), Image.BILINEAR))
    if mimg is None and fbox:                    # no mask: keep away from a generous box around face and body
        person = np.zeros((LH // 4, LW // 4), np.uint8)
        fw = fbox[2] - fbox[0]
        k = 4 * U
        person[int(max(0, fbox[1] - 0.5 * fw) / k):, int(max(0, fbox[0] - 0.9 * fw) / k):int((fbox[2] + 0.9 * fw) / k) + 1] = 255
    placeholder = not o.topic.strip()
    lay = Options(**{**o.__dict__, "topic": o.topic if not placeholder else PLACEHOLDER})
    lines, x, lw = layout(lay, person, side)
    warnings += lw
    out = np.array(canvas)
    # --- readable? lighten the text side only as much as needed (her examples have a bright, even area there)
    lighten, contrast = 0.0, {}
    if lines:
        veil = None
        steps = [0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.85] if o.lighten is None else [o.lighten]
        for st in steps:
            test = out
            if st > 0:
                if veil is None:
                    veil = _veil(W, H, lines, x, side, mcan, U)[..., None]
                test = (out.astype(np.float32) + (np.array(VEIL, np.float32) - out) * (veil * st)).astype(np.uint8)
            contrast = _line_contrast(test, lines, x, U)
            lighten = st
            if all(contrast.get(c, 99) >= need for c, need in MIN_CONTRAST.items()):
                break
        out = test.copy() if test is out else test
        if o.lighten is None and lighten > 0:
            notes.append("The area behind the text was made a little lighter so that the words read well.")
        low = [c for c, need in MIN_CONTRAST.items() if contrast.get(c, 99) < need]
        if low:
            warnings.append("The text has little contrast against the background behind it"
                            + (" (even after lightening)" if o.lighten is None else "")
                            + ". A photo with a bright, calm wall or curtain next to you works best"
                            + ("" if o.lighten is None else " – or set “Lighten behind text” higher") + ".")
    # --- draw
    glow = max(2, int(round(draw.GLOW_RADIUS / 2 * U)))
    shown = []
    for ln in lines:
        size = max(4, int(round(ln["size"] * U)))
        sp = draw.text_sprite(ln["text"], ln["font"], size, draw.COLORS[ln["color"]], 0,
                              glow if ln["color"] == "brown" else 0)
        asc = draw.font(ln["font"], size).getmetrics()[0]
        draw.blend(out, sp.a, (x + ln.get("dx", 0.0)) * U - sp.ox, ln["base"] * U - asc - sp.oy)
        l, t, r, b = ln["ink"]
        shown.append({"kind": ln["kind"], "text": ln["text"], "size": ln["size"],
                      "box": [int(x + l), int(t), int(round(x + r)), int(round(b))]})
    topic = [ln for ln in lines if ln["kind"] == "topic"]
    cap_small = 0.0
    if topic:
        cap_small = 0.87 * topic[0]["size"] * SMALL_W / LW
        if cap_small < SMALL_TOPIC_PX and not placeholder:
            warnings.append(f"The topic gets small in the feed (about {cap_small:.0f} px tall on a phone). A shorter "
                            "topic, two lines (write “/” where it should break) or a smaller photo makes it bigger.")
    pbox = None
    ys, xs = np.where(person > 110)
    if xs.size:
        pbox = [int(xs.min() * 4), int(ys.min() * 4), int(xs.max() * 4 + 4), int(ys.max() * 4 + 4)]
    return Result(image=Image.fromarray(out), side=side, lines=shown,
                  face_box=[int(v / U) for v in fbox] if fbox else None, person_box=pbox, person=person,
                  lighten=lighten, contrast=contrast, topic_px_small=cap_small, placeholder=placeholder,
                  warnings=warnings, notes=notes)
