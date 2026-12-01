"""Thumbnail style "botanical" (Carina's new channel look, 1 Dec 2026).

Bright, clean, feminine: cream/ivory background, soft watercolour leaves in the upper-left and lower-left corners,
watercolour washes, soft curved colour shapes along the bottom with a thin accent line, big bold uppercase text on
the LEFT (main words dark green, highlighted words lilac, yellow underline + small yellow doodle), her photo on the
RIGHT (cut-out, never retouched, no text on her). All drawn by the app – no AI image, no pink.

Colour schemes (she can combine or use one colour):
  combo   dark green text + lilac highlight, yellow accents, green leaves, lilac + yellow waves   (default)
  lilac   lilac highlight, lilac leaves/waves, lilac underline
  yellow  dark green text + yellow highlight, yellow waves/underline, green leaves
  green   green highlight, green leaves/waves, yellow underline
"""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import thumbmaker as tm

W, H = 1280, 720
CREAM = (254, 245, 233)
LILAC = (186, 132, 180)          # measured from her example thumbnail
LILAC_SOFT = (231, 196, 224)
YELLOW = (253, 202, 85)
YELLOW_SOFT = (253, 232, 170)
GREEN_TEXT = (66, 74, 34)        # dark olive for the main words
LEAF = (122, 142, 96)
LEAF_DARK = (86, 104, 64)

SCHEMES = {
    "combo": {"hl": LILAC, "main": GREEN_TEXT, "under": YELLOW, "doodle": YELLOW, "leaf": LEAF, "wave": LILAC_SOFT,
              "wave2": YELLOW_SOFT, "wash": LILAC_SOFT, "wash2": YELLOW_SOFT, "line": (214, 178, 96)},
    "lilac": {"hl": LILAC, "main": GREEN_TEXT, "under": LILAC, "doodle": LILAC, "leaf": (170, 140, 175),
              "wave": LILAC_SOFT, "wave2": (241, 222, 238), "wash": LILAC_SOFT, "wash2": (241, 222, 238),
              "line": (186, 150, 190)},
    "yellow": {"hl": (232, 168, 40), "main": GREEN_TEXT, "under": YELLOW, "doodle": YELLOW, "leaf": LEAF,
               "wave": YELLOW_SOFT, "wave2": (254, 240, 205), "wash": YELLOW_SOFT, "wash2": (254, 240, 205),
               "line": (214, 178, 96)},
    "green": {"hl": (104, 128, 60), "main": GREEN_TEXT, "under": YELLOW, "doodle": YELLOW, "leaf": LEAF,
              "wave": (214, 226, 196), "wave2": YELLOW_SOFT, "wash": (222, 232, 206), "wash2": YELLOW_SOFT,
              "line": (150, 170, 110)},
}


def _wash(size, colour, blobs, seed):
    """Soft watercolour wash: overlapping blurred blobs with paper-like grain."""
    rnd = random.Random(seed)
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for cx, cy, r in blobs:
        for _ in range(7):
            ox, oy, rr = rnd.uniform(-r * .3, r * .3), rnd.uniform(-r * .3, r * .3), r * rnd.uniform(.6, 1.0)
            d.ellipse((cx + ox - rr, cy + oy - rr * .8, cx + ox + rr, cy + oy + rr * .8), fill=rnd.randint(60, 120))
    m = m.filter(ImageFilter.GaussianBlur(28))
    a = np.asarray(m).astype(np.float32)
    grain = np.random.default_rng(seed).normal(1.0, 0.12, a.shape)
    a = np.clip(a * grain, 0, 255).astype(np.uint8)
    layer = Image.new("RGBA", size, colour + (0,))
    layer.putalpha(Image.fromarray(a))
    return layer


