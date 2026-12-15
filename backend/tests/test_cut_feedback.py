"""Carina's feedback on the automatic cut (15 Dec 2026), reproduced with synthetic words / synthetic sound:
1 retakes keep the LAST take complete, 2 no false "doubled" on non-repeats, 3 ~1 s pauses are shortened – checked
against the real sound, 4 a kept word next to a cut stays audible, 5 manual time ranges (add, adjust, restore, undo)."""
import copy

import numpy as np

from editor_app import cuts, cutstore, silence

SR = 16000


def words_of(text: str, gaps: dict[int, float] | None = None, dur: float = 0.3) -> list[dict]:
    """Every word `dur` long, 0.05 s apart; gaps[i] = pause before word i."""
    t, out = 0.5, []
    for i, w in enumerate(text.split()):
        t += (gaps or {}).get(i, 0.05)
        out.append({"w": w, "s": round(t, 3), "e": round(t + dur, 3), "p": 0.9})
        t += dur
    return out


def transcript(words: list[dict], tail: float = 1.0) -> dict:
    return {"language": "en", "duration": round(words[-1]["e"] + tail, 3),
            "segments": [{"s": 0, "e": words[-1]["e"], "text": "", "words": words}]}


def run(t: dict, **extra) -> dict:
    cl = cuts.build(t, cuts.default_settings("en"))
    cl.update(extra)
    return cuts.evaluate(t, cl)


def kept_text(t: dict) -> str:
    ev = run(t)
    return " ".join(w["w"] for w, f in zip(cuts.flat_words(t), ev["flags"]) if not f)


def removed(ev: dict, a: float, b: float) -> float:
    """Seconds of [a, b] that are NOT in a kept segment."""
    return (b - a) - sum(max(0.0, min(e, b) - max(s, a)) for s, e in ev["keep"])


# ---------- 1: the last take stays, complete ----------

CAR = ("Lately you've been crying in the car. Lately you've been crying in the car before you walk in, "
       "and you sit there dreaming of a holiday because you've been carrying too much work.")
CAR_KEPT = CAR.split(". ", 1)[1]


def test_retake_first_take_is_cut_last_take_stays():
    assert kept_text(transcript(words_of(CAR))) == CAR_KEPT


def test_retake_with_pauses_inside_the_sentence_never_cuts_into_the_last_take():
    # She pauses inside her sentences. A pause used to make "crying in the car" look like a sentence start, and a
    # second rule then cut from the middle of take 1 into the middle of take 2 ("Lately you've" of take 2 struck).
    rng = np.random.default_rng(3)
    n = len(CAR.split())
    for _ in range(300):
        gaps = {int(i): float(rng.choice([0.3, 0.6, 1.0])) for i in rng.choice(np.arange(1, n), size=int(rng.integers(0, 7)), replace=False)}
        assert kept_text(transcript(words_of(CAR, gaps))) == CAR_KEPT, gaps


def test_whole_sentence_twice_keeps_the_second_complete_and_the_next_sentence():
    one = "And just so you know, burnout isn't proof that you have failed."
    text = f"{one} {one} It's proof that you have been carrying too much work for too long."
    t = transcript(words_of(text))
    assert kept_text(t) == f"{one} It's proof that you have been carrying too much work for too long."
    flags = run(t)["flags"]
    assert all(f == "retake" for f in flags[:12]) and not any(flags[12:])   # take 1 struck, nothing else
    # also when she pauses after "It's"
    assert kept_text(transcript(words_of(text, {24: 1.0, 25: 0.6}))).endswith(f"{one} It's proof that you have been carrying too much work for too long.")


def test_same_words_in_the_next_sentence_are_not_a_retake():
    text = "Burnout isn't proof that you have failed. It's proof that you have been strong for too long."
    assert kept_text(transcript(words_of(text))) == text


# ---------- 2: no false positives ----------

def test_question_that_only_starts_like_the_next_one_is_kept():
    for text in ("So ask yourself, what can I say no to? What can I hand over to someone else? Because you matter.",
                 "So ask yourself, what can I say no to today? And what can I let go of.",
                 "Ask yourself what can I say no to? Because you can not say yes to everything."):
        t = transcript(words_of(text))
        assert kept_text(t) == text
        assert cuts.build(t, cuts.default_settings("en"))["detections"] == []   # not even a suggestion


