"""CapCut-style cut timeline (Dec 2026): redo, restore an automatic cut in one step, filmstrip sprite, waveform peaks."""
import base64
import json
import subprocess
import wave

import numpy as np
import pytest

from editor_app import cuts, cutstore, filmstrip, media, projects
from test_cut_feedback import _store, transcript, words_of


def test_redo_after_undo_and_new_step_clears_redo(monkeypatch):
    t = transcript(words_of("one two three four five six seven eight"))
    db = _store(monkeypatch, t)
    v = cutstore.set_time_cuts("p", [[1.0, 2.0]])
    assert v["can_undo"] and not v["can_redo"] and v["undo_depth"] == 1
    v = cutstore.set_time_cuts("p", [[1.0, 2.0], [3.0, 3.5]])
    assert v["undo_depth"] == 2
    v = cutstore.undo("p")
    assert v["cutlist"]["time_cuts"] == [[1.0, 2.0]] and v["can_redo"] and v["undo_depth"] == 1
    v = cutstore.undo("p")
    assert v["cutlist"].get("time_cuts", []) == [] and not v["can_undo"] and v["can_redo"]
    v = cutstore.redo("p")
    assert v["cutlist"]["time_cuts"] == [[1.0, 2.0]] and v["can_undo"] and v["can_redo"]
    v = cutstore.redo("p")
    assert v["cutlist"]["time_cuts"] == [[1.0, 2.0], [3.0, 3.5]] and not v["can_redo"] and v["undo_depth"] == 2
    with pytest.raises(cutstore.UserError):
        cutstore.redo("p")
    # undo once, then a NEW step: the undone step is gone for good
    cutstore.undo("p")
    v = cutstore.set_time_cuts("p", [[3.6, 3.9]])
    assert not v["can_redo"] and v["cutlist"]["time_cuts"] == [[3.6, 3.9]]
    assert cutstore.undo("p")["cutlist"]["time_cuts"] == [[1.0, 2.0]]
    # nothing internal reaches the browser, and the sound map survives undo + redo
    assert "redo" not in v["cutlist"] and "history" not in v["cutlist"]
    cutstore.redo("p")
    assert db["cl"]["silences"]["quiet"] == [[0.0, 0.4]] and db["cl"]["time_cuts"] == [[3.6, 3.9]]


def test_redo_route(monkeypatch):
    from fastapi.testclient import TestClient
    from editor_app import main
    t = transcript(words_of("one two three four five six"))
    _store(monkeypatch, t)
    c = TestClient(main.app)
    c.put("/api/projects/p/cuts/time", json={"ranges": [[0.5, 1.25]]})
    assert c.post("/api/projects/p/cuts/undo").json()["can_redo"] is True
    r = c.post("/api/projects/p/cuts/redo")
    assert r.status_code == 200 and r.json()["cutlist"]["time_cuts"] == [[0.5, 1.25]]
    assert c.post("/api/projects/p/cuts/redo").status_code == 400   # nothing left: friendly error, not a crash


def _store_auto(monkeypatch, t):
    """Like _store, but with the normal pace (pauses get shortened) and the suggestions switched on."""
    db = _store(monkeypatch, t)
    cl = cuts.build(t, cuts.default_settings("en"))
    cl.update({"overrides": {}, "history": []})
    db["cl"] = cl
    return db


def _gaps(v, dur):
    out, last = [], 0.0
    for a, b in v["evaluation"]["keep"]:
        if a - last > 0.05:
            out.append([last, a])
        last = b
    return out


def test_restore_range_brings_back_a_pause_in_one_undo_step(monkeypatch):
    t = transcript(words_of("one two three four five six seven eight", gaps={3: 2.0, 6: 2.5}))
    _store_auto(monkeypatch, t)
    v0 = cutstore.view("p")
    cut_pauses = [p for p in v0["evaluation"]["pauses"] if not p["kept"]]
    assert len(cut_pauses) == 2
    gap = next(g for g in _gaps(v0, t["duration"]) if g[0] > 1.0)       # the first shortened pause on the timeline
    v = cutstore.restore_range("p", gap[0], gap[1])
    assert v["cutlist"]["pause_keep"] == [cut_pauses[0]["after"]]
    assert v["evaluation"]["new_duration"] > v0["evaluation"]["new_duration"] + 1.0
    assert not any(abs(g[0] - gap[0]) < 0.01 for g in _gaps(v, t["duration"]))      # that hole is closed
    assert v["undo_depth"] == 1
    assert cutstore.undo("p")["evaluation"]["keep"] == v0["evaluation"]["keep"]


