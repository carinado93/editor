"""Echte Stille im Ton finden (für das Kürzen von Pausen).

Die Zeitstempel der Spracherkennung sind an Pausen oft ungenau (ein Wort wird über die Pause "gedehnt", ein kurzes
"and" landet am falschen Ende der Pause). Deshalb wird vor dem Kürzen einer Pause der Ton selbst geprüft:
Nur Stellen ohne Stimme werden gekürzt. Leise gesprochene Wörter, die nicht im Transkript stehen, bleiben erhalten.

Stimme = lauter als die niedrige Schwelle (knapp über dem Grundrauschen) UND klingend (Stimmlippen schwingen,
erkennbar an der Periodizität) – oder richtig laut (dann zählt es immer). Atmen/Rauschen ist nicht klingend und
zählt als Stille. Nutzt dieselbe 20-ms-Lautstärkemessung wie `noises.py`.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .transcribe import SR, read_wav

VERSION = 3
FRAME = 0.02          # Schrittweite (wie noises.FRAME)
WIN = 0.04            # Fenster für die Stimm-Erkennung (mind. 2 Perioden bei tiefer Stimme)
FLOOR_PCT = 10        # Grundrauschen = 10. Perzentil der Lautstärke
LOW_MIN = 6.0         # Schwelle: mindestens 6 dB über dem Rauschen …
QUIET_BELOW_SPEECH = 26.0      # … und höchstens 26 dB unter ihrem Sprech-Pegel (leiser spricht niemand verständlich).
                               # Wichtig bei Aufnahmen mit Rauschunterdrückung: dort ist das Grundrauschen fast null,
                               # und "knapp über dem Rauschen" hielt Raumhall/Atmen/Artefakte für Stimme (Pausen blieben).
LOUD_BELOW_SPEECH = 12.0       # so nah am Sprech-Pegel zählt jeder Ton (auch stimmlose Laute wie "s", "t")
VOICED = 0.42         # ab dieser Periodizität (0..1) gilt ein leiser Ton als Stimme
BRIDGE = 0.10         # Lücken bis 0,1 s innerhalb eines Worts (stimmlose Laute) überbrücken
MIN_VOICE = 0.12      # kürzere "Stimme" ist ein Knacken/Schmatzen, kein Wort
MIN_VOICED_FRAMES = 3 # so viele 20-ms-Schritte davon müssen klingen (Vokal), sonst ist es Atmen/Geräusch
PAD = 0.02            # ein Schritt Rand um jede Stimme; die eigentliche Luft lässt cuts.timeline (mind. 0,08 s)
MIN_QUIET = 0.15      # kürzere Stille wird nicht gemerkt


def _frames_db(audio: np.ndarray) -> np.ndarray:
    fr = int(FRAME * SR)
    frames = audio[: len(audio) // fr * fr].reshape(-1, fr)
    return 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)


def _periodicity(audio: np.ndarray, n: int) -> np.ndarray:
    """Für jeden 20-ms-Schritt: stärkste Autokorrelation im Bereich 80–400 Hz (0..1). Sprache (Vokale) ≈ 0,6–0,95,
    Atmen/Rauschen ≈ 0,1–0,3."""
    hop, win = int(FRAME * SR), int(WIN * SR)
    lo, hi = SR // 400, SR // 80
    out = np.zeros(n, dtype=np.float32)
    padded = np.concatenate([audio, np.zeros(win, dtype=np.float32)])
    window = np.hanning(win).astype(np.float32)
    norm_win = np.correlate(window, window, mode="full")[win - 1:]   # Fenster-Einfluss herausrechnen
    block = 4096
    for b0 in range(0, n, block):
        idx = np.arange(b0, min(n, b0 + block))
        seg = padded[idx[:, None] * hop + np.arange(win)[None, :]]
        seg = (seg - seg.mean(axis=1, keepdims=True)) * window
        spec = np.fft.rfft(seg, 2 * win, axis=1)
        ac = np.fft.irfft(spec * np.conj(spec), axis=1)[:, :win]
        ac = ac / np.maximum(norm_win[None, :], 1e-6)
        zero = np.maximum(ac[:, 0], 1e-12)
        out[idx] = np.clip(ac[:, lo:hi + 1].max(axis=1) / zero, 0, 1)
    return out


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    if not len(mask):
        return []
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def analyse_audio(audio: np.ndarray, words: list[dict]) -> dict:
    """Gibt {v, floor, speech, threshold, quiet:[[s,e],…]} zurück. `quiet` = Bereiche ohne Stimme (Sekunden)."""
    db = _frames_db(audio)
    n = len(db)
    if n == 0:
        return {"v": VERSION, "quiet": []}

    def idx(t: float) -> int:
        return max(0, min(n, int(t / FRAME)))

    real = db[db > -85]
    floor = float(np.percentile(real, FLOOR_PCT)) if len(real) else -85.0
    sp = np.concatenate([db[idx(w["s"]):idx(w["e"])] for w in words if w["e"] > w["s"]] or [np.array([floor + 30.0])])
    sp = sp[sp > floor + 3]
    speech = float(np.median(sp)) if len(sp) else floor + 30.0
    low = max(floor + LOW_MIN, speech - QUIET_BELOW_SPEECH)
    loud = max(low, speech - LOUD_BELOW_SPEECH)
    per = _periodicity(audio, n)
    voice = (db > loud) | ((db > low) & (per >= VOICED))
    # Lücken in der Stimme überbrücken, Knackser verwerfen, Rand dazugeben
    gap_n, min_n, pad_n = round(BRIDGE / FRAME), round(MIN_VOICE / FRAME), round(PAD / FRAME)
    runs = _runs(voice)
    merged: list[list[int]] = []
    for a, b in runs:
        if merged and a - merged[-1][1] <= gap_n:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    mask = np.zeros(n, dtype=bool)
    voiced = (db > low) & (per >= VOICED)
    for a, b in merged:
        # Nur Laut ohne klingende Stimme (Atmen, Rascheln, Klick) ist kein Wort – auch wenn es laut ist
        if b - a >= min_n and int(voiced[a:b].sum()) >= MIN_VOICED_FRAMES:
            mask[max(0, a - pad_n):min(n, b + pad_n)] = True
    quiet = [[round(a * FRAME, 3), round(b * FRAME, 3)] for a, b in _runs(~mask) if (b - a) * FRAME >= MIN_QUIET]
    return {"v": VERSION, "floor": round(floor, 1), "speech": round(speech, 1), "threshold": round(low, 1),
            "quiet": quiet}


def analyse(wav: Path, words: list[dict]) -> dict | None:
    """Stille-Karte für ein Projekt. None, wenn es keinen Ton gibt (dann gelten nur die Wort-Zeiten)."""
    if not wav.exists():
        return None
    return analyse_audio(read_wav(wav), words)