def test_no_inside_a_sentence_is_not_a_self_correction():
    # "no" used to count as "she corrects herself" → the sentence before a similar start was cut for sure
    words = words_of("I say no to this. I say yes to that.")
    tokens = [cuts.norm(w["w"]) for w in words]
    assert not cuts._has_correction(words, tokens, 0, 5)
    words = words_of("on the third, no, on the second day")
    assert cuts._has_correction(words, [cuts.norm(w["w"]) for w in words], 0, 4)
    assert kept_text(transcript(words)) == "on the second day"   # a real correction still works


def test_whole_words_are_not_broken_off_words():
    text = "and then we went home and we were so sometimes happy to be because he heard to today"
    t = transcript(words_of(text))
    assert kept_text(t) == text
    assert kept_text(transcript(words_of("the Resi- Resilienz and the resi resilience"))) == "the Resilienz and the resilience"


def test_real_retakes_still_work():
    assert kept_text(transcript(words_of("I decided to make a, I decided to make a giveaway."))) == "I decided to make a giveaway."
    assert kept_text(transcript(words_of("My course was state approved. My course was state certified. Thanks."))) \
        == "My course was state certified. Thanks."


# ---------- synthetic sound ----------

def voice(audio: np.ndarray, a: float, b: float, amp: float, f0: float = 190.0) -> None:
    """A voiced sound (fundamental + harmonics, soft on/offset) – like a spoken vowel."""
    n = int((b - a) * SR)
    x = np.arange(n) / SR
    sig = sum(np.sin(2 * np.pi * f0 * h * x) / h for h in (1, 2, 3, 4))
    env = np.minimum(1.0, np.minimum(np.arange(n), n - np.arange(n)) / (0.02 * SR))
    audio[int(a * SR):int(a * SR) + n] += (amp * sig * env / 2).astype(np.float32)


def breath(audio: np.ndarray, a: float, b: float, amp: float, seed: int = 5) -> None:
    n = int((b - a) * SR)
    audio[int(a * SR):int(a * SR) + n] += np.random.default_rng(seed).normal(0, amp, n).astype(np.float32)


def room(seconds: float) -> np.ndarray:
    return np.random.default_rng(0).normal(0, 0.001, int(seconds * SR)).astype(np.float32)   # room noise ≈ −60 dB


# ---------- 3: pauses ----------

def test_silent_gap_of_0_6_s_is_shortened_at_default_tempo():
    words = [{"w": "holiday", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "because", "s": 1.6, "e": 2.1, "p": 0.9}]
    audio = room(3.2)
    voice(audio, 0.5, 1.0, 0.3)
    voice(audio, 1.6, 2.1, 0.3)
    sil = silence.analyse_audio(audio, words)
    assert any(q[0] <= 1.15 and q[1] >= 1.45 for q in sil["quiet"])
    ev = run(transcript(words), silences=sil)
    assert len(ev["keep"]) == 2
    left = ev["keep"][1][0] - ev["keep"][0][1]
    assert 0.1 <= left <= 0.35                         # something was taken out …
    kept_gap = 0.6 - left
    assert 0.25 <= kept_gap <= 0.5                     # … and a natural breath gap stays
    assert removed(ev, 0.5, 1.0) == 0 and removed(ev, 1.6, 2.1) == 0
    assert ev["pauses"] and not ev["pauses"][0]["kept"]
    # without sound (older projects) the word times decide – same result
    assert len(run(transcript(words))["keep"]) == 2


