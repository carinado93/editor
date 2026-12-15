"""Auto-planner: proposes the complete effect plan for a new "Give me 1 minute" video.

Two ways, same output:
- Claude (when an API key is saved): gets Carina's rules, the two approved plans as examples, her learned
  feedback rules and the numbered transcript, and answers which words get which effect (never positions).
- Rules only (no key, or Claude failed): pattern rules from her specification. The plan says which way was used.

A plan is a list of rows: {id, w0, w1, t0, t1, spoken, type, variant, text, why, status, alts, items}.
`items` are the timeline entries {type, t0, t1, params} built by `builders` with real word times.
Learning: `history.json` (which effects the earlier videos used → at least 3 "new" ones per video) and
`feedback_rules.json` (what she changed or rejected → respected automatically next time).
"""
from __future__ import annotations

import json
import re
import sys
import time
import traceback
from pathlib import Path

from .. import fsutil
from ..errors import UserError
from ..config import ROOT
from . import builders, effects
from .builders import norm

DATA = ROOT / "daten" / "give-minute"
EXAMPLES = ROOT / "vorlagen" / "give-me-1-minute"
MIN_ROW = 1.2                 # every element stays at least this long
MAX_TYPEWRITER = 3
SPECIAL_ONCE = ("paper_notes", "checklist", "loading", "counter", "pin", "scribble")
NEWABLE = ["paper_notes", "stamp", "loading", "counter", "scribble", "checklist", "pin", "cutaway/book",
           "cutaway/split", "cutaway/letters", "cutaway/stairs", "cutaway/flip", "cutaway/J", "blur_push", "stack_tl",
           "smash", "typewriter_low"]


def kind(row: dict) -> str:
    return f"{row['type']}/{row['variant']}" if row["type"] == "cutaway" else row["type"]


# ---------------------------------------------------------------- learning files

