"""Projects of the mode "Give me 1 minute": upload (video + SRT) → plan → test stills → her approval → render.

Everything of one project lives in daten/give-minute/<id>/. The uploaded video is only ever read.
Order is enforced here, not only in the UI: no stills without a plan, no render without her approval of the
stills that belong to the current plan (any change to the plan takes the approval away again).
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image

from .. import fsutil, media
from ..config import ROOT
from ..errors import UserError
from . import analysis, builders, extras, masks, planner, render, sound, srt

BASE = ROOT / "daten" / "give-minute"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_FILE = 20 * 1024 ** 3
MAX_SECONDS = 180                 # the mode is for ~1-minute videos
PREVIEW_W = 1280
N_STILLS = 12

_lock = threading.RLock()
_q: "queue.Queue[tuple[str, str]]" = queue.Queue()
_worker: threading.Thread | None = None


def pdir(sid: str) -> Path:
    if not re.fullmatch(r"[\w-]+", sid or "") or sid in ("history", "feedback_rules"):
        raise UserError("Unknown project.")
    return BASE / sid


def load(sid: str) -> dict:
    f = pdir(sid) / "state.json"
    if not f.exists():
        raise UserError("Unknown project.")
    with _lock:
        st = json.loads(f.read_text(encoding="utf-8"))
    job = st.get("job") or {}
    if job.get("status") in ("waiting", "running") and (_worker is None or not _worker.is_alive()):
        job.update(status="error", error="The app was restarted while working – please press the button again.")
    st["sid"] = sid
    return st


def save(sid: str, st: dict) -> dict:
    with _lock:
        d = pdir(sid)
        d.mkdir(parents=True, exist_ok=True)
        fsutil.write_text(d / "state.json", json.dumps({k: v for k, v in st.items() if k != "sid"}, ensure_ascii=False, indent=1))
    st["sid"] = sid
    return st


def update(sid: str, fn) -> dict:
    with _lock:
        st = load(sid)
        fn(st)
        return save(sid, st)


def create(name: str = "") -> dict:
    sid = f"g{int(time.time() * 1000)}"
    return save(sid, {"name": (name or "").strip()[:80] or time.strftime("Video %d %b %Y"), "created": time.time(),
                      "video": None, "srt": None, "words": [], "words_source": "", "plan": None, "sound": "none",
                      "stills": None, "approved": False, "result": None, "extras": None, "photo": None, "job": {}})


def list_all() -> list[dict]:
    out = []
    if BASE.exists():
        for d in sorted(BASE.iterdir(), reverse=True):
            if (d / "state.json").exists():
                try:
                    st = load(d.name)
                except (UserError, ValueError):
                    continue
                out.append({"sid": d.name, "name": st["name"], "created": st.get("created", 0),
                            "has_video": bool(st.get("video")), "done": bool(st.get("result"))})
    return out


def delete(sid: str) -> None:
    import shutil
    d = pdir(sid)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def view(sid: str) -> dict:
    """What the UI needs (no word list, no timeline entries)."""
    st = load(sid)
    plan = st.get("plan")
    out = {k: st.get(k) for k in ("sid", "name", "video", "srt", "words_source", "sound", "stills", "approved", "result",
                                  "extras", "photo", "job")}
    out["n_words"] = len(st.get("words") or [])
    if plan:
        dur = st["video"]["info"]["duration"] if st.get("video") else 60.0
        out["plan"] = {"rows": planner.table(plan["rows"]), "source": plan["source"], "notes": plan.get("notes", []),
                       "topic": plan.get("topic", ""), "checks": planner.check(plan["rows"], dur, [h for h in planner.history() if h.get("sid") != sid]),
                       "menu": menu()}
    else:
        out["plan"] = None
    from .. import claude
    out["claude"] = claude.available()
    return out


def menu() -> list[dict]:
    from . import effects
    out = []
    for t, (_layer, label) in effects.TYPES.items():
        if t in ("timer", "punch"):
            continue
        for v in (effects.CUTAWAY_VARIANTS if t == "cutaway" else builders.VARIANTS.get(t, [""])):
            out.append({"type": t, "variant": v, "label": label + (f" · {v.replace('_', ' + ')}" if v else "")})
    return out


# ---------------------------------------------------------------- uploads

def write_chunk(sid: str, upload_id: str, offset: int, data: bytes) -> int:
    if not re.fullmatch(r"[\w-]{4,64}", upload_id):
        raise UserError("Bad upload.")
    f = pdir(sid) / f"{upload_id}.part"
    f.parent.mkdir(parents=True, exist_ok=True)
    size = f.stat().st_size if f.exists() else 0
    if offset != size:
        return size
    if size + len(data) > MAX_FILE:
        f.unlink(missing_ok=True)
        raise UserError("This video is larger than 20 GB.")
    with f.open("ab") as fh:
        fh.write(data)
    return size + len(data)


def _reset(st: dict, plan: bool = True) -> None:
    if plan:
        st["plan"] = None
    st["stills"] = None
    st["approved"] = False


def finish_upload(sid: str, upload_id: str, name: str) -> dict:
    d = pdir(sid)
    part = d / f"{upload_id}.part"
    ext = Path(name).suffix.lower()
    if not part.exists():
        raise UserError("Upload not found – please try again.")
    if ext not in VIDEO_EXT:
        part.unlink(missing_ok=True)
        raise UserError("Please upload a video (mp4, mov, m4v, mkv).")
    dst = d / f"original{ext}"
    for old in d.glob("original.*"):
        old.unlink(missing_ok=True)
    fsutil.replace(part, dst)
    try:
        info = media.probe(dst)
    except UserError:
        dst.unlink(missing_ok=True)
        raise
    if info["duration"] > MAX_SECONDS:
        dst.unlink(missing_ok=True)
        raise UserError(f"This video is {info['duration'] / 60:.1f} minutes long. This mode is made for videos of about 1 minute "
                        f"(up to {MAX_SECONDS // 60} minutes).")
    for f in ("analysis.json", "heard.json"):
        (d / f).unlink(missing_ok=True)
    import shutil
    shutil.rmtree(d / "masks", ignore_errors=True)

    def fn(st):
        st["video"] = {"file": dst.name, "name": name, "info": info}
        st["result"] = None
        _reset(st)
    return update(sid, fn)


def set_srt(sid: str, name: str, data: bytes) -> dict:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    entries = srt.parse(text)
    if not entries:
        raise UserError("No subtitles were found in this file. Please upload the .srt file of the video.")
    ws = srt.words(entries)
    d = pdir(sid)
    fsutil.write_text(d / "subtitles.srt", text)

    def fn(st):
        st["srt"] = {"name": name, "entries": len(entries)}
        st["words"] = ws
        st["words_source"] = "srt"
        _reset(st)
    return update(sid, fn)


def set_photo(sid: str, name: str, data: bytes) -> dict:
    ext = Path(name).suffix.lower()
    if ext not in PHOTO_EXT:
        raise UserError("Please upload a photo (jpg, png, webp).")
    d = pdir(sid)
    for old in d.glob("photo.*"):
        old.unlink(missing_ok=True)
    part = d / f"photo.part{ext}"
    part.write_bytes(data)
    try:
        Image.open(part).verify()
    except Exception as exc:  # noqa: BLE001
        part.unlink(missing_ok=True)
        raise UserError("This photo could not be read.") from exc
    fsutil.replace(part, d / f"photo{ext}")
    return update(sid, lambda st: st.update(photo={"file": f"photo{ext}", "name": name}))


def file(sid: str, name: str) -> Path:
    if not re.fullmatch(r"[\w.-]+", name) or name in ("state.json",) or ".." in name:
        raise UserError("Unknown file.")
    f = pdir(sid) / name
    if not f.exists():
        raise UserError("This file does not exist (any more).")
    return f


# ---------------------------------------------------------------- her changes to the plan

def _need_plan(st: dict) -> dict:
    if not st.get("plan"):
        raise UserError("There is no plan yet – please press \"Suggest a plan\" first.")
    return st["plan"]


def _row(plan: dict, rid: str) -> dict:
    r = next((r for r in plan["rows"] if r["id"] == rid), None)
    if r is None:
        raise UserError("This row does not exist (any more).")
    return r


def edit_row(sid: str, rid: str, action: str, typ: str = "", variant: str = "", note: str = "") -> dict:
    """accept / delete / restore / swap. Deleting and swapping are remembered in feedback_rules.json."""
    def fn(st):
        plan = _need_plan(st)
        r = _row(plan, rid)
        dur = st["video"]["info"]["duration"]
        before = planner.kind(r)
        if action == "accept":
            r["status"] = "accepted"
            return
        if r["type"] == "hook" and action in ("swap", "delete"):
            raise UserError("The hook always uses the fixed hook template of the series.")
        if action == "delete":
            r["status"] = "deleted"
            planner.add_feedback({"action": "delete", "from": before, "spoken": r["spoken"], "note": note})
        elif action == "restore":
            r["status"] = "proposed"
        elif action == "swap":
            if not any(m["type"] == typ and m["variant"] == (variant or "") for m in menu()):
                raise UserError("This effect does not exist.")
            planner.swap(plan, st["words"], dur, rid, typ, variant or "")
            planner.add_feedback({"action": "swap", "from": before, "to": f"{typ}/{variant}" if typ == "cutaway" else typ,
                                  "spoken": r["spoken"], "note": note})
        else:
            raise UserError("Unknown action.")
        _reset(st, plan=False)
    return update(sid, fn)


def accept_all(sid: str) -> dict:
    def fn(st):
        for r in _need_plan(st)["rows"]:
            if r.get("status") == "proposed":
                r["status"] = "accepted"
    return update(sid, fn)


def add_note(sid: str, note: str) -> dict:
    """Free feedback ("too many sounds", "staying instead of saying", "text gone too fast") → learned."""
    note = (note or "").strip()[:300]
    if not note:
        raise UserError("Please write what you would like to change.")
    planner.add_feedback({"action": "note", "note": note})

    def fn(st):
        st.setdefault("notes", []).append(note)
        fixed = planner.correct(st.get("words") or [])
        if st.get("plan") and fixed != st["words"]:          # a word correction: show it in this plan right away
            st["words"] = fixed
            for r in st["plan"]["rows"]:
                r["spoken"] = builders.text(fixed[r["w0"]:r["w1"] + 1])
            st["plan"]["rows"] = planner.finish(st["plan"]["rows"], fixed, st["video"]["info"]["duration"],
                                                builders.find_hook(fixed))
            _reset(st, plan=False)
    return update(sid, fn)


def set_sound(sid: str, mode: str) -> dict:
    if mode not in sound.MODES:
        raise UserError("Unknown sound setting.")
    return update(sid, lambda st: st.update(sound=mode))


def approve(sid: str, yes: bool = True) -> dict:
    def fn(st):
        _need_plan(st)
        if yes and not st.get("stills"):
            raise UserError("Please make the test stills first and look at them – then you can approve.")
        st["approved"] = bool(yes)
    return update(sid, fn)


# ---------------------------------------------------------------- jobs

def _set_job(sid: str, **kw) -> None:
    def fn(st):
        job = st.get("job") or {}
        job.update(kw)
        st["job"] = job
    update(sid, fn)


def enqueue(sid: str, kind: str) -> dict:
    global _worker
    st = load(sid)
    if not st.get("video"):
        raise UserError("Please upload the video first.")
    if kind == "plan" and not st.get("words"):
        raise UserError("Please upload the subtitle file (.srt) of the video first.")
    if kind in ("stills", "render"):
        _need_plan(st)
    if kind == "render" and not st.get("approved"):
        raise UserError("The full video is only rendered after your OK. Please look at the test stills and approve them.")
    job = st.get("job") or {}
    if job.get("status") in ("waiting", "running"):
        raise UserError("This project is already being worked on – please wait.")
    media.CANCEL.discard(f"gm1:{sid}")
    _set_job(sid, kind=kind, status="waiting", progress=0.0, message="Waiting …", error=None)
    _q.put((sid, kind))
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_work, daemon=True, name="give-minute")
        _worker.start()
    return view(sid)


def cancel(sid: str) -> dict:
    media.CANCEL.add(f"gm1:{sid}")
    return view(sid)


JOBS = {}


def _work() -> None:
    while True:
        sid, kind = _q.get()
        media.set_job(f"gm1:{sid}")
        try:
            _set_job(sid, status="running", message="Starting …")
            JOBS[kind](sid)
            _set_job(sid, status="done", progress=1.0, message="Done")
        except media.Cancelled:
            _set_job(sid, status="cancelled", message="Cancelled")
        except UserError as exc:
            _set_job(sid, status="error", error=str(exc), message="")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            _set_job(sid, status="error", error=f"Something went wrong: {exc}", message="")
        finally:
            media.set_job(None)
            media.CANCEL.discard(f"gm1:{sid}")


def _progress(sid: str, a: float, b: float, msg: str):
    last = [-1.0]

    def p(f: float):
        media.check_cancel()
        v = a + (b - a) * max(0.0, min(1.0, f))
        if v - last[0] >= 0.01 or f >= 1:
            last[0] = v
            _set_job(sid, progress=round(v, 3), message=msg)
    return p


def _video(st: dict) -> tuple[Path, dict]:
    return pdir(st["sid"]) / st["video"]["file"], st["video"]["info"]


def _analysis(sid: str, st: dict, a: float, b: float) -> dict:
    f = pdir(sid) / "analysis.json"
    if f.exists():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if data.get("version") == analysis.VERSION:
                return data
        except ValueError:
            pass
    video, info = _video(st)
    data = analysis.analyse(video, info, _progress(sid, a, b, "Looking where your face is …"))
    fsutil.write_text(f, json.dumps(data))
    return data


def _heard(sid: str, st: dict, a: float, b: float) -> tuple[list[dict] | None, str]:
    """Real word times from the app's speech recognition; (None, reason) when that is not possible here."""
    d = pdir(sid)
    f = d / "heard.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8")), ""
        except ValueError:
            pass
    video, info = _video(st)
    if not info.get("has_audio"):
        return None, "the video has no sound"
    try:
        wav = d / "audio16k.wav"
        media.extract_audio(video, wav, info, _progress(sid, a, a + (b - a) * 0.2, "Listening to the words …"))
        _set_job(sid, progress=round(a + (b - a) * 0.3, 3), message="Listening to the words …")
        heard = srt.whisper_words(wav, d / "whisper", "en")
        wav.unlink(missing_ok=True)
        if not heard:
            return None, "no words were recognised"
        fsutil.write_text(f, json.dumps(heard))
        return heard, ""
    except media.Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 – the plan still works with estimated times
        return None, str(exc)[:160]