def test_one_second_pause_inside_a_stretched_word_is_shortened():
    # The speech recognition stretched "in" over the pause: by its times the gap is only 0.1 s, so nothing was cut.
    words = [{"w": "walk", "s": 0.5, "e": 0.8, "p": 0.9}, {"w": "in", "s": 0.82, "e": 2.0, "p": 0.9},
             {"w": "and", "s": 2.1, "e": 2.25, "p": 0.9}, {"w": "you", "s": 2.27, "e": 2.5, "p": 0.9},
             {"w": "sit", "s": 2.52, "e": 2.9, "p": 0.9}]
    audio = room(4.0)
    voice(audio, 0.5, 1.05, 0.3)       # "walk in" really ends at 1.05
    voice(audio, 2.1, 2.9, 0.3)        # "and you sit"
    t = transcript(words)
    assert len(run(t)["keep"]) == 1                      # the cause: by word times alone the 1 s pause stays
    ev = run(t, silences=silence.analyse_audio(audio, words))
    assert removed(ev, 1.05, 2.1) >= 0.6                 # now the silence is shortened
    assert removed(ev, 0.5, 1.05) == 0 and removed(ev, 2.1, 2.9) == 0   # and nothing audible is touched
    assert round(ev["old_duration"] - ev["new_duration"], 2) >= 0.6


def test_sigh_in_a_pause_goes_out_with_the_pause():
    # her feedback 15 Dec: a pause where she says no word (sighs, looks at the screen) must be cut completely,
    # also when there is a sound in it. Only the edges follow the sound; she can keep a pause with its chip.
    words = [{"w": "carrying", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "too", "s": 3.0, "e": 3.3, "p": 0.9},
             {"w": "much", "s": 3.35, "e": 3.65, "p": 0.9}]
    audio = room(4.5)
    voice(audio, 0.5, 1.0, 0.3)
    voice(audio, 1.7, 2.2, 0.05)       # a voiced sigh in the middle of the pause, not in the transcript
    voice(audio, 3.0, 3.65, 0.3)
    ev = run(transcript(words), silences=silence.analyse_audio(audio, words))
    assert removed(ev, 1.3, 2.7) > 1.3
    assert removed(ev, 0.5, 1.0) == 0 and removed(ev, 3.0, 3.65) == 0
    assert 0.2 <= ev["keep"][1][0] - ev["keep"][0][1] or len(ev["keep"]) == 2


def test_breathing_in_a_pause_counts_as_silence():
    words = [{"w": "holiday", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "because", "s": 2.0, "e": 2.5, "p": 0.9}]
    audio = room(3.5)
    voice(audio, 0.5, 1.0, 0.3)
    breath(audio, 1.3, 1.7, 0.006)     # breath: louder than the room, but not voiced
    voice(audio, 2.0, 2.5, 0.3)
    ev = run(transcript(words), silences=silence.analyse_audio(audio, words))
    assert removed(ev, 1.0, 2.0) >= 0.55


def test_original_tempo_keeps_all_pauses_even_with_sound_info():
    words = [{"w": "holiday", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "because", "s": 2.0, "e": 2.5, "p": 0.9}]
    audio = room(3.5)
    voice(audio, 0.5, 1.0, 0.3)
    voice(audio, 2.0, 2.5, 0.3)
    t = transcript(words)
    cl = cuts.build(t, {**cuts.default_settings("en"), "tempo": "original"})
    cl["silences"] = silence.analyse_audio(audio, words)
    assert cuts.evaluate(t, cl)["keep"] == [[0.0, t["duration"]]]
    cl2 = cuts.build(t, cuts.default_settings("en"), pause_keep=[0])     # "keep this pause"
    cl2["silences"] = cl["silences"]
    ev = cuts.evaluate(t, cl2)
    assert len(ev["keep"]) == 1 and ev["pauses"][0]["kept"]


# ---------- 4: a kept word next to a cut ----------

def test_short_and_with_wrong_times_stays_audible():
    # "… walk in [1 s] and you sit": the recognition put the short "and" right after "in", she really says it after
    # the pause. By word times the cut ran over the real "and".
    words = [{"w": "walk", "s": 0.5, "e": 0.8, "p": 0.9}, {"w": "in", "s": 0.82, "e": 1.05, "p": 0.9},
             {"w": "and", "s": 1.1, "e": 1.22, "p": 0.6}, {"w": "you", "s": 2.3, "e": 2.5, "p": 0.9},
             {"w": "sit", "s": 2.52, "e": 2.9, "p": 0.9}]
    audio = room(4.0)
    voice(audio, 0.5, 1.05, 0.3)
    voice(audio, 2.08, 2.9, 0.3)       # the real "and" is at 2.08–2.28
    t = transcript(words)
    assert removed(run(t), 2.08, 2.28) > 0.05            # the cause (word times only)
    ev = run(t, silences=silence.analyse_audio(audio, words))
    assert not any(ev["flags"])
    assert removed(ev, 2.08, 2.28) == 0                  # fully audible now
    assert removed(ev, 1.25, 2.0) >= 0.4                 # and the pause is still shortened


