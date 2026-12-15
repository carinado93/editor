"""Where the mode "Give me 1 minute" gets its picture and its words from: the project.

Picture = the project's video with her cuts applied (the parts that stay, see the Cut tab), rendered once to a
cache file in original size – clean, without the project's other effects, subtitles, zoom or sound polish,
because the person masks for "giant word behind me" need the clean footage. The original is only read.
Words = the project's transcript (faster-whisper word times), without the struck words, on the time line of
the cut video.
"""
from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

from .. import cuts, cutstore, fsutil, media, projects, subtitles
from .. import render as cutrender
from ..errors import UserError

CUT_FILE = "schnitt.mp4"
MAX_SEG_WORDS = 10
CONNECT = {"and", "but", "because", "so", "or"}
# near-lossless intermediate, so that the second encoding (with the effects) does not cost visible quality
ENCODER = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "13", "-profile:v", "high"]
_I_WORDS = {"i", "i'm", "i've", "i'll", "i'd"}


def keep_times(info: dict, keep: list) -> list[tuple[float, float]]:
    """The kept ranges exactly as the cut render uses them (snapped to whole frames)."""
    fps = cutrender.frame_rate(info)
    return [(float(Fraction(a) / fps), float(Fraction(b) / fps)) for a, b in cutrender.snap(keep, fps, info["duration"])]


def clean(word: str, sentence_start: bool) -> str:
    """Transcript word → the way it is shown: no sentence punctuation, no capital only because a sentence starts."""
    w = re.sub(r"^[\"“”„(\[]+|[\"“”)\].,!?;:…]+$", "", word.strip()).replace("’", "'")
    if sentence_start and w[:1].isupper() and w.lower() not in _I_WORDS and not w.isupper():
        w = w[:1].lower() + w[1:]
    return w


def cut_words(transcript: dict, flags: list, keep_t: list[tuple[float, float]]) -> list[dict]:
    """[{w, s, e, seg, est}] for the planner: only words that stay, times in the cut video. `seg` groups the words
    into short pieces of text (one idea each): a new piece after . ! ?, at a new transcript segment, at a cut in
    the middle of the speech, and at a comma. A piece with more than 10 words is split near its middle, best at a
    comma or before "and / but / because / so" (never simply after word 10: that tore the hook sentence apart)."""
    tmap = subtitles.TimeMap(keep_t)
    out: list[dict] = []
    n_in_seg, k = 0, -1
    new_sentence = True
    prev_src_e = None
    for si, s in enumerate(transcript.get("segments", [])):
        for wi, w in enumerate(s.get("words", [])):
            k += 1
            cut = k < len(flags) and flags[k]
            raw = str(w.get("w", "")).strip()
            ends = bool(re.search(r"[.!?…][\"”)]*$", raw))
            comma = raw.endswith((",", ";", ":"))
            if cut or not raw:
                new_sentence = new_sentence or ends
                continue
            a, b = tmap.clamp(float(w["s"])), tmap.clamp(float(w["e"]))
            if tmap(float(w["s"])) is None and tmap(float(w["e"])) is None and b - a < 0.02:
                continue                                   # lies completely in a removed stretch of time
            txt = clean(raw, new_sentence)
            if not txt:
                continue
            jump = prev_src_e is not None and out and (float(w["s"]) - prev_src_e) - (a - out[-1]["e"]) > 0.25
            hard = bool(out) and (new_sentence or wi == 0 or (jump and n_in_seg >= 3))
            if hard:
                n_in_seg = 0
            a = max(a, out[-1]["s"] + 0.02) if out else a
            out.append({"w": txt, "s": round(a, 3), "e": round(max(b, a + 0.05), 3), "seg": 0, "est": False,
                        "_comma": comma, "_hard": hard})
            n_in_seg += 1
            new_sentence = ends
            prev_src_e = float(w["e"])
    seg, i = 0, 0
    while i < len(out):
        j = i + 1
        while j < len(out) and not out[j]["_hard"]:
            j += 1
        for piece in _pieces(out[i:j]):
            for w in piece:
                w["seg"] = seg
            seg += 1
        i = j
    for w in out:
        w.pop("_comma", None)
        w.pop("_hard", None)
    return out


def _pieces(ws: list[dict]) -> list[list[dict]]:
    """One sentence → short pieces of text."""
    n = len(ws)
    if n <= MAX_SEG_WORDS:
        c = [i for i in range(5, n - 2) if ws[i - 1]["_comma"]]            # a comma with enough words on both sides
        return [ws[:c[0]], *_pieces(ws[c[0]:])] if c else [ws]
    mid = n / 2
    c = [i for i in range(3, n - 2) if ws[i - 1]["_comma"] or ws[i]["w"].lower() in CONNECT]
    i = min(c, key=lambda i: abs(i - mid)) if c else round(mid)
    return [*_pieces(ws[:i]), *_pieces(ws[i:])]


def state(pid: str) -> dict:
    """What the plan depends on right now: the kept ranges and which words stay. `sig` changes with any cut."""
    p = projects.load(pid)
    info = p.get("info")
    if not info or p.get("status") != "fertig":
        raise UserError("The project is still being processed – please wait until it is done.")
    v = cutstore.view(pid)
    keep_t = keep_times(info, v["evaluation"]["keep"])
    if not keep_t:
        raise UserError("Nothing is left: all words are cut.")
    flags = [bool(f) for f in v["evaluation"]["flags"]]
    sig = hashlib.sha1(json.dumps([p["original_file"], keep_t, flags], sort_keys=True).encode()).hexdigest()[:16]
    cut_sig = hashlib.sha1(json.dumps([p["original_file"], keep_t]).encode()).hexdigest()[:16]
    return {"sig": sig, "cut_sig": cut_sig, "keep": keep_t, "flags": flags, "info": info,
            "original": projects.path(pid, p["original_file"]), "duration": round(sum(b - a for a, b in keep_t), 3),
            "cuts": len(keep_t) - 1, "name": p["name"]}


def words(pid: str, st: dict | None = None) -> list[dict]:
    st = st or state(pid)
    return cut_words(cutstore._transcript(pid), st["flags"], st["keep"])


def ensure_cut(pid: str, folder: Path, st: dict, progress=None) -> tuple[Path, dict, bool]:
    """The clean cut video in original size (cache). Rendered again only when the cut itself changed.
    Returns (file, info, was it rendered now)."""
    out = folder / CUT_FILE
    meta = folder / "schnitt.json"
    try:
        have = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = {}
    if out.exists() and have.get("cut_sig") == st["cut_sig"] and have.get("info"):
        return out, have["info"], False
    folder.mkdir(parents=True, exist_ok=True)
    meta.unlink(missing_ok=True)
    opts = {"zoom": False, "loudness": False, "denoise": False, "subtitles": "aus", "karaoke": False,
            "audio_copy": True, "reel": False, "encoder": ENCODER}
    cutrender.render(st["original"], st["info"], [list(x) for x in st["keep"]], out, folder / "work", "original",
                     (lambda f, m: progress(f)) if progress else None, opts)
    info = media.probe(out)
    fsutil.write_text(meta, json.dumps({"cut_sig": st["cut_sig"], "info": info}))
    return out, info, True
