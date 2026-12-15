"""The mode "Give me 1 minute" inside a project (Effects tab): plan → test stills → her approval → render.

Picture and words come from the project (see `source`): the video with her cuts applied, the transcript without
the struck words. Everything of this mode lives in <project>/gm1/. The original video is only ever read.
Order is enforced here, not only in the UI: no stills without a plan, no render without her approval of the
stills that belong to the current plan (any change to the plan takes the approval away again), and nothing at
all with a plan that was made for an older cut.
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
import traceback
from pathlib import Path

from PIL import Image

from .. import fsutil, media, projects
from ..errors import UserError
from . import analysis, builders, extras, masks, planner, preview, render, sound, source

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_SECONDS = 180                 # the mode is for ~1-minute videos
PREVIEW_W = 1280
N_STILLS = 12
COMBINED = ["Your cuts from the Cut tab (the parts that stay, in original size)"]
NOT_COMBINED = ["Stickers and text effects of this Effects tab", "Subtitles and highlighted words",
                "Time-lapse ranges", "Automatic zoom at cuts", "Sound polish (loudness, noise)"]

_lock = threading.RLock()
_q: "queue.Queue[tuple[str, str]]" = queue.Queue()
_worker: threading.Thread | None = None


def pdir(sid: str) -> Path:
    """sid = the project id. Folder of this mode inside the project."""
    return projects.path(sid, "gm1")


def _empty() -> dict:
    return {"video": None, "words": [], "words_source": "", "plan": None, "sound": "none", "stills": None,
            "approved": False, "result": None, "extras": None, "photo": None, "job": {}, "based_on": None}


def load(sid: str) -> dict:
    projects.load(sid)                                  # unknown project → error
    f = pdir(sid) / "state.json"
    with _lock:
        st = {**_empty(), **(json.loads(f.read_text(encoding="utf-8")) if f.exists() else {})}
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


def stale(sid: str, st: dict | None = None) -> bool:
    """True when the cuts (or struck words) changed after the plan was made: its words and times no longer fit."""
    st = st or load(sid)
    if not st.get("plan") or not st.get("based_on"):
        return False
    try:
        return source.state(sid)["sig"] != st["based_on"]["sig"]
    except UserError:
        return True


def view(sid: str) -> dict:
    """What the UI needs (no word list, no timeline entries)."""
    st = load(sid)
    plan = st.get("plan")
    out = {k: st.get(k) for k in ("sid", "video", "words_source", "sound", "stills", "approved", "result",
                                  "extras", "photo", "job", "based_on")}
    out["n_words"] = len(st.get("words") or [])
    out["combined"], out["not_combined"] = COMBINED, NOT_COMBINED
    try:
        cur = source.state(sid)
        out["source"] = {"ready": True, "duration": cur["duration"], "cuts": cur["cuts"],
                         "original_duration": round(cur["info"]["duration"], 3),
                         "width": cur["info"]["width"], "height": cur["info"]["height"],
                         "too_long": cur["duration"] > MAX_SECONDS, "other_effects": other_effects(sid)}
        out["stale"] = bool(plan and st.get("based_on") and cur["sig"] != st["based_on"]["sig"])
    except UserError as exc:
        out["source"] = {"ready": False, "reason": str(exc)}
        out["stale"] = bool(plan)
    if plan:
        dur = st["video"]["info"]["duration"] if st.get("video") else 60.0
        rows = planner.table(plan["rows"])
        for r in rows:                                  # where the player jumps to / which picture shows the row best
            r["t1"] = round(min(r["t1"], dur), 2)
            r["still_t"] = round(max(r["t0"], r["t1"] - 0.12), 2)
            src = next(x for x in plan["rows"] if x["id"] == r["id"])
            ws = st["words"][src["w0"]:src["w1"] + 1] if st.get("words") else []
            r["spoken_t0"] = round(ws[0]["s"], 2) if ws else r["t0"]       # when the words are really said
            r["spoken_t1"] = round(ws[-1]["e"], 2) if ws else r["t1"]
        out["plan"] = {"rows": rows, "source": plan["source"], "notes": plan.get("notes", []),
                       "topic": plan.get("topic", ""), "llm": plan.get("llm"), "checks": planner.check(plan["rows"], dur, [h for h in planner.history() if h.get("sid") != sid]),
                       "menu": menu(),
                       "timer": {"t0": planner.timer_start(plan), "off": bool((plan.get("timer") or {}).get("off")),
                                 "own": (plan.get("timer") or {}).get("t0") is not None, "auto": plan.get("hook_end")}}
    else:
        out["plan"] = None
    out["preview"] = None if out["stale"] else preview.status(sid, st)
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


def other_effects(sid: str) -> int:
    """How many effects of the normal Effects tab are switched on (they are not part of this mode's video)."""
    from .. import cutstore
    try:
        cl = cutstore.view(sid)["cutlist"]
    except Exception:  # noqa: BLE001
        return 0
    return sum(1 for o in cl.get("overlays", []) if o.get("on", True)) + len(cl.get("speed", []))


def _reset(st: dict, plan: bool = True) -> None:
    if plan:
        st["plan"] = None
    st["stills"] = None
    st["approved"] = False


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


def _fresh(sid: str, st: dict) -> None:
    if stale(sid, st):
        raise UserError("The cut of this video has changed since the plan was made, so words and times no longer fit. "
                        "Please press \"Suggest a new plan\".")


def _row(plan: dict, rid: str) -> dict:
    r = next((r for r in plan["rows"] if r["id"] == rid), None)
    if r is None:
        raise UserError("This row does not exist (any more).")
    return r


def edit_row(sid: str, rid: str, action: str, typ: str = "", variant: str = "", note: str = "") -> dict:
    """accept / delete / restore / swap. Deleting and swapping are remembered in feedback_rules.json."""
    def fn(st):
        plan = _need_plan(st)
        _fresh(sid, st)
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
    st = update(sid, fn)
    if action != "accept":                                # the pictures changed → the preview of that part is redone
        r = next((r for r in st["plan"]["rows"] if r["id"] == rid), None)
        preview.request(sid, r["t0"] if r else None)
    return st


def edit_time(sid: str, rid: str, start: float | None = None, end: float | None = None, snap: bool = False) -> dict:
    """Her own start / stop time for a row (or back to the spoken words with snap). Only the preview parts that
    this touches are made again."""
    def fn(st):
        plan = _need_plan(st)
        _fresh(sid, st)
        planner.retime(plan, st["words"], st["video"]["info"]["duration"], rid, start, end, snap)
        _reset(st, plan=False)
    st = update(sid, fn)
    r = next((r for r in st["plan"]["rows"] if r["id"] == rid), None)
    preview.request(sid, r["t0"] if r else None)
    return st


def edit_text(sid: str, rid: str, text: str) -> dict:
    """Her own text for a row (*word* = the big word; empty = her spoken words again)."""
    def fn(st):
        plan = _need_plan(st)
        _fresh(sid, st)
        planner.retext(plan, st["words"], st["video"]["info"]["duration"], rid, text)
        _reset(st, plan=False)
    st = update(sid, fn)
    r = next((r for r in st["plan"]["rows"] if r["id"] == rid), None)
    preview.request(sid, r["t0"] if r else None)
    return st


def edit_look(sid: str, rid: str, scale: float | None = None, dx: float | None = None, dy: float | None = None,
              reset: bool = False, piece: str = "") -> dict:
    """Her own size / position for a row."""
    def fn(st):
        plan = _need_plan(st)
        _fresh(sid, st)
        planner.relook(plan, st["words"], st["video"]["info"]["duration"], rid, scale, dx, dy, reset, piece)
        _reset(st, plan=False)
    st = update(sid, fn)
    r = next((r for r in st["plan"]["rows"] if r["id"] == rid), None)
    preview.request(sid, r["t0"] if r else None)
    return st


def edit_timer(sid: str, t0: float | None = None, off: bool | None = None, reset: bool = False) -> dict:
    """When the countdown (the seconds bottom right) starts, or switch it off."""
    def fn(st):
        plan = _need_plan(st)
        _fresh(sid, st)
        planner.set_timer(plan, st["video"]["info"]["duration"], t0, off, reset)
        _reset(st, plan=False)
    st = update(sid, fn)
    preview.request(sid, planner.timer_start(st["plan"]))
    return st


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
    st = update(sid, fn)
    preview.request(sid)
    return st


def set_sound(sid: str, mode: str) -> dict:
    if mode not in sound.MODES:
        raise UserError("Unknown sound setting.")
    return update(sid, lambda st: st.update(sound=mode))


def approve(sid: str, yes: bool = True) -> dict:
    def fn(st):
        _need_plan(st)
        if yes:
            _fresh(sid, st)
        if yes and not st.get("stills") and not preview.complete(sid, st):
            raise UserError("Please wait until the preview on the left is complete and watch it (or make the test "
                            "stills) – then you can give your OK.")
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
    if kind == "plan":
        cur = source.state(sid)                           # project ready, something left after the cuts
        if cur["duration"] > MAX_SECONDS:
            raise UserError(f"After your cuts this video is {cur['duration'] / 60:.1f} minutes long. This mode is made for "
                            f"videos of about 1 minute (up to {MAX_SECONDS // 60} minutes).")
    if kind in ("stills", "render", "extras"):
        _need_plan(st)
        _fresh(sid, st)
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


def worker_alive() -> bool:
    return _worker is not None and _worker.is_alive()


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


def make_plan(sid: str) -> None:
    cur = source.state(sid)
    d = pdir(sid)
    video, info, fresh_cut = source.ensure_cut(sid, d, cur, _progress(sid, 0.0, 0.4, "Preparing your cut video (clean, original size) …"))
    if fresh_cut:                                         # other pictures now → face track and masks are void
        import shutil
        (d / "analysis.json").unlink(missing_ok=True)
        shutil.rmtree(d / "masks", ignore_errors=True)
    update(sid, lambda s: s.update(video={"file": video.name, "name": cur["name"], "info": info}))
    st = load(sid)
    data = _analysis(sid, st, 0.4, 0.85)
    words = source.words(sid, cur)
    if len(words) < 8:
        raise UserError("The transcript of this project has too few words for an effect plan.")
    _set_job(sid, progress=0.88, message="Thinking about the effects …")
    plan = planner.plan(words, info["duration"], sid=sid)
    # whoever wrote the plan: every row is put on the spoken words again and checked against them
    moved = planner.reanchor(plan, planner.correct(words), info["duration"])
    flagged = sum(1 for r in plan["rows"] if r.get("flags"))
    plan["notes"] = plan.get("notes", []) + list(data.get("warnings") or []) \
        + ([f"{len(moved)} row(s) were put back on the spoken words."] if moved else []) \
        + ([f"{flagged} row(s) do not fit the spoken words exactly – they are marked ⚠ in the table."] if flagged else [])

    def fn(s):
        s["words"] = planner.correct(words)
        s["words_source"] = "transcript"
        s["plan"] = plan
        s["based_on"] = {"sig": cur["sig"], "cuts": cur["cuts"], "duration": cur["duration"], "made": int(time.time())}
        s["result"] = None
        _reset(s, plan=False)
    update(sid, fn)
    preview.request(sid)                                  # the player on the left starts filling right away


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
    tl = planner.timeline(plan["rows"], info["duration"], planner.timer_start(plan))
    ms = masks.MaskStore(pdir(sid) / "masks", video, info)
    return video, inf, tl, ms, render.Renderer(tl, inf["width"], inf["height"], info["fps"], info["duration"], faces, dark, ms)


def make_stills(sid: str) -> None:
    """8–16 test stills as one tile (1280 px wide frames), one at every change of effect."""
    st = load(sid)
    _fresh(sid, st)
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
    _fresh(sid, st)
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
    from .. import outbox                                  # also on the Desktop, like every finished video
    nice = f"{st['video']['name']} give me 1 minute {time.strftime('%Y-%m-%d %H-%M')}"
    outbox.save("youtube", out, f"{nice}.mp4")
    if result["sound"]:
        outbox.save("youtube", d / result["sound"]["file"], f"{nice} ({'music' if mode == 'music' else 'music + sounds'}).mp4")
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
    from .. import outbox
    outbox.save("thumbnails", d / "thumbnail.jpg", f"{st['video']['name']} give me 1 minute.jpg")
    _set_job(sid, progress=round(a + (b - a) * 0.6, 3), message="Writing title and description …")
    tx = extras.texts(plan.get("topic") or st["video"]["name"], builders.text(words))
    update(sid, lambda s: s.update(extras={"thumbnail": "thumbnail.jpg", "thumb_source": src, "thumb": meta, "made": int(time.time()), **tx}))


JOBS.update(plan=make_plan, stills=make_stills, render=render_final, extras=make_extras)