def test_cuts_never_reach_into_a_kept_word():
    text = ("Lately you've been crying in the car. Lately you've been crying in the car before you walk in, uh, and "
            "you sit there um and I and a and you dream.")
    rng = np.random.default_rng(11)
    for trial in range(200):
        words = words_of(text)
        t0 = 0.5
        for i, w in enumerate(words):                    # random word lengths (some very short) and pauses
            d = float(rng.choice([0.06, 0.1, 0.15, 0.3, 0.5]))
            t0 += float(rng.choice([0.0, 0.03, 0.05, 0.3, 0.6, 1.0, 2.0]))
            w["s"], w["e"] = round(t0, 3), round(t0 + d, 3)
            t0 += d
        t = transcript(words)
        for tempo in ("locker", "normal", "straff"):
            cl = cuts.build(t, {**cuts.default_settings("en"), "tempo": tempo})
            if trial % 2:
                cl["manual"] = {"cut": [int(k) for k in rng.choice(len(words), 4, replace=False)], "keep": []}
            ev = cuts.evaluate(t, cl)
            for w, f in zip(words, ev["flags"]):
                if not f:
                    assert removed(ev, w["s"], w["e"]) < 1e-6, (trial, tempo, w)


def test_short_kept_word_gets_air_next_to_a_cut():
    # "and" (0.1 s) between two pauses: at least 0.12 s stay on both sides, also at the tight tempo
    words = [{"w": "in,", "s": 0.5, "e": 0.9, "p": 0.9}, {"w": "and", "s": 1.9, "e": 2.0, "p": 0.9},
             {"w": "you", "s": 3.0, "e": 3.3, "p": 0.9}]
    t = transcript(words)
    for tempo in ("normal", "straff"):
        ev = cuts.evaluate(t, cuts.build(t, {**cuts.default_settings("en"), "tempo": tempo}))
        seg = next(s for s in ev["keep"] if s[0] <= 1.9 and s[1] >= 2.0)
        assert seg[0] <= 1.9 - 0.12 + 1e-6 and seg[1] >= 2.0 + 0.12 - 1e-6, (tempo, seg)


# ---------- 5: manual time ranges ----------

def test_manual_range_is_removed_exactly_to_the_millisecond():
    words = words_of("one two three four five six seven eight")     # 0.55–3.3 s
    t = transcript(words)
    cl = cuts.build(t, {**cuts.default_settings("en"), "tempo": "original", "noises": False})
    cl["time_cuts"] = [[1.234, 1.801]]
    ev = cuts.evaluate(t, cl)
    assert ev["keep"] == [[0.0, 1.234], [1.801, t["duration"]]]
    assert round(ev["old_duration"] - ev["new_duration"], 3) == 0.57   # new_duration is rounded to 10 ms
    # "three" (1.25–1.55) lies completely inside → shown as cut; "four" (1.6–1.9) is mostly inside → shown as cut,
    # but its part after 1.801 is NOT removed (the range is exact)
    assert ev["flags"][2] == "zeit" and ev["flags"][3] == "zeit" and ev["flags"][1] is None and ev["flags"][4] is None


def test_manual_range_in_a_part_without_speech_and_default_tempo():
    words = words_of("one two three four")
    t = transcript(words, tail=5.0)
    cl = cuts.build(t, cuts.default_settings("en"))
    before = cuts.evaluate(t, cl)
    cl["time_cuts"] = [[0.0, 0.3], [0.95, 1.1]]      # start of the clip + a slice inside "two" (0.9–1.2)
    ev = cuts.evaluate(t, cl)
    assert removed(ev, 0.95, 1.1) == 0.15 + 0 or abs(removed(ev, 0.95, 1.1) - 0.15) < 1e-6
    assert removed(ev, 0.9, 0.95) == 0 and removed(ev, 1.1, 1.2) == 0   # nothing more than she marked
    assert ev["new_duration"] < before["new_duration"]


