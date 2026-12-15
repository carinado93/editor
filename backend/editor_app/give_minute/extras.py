"""What goes with the video: thumbnail 1920×1080, title ideas, description, exactly 5 hashtags, YouTube tags.

Thumbnail = the approved layout of the series: her own photo (or a frame of this video) on the right, the left
side filled with a soft blur of the same picture, the topic as giant lilac words *behind* her, on top
"give me 1 minute…" in italics and the promise in Anton. Only her own pictures are used.
Texts: Claude when a key is saved, otherwise simple templates – and the result says which one it was.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .. import fsutil
from . import builders, draw, masks

TW, TH = 3840, 2160
MAX_BYTES = 2_000_000          # YouTube limit for thumbnails


def _fit(photo: Image.Image) -> Image.Image:
    """16:9 crop of her photo, as wide as possible, slightly above the middle (keeps the head)."""
    photo = ImageOps.exif_transpose(photo).convert("RGB")
    pw, ph = photo.size
    ch = int(pw * 9 / 16)
    if ch <= ph:
        y0 = int((ph - ch) * 0.2)
        crop = photo.crop((0, y0, pw, y0 + ch))
    else:
        cw = int(ph * 16 / 9)
        x0 = (pw - cw) // 2
        crop = photo.crop((x0, 0, x0 + cw, ph))
    return crop.resize((TW, TH), Image.LANCZOS)


def promise_lines(words: list[dict], hook: dict | None) -> list[str]:
    """'I'LL CHANGE HOW YOU' / 'FEEL ABOUT' from her own hook sentence."""
    if not hook:
        return []
    mid = [builders.norm_up(w["w"]) for w in words[hook["verb"]:hook["about"] + 1]]
    txt = ["I'LL"] + mid
    if len(txt) <= 3:
        return [" ".join(txt)]
    cut = max(2, len(txt) - 2)
    return [" ".join(txt[:cut]), " ".join(txt[cut:])]


def thumbnail(photo: Image.Image, topic: str, lines: list[str], mask_fn=None, face_cx: float | None = None) -> Image.Image:
    """The series thumbnail at 3840×2160 (save with `save_thumbnail`). mask_fn(rgb) → uint8 mask (tests).
    face_cx = where her face is in the picture (0…1 of the width); then the picture is pushed right so that she
    stands at about 3/4 and the text has the left side for itself (frames of the video have her in the middle)."""
    crop = _fit(photo)
    OX = 980 if face_cx is None else int(min(1900, max(700, 0.76 * TW - face_cx * TW)))
    strip = crop.crop((0, 0, int(TW * 0.12), TH)).resize((OX + 400, TH), Image.BICUBIC).filter(ImageFilter.GaussianBlur(30))
    canvas = Image.new("RGB", (TW, TH))
    canvas.paste(strip, (0, 0))
    fade = Image.new("L", crop.size, 255)
    d = ImageDraw.Draw(fade)
    for i in range(300):
        d.line((i, 0, i, TH), fill=int(255 * i / 300))
    canvas.paste(crop, (OX, 0), fade)
    base = np.array(canvas)
    small = np.asarray(canvas.resize((1920, 1080), Image.LANCZOS))
    m8 = (mask_fn or masks.person_mask)(small)
    M = masks.curve(np.asarray(Image.fromarray(m8).resize((TW, TH), Image.BILINEAR)))[..., None]
    comp = base.copy()
    X = 130
    avail = 1780 - X
    tw = [w for w in topic.upper().split() if w][:3] or ["ONE MINUTE"]
    if len(tw) == 3:
        tw = [tw[0], " ".join(tw[1:])] if len(tw[0]) >= len(tw[2]) else [" ".join(tw[:2]), tw[2]]
    longest = max(tw, key=lambda w: draw.wlen(w, "anton", 700))
    sz = int(700 * min(1.0, avail / draw.wlen(longest, "anton", 700)))
    ys = [1180, 1650] if len(tw) == 2 else [1415]
    for txt, y in zip(tw, ys):
        sp = draw.text_sprite(txt, "anton", sz, draw.COLORS["lilac"])
        draw.blend(comp, sp.a, X - 80 - sp.ox + 80, y - sp.th / 2 - sp.oy)
    out = (comp.astype(np.float32) * (1 - M) + base.astype(np.float32) * M).astype(np.uint8)
    glow = 22
    sp = draw.text_sprite("give me 1 minute…", "ital", 230, draw.COLORS["brown"], 0, glow)
    draw.blend(out, sp.a, X - sp.ox, 200 - sp.oy)
    y = 480
    for ln in lines[:2]:
        size = int(210 * min(1.0, avail / max(1.0, draw.wlen(ln, "anton", 210))))
        sp = draw.text_sprite(ln, "anton", size, draw.COLORS["brown"], 0, glow)
        draw.blend(out, sp.a, X - sp.ox, y - sp.oy)
        y += int(size * 1.0) + 20
    return Image.fromarray(out)


