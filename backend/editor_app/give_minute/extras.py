"""What goes with the video: thumbnail 1920×1080, title ideas, description, exactly 5 hashtags, YouTube tags.

Thumbnail = the approved layout of the series (see `thumbnail.py`, shared with the Thumbnail tab): her own photo
(or a frame of this video) on one side, the other side a soft stretched strip of the same picture, there
"give me 1 minute…" in italics, the promise in Anton and the topic huge in lilac. Only her own pictures are used.
Texts: Claude when a key is saved, otherwise simple templates – and the result says which one it was.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .. import fsutil
from . import builders, masks

TW, TH = 3840, 2160
MAX_BYTES = 2_000_000          # YouTube limit for thumbnails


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


def thumbnail(photo: Image.Image, topic: str, lines: list[str], mask_fn=None, face_cx: float | None = None,
              face_fn=None) -> Image.Image:
    """The series thumbnail at 3840×2160 (save with `save_thumbnail`) – drawn by `thumbnail.compose`, the same
    renderer the Thumbnail tab uses. mask_fn(rgb) → uint8 mask of her, face_fn(image) → face box 0…1 (tests).
    face_cx = where her face is (0…1 of the width) when no face is found in the picture."""
    from . import thumbnail as design
    photo = ImageOps.exif_transpose(photo).convert("RGB")
    small = photo.copy()
    small.thumbnail((1920, 1920))
    mask = (mask_fn or masks.person_mask)(np.asarray(small))
    if face_fn is None:
        from .. import gaze
        face_fn = gaze.photo_face
    opts = design.Options(topic=topic or "ONE MINUTE", middle=" / ".join(lines[:2]) if lines else design.MIDDLES[0])
    return design.compose(photo, opts, face=face_fn(photo), mask=mask, width=TW, face_cx=face_cx).image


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