def test_restore_range_takes_back_a_suggestion_and_hand_deleted_words(monkeypatch):
    t = transcript(words_of("i decided to make a i decided to make a giveaway for you today"))
    db = _store_auto(monkeypatch, t)
    words = cuts.flat_words(t)
    v0 = cutstore.view("p")
    cut_idx = [k for k, f in enumerate(v0["evaluation"]["flags"]) if f]
    assert cut_idx, "the repeated start is detected as a slip"
    a, b = words[cut_idx[0]]["s"], words[cut_idx[-1]]["e"]
    v = cutstore.restore_range("p", a, b)
    assert not any(v["evaluation"]["flags"]) and v["undo_depth"] == 1
    assert all(not d["active"] for d in v["cutlist"]["detections"] if d["start"] <= cut_idx[0] < d["end"])
    # a word she deleted by hand comes back the same way; her own time cut next to it is not touched
    cutstore.set_words("p", [12], True)
    cutstore.set_time_cuts("p", [[0.0, 0.2]])
    v = cutstore.restore_range("p", words[12]["s"], words[12]["e"])
    assert v["evaluation"]["flags"][12] is None and v["cutlist"]["time_cuts"] == [[0.0, 0.2]]
    with pytest.raises(cutstore.UserError):      # nothing automatic in this part
        cutstore.restore_range("p", 0.0, 0.2)
    assert db["cl"]["time_cuts"] == [[0.0, 0.2]]


def test_restore_range_route(monkeypatch):
    from fastapi.testclient import TestClient
    from editor_app import main
    t = transcript(words_of("one two three four five six", gaps={3: 2.0}))
    _store_auto(monkeypatch, t)
    c = TestClient(main.app)
    p = next(p for p in cutstore.view("p")["evaluation"]["pauses"] if not p["kept"])
    r = c.post("/api/projects/p/cuts/restore-range", json={"a": p["start"], "b": p["end"]})
    assert r.status_code == 200 and r.json()["cutlist"]["pause_keep"] == [p["after"]]


# ---------- filmstrip + waveform ----------
def test_filmstrip_layout():
    lay = filmstrip.layout(36.0, 1280, 720)
    assert lay == {"step": 1, "count": 36, "cols": 30, "rows": 2, "tile_w": 128, "tile_h": 72}
    long = filmstrip.layout(3600.0, 1920, 1080)          # one hour: bigger step, never more than MAX_TILES
    assert long["step"] == 5 and long["count"] == 720 and long["rows"] == 24
    portrait = filmstrip.layout(20.0, 720, 1280)
    assert portrait["tile_w"] == 40 and portrait["cols"] == 20 and portrait["rows"] == 1
    assert filmstrip.layout(0, 0, 0)["count"] == 1        # broken info never divides by zero