def make_plan(sid: str) -> None:
    st = load(sid)
    info = st["video"]["info"]
    data = _analysis(sid, st, 0.0, 0.45)
    words = srt.words(srt.parse((pdir(sid) / "subtitles.srt").read_text(encoding="utf-8")))
    heard, why = _heard(sid, st, 0.45, 0.8)
    notes: list[str] = []
    source = "srt"
    if heard:
        words, share = srt.align(words, heard)
        source = "heard"
        if share < 0.6:
            notes.append(f"Only {share * 100:.0f} % of the subtitle words were found in the sound – some word times are estimated.")
    else:
        notes.append("Word times are estimated from the subtitle file (speech recognition was not available: "
                     f"{why}). Texts may appear a moment too early or late – check the stills.")
    _set_job(sid, progress=0.85, message="Thinking about the effects …")
    plan = planner.plan(words, info["duration"], sid=sid)
    plan["notes"] = plan.get("notes", []) + notes + list(data.get("warnings") or [])

    def fn(s):
        s["words"] = planner.correct(words)
        s["words_source"] = source
        s["plan"] = plan
        _reset(s, plan=False)
    update(sid, fn)


def _renderer(sid: str, st: dict, width: int | None = None):
    video, info = _video(st)
    inf = dict(info)
    if width and width < info["width"]:
        inf["width"] = width
        inf["height"] = int(round(info["height"] * width / info["width"] / 2)) * 2
    data = json.loads((pdir(sid) / "analysis.json").read_text(encoding="utf-8")) if (pdir(sid) / "analysis.json").exists() \
        else _analysis(sid, st, 0.0, 0.2)
    faces, dark = analysis.load(data, inf["width"], inf["height"])
    plan = st["plan"]
    tl = planner.timeline(plan["rows"], info["duration"], plan.get("hook_end"))
    ms = masks.MaskStore(pdir(sid) / "masks", video, info)
    return video, inf, tl, ms, render.Renderer(tl, inf["width"], inf["height"], info["fps"], info["duration"], faces, dark, ms)


