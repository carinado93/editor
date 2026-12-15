"""SRT import (CapCut auto captions) and word times.

Word times are first estimated from the share of characters inside each SRT entry. If faster-whisper word
timestamps are available they replace the estimate (`align`): the words on screen stay the SRT words (the
captions she corrected), only the times come from the speech recognition.
"""
from __future__ import annotations

import difflib
import re

from ..errors import UserError

_TIME = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{1,3})")


def _sec(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse(text: str) -> list[dict]:
    """→ [{i, s, e, text}] sorted by time. Tolerates BOM, CRLF, missing numbers, tags, empty entries."""
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    out: list[dict] = []
    cur: dict | None = None
    for line in text.split("\n") + [""]:
        m = _TIME.search(line)
        if m:
            cur = {"s": _sec(*m.groups()[:4]), "e": _sec(*m.groups()[4:]), "lines": []}
            out.append(cur)
        elif cur is not None:
            if line.strip():
                cur["lines"].append(re.sub(r"<[^>]+>|\{\\[^}]*\}", "", line).strip())
            else:
                cur = None
    res = []
    for o in sorted(out, key=lambda o: o["s"]):
        txt = " ".join(o["lines"]).strip()
        if txt and o["e"] > o["s"]:
            res.append({"i": len(res), "s": round(o["s"], 3), "e": round(o["e"], 3), "text": txt})
    if not res:
        raise UserError("No subtitles were found in this file. Please export the SRT from CapCut again.")
    return res


def words(entries: list[dict]) -> list[dict]:
    """Word times by character share inside each entry: [{w, s, e, seg, est}]."""
    out: list[dict] = []
    for en in entries:
        ws = en["text"].split()
        total = sum(len(w) + 1 for w in ws)
        t = en["s"]
        dur = en["e"] - en["s"]
        for w in ws:
            d = dur * (len(w) + 1) / total
            out.append({"w": w, "s": round(t, 3), "e": round(t + d, 3), "seg": en["i"], "est": True})
            t += d
    return out


def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]", "", w.lower())


def align(words_srt: list[dict], heard: list[dict]) -> tuple[list[dict], float]:
    """Take the times of recognised words (heard: [{w, s, e}]) for the SRT words. Returns (words, share matched).
    Unmatched words keep their place between the matched neighbours (spread by character share)."""
    a = [norm(w["w"]) for w in words_srt]
    b = [norm(w["w"]) for w in heard]
    out = [dict(w) for w in words_srt]
    hit = [False] * len(out)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            h = heard[blk.b + k]
            if h["e"] > h["s"]:
                out[blk.a + k].update(s=round(float(h["s"]), 3), e=round(float(h["e"]), 3), est=False)
                hit[blk.a + k] = True
    i = 0
    while i < len(out):                       # runs of unmatched words between two anchors
        if hit[i]:
            i += 1
            continue
        j = i
        while j < len(out) and not hit[j]:
            j += 1
        lo = out[i - 1]["e"] if i > 0 else min(out[i]["s"], out[j]["s"] if j < len(out) else out[i]["s"])
        hi = out[j]["s"] if j < len(out) else max(out[j - 1]["e"], lo)
        if hi - lo < 0.05 * (j - i):          # no room between the anchors: keep the estimate, but in order
            hi = lo + 0.05 * (j - i)
        total = sum(len(out[k]["w"]) + 1 for k in range(i, j))
        t = lo
        for k in range(i, j):
            d = (hi - lo) * (len(out[k]["w"]) + 1) / total
            out[k].update(s=round(t, 3), e=round(t + d, 3))
            t += d
        i = j
    for k in range(1, len(out)):              # never backwards
        if out[k]["s"] < out[k - 1]["s"]:
            out[k]["s"] = out[k - 1]["s"]
        out[k]["e"] = max(out[k]["e"], out[k]["s"] + 0.02)
    return out, (sum(hit) / len(out) if out else 0.0)


def whisper_words(wav, cache_dir, language: str = "en") -> list[dict]:
    """Word timestamps from the app's own speech recognition (faster-whisper). Raises if it is not available."""
    from .. import transcribe
    res = transcribe.transcribe(wav, cache_dir, "auto", language)
    return [{"w": w["w"], "s": w["s"], "e": w["e"]} for seg in res["segments"] for w in seg.get("words", [])]
