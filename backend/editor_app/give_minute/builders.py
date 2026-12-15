"""Turns "these spoken words + this effect" into timeline entries with real word times and the approved sizes.

Used by the rule planner, by the Claude planner (Claude only chooses spans, effects and key words – never pixel
positions) and when Carina swaps the effect of a row. Every builder works for any span of words.
Only her spoken words go on screen (upper-casing and the learned small corrections are allowed).
"""
from __future__ import annotations

import re

from .srt import norm

STOP = set("a an the and or but so to of in on at for with from by is are was were be been am i you he she it we they "
           "me my your his her its our their this that these those there here as if then than not no do does did "
           "have has had will would can could should just very really about into over up down out again more most "
           "what when where who how why because every one get got it's i'm you're that's there's they're i've you've "
           "don't doesn't didn't isn't wasn't aren't".split())
STRONG = set("never always stop now anyway enough brave fear scared afraid alone lying liar fail failed failure wrong "
             "zero nothing everything quit lost lose leave leaving guts courage ready louder quieter dangerous terrify "
             "survived live life free freedom worth enough love hate pain hurt heal healing anxiety stress burnout "
             "panic rejection start starting begin again change choose yes no truth lie".split())
NEG = ("isn't", "aren't", "wasn't", "weren't", "not", "never", "don't", "doesn't", "didn't", "won't", "can't", "no")
NUM_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
             "thousand": 1000}
SPLIT_AT = ("and", "or", "but", "then", "because", "so")


def text(ws: list[dict]) -> str:
    return " ".join(w["w"] for w in ws)


def starred(ws: list[dict], em: list[int] | None = None) -> str:
    """The words of a row as she edits them: 'you can *quit* the job' (stars = the big / emphasised word)."""
    em = set(em or [])
    return " ".join(f"*{w['w']}*" if i in em else w["w"] for i, w in enumerate(ws))


def respell(ws: list[dict], say: str) -> tuple[list[dict], list[int] | None]:
    """Her own text for a row, laid over the times of the spoken words.
    - A word she kept stays on the moment it is spoken (words are matched, so she can simply delete some).
    - New words sit between their neighbours.
    - " / " starts a new piece (line, note, side of a card): the next word gets `brk`.
    - *word* = the emphasised word. Returns (words, starred indices or None when she put no stars)."""
    import difflib
    toks, brk, nxt = [], set(), False
    for t in (say or "").replace("/", " / ").split():
        if t == "/":
            nxt = True
            continue
        if not t.strip("*"):
            continue
        if nxt and toks:
            brk.add(len(toks))
        nxt = False
        toks.append(t)
    if not toks or not ws:
        return ws, None
    em = [i for i, t in enumerate(toks) if len(t) > 2 and t.startswith("*") and t.rstrip(".,!?;:").endswith("*")]
    clean = [t.replace("*", "") for t in toks]
    n, m = len(clean), len(ws)
    src: list[int | None] = [None] * n
    if n == m:
        src = list(range(n))
    else:
        sm = difflib.SequenceMatcher(None, [norm(w["w"]) for w in ws], [norm(t) for t in clean], autojunk=False)
        for a, b, size in sm.get_matching_blocks():
            for d in range(size):
                src[b + d] = a + d
    out: list[dict] = []
    k = 0
    while k < n:
        if src[k] is not None:
            w = ws[src[k]]
            out.append({**w, "w": clean[k]})
            k += 1
            continue
        e = k
        while e < n and src[e] is None:
            e += 1                                   # clean[k:e] are her own words: spread between the neighbours
        lo = out[-1]["e"] if out else ws[0]["s"]
        hi = ws[src[e]]["s"] if e < n else ws[-1]["e"]
        if hi - lo < 0.05 * (e - k):                 # no gap in the speech there: share the time of what she replaced
            a = (src[k - 1] + 1) if k and src[k - 1] is not None else 0
            b = (src[e] - 1) if e < n else m - 1
            if a <= b:
                lo, hi = ws[a]["s"], ws[b]["e"]
        step = max(0.0, hi - lo) / (e - k)
        base = ws[min(m - 1, (src[k - 1] + 1) if k and src[k - 1] is not None else 0)]
        for q in range(k, e):
            st = lo + step * (q - k)
            out.append({**base, "w": clean[q], "s": round(st, 3), "e": round(max(st + 0.05, st + step), 3)})
        k = e
    for q, w in enumerate(out):
        w.pop("brk", None)
        if q in brk:
            w["brk"] = True
    return out, (em or None)