def _store(monkeypatch, t: dict) -> dict:
    cl = cuts.build(t, {**cuts.default_settings("en"), "tempo": "original", "noises": False})
    cl.update({"overrides": {}, "history": [], "silences": {"v": 1, "quiet": [[0.0, 0.4]]}, "silences_v": 1})
    db = {"cl": cl}
    monkeypatch.setattr(cutstore, "load", lambda pid: copy.deepcopy(db["cl"]))
    monkeypatch.setattr(cutstore, "_save", lambda pid, c: db.__setitem__("cl", copy.deepcopy(c)))
    monkeypatch.setattr(cutstore, "_transcript", lambda pid: t)
    monkeypatch.setattr(cutstore, "_migrate_to_effects", lambda pid, c: c)
    return db


def test_manual_ranges_add_adjust_restore_undo(monkeypatch):
    t = transcript(words_of("one two three four five six seven eight"))
    dur = t["duration"]
    db = _store(monkeypatch, t)
    v = cutstore.set_time_cuts("p", [[2.0, 1.0]])                      # dragged right-to-left: gets sorted
    assert v["cutlist"]["time_cuts"] == [[1.0, 2.0]] and v["can_undo"]
    assert v["evaluation"]["keep"] == [[0.0, 1.0], [2.0, dur]]
    assert "silences" not in v["cutlist"]                              # the sound map is not sent to the browser
    v = cutstore.set_time_cuts("p", [[1.0, 2.0], [3.0, 3.5]])          # a second cut
    v = cutstore.set_time_cuts("p", [[1.2345, 2.0], [3.0, 3.5]])       # drag the left handle (ms precision)
    assert v["cutlist"]["time_cuts"] == [[1.234, 2.0], [3.0, 3.5]] or v["cutlist"]["time_cuts"] == [[1.235, 2.0], [3.0, 3.5]]
    v = cutstore.set_time_cuts("p", [[1.2, 3.2], [3.0, 3.5]])          # dragged into the next cut: they merge
    assert v["cutlist"]["time_cuts"] == [[1.2, 3.5]]
    v = cutstore.undo("p")
    assert len(v["cutlist"]["time_cuts"]) == 2
    v = cutstore.set_time_cuts("p", [v["cutlist"]["time_cuts"][1]])    # restore the first part
    assert v["cutlist"]["time_cuts"] == [[3.0, 3.5]] and v["evaluation"]["keep"] == [[0.0, 3.0], [3.5, dur]]
    v = cutstore.set_time_cuts("p", [[-1, 0.5], [dur - 0.2, dur + 9], [2.0, 2.005], ["x", 1]])   # limits / junk
    assert v["cutlist"]["time_cuts"] == [[0.0, 0.5], [round(dur - 0.2, 3), dur]]
    for _ in range(20):
        if not cutstore.undo("p")["can_undo"]:
            break
    assert db["cl"].get("time_cuts", []) == [] and db["cl"]["silences"]["quiet"] == [[0.0, 0.4]]   # sound map survives undo


def test_time_cut_route(monkeypatch):
    from fastapi.testclient import TestClient
    from editor_app import main
    t = transcript(words_of("one two three four five six"))
    _store(monkeypatch, t)
    c = TestClient(main.app)
    r = c.put("/api/projects/p/cuts/time", json={"ranges": [[0.5, 1.25]]})
    assert r.status_code == 200 and r.json()["cutlist"]["time_cuts"] == [[0.5, 1.25]]
    assert c.post("/api/projects/p/cuts/undo").json()["cutlist"].get("time_cuts", []) == []


def test_pause_is_cut_like_before_when_the_sound_never_gets_silent():
    # background sound through the whole pause (music / hum / hall): the sound map shows no silence at all there.
    # The pause must still be shortened by the word times, as it was before the sound check existed.
    words = [{"w": "in,", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "and", "s": 2.2, "e": 2.4, "p": 0.9},
             {"w": "you", "s": 2.45, "e": 2.8, "p": 0.9}]
    t = transcript(words)
    old = run(t)
    ev = run(t, silences={"v": 2, "quiet": []})
    assert ev["new_duration"] <= old["new_duration"] + 0.2
    assert removed(ev, 1.2, 2.0) > 0.5


