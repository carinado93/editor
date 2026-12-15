"""Effect library for "Give me 1 minute". Every timeline entry is {type, t0, t1, params}.

All numbers are Carina's approved values, written for 3840×2160 and scaled through `Ctx`. Layers:
  cutaway  full-screen brown card (replaces the footage)
  camera   punch / blur_push / smash impact (moves the footage)
  behind   giant_behind (drawn under the person mask)
  front    everything else
  timer    always last
Layout rules built into the placement code (and tested): never over the face, never cut off at the picture edge,
clear of the timer corner, brown text not on the dark microphone.
Word spec used in several effects: {t, text, font: inter|anton|ital|serif, size, color, style: blur|drop|rise|smash, op}.
"""
from __future__ import annotations

import functools
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import draw
from .draw import SP, Ctx, blend, col, ease, font, wlen

# key: (layer, label for the plan table)
TYPES = {
    "wordpop": ("front", "Word pops around the head"),
    "giant_behind": ("behind", "Giant word behind you"),
    "smash": ("front", "Smash word"),
    "typewriter_low": ("front", "Typewriter line (low centre)"),
    "stack_tl": ("front", "Stack top left"),
    "cutaway": ("cutaway", "Brown cutaway card"),
    "blur_push": ("camera", "Blur push-in"),
    "punch": ("camera", "Punch-in"),
    "paper_notes": ("front", "Paper notes"),
    "stamp": ("front", "Stamp"),
    "loading": ("front", "Loading bar"),
    "counter": ("front", "Counter"),
    "scribble": ("front", "Scribble out"),
    "checklist": ("front", "Checklist"),
    "pin": ("front", "Location pin"),
    "timer": ("timer", "Timer pill"),
}
CUTAWAY_VARIANTS = ("flip", "stairs", "J", "letters", "split", "book")

DESCRIBE = {
    "wordpop": "words appear one by one at the spoken time next to the head (variant left_right, left, right or low = centred over the chest) – calm explaining sentences, default",
    "giant_behind": "ONE to three words huge in Anton BEHIND her (text = the words, upper case; variant full, bottom or number) – topic word, the strongest word of a sentence, the closing line",
    "smash": "one word flies in big in lilac Anton in front of her, with a short impact zoom – loud, emotional moment, exclamation",
    "typewriter_low": "the whole line types itself low in the centre with a lilac cursor – long calm sentence (at most 3–4 per video)",
    "stack_tl": "2–4 short lines appear one under the other top left (like 'You get rejected / You readjust / You rise') – lists, short chains",
    "cutaway": "full-screen brown card with topo lines. variant flip = 'X isn't Y' tips over, the reframe drops in (contrast / reframe); stairs = steps rising to a big last word (repetition with the same start, escalation); J = sans + huge italic word + Anton word (one punchy claim); letters = letters appear spaced out and close up to one word; split = two sides (small left, big right: comparison); book = book page that turns (book / chapter / page metaphor)",
    "blur_push": "slow zoom while the picture blurs, big half-transparent words, key word huge in italic lilac – a sentence to feel, metaphors like 'window' (1–2 per video)",
    "punch": "hard zoom on her face (no text) – sentence starts with weight, every 6–10 s",
    "paper_notes": "cream paper notes with lilac washi tape fly in from the right, one per item, and fall off at the end – list of 3 things",
    "stamp": "rubber stamp in a frame, e.g. LYING, FAIL, WRONG – a false belief / the inner voice",
    "loading": "italic word + loading bar that fills to 100 % – process, development ('evolving', 'growing', 'takes time')",
    "counter": "a number counts up fast ('10 YEARS'); optional: old word is struck through and replaced – numbers, periods of time",
    "scribble": "a word appears big and is scribbled out by hand – something is discarded ('from scratch')",
    "checklist": "boxes with ticks drawing themselves, one line per point, italic closing line – skills, proof ('I knew how to …')",
    "pin": "a lilac location pin drops onto a word ('HERE.') – place, 'here'",
    "timer": "cream pill bottom right counting down to 0 at the end of the video – always, starts after the hook",
}


# ---------------------------------------------------------------- helpers

def _w(w: dict, **defaults) -> dict:
    d = {"font": "inter", "size": 135, "color": "brown", "style": None, "op": 1.0, "t": 0.0}
    d.update(defaults)
    d.update({k: v for k, v in w.items() if v is not None})
    return d


def _hit(a, b) -> bool:
    return bool(a and b and a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])


def face_core(ctx: Ctx, t: float) -> tuple[float, float, float, float]:
    """The part of the (Haar-like) face box that text must never touch: forehead to chin, cheek to cheek."""
    x, y, w, h = ctx.face(t)
    return x + 0.18 * w, y + 0.10 * h, x + 0.82 * w, y + 0.86 * h


def _timer(ctx: Ctx, it: dict):
    if ctx.timer_start is None or it["t1"] <= ctx.timer_start:
        return None
    return ctx.timer_box()


def _layout(ctx: Ctx, words: list[dict], maxw: float, align: str, fit: float = 1.0):
    """Words flow into lines inside maxw ('\\n' forces a break). → ([(word, size, x, y)], width, height)."""
    lines: list[list] = [[]]
    cur = 0.0
    for wd in words:
        if wd["text"] == "\n":
            lines.append([])
            cur = 0.0
            continue
        sz = max(6, ctx.s(wd["size"] * fit))
        w = wlen(wd["text"], wd["font"], sz)
        sp = sz * SP
        if lines[-1] and cur + sp + w > maxw:
            lines.append([])
            cur = 0.0
        if lines[-1]:
            cur += sp
        lines[-1].append((wd, sz, cur, w))
        cur += w
    out = []
    y = 0.0
    bw = 0.0
    for ln in lines:
        if not ln:
            continue
        lw = ln[-1][2] + ln[-1][3]
        asc = max(e[1] for e in ln)
        bw = max(bw, lw)
        for wd, sz, x, _ in ln:
            xo = x if align == "left" else (x + (maxw - lw) if align == "right" else x + (maxw - lw) / 2)
            out.append((wd, sz, xo, y + (asc - sz) * 0.85))
        y += asc * 1.12
    return out, bw, y