def _branch(layer, x0, y0, ang, length, colour, seed, scale=1.0):
    """Watercolour branch: curved stem with pairs of soft leaves (fill + darker vein)."""
    rnd = random.Random(seed)
    S = 2
    big = Image.new("RGBA", (layer.width * S, layer.height * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    pts = []
    for i in range(30):
        t = i / 29
        a = ang + math.sin(t * 2.2) * 0.25
        pts.append((x0 + math.cos(a) * length * t, y0 + math.sin(a) * length * t))
    d.line([(x * S, y * S) for x, y in pts], fill=colour + (200,), width=int(3 * S * scale), joint="curve")
    for i in range(3, 29, 3):
        bx, by = pts[i]
        t = i / 29
        for side in (-1, 1):
            la = ang + side * (0.9 + rnd.uniform(-.15, .15))
            ll = (46 - 22 * t) * scale * rnd.uniform(.85, 1.1)
            lw = ll * 0.36
            cx, cy = bx + math.cos(la) * ll * .55, by + math.sin(la) * ll * .55
            leaf = Image.new("RGBA", (int(ll * 2 * S), int(ll * 2 * S)), (0, 0, 0, 0))
            ld = ImageDraw.Draw(leaf)
            c = leaf.width / 2
            ld.ellipse((c - ll * S * .5, c - lw * S * .5, c + ll * S * .5, c + lw * S * .5),
                       fill=colour + (rnd.randint(95, 140),))
            ld.line((c - ll * S * .5, c, c + ll * S * .45, c), fill=tuple(int(v * .8) for v in colour) + (150,), width=S)
            leaf = leaf.rotate(-math.degrees(la), resample=Image.BICUBIC)
            big.alpha_composite(leaf, (int(cx * S - leaf.width / 2), int(cy * S - leaf.height / 2)))
    big = big.filter(ImageFilter.GaussianBlur(0.8))
    layer.alpha_composite(big.resize(layer.size, Image.LANCZOS))


def _waves(layer, sch):
    d = ImageDraw.Draw(layer)
    S = 2
    big = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(big)
    top = [(x * S, (H - 70 + 26 * math.sin(x / 210 + 0.6)) * S) for x in range(0, W + 1, 8)]
    bd.polygon(top + [(W * S, H * S), (0, H * S)], fill=sch["wave"] + (235,))
    top2 = [(x * S, (H - 38 + 18 * math.sin(x / 160 + 2.1)) * S) for x in range(0, int(W * .62) + 1, 8)]
    bd.polygon(top2 + [(W * .62 * S, H * S), (0, H * S)], fill=sch["wave2"] + (230,))
    line = [(x * S, (H - 96 + 30 * math.sin(x / 260 + 0.2)) * S) for x in range(0, int(W * .78) + 1, 6)]
    bd.line(line, fill=sch["line"] + (210,), width=int(2.2 * S), joint="curve")
    layer.alpha_composite(big.resize((W, H), Image.LANCZOS))
    return d


def _doodle(layer, x, y, colour, s=1.0):
    """Three little hand-drawn 'shine' strokes (like her example)."""
    S = 3
    big = Image.new("RGBA", (int(160 * S * s), int(160 * S * s)), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    for k, (a, ln) in enumerate(((-1.25, 70), (-0.75, 82), (-0.25, 62))):
        bx, by = 20 * S * s + k * 22 * S * s, 130 * S * s - k * 10 * S * s
        ex, ey = bx + math.cos(a) * ln * S * s, by + math.sin(a) * ln * S * s
        for wdt in range(int(15 * S * s), 0, -S):
            t = 1 - wdt / (15 * S * s)
            d.line((bx, by, bx + (ex - bx) * (0.15 + 0.85 * t), by + (ey - by) * (0.15 + 0.85 * t)), fill=colour + (255,),
                   width=max(1, wdt))
    layer.alpha_composite(big.resize((int(160 * s), int(160 * s)), Image.LANCZOS), (int(x), int(y)))


def _underline(layer, x0, x1, y, colour):
    S = 3
    big = Image.new("RGBA", (int((x1 - x0) * S) + 40, 60 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    w = big.width - 40
    for k, (dy, th) in enumerate(((22, 9), (34, 6))):
        pts_t, pts_b = [], []
        for i in range(41):
            t = i / 40
            taper = min(1, t * 6, (1 - t) * 4) * th * S
            yy = (dy + 6 * math.sin(t * 3 + k)) * S
            pts_t.append((20 + w * t, yy - taper / 2))
            pts_b.append((20 + w * t, yy + taper / 2))
        d.polygon(pts_t + pts_b[::-1], fill=colour + (235 if k == 0 else 190,))
    layer.alpha_composite(big.resize((big.width // S, big.height // S), Image.LANCZOS), (int(x0) - 7, int(y)))


def _lines(title1: str, title2: str) -> list[tuple[str, bool]]:
    """Headline rows: (text, highlighted). Word 2 = highlighted (lilac); *word* in either part = highlighted."""
    rows: list[tuple[str, bool]] = []
    for part, hl in ((title1, False), (title2, True)):
        for ln in (part or "").replace("|", "\n").split("\n"):
            ln = ln.strip()
            if ln:
                star = ln.startswith("*") and ln.endswith("*")
                rows.append((ln.strip("*").upper(), hl or star))
    return rows or [("TITEL", False)]


def compose(cut: Image.Image, face, title1: str, title2: str, scheme: str = "combo",
            person: dict | None = None, text: dict | None = None) -> tm.Result:
    sch = SCHEMES.get(scheme, SCHEMES["combo"])
    canvas = Image.new("RGBA", (W, H), CREAM + (255,))
    # soft warm light + watercolour washes
    canvas.alpha_composite(_wash((W, H), sch["wash"], [(120, 60, 200), (60, 260, 140)], 3))
    canvas.alpha_composite(_wash((W, H), sch["wash2"], [(30, 420, 120)], 5))
    # botanical leaves upper-left and lower-left
    leaves = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _branch(leaves, -20, 150, -0.35, 360, sch["leaf"], 1, 1.6)
    _branch(leaves, 10, 40, 0.12, 260, sch["leaf"], 2, 1.25)
    _branch(leaves, -20, 700, -0.95, 250, sch["leaf"], 3, 1.5)
    _branch(leaves, 60, 730, -0.6, 250, sch["leaf"], 4, 1.25)
    canvas.alpha_composite(leaves)
    _waves(canvas, sch)

    # her photo on the right, big, cut at the bottom edge; never covered by text
    p = person or {}
    target_h = H * 1.04 * float(p.get("s", 1))
    s = target_h / cut.height
    if face:
        fh = max(1e-3, face[3] - face[1]) * cut.height
        s = min(s, H * 0.40 / fh)
    pw, ph = int(cut.width * s), int(cut.height * s)
    fcx = ((face[0] + face[2]) / 2) if face else 0.5
    x = int(W * 0.72 - fcx * pw + float(p.get("dx", 0)) * W)
    x = max(int(W * 0.45), min(W - int(pw * 0.55), x))
    y = int(H - ph + ph * 0.03 + float(p.get("dy", 0)) * H)
    pers = cut.resize((pw, ph), Image.LANCZOS)
    # no shadow in this bright look (it showed as a grey haze around her on cream).
    # Where her photo itself ends (arm/shoulder cut by the photo edge), fade that straight edge softly instead of
    # leaving a hard vertical line in the middle of the thumbnail.
    a = np.asarray(pers.getchannel("A")).astype(np.float32)
    fade = max(8, int(pw * 0.06))
    if (a[:, 0] > 200).mean() > 0.12 and x > 0:
        a[:, :fade] *= np.linspace(0, 1, fade)[None, :] ** 1.5
    if (a[:, -1] > 200).mean() > 0.12 and x + pw < W:
        a[:, -fade:] *= np.linspace(1, 0, fade)[None, :] ** 1.5
    pers.putalpha(Image.fromarray(a.astype(np.uint8)))
    canvas.paste(pers, (x, y), pers)
    pbox = (x, y, x + pw, y + ph)
    fb = None
    if face:
        fb = (int(x + face[0] * pw), int(y + face[1] * ph), int(x + face[2] * pw), int(y + face[3] * ph))

    # headline on the left: as big as fits the free space left of her
    rows0 = _lines(title1, title2)
    tx = text or {}
    left, right = 60 + int(float(tx.get("dx", 0)) * W), min(int(W * 0.60), max(x, int(W * 0.40)) - 20)
    area_w = right - left

    def fit(rows):
        size = int(150 * float(tx.get("s", 1)))
        while size > 40:
            fonts = [tm.font("black", int(size * (1.12 if hl else 1.0))) for _, hl in rows]
            widths = [f.getlength(t) for f, (t, _) in zip(fonts, rows)]
            heights = [f.size * 1.02 for f in fonts]
            if max(widths) <= area_w and sum(heights) <= H * 0.56:
                break
            size -= 6
        return size, fonts, widths, heights
    # long rows ("INNERER FEIND") are split into one word per row when that makes the text bigger
    split = [(w_, hl) for t, hl in rows0 for w_ in t.split()]
    cand = [rows0] + ([split] if len(split) > len(rows0) and len(split) <= 4 else [])
    best = max(cand, key=lambda r: fit(r)[0])
    rows = best
    size, fonts, widths, heights = fit(rows)
    total = sum(heights)
    top = int(max(150, (H - 70 - total) / 2 + 20) + float(tx.get("dy", 0)) * H)   # below the top leaves
    d = ImageDraw.Draw(canvas)
    boxes = []
    yy = top
    cx = left + area_w / 2
    for (t, hl), f, wdt, hgt in zip(rows, fonts, widths, heights):
        col = sch["hl"] if hl else sch["main"]
        d.text((cx, yy + hgt / 2), t, font=f, fill=col + (255,), anchor="mm")
        boxes.append((int(cx - wdt / 2), int(yy), int(cx + wdt / 2), int(yy + hgt)))
        yy += hgt
    # yellow brush underline under the block, shine doodle top-right of the first row
    last = boxes[-1]
    _underline(canvas, max(left, last[0] + 30), min(right, last[2] - 10), last[3] + 4, sch["under"])
    first = boxes[0]
    # doodle sits above the top-right corner of the title (its strokes end at the first row's top edge)
    _doodle(canvas, min(int(W * 0.62) - 160, max(b[2] for b in boxes) - 30), max(0, first[1] - 150), sch["doodle"], 1.3)

    warnings = []
    if fb and any(tm._overlaps(b, fb, 4) for b in boxes):
        warnings.append("The title touches your face – use shorter words or make yourself smaller.")
    if any(b[2] > x + pw * 0.15 and b[3] > y + ph * 0.05 for b in boxes) and x < right:
        warnings.append("The title is close to you – move yourself to the right or make the text smaller.")
    for (t, _), f in zip(rows, fonts):
        if f.size * 0.72 * 360 / W < 14:
            warnings.append(f"“{t}” is too small on a phone (360 px preview) – use fewer words.")
            break
    return tm.Result(canvas.convert("RGB"), "botanical", fb, boxes, [1.0] * len(boxes), warnings, pbox)
