"""Music and sounds for "Give me 1 minute" – all synthesised here, nothing downloaded, no rights issues.

Switch: "none" (her original sound, untouched) / "music" (quiet music bed) / "music_sfx" (music + sounds).
The music is the approved one: Am–F–C–G, 100 BPM, pad + pulsing bass + arpeggio, kick later, riser into the
ending. The sounds sit exactly on the effects of the timeline (boom for giant words, bang for smash, stamp,
paper, page, check, scribble, fill, whoosh), at most about 20 per minute – no typing clicks per word,
no swish on every zoom.
The original file is never changed: the mix goes into a second output file, voice loudness aimed at −14 LUFS.
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np

from .. import fsutil, media

SR = 44100
MODES = ("none", "music", "music_sfx")
MAX_PER_MIN = 20
PRIORITY = ["boom", "bang", "stamp", "page", "whoosh", "paper", "check", "scribble", "fill", "fall", "swish", "tick", "pop"]


# ---------------------------------------------------------------- which sound where

def events(timeline: list[dict], duration: float, fewer: bool = False) -> list[tuple[float, str]]:
    """Sound events from the timeline, thinned to at most ~20 per minute (the quiet ones go first)."""
    ev: list[tuple[float, str]] = []
    for it in timeline:
        p, t0, typ = it.get("params", {}), it["t0"], it["type"]
        if typ == "giant_behind":
            ev += [(t0 + 0.0 if i == 0 else float(t), "boom") for i, t in enumerate(p.get("times") or [t0])][:1]
        elif typ == "smash":
            ev.append((t0, "bang"))
        elif typ == "wordpop":
            for w in p.get("words", []):
                if isinstance(w, dict) and w.get("style") == "smash":
                    ev.append((float(w.get("t", t0)), "bang"))
                    break
        elif typ == "stamp":
            ev.append((float(p.get("t", t0)), "stamp"))
        elif typ == "cutaway":
            ev.append((t0, "whoosh"))
            if p.get("variant") == "book" and p.get("t_flip"):
                ev.append((float(p["t_flip"]), "page"))
            if p.get("pin_t"):
                ev.append((float(p["pin_t"]), "fall"))
        elif typ == "paper_notes":                      # once paper in, once falling – not per note
            notes = p.get("notes", [])
            if notes:
                ev.append((float(notes[0].get("t", t0)), "paper"))
            if p.get("fall_t"):
                ev.append((float(p["fall_t"]), "fall"))
        elif typ == "checklist":
            ev += [(float(i.get("t", t0)) + 0.25, "check") for i in p.get("items", [])]
        elif typ == "scribble":
            ev.append((float(p.get("t_scribble", t0)), "scribble"))
        elif typ == "loading":
            ev.append((t0, "fill"))
        elif typ == "counter":
            ev.append((float(p.get("t", t0)), "tick"))
        elif typ == "pin":
            ev.append((float(p.get("t_pin", t0)), "fall"))
    ev = sorted({(round(t, 2), k) for t, k in ev if 0 <= t < duration - 0.1})
    bangs = [e for e in ev if e[1] == "bang"]
    for e in bangs[4:]:                                    # a hit on 3–4 smashes only
        ev.remove(e)
    limit = int(round((12 if fewer else MAX_PER_MIN) * duration / 60))
    while len(ev) > limit:                                 # drop the least important kind first
        worst = max(ev, key=lambda e: (PRIORITY.index(e[1]), e[0]))
        ev.remove(worst)
    return ev


# ---------------------------------------------------------------- synthesis

def _filters():
    from scipy.signal import butter, lfilter  # comes with pymatting

    def lp(x, fc, o=2):
        b, a = butter(o, fc / (SR / 2))
        return lfilter(b, a, x)

    def hp(x, fc, o=2):
        b, a = butter(o, fc / (SR / 2), "high")
        return lfilter(b, a, x)

    def bp(x, lo, hi):
        b, a = butter(2, [lo / (SR / 2), hi / (SR / 2)], "band")
        return lfilter(b, a, x)
    return lp, hp, bp


def _mtof(m: float) -> float:
    return 440 * 2 ** ((m - 69) / 12)


def _saw(f: float, n: int, det: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    return 2 * ((t * f * (1 + det)) % 1) - 1


def music(duration: float, hook_end: float = 4.0, ending: float | None = None) -> np.ndarray:
    """The approved music bed, stereo float32 in −1…1. `ending` = start of the closing giant words (final hit)."""
    lp, hp, _bp = _filters()
    rng = np.random.default_rng(1)
    N = int(duration * SR)
    out = np.zeros((N, 2), np.float32)
    beat = 60 / 100
    bar = 4 * beat
    chords = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]      # Am F C G
    bass = [45, 41, 36, 43]
    ending = ending if ending is not None else duration - 2.1
    a, b, c = hook_end, duration * 0.35, duration * 0.68

    def add(sig, t0, pan=0.0):
        i = int(t0 * SR)
        j = min(N, i + len(sig))
        if j > i >= 0:
            s = sig[:j - i]
            out[i:j, 0] += s * (1 - pan) * 0.7071
            out[i:j, 1] += s * (1 + pan) * 0.7071

    def inten(t):
        if t < a:
            return 0.45
        if t < b:
            return 0.55 + 0.15 * (t - a) / max(0.1, b - a)
        if t < c:
            return 0.7 + 0.1 * (t - b) / max(0.1, c - b)
        if t < ending:
            return 0.8 + 0.15 * (t - c) / max(0.1, ending - c)
        return 1.0

    for k in range(int(duration / bar) + 2):
        t0, ci = k * bar, k % 4
        I = inten(t0)
        n = int(bar * SR)
        pad = np.zeros(n)
        for m in chords[ci]:
            for det in (-0.004, 0.0, 0.005):
                pad += _saw(_mtof(m + 12 if m < 52 else m), n, det)
        e = np.minimum(1, np.arange(n) / SR / 0.8) * np.minimum(1, (n - np.arange(n)) / SR / 0.3)
        add(lp(pad, 900 + 900 * I) * e * 0.05, t0)
        for s in range(8):
            nn = int(beat / 2 * SR)
            t = np.arange(nn) / SR
            bs = _saw(_mtof(bass[ci]), nn) + 0.5 * _saw(_mtof(bass[ci]) * 0.5, nn)
            env = np.minimum(1, t / 0.005) * np.exp(-np.maximum(0, t - 0.005) / 0.12)
            add(lp(bs, 180 + 250 * I) * env * 0.32 * (0.8 if s % 2 else 1.0) * I, t0 + s * beat / 2)
        if t0 >= a + 3:
            notes = [chords[ci][0] + 12, chords[ci][1] + 12, chords[ci][2] + 12, chords[ci][1] + 12] * 2
            for s, m in enumerate(notes):
                nn = int(0.6 * SR)
                t = np.arange(nn) / SR
                f = _mtof(m)
                p = (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t) + 0.12 * np.sin(6 * np.pi * f * t)) * np.exp(-t / 0.28)
                add(p * 0.08 * I, t0 + s * beat / 2, 0.3 if s % 2 else -0.3)
        if t0 >= b - 1:
            for s in range(4):
                if t0 < c - 1 and s % 2:
                    continue
                nn = int(0.35 * SR)
                t = np.arange(nn) / SR
                ph = 2 * np.pi * np.cumsum(50 + 80 * np.exp(-t / 0.03)) / SR
                add(np.sin(ph) * np.exp(-t / 0.12) * 0.35 * I, t0 + s * beat)
    rs = max(0.0, ending - 1.56)
    nn = int((ending - rs) * SR)
    if nn > 100:
        x = np.arange(nn) / nn
        add(hp(rng.normal(size=nn), 400) * x ** 2 * 0.12 + np.sin(2 * np.pi * np.cumsum(200 + 900 * x ** 2) / SR) * x ** 2 * 0.05, rs)
    fade = np.ones(N)
    fi, fo = min(N, int(0.6 * SR)), min(N, int(1.2 * SR))
    fade[:fi] = np.linspace(0, 1, fi)
    fade[-fo:] = np.linspace(1, 0, fo)
    out *= fade[:, None].astype(np.float32)
    return (out / (np.max(np.abs(out)) + 1e-9)).astype(np.float32)


def sfx(ev: list[tuple[float, str]], duration: float) -> np.ndarray:
    lp, hp, bp = _filters()
    rng = np.random.default_rng(2)
    N = int(duration * SR)
    out = np.zeros((N, 2), np.float32)

    def put(sig, t0, g=1.0, pan=0.0):
        i = int(max(0, t0) * SR)
        j = min(N, i + len(sig))
        if j > i:
            s = sig[:j - i] * g
            out[i:j, 0] += s * (1 - pan * 0.5)
            out[i:j, 1] += s * (1 + pan * 0.5)

    def tt(d):
        n = int(d * SR)
        return n, np.arange(n) / SR

    def whoosh(d=0.35):
        n, t = tt(d)
        return bp(rng.normal(size=n), 300, 4000) * np.sin(np.pi * t / d) ** 2 * 0.6

    def swell(d=0.45):
        n, t = tt(d)
        h = hp(rng.normal(size=n), 300)
        e = (t / d) ** 2.2
        return ((lp(h, 2500) * (1 - t / d) + lp(h, 5500) * (t / d)) * e
                + 0.25 * np.sin(2 * np.pi * np.cumsum(300 + 500 * t / d) / SR) * e) * 0.5

    for t0, kind in ev:
        if kind == "tick":
            for i in range(int(rng.integers(3, 6))):
                n, t = tt(0.05)
                c = bp(rng.normal(size=n), 1800, 6000) * np.exp(-t / 0.008) + 0.4 * np.sin(2 * np.pi * rng.uniform(900, 1300) * t) * np.exp(-t / 0.006)
                put(c * 0.9, t0 + i * 0.045, 0.5, rng.uniform(-0.3, 0.3))
        elif kind == "pop":
            s = swell()
            put(s, t0 - len(s) / SR + 0.04, 0.55)
        elif kind == "bang":
            n, t = tt(0.9)
            s = np.sin(2 * np.pi * np.cumsum(60 + 120 * np.exp(-t / 0.03)) / SR) * np.exp(-t / 0.22) + 0.5 * bp(rng.normal(size=n), 800, 5000) * np.exp(-t / 0.05)
            put(s * 0.8, t0, 0.8)
        elif kind == "boom":
            put(swell(0.6), t0 - 0.58, 0.7)
            n, t = tt(1.6)
            s = np.sin(2 * np.pi * np.cumsum(45 + 70 * np.exp(-t / 0.05)) / SR) * np.exp(-t / 0.45) + 0.35 * lp(rng.normal(size=n), 900) * np.exp(-t / 0.25) + 0.15 * np.sin(2 * np.pi * 110 * t) * np.exp(-t / 0.6)
            put(s * 0.9, t0, 0.65)
        elif kind == "stamp":
            n, t = tt(0.6)
            s = np.sin(2 * np.pi * np.cumsum(70 + 90 * np.exp(-t / 0.02)) / SR) * np.exp(-t / 0.12) + 0.8 * lp(rng.normal(size=n), 2500) * np.exp(-t / 0.03)
            put(s * 0.9, t0, 0.9)
        elif kind == "whoosh":
            put(whoosh(), t0, 0.8)
        elif kind == "swish":
            put(whoosh(0.22), t0 - 0.05, 0.45)
        elif kind == "paper":
            n, t = tt(0.4)
            put(bp(rng.normal(size=n), 1500, 7000) * np.sin(np.pi * t / 0.4) ** 1.5 * (0.6 + 0.4 * np.sin(2 * np.pi * 35 * t)) * 0.35, t0, 0.9, 0.4)
        elif kind == "page":
            n, t = tt(0.55)
            put(bp(rng.normal(size=n), 800, 6000) * np.sin(np.pi * t / 0.55) ** 2 * (0.7 + 0.3 * np.sin(2 * np.pi * 18 * t)) * 0.5, t0)
        elif kind == "check":
            n, t = tt(0.25)
            put((np.sin(2 * np.pi * 1320 * t) + 0.5 * np.sin(2 * np.pi * 1980 * t)) * np.exp(-t / 0.06) * 0.25, t0, 0.9)
        elif kind == "scribble":
            n, t = tt(0.45)
            put(bp(rng.normal(size=n), 1200, 5000) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 14 * t))) * 0.3, t0, 0.9)
        elif kind == "fill":
            n, t = tt(1.8)
            put(np.sin(2 * np.pi * np.cumsum(300 + 500 * t / 1.8) / SR) * np.minimum(1, t / 0.2) * np.exp(-np.maximum(0, t - 1.6) / 0.1) * 0.12, t0)
        elif kind == "fall":
            n, t = tt(0.8)
            put(np.sin(2 * np.pi * np.cumsum(900 - 700 * t / 0.8) / SR) * np.exp(-t / 0.5) * 0.15 + whoosh(0.8) * 0.7, t0, 0.9)
    return (out / max(1.0, float(np.max(np.abs(out))))).astype(np.float32)


# ---------------------------------------------------------------- mix + file

def _write_wav(path: Path, x: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def _voice(video: Path, duration: float) -> np.ndarray:
    raw = subprocess.run([media.ffmpeg(), "-v", "error", "-i", str(video), "-vn", "-ac", "2", "-ar", str(SR),
                          "-f", "s16le", "-"], capture_output=True, creationflags=media._NO_WINDOW)
    v = np.frombuffer(raw.stdout[:len(raw.stdout) // 4 * 4], "<i2").reshape(-1, 2).astype(np.float32) / 32768
    N = int(duration * SR)
    if len(v) < N:
        v = np.vstack([v, np.zeros((N - len(v), 2), np.float32)])
    return v[:N]


def mix(voice: np.ndarray, mode: str, timeline: list[dict], duration: float, hook_end: float = 4.0,
        fewer: bool = False) -> tuple[np.ndarray, list[tuple[float, str]]]:
    """Her voice stays in front: music at 13 % of the voice peak, sounds at 42 % (the approved balance)."""
    ending = next((it["t0"] for it in reversed(timeline) if it["type"] == "giant_behind" and it["t0"] > duration - 6), None)
    vp = float(np.max(np.abs(voice))) or 0.5
    out = voice.copy()
    ev: list[tuple[float, str]] = []
    out += music(duration, hook_end, ending)[:len(out)] * 0.13 * vp / 0.9
    if mode == "music_sfx":
        ev = events(timeline, duration, fewer)
        out += sfx(ev, duration)[:len(out)] * 0.42 * vp
    return (np.tanh(out * 1.05) / np.tanh(1.05)).astype(np.float32), ev


def add_to_video(rendered: Path, out: Path, mode: str, timeline: list[dict], duration: float, hook_end: float = 4.0,
                 fewer: bool = False) -> dict:
    """Second output file with music (+ sounds). The picture is copied 1:1, the first file stays as it is."""
    if mode not in MODES or mode == "none":
        return {"mode": "none"}
    voice = _voice(rendered, duration)
    mixed, ev = mix(voice, mode, timeline, duration, hook_end, fewer)
    wav = out.with_suffix(".mix.wav")
    part = out.with_suffix(".part.mp4")
    _write_wav(wav, mixed)
    try:
        r = media.run([media.ffmpeg(), "-y", "-v", "error", "-i", str(rendered), "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
                   "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "256k",
                   "-movflags", "+faststart", "-shortest", str(part)])
        if r.returncode != 0:
            raise media.UserError("The music version could not be written. " + r.stderr[-300:])
        fsutil.replace(part, out)
    finally:
        wav.unlink(missing_ok=True)
    return {"mode": mode, "sounds": len(ev), "per_minute": round(len(ev) * 60 / max(1.0, duration), 1),
            "events": json.loads(json.dumps(ev))}