def test_recording_with_noise_suppression_still_gets_its_pauses_cut():
    # phone audio with noise suppression: almost digital silence as floor, faint tonal artefacts in the pause
    words = [{"w": "in,", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "and", "s": 2.2, "e": 2.4, "p": 0.9},
             {"w": "you", "s": 2.45, "e": 2.8, "p": 0.9}]
    audio = room(3.5) * 0.02
    voice(audio, 0.5, 1.0, 0.3)
    voice(audio, 1.05, 2.15, 0.002)     # artefact 43 dB below her voice, but well above the tiny floor
    voice(audio, 2.2, 2.8, 0.3)
    ev = run(transcript(words), silences=silence.analyse_audio(audio, words))
    assert removed(ev, 1.2, 2.0) > 0.5


def test_pause_is_cut_when_the_next_word_is_reported_a_bit_early():
    # found with real speech: the recogniser starts "After" 0.3 s before the voice really sets in, so the silence
    # reaches into that word. The pause was then skipped completely ("a break after almost every sentence").
    words = [{"w": "sauce.", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "After", "s": 2.3, "e": 2.9, "p": 0.9},
             {"w": "early", "s": 2.9, "e": 3.3, "p": 0.9}]
    audio = room(4.0)
    voice(audio, 0.5, 1.0, 0.3)
    voice(audio, 2.6, 3.3, 0.3)          # the voice really starts at 2.6, not 2.3
    ev = run(transcript(words), silences=silence.analyse_audio(audio, words))
    assert removed(ev, 1.2, 2.2) > 0.6
    assert removed(ev, 2.55, 3.3) == 0   # the real word stays complete


def test_a_loud_breath_in_a_pause_is_not_speech():
    words = [{"w": "brothels.", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "I", "s": 4.0, "e": 4.4, "p": 0.9}]
    audio = room(5.0)
    voice(audio, 0.5, 1.0, 0.3)
    voice(audio, 4.0, 4.4, 0.3)
    n = int(0.5 * SR)
    audio[int(2.0 * SR):int(2.0 * SR) + n] += (np.random.default_rng(3).normal(0, 0.03, n) * np.hanning(n)).astype(np.float32)
    ev = run(transcript(words), silences=silence.analyse_audio(audio, words))
    assert removed(ev, 1.3, 3.7) > 2.2


def test_unvoiced_onset_of_pick_stays_after_a_long_pause():
    # "Pick": the P is a silent closure + short burst, the voice sets in ~0.1 s later. The cut must not end at the vowel.
    words = [{"w": "everything", "s": 0.5, "e": 1.0, "p": 0.9}, {"w": "Pick", "s": 3.0, "e": 3.4, "p": 0.9},
             {"w": "one.", "s": 3.45, "e": 3.8, "p": 0.9}]
    audio = room(4.5)
    voice(audio, 0.5, 1.0, 0.3)
    voice(audio, 3.12, 3.8, 0.3)        # vowel starts 0.12 s after the reported word start; the P lies before it
    ev = run(transcript(words), silences=silence.analyse_audio(audio, words))
    assert removed(ev, 3.0, 3.8) == 0
    assert removed(ev, 1.3, 2.7) > 1.3


def test_pause_swallowed_by_a_stretched_word_is_cut_even_with_a_sigh_in_it():
    # "walk in. You sit": the recogniser stretches "in." over the pause, so there is no gap by word times
    words = [{"w": "walk", "s": 0.5, "e": 0.8, "p": 0.9}, {"w": "in.", "s": 0.8, "e": 2.9, "p": 0.9},
             {"w": "You", "s": 2.95, "e": 3.2, "p": 0.9}, {"w": "sit", "s": 3.2, "e": 3.5, "p": 0.9}]
    audio = room(4.2)
    voice(audio, 0.5, 1.05, 0.3)
    voice(audio, 1.7, 2.0, 0.05)        # sigh inside the swallowed pause
    voice(audio, 2.95, 3.5, 0.3)
    ev = run(transcript(words), silences=silence.analyse_audio(audio, words))
    assert removed(ev, 1.3, 2.7) > 1.2
    assert removed(ev, 0.5, 1.05) == 0 and removed(ev, 2.95, 3.5) == 0