def make_stills(sid: str) -> None:
    """8–16 test stills as one tile (1280 px wide frames), one at every change of effect."""
    st = load(sid)
    video, inf, tl, ms, r = _renderer(sid, st, PREVIEW_W)
    info = st["video"]["info"]
    times = render.still_times(tl, info["duration"], N_STILLS)
    need = set(r.mask_frames())
    frames = [fi for fi in (int(round(t * info["fps"])) for t in times) if fi in need]
    ms.ensure(frames, _progress(sid, 0.05, 0.5, "Cutting you out for the giant words …"))
    p = _progress(sid, 0.5, 0.95, "Making the test stills …")
    d = pdir(sid)
    stamp = int(time.time())
    for old in list(d.glob("still_*.jpg")) + list(d.glob("stills_*.jpg")):
        old.unlink(missing_ok=True)
    imgs, labels, files = [], [], []
    for i, t in enumerate(times):
        img = render.still(video, inf, r, t)
        if img is None:
            continue
        imgs.append(img)
        labels.append(f"{int(t // 60)}:{t % 60:04.1f}")
        name = f"still_{stamp}_{i:02d}.jpg"
        Image.fromarray(img).save(d / name, quality=88)
        files.append({"t": t, "file": name})
        p((i + 1) / len(times))
    if not imgs:
        raise UserError("No stills could be made from this video.")
    tile = f"stills_{stamp}.jpg"
    render.tile(imgs, labels, cols=4, cell_w=640).save(d / tile, quality=88)

    def fn(s):
        s["stills"] = {"tile": tile, "frames": files, "missing_masks": r.missing_masks, "made": stamp}
        s["approved"] = False
    update(sid, fn)