def _project(tmp_path, monkeypatch, seconds=6, sound=True):
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path)
    pid = "timeline-test-1"
    d = projects.path(pid)
    d.mkdir(parents=True)
    subprocess.run([media.ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=s=320x180:r=25:d={seconds}", "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p",
                    str(d / "vorschau.mp4")], check=True)
    if sound:
        sr = 16000
        x = np.zeros(sr * seconds, dtype=np.float32)
        x[sr * 2: sr * 3] = 0.5 * np.sin(np.arange(sr) * 2 * np.pi * 220 / sr)     # loud only in second 2–3
        with wave.open(str(d / "ton.wav"), "wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr)
            f.writeframes((x * 32767).astype(np.int16).tobytes())
    return pid, d


def test_filmstrip_is_built_in_the_background_and_cached(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from PIL import Image
    from editor_app import main
    pid, d = _project(tmp_path, monkeypatch)
    before = {f.name: f.stat().st_mtime_ns for f in d.iterdir()}
    c = TestClient(main.app)
    assert c.get(f"/api/projects/{pid}/timeline/filmstrip.jpg").status_code == 404
    r = c.get(f"/api/projects/{pid}/timeline/filmstrip").json()
    assert r["status"] in ("working", "ready")            # answers at once
    import time
    for _ in range(100):
        r = c.get(f"/api/projects/{pid}/timeline/filmstrip").json()
        if r["status"] != "working":
            break
        time.sleep(0.1)
    assert r["status"] == "ready", r
    assert (r["step"], r["count"], r["cols"], r["rows"], r["tile_w"], r["tile_h"]) == (1, 6, 6, 1, 128, 72)
    img = c.get(f"/api/projects/{pid}/timeline/filmstrip.jpg")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    with Image.open(d / "cache" / "filmstrip.jpg") as im:
        assert im.size == (6 * 128, 72)
        tiles = [np.asarray(im.crop((k * 128, 0, (k + 1) * 128, 72)).convert("L"), dtype=np.float32) for k in range(6)]
    assert all(tl.std() > 10 for tl in tiles)             # every tile holds a real frame, none is black
    assert np.abs(tiles[0] - tiles[5]).mean() > 2         # and they are different moments of the video
    # the media of the project is untouched, a second call uses the cache
    assert {f.name: f.stat().st_mtime_ns for f in d.iterdir() if f.name in before} == before
    stamp = (d / "cache" / "filmstrip.jpg").stat().st_mtime_ns
    assert c.get(f"/api/projects/{pid}/timeline/filmstrip").json() == r
    assert (d / "cache" / "filmstrip.jpg").stat().st_mtime_ns == stamp


def test_filmstrip_without_preview_video(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path)
    projects.path("timeline-test-2").mkdir(parents=True)
    assert filmstrip.status("timeline-test-2") == {"status": "missing"}
    assert filmstrip.waveform("timeline-test-2") == {"rate": 100, "count": 0, "peaks": ""}


def test_waveform_peaks(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from editor_app import main
    pid, d = _project(tmp_path, monkeypatch)
    r = TestClient(main.app).get(f"/api/projects/{pid}/timeline/waveform").json()
    pk = np.frombuffer(base64.b64decode(r["peaks"]), dtype=np.uint8)
    assert r["rate"] == 100 and r["count"] == len(pk) == 600
    assert pk[:195].max() == 0 and pk[305:].max() == 0 and pk[205:295].min() > 200    # loud only in second 2–3
    cached = json.loads((d / "cache" / "waveform.json").read_text())
    assert cached["peaks"] == r["peaks"]
    assert filmstrip.waveform(pid) == r                   # from the cache


def test_waveform_reads_stereo_and_other_rates(tmp_path):
    sr = 44100
    x = np.zeros((sr, 2), dtype=np.int16)
    x[sr // 2:, 0] = 20000
    f = tmp_path / "s.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(x.tobytes())
    pk = filmstrip.peaks(f)
    assert len(pk) == 100 and pk[:49].max() == 0 and pk[51:].min() > 200


def test_cut_first_then_texts_and_effects(monkeypatch):
    # her wish 15 Dec: texts and effects come only after the cut is finished
    t = transcript(words_of("one two three four five six seven eight"))
    db = _store(monkeypatch, t)
    called = []
    monkeypatch.setattr(cutstore, "auto_animations", lambda pid: called.append(pid))
    assert cutstore.view("p")["cutlist"]["cut_done"] is True          # older projects: as before
    db["cl"]["cut_done"] = False                                      # a new YouTube project starts here
    assert cutstore.view("p")["cutlist"]["cut_done"] is False
    v = cutstore.set_cut_done("p", True)
    assert v["cutlist"]["cut_done"] is True
    import time
    for _ in range(50):
        if called:
            break
        time.sleep(0.02)
    assert called == ["p"]                                            # suggestions are made now, on the finished cut
    v = cutstore.set_cut_done("p", False)
    assert v["cutlist"]["cut_done"] is False and called == ["p"]
    assert not v["can_undo"]                                          # the step itself is no undo step


def test_undo_this_cut_on_a_word_inside_a_time_cut_opens_the_time_cut(monkeypatch):
    # her report: "Give me" was removed by a cut on the timeline; "Undo this cut" on the word did nothing
    t = transcript(words_of("give me one minute and I will change"))
    _store(monkeypatch, t)
    w = cuts.flat_words(t)
    v = cutstore.set_time_cuts("p", [[0.0, w[1]["e"] + 0.02]])
    assert v["evaluation"]["flags"][0] and v["evaluation"]["flags"][1]
    v = cutstore.set_words("p", [0], False)                 # undo only "give"
    assert v["evaluation"]["flags"][0] is None and v["evaluation"]["flags"][1]
    v = cutstore.set_words("p", [1], False)
    assert v["evaluation"]["flags"][:2] == [None, None]
    assert all(e <= w[0]["s"] or s >= w[1]["e"] for s, e in v["cutlist"].get("time_cuts", []))
    v = cutstore.undo("p")                                  # one step back: "me" is cut again
    assert v["evaluation"]["flags"][1]