def _read(name: str, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(name: str, data) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    fsutil.write_text(DATA / name, json.dumps(data, ensure_ascii=False, indent=1))


def history() -> list[dict]:
    return _read("history.json", [])


def add_history(sid: str, topic: str, rows: list[dict]) -> None:
    h = [x for x in history() if x.get("sid") != sid]
    h.append({"sid": sid, "date": time.strftime("%Y-%m-%d"), "topic": topic,
              "effects": sorted({kind(r) for r in rows if r["type"] != "hook"})})
    _write("history.json", h[-60:])


def feedback() -> dict:
    fb = _read("feedback_rules.json", {})
    fb.setdefault("rules", [])          # free text + recorded changes
    fb.setdefault("corrections", {})    # word → word ("saying" → "staying")
    return fb


def add_feedback(entry: dict) -> dict:
    fb = feedback()
    entry = {**entry, "date": time.strftime("%Y-%m-%d")}
    fb["rules"].append(entry)
    fb["rules"] = fb["rules"][-200:]
    note = str(entry.get("note", ""))
    m = re.search(r"[\"“']?([\w'’]+)[\"”']?\s+(?:statt|instead of|not)\s+[\"“']?([\w'’]+)", note, re.I)
    if m:                                # "staying statt saying" → show "staying" where the SRT says "saying"
        fb["corrections"][m.group(2).lower()] = m.group(1)
    _write("feedback_rules.json", fb)
    return fb


def learned(fb: dict | None = None) -> dict:
    """What the recorded feedback means for the next plan (the part the rule planner can act on)."""
    fb = fb or feedback()
    deleted: dict[str, int] = {}
    swaps: dict[tuple, int] = {}
    hold = 0.0
    fewer_sounds = False
    for r in fb["rules"]:
        if r.get("action") == "delete" and r.get("from"):
            deleted[r["from"]] = deleted.get(r["from"], 0) + 1
        if r.get("action") == "swap" and r.get("from") and r.get("to"):
            swaps[(r["from"], r["to"])] = swaps.get((r["from"], r["to"]), 0) + 1
        note = str(r.get("note", "")).lower()
        if re.search(r"zu schnell|too fast|too quick|schnell weg|not enough time|nicht lesen", note):
            hold = max(hold, 0.4)
        if re.search(r"(zu viele|too many|weniger|fewer|less).{0,12}(sound|ton|geräusch)", note):
            fewer_sounds = True
    return {"avoid": sorted(k for k, n in deleted.items() if n >= 2),
            "prefer": {a: b for (a, b), n in swaps.items() if n >= 2},
            "extra_hold": hold, "fewer_sounds": fewer_sounds, "corrections": fb["corrections"]}


def correct(words: list[dict], fb: dict | None = None) -> list[dict]:
    """Her learned small corrections on the SRT words ('saying' → 'staying')."""
    corr = (fb or feedback())["corrections"]
    if not corr:
        return words
    out = []
    for w in words:
        c = corr.get(w["w"].lower())
        out.append({**w, "w": c} if c else w)
    return out


# ---------------------------------------------------------------- rows

def _row(words: list[dict], w0: int, w1: int, typ: str, variant: str | None, why: str, alts=None, em=None,
         opts=None) -> dict:
    return {"w0": w0, "w1": w1, "type": typ, "variant": variant or "", "why": why, "em": list(em or []),
            "alts": list(alts or []), "opts": dict(opts or {}), "status": "proposed",
            "spoken": builders.text(words[w0:w1 + 1])}


def own_words(r: dict, words: list[dict]) -> tuple[list[dict], list[int]]:
    """The words a row is built from: the spoken ones, or her own text on their times (+ the emphasised indices)."""
    ws = words[r["w0"]:r["w1"] + 1]
    em = list(r.get("em") or [])
    if not r.get("say"):
        return ws, em
    new, stars = builders.respell(ws, r["say"])
    if r["type"] == "hook" and len(new) != len(ws):       # the hook template needs its word positions
        return ws, em
    if stars is not None:
        em = stars
    elif len(new) != len(ws):
        em = sorted({min(len(new) - 1, round(e * len(new) / max(1, len(ws)))) for e in em})
    return new, em


def timer_start(plan: dict) -> float | None:
    """When the countdown pill starts: her own time, else when the hook sentence ends. None = no countdown."""
    t = plan.get("timer")
    if isinstance(t, dict):
        if t.get("off"):
            return None
        if t.get("t0") is not None:
            return float(t["t0"])
    return plan.get("hook_end")


def set_timer(plan: dict, duration: float, t0: float | None = None, off: bool | None = None, reset: bool = False) -> dict:
    cur = {} if reset else dict(plan.get("timer") or {})
    if t0 is not None:
        cur["t0"] = round(max(0.0, min(float(t0), duration - 1.0)), 2)
        cur["off"] = False
    if off is not None:
        cur["off"] = bool(off)
    plan["timer"] = cur
    return plan


def _pieces(k: int, it: dict) -> list[tuple[str, str, list | None]]:
    """The pieces of one element she can size / place on their own: (id, what it shows, band of the picture)."""
    p = it.get("params") or {}
    if it["type"] == "cutaway" and p.get("variant") == "split":
        def side(rows):
            return " ".join(str(w.get("text", "")) for row in rows or [] for w in row).strip()
        return [(f"i{k}L", side(p.get("left")), [0.0, 0.49]), (f"i{k}R", side(p.get("right")), [0.51, 1.0])]
    return [(f"i{k}", builders.on_screen([it]), None)]


def _split_bands(ps):
    """Pieces + what lies between their bands (the line of the split card), so nothing of the element is lost."""
    if len(ps) == 1:
        return ps
    return [ps[0], ("", "", [ps[0][2][1], ps[1][2][0]]), ps[1]]


def _join(a: dict | None, b: dict | None) -> dict | None:
    if not a or not b:
        return a or b
    return {"scale": round(a["scale"] * b["scale"], 3), "dx": a["dx"] + b["dx"], "dy": a["dy"] + b["dy"]}


def pieces(r: dict) -> list[dict]:
    """For the UI: the pieces of a row with her own size / place (only interesting when there are several)."""
    own = r.get("adj_parts") or {}
    out = []
    for k, it in enumerate(r.get("items") or []):
        if it["type"] in ("punch", "blur_push"):
            continue
        for pid, label, _reg in _pieces(k, it):
            a = clean_adj(own.get(pid))
            out.append({"id": pid, "label": label[:60], "adj": a or {"scale": 1.0, "dx": 0.0, "dy": 0.0}, "own": bool(a)})
    return out


def clean_adj(adj: dict | None) -> dict | None:
    """Her own size / position of a row: scale 0.4–2.5, dx / dy in % of the picture (−60 … 60). None = as designed."""
    if not adj:
        return None
    s = round(min(2.5, max(0.4, float(adj.get("scale") or 1.0))), 2)
    dx = round(min(60.0, max(-60.0, float(adj.get("dx") or 0.0))), 1)
    dy = round(min(60.0, max(-60.0, float(adj.get("dy") or 0.0))), 1)
    return None if (s, dx, dy) == (1.0, 0.0, 0.0) else {"scale": s, "dx": dx, "dy": dy}


def relook(plan: dict, words: list[dict], duration: float, rid: str, scale: float | None = None,
           dx: float | None = None, dy: float | None = None, reset: bool = False, piece: str = "") -> dict:
    """Bigger / smaller and where it sits – for one row."""
    r = next((r for r in plan["rows"] if r["id"] == rid), None)
    if r is None:
        raise UserError("This row does not exist (any more).")
    if reset and not piece:
        r.pop("adj_parts", None)
    parts = dict(r.get("adj_parts") or {})
    cur = {} if reset else dict((parts.get(piece) if piece else r.get("adj")) or {})
    for k, v in (("scale", scale), ("dx", dx), ("dy", dy)):
        if v is not None:
            cur[k] = float(v)
    adj = clean_adj(cur)
    if piece:
        if adj:
            parts[piece] = adj
        else:
            parts.pop(piece, None)
        r["adj_parts"] = parts
    elif adj:
        r["adj"] = adj
    else:
        r.pop("adj", None)
    plan["rows"] = finish(plan["rows"], words, duration, builders.find_hook(words))
    return plan


def retext(plan: dict, words: list[dict], duration: float, rid: str, say: str) -> dict:
    """Her own text for a row (empty or unchanged = the spoken words again). *word* = the big word."""
    r = next((r for r in plan["rows"] if r["id"] == rid), None)
    if r is None:
        raise UserError("This row does not exist (any more).")
    ws = words[r["w0"]:r["w1"] + 1]
    say = " ".join((say or "").split())[:400]
    if not say.replace("*", "").strip() or say == builders.starred(ws, r.get("em")) or say == builders.text(ws):
        r.pop("say", None)
    else:
        if r["type"] == "hook" and len(builders.respell(ws, say)[0]) != len(ws):
            raise UserError(f"The hook template needs the same number of words as you say ({len(ws)}). "
                            "You can change the spelling of each word, not add or remove words.")
        r["say"] = say
    plan["rows"] = finish(plan["rows"], words, duration, builders.find_hook(words))
    return plan


def finish(rows: list[dict], words: list[dict], duration: float, hook: dict | None, extra_hold: float = 0.0) -> list[dict]:
    """Give every row its times and build its timeline entries. A row stays until the next one starts."""
    rows = sorted(rows, key=lambda r: r["w0"])
    n_giant = 0
    def start(r) -> float:                     # when the row's first word is spoken (+ her own shift, if any)
        return max(0.0, words[r["w0"]]["s"] + float(r.get("dt") or 0.0))
    for i, r in enumerate(rows):
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        r["id"] = r.get("id") or f"r{i:02d}_{r['w0']}"
        dt = float(r.get("dt") or 0.0)
        # the first row starts with the video (frame 0 already has text) – unless she moved its start herself
        r["t0"] = round(0.0 if i == 0 and not dt else min(start(r), duration - 0.3), 2)
        # stop: the row stays until the next one starts (her readability rule), never shorter than its words + a moment
        r["t1"] = round(start(nxt) if nxt else duration + 0.05, 2)
        if dt > 0 and nxt:                     # moved later by her: it still shows all of its words
            r["t1"] = round(min(duration + 0.05, max(r["t1"], words[r["w1"]]["e"] + dt + 0.3)), 2)
        if r["t1"] < r["t0"] + 0.3:            # she moved this row behind the start of the next one
            r["t1"] = round(min(duration + 0.05, r["t0"] + max(MIN_ROW, words[r["w1"]]["e"] - words[r["w0"]]["s"] + 0.4)), 2)
        if r.get("end") is not None:           # her own stop time (the hook too)
            r["t1"] = round(min(duration + 0.05, max(float(r["end"]), r["t0"] + 0.3)), 2)
        ws, em = own_words(r, words)
        r["say_default"] = builders.starred(words[r["w0"]:r["w1"] + 1], r.get("em"))
        if dt:                                 # moved by her: every word keeps its distance to the row's start
            ws = [{**w, "s": max(0.0, w["s"] + dt), "e": max(0.05, w["e"] + dt)} for w in ws]
        if r["type"] == "hook":
            hw = words[:r["w0"]] + ws + words[r["w1"] + 1:]      # her own spelling + her own shift, if any
            r["items"], topic = builders.hook_items(hw, hook, r["t1"])
            if dt or r.get("end") is not None:  # her own times: nothing of the hook outside of them
                kept = []
                for it in r["items"]:
                    it["t0"] = round(max(it["t0"], r["t0"]), 2)
                    it["t1"] = round(min(it["t1"], r["t1"]), 2)
                    if it["t1"] > it["t0"] + 0.05:
                        kept.append(it)
                r["items"] = kept
            r["text"] = "give me one · MINUTE · and I will · CHANGE · … · " + topic
        else:
            opts = dict(r.get("opts") or {})
            if r["type"] == "giant_behind":
                opts.setdefault("color", "lilac" if n_giant % 2 == 0 else "brown")
                n_giant += 1
            r["items"] = builders.build(r["type"], r["variant"], ws, r["t1"], em, opts)
            if r.get("punch"):
                r["items"].append({"type": "punch", "t0": r["t0"], "t1": r["t1"], "params": {"zoom": r["punch"]}})
            r["text"] = builders.on_screen(r["items"])
        adj = clean_adj(r.get("adj"))
        own = r.get("adj_parts") or {}
        for k, it in enumerate(r["items"]):
            it["row"] = r["id"]
            if it["type"] in ("punch", "blur_push"):
                continue
            ps = _pieces(k, it)
            if any(own.get(pid) for pid, _l, _r in ps):       # her own size / place per piece, on top of the row's
                it["adj"] = [{**(_join(adj, clean_adj(own.get(pid))) or {"scale": 1.0, "dx": 0.0, "dy": 0.0}),
                              **({"region": reg} if reg else {})} for pid, _l, reg in _split_bands(ps)]
            elif adj:
                it["adj"] = adj
            it["t1"] = round(min(max(it["t1"], it["t0"] + 0.2), duration + 0.05), 2)
    for r, problems in zip(rows, verify(rows, words, duration)):
        r["flags"] = problems
    return rows


# ---------------------------------------------------------------- do the rows fit the spoken words?

def _tok(s: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z0-9' ]+", " ", str(s).lower().replace("’", "'")).split() if t]


def _same(a: str, b: str) -> bool:
    """'years' on screen for the spoken 'year', '10' for 'ten' is not checked – only clearly different words count."""
    a, b = a.strip("'"), b.strip("'")
    return a == b or (len(a) >= 3 and len(b) >= 3 and (a.startswith(b) or b.startswith(a)))


def verify(rows: list[dict], words: list[dict], duration: float) -> list[list[str]]:
    """For every row: what does not fit the speech (empty list = fine).
    - words on screen that are not spoken in the row's sentence,
    - a text that appears clearly before its word is spoken, or long after,
    - a row whose pictures lie outside its start/stop time, or that is visible too briefly to read.
    Times are compared on the cut time line; a shift she made herself (`dt`) is respected."""
    out: list[list[str]] = []
    live = [r for r in rows if r.get("status") != "deleted"]
    for r in rows:
        probs: list[str] = []
        if r["type"] == "hook" or r.get("status") == "deleted" or not r.get("items"):
            out.append(probs)
            continue
        dt = float(r.get("dt") or 0.0)
        ws = own_words(r, words)[0]            # her own text counts as "spoken" here: it is her decision
        spoken = [(t, w["s"] + dt) for w in ws for t in _tok(w["w"])]
        foreign, early, late = [], [], []
        for part in builders.screen_parts(r["items"]):
            toks = [t for t in _tok(part["text"]) if not t.isdigit()]
            if not toks:
                continue
            hits = [s for t, s in spoken if _same(t, toks[0])]
            miss = [t for t in toks if not any(_same(t, sp) for sp, _s in spoken)]
            if miss:
                foreign += miss
                continue
            if hits:
                drift = min((part["t"] - s for s in hits), key=abs)
                if drift < -0.25:
                    early.append(part["text"])
                elif drift > 1.5:
                    late.append(part["text"])
        if foreign:
            probs.append("Shows words that are not spoken in this sentence: " + ", ".join(dict.fromkeys(foreign)))
        if early:
            probs.append("Appears before it is spoken: " + ", ".join(dict.fromkeys(early)))
        if late:
            probs.append("Appears long after it is spoken: " + ", ".join(dict.fromkeys(late)))
        if any(it["t0"] < r["t0"] - 0.06 or it["t0"] > r["t1"] for it in r["items"] if it["type"] != "punch"):
            probs.append("Some of its words fall outside its start and stop time – set a later stop, or snap to the words")
        if r["t1"] - r["t0"] < 0.8:
            probs.append(f"Visible for only {r['t1'] - r['t0']:.1f} s – hard to read")
        nxt = next((x for x in live if x["w0"] > r["w0"]), None)
        if nxt and r["t1"] > nxt["t0"] + 0.06 and "cutaway" not in (r["type"], nxt["type"]):
            probs.append("Still visible when the next row starts – check that the texts do not collide")
        if abs(dt) > 0.01:
            probs.append(f"Moved by you: starts {abs(dt):.1f} s {'after' if dt > 0 else 'before'} the words are spoken")
        out.append(probs)
    return out


def reanchor(plan: dict, words: list[dict], duration: float) -> list[str]:
    """Check a plan against the transcript and repair what drifted: every row gets its start and its word times
    from the spoken words again (her own shifts stay). Returns the ids of the rows that had to be corrected."""
    before = {r.get("id"): (r.get("t0"), json.dumps(r.get("items"), sort_keys=True)) for r in plan["rows"]}
    plan["rows"] = finish(plan["rows"], words, duration, builders.find_hook(words))
    return [r["id"] for r in plan["rows"] if r["id"] in before and before[r["id"]][0] is not None
            and (abs(before[r["id"]][0] - r["t0"]) > 0.03 or before[r["id"]][1] != json.dumps(r["items"], sort_keys=True))]


def retime(plan: dict, words: list[dict], duration: float, rid: str, start: float | None = None,
           end: float | None = None, snap: bool = False) -> dict:
    """Her own start / stop for a row. Moving the start moves all its words with it (they keep their rhythm);
    `snap` puts the row back on the spoken words and gives the stop time back to the rule."""
    r = next((r for r in plan["rows"] if r["id"] == rid), None)
    if r is None:
        raise UserError("This row does not exist (any more).")
    if snap:
        r.pop("dt", None)
        r.pop("end", None)
    spoken = words[r["w0"]]["s"]
    if start is not None:
        start = max(0.0, min(float(start), duration - 0.3))
        r["dt"] = round(start - spoken, 2)
        if abs(r["dt"]) < 0.02:
            r.pop("dt")
    if end is not None:
        t0 = spoken + float(r.get("dt") or 0.0)
        r["end"] = round(max(t0 + 0.3, min(float(end), duration + 0.05)), 2)
    plan["rows"] = finish(plan["rows"], words, duration, builders.find_hook(words))
    return plan


def timeline(rows: list[dict], duration: float, hook_end: float | None) -> list[dict]:
    """Flatten the rows that are not deleted + the timer (starts when the hook sentence ends, 0 at the end)."""
    tl = [it for r in rows if r.get("status") != "deleted" for it in r.get("items", [])]
    if hook_end is not None:
        tl.append({"type": "timer", "t0": round(hook_end, 2), "t1": round(duration + 0.05, 2), "params": {}})
    return sorted(tl, key=lambda it: (it["t0"], it["t1"]))


# ---------------------------------------------------------------- rules

RULES: list[tuple[str, str, str | None, str]] = [
    # (regex on the lower-case text, type, variant, why)
    (r"\b(book|chapter|page)\b", "cutaway", "book", "Book / chapter metaphor → book page that turns"),
    (r"\bwindow\b", "blur_push", None, "Window metaphor → blur push towards the window"),
    (r"\b(\w+) is (easy|hard|simple|safe)\b.*\b(takes|needs|is)\b", "cutaway", "split", "Two sides compared → split screen"),
    (r"\b(isn't|is not|wasn't|aren't)\b.+", "cutaway", "flip", "Contrast / reframe (\"X isn't Y\") → flip cutaway"),
    (r"\b(lying|liar|lie to|you think you|wrong|didn't fail|did not fail|failed)\b", "stamp", None, "False belief / inner voice → stamp"),
    (r"\b\d+\s*(%|percent|years?|months?|days?|weeks?|hours?|times)\b|\b(ten|twenty|thirty|five|three) (years?|months?|days?)\b", "counter", None, "Number / period of time → counter"),
    (r"\bzero\b|\b\d{1,3}\b", "giant_behind", "number", "Number → giant number behind you"),
    (r"\b(evolving|growing|healing|becoming|learning|changing|improving|takes time|progress)\b", "loading", None, "Process / development → loading bar"),
    (r"\b(i|you) (knew|know|learned|learnt) how to\b|\bhow to\b.*\bhow to\b", "checklist", None, "Skills / proof → checklist with ticks"),
    (r"\b(from scratch|lose|lost|waste|wasted|throw away|give up|gave up)\b", "scribble", None, "Something is discarded → scribble out"),
    (r"\b(new here|right here|i am here|i'm here|you are here|you're here)\b", "pin", None, "Place / \"here\" → location pin"),
    (r"\b(never|always|stop|anyway|enough|louder)\b", "smash", None, "Loud, emotional word → smash"),
]


def classify(ws: list[dict]) -> list[tuple[str, str | None, str]]:
    """All effects whose rule fits this piece of text, best first, followed by sensible defaults."""
    txt = " " + builders.text(ws).lower().replace("’", "'") + " "
    out: list[tuple[str, str | None, str]] = []
    n, pos = builders.repeated_start(ws)
    if len(pos) >= 3:
        out.append(("cutaway", "stairs", "Repetition with the same start (escalation) → stairs"))
        out.append(("stack_tl", None, "List → stack top left"))
    verbs = len(re.findall(r"\b(quit|ended|moved|left|lost|sold|closed|stopped|started|changed)\b", txt))
    if verbs >= 3 or (verbs >= 2 and len(ws) <= 8):
        out.append(("paper_notes", None, "List of 3 things → paper notes"))
        out.append(("stack_tl", None, "List → stack top left"))
    for rx, typ, var, why in RULES:
        if re.search(rx, txt):
            out.append((typ, var, why))
    if len(ws) >= 7:
        out += [("typewriter_low", None, "Long, calm sentence → typewriter line"),
                ("wordpop", "left_right", "Calm sentence → word pops next to your head"),
                ("blur_push", None, "A sentence to feel → blur push")]
    elif len(ws) >= 4:
        out += [("wordpop", "left_right", "Short sentence → word pops next to your head"),
                ("cutaway", "J", "One punchy claim → cutaway card"),
                ("giant_behind", "full", "Strongest word of the sentence → giant word behind you")]
    else:
        out += [("smash", None, "Very short, strong line → smash"),
                ("giant_behind", "full", "Strongest word → giant word behind you"),
                ("cutaway", "J", "One punchy claim → cutaway card")]
    seen, res = set(), []
    for c in out:
        if c[:2] not in seen:
            seen.add(c[:2])
            res.append(c)
    return res


def chunks(words: list[dict], start: int) -> list[tuple[int, int]]:
    """Pieces of text that get one idea each: the SRT entries after the hook; entries that continue the same
    repeated start ('before you … before you …') are joined; pieces shorter than 1.2 s join a neighbour."""
    out: list[list[int]] = []
    for i in range(start, len(words)):
        if out and words[i]["seg"] == words[out[-1][1]]["seg"]:
            out[-1][1] = i
        else:
            out.append([i, i])
    merged: list[list[int]] = []
    for c in out:
        if merged:
            a = merged[-1]
            pa = [norm(w["w"]) for w in words[a[0]:a[0] + 2]]
            pc = [norm(w["w"]) for w in words[c[0]:c[0] + 2]]
            short = words[c[1]]["e"] - words[c[0]]["s"] < MIN_ROW or words[a[1]]["e"] - words[a[0]]["s"] < MIN_ROW
            if (pa == pc and len(pa) == 2 and words[c[1]]["e"] - words[a[0]]["s"] < 9) or \
                    (short and words[c[1]]["e"] - words[a[0]]["s"] < 6):
                a[1] = c[1]
                continue
        merged.append(list(c))
    return [(a, b) for a, b in merged]


def plan_rules(words: list[dict], duration: float, hist: list[dict] | None = None, fb: dict | None = None) -> dict:
    """The rule-based plan (works without any AI)."""
    lrn = learned(fb)
    hook = builders.find_hook(words)
    rows: list[dict] = []
    notes: list[str] = []
    start = 0
    if hook:
        rows.append(_row(words, 0, hook["end"], "hook", "", "Hook → always the fixed hook template of the series"))
        start = hook["end"] + 1
    else:
        notes.append("The hook sentence (\"give me one minute and I will change … about …\") was not recognised – "
                     "the first sentence is treated like the rest.")
    used: dict[str, int] = {}
    cks = chunks(words, start)
    for ci, (a, b) in enumerate(cks):
        ws = words[a:b + 1]
        cands = [c for c in classify(ws) if (c[0] if c[0] != "cutaway" else f"cutaway/{c[1]}") not in lrn["avoid"]] \
            or [("wordpop", "left_right", "Word pops")]
        last = ci == len(cks) - 1
        if last:                                           # closing sentence
            cands = [("giant_behind", "full", "Closing sentence → giant word behind you + elegant italic line")] + cands

        def ok(c) -> bool:
            k = c[0] if c[0] != "cutaway" else f"cutaway/{c[1]}"
            prev = [kind(r) for r in rows[-2:]]
            if len(prev) == 2 and prev[0] == prev[1] == k:
                return False                               # never the same effect more than twice in a row
            if rows and rows[-1]["type"] == c[0] and c[0] in ("cutaway", "blur_push", "giant_behind", "smash",
                                                              "typewriter_low", "stamp"):
                return False                               # every section different
            if c[0] == "typewriter_low" and used.get("typewriter_low", 0) >= MAX_TYPEWRITER:
                return False
            if c[0] in SPECIAL_ONCE and used.get(c[0], 0) >= 1:
                return False
            if c[0] == "smash" and used.get("smash", 0) >= 3:
                return False
            if c[:2] == ("giant_behind", "number") and used.get("number", 0) >= 1:
                return False
            if c[0] == "blur_push" and used.get("blur_push", 0) >= 2:
                return False
            if c[0] == "cutaway" and used.get("cutaway", 0) >= max(4, round(5 * duration / 60)):
                return False
            if c[0] == "cutaway" and c[1] != "J" and used.get(k, 0) >= 1:
                return False
            return True
        good = [c for c in cands if ok(c)] or [("wordpop", "left_right" if ci % 2 else "low", "Word pops")]
        pick = good[0]
        pk = pick[0] if pick[0] != "cutaway" else f"cutaway/{pick[1]}"
        if pk in lrn["prefer"]:                            # she swapped this effect for another one twice or more
            t2 = lrn["prefer"][pk].split("/")
            pick = (t2[0], t2[1] if len(t2) > 1 else None, f"You usually swap {pk} for {lrn['prefer'][pk]}")
        alts = [{"type": c[0], "variant": c[1] or "", "why": c[2]} for c in cands if c[:2] != pick[:2]][:3]
        rows.append(_row(words, a, b, pick[0], pick[1], pick[2], alts))
        used[pick[0]] = used.get(pick[0], 0) + 1
        used[pk] = used.get(pk, 0) + (0 if pk == pick[0] else 1)
        if pick[:2] == ("giant_behind", "number"):
            used["number"] = 1
    _balance(rows, words, duration, notes)
    _novelty(rows, hist if hist is not None else history(), notes)
    _punches(rows, words)
    rows = finish(rows, words, duration, hook, lrn["extra_hold"])
    return {"rows": rows, "source": "rules", "notes": notes, "topic": _topic(rows, words, hook),
            "hook_end": round(words[hook["end"]]["e"], 2) if hook else None}


def _topic(rows, words, hook) -> str:
    if hook:
        return " ".join(builders.norm_up(w["w"]) for w in words[hook["about"] + 1:hook["end"] + 1])
    return ""


def _free(r: dict) -> bool:
    return r["type"] in ("wordpop", "typewriter_low") and r.get("status") != "accepted"


def _balance(rows: list[dict], words: list[dict], duration: float, notes: list[str]) -> None:
    """4–5 cutaways per minute, 1–2 blur pushes, a giant word about every 12 s."""
    body = [r for r in rows if r["type"] != "hook"]
    want_cut = max(1, round(4 * duration / 60))
    have = sum(r["type"] == "cutaway" for r in body)
    cand = [i for i, r in enumerate(body) if _free(r) and 2 <= r["w1"] - r["w0"] + 1 <= 8
            and not (i and body[i - 1]["type"] == "cutaway") and not (i + 1 < len(body) and body[i + 1]["type"] == "cutaway")]
    step = max(1, len(cand) // max(1, want_cut - have)) if cand else 1
    for i in cand[::step]:
        if have >= want_cut:
            break
        body[i].update(type="cutaway", variant="J", why="One punchy claim → cutaway card (4–5 cutaways per minute)")
        have += 1
    if not any(r["type"] == "blur_push" for r in body):
        mid = [r for r in body[len(body) // 3:] if _free(r) and r["w1"] - r["w0"] + 1 >= 5]
        if mid:
            mid[0].update(type="blur_push", variant="", why="A sentence to feel → blur push (1–2 per video)")
    last_giant = 0.0
    for i, r in enumerate(body):
        t = words[r["w0"]]["s"]
        if r["type"] == "giant_behind":
            last_giant = t
        elif t - last_giant > 14 and _free(r) and not (i and body[i - 1]["type"] == "giant_behind"):
            r.update(type="giant_behind", variant="full", why="Strongest word of the sentence → giant word behind you")
            last_giant = t


def _novelty(rows: list[dict], hist: list[dict], notes: list[str]) -> None:
    """At least 3 elements that the last video did not have, so the series does not get boring."""
    if not hist:
        return
    last = set(hist[-1].get("effects", []))
    mine = {kind(r) for r in rows if r["type"] != "hook"}
    new = [k for k in mine if k not in last and k in NEWABLE]
    pool = [k for k in NEWABLE if k not in last and k not in mine]
    for r in rows:
        if len(new) >= 3 or not pool:
            break
        if not _free(r):
            continue
        alt = next((a for a in r["alts"] if (a["type"] if a["type"] != "cutaway" else f"cutaway/{a['variant']}") in pool), None)
        k = (alt["type"] if alt["type"] != "cutaway" else f"cutaway/{alt['variant']}") if alt else \
            next((p for p in pool if p in ("stack_tl", "smash", "cutaway/J", "cutaway/letters", "blur_push")), None)
        if not k:
            continue
        t = k.split("/")
        r.update(type=t[0], variant=t[1] if len(t) > 1 else "",
                 why=(alt["why"] if alt else effects.TYPES[t[0]][1]) + " (new compared with your last video)")
        new.append(k)
        pool.remove(k)
    if len(new) < 3:
        notes.append(f"Only {len(new)} element(s) are new compared with your last video ({hist[-1].get('topic', '')}). "
                     "Swap a row if you want more variety.")


def _punches(rows: list[dict], words: list[dict]) -> None:
    """A punch-in on a sentence start with weight, every 6–10 s (never on giant words, cutaways, blur pushes)."""
    last = 0.0
    zooms = [1.08, 1.12, 1.10, 1.14]
    n = 0
    for r in rows:
        r.pop("punch", None)
        t = words[r["w0"]]["s"]
        if r["type"] in ("wordpop", "typewriter_low", "stack_tl", "checklist", "scribble") and t - last >= 6.0 \
                and r["type"] != "hook":
            r["punch"] = zooms[n % len(zooms)]
            n += 1
            last = t


# ---------------------------------------------------------------- checks (mix & tempo, readability first)

def check(rows: list[dict], duration: float, hist: list[dict] | None = None) -> list[str]:
    live = [r for r in rows if r.get("status") != "deleted"]
    body = [r for r in live if r["type"] != "hook"]
    out: list[str] = []
    for a, b, c in zip(body, body[1:], body[2:]):
        if kind(a) == kind(b) == kind(c):
            out.append(f"The effect \"{effects.TYPES[a['type']][1]}\" comes three times in a row (from {a['t0']:.0f} s).")
            break
    tw = sum(r["type"] == "typewriter_low" for r in body)
    if tw > 4:
        out.append(f"{tw} typewriter lines – your rule is at most 3–4 per video.")
    cuts = sum(r["type"] == "cutaway" for r in body) * 60 / max(1.0, duration)
    if cuts > 5.6:
        out.append(f"{cuts:.0f} cutaways per minute – your rule is 4–5.")
    bp = sum(r["type"] == "blur_push" for r in body)
    if bp > 2:
        out.append(f"{bp} blur pushes – your rule is 1–2.")
    for r in body:
        if r["t1"] - r["t0"] < MIN_ROW - 0.05:
            out.append(f"\"{r['spoken'][:30]}\" is visible for only {r['t1'] - r['t0']:.1f} s (at least 1.2 s).")
    gaps = [b["t0"] - a["t0"] for a, b in zip(live, live[1:])]
    if gaps and max(gaps) > 7.5:
        out.append(f"One section runs {max(gaps):.0f} s without anything new (aim: every 3–5 s).")
    hist = history() if hist is None else hist
    if hist:
        last = set(hist[-1].get("effects", []))
        new = {kind(r) for r in body} - last
        if len(new) < 3:
            out.append(f"Only {len(new)} element(s) that your last video did not have (aim: at least 3).")
    if not any(r["type"] == "hook" for r in live):
        out.append("No hook template (the hook sentence was not recognised or the row was deleted).")
    return out


def table(rows: list[dict]) -> list[dict]:
    """Time | spoken words | effect | text on screen | why – what the UI shows."""
    out = []
    for r in rows:
        label = "Hook template" if r["type"] == "hook" else effects.TYPES[r["type"]][1]
        if r["type"] == "cutaway":
            label += f" · {r['variant']}"
        elif r.get("variant") and r["type"] in ("wordpop", "giant_behind"):
            label += f" · {r['variant'].replace('_', ' + ')}"
        out.append({"id": r["id"], "t0": r["t0"], "t1": r["t1"], "spoken": r["spoken"], "type": r["type"],
                    "adj": clean_adj(r.get("adj")) or {"scale": 1.0, "dx": 0.0, "dy": 0.0}, "own_look": bool(clean_adj(r.get("adj")) or r.get("adj_parts")),
                    "pieces": pieces(r),
                    "say": r.get("say") or r.get("say_default") or r["spoken"], "own_text": bool(r.get("say")),
                    "variant": r["variant"], "effect": label + (" + punch-in" if r.get("punch") else ""),
                    "text": r.get("text", ""), "why": r["why"], "status": r.get("status", "proposed"),
                    "screen": builders.screen_parts(r.get("items") or []) if r["type"] != "hook" else [],
                    "flags": list(r.get("flags") or []), "moved": bool(r.get("dt")), "end_set": r.get("end") is not None,
                    "alts": [{**a, "label": effects.TYPES[a["type"]][1] + (f" · {a['variant']}" if a.get("variant") else "")}
                             for a in r.get("alts", [])]})
    return out


# ---------------------------------------------------------------- her changes to a row

def swap(plan: dict, words: list[dict], duration: float, rid: str, typ: str, variant: str = "") -> dict:
    hook = builders.find_hook(words)
    for r in plan["rows"]:
        if r["id"] == rid and r["type"] != "hook" and (typ in builders.BUILDERS or typ == "cutaway"):
            old = {"type": r["type"], "variant": r["variant"], "why": r["why"]}
            r["alts"] = [a for a in r["alts"] if (a["type"], a.get("variant", "")) != (typ, variant)] + [old]
            r.update(type=typ, variant=variant, status="accepted", why="Your choice")
    plan["rows"] = finish(plan["rows"], words, duration, hook)
    return plan


def set_status(plan: dict, rid: str, status: str) -> dict:
    for r in plan["rows"]:
        if r["id"] == rid:
            r["status"] = status
    return plan


# ---------------------------------------------------------------- Claude

def _load_example(name: str) -> dict | None:
    try:
        return json.loads((EXAMPLES / f"beispiel_plan_{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def numbered(words: list[dict]) -> str:
    out, seg = [], None
    for i, w in enumerate(words):
        if w["seg"] != seg:
            seg = w["seg"]
            out.append(f"\n({w['s']:.1f}s)")
        out.append(f"[{i}]{w['w']}")
    return " ".join(out).strip()


SCHEMA = {
    "type": "object",
    "properties": {"rows": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "w0": {"type": "integer"}, "w1": {"type": "integer"},
            "type": {"type": "string", "enum": [k for k in effects.TYPES if k not in ("timer", "punch")]},
            "variant": {"type": "string"},
            "emphasis": {"type": "array", "items": {"type": "integer"}},
            "why": {"type": "string"},
            "alts": {"type": "array", "items": {"type": "object", "properties": {
                "type": {"type": "string"}, "variant": {"type": "string"}, "why": {"type": "string"}},
                "required": ["type", "variant", "why"], "additionalProperties": False}},
        },
        "required": ["w0", "w1", "type", "variant", "emphasis", "why", "alts"], "additionalProperties": False}}},
    "required": ["rows"], "additionalProperties": False,
}

RULES_TEXT = """Rules which sentence gets which effect:
- Topic word / key term of the video and the strongest word of a sentence → giant_behind.
- List of 3+ things → paper_notes, stack_tl, or cutaway/stairs (escalation / repetition with the same start → stairs).
- Contrast / reframe ("X isn't Y, it's Z", "not … but …", "I wasn't new, I was new here") → cutaway/flip, or scribble / strike → new word.
- Comparison of two sides ("staying is easy, leaving takes guts") → cutaway/split.
- False belief / inner voice ("that voice is lying", "you think you failed") → stamp.
- Number / period of time ("10 years", "zero", "91 %") → counter or giant_behind/number.
- Process / development ("evolving", "growing", "healing takes time") → loading.
- Metaphor (book/chapter, window, path, stairs …) → the matching picture (cutaway/book, blur_push towards the window, cutaway/stairs). If there is a metaphor in the text: always show it.
- Skills / proof ("I knew how to …") → checklist.
- Something is discarded ("from scratch", "lose years") → scribble.
- Place / "here" → pin.
- Loud, emotional moment (one stressed word, exclamation) → smash.
- Long, calm explaining sentences → typewriter_low (at most 3–4 per video) or wordpop.
- Closing sentence → giant_behind + the rest as an elegant italic line.
- 4–5 cutaways per minute, 1–2 blur pushes.
Mix and tempo: never the same effect more than twice in a row, every section different, something new about every
3–5 s, every row visible for at least 1.2 s, one idea per sentence, not too much at once. Readability always wins.
Only her spoken words appear on screen. Prevention only – no healing promises, no diagnoses."""


def build_prompt(words: list[dict], hook: dict | None, hist: list[dict], fb: dict) -> str:
    menu = "\n".join(f"- {k}: {v}" for k, v in effects.DESCRIBE.items() if k not in ("timer", "punch"))
    ex = []
    for name in ("anxiety", "starting_over"):
        e = _load_example(name)
        if e:
            ex.append(f"### Approved example: {e['title']}\nTranscript:\n{e['transcript']}\nApproved plan:\n"
                      + json.dumps({"rows": e["rows"]}, ensure_ascii=False))
    last = hist[-1] if hist else None
    rules = [r.get("note") or f"{r.get('action')}: {r.get('from', '')} → {r.get('to', '')} at \"{r.get('spoken', '')[:40]}\""
             for r in fb["rules"][-30:]]
    start = hook["end"] + 1 if hook else 0
    return f"""You plan the effects for a 1-minute motivation video of Carina Dorca (series "Give me 1 minute",
Dan-Martell style in her colours). She has approved two videos; every new plan should look like those.

Effects you can use:
{menu}

{RULES_TEXT}

{chr(10).join(ex)}

Her feedback so far (respect it):
{chr(10).join('- ' + str(r) for r in rules) or '- (none yet)'}

Effects in her last video ({last['topic'] if last else 'none'}): {', '.join(last['effects']) if last else '–'}.
Use at least 3 elements that were NOT in the last video.

New video. Every word has its number in square brackets:
{numbered(words)}

The hook (words 0–{start - 1}) is done by the fixed hook template – do not plan it. Plan words {start}–{len(words) - 1}
completely, in order, without gaps and without overlaps: rows of w0…w1 (inclusive). For each row: type, variant
(for cutaway: flip, stairs, J, letters, split or book; for wordpop: left_right, left, right or low; for giant_behind:
full, bottom or number; otherwise ""), emphasis = numbers of the 1–3 words that carry the row (they become the giant
word / smash word / lilac word), why = one short English sentence for Carina, and for the 5–8 most important rows
2–3 alternative ideas in alts (others: empty list). Answer only in the JSON format."""


def parse_llm(data: dict, words: list[dict], start: int, close: bool = True) -> list[dict]:
    """Make Claude's answer safe: valid types, spans inside the text, no overlaps, gaps filled with word pops."""
    rows: list[dict] = []
    pos = start
    for it in sorted([r for r in data.get("rows", []) if isinstance(r, dict)], key=lambda r: r.get("w0", 0)):
        try:
            a, b = int(it["w0"]), int(it["w1"])
        except (KeyError, TypeError, ValueError):
            continue
        a, b = max(a, pos), min(b, len(words) - 1)
        if b < a or it.get("type") not in effects.TYPES or it["type"] in ("timer", "punch"):
            continue
        if a > pos:                                    # a gap: these words still get shown
            rows.append(_row(words, pos, a - 1, "wordpop", "left_right", "Word pops (filled in automatically)"))
        var = str(it.get("variant") or "")
        if it["type"] == "cutaway" and var not in effects.CUTAWAY_VARIANTS:
            var = "J"
        if it["type"] != "cutaway" and var not in builders.VARIANTS.get(it["type"], [""]):
            var = ""
        em = [int(e) - a for e in it.get("emphasis") or [] if isinstance(e, int) and a <= e <= b]
        alts = [{"type": x["type"], "variant": str(x.get("variant") or ""), "why": str(x.get("why", ""))[:160]}
                for x in it.get("alts") or [] if isinstance(x, dict) and x.get("type") in effects.TYPES
                and x["type"] not in ("timer", "punch")][:3]
        rows.append(_row(words, a, b, it["type"], var, str(it.get("why", ""))[:200], alts, em))
        pos = b + 1
    if pos < len(words) and close:
        rows.append(_row(words, pos, len(words) - 1, "giant_behind", "full", "Closing sentence (filled in automatically)"))
    # rows that would be visible for less than 1.2 s join the row before
    out: list[dict] = []
    for r in rows:
        dur = words[r["w1"]]["e"] - words[r["w0"]]["s"]
        if out and dur < MIN_ROW * 0.7 and r["type"] in ("wordpop", "typewriter_low"):
            out[-1]["w1"] = r["w1"]
            out[-1]["spoken"] = builders.text(words[out[-1]["w0"]:r["w1"] + 1])
        else:
            out.append(r)
    return out


RETRY_WAIT = 2.0                     # seconds before the one retry
NO_RETRY = {"no_key", "auth", "permission", "billing", "model", "bad_request", "refusal"}   # asking again cannot help


def read_answer(ans) -> tuple[dict | None, bool]:
    """Claude's answer → ({"rows": […]}, cut_off). Accepts the parsed dict, the raw text, or ask_raw's
    {"text", "stop_reason"}. Repairs what can be repaired: code fences, text around the JSON, and an answer that
    was cut off in the middle (every complete row before the cut is kept)."""
    cut = False
    if isinstance(ans, dict) and isinstance(ans.get("rows"), list):
        return ans, False
    if isinstance(ans, dict) and "text" in ans:
        cut = ans.get("stop_reason") == "max_tokens"
        ans = ans.get("text")
    if not isinstance(ans, str) or not ans.strip():
        return None, cut
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", ans.strip())
    for cand in (text, (re.search(r"\{.*\}", text, re.S) or [None])[0]):
        if not cand:
            continue
        try:
            data = json.loads(cand)
        except ValueError:
            continue
        if isinstance(data, list):
            data = {"rows": data}
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            return data, cut
    # cut off or broken somewhere: collect every complete {...} object of the rows list
    i = text.find("[", max(0, text.find('"rows"')))
    rows, depth, start, in_str, esc = [], 0, None, False, False
    for k in range(max(0, i), len(text)):
        ch = text[k]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = k
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    obj = json.loads(text[start:k + 1])
                    if isinstance(obj, dict) and "w0" in obj:
                        rows.append(obj)
                except ValueError:
                    pass
                start = None
    return ({"rows": rows}, True) if rows else (None, cut)


def _fill_tail(rows: list[dict], words: list[dict], duration: float, hist, fb) -> int:
    """Rows that Claude did not deliver (cut-off answer, unusable rows at the end) come from the built-in rules –
    row by row, instead of throwing Claude's whole plan away. Returns how many rows were added."""
    pos = rows[-1]["w1"] + 1 if rows else 0
    if pos >= len(words):
        return 0
    extra = [r for r in plan_rules(words, duration, hist, fb)["rows"] if r["type"] != "hook" and r["w0"] >= pos]
    n = 0
    for r in extra:
        if r["w0"] > pos:
            rows.append(_row(words, pos, r["w0"] - 1, "wordpop", "left_right", "Word pops (filled in automatically)"))
            n += 1
        r = {**r, "why": r["why"] + " (built-in rule – Claude's answer ended before this row)"}
        r.pop("items", None)
        rows.append(r)
        pos = r["w1"] + 1
        n += 1
    if pos < len(words):
        rows.append(_row(words, pos, len(words) - 1, "giant_behind", "full", "Closing sentence (filled in automatically)"))
        n += 1
    return n


def _ask_claude(words, duration, hook, hist, fb, ask) -> tuple[list[dict] | None, dict]:
    """Ask Claude (once more if the first try fails in a way that can pass). Returns (rows or None, what happened).
    Every failure is printed in full on the server console and gets a plain reason for the banner."""
    from .. import claude
    info = {"asked": True, "ok": False, "code": "", "reason": "", "attempts": 0, "filled": 0, "model": claude.MODEL}
    if ask is None:
        if not claude.available():
            info.update(asked=False, code="no_key", reason="No Claude key is saved on this PC. You can add one under Settings.")
            return None, info
        call = lambda prompt, n: claude.ask_raw(prompt, SCHEMA, "You answer only in the requested JSON.",  # noqa: E731
                                                "medium" if n == 1 else "low", timeout=300)
    else:
        call = lambda prompt, n: ask(prompt)  # noqa: E731
    prompt = build_prompt(words, hook, hist, fb)
    start = hook["end"] + 1 if hook else 0
    for n in (1, 2):
        info["attempts"] = n
        if n == 2:
            time.sleep(RETRY_WAIT)
        try:
            ans = call(prompt, n)
        except claude.ClaudeError as exc:
            info.update(code=exc.code, reason=str(exc) if exc.code in ("auth", "billing", "no_key", "network", "timeout", "rate", "overloaded")
                        else f"Claude answered with an error: {exc}")
            print(f"[give-minute] Claude plan, try {n}: {exc.code}: {exc}", file=sys.stderr, flush=True)
            if exc.code in NO_RETRY:
                break
            continue
        except Exception as exc:  # noqa: BLE001 – planning must always work
            info.update(code="other", reason=f"Claude could not be asked ({type(exc).__name__}: {str(exc)[:160]})")
            print(f"[give-minute] Claude plan, try {n} failed:", file=sys.stderr, flush=True)
            traceback.print_exc()
            continue
        data, cut = read_answer(ans)
        if data is None:
            info.update(code="unreadable", reason="Claude's answer was cut off before the first row was finished." if cut
                        else "Claude's answer could not be read (it was not in the agreed format).")
            raw = ans.get("text") if isinstance(ans, dict) else ans
            print(f"[give-minute] Claude plan, try {n}: unreadable answer: {str(raw)[:3000]}", file=sys.stderr, flush=True)
            continue
        rows = parse_llm(data, words, start, close=not cut)
        auto = sum(1 for r in rows if "filled in automatically" in r["why"])
        if cut:
            auto += _fill_tail(rows, words, duration, hist, fb)
        real = len(rows) - auto
        if real >= 4 and real >= len(rows) * 0.5:
            info.update(ok=True, code="cut" if cut else "", filled=auto,
                        reason="Claude's answer was cut off before the end." if cut else "")
            return rows, info
        info.update(code="too_few", reason=f"Claude's answer had only {real} usable row{'s' if real != 1 else ''} "
                    f"for {len(words) - start} words.")
        print(f"[give-minute] Claude plan, try {n}: {info['reason']} Answer: {json.dumps(data)[:3000]}", file=sys.stderr, flush=True)
    return None, info


def plan(words: list[dict], duration: float, use_llm: bool = True, ask=None, sid: str = "") -> dict:
    """The plan for a new video. Claude when available; if Claude fails, the built-in rules – and the plan says
    exactly why (`llm`: asked, ok, code, reason, attempts, filled)."""
    fb = feedback()
    words = correct(words, fb)
    hist = [h for h in history() if h.get("sid") != sid]      # "new compared with the last video" – not with itself
    hook = builders.find_hook(words)
    llm = {"asked": False, "ok": False, "code": "off", "reason": "", "attempts": 0, "filled": 0}
    if use_llm:
        rows, llm = _ask_claude(words, duration, hook, hist, fb, ask)
        if rows:
            try:
                if hook:
                    rows.insert(0, _row(words, 0, hook["end"], "hook", "", "Hook → always the fixed hook template"))
                _punches(rows, words)
                rows = finish(rows, words, duration, hook, learned(fb)["extra_hold"])
            except Exception as exc:  # noqa: BLE001 – a row the builders cannot draw must not stop the planning
                print("[give-minute] Claude's plan could not be built:", file=sys.stderr, flush=True)
                traceback.print_exc()
                llm.update(ok=False, code="build", reason=f"Claude's plan could not be turned into pictures "
                           f"({type(exc).__name__}: {str(exc)[:120]})")
                rows = None
        if rows:
            notes = []
            if llm["filled"]:
                notes.append((llm["reason"] + " " if llm["reason"] else "") + f"{llm['filled']} row"
                             f"{'s were' if llm['filled'] != 1 else ' was'} filled in by the built-in rules – please check "
                             + ("them." if llm["filled"] != 1 else "it."))
            return {"rows": rows, "source": "claude", "notes": notes, "topic": _topic(rows, words, hook),
                    "hook_end": round(words[hook["end"]]["e"], 2) if hook else None, "llm": llm}
    p = plan_rules(words, duration, hist, fb)
    p["llm"] = llm
    p["notes"].insert(0, "This plan was made by the built-in rules, not by Claude"
                      + (f" ({llm['reason']})" if llm["reason"] else "") + ". It is simpler – please check every row.")
    return p