def strongest(ws: list[dict], em: list[int] | None = None) -> int:
    """Index (inside ws) of the word that carries the sentence."""
    if em:
        return em[-1]
    best, score = len(ws) - 1, -1.0
    for i, w in enumerate(ws):
        n = norm(w["w"])
        if not n or w["w"].lower() in STOP or n in STOP:
            continue
        s = len(n) + (6 if n in STRONG else 0) + i * 0.3 + (3 if w["w"].isupper() and len(n) > 1 else 0)
        if s > score:
            best, score = i, s
    return best


def repeated_start(ws: list[dict]) -> tuple[int, list[int]]:
    """A beginning that repeats ('before you … before you …', 'how to … how to …').
    → (length of the repeated start in words, start positions) or (0, [])."""
    toks = [norm(w["w"]) for w in ws]
    for n in (3, 2, 1):
        seen: dict[tuple, list[int]] = {}
        for i in range(len(toks) - n + 1):
            seen.setdefault(tuple(toks[i:i + n]), []).append(i)
        best = None
        for key, pos in seen.items():
            pos = [p for k, p in enumerate(pos) if k == 0 or p - pos[k - 1] >= n + 1]
            if len(pos) >= 2 and (n > 1 or (key[0] not in STOP and len(pos) >= 3) or key[0] in ("every", "before", "how", "when")):
                if best is None or len(pos) > len(best[1]):
                    best = (n, pos)
        if best:
            return best
    return 0, []


def pieces(ws: list[dict], max_n: int = 4) -> list[list[dict]]:
    """Split a span into 2–4 list items: by a repeated start, by and/or/but, by SRT entries, else evenly."""
    own = [i for i, w in enumerate(ws) if i and w.get("brk")]
    if own:                                      # she set the pieces herself with " / "
        return [ws[a:b] for a, b in zip([0] + own, own + [len(ws)])]
    if len(ws) <= 2:
        return [ws]
    n, pos = repeated_start(ws)
    cuts: list[int] = []
    low = [w["w"].lower().strip(".,!?") for w in ws]
    if not pos and len(ws) <= max_n + 2 and not any(x in STOP or x in SPLIT_AT for x in low):
        # a bare list of things ("work family people's problems everything"): one piece each; "people's" + its noun
        cuts = [i for i in range(1, len(ws)) if not re.search(r"['’]s$", low[i - 1])]
        if len(cuts) + 1 <= max_n:
            return [ws[a:b] for a, b in zip([0] + cuts, cuts + [len(ws)])]
        cuts = []
    if pos:
        cuts = [p for p in pos if p > 0]
    if not cuts:
        cuts = [i for i, w in enumerate(ws) if i > 1 and i < len(ws) - 1 and w["w"].lower() in SPLIT_AT]
    if not cuts:
        cuts = [i for i in range(1, len(ws)) if ws[i].get("seg") != ws[i - 1].get("seg")]
    if not cuts:
        k = min(max_n, 3 if len(ws) >= 6 else 2)
        cuts = [round(len(ws) * j / k) for j in range(1, k)]
    out, a = [], 0
    for c in sorted(set(cuts)):
        if c - a >= 1:
            out.append(ws[a:c])
            a = c
    out.append(ws[a:])
    while len(out) > max_n:                      # too many: merge the two shortest neighbours
        i = min(range(len(out) - 1), key=lambda j: len(out[j]) + len(out[j + 1]))
        out[i:i + 2] = [out[i] + out[i + 1]]
    return [p for p in out if p]


def number_in(ws: list[dict]) -> tuple[int, int] | None:
    """(index, value) of the first number in the span ('10', '91%', 'ten', 'zero')."""
    for i, w in enumerate(ws):
        m = re.match(r"^(\d{1,6})", w["w"])
        if m:
            return i, int(m.group(1))
        if norm(w["w"]) in NUM_WORDS:
            return i, NUM_WORDS[norm(w["w"])]
    return None


def _wd(w: dict, **kw) -> dict:
    d = {"t": round(w["s"], 2), "text": w["w"]}
    d.update(kw)
    return d


def _item(typ: str, t0: float, t1: float, **params) -> dict:
    return {"type": typ, "t0": round(t0, 2), "t1": round(max(t1, t0 + 0.2), 2), "params": params}