def save_thumbnail(img: Image.Image, path: Path) -> dict:
    """1920×1080 JPEG under 2 MB."""
    small = img.resize((1920, 1080), Image.LANCZOS)
    for q in (90, 86, 82, 76, 70):
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=q, optimize=True)
        if buf.tell() < MAX_BYTES:
            break
    part = path.with_suffix(".part.jpg")
    part.write_bytes(buf.getvalue())
    fsutil.replace(part, path)
    return {"width": 1920, "height": 1080, "bytes": buf.tell(), "quality": q}


# ---------------------------------------------------------------- texts

SCHEMA = {
    "type": "object",
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["titles", "description", "hashtags", "tags"], "additionalProperties": False,
}


def _clean(s: str, warnings: list[str]) -> str:
    """Prevention only: sentences with healing promises are taken out (and it is said)."""
    from .. import meta
    paras = []
    for para in s.split("\n"):
        keep = []
        for part in re.split(r"(?<=[.!?])[ \t]+", para):
            if any(re.search(rx, part, re.I) for rx in meta.FORBIDDEN):
                warnings.append(f"Removed a sentence that sounded like a healing promise: \"{part[:60]}\"")
            else:
                keep.append(part)
        paras.append(" ".join(keep).strip())
    return "\n".join(paras).strip()


def fallback_texts(topic: str, transcript: str) -> dict:
    t = topic.lower() or "this"
    T = t.title()
    return {
        "titles": [f"Give me 1 minute and I'll change how you feel about {t}",
                   f"{T}: what nobody tells you (1 minute)",
                   f"1 minute that changes how you see {t}",
                   f"Watch this if {t} scares you",
                   f"The truth about {t} in 60 seconds"],
        "description": (f"Give me one minute and I will change how you feel about {t}.\n\n"
                        "I'm Carina, a coach. I share what helped me and my clients – small steps, no pressure. "
                        "This video is not medical advice."),
        "hashtags": [t.replace(" ", ""), "giveme1minute", "mindset", "selfgrowth", "motivation"],
        "tags": [t, f"{t} motivation", "give me 1 minute", "1 minute motivation", "mindset", "self growth",
                 "personal development", "coaching", "carina dorca"],
    }


def texts(topic: str, transcript: str, use_llm: bool = True, ask=None) -> dict:
    """Title ideas, description, exactly 5 hashtags, YouTube tags. `source` says who wrote them."""
    from .. import meta
    warnings: list[str] = []
    data, source = None, "templates"
    if use_llm:
        try:
            if ask is None:
                from .. import claude
                if not claude.available():
                    raise RuntimeError("no key")
                ask = lambda p: claude.ask_json(p, SCHEMA, "You answer only in the requested JSON.", "low")  # noqa: E731
            data = ask(f"""Write the YouTube texts for a 1-minute motivation video by Carina Dorca (coach; series
"Give me 1 minute"). Topic: {topic}. English, first person, warm, simple words, no hype.
{meta.GUARDRAILS}
Give: 5 title ideas (under 70 characters, the first starts with "Give me 1 minute"), a description (3 short
paragraphs, ends with the note that this is not medical advice), exactly 5 hashtags, 12–15 YouTube tags.
Her spoken text:
{transcript}""")
            source = "claude"
        except Exception as exc:  # noqa: BLE001
            warnings.append("These texts come from simple templates, not from Claude"
                            + (" (no Claude key is saved)." if str(exc) == "no key" else f" ({str(exc)[:100]})."))
            data = None
    else:
        warnings.append("These texts come from simple templates, not from Claude.")
    fb = fallback_texts(topic, transcript)
    data = data if isinstance(data, dict) else fb
    titles = [_clean(str(x), warnings)[:100] for x in data.get("titles") or []]
    titles = [x for x in titles if x][:5] or fb["titles"]
    desc = _clean(str(data.get("description") or ""), warnings) or fb["description"]
    tags = [str(x).strip().lstrip("#")[:40] for x in data.get("tags") or fb["tags"] if str(x).strip()][:15]
    hashtags = meta.fix_hashtags([str(x) for x in data.get("hashtags") or fb["hashtags"]], "en", warnings)
    return {"titles": titles, "description": desc, "hashtags": hashtags, "tags": tags, "source": source,
            "warnings": warnings}
