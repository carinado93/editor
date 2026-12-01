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
  pink    pink highlight, pink leaves/waves/underline (her rose look)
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
GREEN_TEXT = (84, 104, 44)       # olive green for the main words (her example "STOP ASKING")
BROWN_TEXT = (84, 40, 24)        # dark brown for in-between words ("WHAT'S", "SEI")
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
    "pink": {"hl": (214, 104, 112), "main": BROWN_TEXT, "under": (226, 130, 138), "doodle": BROWN_TEXT,
             "leaf": (214, 150, 158), "wave": (246, 205, 210), "wave2": (250, 226, 228), "wash": (246, 205, 210),
             "wash2": (250, 226, 228), "line": (214, 150, 140)},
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


def _lines(title1: str, title2: str) -> list[tuple[str, str]]:
    """Headline rows: (text, role). role: "main" (green) for word 1, "mid" (brown) for the first rows of word 2,
    "hl" (highlight colour) for the last row of word 2. *row* forces the highlight."""
    rows: list[tuple[str, str]] = []
    p1 = [x.strip() for x in (title1 or "").replace("|", "\n").split("\n") if x.strip()]
    p2 = [x.strip() for x in (title2 or "").replace("|", "\n").split("\n") if x.strip()]
    for ln in p1:
        rows.append((ln.strip("*").upper(), "hl" if ln.startswith("*") and ln.endswith("*") else "main"))
    for k, ln in enumerate(p2):
        star = ln.startswith("*") and ln.endswith("*")
        rows.append((ln.strip("*").upper(), "hl" if star or k == len(p2) - 1 else "mid"))
    return rows or [("TITEL", "main")]


def _photo_blend(canvas: Image.Image, photo: Image.Image, face_photo, p: dict):
    """Her real photo (room, plant, window included) on the right, fading softly into the cream on the left –
    like her example thumbnails. Never retouched. The photo always fills the right part to the top, right and
    bottom edges. Returns (pbox = visible area, face box in the thumbnail)."""
    ph_img = photo.convert("RGB")
    vis_left = int(W * 0.34)                       # the photo is visible from here to the right edge
    s = max(H / ph_img.height, (W - vis_left) / ph_img.width) * float(p.get("s", 1))
    if face_photo:
        fh = max(1e-3, face_photo[3] - face_photo[1]) * ph_img.height
        s = max(s, min(H * 0.30 / fh, s * 1.8))   # face big enough (zooms into wide photos)
    pw, ph = int(ph_img.width * s), int(ph_img.height * s)
    img = ph_img.resize((pw, ph), Image.LANCZOS)
    fcx = ((face_photo[0] + face_photo[2]) / 2) if face_photo else 0.5
    fcy = ((face_photo[1] + face_photo[3]) / 2) if face_photo else 0.4
    x = int(W * 0.78 - fcx * pw + float(p.get("dx", 0)) * W)   # face well to the right → more room for the title
    y = int(H * 0.38 - fcy * ph + float(p.get("dy", 0)) * H)
    x = min(max(x, W - pw), vis_left)              # covers vis_left … right edge
    y = min(max(y, H - ph), 0)                     # covers top … bottom
    fb = None
    if face_photo:
        fb = (int(x + face_photo[0] * pw), int(y + face_photo[1] * ph), int(x + face_photo[2] * pw),
              int(y + face_photo[3] * ph))
    # soft fade from vis_left – ends before her face/hair so she is never faded
    face_left = (fb[0] - int((fb[2] - fb[0]) * 0.6)) if fb else int(W * 0.62)
    fade = int(max(170, min(W * 0.24, face_left - vis_left)))
    ramp = np.clip((np.arange(pw) + x - vis_left) / max(1, fade), 0, 1) ** 1.4
    mask = Image.fromarray((np.repeat(ramp[None, :], ph, 0) * 255).astype(np.uint8))
    canvas.paste(img, (x, y), mask)
    return (vis_left, 0, W, H), fb


def compose(cut: Image.Image, face, title1: str, title2: str, scheme: str = "combo",
            person: dict | None = None, text: dict | None = None, photo: Image.Image | None = None,
            photo_face=None) -> tm.Result:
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

    p = person or {}
    if photo is not None:
        pbox, fb = _photo_blend(canvas, photo, photo_face, p)
        # text may use the space up to her hair (not just up to where the photo starts)
        tx_right = (fb[0] - int((fb[2] - fb[0]) * 0.7)) if fb else int(W * 0.58)
        x, y, pw, ph = max(pbox[0], min(int(W * 0.62), tx_right)), 0, W - pbox[0], H
        _waves(canvas, sch)   # the waves run over the photo's lower edge too
        return _title_and_finish(canvas, sch, title1, title2, text, x, y, pw, ph, pbox, fb)
    _waves(canvas, sch)
    # cut-out on the right, big, cut at the bottom edge; never covered by text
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

    return _title_and_finish(canvas, sch, title1, title2, text, x, y, pw, ph, pbox, fb)