def _rows(ctx: Ctx, rows: list[list[dict]], maxw: float, gap: float = 1.3, **defaults):
    """Rows of words on common baselines, shrunk together until every row fits maxw.
    → ([(word, size, x, y)], width, height)"""
    rows = [[_w(w, **defaults) for w in r] for r in rows if r]
    fit = 1.0
    out: list = []
    bw = y = 0.0
    for _ in range(60):
        out = []
        y = 0.0
        bw = 0.0
        top = 0.0
        for r in rows:
            x = 0.0
            base = max(6, ctx.s(r[0]["size"] * fit))
            asc = max(ctx.s(w["size"] * fit) for w in r)
            for i, w in enumerate(r):
                sz = max(6, ctx.s(w["size"] * fit))
                if i:
                    x += max(sz, ctx.s(r[i - 1]["size"] * fit)) * SP * 0.8
                yy = y - (sz - base) * 0.5          # a bigger word in the row rises above it and hangs below
                top = min(top, yy)
                out.append((w, sz, x, yy))
                x += wlen(w["text"], w["font"], sz)
            bw = max(bw, x)
            y += base * gap + (asc - base) * 0.3
        if top < 0:
            out = [(w, sz, x, yy - top) for w, sz, x, yy in out]
            y -= top
        if bw <= maxw:
            break
        if fit * 0.93 < MIN_FIT:                 # never tiny: break the longest row in two instead
            i = max(range(len(rows)), key=lambda j: sum(len(w["text"]) for w in rows[j]))
            r = rows[i]
            if len(r) > 1:
                rows[i:i + 1] = [r[:(len(r) + 1) // 2], r[(len(r) + 1) // 2:]]
            else:
                parts = str(r[0]["text"]).split()
                if len(parts) < 2:
                    break
                h = (len(parts) + 1) // 2
                rows[i:i + 1] = [[{**r[0], "text": " ".join(parts[:h])}], [{**r[0], "text": " ".join(parts[h:])}]]
            fit = 1.0
            continue
        fit *= 0.93
    return out, bw, y


def strike(fr, t, ta, x0, y0, x1, y1, color, width, dur=0.2):
    import cv2
    if t < ta:
        return
    u = ease((t - ta) / dur)
    cv2.line(fr, (int(x0), int(y0)), (int(x0 + (x1 - x0) * u), int(y0 + (y1 - y0) * u)), col(color), max(2, int(width)),
             cv2.LINE_AA)


# ---------------------------------------------------------------- 1 word pops

MIN_FIT = 0.62       # text is never shrunk below this share of its designed size


def _wordpop_place(ctx: Ctx, it: dict):
    key = ("wp", id(it))
    if key in ctx.cache:
        return ctx.cache[key]
    p = it["params"]
    k, W, H = ctx.k, ctx.W, ctx.H
    words = [_w(w) for w in p.get("words", [])]
    fx, fy, fw, fh = ctx.face(it["t0"] + 0.3)
    core = face_core(ctx, it["t0"] + 0.3)
    tb = _timer(ctx, it)
    anc = p.get("anchor", "right")
    gap = p.get("gap", 170) * k
    cxs = [p.get("cx", 2330)] + ([] if "cx" in p else [1920, 2650, 1500])
    fit = 1.0
    res = None
    tight = False            # True: the side next to her is narrow (close-up) → use the room up to her cheek
    for step in range(40):
        cx = ctx.x(cxs[min(step, len(cxs) - 1)] if anc == "low" else 0)
        if anc == "left":
            x0 = 60 * k
            maxw = (core[0] - 50 * k if tight else fx - gap) - x0
            al = "right"
        elif anc == "right":
            x0 = core[2] + 50 * k if tight else fx + fw + gap
            maxw = W - 130 * k - x0
            al = "left"
        elif anc == "low":
            maxw = min(ctx.x(p.get("maxw", 2600)), ctx.x(2900), 2 * (cx - 60 * k), 2 * (W - 60 * k - cx))
            x0 = cx - maxw / 2
            al = "center"
        else:
            x0 = ctx.x(p.get("x", 230))
            maxw = min(ctx.x(p.get("maxw", 1500)), W - 60 * k - x0)
            al = p.get("align", "left")
        maxw = max(maxw, 40 * k)
        lay, bw, bh = _layout(ctx, words, maxw, al, fit)
        if "y" in p:
            y0 = ctx.y(p["y"])
        elif anc == "low":
            y0 = fy + fh * 0.90
        elif anc == "xy":
            y0 = ctx.y(150)
        else:
            y0 = fy + fh * 0.42 - bh / 2
        bx0 = x0 if al == "left" else (x0 + maxw - bw if al == "right" else x0 + (maxw - bw) / 2)
        if anc == "low" and y0 + bh > H - 60 * k:
            y0 = H - 60 * k - bh
        y0 = max(y0, 30 * k)
        def rects(yy):
            return [(x0 + x, yy + y + sz * 0.14, x0 + x + wlen(wd["text"], wd["font"], sz), yy + y + sz * 1.05)
                    for wd, sz, x, y in lay]
        rs = rects(y0)
        if anc == "low" and tb and any(_hit(r, tb) for r in rs):       # lift the block above the timer corner
            y0 -= max(r[3] for r in rs if _hit(r, tb)) - tb[1] + 10 * k
            y0 = max(y0, 30 * k)
            rs = rects(y0)
        box = (bx0, y0 + (lay[0][1] * 0.12 if lay else 0), bx0 + bw, y0 + bh)
        res = (x0, y0, lay, box)
        bad = bw > maxw + 1 or box[3] > H - 30 * k or box[0] < 20 * k or box[2] > W - 20 * k \
            or any(_hit(r, core) or _hit(r, tb) for r in rs)
        dark = False
        if not bad and anc == "low" and ctx.dark is not None and step < len(cxs) - 1 \
                and any(col(w["color"]) == draw.COLORS["brown"] for w in words):
            dark = ctx.dark.fraction(*box, W, H) > 0.30
        if not bad and not dark:
            break
        if anc == "low" and step < len(cxs) - 1:
            continue          # first try the other centres, then shrink
        if anc != "xy" and fit * 0.92 < MIN_FIT:   # never tiny (her report 15 Dec): rather closer to her, then as it is
            if anc in ("left", "right") and not tight:
                tight, fit = True, 1.0
                continue
            if anc in ("left", "right"):         # no room beside her at all: under her face, in the middle
                anc, fit = "low", 1.0
                cxs = [fx / ctx.W * 3840 + fw / ctx.W * 1920]
                continue
            break
        fit *= 0.92
    ctx.cache[key] = res
    return res


def wordpop(fr, t, it, ctx: Ctx, glow: bool = True):
    p = it["params"]
    x0, y0, lay, _ = _wordpop_place(ctx, it)
    fade = 1.0
    if p.get("fade_out") and t > it["t1"] - p["fade_out"]:
        fade = max(0.0, (it["t1"] - t) / p["fade_out"])
    for wd, sz, x, y in lay:
        ctx.pop(fr, t, wd["t"], wd["text"], wd["font"], sz, wd["color"], x0 + x, y0 + y,
                wd["style"] or p.get("style", "blur"), fade * wd["op"], glow, tag=it["type"])
    if p.get("strike_t") is not None:           # the whole block is struck through ("lose years")
        b = _wordpop_place(ctx, it)[3]
        k = ctx.k
        strike(fr, t, p["strike_t"], b[0] - 20 * k, b[1] + (b[3] - b[1]) * 0.60, b[2] + 20 * k,
               b[1] + (b[3] - b[1]) * 0.48, p.get("strike_color", "brown"), 24 * k)


# ---------------------------------------------------------------- 2 giant word behind her

def _giant_layout(ctx: Ctx, full: str, size: float):
    maxw = ctx.W - ctx.s(260)
    sz = ctx.s(size)
    w = wlen(full, "anton", sz)
    if w > maxw:
        sz = int(sz * maxw / w)
    tot = wlen(full, "anton", sz)
    sp = wlen(" ", "anton", sz)
    x = (ctx.W - tot) / 2
    out = []
    for wd in full.split(" "):
        out.append((wd, x))
        x += wlen(wd, "anton", sz) + sp
    return sz, out, tot


def giant_behind(comp, t, it, ctx: Ctx):
    """Draws onto the 'behind' layer; the renderer puts the person back on top with the mask."""
    p = it["params"]
    full = str(p.get("text", "")).strip()
    if not full:
        return
    sz, lay, tot = _giant_layout(ctx, full, p.get("size", 950))
    times = list(p.get("times") or [it["t0"]])
    times += [times[-1]] * (len(lay) - len(times))
    sc = 1.0 + float(p.get("grow", 0.0)) * max(0.0, t - it["t0"])
    sc = min(sc, (ctx.W - ctx.s(120)) / max(1.0, tot))            # growing never pushes it out of the picture
    half = tot * sc / 2
    dx = ctx.x(p.get("dx", 0))
    dx = max(ctx.s(60) + half - ctx.W / 2, min(ctx.W / 2 - half - ctx.s(60), dx)) if half < ctx.W / 2 - ctx.s(60) else 0
    for (wd, x), ta in zip(lay, times):
        if t < ta:
            continue
        u = 1.0 if ta <= 0 else ease((t - ta) / 0.14)
        s2 = sc * (1.10 - 0.10 * u)
        sp = draw.text_sprite(wd, "anton", sz, col(p.get("color", "lilac")))
        a = draw.scaled(sp.a, s2)
        if p.get("mode") == "bottom":
            cy = ctx.H + ctx.s(30) - sz * 0.62 * s2
        else:
            cy = ctx.y(p.get("cy", 760))
        cxw = x + wlen(wd, "anton", sz) / 2
        cxw = ctx.W / 2 + (cxw - ctx.W / 2) * sc + dx
        blend(comp, a, cxw - a.shape[1] / 2, cy - a.shape[0] / 2, u)
        if u >= 1:
            ww = wlen(wd, "anton", sz) * s2
            ctx.note("giant_behind", cxw - ww / 2, cy - sz * s2 * 0.42, cxw + ww / 2, cy + sz * s2 * 0.42)


def giant_front(fr, t, it, ctx: Ctx):
    """The small italic line above, top left (like Dan's 'AND I'LL') – in front, so it is never masked."""
    sm = it["params"].get("small")
    if not sm:
        return
    sm = sm if isinstance(sm, dict) else {"text": sm}
    sub = {"type": "wordpop", "t0": it["t0"], "t1": it["t1"],
           "params": {"anchor": "xy", "x": 230, "y": 150, "maxw": 2400,
                      "words": [{"t": sm.get("t", it["t0"]), "text": sm["text"], "font": "ital", "size": 230}]}}
    key = ("gsm", id(it))
    sub = ctx.cache.setdefault(key, sub)
    wordpop(fr, t, sub, ctx)


# ---------------------------------------------------------------- 3 smash

def _as_wordpop(it: dict, ctx: Ctx, words: list[dict], **params) -> dict:
    key = ("sub", id(it), params.get("_k", ""))
    if key not in ctx.cache:
        pp = {k: v for k, v in it["params"].items() if k in ("anchor", "x", "y", "cx", "maxw", "gap", "align")}
        pp.update({k: v for k, v in params.items() if k != "_k" and k not in pp})
        pp["words"] = words
        ctx.cache[key] = {"type": it["type"], "t0": it["t0"], "t1": it["t1"], "params": pp}
    return ctx.cache[key]


def smash(fr, t, it, ctx: Ctx):
    p = it["params"]
    wd = {"t": p.get("t", it["t0"]), "text": p.get("text", ""), "font": p.get("font", "anton"),
          "size": p.get("size", 460), "color": p.get("color", "lilac"), "style": "smash"}
    wordpop(fr, t, _as_wordpop(it, ctx, [wd], anchor="low", y=1290, maxw=3000), ctx)


def smash_zoom(it: dict, t: float) -> float:
    if not it["params"].get("impact", True):
        return 1.0
    ta = it["params"].get("t", it["t0"])
    return 1.0 + 0.04 * (1 - math.exp(-max(0.0, t - ta) * 10)) if t >= ta else 1.0


# ---------------------------------------------------------------- 4 typewriter

def _tw_place(ctx: Ctx, it: dict):
    key = ("tw", id(it))
    if key in ctx.cache:
        return ctx.cache[key]
    p = it["params"]
    k, W, H = ctx.k, ctx.W, ctx.H
    lines = p.get("lines", [])
    fx, fy, fw, fh = ctx.face(it["t0"] + 0.3)
    core = face_core(ctx, it["t0"] + 0.3)
    tb = _timer(ctx, it)
    fit = 1.0
    res = None
    cands = [p.get("cx", 2330)] + ([] if "cx" in p else [1920, 2650, 1500])
    for step in range(20):
        size = max(8, ctx.s(p.get("size", 112) * fit))
        cx = ctx.x(cands[min(step, len(cands) - 1)])
        wmax = max(wlen(ln["text"], "inter", size) for ln in lines) if lines else 0
        cx = min(max(cx, 80 * k + wmax / 2), W - 80 * k - wmax / 2)
        bh = size * 1.2 * len(lines)
        y0 = max(ctx.y(p.get("y", 1500)), core[3] + 20 * k)
        x0, x1 = cx - wmax / 2, cx + wmax / 2 + size * 0.2
        limit = (tb[1] - 20 * k) if (tb and x1 > tb[0]) else H - 60 * k
        if y0 + bh > limit:
            y0 = limit - bh
        box = (x0, y0, x1, y0 + bh)
        res = (cx, y0, size, box)
        bad = wmax > W - 160 * k or _hit(box, core) or _hit(box, tb)
        dark = (not bad and ctx.dark is not None and step < len(cands) - 1
                and ctx.dark.fraction(*box, W, H) > 0.30)
        if not bad and not dark:
            break
        if step < len(cands) - 1:
            continue
        fit *= 0.93
    ctx.cache[key] = res
    return res


def typewriter_low(fr, t, it, ctx: Ctx):
    import cv2
    lines = it["params"].get("lines", [])
    if not lines:
        return
    cx, y, size, _ = _tw_place(ctx, it)
    started = [ln["t"] for ln in lines if t >= ln["t"]]
    for ln in lines:
        ta = ln["t"]
        if t < ta:
            y += size * 1.2
            continue
        text = ln["text"]
        n = len(text)
        tdur = max(0.05, ln.get("dur", 1.0))
        kk = n if ta <= 0 else max(1, int(n * min(1.0, (t - ta) / tdur) + 0.999))
        sub = text[:kk]
        x = cx - wlen(text, "inter", size) / 2
        sp = ctx.word(sub, "inter", size, "brown")
        ctx.put(fr, sp, x, y, tag="typewriter_low")
        if ta == max(started) and (kk < n or int((t - ta) * 2.4) % 2 == 0):
            cxp = x + wlen(sub, "inter", size) + 14 * ctx.k
            cv2.rectangle(fr, (int(cxp), int(y + size * 0.1)), (int(cxp + max(3, 10 * ctx.k)), int(y + size * 1.05)),
                          col("lilac"), -1)
        y += size * 1.2


# ---------------------------------------------------------------- 5 stack top left

def stack_tl(fr, t, it, ctx: Ctx):
    p = it["params"]
    k = ctx.k
    key = ("stk", id(it))
    if key not in ctx.cache:
        fx, fy, fw, fh = ctx.face(it["t0"] + 0.3)
        zmax = max([c["params"].get("zoom", 1.1) for c in ctx.timeline
                    if c["type"] == "punch" and c["t0"] < it["t1"] and c["t1"] > it["t0"]] + [1.0])
        # right edge keeps clear of the face even while a punch-in is running
        ctx.cache[key] = (fx + fw / 2) - (fw / 2 + 60 * k) * zmax - 200 * k
    x1 = max(ctx.cache[key], 500 * k)
    left = 130 * k
    y = ctx.y(p.get("y", 380))
    core = face_core(ctx, it["t0"] + 0.3)
    right_side = (ctx.W - 130 * k) - (core[2] + 60 * k) > (x1 - left) * 1.3      # close-up on the left: use her other side
    if right_side:
        left, x1 = core[2] + 60 * k, ctx.W - 130 * k
    room = x1 - left
    lines = []
    for ln in p.get("lines", []):                # a line that is too long is wrapped, never shrunk to tiny
        parts = [_w(q, size=120) for q in ln.get("parts", [])]
        if not parts:
            continue
        cur, cw = [], 0.0
        for q in parts:
            s = ctx.s(q["size"])
            w = wlen(q["text"], q["font"], s) + (s * SP if cur else 0)
            if cur and cw + w > room:
                lines.append({"t": ln.get("t", it["t0"]), "parts": cur})
                cur, cw = [], 0.0
                w = wlen(q["text"], q["font"], s)
            cur.append(q)
            cw += w
        lines.append({"t": ln.get("t", it["t0"]), "parts": cur})
    for ln in lines:
        parts = ln["parts"]
        szs = [ctx.s(q["size"]) for q in parts]
        lw = sum(wlen(q["text"], q["font"], s) for q, s in zip(parts, szs)) + sum(s * SP for s in szs[1:])
        if lw > room:                            # one very long word: shrink this line, but not below the floor
            f = max(MIN_FIT, room / lw)
            szs = [max(6, int(s * f)) for s in szs]
            lw = sum(wlen(q["text"], q["font"], s) for q, s in zip(parts, szs)) + sum(s * SP for s in szs[1:])
        ta = ln.get("t", it["t0"])
        if t >= ta:
            u = 1.0 if ta <= 0 else ease((t - ta) / 0.22)
            cx = (left if right_side else max(left, x1 - lw)) - (1 - u) * 80 * k
            asc = max(szs)
            for q, s in zip(parts, szs):
                b = int(round((1 - u) * 12 * k / 2)) * 2
                sp = ctx.word(q["text"], q["font"], s, q["color"], b)
                yy = y + (asc - s) * 0.85
                blend(fr, sp.a, cx - sp.ox, yy - sp.oy, u)
                if u >= 1:
                    ctx.note("stack_tl", cx, yy + s * 0.12, cx + sp.tw, yy + s * 1.05)
                cx += wlen(q["text"], q["font"], s) + s * SP
        y += szs[0] * 1.18


# ---------------------------------------------------------------- 6 cutaways

@functools.lru_cache(maxsize=2)
def topo(W: int, H: int) -> np.ndarray:
    """Brown background with fine cream contour lines (16 %) and a vignette. Computed once per size."""
    import cv2
    rng = np.random.default_rng(7)
    w, h = 960, 540
    f = cv2.GaussianBlur(rng.normal(size=(h, w)).astype(np.float32), (0, 0), 70)
    f += 0.5 * cv2.GaussianBlur(rng.normal(size=(h, w)).astype(np.float32), (0, 0), 30)
    f = (f - f.min()) / (f.max() - f.min())
    big = cv2.resize(f, (W, H), interpolation=cv2.INTER_CUBIC)
    g = (big * 16) % 1.0
    dist = np.minimum(g, 1 - g)
    gy, gx = np.gradient(big * 16)
    gm = np.sqrt(gx ** 2 + gy ** 2) + 1e-6
    line = np.clip(1 - (dist / gm) / (1.6 * max(0.5, W / 3840)), 0, 1)[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    vig = np.clip(1 - 0.35 * r ** 2, 0.55, 1)[..., None]
    bg = np.array(draw.COLORS["brown"], np.float32) * vig
    bg = bg * (1 - 0.16 * line) + np.array(draw.COLORS["cream"], np.float32) * 0.16 * line
    return bg.astype(np.uint8)


def _draw_pin(fr, ctx: Ctx, cxp: float, tip_y: float, v: float):
    import cv2
    k = ctx.k
    cyp = tip_y - 90 * k - (1 - v) * 200 * k
    cv2.circle(fr, (int(cxp), int(cyp - 60 * k)), int(70 * k), col("lilac"), -1, cv2.LINE_AA)
    pts = np.array([[cxp - 60 * k, cyp - 25 * k], [cxp + 60 * k, cyp - 25 * k], [cxp, cyp + 90 * k]], np.int32)
    cv2.fillPoly(fr, [pts], col("lilac"), cv2.LINE_AA)
    cv2.circle(fr, (int(cxp), int(cyp - 60 * k)), int(28 * k), col("cream"), -1, cv2.LINE_AA)


def _stairs(fr, t, st: dict, ctx: Ctx, x0: float, y0: float, x1: float, ytop: float, header_xy):
    import cv2
    k = ctx.k
    steps = [dict(s, font="inter", size=120, color="cream") for s in st.get("steps", [])]
    if st.get("final"):
        steps.append(dict(st["final"], font="anton", size=300, color="lilac_light", final=True))
    if not steps:
        return
    fit = 1.0
    for _ in range(20):
        szs = [max(6, ctx.s(s["size"] * fit)) for s in steps]
        xs = [x0]
        for s, sz in zip(steps, szs):
            xs.append(xs[-1] + wlen(s["text"], s["font"], sz) + 70 * k * fit)
        if xs[-1] - 70 * k * fit <= x1:
            break
        fit *= 0.94
    n = len(steps)
    dy = min(165 * k, (y0 - ytop - szs[-1] * 1.15) / max(1, n - 1))
    hd = st.get("header")
    if hd and t >= hd.get("t", 0):
        hx, hy = header_xy
        hs = ctx.s(230)
        room = max(200 * k, xs[-2] - hx - 40 * k) if n > 1 else x1 - hx
        tw = wlen(hd["text"], "ital", hs)
        if tw > room:
            hs = int(hs * room / tw)
        ctx.pop(fr, t, hd["t"], hd["text"], "ital", hs, "lilac_light", hx, hy, "blur", glow=False, tag="cutaway")
    shown = [i for i, s in enumerate(steps) if t >= s.get("t", 0)]
    lw = max(2, int(10 * k))
    for i in shown:
        s, sz = steps[i], szs[i]
        uu = ease((t - s["t"]) / 0.2)
        x, yy = xs[i], y0 - i * dy
        c = col("lilac_light")
        if i > 0:
            yp = y0 - (i - 1) * dy
            cv2.line(fr, (int(x), int(yp)), (int(x), int(yp - (yp - yy) * uu)), c, lw)
        cv2.line(fr, (int(x), int(yy)), (int(x + (xs[i + 1] - x) * uu), int(yy)), c, lw)
        colr = s["color"] if s.get("final") else ("lilac_light" if i == shown[-1] else "cream")
        ctx.pop(fr, t, s["t"], s["text"], s["font"], sz, colr, x + 22 * k, yy - sz * 1.1,
                "smash" if s.get("final") else "rise", glow=False, tag="cutaway")


def _cut_flip(fr, t, it, ctx: Ctx):
    import cv2
    p = it["params"]
    k, W, H = ctx.k, ctx.W, ctx.H
    lead = [_w(w, font="ital", size=330, color="cream") for w in p.get("lead", [])]
    stairs = p.get("stairs")
    flip_t = p.get("flip_t")
    if not lead:
        return
    fit = 1.0
    for _ in range(20):
        szs = [max(6, ctx.s(w["size"] * fit)) for w in lead]
        ws = [wlen(w["text"], w["font"], s) for w, s in zip(lead, szs)]
        gaps = [max(szs[i], szs[i + 1]) * SP * 0.8 for i in range(len(lead) - 1)]
        total = sum(ws) + sum(gaps)
        if total <= W - 500 * k:
            break
        fit *= 0.94
    big = max(szs)
    x = W / 2 - total / 2
    y = H / 2 - big * 0.62 - 60 * k
    ul = p.get("underline")
    xs = [x]
    for i in range(len(lead) - 1):
        xs.append(xs[-1] + ws[i] + gaps[i])
    uy = y + big * 1.23
    if flip_t is None or t < flip_t:
        for w, s, xx in zip(lead, szs, xs):
            ctx.pop(fr, t, w["t"], w["text"], w["font"], s, w["color"], xx, y + (big - s) * 0.85, w["style"] or "blur",
                    glow=False, tag="cutaway")
        if ul is not None and 0 <= ul < len(lead) and t >= lead[ul]["t"] + 0.04:
            pr = ease((t - lead[ul]["t"] - 0.04) / 0.2)
            cv2.rectangle(fr, (int(xs[ul]), int(uy)), (int(xs[ul] + ws[ul] * pr), int(uy + big * 0.085)),
                          col("lilac_light"), -1)
        sub = p.get("sub")
        if sub and t >= sub.get("t", 0):
            ss = ctx.s(150 * fit)
            ctx.pop(fr, t, sub["t"], sub["text"], "inter", ss, "cream", W / 2 - wlen(sub["text"], "inter", ss) / 2,
                    y + big * 1.55, "blur", glow=False, tag="cutaway")
        return
    # ---- the whole line tips over to the left edge (0.22 s, motion blur), a vertical bar next to it
    u = ease((t - flip_t) / 0.22)
    key = ("flipgrp", id(it))
    if key not in ctx.cache:
        img, pad, tw, th = draw.row_image(ctx, [(w["text"], w["font"], s, w["color"]) for w, s in zip(lead, szs)],
                                          gap=None)
        grp = Image.fromarray(img)
        if ul is not None and 0 <= ul < len(lead):
            ImageDraw.Draw(grp).rectangle((pad + xs[ul] - x, pad + big * 1.23, pad + xs[ul] - x + ws[ul],
                                           pad + big * 1.315), fill=col("lilac_light") + (255,))
        ctx.cache[key] = grp
    grp = ctx.cache[key]
    sc = 1 - 0.55 * u
    gg = grp.resize((max(1, int(grp.size[0] * sc)), max(1, int(grp.size[1] * sc))), Image.BILINEAR)
    if u < 1:
        gg = gg.filter(ImageFilter.GaussianBlur(int(10 * k * math.sin(u * math.pi))))
    gg = gg.rotate(90 * u, expand=True, resample=Image.BILINEAR)
    tcx = ctx.x(330 if stairs else 360)
    tcy = ctx.y(560) if stairs else H / 2
    span = total * 0.45 + 170 * k                      # length of the tipped line (bar 920 px in the approved video)
    if stairs and span > ctx.y(760):
        tcy = max(tcy, span / 2 + 40 * k)
    cx = W / 2 + (tcx - W / 2) * u
    cy = H / 2 + (tcy - H / 2) * u
    blend(fr, np.asarray(gg), cx - gg.size[0] / 2, cy - gg.size[1] / 2)
    bar_x = tcx + big * 0.45 * 0.75 + 30 * k
    if u >= 1:
        cv2.rectangle(fr, (int(bar_x), int(tcy - span / 2)), (int(bar_x + max(3, 18 * k)), int(tcy + span / 2)),
                      col("lilac_light"), -1)
        ctx.note("cutaway", tcx - big * 0.3, tcy - span / 2, bar_x, tcy + span / 2)
    x0 = bar_x + 70 * k if stairs else max(bar_x + 70 * k, ctx.x(700))
    rows = p.get("then", [])
    if rows:
        lay, bw, bh = _rows(ctx, rows, W - x0 - 130 * k, font="inter", size=230, color="cream", style="drop")
        ry = ctx.y(300) if stairs else max(60 * k, H / 2 - bh / 2 - 75 * k)
        last = None
        for wd, sz, xx, yy in lay:
            ctx.pop(fr, t, wd["t"], wd["text"], wd["font"], sz, wd["color"], x0 + xx, ry + yy, wd["style"], glow=False,
                    tag="cutaway")
            last = (wd, sz, x0 + xx, ry + yy)
        pin_t = p.get("pin_t")
        if pin_t is not None and last and t >= pin_t:
            wd, sz, lx, ly = last
            _draw_pin(fr, ctx, lx + wlen(wd["text"].rstrip(".!?"), wd["font"], sz) / 2, ly + sz * 0.12 - 105 * k,
                      ease((t - pin_t) / 0.25))
    if stairs:
        _stairs(fr, t, stairs, ctx, ctx.x(600), ctx.y(1960), W - 140 * k, ctx.y(720), (ctx.x(1750), ctx.y(760)))


def _cut_stairs(fr, t, it, ctx: Ctx):
    _stairs(fr, t, it["params"], ctx, ctx.x(420), ctx.y(1880), ctx.W - 140 * ctx.k, ctx.y(560),
            (ctx.x(420), ctx.y(240)))


def _cut_J(fr, t, it, ctx: Ctx):
    """Sans + huge italic word + Anton word next to each other, centred; the line re-centres as words arrive."""
    parts = [_w(w, font="inter", size=170, color="cream") for w in it["params"].get("parts", [])]
    shown = [w for w in parts if t >= w["t"]]
    if not shown:
        return
    fit = 1.0
    for _ in range(20):
        szs = [max(6, ctx.s(w["size"] * fit)) for w in parts]
        ws = [wlen(w["text"], w["font"], s) for w, s in zip(parts, szs)]
        gaps = [max(szs[i], szs[i + 1]) * SP * 0.6 for i in range(len(parts) - 1)]
        if sum(ws) + sum(gaps) <= ctx.W - 400 * ctx.k:
            break
        fit *= 0.94
    n = len(shown)
    total = sum(ws[:n]) + sum(gaps[:n - 1])
    big = max(szs[:n])
    x = ctx.W / 2 - total / 2
    y = ctx.H / 2 - big * 0.6
    for i in range(n):
        w, s = parts[i], szs[i]
        last = i == n - 1
        ctx.pop(fr, t, w["t"] if last else -1, w["text"], w["font"], s, w["color"], x, y + (big - s) * 0.85,
                (w["style"] or "blur") if last else "none", glow=False, tag="cutaway")
        x += ws[i] + (gaps[i] if i < len(gaps) else 0)


def _cut_letters(fr, t, it, ctx: Ctx):
    """Letters appear one by one, widely spaced, then close up to one word; italic line above."""
    p = it["params"]
    k, W, H = ctx.k, ctx.W, ctx.H
    word = str(p.get("word", "")).upper()
    if not word:
        return
    n = len(word)
    top = p.get("top")
    tl = p.get("t_letters", it["t0"] + 0.3)
    tj = p.get("t_join", tl + 0.075 * n + 0.1)
    sp_px = min(560 * k, (W - 500 * k) / max(1, n - 1))
    small, bigs = ctx.s(520), ctx.s(620)
    wt = wlen(word, "anton", bigs)
    if wt > W - 400 * k:
        bigs = int(bigs * (W - 400 * k) / wt)
        small = int(bigs * 0.84)
        wt = wlen(word, "anton", bigs)
    cyl = H / 2 + 60 * k
    if top and t >= top.get("t", 0) and t < tl:
        ts = ctx.s(150)
        ctx.pop(fr, t, top["t"], top["text"], "inter", ts, "cream", W / 2 - wlen(top["text"], "inter", ts) / 2,
                H / 2 - ts * 0.6, "blur", glow=False, tag="cutaway")
        return
    if t < tl:
        return
    x0 = W / 2 - sp_px * (n - 1) / 2
    if t < tj:
        if top:
            ts = ctx.s(150)
            sp = ctx.word(top["text"], "inter", ts, "cream", 0, False)
            blend(fr, sp.a, W / 2 - sp.tw / 2 - sp.ox, ctx.y(520) - sp.oy, 0.55)
        shown = min(n, 1 + int((t - tl) / 0.075))
        for i in range(shown):
            sp = ctx.word(word[i], "anton", small, "cream", 0, False)
            blend(fr, sp.a, x0 + i * sp_px - sp.tw / 2 - sp.ox, cyl - sp.th / 2 - sp.oy)
        return
    u = ease((t - tj) / 0.22)
    if u < 1:
        for i in range(n):
            s = int(small + (bigs - small) * u)
            sp = ctx.word(word[i], "anton", s, "cream" if u < 0.6 else "lilac_light", 0, False)
            tx = W / 2 - wt / 2 + wlen(word[:i], "anton", bigs) + wlen(word[i], "anton", bigs) / 2
            px = (x0 + i * sp_px) * (1 - u) + tx * u
            blend(fr, sp.a, px - sp.tw / 2 - sp.ox, cyl - sp.th / 2 - sp.oy)
    else:
        sp = ctx.word(word, "anton", bigs, "lilac_light", 0, False)
        ctx.put(fr, sp, W / 2 - sp.tw / 2, cyl - sp.th / 2, tag="cutaway")
    ital = p.get("ital")
    if ital:
        s = ctx.s(300)
        sp = ctx.word(ital, "ital", s, "cream", 0, False)
        blend(fr, sp.a, W / 2 - sp.tw / 2 - sp.ox, ctx.y(330) - sp.oy, u)
        if u >= 1:
            ctx.note("cutaway", W / 2 - sp.tw / 2, ctx.y(330), W / 2 + sp.tw / 2, ctx.y(330) + s)


def _cut_split(fr, t, it, ctx: Ctx):
    """Vertical line in the middle; small on the left ('staying is easy'), big on the right ('leaving takes GUTS')."""
    import cv2
    p = it["params"]
    k, W, H = ctx.k, ctx.W, ctx.H
    u = ease((t - it["t0"]) / 0.25)
    cv2.line(fr, (W // 2, int(H / 2 - 700 * k * u)), (W // 2, int(H / 2 + 700 * k * u)), col("lilac_light"),
             max(2, int(10 * k)), cv2.LINE_AA)
    lx = ctx.x(700)
    lay, bw, bh = _rows(ctx, p.get("left", []), W / 2 - lx - 150 * k, gap=1.25, font="inter", size=170, color="cream",
                        style="blur")
    for wd, sz, xx, yy in lay:
        ctx.pop(fr, t, wd["t"], wd["text"], wd["font"], sz, wd["color"], lx + xx, H / 2 - bh / 2 + yy, wd["style"],
                wd["op"], glow=False, tag="cutaway")
    rx = ctx.x(2150)
    lay, bw, bh = _rows(ctx, p.get("right", []), W - rx - 150 * k, gap=1.18, font="anton", size=330, color="cream",
                        style="smash")
    top = max(60 * k, min(ctx.y(620), H - bh - 260 * k))     # approved: "leaving" starts at y 620
    for wd, sz, xx, yy in lay:
        ctx.pop(fr, t, wd["t"], wd["text"], wd["font"], sz, wd["color"], rx + xx, top + yy, wd["style"],
                wd["op"], glow=False, tag="cutaway")


_PAGE = (1150, 330, 1560, 1700)      # x, y, w, h of the book page at 3840×2160


@functools.lru_cache(maxsize=8)
def _page_img(kind: str, a: str, b: str, k: float) -> np.ndarray:
    PW, PH = int(_PAGE[2] * k), int(_PAGE[3] * k)
    m = int(60 * k)
    s = lambda v: int(round(v * k))  # noqa: E731
    img = Image.new("RGBA", (PW + 2 * m, PH + 2 * m), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle((m + s(10), m + s(20), m + PW + s(10), m + PH + s(20)), fill=(20, 12, 8, 150))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(1, s(25)))))
    d = ImageDraw.Draw(img)
    paper = draw.COLORS["paper"]
    d.rectangle((m, m, m + PW, m + PH), fill=paper + (255,))
    for i in range(m):                                         # shade at the spine
        d.line((m + i, m, m + i, m + PH), fill=(200, 188, 170, int(120 * (1 - i / max(1, m)))))
    for j in range(9):                                         # faint text lines
        yy = m + s(820) + j * s(90)
        d.line((m + s(170), yy, m + PW - s(170) - (j % 3) * s(120), yy), fill=(225, 216, 202, 255), width=max(1, s(10)))
    brown, lil = draw.COLORS["brown"] + (255,), draw.COLORS["lilac"] + (255,)
    if kind == "p1":
        d.text((m + PW / 2, m + s(330)), a, font=font("serif", s(170)), fill=brown, anchor="mm")
        d.text((m + PW / 2, m + s(580)), b, font=font("anton", s(330)), fill=brown, anchor="mm")
    else:
        d.text((m + PW / 2, m + s(250)), a, font=font("ital", s(230)), fill=lil, anchor="mm")
        d.text((m + PW / 2, m + s(520)), b, font=font("anton", s(300)), fill=brown, anchor="mm")
        d.line((m + PW / 2 - s(260), m + s(700), m + PW / 2 + s(260), m + s(700)), fill=draw.COLORS["olive"] + (255,),
               width=max(1, s(6)))
        d.rectangle((m + s(120), m + s(780), m + PW - s(120), m + PH - s(80)), fill=paper + (255,))
    return np.asarray(img)


def _cut_book(fr, t, it, ctx: Ctx):
    """Cream book page: 'PAGE 1' is struck through, the page turns towards the spine, 'chapter TWO' + her lines."""
    import cv2
    p = it["params"]
    k = ctx.k
    PX, PY = ctx.x(_PAGE[0]), ctx.y(_PAGE[1])
    PW, PH = int(_PAGE[2] * k), int(_PAGE[3] * k)
    m = int(60 * k)
    lay, _, _ = _rows(ctx, [p.get("top", [])], ctx.W - 520 * k, font="inter", size=120, color="cream", style="blur")
    for wd, sz, xx, yy in lay:
        ctx.pop(fr, t, wd["t"], wd["text"], wd["font"], sz, wd["color"], ctx.x(260) + xx, ctx.y(110) + yy, wd["style"],
                glow=False, tag="cutaway")
    tp = p.get("t_page", it["t0"] + 0.5)
    ts = p.get("t_strike", tp + 0.6)
    f0 = p.get("t_flip", ts + 0.55)
    f1 = f0 + 0.5
    p1 = p.get("page1", {})
    p2 = p.get("page2", {})
    i1 = _page_img("p1", p1.get("label", "PAGE"), str(p1.get("number", "1")), k)
    i2 = _page_img("p2", p2.get("small", "chapter"), p2.get("big", "TWO"), k)
    sx0, sy0, sx1, sy1 = 380 * k, 470 * k, PW - 380 * k, 520 * k
    lw = max(2, int(26 * k))
    if t >= tp:
        blend(fr, i2 if t >= f0 else i1, PX - m, PY - m, ease((t - tp) / 0.25) if t < tp + 0.25 else 1)
        ctx.note("cutaway", PX, PY, PX + PW, PY + PH)
    if t < f0:
        strike(fr, t, ts, PX + sx0, PY + sy0, PX + sx1, PY + sy1, "lilac", lw)
    elif t < f1:
        u = (t - f0) / (f1 - f0)
        cw = math.cos(u * math.pi / 2)
        a = i1.copy()
        cv2.line(a, (int(m + sx0), int(m + sy0)), (int(m + sx1), int(m + sy1)), col("lilac") + (255,), lw, cv2.LINE_AA)
        tpg = cv2.resize(a, (max(2, int(a.shape[1] * cw)), a.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32)
        tpg[..., :3] *= (0.75 + 0.25 * cw)
        blend(fr, tpg.astype(np.uint8), PX - m, PY - m)
    if t >= f1:
        lay, _, _ = _rows(ctx, p.get("lines", []), PW - 250 * k, gap=1.5, font="inter", size=110, color="brown",
                          style="blur")
        for wd, sz, xx, yy in lay:
            ctx.pop(fr, t, wd["t"], wd["text"], wd["font"], sz, wd["color"], PX + 200 * k + xx, PY + 860 * k + yy,
                    wd["style"], glow=False, tag="cutaway")


_CUTS = {"flip": _cut_flip, "stairs": _cut_stairs, "J": _cut_J, "letters": _cut_letters, "split": _cut_split,
         "book": _cut_book}


def cutaway(fr, t, it, ctx: Ctx):
    _CUTS.get(it["params"].get("variant", "J"), _cut_J)(fr, t, it, ctx)


# ---------------------------------------------------------------- 7 / 8 camera

def zoom_about(fr: np.ndarray, z: float, px: float, py: float) -> np.ndarray:
    """Zoom around a point. Around the face centre the face stays where it is and there are never black edges."""
    import cv2
    if abs(z - 1) < 1e-4:
        return fr
    M = np.float32([[z, 0, px - z * px], [0, z, py - z * py]])
    return cv2.warpAffine(fr, M, (fr.shape[1], fr.shape[0]), flags=cv2.INTER_LINEAR)


def blurry(fr: np.ndarray, amt: float) -> np.ndarray:
    """Blur computed at 1/8 size, mixed in by amt (0..1), slightly lifted."""
    import cv2
    if amt <= 0:
        return fr
    H, W = fr.shape[:2]
    small = cv2.resize(fr, (max(2, W // 8), max(2, H // 8)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), (5 * amt + 0.1) * max(0.25, W / 3840))
    bb = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
    return (fr.astype(np.float32) * (1 - amt) + bb.astype(np.float32) * amt * 0.9 + 255 * 0.1 * amt).astype(np.uint8)


def blur_push_camera(it: dict, t: float, ctx: Ctx):
    p = it["params"]
    u = (t - it["t0"]) / max(0.01, it["t1"] - it["t0"])
    z = 1 + (p.get("zoom", 1.28) - 1) * ease(u)
    bs = p.get("blur_t", it["t0"] + 0.35)
    return z, ctx.x(p.get("px", 1100)), ctx.y(p.get("py", 760)), (ease((t - bs) / 0.35) if t >= bs else 0.0)


def blur_push(fr, t, it, ctx: Ctx):
    """The big half-transparent words on the blurred picture (rows of words, key word huge italic lilac)."""
    p = it["params"]
    x0 = ctx.x(p.get("x", 1900 if p.get("side", "right") == "right" else 300))
    tb = _timer(ctx, it)
    lay, bw, bh = _rows(ctx, p.get("rows", []), ctx.W - x0 - 150 * ctx.k, gap=1.25, font="inter", size=170,
                        color="brown", style="blur", op=0.8)
    y0 = ctx.y(p.get("y", 480))
    if tb and x0 + bw > tb[0] and y0 + bh > tb[1]:
        y0 = tb[1] - bh - 20 * ctx.k
    for wd, sz, xx, yy in lay:
        ctx.pop(fr, t, wd["t"], wd["text"], wd["font"], sz, wd["color"], x0 + xx, y0 + yy, wd["style"], wd["op"],
                tag="blur_push")


def camera(timeline: list, t: float, ctx: Ctx):
    """→ (zoom, px, py, blur) for this moment, or None. blur_push wins over punch; smash adds its impact."""
    for it in timeline:
        if it["type"] == "blur_push" and it["t0"] <= t < it["t1"]:
            return blur_push_camera(it, t, ctx)
    z = 1.0
    for it in timeline:
        if it["type"] == "punch" and it["t0"] <= t < it["t1"]:
            z = float(it["params"].get("zoom", 1.1))
            break
    for it in timeline:
        if it["type"] in ("smash", "stamp") and it["t0"] <= t < it["t1"] and it["params"].get("impact", it["type"] == "smash"):
            z *= smash_zoom(it, t)
    if z <= 1.0001:
        return None
    f = ctx.face(t)
    return z, f[0] + f[2] / 2, f[1] + f[3] / 2, 0.0


# ---------------------------------------------------------------- 9 paper notes

@functools.lru_cache(maxsize=32)
def _note_img(text: str, rot: float, size: int, k: float) -> np.ndarray:
    f = font("inter", size)
    tw = f.getlength(text)
    r = size / (112 * k)
    pw, ph = int(tw + 150 * r * k), int(260 * r * k)
    m = int(100 * k)
    s = lambda v: int(round(v * k * r))  # noqa: E731
    img = Image.new("RGBA", (pw + 2 * m, ph + 2 * m), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle((m + s(10), m + s(25), m + pw + s(10), m + ph + s(25)), fill=(40, 30, 25, 120))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(1, s(16)))))
    d = ImageDraw.Draw(img)
    d.rectangle((m, m, m + pw, m + ph), fill=draw.COLORS["paper"] + (255,))
    d.line((m + s(30), m + ph - s(50), m + pw - s(30), m + ph - s(50)), fill=draw.COLORS["lilac_light"] + (255,),
           width=max(1, s(4)))
    d.text((m + pw / 2, m + ph / 2 - s(8)), text, font=f, fill=draw.COLORS["brown"] + (255,), anchor="mm")
    tape = Image.new("RGBA", (max(4, s(190)), max(3, s(70))), draw.COLORS["lilac_light"] + (200,)).rotate(-8, expand=True)
    img.alpha_composite(tape, (int(m + pw / 2 - tape.size[0] / 2), max(0, m - s(40))))
    return np.asarray(img.rotate(rot, expand=True, resample=Image.BICUBIC))


_NOTE_POS = [(2330, 330, -5), (2420, 720, 4), (2380, 1110, -3), (2350, 1500, 3)]


def paper_notes(fr, t, it, ctx: Ctx):
    """Cream notes with lilac washi tape fly in from the right and pin; at fall_t they all drop with gravity."""
    p = it["params"]
    k = ctx.k
    notes = p.get("notes", [])[:4]
    if not notes:
        return
    key = ("notes", id(it))
    if key not in ctx.cache:
        fx, fy, fw, fh = ctx.face(it["t0"] + 0.3)
        base = max(ctx.x(2330), fx + fw + 150 * k) - ctx.x(2330)
        tb = _timer(ctx, it)
        size = ctx.s(112)
        step = 390 if len(notes) <= 3 else 330
        for _ in range(16):
            ok = True
            pos = []
            for i, n in enumerate(notes):
                rx, _, rot = _NOTE_POS[i]
                img = _note_img(n["text"], rot, size, k)
                x, y = ctx.x(rx) + base, ctx.y(330 + i * step)
                box = (x + 100 * k, y + 100 * k, x + img.shape[1] - 100 * k, y + img.shape[0] - 100 * k)
                if box[2] > ctx.W - 40 * k or _hit(box, tb):
                    ok = False
                pos.append((x, y, rot, box))
            if ok:
                break
            if base > fx + fw + 150 * k - ctx.x(2330) + 1:
                base = max(fx + fw + 150 * k - ctx.x(2330), base - 80 * k)
            else:
                size = int(size * 0.93)
        ctx.cache[key] = (size, pos)
    size, pos = ctx.cache[key]
    fall = p.get("fall_t")
    for i, (n, (x, y, rot, box)) in enumerate(zip(notes, pos)):
        ta = n.get("t", it["t0"])
        if t < ta:
            continue
        img = _note_img(n["text"], rot, size, k)
        u = 1.0 if ta <= 0 else ease((t - ta) / 0.28)
        px, py = x + (1 - u) * 1500 * k, y - (1 - u) * 200 * k
        r_extra = (1 - u) * 25
        falling = False
        if fall is not None and t >= fall:
            kk = t - fall - i * 0.06
            if kk > 0:
                falling = True
                py += 3800 * k * kk * kk
                r_extra += 60 * kk * (1 if i % 2 else -1)
        im = img if abs(r_extra) < 0.5 else draw.rotated(img, r_extra)
        blend(fr, im, px - (im.shape[1] - img.shape[1]) / 2, py)
        if u >= 1 and not falling:
            ctx.note("paper_notes", *box)


# ---------------------------------------------------------------- 10 stamp

@functools.lru_cache(maxsize=32)
def _stamp_img(text: str, size: int, rot: float, color: tuple) -> np.ndarray:
    f = font("anton", size)
    tw = f.getlength(text)
    pw, ph = int(tw + size * 0.6), int(size * 1.35)
    img = Image.new("RGBA", (pw + 40, ph + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((20, 20, 20 + pw, 20 + ph), max(4, size // 10), outline=color + (255,), width=max(3, size // 14))
    d.text((20 + pw / 2, 20 + ph / 2 + size * 0.04), text, font=f, fill=color + (255,), anchor="mm")
    rng = np.random.default_rng(3)                      # "worn" look: random holes
    cell = max(1, size // 150)
    a = np.asarray(img).copy()
    holes = rng.random((a.shape[0] // cell + 1, a.shape[1] // cell + 1)) < 0.035
    holes = np.kron(holes, np.ones((cell, cell), bool))[:a.shape[0], :a.shape[1]]
    a[holes, 3] = (a[holes, 3] * 0.2).astype(np.uint8)
    img = Image.fromarray(a).filter(ImageFilter.GaussianBlur(0.8))
    return np.asarray(img.rotate(rot, expand=True, resample=Image.BICUBIC))


def stamp(fr, t, it, ctx: Ctx):
    """Anton in a rounded frame, turned −10…−12°, slams in 1.8→1.0; optional strike-through."""
    p = it["params"]
    k = ctx.k
    ta = p.get("t", it["t0"])
    if t < ta:
        return
    key = ("stamp", id(it))
    if key not in ctx.cache:
        fx, fy, fw, fh = ctx.face(it["t0"] + 0.3)
        size = ctx.s(p.get("size", 300))
        tb = _timer(ctx, it)
        for _ in range(14):
            img = _stamp_img(p.get("text", ""), size, p.get("rot", -12), col(p.get("color", "lilac")))
            hw, hh = img.shape[1] / 2, img.shape[0] / 2
            cx = ctx.x(p["x"]) if "x" in p else fx + fw + 650 * k
            cy = ctx.y(p.get("y", 1000))
            cx = min(cx, ctx.W - hw - 50 * k)
            cy = min(max(cy, hh + 40 * k), ctx.H - hh - 40 * k)
            box = (cx - hw, cy - hh, cx + hw, cy + hh)
            if tb and _hit(box, tb):
                cy = tb[1] - hh - 20 * k
                box = (cx - hw, cy - hh, cx + hw, cy + hh)
            if not _hit(box, face_core(ctx, it["t0"] + 0.3)) and box[0] > fx + fw * 0.82:
                break
            size = int(size * 0.92)
        ctx.cache[key] = (size, cx, cy, box)
    size, cx, cy, box = ctx.cache[key]
    img = _stamp_img(p.get("text", ""), size, p.get("rot", -12), col(p.get("color", "lilac")))
    u = 1.0 if ta <= 0 else min(1.0, (t - ta) / 0.13)
    a = draw.scaled(img, 1.8 - 0.8 * ease(u))
    blend(fr, a, cx - a.shape[1] / 2, cy - a.shape[0] / 2, min(1.0, u * 2) * 0.95)
    if u >= 1:
        ctx.note("stamp", *box)
    if p.get("strike_t") is not None:
        hw = img.shape[1] / 2
        strike(fr, t, p["strike_t"], cx - hw * 0.95, cy + img.shape[0] * 0.2, cx + hw * 0.95, cy - img.shape[0] * 0.25,
               p.get("strike_color", "lilac"), 26 * k * size / max(1, ctx.s(300)))


# ---------------------------------------------------------------- 11 loading bar

def _right_x(ctx: Ctx, it: dict, gap: float) -> float:
    fx, fy, fw, fh = ctx.face(it["t0"] + 0.3)
    return fx + fw + gap * ctx.k


def loading(fr, t, it, ctx: Ctx):
    """Italic label + bar with brown outline that fills lilac 0→100 % with the number next to it."""
    import cv2
    p = it["params"]
    k = ctx.k
    x = ctx.x(p["x"]) if "x" in p else _right_x(ctx, it, 190)
    y = ctx.y(p.get("y", 1250))
    pct_w = wlen("100%", "anton", ctx.s(150)) + 40 * k
    wbar = min(ctx.x(p.get("width", 1250)), ctx.W - 110 * k - pct_w - x)
    tb = _timer(ctx, it)
    if tb and y + 110 * k > tb[1]:
        y = tb[1] - 130 * k
    label = p.get("label", "evolving…")
    ls = ctx.s(190)
    room = ctx.W - 110 * k - x
    if wlen(label, "ital", ls) > room:
        ls = int(ls * room / wlen(label, "ital", ls))
    ctx.pop(fr, t, it["t0"], label, "ital", ls, "lilac", x, y - 250 * k, "blur", tag="loading")
    t1 = p.get("fill_end", it["t1"] - 0.15)
    q = min(1.0, max(0.0, (t - it["t0"] - 0.1) / max(0.05, t1 - it["t0"] - 0.1)))
    q = 1 - (1 - q) ** 2
    h = 70 * k
    cv2.rectangle(fr, (int(x), int(y)), (int(x + wbar), int(y + h)), col("cream"), -1)
    cv2.rectangle(fr, (int(x), int(y)), (int(x + wbar * q), int(y + h)), col("lilac"), -1)
    cv2.rectangle(fr, (int(x), int(y)), (int(x + wbar), int(y + h)), col("brown"), max(2, int(6 * k)))
    sp = ctx.word(f"{int(round(q * 100))}%", "anton", ctx.s(150), "brown")
    ctx.put(fr, sp, x + wbar + 40 * k, y - 60 * k, tag="loading")
    ctx.note("loading", x, y, x + wbar, y + h)


# ---------------------------------------------------------------- 12 counter

def counter(fr, t, it, ctx: Ctx):
    """Number rolls up to the target ('10 YEARS'); below, a word is struck through and replaced (smash)."""
    p = it["params"]
    k = ctx.k
    x = ctx.x(p["x"]) if "x" in p else _right_x(ctx, it, 200)
    room = ctx.W - 130 * k - x
    val = int(p.get("value", 10))
    unit = str(p.get("unit", ""))
    final = f"{val}{'' if unit.startswith('%') else ' '}{unit}".strip()
    f = 1.0
    old, mid, new, top = p.get("old"), p.get("mid"), p.get("new"), p.get("top")
    for _ in range(20):
        need = [wlen(final, "anton", ctx.s(330 * f))]
        if top:
            need.append(wlen(top["text"], "ital", ctx.s(190 * f)))
        if old:
            need.append(wlen(old["text"], "inter", ctx.s(135 * f)))
        need.append((wlen(mid["text"] + " ", "inter", ctx.s(120 * f)) if mid else 0)
                    + (wlen(new["text"], "ital", ctx.s(300 * f)) if new else 0))
        if max(need) <= room:
            break
        f *= 0.93
    S = lambda v: ctx.s(v * f)  # noqa: E731
    Y = lambda v: ctx.y(260 + (v - 260) * f)  # noqa: E731
    if top:
        ctx.pop(fr, t, top.get("t", it["t0"]), top["text"], "ital", S(190), "brown", x, Y(260), "blur", tag="counter")
    ta = p.get("t", it["t0"] + 0.25)
    if t >= ta:
        dur = min(0.6, max(0.15, val * 0.05))
        n = val if ta <= 0 else min(val, int(1 + (val - 1) * min(1.0, (t - ta) / dur) + 0.001))
        u = 1.0 if ta <= 0 else ease((t - ta) / 0.15)
        sp = ctx.word(f"{n}{'' if unit.startswith('%') else ' '}{unit}".strip(), "anton", S(330), "lilac")
        blend(fr, sp.a, x - sp.ox, Y(520) - sp.oy + (1 - u) * 40 * k, u)
        if u >= 1:
            ctx.note("counter", x, Y(520) + sp.th * 0.12, x + wlen(final, "anton", S(330)), Y(520) + sp.th * 0.95)
    if old:
        ctx.pop(fr, t, old.get("t", ta + 0.4), old["text"], "inter", S(135), "brown", x, Y(960), "blur", tag="counter")
        if p.get("strike_t") is not None:
            strike(fr, t, p["strike_t"], x - 10 * k, Y(960) + S(135) * 0.56, x + wlen(old["text"], "inter", S(135)) + 10 * k,
                   Y(960) + S(135) * 0.45, "lilac", 20 * k * f)
    mx = x
    if mid:
        ctx.pop(fr, t, mid.get("t", ta + 1.2), mid["text"], "inter", S(120), "brown", x, Y(1170), "blur", tag="counter")
        mx = x + wlen(mid["text"] + " ", "inter", S(120))
    if new:
        ctx.pop(fr, t, new.get("t", ta + 1.5), new["text"], "ital", S(300), "lilac", mx, Y(1080), "smash", tag="counter")


# ---------------------------------------------------------------- 13 scribble

def scribble(fr, t, it, ctx: Ctx):
    """A word appears big and is scratched out by hand with a lilac zigzag line."""
    import cv2
    p = it["params"]
    k = ctx.k
    wd = {"t": p.get("t", it["t0"]), "text": p.get("text", ""), "font": p.get("font", "anton"),
          "size": p.get("size", 260), "color": p.get("color", "brown"), "style": "smash"}
    sub = _as_wordpop(it, ctx, [wd], anchor="low", y=1560, maxw=3000)
    wordpop(fr, t, sub, ctx)
    ts = p.get("t_scribble", wd["t"] + 0.48)
    if t < ts:
        return
    x0, y0, lay, box = _wordpop_place(ctx, sub)
    x, y, w, h = box[0] - 30 * k, box[1] + 10 * k, box[2] - box[0] + 60 * k, (box[3] - box[1]) * 0.85
    u = min(1.0, (t - ts) / 0.35)
    rng = np.random.default_rng(11)
    n = 9
    pts = []
    for i in range(n):
        pts.append((int(x + w * i / (n - 1)), int(y + (h * 0.15 if i % 2 == 0 else h * 0.85) + rng.integers(-25, 25) * k)))
    kk = u * (n - 1)
    lw = max(2, int(16 * k))
    for i in range(int(kk)):
        cv2.line(fr, pts[i], pts[i + 1], col("lilac"), lw, cv2.LINE_AA)
    if int(kk) < n - 1:
        a, b = pts[int(kk)], pts[int(kk) + 1]
        f = kk - int(kk)
        cv2.line(fr, a, (int(a[0] + (b[0] - a[0]) * f), int(a[1] + (b[1] - a[1]) * f)), col("lilac"), lw, cv2.LINE_AA)


# ---------------------------------------------------------------- 14 checklist

def checklist(fr, t, it, ctx: Ctx):
    """Boxes (lilac edge) + tick drawing itself in two strokes, one line per point, italic closing line in lilac."""
    import cv2
    p = it["params"]
    k = ctx.k
    x = ctx.x(p["x"]) if "x" in p else _right_x(ctx, it, 190)
    items = p.get("items", [])
    hd, ft = p.get("header"), p.get("footer")
    tb = _timer(ctx, it)
    key = ("chk", id(it))
    if key not in ctx.cache:
        f = 1.0
        for _ in range(24):
            sz = ctx.s(125 * f)
            room = ctx.W - 110 * k - x
            wrapped = []
            for itx in items:
                lines = itx.get("lines") or _wrap(itx.get("text", ""), "inter", sz, room - 150 * k * f)
                wrapped.append(lines)
            wmax = max([wlen(ln, "inter", sz) + 150 * k * f for ls in wrapped for ln in ls]
                       + [wlen(hd["text"], "ital", ctx.s(190 * f)) if hd else 0,
                          wlen(ft["text"], "ital", ctx.s(170 * f)) if ft else 0])
            y = ctx.y(230) + 290 * k * f
            for ls in wrapped:
                y += len(ls) * sz * 1.15 + 70 * k * f
            bottom = y + 20 * k + (ctx.s(170 * f) * 1.2 if ft else 0)
            limit = (tb[1] - 20 * k) if tb else ctx.H - 60 * k
            if wmax <= room and bottom <= limit:
                break
            f *= 0.94
        ctx.cache[key] = (f, wrapped)
    f, wrapped = ctx.cache[key]
    sz = ctx.s(125 * f)
    if hd:
        ctx.pop(fr, t, hd.get("t", it["t0"]), hd["text"], "ital", ctx.s(190 * f), "brown", x, ctx.y(230), "blur",
                tag="checklist")
    y = ctx.y(230) + 290 * k * f
    bs = int(105 * k * f)
    for itx, lines in zip(items, wrapped):
        ta = itx.get("t", it["t0"])
        if t >= ta - 0.15:
            bx, by = int(x), int(y + 10 * k * f)
            cv2.rectangle(fr, (bx, by), (bx + bs, by + bs), col("cream"), -1)
            cv2.rectangle(fr, (bx, by), (bx + bs, by + bs), col("lilac"), max(2, int(9 * k * f)))
            if t >= ta:
                v = ease((t - ta) / 0.18)
                r = bs / 105
                p0, p1, p2 = (bx + int(20 * r), by + int(55 * r)), (bx + int(45 * r), by + int(85 * r)), \
                    (bx + int(95 * r), by + int(15 * r))
                lw = max(2, int(16 * k * f))
                if v < 0.4:
                    q = v / 0.4
                    cv2.line(fr, p0, (int(p0[0] + (p1[0] - p0[0]) * q), int(p0[1] + (p1[1] - p0[1]) * q)), col("brown"),
                             lw, cv2.LINE_AA)
                else:
                    q = (v - 0.4) / 0.6
                    cv2.line(fr, p0, p1, col("brown"), lw, cv2.LINE_AA)
                    cv2.line(fr, p1, (int(p1[0] + (p2[0] - p1[0]) * q), int(p1[1] + (p2[1] - p1[1]) * q)), col("brown"),
                             lw, cv2.LINE_AA)
            for j, ln in enumerate(lines):
                ctx.pop(fr, t, ta - 0.1, ln, "inter", sz, "brown", x + 150 * k * f, y + j * sz * 1.15, "blur",
                        tag="checklist")
        y += len(lines) * sz * 1.15 + 70 * k * f
    if ft:
        ctx.pop(fr, t, ft.get("t", it["t1"] - 1.0), ft["text"], "ital", ctx.s(170 * f), "lilac", x, y + 20 * k, "blur",
                tag="checklist")


def _wrap(text: str, kind: str, size: int, maxw: float) -> list[str]:
    out: list[str] = []
    cur = ""
    for w in text.split():
        nxt = f"{cur} {w}".strip()
        if cur and wlen(nxt, kind, size) > maxw:
            out.append(cur)
            cur = w
        else:
            cur = nxt
    return out + ([cur] if cur else [])


# ---------------------------------------------------------------- 15 pin

def pin(fr, t, it, ctx: Ctx):
    """A word slams in and a lilac location pin drops onto it."""
    p = it["params"]
    wd = {"t": p.get("t", it["t0"]), "text": p.get("text", "HERE."), "font": "anton", "size": p.get("size", 380),
          "color": p.get("color", "lilac"), "style": "smash"}
    sub = _as_wordpop(it, ctx, [wd], anchor="low", y=1420, maxw=2600)
    wordpop(fr, t, sub, ctx)
    tp = p.get("t_pin", wd["t"] + 0.13)
    if t >= tp:
        box = _wordpop_place(ctx, sub)[3]
        _draw_pin(fr, ctx, (box[0] + box[2]) / 2, box[1] + (box[3] - box[1]) * 0.1, ease((t - tp) / 0.25))


# ---------------------------------------------------------------- 16 timer

@functools.lru_cache(maxsize=256)
def _pill(sec: int, k: float) -> np.ndarray:
    s = lambda v: int(round(v * k))  # noqa: E731
    txt = f"{sec} sec"
    f = font("anton", s(150))
    bw, bh = int(f.getlength(txt)) + s(120), s(230)
    m = s(40)
    img = Image.new("RGBA", (bw + 2 * m, bh + 2 * m), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m, m + s(10), m + bw, m + s(10) + bh), s(60), fill=(40, 30, 25, 110))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(1, s(18)))))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((m, m, m + bw, m + bh), s(60), fill=draw.COLORS["cream"] + (240,),
                        outline=draw.COLORS["lilac_light"] + (255,), width=max(1, s(6)))
    d.text((m + bw / 2, m + bh / 2 + s(4)), txt, font=f, fill=draw.COLORS["lilac"] + (255,), anchor="mm")
    return np.asarray(img)


def timer(fr, t, it, ctx: Ctx):
    """Only a cream pill with lilac edge and '53 sec' in lilac Anton, bottom right. Starts after the hook and
    counts down to exactly 0 at the end of the video (start value = time left)."""
    if t < it["t0"]:
        return
    sec = max(0, math.ceil(ctx.duration - 0.05 - t - 1e-6))
    b = _pill(sec, ctx.k)
    u = ease((t - it["t0"]) / 0.3)
    m = ctx.s(40)
    x = ctx.W - b.shape[1] - ctx.s(70) + (1 - u) * 500 * ctx.k
    y = ctx.H - b.shape[0] - ctx.s(70)
    blend(fr, b, x, y, u)
    if u >= 1:
        ctx.note("timer", x + m, y + m, x + b.shape[1] - m, y + b.shape[0] - m)


FRONT = {"wordpop": wordpop, "smash": smash, "typewriter_low": typewriter_low, "stack_tl": stack_tl,
         "blur_push": blur_push, "paper_notes": paper_notes, "stamp": stamp, "loading": loading, "counter": counter,
         "scribble": scribble, "checklist": checklist, "pin": pin, "giant_behind": giant_front}