def _pop(ws, t1, anchor, em=(), size=135, t0=None, **params) -> dict:
    words = []
    for i, w in enumerate(ws):
        if i in em:
            last = i == len(ws) - 1
            words.append(_wd(w, color="lilac", **({"font": "ital", "size": int(size * 1.45)} if last and anchor != "low" else {"size": size})))
        else:
            words.append(_wd(w, size=size))
    return _item("wordpop", ws[0]["s"] if t0 is None else t0, t1, anchor=anchor, words=words, **params)


# ---------------------------------------------------------------- builders: (ws, t1, em, opts) → [items]

def b_wordpop(ws, t1, em, o):
    v = o.get("variant") or "left_right"
    if v == "low" or len(ws) > 9:
        return [_pop(ws, t1, "low", em, size=150, y=1380, maxw=2600)]
    if v in ("left", "right") or len(ws) < 3:
        return [_pop(ws, t1, v if v in ("left", "right") else "right", em)]
    cut = max(1, min(len(ws) - 1, (len(ws) + 1) // 2 if len(ws) > 4 else 2))
    left = ws[:cut] if len(ws[:cut]) <= 4 else ws[:3]
    cut = len(left)
    return [_pop(left, t1, "left", [i for i in em if i < cut]),
            _pop(ws[cut:], t1, "right", [i - cut for i in em if i >= cut])]


def b_giant(ws, t1, em, o):
    v = o.get("variant") or "full"
    if v == "number":
        num = number_in(ws)
        if num:
            i, val = num
            items = [_item("giant_behind", ws[i]["s"], t1, text=str(val), times=[round(ws[i]["s"], 2)], size=1500,
                           color="brown", dx=1000, cy=1000)]
            if i > 0:
                items.append(_pop(ws[:i], t1, "left", []))
            return items
    k = strongest(ws, em)
    idx = sorted(set(em)) if em and max(em) - min(em) == len(em) - 1 and len(em) <= 3 else [k]
    big = [ws[i] for i in idx]
    before, after = ws[:idx[0]], ws[idx[-1] + 1:]
    p = {"text": " ".join(norm_up(w["w"]) for w in big), "times": [round(w["s"], 2) for w in big],
         "size": 950 if len(big) == 1 else 900, "color": o.get("color", "lilac")}
    if v == "bottom":
        p.update(mode="bottom", grow=0.03)
    if before:
        p["small"] = {"text": text(before[-8:]), "t": round(before[-8:][0]["s"], 2)}   # the whole lead-in ("it's not you it's what you're")
    items = [_item("giant_behind", ws[0]["s"], t1, **p)]
    if after:                                      # elegant italic line under it (like Dan's ending)
        items.append(_item("wordpop", after[0]["s"], t1, anchor="low", y=1450, maxw=2600,
                           words=[_wd(w, font="ital", size=210, **({"color": "lilac"} if j >= len(after) - 2 else {}))
                                  for j, w in enumerate(after)]))
    return items


def norm_up(w: str) -> str:
    return re.sub(r"[.,;:!?\"“”]+$", "", w).upper()


def b_smash(ws, t1, em, o):
    k = strongest(ws, em)
    items = [_item("smash", ws[k]["s"], t1, text=norm_up(ws[k]["w"]), t=round(ws[k]["s"], 2), size=460, color="lilac",
                   impact=True)]
    if k > 0:
        items.insert(0, _pop(ws[:k][-6:], t1, "left", []))
    if k < len(ws) - 1:
        items.append(_pop(ws[k + 1:][:5], t1, "right", []))
    return items


def b_typewriter(ws, t1, em, o):
    lines, cur = [], []
    for w in ws:
        if cur and len(text(cur + [w])) > 38:
            lines.append(cur)
            cur = []
        cur.append(w)
    lines.append(cur)
    out = []
    for ln in lines[:3]:
        out.append({"t": round(ln[0]["s"], 2), "dur": round(max(0.3, 0.7 * (ln[-1]["e"] - ln[0]["s"])), 2),
                    "text": text(ln)})
    return [_item("typewriter_low", ws[0]["s"], t1, lines=out, y=1500)]


def b_stack(ws, t1, em, o):
    ps = pieces(ws, 4)
    if len(ps) == 1 and len(ws) >= 4:
        ps = [ws[:len(ws) // 2], ws[len(ws) // 2:]]
    lines = []
    for j, p in enumerate(ps):
        size = 112 + 14 * j
        parts = []
        for i, w in enumerate(p):
            gi = ws.index(w)
            last = j == len(ps) - 1 and i == len(p) - 1
            if last and len(ps) > 1:
                parts.append({"text": w["w"], "font": "ital", "size": int(size * 1.2), "color": "lilac"})
            else:
                parts.append({"text": w["w"], "size": size, **({"color": "lilac"} if gi in em else {})})
        lines.append({"t": round(p[0]["s"], 2), "parts": parts})
    return [_item("stack_tl", ws[0]["s"], t1, y=380, lines=lines)]


def b_cut_J(ws, t1, em, o):
    if len(ws) == 1:
        parts = [_wd(ws[0], text=norm_up(ws[0]["w"]), font="anton", size=420, color="lilac_light")]
    else:
        head, mid, last = ws[:-2], ws[-2], ws[-1]
        parts = ([{"t": round(head[0]["s"], 2), "text": text(head) + " ", "font": "inter", "size": 170}] if head else []) \
            + [_wd(mid, text=mid["w"] + " ", font="ital", size=420 if head else 360),
               _wd(last, text=norm_up(last["w"]), font="anton", size=420, color="lilac_light")]
    return [_item("cutaway", ws[0]["s"], t1, variant="J", parts=parts)]


def b_cut_flip(ws, t1, em, o):
    neg = next((i for i, w in enumerate(ws) if w["w"].lower().replace("’", "'") in NEG), None)
    cut = min(len(ws), (neg + 2) if neg is not None else max(2, len(ws) // 2))
    if len(ws) - cut < 2 and neg is not None:
        cut = neg + 1
    own = [i for i, w in enumerate(ws) if i and w.get("brk")]
    if own:                                      # her own pieces: the first is the front of the card, the rest the back
        cut = own[0]
    lead_ws, rest = ws[:cut], ws[cut:]
    lead = []
    if len(lead_ws) > 1:
        lead.append({"t": round(lead_ws[0]["s"], 2), "text": text(lead_ws[:-1]), "font": "ital", "size": 330})
    lw = lead_ws[-1]
    lead.append(_wd(lw, text=lw["w"], font="anton", size=300, color="lilac_light" if neg is None else "cream"))
    p = {"variant": "flip", "lead": lead, "underline": len(lead) - 1}
    if rest:
        p["flip_t"] = round(max(lw["e"], rest[0]["s"] - 0.12), 2)
        rows = [rest] if len(rest) <= 4 else [rest[:len(rest) // 2], rest[len(rest) // 2:]]
        if len(own) > 1:
            rows = [ws[a:b] for a, b in zip(own, own[1:] + [len(ws)])]
        then = []
        for r in rows:
            row = []
            for w in r:
                if w is rest[-1]:
                    row.append(_wd(w, text=norm_up(w["w"]) + ("." if not w["w"].endswith((".", "!", "?")) else ""),
                                   font="anton", size=420, color="lilac_light", style="smash"))
                else:
                    row.append(_wd(w, size=230 if len(rest) <= 3 else 200))
            then.append(row)
        p["then"] = then
        if norm(rest[-1]["w"]) in ("here", "there"):
            p["pin_t"] = round(rest[-1]["s"] + 0.13, 2)
    return [_item("cutaway", ws[0]["s"], t1, **p)]


def b_cut_stairs(ws, t1, em, o):
    n, pos = repeated_start(ws)
    ps = pieces(ws, 6 if pos else 4)
    p: dict = {"variant": "stairs"}
    steps = []
    if pos and pos[0] == 0:
        p["header"] = {"t": round(ws[0]["s"], 2), "text": text(ws[:n]) + "…"}
        for q in ps:
            rest = q[n:] if [norm(w["w"]) for w in q[:n]] == [norm(w["w"]) for w in ws[:n]] else q
            if rest:
                steps.append({"t": round(rest[0]["s"], 2), "text": text(rest)})
    else:
        steps = [{"t": round(q[0]["s"], 2), "text": text(q)} for q in ps]
    if len(steps) > 1:
        last = steps.pop()
        p["final"] = {"t": last["t"], "text": norm_up(last["text"])}
    p["steps"] = steps
    return [_item("cutaway", ws[0]["s"], t1, **p)]


def b_cut_letters(ws, t1, em, o):
    k = strongest(ws, em)
    w = ws[k]
    word = re.sub(r"[^A-Za-zÄÖÜäöüß]", "", w["w"]).upper()[:10]
    p = {"variant": "letters", "word": word, "t_letters": round(max(ws[0]["s"] + 0.25, w["s"] - 0.1), 2),
         "t_join": round(max(w["e"], w["s"] + 0.075 * len(word) + 0.1), 2)}
    if k > 0:
        p["top"] = {"t": round(ws[0]["s"], 2), "text": text(ws[:k])}
        p["ital"] = text(ws[max(0, k - 2):k])
    return [_item("cutaway", ws[0]["s"], t1, **p)]


def b_cut_split(ws, t1, em, o):
    toks = [w["w"].lower() for w in ws]
    cut = None
    for i in range(2, len(ws) - 1):                    # second clause starts after "X is Y"
        if toks[i - 1] not in STOP and i >= 3 and toks[1] in ("is", "are", "was", "feels"):
            cut = 3
            break
    n, pos = repeated_start(ws)
    if n and len(pos) >= 2 and pos[0] == 0 and pos[1] + n < len(ws) and pos[1] > n:
        # "what can I say no to / what can I delegate": the same beginning small on both sides, the answer big
        L, R = ws[:pos[1]], ws[pos[1]:]
        left = [[{"t": round(L[0]["s"], 2), "text": text(L[:n]), "font": "ital", "size": 170, "op": 0.8}],
                [{"t": round(L[n]["s"], 2), "text": norm_up(text(L[n:])), "font": "anton", "size": 300, "style": "smash"}]]
        right = [[{"t": round(R[0]["s"], 2), "text": text(R[:n]), "font": "ital", "size": 200, "style": "blur"}],
                 [{"t": round(R[n]["s"], 2), "text": norm_up(text(R[n:])), "font": "anton", "size": 520,
                   "color": "lilac_light", "style": "smash"}]]
        return [_item("cutaway", ws[0]["s"], t1, variant="split", left=left, right=right)]
    cut = cut if cut and cut < len(ws) - 1 else max(1, len(ws) // 2)
    L, R = ws[:cut], ws[cut:]
    left = [[_wd(L[0], font="inter", size=170)]]
    if len(L) > 1:
        left.append([{"t": round(L[1]["s"], 2), "text": text(L[1:]) + ".", "font": "ital", "size": 170, "op": 0.8}])
    right = [[_wd(R[0], font="anton", size=330, style="smash")]]
    if len(R) > 2:
        right.append([{"t": round(R[1]["s"], 2), "text": text(R[1:-1]), "font": "ital", "size": 200, "style": "blur"},
                      _wd(R[-1], text=norm_up(R[-1]["w"]) + ".", font="anton", size=520, color="lilac_light", style="smash")])
    elif len(R) == 2:
        right.append([_wd(R[-1], text=norm_up(R[-1]["w"]) + ".", font="anton", size=520, color="lilac_light", style="smash")])
    return [_item("cutaway", ws[0]["s"], t1, variant="split", left=left, right=right)]


def b_cut_book(ws, t1, em, o):
    toks = [norm(w["w"]) for w in ws]
    pg = next((i for i, tk in enumerate(toks) if tk in ("page", "chapter", "book")), None)
    cut = pg if pg is not None and pg >= 2 else min(len(ws), 5)
    top_ws = ws[:cut]
    rest = ws[cut + (2 if pg is not None and cut + 1 < len(ws) and number_in(ws[cut + 1:cut + 2]) else (1 if pg is not None else 0)):]
    top = [_wd(w, **({"color": "lilac_light"} if w["w"].lower() in NEG else {})) for w in top_ws]
    dur = t1 - ws[0]["s"]
    tp = ws[cut]["s"] if cut < len(ws) else ws[0]["s"] + 0.3 * dur
    p = {"variant": "book", "top": top, "t_page": round(tp, 2), "t_strike": round(tp + 0.6, 2),
         "page1": {"label": "PAGE", "number": "1"}, "page2": {"small": "chapter", "big": "TWO"}}
    flip = tp + 1.15
    if rest:
        flip = min(flip, rest[0]["s"] - 0.55) if rest[0]["s"] - 0.55 > tp + 0.7 else tp + 0.75
    p["t_flip"] = round(flip, 2)
    rows, cur = [], []
    for w in rest:
        cur.append(w)
        if len(cur) == 3:
            rows.append(cur)
            cur = []
    if cur:
        rows.append(cur)
    lines = []
    for j, r in enumerate(rows[:4]):
        if j % 2 == 0:
            lines.append([{"t": round(max(r[0]["s"], flip + 0.55), 2), "text": text(r), "font": "ital", "size": 150,
                           **({"color": "lilac"} if j else {})}])
        else:
            lines.append([{"t": round(max(r[0]["s"], flip + 0.55), 2), "text": text(r), "size": 110}])
    p["lines"] = lines
    return [_item("cutaway", ws[0]["s"], t1, **p)]


def b_blur_push(ws, t1, em, o):
    k = strongest(ws, em)
    rows, cur = [], []
    for i, w in enumerate(ws):
        if i == k:
            cur.append(_wd(w, font="ital", size=360, color="lilac", op=0.95))
            rows.append(cur)
            cur = []
            continue
        cur.append(_wd(w, size=170, op=0.8))
        if len(cur) >= 3:
            rows.append(cur)
            cur = []
    if cur:
        rows.append(cur)
    side = o.get("side", "right")
    return [_item("blur_push", ws[0]["s"], t1, zoom=1.28 if side == "right" else 1.35, side=side,
                  px=1100 if side == "right" else 3300, py=760 if side == "right" else 900,
                  blur_t=round(ws[0]["s"] + 0.37, 2), rows=rows[:4], y=480)]


def b_punch(ws, t1, em, o):
    return [_item("punch", ws[0]["s"], t1, zoom=o.get("zoom", 1.1))]


def b_notes(ws, t1, em, o):
    ps = pieces(ws, 4)
    notes = [{"t": round(p[0]["s"], 2), "text": text(p if p[0]["w"].lower() not in ("you", "i", "and") or len(p) < 3 else p[1:])}
             for p in ps]
    p = {"notes": notes}
    if t1 - ws[-1]["e"] > 0.3:
        p["fall_t"] = round(max(ws[-1]["e"] + 0.2, t1 - 0.95), 2)
    return [_item("paper_notes", ws[0]["s"], t1, **p)]


STAMP_WORDS = {"lying": "LYING", "lie": "LYING", "lies": "LYING", "liar": "LIAR", "fail": "FAIL", "failed": "FAIL",
               "failure": "FAIL", "wrong": "WRONG", "false": "FALSE", "myth": "MYTH"}


def b_stamp(ws, t1, em, o):
    k = next((i for i, w in enumerate(ws) if norm(w["w"]) in STAMP_WORDS), strongest(ws, em))
    word = STAMP_WORDS.get(norm(ws[k]["w"]), norm_up(ws[k]["w"]))
    items = b_wordpop(ws[:k], t1, [], {"variant": "left_right"}) if k >= 1 else []
    items.append(_item("stamp", ws[k]["s"], t1, text=word, t=round(ws[k]["s"], 2), size=300, rot=-11,
                       color=o.get("color", "lilac"), impact=True))
    return items


def b_loading(ws, t1, em, o):
    k = next((i for i in range(len(ws) - 1, -1, -1) if norm(ws[i]["w"]).endswith("ing") and len(norm(ws[i]["w"])) > 5),
             strongest(ws, em))
    items = [_item("loading", ws[k]["s"], t1, label=re.sub(r"[.,!?]+$", "", ws[k]["w"]) + "…", y=1250, width=1250,
                   fill_end=round(max(ws[k]["s"] + 1.0, min(t1 - 0.15, ws[k]["e"] + 1.2)), 2))]
    if k >= 2:
        items.insert(0, _pop(ws[:k], t1, "right", [], y=330, size=130))
    return items


def b_counter(ws, t1, em, o):
    num = number_in(ws)
    if not num:
        return b_smash(ws, t1, em, o)
    i, val = num
    m = re.match(r"^\d+(%)", ws[i]["w"])
    unit, j = ("%", i + 1) if m else ("", i + 1)
    if not m and j < len(ws):
        u = norm(ws[j]["w"])
        if u in ("percent",):
            unit, j = "%", j + 1
        elif u not in STOP:
            unit, j = (u.upper() + ("S" if val != 1 and not u.endswith("s") else "")), j + 1
    p: dict = {"value": val, "unit": unit, "t": round(ws[i]["s"], 2)}
    if i > 0:
        p["top"] = {"t": round(ws[max(0, i - 3)]["s"], 2), "text": text(ws[max(0, i - 3):i])}
    rest = ws[j:]
    to = next((q for q, w in enumerate(rest) if w["w"].lower() == "to" and 0 < q < len(rest) - 1), None)
    if to is not None:
        p["old"] = {"t": round(rest[0]["s"], 2), "text": text(rest[:to])}
        p["strike_t"] = round(rest[to]["s"] - 0.08, 2)
        p["mid"] = {"t": round(rest[to]["s"], 2), "text": text(rest[to:-1])}
        last = rest[-1]
        p["new"] = {"t": round(last["s"], 2), "text": last["w"] + ("" if last["w"].endswith((".", "!", "?")) else ".")}
    elif rest:
        p["old"] = {"t": round(rest[0]["s"], 2), "text": text(rest[:5])}
    return [_item("counter", ws[max(0, i - 3)]["s"] if i > 0 else ws[i]["s"], t1, **p)]


def b_scribble(ws, t1, em, o):
    n = 2 if len(ws) >= 3 else 1
    if em and len(ws) - min(em) <= 3:
        n = len(ws) - min(em)
    tail = ws[-n:]
    items = []
    if len(ws) > n:
        items.append(_pop(ws[:-n], t1, "low", [], size=140, y=1300, maxw=2800))
    items.append(_item("scribble", tail[0]["s"], t1, text=text(tail), t=round(tail[0]["s"], 2),
                       t_scribble=round(tail[0]["s"] + 0.48, 2), size=260, y=1560, cx=2330))
    return items


def b_checklist(ws, t1, em, o):
    n, pos = repeated_start(ws)
    p: dict = {}
    body = ws
    if pos and pos[0] > 0:                           # "but I knew how to lead … how to plan …"
        p["header"] = {"t": round(ws[0]["s"], 2), "text": text(ws[:pos[0] + n]) + "…"}
        body = ws[pos[0]:]
    items = []
    for q in pieces(body, 4):
        rest = q[n:] if pos and [norm(w["w"]) for w in q[:n]] == [norm(w["w"]) for w in body[:n]] else q
        if rest:
            items.append({"t": round(rest[0]["s"] + 0.1, 2), "text": text(rest)})
    p["items"] = items
    return [_item("checklist", ws[0]["s"], t1, **p)]


def b_pin(ws, t1, em, o):
    k = next((i for i, w in enumerate(ws) if norm(w["w"]) in ("here", "there")), len(ws) - 1)
    items = [_item("pin", ws[k]["s"], t1, text=norm_up(ws[k]["w"]) + ".", t=round(ws[k]["s"], 2),
                   t_pin=round(ws[k]["s"] + 0.13, 2))]
    if k > 0:
        items = b_wordpop(ws[:k], t1, [], {"variant": "left_right"}) + items
    return items


BUILDERS = {
    "wordpop": b_wordpop, "giant_behind": b_giant, "smash": b_smash, "typewriter_low": b_typewriter,
    "stack_tl": b_stack, "blur_push": b_blur_push, "punch": b_punch, "paper_notes": b_notes, "stamp": b_stamp,
    "loading": b_loading, "counter": b_counter, "scribble": b_scribble, "checklist": b_checklist, "pin": b_pin,
}
CUT_BUILDERS = {"J": b_cut_J, "flip": b_cut_flip, "stairs": b_cut_stairs, "letters": b_cut_letters,
                "split": b_cut_split, "book": b_cut_book}
VARIANTS = {"wordpop": ["left_right", "left", "right", "low"], "giant_behind": ["full", "bottom", "number"],
            "cutaway": list(CUT_BUILDERS)}


def build(typ: str, variant: str | None, ws: list[dict], t1: float, em: list[int] | None = None,
          opts: dict | None = None) -> list[dict]:
    o = dict(opts or {})
    o["variant"] = variant
    em = [i for i in (em or []) if 0 <= i < len(ws)]
    if not ws:
        return []
    if typ == "cutaway":
        return CUT_BUILDERS.get(variant or "J", b_cut_J)(ws, t1, em, o)
    return BUILDERS.get(typ, b_wordpop)(ws, t1, em, o)


def screen_parts(items: list[dict]) -> list[dict]:
    """What a row puts on screen, in the order it appears: [{"t", "text", "big"}]. `big` = the giant word behind
    her. Nothing is dropped (a sentence with two "the" shows two "the")."""
    out: list[dict] = []
    seen: set = set()

    def add(t, txt, big=False):
        txt = str(txt).strip()
        if txt and txt != "\n" and (round(t, 2), txt) not in seen:
            seen.add((round(t, 2), txt))
            out.append({"t": round(float(t), 2), "text": txt, "big": big})

    def walk(v, t, big):
        if isinstance(v, dict):
            tt = v.get("t") if isinstance(v.get("t"), (int, float)) else t
            times = v.get("times") if isinstance(v.get("times"), list) and v.get("times") else None
            if isinstance(v.get("text"), str):
                parts = v["text"].split() if times and len(times) == len(v["text"].split()) else [v["text"]]
                for k, part in enumerate(parts):
                    add(times[min(k, len(times) - 1)] if times else tt, part, big)
            for k, x in v.items():
                if k == "word" and isinstance(x, str):
                    add(tt, x, True)
                elif k == "value":
                    add(tt, f"{x} {v.get('unit', '')}", True)
                elif k not in ("text", "unit", "times"):
                    walk(x, tt, False)
        elif isinstance(v, list):
            for x in v:
                walk(x, t, False)
    for it in items:
        if it["type"] in ("punch", "timer"):
            continue
        walk(it["params"], it["t0"], it["type"] == "giant_behind")
    return sorted(out, key=lambda p: p["t"])           # stable: same moment keeps the order of the layout


def on_screen(items: list[dict]) -> str:
    """The text a row puts on screen, in the order it appears (for the plan table)."""
    return " · ".join(p["text"] for p in screen_parts(items))


# ---------------------------------------------------------------- hook template (fixed for the series)

HOOK_VERBS = ("change", "delete", "fix", "shift", "transform", "end", "kill", "destroy", "flip")


def find_hook(words: list[dict]) -> dict | None:
    """'give me one minute and I will change how you feel about <topic>' → word indices, or None."""
    toks = [norm(w["w"]) for w in words[:30]]
    mi = next((i for i, t in enumerate(toks[:8]) if t in ("minute", "min", "minutes", "seconds", "sec")), None)
    if mi is None or "give" not in toks[:mi]:
        return None
    ci = next((i for i in range(mi + 1, min(len(toks), mi + 8)) if toks[i] in HOOK_VERBS), None)
    if ci is None:
        return None
    seg = words[ci]["seg"]
    end = max(i for i, w in enumerate(words[:30]) if w["seg"] == seg)
    ai = next((i for i in range(ci + 1, end + 1) if toks[i] in ("about", "of", "on")), None)
    if ai is None or ai >= end:
        ti = max(ci + 1, end - (1 if end - ci > 3 else 0))
        ai = ti - 1
    return {"minute": mi, "verb": ci, "about": ai, "end": end}


def hook_items(words: list[dict], h: dict, t_end: float) -> tuple[list[dict], str]:
    """The fixed hook: 'give me' left of the head + 'one' right → small italic 'give me one' + giant MINUTE (lilac)
    → 'and I will' italic + giant CHANGE (brown) → 'how you feel about' in Anton over the chest, word by word →
    giant topic word (lilac) that stays until the next section. Frame 0 already has text."""
    mi, ci, ai, end = h["minute"], h["verb"], h["about"], h["end"]
    pre = words[:mi]
    cut = max(1, len(pre) - 1)
    t_min, t_and, t_verb = words[mi]["s"], words[mi + 1]["s"], words[ci]["s"]
    topic = words[ai + 1:end + 1]
    t_topic = topic[0]["s"]
    items = [
        _item("wordpop", 0.0, t_min, anchor="left", gap=110,
              words=[_wd(w, size=160, t=0.0 if i == 0 else round(w["s"], 2)) for i, w in enumerate(pre[:cut])]),
        _item("wordpop", 0.0, t_min, anchor="right", words=[_wd(w, size=170) for w in pre[cut:]]),
        _item("wordpop", t_min, t_and, anchor="xy", x=230, y=150, maxw=2000,
              words=[{"t": 0.0, "text": text(pre), "font": "ital", "size": 230}]),
        _item("giant_behind", t_min, t_verb, text=norm_up(words[mi]["w"]), times=[0.0], size=950, color="lilac"),
        _item("wordpop", t_and, t_end, anchor="xy", x=230, y=150, maxw=2400,
              words=[_wd(w, font="ital", size=230) for w in words[mi + 1:ci]]),
        _item("giant_behind", t_verb, t_topic, text=norm_up(words[ci]["w"]), times=[round(t_verb, 2)], size=950,
              color="brown"),
        _item("giant_behind", t_topic, t_end, text=" ".join(norm_up(w["w"]) for w in topic),
              times=[round(w["s"], 2) for w in topic], size=950, color="lilac"),
    ]
    phrase = words[ci + 1:ai + 1]
    if phrase:
        items.insert(6, _item("wordpop", phrase[0]["s"], t_end, anchor="low", y=1330, maxw=3000,
                              words=[_wd(w, font="anton", size=250) for w in phrase]))
    return items, " ".join(norm_up(w["w"]) for w in topic)