def _title_and_finish(canvas, sch, title1, title2, text, x, y, pw, ph, pbox, fb) -> tm.Result:
    rows0 = _lines(title1, title2)
    tx = text or {}
    left, right = 60 + int(float(tx.get("dx", 0)) * W), min(int(W * 0.60), max(x, int(W * 0.34)) - 20)
    area_w = right - left

    def fit(rows):
        size = int(150 * float(tx.get("s", 1)))
        while size > 40:
            fonts = [tm.font("black", int(size * (1.12 if role == "hl" else 1.0))) for _, role in rows]
            widths = [f.getlength(t) for f, (t, _) in zip(fonts, rows)]
            heights = [f.size * 1.02 for f in fonts]
            if max(widths) <= area_w and sum(heights) <= H * 0.56:
                break
            size -= 6
        return size, fonts, widths, heights
    # long rows ("INNERER FEIND") are split into one word per row when that makes the text bigger
    split = []
    for t, role in rows0:   # "WHAT'S WRONG" → "WHAT'S" (brown) + "WRONG" (highlight)
        ws = t.split()
        for j, w_ in enumerate(ws):
            split.append((w_, role if (role != "hl" or j == len(ws) - 1) else "mid"))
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
    for (t, role), f, wdt, hgt in zip(rows, fonts, widths, heights):
        col = {"hl": sch["hl"], "mid": BROWN_TEXT}.get(role, sch["main"])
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