def checks(info: dict, out_info: dict, size: int) -> list[dict]:
    """Acceptance before export: length = original, picture size and rate = original, sound there, file size."""
    mb_min = size / 1e6 / max(1.0, out_info["duration"]) * 60
    return [
        {"name": "Length like the original", "ok": abs(out_info["duration"] - info["duration"]) < 0.08,
         "value": f"{out_info['duration']:.2f} s (original {info['duration']:.2f} s)"},
        {"name": "Picture size like the original", "ok": (out_info["width"], out_info["height"]) == (info["width"], info["height"]),
         "value": f"{out_info['width']}×{out_info['height']}"},
        {"name": "Frames per second like the original", "ok": abs(out_info["fps"] - info["fps"]) < 0.01, "value": f"{out_info['fps']:.2f}"},
        {"name": "Sound", "ok": bool(out_info.get("has_audio")) == bool(info.get("has_audio")),
         "value": "there" if out_info.get("has_audio") else "none"},
        {"name": "File size", "ok": True, "value": f"{size / 1e6:.0f} MB ({mb_min:.0f} MB per minute)"},
    ]


def render_final(sid: str) -> None:
    st = load(sid)
    if not st.get("approved"):
        raise UserError("The full video is only rendered after your OK.")
    video, info, tl, ms, r = _renderer(sid, st)
    d = pdir(sid)
    ms.ensure(r.mask_frames(), _progress(sid, 0.0, 0.45, "Cutting you out for the giant words …"))
    stem = re.sub(r"[^\w-]+", "_", Path(st["video"]["name"]).stem)[:40] or "video"
    out = d / f"{stem}_give-me-1-minute.mp4"
    res = render.render(video, out, info, r, _progress(sid, 0.45, 0.9, "Rendering the video …"))
    out_info = media.probe(out)
    result = {"video": out.name, "checks": checks(info, out_info, out.stat().st_size), "missing_masks": res.get("missing_masks", 0),
              "sound": None, "made": int(time.time())}
    mode = st.get("sound", "none")
    if mode != "none":
        _set_job(sid, progress=0.91, message="Adding music …")
        out2 = d / f"{stem}_give-me-1-minute_{'music' if mode == 'music' else 'music-sounds'}.mp4"
        lrn = planner.learned()
        info2 = sound.add_to_video(out, out2, mode, tl, info["duration"], st["plan"].get("hook_end") or 4.0, lrn["fewer_sounds"])
        result["sound"] = {"file": out2.name, "mode": mode, "sounds": info2.get("sounds", 0), "per_minute": info2.get("per_minute", 0)}
    planner.add_history(sid, st["plan"].get("topic", ""), [x for x in st["plan"]["rows"] if x.get("status") != "deleted"])
    update(sid, lambda s: s.update(result=result))
    make_extras(sid, 0.94, 1.0)