# ------------------------------------------------------------------ v3: exactly like her two references
def _sprig(layer, base, tip, n, leaf_len, colour, seed, outline=False):
    """One sprig: thin curved stem from base to tip, n long pointed leaves alternating left/right + one at the tip
    (watercolour fill with a darker centre vein; outline=True draws line-art leaves like her pink version)."""
    rnd = random.Random(seed)
    S = 3
    big = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    (x0, y0), (x1, y1) = base, tip
    mx, my = (x0 + x1) / 2 + (y1 - y0) * 0.12, (y0 + y1) / 2 - (x1 - x0) * 0.12
    pts = [((1 - t) ** 2 * x0 + 2 * (1 - t) * t * mx + t * t * x1, (1 - t) ** 2 * y0 + 2 * (1 - t) * t * my + t * t * y1)
           for t in (i / 40 for i in range(41))]
    dark = tuple(int(v * 0.72) for v in colour)
    d.line([(x * S, y * S) for x, y in pts], fill=dark + (210,), width=int(2.6 * S), joint="curve")

    def leaf(cx, cy, ang, ln):
        wd = ln * 0.30
        poly = []
        for i in range(25):            # pointed both ends (vesica)
            t = i / 24
            poly.append((t * ln, math.sin(t * math.pi) * wd / 2))
        poly += [(x, -y) for x, y in reversed(poly)]
        ca, sa = math.cos(ang), math.sin(ang)
        tp = [((cx + x * ca - y * sa) * S, (cy + x * sa + y * ca) * S) for x, y in poly]
        if outline:
            d.line(tp + [tp[0]], fill=colour + (230,), width=int(2.2 * S))
        else:
            d.polygon(tp, fill=colour + (rnd.randint(225, 245),))                       # painted, opaque
            d.polygon(tp[: len(tp) // 2], fill=tuple(min(255, v + 28) for v in colour) + (150,))   # lighter half
        d.line(((cx * S, cy * S), ((cx + ln * 0.9 * ca) * S, (cy + ln * 0.9 * sa) * S)), fill=dark + (170,),
               width=int(1.4 * S))
    ang_stem = math.atan2(y1 - y0, x1 - x0)
    for k in range(n):
        t = 0.18 + 0.78 * k / max(1, n - 1)
        i = int(t * 40)
        bx, by = pts[i]
        side = -1 if k % 2 == 0 else 1
        leaf(bx, by, ang_stem + side * (0.75 + rnd.uniform(-0.1, 0.1)), leaf_len * (1.05 - 0.25 * t))
    leaf(x1, y1, ang_stem + rnd.uniform(-0.1, 0.1), leaf_len * 0.85)
    layer.alpha_composite(big.resize((W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.4)))


def _cover_photo(photo: Image.Image, face_photo, p: dict, mask: Image.Image | None = None):
    """Her photo over the WHOLE thumbnail, face at about 73 % / 38 %.
    The room behind her is softly out of focus (like her references); where the photo is not wide enough, the room
    continues with a mirrored copy of the photo – blurred, so it simply reads as more room. She herself (cut-out
    mask) stays sharp on top, so the whole frame is one photo – no cream half, no hard edges."""
    img = photo.convert("RGB")
    s = (H / img.height) * float(p.get("s", 1))
    if face_photo:
        fh = max(1e-3, face_photo[3] - face_photo[1]) * img.height
        s = max(s, min(H * 0.30 / fh, s * 1.6))
    pw, ph = int(img.width * s), int(img.height * s)
    big = img.resize((pw, ph), Image.LANCZOS)
    fcx = ((face_photo[0] + face_photo[2]) / 2) if face_photo else 0.5
    fcy = ((face_photo[1] + face_photo[3]) / 2) if face_photo else 0.4
    x = int(W * 0.73 - fcx * pw + float(p.get("dx", 0)) * W)
    y = int(H * 0.38 - fcy * ph + float(p.get("dy", 0)) * H)
    x = max(W - pw, min(x, W))          # right edge always covered
    y = min(0, max(H - ph, y))
    room = Image.new("RGB", (W, H))
    m_full = mask.convert("L").resize((pw, ph), Image.LANCZOS) if mask is not None else None
    empty = big
    if m_full is not None:              # the room without her (filled in), so the mirrored copies show no ghost
        import cv2
        sc = 480 / max(pw, ph)
        small = np.asarray(big.resize((max(1, int(pw * sc)), max(1, int(ph * sc))), Image.BILINEAR))
        mm = (np.asarray(m_full.resize((small.shape[1], small.shape[0]), Image.BILINEAR)) > 40).astype(np.uint8) * 255
        mm = cv2.dilate(mm, np.ones((41, 41), np.uint8))      # generous: no colour of her (red shirt) leaks into the room
        filled = cv2.inpaint(small, mm, 25, cv2.INPAINT_TELEA)
        empty = Image.fromarray(filled).filter(ImageFilter.GaussianBlur(6)).resize((pw, ph), Image.BILINEAR)
    flip = empty.transpose(Image.FLIP_LEFT_RIGHT)
    xx, k = x, 0
    room.paste(empty, (x, y))
    while xx > 0:                       # mirrored copies continue the room to the left
        xx -= pw
        k += 1
        room.paste(flip if k % 2 else empty, (xx, y))
    room = room.filter(ImageFilter.GaussianBlur(9))       # room softly out of focus, like the reference (plant, window)
    pmask = None
    if m_full is not None:              # her, sharp, on top of the soft room (seam hidden: same photo underneath)
        ma = np.asarray(m_full).astype(np.float32)
        fade = max(12, pw // 14)        # where the PHOTO cuts her off (left/right edge inside the thumbnail): fade out
        if x > 0 and (ma[:, 0] > 128).mean() > 0.05:
            ma[:, :fade] *= np.linspace(0, 1, fade)[None, :] ** 1.3
        if x + pw < W and (ma[:, -1] > 128).mean() > 0.05:
            ma[:, -fade:] *= np.linspace(1, 0, fade)[None, :] ** 1.3
        soft = Image.fromarray(ma.astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
        room.paste(big, (x, y), soft)
        pmask = Image.new("L", (W, H), 0)
        pmask.paste(soft, (x, y))
    else:                               # no mask: the sharp photo fades into the soft room on its left side
        feather = min(260, pw // 2)
        fm = np.ones((ph, pw), np.float32)
        fm[:, :feather] = np.linspace(0, 1, feather)[None, :] ** 1.2
        room.paste(big, (x, y), Image.fromarray((fm * 255).astype(np.uint8)))
    fb = None
    if face_photo:
        fb = (int(x + face_photo[0] * pw), int(y + face_photo[1] * ph), int(x + face_photo[2] * pw),
              int(y + face_photo[3] * ph))
    return room, fb, pmask


def compose_reference(photo: Image.Image, face_photo, title1: str, title2: str, scheme: str = "combo",
                      person: dict | None = None, text: dict | None = None,
                      mask: Image.Image | None = None) -> tm.Result:
    """The look of her two reference thumbnails ("SEI CRINGE" lilac/yellow and pink): whole background = her photo,
    bright and airy, cream fade behind the text on the left, her face softly lit, 1 watercolour patch, 2 sprigs,
    1 wave with a thin gold line, 2-row title, small doodle, one brush underline."""
    sch = SCHEMES.get(scheme, SCHEMES["combo"])
    bg, fb, pmask = _cover_photo(photo, face_photo, person or {}, mask)
    # like her reference: on the right her REAL room, bright and airy (window light, plant keeps its green),
    # softly out of focus; on the left it melts into cream with no visible border; she stays natural and solid
    pm = (np.asarray(pmask).astype(np.float32) / 255)[..., None] if pmask is not None else np.zeros((H, W, 1), np.float32)
    room_only = 1 - pm
    a = np.asarray(bg).astype(np.float32) / 255
    cream = np.array(CREAM, np.float32) / 255
    bright = 1 - (1 - a) * 0.55                               # high-key room (bright window light)
    lum = bright.mean(axis=2, keepdims=True)
    bright = lum + (bright - lum) * 1.35                       # keep colours (green plant) despite the brightening
    bright = np.clip(bright * 0.92 + cream * 0.08, 0, 1)
    x = np.linspace(0, 1, W, dtype=np.float32)
    w = (np.clip((0.58 - x) / 0.26, 0, 1) ** 1.3).astype(np.float32)[None, :, None]   # left: cream, smooth blend
    room = bright * (1 - w) + cream * w
    a = a * pm + room * room_only
    # face softly highlighted (her wish): gentle light around the face
    if fb:
        cx, cy = (fb[0] + fb[2]) / 2, (fb[1] + fb[3]) / 2
        r = (fb[3] - fb[1]) * 1.25
        yy, xx = np.ogrid[:H, :W]
        g = np.clip(1 - np.sqrt(((xx - cx) / (r * 1.1)) ** 2 + ((yy - cy) / r) ** 2), 0, 1) ** 1.5
        a = a + (1 - a) * g[..., None] * 0.12
    canvas = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).convert("RGBA")
    # one watercolour patch top-left (+ a yellow wash on the left edge in the combo look)
    patch = _wash((W, H), sch["wash"], [(150, 10, 210), (40, 100, 160)], 7)
    canvas.alpha_composite(patch)
    canvas.alpha_composite(patch)          # twice: a solid watercolour patch like in the references
    if scheme == "combo":
        yw = _wash((W, H), YELLOW_SOFT, [(-20, 270, 120)], 9)
        canvas.alpha_composite(yw)
        canvas.alpha_composite(yw)
    # two sprigs: top-left and bottom-left
    outline = scheme == "pink"
    _sprig(canvas, (-10, 150), (290, 30), 6, 86, sch["leaf"], 11, outline)
    _sprig(canvas, (190, 735), (20, 440), 6, 84, sch["leaf"], 12, outline)
    # bottom: one wave from the left + a lighter band + thin gold line arching to the bottom right
    S = 2
    big = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(big)
    def taper(x_, end):   # 0 → 1 over the last third: the shape runs smoothly into the bottom edge
        return min(1.0, max(0.0, (x_ - end * 0.62) / (end * 0.38))) ** 1.6
    e1, e2 = W * 0.70, W * 0.64
    band = [(x_ * S, ((H - 118 + 40 * math.sin(x_ / 300 + 0.4)) * (1 - taper(x_, e1)) + (H + 4) * taper(x_, e1)) * S)
            for x_ in range(0, int(e1) + 1, 8)]
    bd.polygon(band + [(e1 * S, H * S), (0, H * S)], fill=sch["wave2"] + (255,))
    wave = [(x_ * S, ((H - 82 + 34 * math.sin(x_ / 260 + 1.0)) * (1 - taper(x_, e2)) + (H + 4) * taper(x_, e2)) * S)
            for x_ in range(0, int(e2) + 1, 8)]
    bd.polygon(wave + [(e2 * S, H * S), (0, H * S)], fill=sch["wave"] + (255,))
    line = [((1 - t) ** 2 * 120 + 2 * (1 - t) * t * 520 + t * t * 900,
             (1 - t) ** 2 * (H - 60) + 2 * (1 - t) * t * (H - 140) + t * t * (H + 10)) for t in (i / 60 for i in range(61))]
    bd.line([(x_ * S, y_ * S) for x_, y_ in line], fill=sch["line"] + (230,), width=int(2.2 * S), joint="curve")
    canvas.alpha_composite(big.resize((W, H), Image.LANCZOS))
    tx_right = (fb[0] - int((fb[2] - fb[0]) * 0.75)) if fb else int(W * 0.58)
    if pmask is not None:   # never write on her: stop before her hair/hands in the rows where the title sits
        band = np.asarray(pmask)[int(H * 0.12):int(H * 0.80)] > 100
        cols = np.nonzero(band.any(axis=0))[0]
        if len(cols):
            tx_right = min(tx_right, int(cols[0]) - 24)
    tx_right = max(int(W * 0.36), min(int(W * 0.60), tx_right))
    return _title_and_finish(canvas, sch, title1, title2, text, tx_right, 0, W - tx_right, H, (tx_right, 0, W, H), fb)