def make_extras(sid: str, a: float = 0.0, b: float = 1.0) -> None:
    """Thumbnail (her photo if she uploaded one, otherwise a frame of this video) + texts."""
    st = load(sid)
    plan = _need_plan(st)
    d = pdir(sid)
    video, info = _video(st)
    _set_job(sid, progress=round(a + (b - a) * 0.1, 3), message="Making the thumbnail …")
    words = st["words"]
    hook = builders.find_hook(words)
    src = "photo"
    face_cx = None
    if st.get("photo"):
        photo = Image.open(d / st["photo"]["file"])
    else:
        src = "frame"
        t = min(info["duration"] * 0.5, max(0.0, (plan.get("hook_end") or 4.0) + 1.0))
        fr = analysis.frame_at(video, t, info["width"], info["height"])
        if fr is None:
            raise UserError("No frame could be read from the video for the thumbnail.")
        photo = Image.fromarray(fr)
        f = pdir(sid) / "analysis.json"
        if f.exists():
            faces, _dark = analysis.load(json.loads(f.read_text(encoding="utf-8")), info["width"], info["height"])
            x, _y, w, _h = faces.at(t)
            face_cx = (x + w / 2) / info["width"]
    img = extras.thumbnail(photo, plan.get("topic") or "", extras.promise_lines(words, hook), face_cx=face_cx)
    meta = extras.save_thumbnail(img, d / "thumbnail.jpg")
    _set_job(sid, progress=round(a + (b - a) * 0.6, 3), message="Writing title and description …")
    tx = extras.texts(plan.get("topic") or st["name"], builders.text(words))
    update(sid, lambda s: s.update(extras={"thumbnail": "thumbnail.jpg", "thumb_source": src, "thumb": meta, "made": int(time.time()), **tx}))


JOBS.update(plan=make_plan, stills=make_stills, render=render_final, extras=make_extras)
