"""Die Web-Schnittstelle zwischen Oberfläche (Browser) und Motor."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, cuts, cutstore, jobs, media, projects, render, transcribe
from .errors import UserError, explain


@asynccontextmanager
async def lifespan(_app: FastAPI):
    jobs.start()
    from . import remote
    remote.apply_keep_awake()
    if not os.environ.get("EDITOR_NO_AUTO_UPDATE"):
        remote.start_auto_update(_anything_running)
    yield


app = FastAPI(title="Carinas Video-Editor", lifespan=lifespan)


@app.exception_handler(UserError)
async def user_error(_req: Request, exc: UserError):
    return JSONResponse({"fehler": str(exc)}, status_code=400)


@app.exception_handler(Exception)
async def any_error(_req: Request, exc: Exception):
    return JSONResponse({"fehler": explain(exc)}, status_code=500)


# ---------- System ----------

@app.get("/api/system")
def system():
    try:
        ff = media.ffmpeg()
        encoder = media.h264_encoder()[1]
    except UserError as e:
        ff, encoder = None, str(e)
    gpu = transcribe.gpu_available()
    disk = shutil.disk_usage(config.PROJECTS_DIR)
    return {
        "ffmpeg": ff is not None,
        "video_encoder": "graphics card (NVENC)" if encoder == "h264_nvenc" else "processor",
        "gpu": gpu,
        "default_model": transcribe.default_model(gpu),
        "models": transcribe.MODEL_CHOICES,
        "modes": config.MODES,
        "disk_free_gb": round(disk.free / 1e9, 1),
    }


# ---------- Projekte ----------

class NewProject(BaseModel):
    name: str = ""
    mode: str
    filename: str
    size: int
    model: str = "auto"
    language: str = "auto"


@app.get("/api/projects")
def list_projects():
    return projects.list_all()


@app.post("/api/projects")
def create_project(body: NewProject):
    if body.model not in transcribe.MODEL_CHOICES:
        raise UserError("Unknown model.")
    if body.language not in ("auto", "de", "en"):
        raise UserError("Language must be automatic, German or English.")
    return projects.create(body.name, body.mode, body.filename, body.size,
                           {"model": body.model, "language": body.language})


class CombineBody(BaseModel):
    name: str = ""
    manual: bool = True  # "Ich schneide selbst": keine automatischen Schnitte
    language: str = "auto"
    model: str = "auto"
    transitions: list[str] = []  # pro Nahtstelle: cut | fade | smoke | cover | flash | zoom | whip


class CombinePlanBody(BaseModel):
    description: str
    names: list[str]


@app.get("/api/combine/transitions")
def combine_transitions():
    from . import combine

    return {"transitions": combine.TRANSITION_LABELS}


@app.post("/api/combine/plan/{engine}")
def combine_plan(engine: str, body: CombinePlanBody):
    from . import combine

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return combine.plan_transitions(body.description, body.names, engine)


@app.post("/api/combine")
def combine_new():
    """Mehrere Videos verbinden: Entwurf anlegen, Clips hochladen (in Reihenfolge), dann verbinden."""
    from . import combine

    return {"draft": combine.new_draft()}


@app.put("/api/combine/{did}/clip/{k}")
async def combine_chunk(did: str, k: int, request: Request, name: str = "clip.mp4", offset: int = 0):
    from . import combine

    return {"uploaded": combine.write_chunk(did, k, name, offset, await request.body())}


@app.get("/api/combine/{did}/progress")
def combine_progress(did: str):
    from . import combine

    return combine.state(did)


@app.post("/api/combine/{did}/stop")
def combine_stop(did: str):
    from . import combine

    return combine.stop(did)


@app.post("/api/combine/{did}/build")
def combine_build(did: str, body: CombineBody):
    from . import combine

    return combine.build(did, body.name, body.manual, body.language, body.model, body.transitions)


class AssistantBody(BaseModel):
    wish: str


@app.post("/api/projects/{pid}/assistant/{engine}")
def assistant_run(pid: str, engine: str, body: AssistantBody):
    """"Sag Claude, was sich ändern soll" – direkt in der App ausgeführt (Effekte, Schnitte, Tempo)."""
    from . import assistant

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return assistant.run(pid, body.wish, engine)


class TimeCutsBody(BaseModel):
    ranges: list[list[float]]


@app.put("/api/projects/{pid}/cuts/time")
def time_cuts(pid: str, body: TimeCutsBody):
    return cutstore.set_time_cuts(pid, body.ranges)


class IdeaReelBody(BaseModel):
    name: str = ""
    idea: str = ""
    seconds: float = 3.0
    language: str = "en"


@app.post("/api/idea-reel")
def idea_reel_new():
    """Reel aus einer Idee: Entwurf anlegen, dann Fotos hochladen, dann bauen."""
    from . import idea_reel

    return {"draft": idea_reel.new_draft()}


@app.put("/api/idea-reel/{did}/photo/{k}")
async def idea_reel_photo(did: str, k: int, request: Request):
    from . import idea_reel

    idea_reel.add_photo(did, k, await request.body())
    return {"ok": True}


@app.post("/api/idea-reel/{did}/build")
def idea_reel_build(did: str, body: IdeaReelBody):
    from . import idea_reel

    if not body.idea.strip():
        raise UserError("Please write your idea – Claude makes the texts from it.")
    return idea_reel.build(did, body.name, body.idea, body.seconds, body.language)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    return projects.load(pid)


@app.put("/api/projects/{pid}/upload")
async def upload_chunk(pid: str, request: Request, offset: int = 0):
    """Das Video kommt in Stücken (z. B. 8 MB), damit auch mehrere GB sicher ankommen."""
    data = await request.body()
    return {"uploaded": projects.write_chunk(pid, offset, data)}


@app.post("/api/projects/{pid}/upload/done")
def upload_done(pid: str):
    p = projects.load(pid)
    f = projects.path(pid, p["original_file"])
    have = f.stat().st_size if f.exists() else 0
    if have != p["size"]:
        raise UserError(f"The video has not fully arrived yet ({have / max(1, p['size']):.0%}).")
    jobs.enqueue(pid)
    return projects.load(pid)


@app.post("/api/projects/{pid}/retry")
def retry(pid: str):
    p = projects.load(pid)
    if p["status"] not in ("fehler", "fertig"):
        raise UserError("The project is still being processed.")
    jobs.enqueue(pid)
    return projects.load(pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    p = projects.load(pid)
    if p["status"] == "arbeitet":
        raise UserError("The project is being processed. Please wait until it is done.")
    projects.delete(pid)
    return {"ok": True}


@app.get("/api/projects/{pid}/transcript")
def get_transcript(pid: str):
    f = projects.path(pid, "transkript.json")
    if not f.exists():
        raise HTTPException(404, "No transcript yet.")
    return json.loads(f.read_text(encoding="utf-8"))


@app.get("/api/projects/{pid}/vorschau.mp4")
def get_proxy(pid: str):
    f = projects.path(pid, "vorschau.mp4")
    if not f.exists():
        raise HTTPException(404, "Preview video not ready yet.")
    return FileResponse(f, media_type="video/mp4")


@app.get("/api/projects/{pid}/bild.jpg")
def get_thumb(pid: str):
    f = projects.path(pid, "bild.jpg")
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg")


# ---------- Schnitte (YouTube-Modus) ----------

class ToggleBody(BaseModel):
    id: str
    active: bool


class WordsBody(BaseModel):
    indices: list[int]
    cut: bool


class PauseBody(BaseModel):
    after: int
    keep: bool


class SettingsBody(BaseModel):
    tempo: str | None = None
    max_gap: float | None = None
    signal_words: list[str] | None = None
    fillers: dict[str, bool] | None = None


class RenderOptionsBody(BaseModel):
    zoom: bool | None = None
    loudness: bool | None = None
    denoise: bool | None = None
    subtitles: str | None = None
    karaoke: bool | None = None
    declick: bool | None = None


class BuzzBody(BaseModel):
    start: int
    end: int
    on: bool


class RenderBody(BaseModel):
    quality: str = "1080"


@app.get("/api/schnitt-optionen")
def cut_options():
    return {"tempo": {k: {"max": v[0], "ziel": v[1]} for k, v in cuts.TEMPO.items()},
            "reasons": cuts.REASON_TEXT, "qualities": render.QUALITIES}


@app.get("/api/projects/{pid}/cuts")
def get_cuts(pid: str):
    return cutstore.view(pid)


@app.post("/api/projects/{pid}/cuts/toggle")
def toggle_cut(pid: str, body: ToggleBody):
    return cutstore.toggle_detection(pid, body.id, body.active)


@app.get("/api/projects/{pid}/effects/versions")
def fx_versions(pid: str):
    return {"versions": [{k: v for k, v in x.items() if k != "overlays"} for x in cutstore.fx_versions(pid)]}


@app.post("/api/projects/{pid}/effects/versions/{index}/restore")
def fx_restore(pid: str, index: int):
    return cutstore.restore_fx_version(pid, index)


@app.post("/api/projects/{pid}/cuts/words")
def cut_words(pid: str, body: WordsBody):
    return cutstore.set_words(pid, body.indices, body.cut)


@app.post("/api/projects/{pid}/cuts/pause")
def cut_pause(pid: str, body: PauseBody):
    return cutstore.set_pause(pid, body.after, body.keep)


@app.put("/api/projects/{pid}/cuts/settings")
def cut_settings(pid: str, body: SettingsBody):
    return cutstore.update_settings(pid, {k: v for k, v in body.model_dump().items() if v is not None})


@app.post("/api/projects/{pid}/cuts/reset")
def cut_reset(pid: str):
    return cutstore.reset(pid)


@app.post("/api/projects/{pid}/cuts/undo")
def cut_undo(pid: str):
    return cutstore.undo(pid)


class CutDoneBody(BaseModel):
    done: bool = True


@app.post("/api/projects/{pid}/cuts/done")
def cut_done(pid: str, body: CutDoneBody):
    return cutstore.set_cut_done(pid, body.done)


# ---------- CapCut-style timeline: redo, restore an automatic cut, filmstrip, waveform ----------
@app.post("/api/projects/{pid}/cuts/redo")
def cut_redo(pid: str):
    return cutstore.redo(pid)


class RestoreRangeBody(BaseModel):
    a: float
    b: float


@app.post("/api/projects/{pid}/cuts/restore-range")
def cut_restore_range(pid: str, body: RestoreRangeBody):
    return cutstore.restore_range(pid, body.a, body.b)


@app.get("/api/projects/{pid}/timeline/filmstrip")
def timeline_filmstrip(pid: str):
    """Thumbnails for the clip track. Answers at once; the picture is made in the background (status "working")."""
    from . import filmstrip
    return filmstrip.status(pid)


@app.get("/api/projects/{pid}/timeline/filmstrip.jpg")
def timeline_filmstrip_image(pid: str):
    from . import filmstrip
    f = filmstrip.image(pid)
    if not f.exists():
        raise HTTPException(404, "The filmstrip is not ready yet.")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/projects/{pid}/timeline/waveform")
def timeline_waveform(pid: str):
    from . import filmstrip
    return filmstrip.waveform(pid)


@app.put("/api/projects/{pid}/cuts/render-options")
def render_options(pid: str, body: RenderOptionsBody):
    return cutstore.set_render_options(pid, {k: v for k, v in body.model_dump().items() if v is not None})


@app.post("/api/projects/{pid}/cuts/buzzword")
def buzzword(pid: str, body: BuzzBody):
    return cutstore.set_buzzword(pid, body.start, body.end, body.on)


class EffectsBody(BaseModel):
    allowed: list[str] = []
    wish: str = ""


@app.get("/api/queue")
def queue_status():
    """Was die App gerade verarbeitet (damit "Wartet …" erklärt werden kann)."""
    return {"running": jobs.running()}


@app.get("/api/effects/types")
def effect_types():
    from . import fx
    return {"types": [{"key": k, "group": g, "label": lbl, "places": list(pl)} for k, (g, lbl, pl) in fx.TYPES.items()]}


_FX_SAMPLES: dict[str, bytes] = {}


@app.get("/api/effects/sample/{typ}.jpg")
def effect_sample(typ: str):
    """Small preview tile of an effect (CapCut-style browser): drawn on a neutral sample picture, cached."""
    import io

    from fastapi.responses import Response
    from PIL import Image, ImageDraw

    from . import fx
    if typ not in fx.TYPES:
        raise UserError("Unknown effect.")
    if typ not in _FX_SAMPLES:
        W, H = 320, 180
        frame = Image.new("RGB", (W, H), (150, 140, 130))
        d = ImageDraw.Draw(frame)
        for y in range(H):   # soft room-like gradient
            d.line((0, y, W, y), fill=(int(196 - y * 0.25), int(186 - y * 0.25), int(178 - y * 0.2)))
        d.ellipse((W * 0.40, H * 0.22, W * 0.60, H * 0.58), fill=(214, 170, 150))      # a simple "person"
        d.rounded_rectangle((W * 0.30, H * 0.55, W * 0.70, H * 1.1), 30, fill=(70, 62, 80))
        mask = Image.new("L", (W, H), 0)
        md = ImageDraw.Draw(mask)
        md.ellipse((W * 0.40, H * 0.22, W * 0.60, H * 0.58), fill=255)
        md.rounded_rectangle((W * 0.30, H * 0.55, W * 0.70, H * 1.1), 30, fill=255)
        place = fx.TYPES[typ][2][0]
        it = {"id": "sample", "type": typ, "place": place, "title": "", "items": []}
        try:
            tt = 0.2 if typ in ("v_flash", "v_develop", "v_blurin") else 1.6   # quick effects: show their start
            out = fx.render_frame(frame, it, tt, 3.0, fx.Ctx(W, H, None, [{"w": "Burnout", "s": 0, "e": 3}]), mask)
        except Exception:  # noqa: BLE001 – a tile must never break the panel
            out = frame
        buf = io.BytesIO()
        out.convert("RGB").save(buf, "JPEG", quality=80)
        _FX_SAMPLES[typ] = buf.getvalue()
    return Response(_FX_SAMPLES[typ], media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.post("/api/projects/{pid}/effects/{engine}")
def effects_suggest(pid: str, engine: str, body: EffectsBody):
    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return cutstore.suggest_effects(pid, engine, body.allowed, body.wish)


class SpeedBody(BaseModel):
    ranges: list[dict]


@app.put("/api/projects/{pid}/cuts/speed")
def put_speed(pid: str, body: SpeedBody):
    return cutstore.set_speed(pid, body.ranges)


@app.get("/api/projects/{pid}/effects/preview/{fid}")
def effect_preview(pid: str, fid: str):
    """Standbild eines gespeicherten Effekts."""
    item = next((o for o in cutstore.view(pid)["cutlist"].get("overlays", []) if o.get("id") == fid), None)
    if not item or item.get("kind") != "fx":
        raise HTTPException(404)
    return _effect_preview(pid, item)


@app.get("/api/projects/{pid}/effects/example/{etype}")
def effect_example(pid: str, etype: str):
    """Beispielbild eines Effekt-Typs auf Carinas Video (für die Auswahl-Kacheln wie in CapCut).
    Mit Beispieltext, einmal gerechnet und im Projekt zwischengespeichert."""
    from . import fx
    if etype not in fx.TYPES or not re.fullmatch(r"[\w-]+", etype):
        raise HTTPException(404)
    cache = projects.path(pid, "fx_beispiele") / f"{etype}.jpg"
    if not cache.exists():
        info = projects.load(pid).get("info") or {}
        dur = float(info.get("duration") or 20)
        t0 = max(0.0, min(dur - 4.5, dur * 0.3))
        item = {"id": f"example-{etype}", "kind": "fx", "type": etype, "on": True, "start": t0, "end": t0 + 4,
                "text": "", "title": "", "items": [], "place": "scene"}
        try:
            res = _effect_preview(pid, item)
        except Exception:  # noqa: BLE001  (z. B. Stativ-Effekte ohne leeren Raum)
            raise HTTPException(404)
        cache.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(res.path, cache)
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


class PreviewBody(BaseModel):
    item: dict


@app.post("/api/projects/{pid}/effects-preview")
def effect_preview_live(pid: str, body: PreviewBody):
    """Standbild eines Effekts, so wie er gerade im Formular steht (ohne Speichern)."""
    from . import fx
    item = dict(body.item)
    if item.get("type") not in fx.TYPES:
        raise UserError("Unknown effect.")
    item["start"] = float(item.get("start", 0))
    item["end"] = max(item["start"] + 0.8, float(item.get("end", item["start"] + 4)))
    item["items"] = [str(x) for x in item.get("items") or [] if str(x).strip()]
    return _effect_preview_video(pid, item)


def _effect_preview(pid: str, item: dict, clip: dict | None = None):
    """clip: Effekt in einem Reel aus dem langen Video (Zeit = Reel-Zeit, Bild im Hochformat mit Balken)."""
    import tempfile

    from PIL import Image

    from . import effects, fx, gaze
    p = projects.load(pid)
    info = p.get("info") or {}
    w, h = info.get("width", 1920), info.get("height", 1080)
    scale = 1080 / min(w, h)
    w, h = int(w * scale) // 2 * 2, int(h * scale) // 2 * 2
    t = item["start"] + (item["end"] - item["start"]) * 0.75
    if clip:
        t = effects.clip_to_orig(clip["segments"], t)
    tmp = Path(tempfile.mkdtemp())
    frame_path = tmp / "f.png"
    media.run([media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i",
               str(projects.path(pid, "vorschau.mp4")), "-frames:v", "1", "-vf", f"scale={w}:{h}", str(frame_path)])
    frame = Image.open(frame_path).convert("RGB") if frame_path.exists() else None
    gf = projects.path(pid, "blick.json")
    face = gaze.face_box(json.loads(gf.read_text(encoding="utf-8"))) if gf.exists() else None
    if clip:  # wie im fertigen Reel: 1080×1920, Querformat als Band mit schwarzen Balken
        top, vh = render.clip_layout(info)
        canvas = Image.new("RGB", (1080, 1920), (0, 0, 0))
        if frame:
            canvas.paste(frame.resize((1080, vh) if top else (1080, 1920)), (0, top))
        frame, w, h = canvas, 1080, 1920
        face = render.clip_face_box(info, face)
    it = dict(item)
    times = [x - item["start"] for x in item.get("item_t") or []]
    it["times"] = times or None
    seg = fx.Segmenter() if item.get("type") in fx.NEEDS_MASK | {"flash"} else None
    try:
        out = tmp / "p.jpg"
        from . import fxrender
        stills = fxrender.load_stills(item, None if clip else projects.path(pid, "vorschau.mp4"), w, h, seg)
        fx.preview_png(dict(it, start=0, end=item["end"] - item["start"]), w, h, face, frame, out.with_suffix(".png"), seg,
                       stills)
        Image.open(out.with_suffix(".png")).convert("RGB").resize((w // 2, h // 2)).save(out, quality=85)
    finally:
        if seg:
            seg.close()
    return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def _effect_preview_video(pid: str, item: dict, clip: dict | None = None):
    """Kurzes Vorschau-Video des Effekts (halbe Größe, 15 Bilder/s) auf dem echten Video an dieser Stelle."""
    import subprocess
    import tempfile

    import numpy as np
    from PIL import Image

    from . import effects, fx, fxrender, gaze
    p = projects.load(pid)
    info = p.get("info") or {}
    sw, sh = info.get("width", 1920), info.get("height", 1080)
    scale = 540 / min(sw, sh)
    w, h = int(sw * scale) // 2 * 2, int(sh * scale) // 2 * 2
    d = max(0.8, min(6.0, item["end"] - item["start"]))
    fps = 15
    t0 = effects.clip_to_orig(clip["segments"], item["start"]) if clip else item["start"]
    gf = projects.path(pid, "blick.json")
    face = gaze.face_box(json.loads(gf.read_text(encoding="utf-8"))) if gf.exists() else None
    vf = f"fps={fps},scale={w}:{h}"
    if clip:
        top, vh = render.clip_layout(info)
        if top:
            vf = f"fps={fps},scale=540:{vh // 2 // 2 * 2},pad=540:960:0:{top // 2}:black"
        else:
            vf = f"fps={fps},scale=540:960"
        w, h = 540, 960
        face = render.clip_face_box(info, face)
    proxy = projects.path(pid, "vorschau.mp4")
    r = subprocess.run([media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{t0:.2f}", "-i", str(proxy),
                        "-t", f"{d:.2f}", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, creationflags=media._NO_WINDOW)
    size = w * h * 3
    frames = [Image.frombuffer("RGB", (w, h), r.stdout[k:k + size], "raw", "RGB", 0, 1)
              for k in range(0, len(r.stdout) - size + 1, size)] or [Image.new("RGB", (w, h), (90, 90, 90))]
    it = fx.with_placeholders(item)
    it["times"] = [x - item["start"] for x in item.get("item_t") or []] or None
    words = []
    if not clip:
        try:
            words = [{"w": x["w"], "s": x["s"] - item["start"], "e": x["e"] - item["start"]}
                     for x in cuts.flat_words(cutstore._transcript(pid)) if item["start"] - 0.3 <= x["s"] <= item["end"]]
        except Exception:  # noqa: BLE001
            words = []
    ctx = fx.Ctx(w, h, face, words or [{"w": "Beispiel", "s": 0, "e": 99}])
    seg = fx.Segmenter() if item.get("type") in fx.NEEDS_MASK | {"flash"} else None
    tmp = Path(tempfile.mkdtemp())
    out = tmp / "preview.mp4"
    try:
        ctx.stills = fxrender.load_stills(item, None if clip else proxy, w, h, seg)
        enc = subprocess.Popen([media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                                "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
                                "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                                str(out)], stdin=subprocess.PIPE, creationflags=media._NO_WINDOW)
        n = max(1, int(d * fps))
        mask = None
        for k in range(n):
            frame = frames[min(k, len(frames) - 1)]
            if seg and (mask is None or k % 2 == 0):
                mask = seg.mask(frame)
            img = fx.render_frame(frame, it, k / fps, d, ctx, mask)
            enc.stdin.write(np.asarray(img, dtype=np.uint8).tobytes())
        enc.stdin.close()
        enc.wait()
    finally:
        if seg:
            seg.close()
    if not out.exists():
        raise UserError("The preview could not be created.")
    return FileResponse(out, media_type="video/mp4", headers={"Cache-Control": "no-store"})


def _out_window(keep: list, s0: float, s1: float) -> tuple[float, float, list[tuple[float, float]]]:
    """Effect window in the finished video: (out start, out end, source pieces that are really shown)."""
    acc, o0, o1 = 0.0, None, None
    for a, b in keep:
        if o0 is None and s0 <= b:
            o0 = acc + max(0.0, s0 - a)
        if o1 is None and s1 <= b:
            o1 = acc + max(0.0, s1 - a)
        acc += b - a
    o0 = acc if o0 is None else o0
    o1 = acc if o1 is None else o1
    pieces, acc = [], 0.0
    for a, b in keep:
        lo, hi = max(o0, acc), min(o1, acc + (b - a))
        if hi > lo + 0.01:
            pieces.append((a + lo - acc, a + hi - acc))
        acc += b - a
    return o0, o1, pieces


@app.get("/api/projects/{pid}/effects/live/{fid}")
def effect_live(pid: str, fid: str, v: str = ""):
    """Live preview of a saved effect for the big player: the effect on the CUT video (only the parts that stay),
    small (540p, 15 fps, no sound – the player plays the sound). Cached by the effect's content."""
    import hashlib
    import subprocess

    import numpy as np
    from PIL import Image

    from . import fx, fxrender, gaze
    view = cutstore.view(pid)
    item = next((o for o in view["cutlist"].get("overlays", []) if o.get("id") == fid), None)
    if not item or item.get("kind") != "fx" or item.get("type") not in fx.TYPES:
        raise HTTPException(404)
    keep = [tuple(x) for x in view["evaluation"]["keep"]]
    key = hashlib.sha1(json.dumps([item, keep, "720p25"], sort_keys=True, default=str).encode()).hexdigest()[:16]
    cache = projects.path(pid, "cache") / "fxlive"
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / f"{fid}_{key}.mp4"
    if out.exists():
        return FileResponse(out, media_type="video/mp4", headers={"Cache-Control": "max-age=3600"})
    import threading
    lock = _LIVE_LOCKS.setdefault(f"{pid}:{fid}", threading.Lock())
    with lock:   # two requests for the same effect (prefetch + player) build it only once
        if not out.exists():
            _build_live(pid, item, keep, fid, cache, out)
    if not out.exists():
        raise UserError("The live preview could not be created.")
    return FileResponse(out, media_type="video/mp4", headers={"Cache-Control": "max-age=3600"})


_LIVE_LOCKS: dict = {}


def _build_live(pid, item, keep, fid, cache, out):
    import subprocess

    import numpy as np
    from PIL import Image

    from . import fx, fxrender, gaze
    for old in cache.glob(f"{fid}_*.mp4"):
        if not old.name.endswith(".part.mp4"):
            old.unlink(missing_ok=True)
    p = projects.load(pid)
    info = p.get("info") or {}
    sw, sh = info.get("width", 1920), info.get("height", 1080)
    scale = min(1.0, 720 / min(sw, sh))   # live preview: 720p, 25 fps, good quality (it is cached)
    w, h = int(sw * scale) // 2 * 2, int(sh * scale) // 2 * 2
    fps = 25
    o0, o1, pieces = _out_window(keep, float(item["start"]), float(item["end"]))
    d = max(0.5, min(60.0, o1 - o0))
    proxy = projects.path(pid, "vorschau.mp4")
    size = w * h * 3
    frames: list = []
    for a, b in pieces:
        r = subprocess.run([media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{a:.3f}", "-i", str(proxy),
                            "-t", f"{b - a:.3f}", "-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt",
                            "rgb24", "-"], capture_output=True, creationflags=media._NO_WINDOW)
        frames += [Image.frombuffer("RGB", (w, h), r.stdout[k:k + size], "raw", "RGB", 0, 1)
                   for k in range(0, len(r.stdout) - size + 1, size)]
    frames = frames or [Image.new("RGB", (w, h), (90, 90, 90))]
    gf = projects.path(pid, "blick.json")
    face = gaze.face_box(json.loads(gf.read_text(encoding="utf-8"))) if gf.exists() else None
    it = fx.with_placeholders(item)
    # item_t are source times → seconds into the effect in the finished video
    it["times"] = [max(0.0, _out_window(keep, float(item["start"]), float(x))[1] - o0) for x in item.get("item_t") or []] or None
    words = []
    try:
        for x in cuts.flat_words(cutstore._transcript(pid)):
            if item["start"] - 0.3 <= x["s"] <= item["end"]:
                ws = _out_window(keep, float(item["start"]), float(x["s"]))[1] - o0
                words.append({"w": x["w"], "s": ws, "e": ws + (x["e"] - x["s"])})
    except Exception:  # noqa: BLE001
        words = []
    ctx = fx.Ctx(w, h, face, words or [{"w": "Beispiel", "s": 0, "e": 99}])
    seg = fx.Segmenter() if item.get("type") in fx.NEEDS_MASK | {"flash"} else None
    tmp = out.with_suffix(".part.mp4")
    try:
        ctx.stills = fxrender.load_stills(item, proxy, w, h, seg)
        enc = subprocess.Popen([media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                                "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
                                "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                                str(tmp)], stdin=subprocess.PIPE, creationflags=media._NO_WINDOW)
        mask = None
        for k in range(max(1, int(d * fps))):
            frame = frames[min(k, len(frames) - 1)]
            if seg and (mask is None or k % 2 == 0):
                mask = seg.mask(frame)
            enc.stdin.write(np.asarray(fx.render_frame(frame, it, k / fps, d, ctx, mask), dtype=np.uint8).tobytes())
        enc.stdin.close()
        enc.wait()
    finally:
        if seg:
            seg.close()
    if tmp.exists():
        from . import fsutil
        fsutil.replace(tmp, out)


class ClipEffectsBody(BaseModel):
    items: list[dict]


@app.put("/api/projects/{pid}/clips/{cid}/effects")
def put_clip_effects(pid: str, cid: str, body: ClipEffectsBody):
    from . import clips, effects
    c = clips.get_clip(pid, cid)
    items = [x for x in (effects.clean(o, c.get("duration")) for o in body.items) if x]
    clips.update_clip(pid, cid, fx=sorted(items, key=lambda x: x["start"]))
    return clips.load(pid)


@app.post("/api/projects/{pid}/clips/{cid}/effects/{engine}")
def suggest_clip_effects(pid: str, cid: str, engine: str, body: EffectsBody):
    from . import clips, effects
    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    c = clips.get_clip(pid, cid)
    t = effects.clip_transcript(cutstore._transcript(pid), cutstore.view(pid)["evaluation"]["flags"], c["segments"])
    items = effects.suggest(t, [], body.allowed, engine, True, body.wish)
    clips.update_clip(pid, cid, fx=items)
    return clips.load(pid)


@app.post("/api/projects/{pid}/clips/{cid}/effects-preview")
def clip_effect_preview(pid: str, cid: str, body: PreviewBody):
    from . import clips, effects
    c = clips.get_clip(pid, cid)
    item = effects.clean(body.item, c.get("duration"))
    if not item:
        raise UserError("Unknown effect.")
    return _effect_preview_video(pid, item, c)


@app.post("/api/projects/{pid}/animations/{engine}")
def animations_suggest(pid: str, engine: str):
    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return cutstore.suggest_animations(pid, engine)


@app.post("/api/projects/{pid}/cuts/buzzwords-suggest")
def buzzwords_suggest(pid: str):
    return cutstore.suggest_buzzwords(pid)


@app.get("/api/projects/{pid}/blick")
def get_gaze_events(pid: str):
    """Blick-Ereignisse und Gesichtsbereich (für die Vorschau der Text-Platzierung)."""
    from . import gaze

    f = projects.path(pid, "blick.json")
    if not f.exists():
        return {"events": [], "face_box": None, "ready": False}
    data = json.loads(f.read_text(encoding="utf-8"))
    return {"events": gaze.away_events(data), "face_box": gaze.face_box(data), "ready": True}


@app.post("/api/projects/{pid}/render")
def start_render(pid: str, body: RenderBody):
    jobs.enqueue_render(pid, body.quality)
    return projects.load(pid)


@app.post("/api/projects/{pid}/render/cancel")
def cancel_render(pid: str):
    jobs.cancel(pid)
    return projects.load(pid)


@app.post("/api/projects/{pid}/clips/{cid}/cancel")
def cancel_clip(pid: str, cid: str):
    from . import clips

    jobs.cancel(pid, cid)
    return clips.load(pid)


@app.get("/api/projects/{pid}/export/{name}")
def get_export(pid: str, name: str, inline: int = 0):
    f = projects.path(pid, "export") / name
    if "/" in name or "\\" in name or not f.is_file():
        raise HTTPException(404, "File not found.")
    # inline=1: im Browser abspielen (Vorschau des fertigen Videos), sonst herunterladen
    return FileResponse(f, filename=name, content_disposition_type="inline" if inline else "attachment")


@app.post("/api/outbox/open")
def outbox_open(kind: str = ""):
    """Öffnet Desktop/SOCIAL MEDIA APP (oder einen Unterordner) im Explorer."""
    from . import outbox

    return {"folder": str(outbox.open_folder(kind or None))}


@app.get("/api/outbox")
def outbox_where():
    from . import outbox

    return {"folder": str(outbox.root())}


@app.post("/api/projects/{pid}/rebuild-preview")
def rebuild_preview(pid: str):
    """Vorschau-Video neu bauen (sicherer Weg: ohne Grafikkarten-Entpacken, normale Farben)."""
    p = projects.load(pid)
    src = projects.path(pid, p["original_file"])
    info = media.probe(src)
    media.make_proxy(src, projects.path(pid, "vorschau.mp4"), info, None, safe=True)
    projects.update(pid, info=info, preview_v=int(time.time()))
    return projects.load(pid)


@app.post("/api/projects/{pid}/open-folder")
def open_folder(pid: str):
    """Öffnet den Export-Ordner im Windows-Explorer."""
    import os
    import subprocess
    import sys

    folder = projects.path(pid, "export")
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(folder)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        raise UserError(f"The folder is here: {folder}")
    return {"ok": True}


# ---------- YouTube-Paket: Export, Texte, Thumbnails ----------

def _last_render(pid: str) -> dict | None:
    """Schnitt-Stand des zuletzt gerenderten Videos (export/*.schnitte.json neben der neuesten MP4)."""
    folder = projects.path(pid, "export")
    if not folder.exists():
        return None
    for mp4 in sorted(folder.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True):
        side = mp4.with_suffix(".schnitte.json")
        if side.exists():
            try:
                data = json.loads(side.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if data.get("keep"):
                data["file"] = mp4.name
                return data
    return None


def _out_mapper(keep: list, speed: list):
    """Zeit im Original → Zeit im fertigen Video (mit Zeitraffer/Zeitlupe). Gibt (map, Gesamtlänge) zurück."""
    pieces, acc = [], 0.0
    for a, b in keep:
        marks = sorted({a, b, *[x for r in speed for x in (r["start"], r["end"]) if a < x < b]})
        for s0, s1 in zip(marks, marks[1:]):
            f = next((float(r.get("factor") or 1) for r in speed
                      if s0 >= r["start"] - 1e-6 and s1 <= r["end"] + 1e-6), 1.0) or 1.0
            pieces.append((s0, s1, acc, f))
            acc += (s1 - s0) / f

    def m(t: float) -> float | None:
        for s0, s1, o, f in pieces:
            if s0 - 1e-6 <= t <= s1 + 1e-6:
                return o + max(0.0, t - s0) / f
        return None
    return m, acc


def _cut_context(pid: str, rendered: bool = False):
    """Transkript, Schnittliste, Auswertung und Sätze in der neuen Zeit.
    rendered=True: Zeiten aus dem ZULETZT GERENDERTEN Video (dessen Schnitte + Zeitraffer), nicht aus dem
    aktuellen Bearbeitungsstand – für die Kapitel. Ohne gerendertes Video: aktueller Stand."""
    t = cutstore._transcript(pid)
    v = cutstore.view(pid)
    words = cuts.flat_words(t)
    last = _last_render(pid) if rendered else None
    if last:
        keep = [tuple(x) for x in last["keep"]]
        speed = last.get("speed")
        if speed is None:                       # ältere Renderings: Zeitraffer von damals unbekannt → aktueller
            speed = v["cutlist"].get("speed", [])
        to_out, total = _out_mapper(keep, speed)
        flags = [to_out((w["s"] + w["e"]) / 2) is None for w in words]   # Wort im gerenderten Video?
        v = {**v, "evaluation": {**v["evaluation"], "new_duration": float(last.get("duration") or total)},
             "rendered_file": last["file"]}
    else:
        to_out, _ = _out_mapper([tuple(x) for x in v["evaluation"]["keep"]], v["cutlist"].get("speed", []))
        flags = v["evaluation"]["flags"]
    sentences, cur, start = [], [], None
    for w, f in zip(words, flags):
        if f:
            continue
        if start is None:
            start = to_out(w["s"])
            if start is None:
                start = to_out((w["s"] + w["e"]) / 2) or 0.0
        cur.append(w["w"])
        if re.search(r"[.!?…]$", w["w"]) and len(cur) >= 3:
            sentences.append((round(start, 2), " ".join(cur)))
            cur, start = [], None
    if cur:
        sentences.append((round(start or 0.0, 2), " ".join(cur)))
    return t, v, sentences


class MetaImportBody(BaseModel):
    text: str


class MetaSaveBody(BaseModel):
    titles: list[str]
    chapters: list[dict]
    description: str
    tags: list[str]
    hashtags: list[str]
    seo_keyword: str = ""
    thumb_hooks: list[str] = []


def _meta_file(pid: str):
    return projects.path(pid, "youtube_texte.json")


@app.get("/api/projects/{pid}/youtube-texte")
def get_meta(pid: str):
    from . import meta

    p = projects.load(pid)
    t, v, sentences = _cut_context(pid, rendered=True)
    prompt = meta.build_prompt(sentences, t.get("language", "de"), v["evaluation"]["new_duration"], p["name"])
    f = _meta_file(pid)
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    return {"prompt": prompt, "meta": data, "full_description": meta.full_description(data) if data else "",
            "timing_from": v.get("rendered_file")}


@app.post("/api/projects/{pid}/youtube-texte/ollama")
def meta_ollama(pid: str):
    from . import meta

    p = projects.load(pid)
    t, v, sentences = _cut_context(pid, rendered=True)
    prompt = meta.build_prompt(sentences, t.get("language", "de"), v["evaluation"]["new_duration"], p["name"])
    data = meta.from_ollama(prompt, v["evaluation"]["new_duration"], t.get("language", "en"))
    data["source"] = "ollama"
    _meta_file(pid).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"prompt": prompt, "meta": data, "full_description": meta.full_description(data)}


@app.post("/api/projects/{pid}/youtube-texte/import")
def meta_import(pid: str, body: MetaImportBody):
    from . import meta

    t, v, _ = _cut_context(pid, rendered=True)
    data = meta.parse(body.text, v["evaluation"]["new_duration"], t.get("language", "en"))
    data["source"] = "claude.ai"
    _meta_file(pid).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"meta": data, "full_description": meta.full_description(data)}


@app.put("/api/projects/{pid}/youtube-texte")
def meta_save(pid: str, body: MetaSaveBody):
    from . import meta

    t, v, _ = _cut_context(pid, rendered=True)
    data = meta.parse(body.model_dump(), v["evaluation"]["new_duration"], t.get("language", "en"))
    data["source"] = "bearbeitet"
    _meta_file(pid).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"meta": data, "full_description": meta.full_description(data)}


@app.post("/api/projects/{pid}/thumbnails")
def make_thumbnails(pid: str):
    from . import thumbs

    p = projects.load(pid)
    _, v, _ = _cut_context(pid)
    gf = projects.path(pid, "blick.json")
    data = json.loads(gf.read_text(encoding="utf-8")) if gf.exists() else {}
    shots = thumbs.make(projects.path(pid, p["original_file"]), data, v["evaluation"]["keep"],
                        projects.path(pid, "export") / "thumbnails")
    projects.update(pid, thumbnails=shots)
    return {"thumbnails": shots}


@app.get("/api/projects/{pid}/thumbnails/{name}")
def get_thumbnail(pid: str, name: str):
    f = projects.path(pid, "export") / "thumbnails" / name
    if "/" in name or "\\" in name or not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg")


# ---------- Reel-Modus (M5) ----------

class OverlaysBody(BaseModel):
    overlays: list[dict]


class ReelTextsBody(BaseModel):
    caption: str
    hashtags: list[str]
    cover_text: str
    shorts_title: str


def _reel_file(pid: str):
    return projects.path(pid, "reel_texte.json")


def _reel_prompt(pid: str, idea: str = "", language: str = "", with_images: bool = False) -> tuple[str, str]:
    """Auftrag für Reel-Texte: immer Hook ab Sekunde 0 + weitere Texte über das Reel verteilt."""
    from . import captions

    t, v, sentences = _cut_context(pid)
    lang = language if language in ("de", "en") else t.get("language", "en")
    spoken = " ".join(s for _, s in sentences)
    return captions.build_idea_prompt(idea, lang, v["evaluation"]["new_duration"], spoken, with_images), lang


def _reel_stills(pid: str) -> list[str]:
    p = projects.load(pid)
    proxy = projects.path(pid, "vorschau.mp4")
    src = proxy if proxy.exists() else projects.path(pid, p["original_file"])
    return media.stills_base64(src, (p.get("info") or {}).get("duration", 10), n=5)


def _apply_scenes(pid: str, data: dict) -> dict:
    """Szenen-Texte direkt ins Video legen (Hook ab Sekunde 0, weitere verteilt, wechselnde Animationen)."""
    from . import captions

    if not data.get("scenes"):
        return {}
    _, v, _ = _cut_context(pid)
    overlays, warnings = captions.distribute_scenes(data["scenes"], v["evaluation"]["new_duration"])
    view = cutstore.set_overlays(pid, overlays)
    view["warnings"] = warnings
    return view


class ReelIdeaBody(BaseModel):
    idea: str = ""
    language: str = ""


class ReelImportBody(BaseModel):
    text: str
    idea: str = ""
    language: str = ""


class TranslateBody(BaseModel):
    lang: str
    rows: list[dict] = []


@app.post("/api/projects/{pid}/translate/{engine}")
def translate_propose(pid: str, engine: str, body: TranslateBody):
    from . import translate
    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return translate.propose(pid, body.lang, engine)


@app.put("/api/projects/{pid}/translate")
def translate_apply(pid: str, body: TranslateBody):
    from . import translate
    return translate.apply(pid, body.lang, body.rows)


@app.delete("/api/projects/{pid}/translate")
def translate_restore(pid: str):
    from . import translate
    return translate.restore(pid)


@app.put("/api/projects/{pid}/cuts/overlays")
def put_overlays(pid: str, body: OverlaysBody):
    return cutstore.set_overlays(pid, body.overlays)


@app.get("/api/projects/{pid}/reel-texte")
def get_reel_texts(pid: str):
    from . import captions

    f = _reel_file(pid)
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    t = cutstore._transcript(pid)
    idea_only = bool(data) and "hashtags" not in data  # nur die Idee gespeichert (Reel aus einer Idee), noch keine Texte
    texts = None if idea_only else data
    return {"texts": texts, "full_caption": captions.full_caption(texts) if texts else "",
            "silent": not any(s["words"] for s in t.get("segments", [])), "language": t.get("language", "en"),
            "idea": (data or {}).get("idea", "")}


@app.post("/api/projects/{pid}/reel-texte/auftrag")
def reel_prompt(pid: str, body: ReelIdeaBody):
    prompt, _ = _reel_prompt(pid, body.idea, body.language)
    return {"prompt": prompt}


def _save_reel(pid: str, data: dict, source: str, idea: str = "") -> dict:
    from . import captions

    data["source"] = source
    data["idea"] = idea
    _reel_file(pid).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"texts": data, "full_caption": captions.full_caption(data)}


@app.post("/api/projects/{pid}/reel-texte/ollama")
def reel_texts_ollama(pid: str, body: ReelIdeaBody):
    from . import captions, llm

    images = _reel_stills(pid)
    prompt, lang = _reel_prompt(pid, body.idea, body.language, bool(images))
    raw = llm.ask_json(prompt, "Du antwortest ausschließlich mit gültigem JSON.", timeout=600, images=images)
    data = captions.parse(raw if isinstance(raw, dict) else {}, lang)
    res = _save_reel(pid, data, "ollama", body.idea)
    res["cuts"] = _apply_scenes(pid, data)
    return res


@app.post("/api/projects/{pid}/reel-texte/import")
def reel_texts_import(pid: str, body: ReelImportBody):
    from . import captions

    lang = body.language if body.language in ("de", "en") else cutstore._transcript(pid).get("language", "en")
    return _save_reel(pid, captions.parse(body.text, lang), "claude.ai", body.idea)


@app.put("/api/projects/{pid}/reel-texte")
def reel_texts_save(pid: str, body: ReelTextsBody):
    from . import captions

    f = _reel_file(pid)
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    lang = cutstore._transcript(pid).get("language", "en")
    data = captions.parse({**body.model_dump(), "scenes": old.get("scenes", [])}, lang)
    return _save_reel(pid, data, "bearbeitet", old.get("idea", ""))


@app.post("/api/projects/{pid}/reel-texte/szenen-uebernehmen")
def reel_scenes_apply(pid: str):
    """Freigegebene Szenen-Texte als Einblendungen ins Video legen (gleichmäßig, je ≥ 4,4 s)."""
    from . import captions

    f = _reel_file(pid)
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if not data.get("scenes"):
        raise UserError("There are no scene texts yet. Please create texts from your idea first.")
    _, v, _ = _cut_context(pid)
    overlays, warnings = captions.distribute_scenes(data["scenes"], v["evaluation"]["new_duration"])
    result = cutstore.set_overlays(pid, overlays)
    result["warnings"] = warnings
    return result


# ---------- Thumbnails & Cover (M4b) ----------

class CoverBody(BaseModel):
    kind: str  # youtube | meditation | center | reel
    text: str = ""
    pill: str = ""
    subtitle: str = ""
    top_pill: str = ""
    top_label: str = ""
    color: str = "auto"
    photos: list[str] = []  # eigene Fotos statt Standbildern aus dem Video
    theme: str = "rosa"  # Thumbnail-Farbe: rosa | lila | gruen


def _own_dir(pid: str) -> Path:
    d = projects.path(pid, "export") / "eigene_fotos"
    d.mkdir(parents=True, exist_ok=True)
    return d


@app.get("/api/projects/{pid}/cover-photos")
def list_cover_photos(pid: str):
    return {"photos": projects.load(pid).get("cover_photos") or []}


@app.put("/api/projects/{pid}/cover-photos")
async def add_cover_photo(pid: str, request: Request):
    """Eigenes Foto für Thumbnails/Cover hochladen (JPG, PNG, HEIC-Export …). Das Original bleibt unverändert."""
    import io

    from PIL import Image, ImageOps

    from . import gaze

    data = await request.body()
    if len(data) > 40 * 1024 * 1024:
        raise UserError("This image is too big (max. 40 MB).")
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:
        raise UserError("This file is not an image the app can read (please use JPG or PNG).")
    img.thumbnail((3840, 3840))
    name = f"foto_{int(time.time() * 1000)}.jpg"
    img.save(_own_dir(pid) / name, "JPEG", quality=93)
    photos = (projects.load(pid).get("cover_photos") or []) + [{"file": name, "face": gaze.photo_face(img)}]
    projects.update(pid, cover_photos=photos)
    return {"photos": photos}


@app.delete("/api/projects/{pid}/cover-photos/{name}")
def delete_cover_photo(pid: str, name: str):
    photos = [f for f in (projects.load(pid).get("cover_photos") or []) if f["file"] != name]
    f = _own_dir(pid) / name
    if "/" not in name and "\\" not in name and f.is_file():
        f.unlink()
    projects.update(pid, cover_photos=photos)
    return {"photos": photos}


@app.get("/api/projects/{pid}/cover-photos/{name}")
def get_cover_photo(pid: str, name: str):
    f = _own_dir(pid) / name
    if "/" in name or "\\" in name or not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg")


def _ensure_thumbs(pid: str) -> list[dict]:
    from . import thumbs

    p = projects.load(pid)
    if p.get("thumbnails"):
        d = projects.path(pid, "export") / "thumbnails"
        if all((d / t["file"]).exists() for t in p["thumbnails"]):
            return p["thumbnails"]
    _, v, _ = _cut_context(pid)
    gf = projects.path(pid, "blick.json")
    data = json.loads(gf.read_text(encoding="utf-8")) if gf.exists() else {}
    shots = thumbs.make(projects.path(pid, p["original_file"]), data, v["evaluation"]["keep"],
                        projects.path(pid, "export") / "thumbnails")
    projects.update(pid, thumbnails=shots)
    return shots


@app.get("/api/projects/{pid}/cover-vorschlag")
def cover_defaults(pid: str):
    from . import buzz, covers

    _, _, sentences = _cut_context(pid)
    f = _meta_file(pid)
    meta_data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    title = (meta_data or {}).get("titles", [""])[0] if meta_data and meta_data.get("titles") else ""
    hook = sentences[0][1] if sentences else ""
    short_hook = " ".join(re.sub(r"[.!?…]+$", "", hook).split()[:7])
    reel_text = short_hook
    hook = next((o["text"].replace("*", "") for o in cutstore.view(pid)["cutlist"].get("overlays", [])
                 if o.get("on", True)), "")
    if hook:
        reel_text = hook
    rf = _reel_file(pid)
    if rf.exists():
        reel_text = json.loads(rf.read_text(encoding="utf-8")).get("cover_text") or reel_text
    return {
        "youtube": {"text": covers.default_thumb_text(title or short_hook, buzz.THEMEN), "pill": ""},
        "meditation": {"text": title or short_hook, "subtitle": "", "top_pill": "", "top_label": ""},
        "center": {"text": covers.default_thumb_text(title or short_hook, buzz.THEMEN)},
        "thumb_hooks": (meta_data or {}).get("thumb_hooks", []),
        "reel": {"text": reel_text, "color": covers.next_cover_color()},
        "next_color": covers.next_cover_color(),
    }


@app.post("/api/projects/{pid}/covers")
def make_covers(pid: str, body: CoverBody):
    from PIL import Image

    from . import covers

    if body.kind not in ("youtube", "meditation", "center", "reel"):
        raise UserError("Unknown type.")
    if not body.text.strip():
        raise UserError("Please enter a text.")
    own = {f["file"]: f for f in (projects.load(pid).get("cover_photos") or [])}
    chosen = [own[n] for n in body.photos if n in own]
    shots = [] if chosen else _ensure_thumbs(pid)[:3]
    gf = projects.path(pid, "blick.json")
    samples = json.loads(gf.read_text(encoding="utf-8")).get("samples", []) if gf.exists() else []
    color = covers.next_cover_color() if body.color == "auto" else body.color
    out_dir = projects.path(pid, "export") / "cover"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{body.kind}_*"):
        old.unlink()
    files = []
    sources = [(_own_dir(pid) / c["file"], c.get("face")) for c in chosen]
    for shot in shots:
        faces = [s for s in samples if s.get("face")]
        sources.append((projects.path(pid, "export") / "thumbnails" / shot["file"],
                        min(faces, key=lambda s: abs(s["t"] - shot["t"]))["box"] if faces else None))
    seg = None
    if body.kind == "center":  # Carina freistellen (läuft lokal)
        from . import fx
        try:
            seg = fx.Segmenter()
        except Exception:  # noqa: BLE001 – ohne Freistellung: weiches Oval
            seg = None
    for n, (src, face) in enumerate(sources, 1):
        img = Image.open(src).convert("RGB")
        if body.kind == "youtube":
            im = covers.youtube_talking(img, face, body.text, body.pill, body.theme)
        elif body.kind == "center":
            im = covers.youtube_center(img, face, body.text, body.theme, seg.mask(img) if seg else None)
        elif body.kind == "meditation":
            im = covers.youtube_meditation(img, face, body.text, body.subtitle, body.top_pill, body.top_label,
                                          body.theme)
        else:
            im = covers.reel_cover(img, face, body.text, color)
        name = f"{body.kind}_{n}_{int(time.time())}.jpg"
        im.save(out_dir / name, "JPEG", quality=92)  # YouTube erlaubt max. 2 MB
        files.append(name)
        # auch auf den Desktop: SOCIAL MEDIA APP/Thumbnails/<Projekt>/
        from . import outbox
        label = {"youtube": "thumbnail", "center": "thumbnail middle", "meditation": "thumbnail meditation",
                 "reel": "reel cover"}[body.kind]
        outbox.save("thumbnails", out_dir / name, f"{label} {n} {time.strftime('%H-%M-%S')}.jpg",
                    sub=projects.load(pid)["name"])
    if seg:
        seg.close()
    return {"files": files, "color": color if body.kind == "reel" else None}


@app.get("/api/projects/{pid}/cover/{name}")
def get_cover(pid: str, name: str):
    f = projects.path(pid, "export") / "cover" / name
    if "/" in name or "\\" in name or not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg", filename=name)


class ColorBody(BaseModel):
    used: str


@app.post("/api/cover-farbe/verwendet")
def cover_color_used(body: ColorBody):
    from . import covers

    return {"next": covers.advance_cover_color(body.used)}


# ---------- Letter Carousel Studio (Briefe → 3 Karussells, Metricool) ----------

class LetterNewBody(BaseModel):
    title: str = ""
    number: str = "01"
    langs: list[str] = ["en"]


class LetterMetaBody(BaseModel):
    title: str | None = None
    number: str | None = None


class LetterPartBody(BaseModel):
    text: str | None = None
    style: str | None = None
    acrylic: int | None = None
    time: str | None = None
    caption: str | None = None
    slides: list[dict] | None = None


def _letter_part(b: dict, lang: str, idx: int) -> dict:
    if lang not in b.get("parts", {}) or not 0 <= idx < 3:
        raise UserError("Unknown part.")
    return b["parts"][lang][idx]


@app.get("/api/letters")
def letters_list():
    from . import letters

    return {"letters": letters.list_all()}


@app.post("/api/letters")
def letters_new(body: LetterNewBody):
    from . import letters

    return letters.new_letter(body.title, body.number, body.langs)


@app.get("/api/letter/{lid}")
def letter_get(lid: str):
    from . import letters

    return letters.load(lid)


@app.put("/api/letter/{lid}")
def letter_meta(lid: str, body: LetterMetaBody):
    from . import letters

    b = letters.load(lid)
    if body.title is not None:
        b["title"] = body.title.strip()
    if body.number is not None:
        b["number"] = body.number.strip()
    return letters.save(b)


@app.delete("/api/letter/{lid}")
def letter_delete(lid: str):
    from . import letters

    letters.delete(lid)
    return {"letters": letters.list_all()}


@app.put("/api/letter/{lid}/{lang}/{idx}")
def letter_part(lid: str, lang: str, idx: int, body: LetterPartBody):
    from . import letters

    b = letters.load(lid)
    part = _letter_part(b, lang, idx)
    if body.text is not None and body.text != part.get("text"):
        letters.set_text(b, lang, idx, body.text)
    if body.style in ("storyteller", "painted"):
        part["style"] = body.style
    if body.acrylic is not None:
        part["acrylic"] = max(0, min(3, int(body.acrylic)))
    if body.time:
        part["time"] = body.time[:19]
    if body.caption is not None:
        part["caption"] = body.caption
    if body.slides is not None:  # Folien direkt bearbeitet (Zeilen verschieben, Hintergrund, Ausschnitt, Motiv)
        keys = ("lines", "bg", "image", "motif", "zoom", "fx", "fy", "wants_art")
        part["slides"] = [{k: sl.get(k) for k in keys if k in sl} for sl in body.slides if sl.get("lines")]
        part["text"] = "\n\n".join("\n".join(sl["lines"]) for sl in part["slides"])
    part["files"] = []  # neu rendern nötig
    return letters.save(b)


@app.get("/api/letter/{lid}/{lang}/{idx}/preview/{k}")
def letter_preview(lid: str, lang: str, idx: int, k: int, v: str = ""):
    from fastapi.responses import Response

    from . import letters

    b = letters.load(lid)
    part = _letter_part(b, lang, idx)
    if k == len(part["slides"]):  # letzte Folie: Coming soon / Demnächst
        import io as _io
        buf = _io.BytesIO()
        letters.soon_image(lang).resize((540, 675)).save(buf, "JPEG", quality=88)
        return Response(buf.getvalue(), media_type="image/jpeg")
    if not 0 <= k < len(part["slides"]):
        raise HTTPException(404)
    return Response(letters.preview_png(b, lang, idx, k), media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@app.put("/api/letter/{lid}/{lang}/{idx}/image/{k}")
async def letter_image(lid: str, lang: str, idx: int, k: int, request: Request):
    import io as _io

    from PIL import Image, ImageOps

    from . import letters

    b = letters.load(lid)
    part = _letter_part(b, lang, idx)
    if not 0 <= k < len(part["slides"]):
        raise UserError("Unknown slide.")
    data = await request.body()
    try:
        img = ImageOps.exif_transpose(Image.open(_io.BytesIO(data))).convert("RGB")
    except Exception:
        raise UserError("This file is not an image the app can read (please use JPG or PNG).")
    img.thumbnail((3000, 3000))
    name = f"{lang}{idx + 1}_{k + 1:02d}_{int(time.time())}.png"
    img.save(letters._dir(lid) / "bilder" / name, "PNG")
    part["slides"][k]["image"] = name
    part["files"] = []
    return letters.save(b)


@app.delete("/api/letter/{lid}/{lang}/{idx}/image/{k}")
def letter_image_delete(lid: str, lang: str, idx: int, k: int):
    from . import letters

    b = letters.load(lid)
    part = _letter_part(b, lang, idx)
    if 0 <= k < len(part["slides"]):
        part["slides"][k]["image"] = None
        part["files"] = []
    return letters.save(b)


@app.get("/api/letter/{lid}/{lang}/{idx}/prompt/{k}")
def letter_prompt(lid: str, lang: str, idx: int, k: int):
    from . import letters

    b = letters.load(lid)
    part = _letter_part(b, lang, idx)
    if not 0 <= k < len(part["slides"]):
        raise UserError("Unknown slide.")
    return {"prompt": letters.image_prompt(part, part["slides"][k])}


@app.post("/api/letter/{lid}/suggest/{engine}")
def letter_suggest(lid: str, engine: str, lang: str = "en"):
    from . import letters

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    b = letters.load(lid)
    _letter_part(b, lang, 0)
    return letters.save(letters.suggest(b, lang, engine))


@app.post("/api/letter/{lid}/render")
def letter_render(lid: str):
    from . import letters

    b = letters.load(lid)
    for lang in b["langs"]:
        for idx in range(3):
            if b["parts"][lang][idx]["slides"]:
                letters.render_part(b, lang, idx)
    return letters.save(b)


@app.get("/api/letter/{lid}/{lang}/{idx}/file/{name}")
def letter_file(lid: str, lang: str, idx: int, name: str):
    from . import letters

    f = letters.out_file(lid, lang, idx, name)
    return FileResponse(f, media_type="image/png" if name.endswith(".png") else "image/jpeg", filename=name)


@app.get("/api/letter/{lid}/zip")
def letter_zip(lid: str):
    from fastapi.responses import Response

    from . import letters

    b = letters.load(lid)
    safe = re.sub(r"[^\w -]", "", f"{b.get('number', '')} - {b.get('title', '')}").strip() or "letter"
    return Response(letters.zip_bytes(b), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.zip"'})


@app.post("/api/letter/{lid}/send")
def letter_send(lid: str):
    """Nach "Approve": Folien + Auftrag für Claude nach carinado93/app (carousel-media)."""
    from . import letters

    b = letters.load(lid)
    sentence = letters.send_for_scheduling(b)
    letters.save(b)
    return {"letter": b, "sentence": sentence}


@app.post("/api/letter/{lid}/pictures")
def letter_pictures(lid: str):
    from . import letters

    b = letters.load(lid)
    sentence = letters.request_pictures(b)
    letters.save(b)
    return {"letter": b, "sentence": sentence}


@app.post("/api/letter/{lid}/sync")
def letter_sync(lid: str):
    from . import letters

    b = letters.load(lid)
    res = letters.sync(b)
    letters.save(b)
    return {"letter": b, **res}


class PublishSettingsBody(BaseModel):
    values: dict


@app.get("/api/einstellungen/publish")
def publish_settings():
    from . import publish

    return publish.settings()


@app.put("/api/einstellungen/publish")
def publish_settings_save(body: PublishSettingsBody):
    from . import publish

    return publish.save_settings(body.values)


# ---------- Wochen-Plan ----------

class PlanWeekBody(BaseModel):
    start: str = ""
    focus: str = ""
    counts: dict = {}
    language: str = "en"


class PlanExtractBody(BaseModel):
    text: str
    language: str = "en"


@app.get("/api/plan")
def plan_list():
    from . import plan

    return {"items": plan.list_all()}


@app.post("/api/plan")
def plan_add(body: dict):
    from . import plan

    return {"items": plan.add([body])}


@app.put("/api/plan/{item_id}")
def plan_update(item_id: str, body: dict):
    from . import plan

    return {"items": plan.update(item_id, body)}


@app.delete("/api/plan/{item_id}")
def plan_delete(item_id: str):
    from . import plan

    return {"items": plan.delete(item_id)}


@app.post("/api/plan/week/{engine}")
def plan_week(engine: str, body: PlanWeekBody):
    from . import plan

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return {"items": plan.generate_week(body.start, body.focus, body.counts, body.language, engine)}


@app.post("/api/plan/extract/{engine}")
def plan_extract(engine: str, body: PlanExtractBody):
    from . import plan

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return {"items": plan.extract(body.text, body.language, engine)}


# ---------- Gespeicherte Effekt-Stile ----------

@app.get("/api/styles")
def styles_list():
    from . import styles

    return {"styles": styles.list_all()}


@app.post("/api/styles")
def styles_save(body: dict):
    from . import styles

    return {"styles": styles.save(body)}


@app.delete("/api/styles/{sid}")
def styles_delete(sid: str):
    from . import styles

    return {"styles": styles.delete(sid)}


# ---------- YouTube-Thumbnail-Maker ----------

class TmGenerateBody(BaseModel):
    mode: str = "backgrounds"          # backgrounds | titles
    prompts: list[str] = []
    titles: list[list[str]] = []
    layout: str = "auto"
    behind: bool = False
    doodles: bool = False


class TmBgBody(BaseModel):
    prompt: str = ""


class ImageGenSettingsBody(BaseModel):
    provider: str | None = None
    higgsfield_key: str | None = None


@app.get("/api/thumbmaker")
def tm_list():
    from . import thumbstore

    return {"own": thumbstore.list_own()}


@app.post("/api/thumbmaker")
def tm_new():
    from . import thumbstore

    return thumbstore.load(thumbstore.new_own())


@app.get("/api/thumbmaker/photos")
def tm_photos(skip: str = ""):
    """Photos she already used for a thumbnail (to pick again without uploading)."""
    from . import thumbstore

    return {"photos": thumbstore.photos(skip)}


@app.get("/api/thumbmaker/photos/{src}/thumb")
def tm_photo_thumb(src: str):
    from . import thumbstore

    return FileResponse(thumbstore.photo_thumb(src), media_type="image/jpeg")


@app.get("/api/thumbmaker/{wid}")
def tm_get(wid: str):
    from . import thumbstore

    return thumbstore.load(wid)


@app.get("/api/thumbmaker/{wid}/frames")
def tm_frames(wid: str):
    from . import thumbstore

    return {"frames": thumbstore.frames(wid)}


@app.get("/api/thumbmaker/{wid}/frame/{name}")
def tm_frame_file(wid: str, name: str):
    from . import thumbstore

    return FileResponse(thumbstore.frame_file(wid, name), media_type="image/jpeg")


@app.post("/api/thumbmaker/{wid}/photo/frame/{k}")
def tm_photo_frame(wid: str, k: int):
    from . import thumbstore

    return thumbstore.photo_from_frame(wid, k)


@app.put("/api/thumbmaker/{wid}/photo")
async def tm_photo_upload(wid: str, request: Request):
    import io as _io

    from PIL import Image

    from . import thumbstore

    try:
        img = Image.open(_io.BytesIO(await request.body()))
    except Exception:
        raise UserError("This file is not an image the app can read (please use JPG or PNG).")
    return thumbstore.set_photo(wid, img, "upload")


class TmUseBody(BaseModel):
    src: str = ""


@app.post("/api/thumbmaker/{wid}/photo/use")
def tm_photo_use(wid: str, body: TmUseBody):
    from . import thumbstore

    return thumbstore.use_photo(wid, body.src)


@app.put("/api/thumbmaker/{wid}/gm1")
def tm_gm1(wid: str, body: dict):
    """The main design "Give me 1 minute": save the settings and draw the live preview (+ the small feed size)."""
    from . import thumbstore

    return thumbstore.gm1_render(wid, body or None)


@app.post("/api/thumbmaker/{wid}/gm1/final")
def tm_gm1_final(wid: str, body: dict):
    """The finished JPG, 1920×1080, under 2 MB."""
    from . import thumbstore

    return thumbstore.gm1_render(wid, body or None, final=True)


class TmFixBody(BaseModel):
    strokes: list[dict] = []
    reset: bool = False


@app.post("/api/thumbmaker/{wid}/photo/fix")
def tm_photo_fix(wid: str, body: TmFixBody):
    from . import thumbstore

    return thumbstore.fix_cutout(wid, body.strokes, body.reset)


@app.post("/api/thumbmaker/{wid}/suggest/{engine}")
def tm_suggest(wid: str, engine: str):
    from . import thumbstore

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    return thumbstore.suggest(wid, engine)


@app.post("/api/thumbmaker/{wid}/generate")
def tm_generate(wid: str, body: TmGenerateBody):
    from . import thumbstore

    return thumbstore.generate(wid, body.mode, body.prompts, body.titles, body.layout, body.behind, body.doodles)


@app.put("/api/thumbmaker/{wid}/version/{vid}")
def tm_update(wid: str, vid: str, body: dict):
    from . import thumbstore

    return thumbstore.update_version(wid, vid, body)


@app.post("/api/thumbmaker/{wid}/version/{vid}/background")
def tm_new_bg(wid: str, vid: str, body: TmBgBody):
    from . import thumbstore

    return thumbstore.new_background(wid, vid, body.prompt)


@app.get("/api/thumbmaker/{wid}/file/{name}")
def tm_file(wid: str, name: str, download: int = 0):
    from . import thumbstore

    f = thumbstore.file(wid, name)
    return FileResponse(f, media_type="image/png" if name.endswith(".png") else "image/jpeg",
                        filename=name if download else None)


@app.get("/api/thumbmaker/{wid}/zip")
def tm_zip(wid: str):
    from fastapi.responses import Response

    from . import thumbstore

    return Response(thumbstore.zip_all(wid), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="thumbnails.zip"'})


@app.get("/api/einstellungen/image-gen")
def image_gen_settings():
    from . import image_gen

    return image_gen.settings()


@app.put("/api/einstellungen/image-gen")
def image_gen_settings_save(body: ImageGenSettingsBody):
    from . import image_gen

    return image_gen.save_settings(body.provider, body.higgsfield_key)


# ---------- Video Studio (Drone Cutter) ----------
class StudioNewBody(BaseModel):
    name: str = ""


class StudioOrderBody(BaseModel):
    order: list[str] = []


@app.get("/api/studio")
def studio_list():
    from .video_studio import music, speed, store, text, transitions
    from .video_studio.color import PRESETS

    return {"projects": store.list_all(), "fonts": list(text.FONTS), "looks": list(PRESETS),
            "lengths": store.LENGTHS, "moods": music.MOODS,
            "transitions": {k: v["label"] for k, v in transitions.TRANSITIONS.items()},
            "ramps": speed.LABELS, "anims_in": text.ANIMS_IN, "anims_out": text.ANIMS_OUT,
            "templates": text.TEMPLATES, "pro_tools": __import__("editor_app.video_studio.ai_tools",
                                                                    fromlist=["status"]).status()}


@app.get("/api/studio/template-example/{tpl}")
def studio_template_example(tpl: str, text: str = "", reel: bool = True):
    """Beispielbild einer Text-Vorlage (für die Auswahl-Kacheln), auf dunklem Verlauf."""
    import io

    from fastapi.responses import Response
    from PIL import Image

    from .video_studio import text as vtext
    if tpl not in vtext.TEMPLATES:
        raise HTTPException(404)
    W, H = (360, 640) if reel else (640, 360)
    sample = text or {"location_title": "SRI LANKA", "location_pin": "Ella, Sri Lanka", "cinematic": "Sri Lanka",
                      "caption": "my favourite place", "subscribe": "SUBSCRIBE", "thank_you": ""}.get(tpl, "Text")
    bg = Image.linear_gradient("L").resize((W, H)).convert("RGB")
    bg = Image.merge("RGB", [c.point(lambda v, k=k: int(40 + v * (0.35, 0.25, 0.45)[k])) for k, c in enumerate(bg.split())])
    fr = vtext.template_frame(tpl, sample, W, H, 1.6, 3.0)
    img = bg.convert("RGBA")
    if fr is not None:
        img.alpha_composite(fr)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.post("/api/studio")
def studio_new(body: StudioNewBody):
    from .video_studio import store

    return store.create(body.name)


@app.get("/api/studio/music")
def studio_music():
    from .video_studio import music

    lib = music.library()
    return {"tracks": [{k: t[k] for k in ("file", "title", "bpm", "duration", "mood", "license")} for t in lib],
            "folder": str(music.MUSIC_DIR), "content_id_note": music.CONTENT_ID_NOTE}


@app.get("/api/studio/{sid}")
def studio_get(sid: str):
    from .video_studio import store

    return store.load(sid)


@app.delete("/api/studio/{sid}")
def studio_delete(sid: str):
    from .video_studio import store

    store.delete(sid)
    return {"ok": True}


@app.put("/api/studio/{sid}/upload/{upload_id}")
async def studio_upload_chunk(sid: str, upload_id: str, request: Request, offset: int = 0):
    from .video_studio import store

    return {"uploaded": store.write_chunk(sid, upload_id, offset, await request.body())}


@app.post("/api/studio/{sid}/upload/{upload_id}/finish")
def studio_upload_finish(sid: str, upload_id: str, name: str = "clip.mp4"):
    from .video_studio import store

    return store.finish_upload(sid, upload_id, name)


@app.put("/api/studio/{sid}/order")
def studio_order(sid: str, body: StudioOrderBody):
    from .video_studio import store

    return store.reorder(sid, body.order)


@app.delete("/api/studio/{sid}/clips/{cid}")
def studio_clip_delete(sid: str, cid: str):
    from .video_studio import store

    return store.remove_clip(sid, cid)


@app.put("/api/studio/{sid}/settings")
def studio_settings(sid: str, body: dict):
    from .video_studio import store

    return store.set_settings(sid, body)


@app.put("/api/studio/{sid}/music")
async def studio_music_upload(sid: str, request: Request, name: str = "music.mp3"):
    from .video_studio import store

    return store.upload_music(sid, name, await request.body())


@app.post("/api/studio/{sid}/generate")
def studio_generate(sid: str, new_variant: int = 0):
    from .video_studio import store

    if new_variant:   # andere Reihenfolge/anderer Song aus demselben Material
        store.update(sid, lambda st: st["settings"].__setitem__("seed", int(st["settings"].get("seed", 0)) + 1))
    return store.enqueue(sid, "generate")


class StudioShotEdit(BaseModel):
    action: str
    value: str | float | dict | None = None


@app.put("/api/studio/{sid}/plan/{fmt}/shot/{k}")
def studio_shot_edit(sid: str, fmt: str, k: int, body: StudioShotEdit):
    from .video_studio import store

    return store.edit_shot(sid, fmt, k, body.action, body.value)


@app.get("/api/studio/{sid}/shot-thumb/{fmt}/{k}")
def studio_shot_thumb(sid: str, fmt: str, k: int):
    from .video_studio import store

    return FileResponse(store.shot_thumb(sid, fmt, k), media_type="image/jpeg")


@app.get("/api/studio/{sid}/looks/{fmt}/{k}")
def studio_looks(sid: str, fmt: str, k: int, strength: float = 1.0):
    from .video_studio import store

    from .video_studio.color import LOOK_CATEGORIES
    return {"looks": store.looks_preview(sid, fmt, k, max(0.0, min(1.5, strength))), "categories": LOOK_CATEGORIES}


@app.put("/api/studio/{sid}/lut")
async def studio_lut(sid: str, request: Request, name: str = "look.cube"):
    from .video_studio import store

    return store.import_lut(sid, name, await request.body())


class StudioRangesBody(BaseModel):
    must: list[list[float]] = []
    never: list[list[float]] = []


@app.put("/api/studio/{sid}/clips/{cid}/ranges")
def studio_ranges(sid: str, cid: str, body: StudioRangesBody):
    from .video_studio import store

    return store.set_ranges(sid, cid, body.must, body.never)


@app.get("/api/studio/{sid}/clips/{cid}/suggestions")
def studio_suggestions(sid: str, cid: str):
    from .video_studio import store

    return {"suggestions": store.suggestions(sid, cid)}


@app.get("/api/studio/{sid}/frame/{cid}")
def studio_frame(sid: str, cid: str, t: float = 0.0):
    from .video_studio import store

    return FileResponse(store.frame_jpg(sid, cid, t), media_type="image/jpeg")


@app.post("/api/studio/{sid}/analyse")
def studio_analyse(sid: str):
    from .video_studio import store

    return store.enqueue(sid, "analyse")


@app.post("/api/studio/{sid}/preview")
def studio_preview(sid: str):
    from .video_studio import store

    return store.enqueue(sid, "preview")


@app.post("/api/studio/{sid}/final")
def studio_final(sid: str):
    from .video_studio import store

    return store.enqueue(sid, "final")


@app.post("/api/studio/{sid}/cancel")
def studio_cancel(sid: str):
    from .video_studio import store

    return store.cancel(sid)


@app.get("/api/studio/{sid}/file/{sub}/{name}")
def studio_file(sid: str, sub: str, name: str, download: int = 0):
    from .video_studio import store

    f = store.file(sid, sub, name)
    mt = {".jpg": "image/jpeg", ".png": "image/png", ".mp4": "video/mp4", ".mov": "video/quicktime"}.get(
        f.suffix.lower(), "application/octet-stream")
    return FileResponse(f, media_type=mt, filename=name if download else None)


# ---------- Give me 1 minute (inside a project, Effects tab) ----------

class Gm1RowBody(BaseModel):
    action: str  # accept | delete | restore | swap
    type: str = ""
    variant: str = ""
    note: str = ""


class Gm1NoteBody(BaseModel):
    note: str = ""


class Gm1SoundBody(BaseModel):
    mode: str = "none"


class Gm1ApproveBody(BaseModel):
    approved: bool = True


@app.get("/api/projects/{pid}/gm1")
def gm1_get(pid: str):
    from .give_minute import store

    return store.view(pid)


@app.put("/api/projects/{pid}/gm1/photo")
async def gm1_photo(pid: str, request: Request, name: str = "photo.jpg"):
    from .give_minute import store

    data = await request.body()
    if len(data) > 40 * 1024 ** 2:
        raise UserError("This image is too big (max. 40 MB).")
    store.set_photo(pid, name, data)
    return store.view(pid)


@app.post("/api/projects/{pid}/gm1/job/{kind}")
def gm1_job(pid: str, kind: str):
    """plan | stills | render | extras. Render is refused until she has approved the stills; everything but
    "plan" is refused when the cuts changed after the plan was made."""
    from .give_minute import store

    if kind not in store.JOBS:
        raise UserError("Unknown step.")
    return store.enqueue(pid, kind)


@app.post("/api/projects/{pid}/gm1/cancel")
def gm1_cancel(pid: str):
    from .give_minute import store

    return store.cancel(pid)


@app.put("/api/projects/{pid}/gm1/row/{rid}")
def gm1_row(pid: str, rid: str, body: Gm1RowBody):
    from .give_minute import store

    store.edit_row(pid, rid, body.action, body.type, body.variant, body.note)
    return store.view(pid)


class Gm1TimeBody(BaseModel):
    start: float | None = None
    end: float | None = None
    snap: bool = False


@app.put("/api/projects/{pid}/gm1/row/{rid}/time")
def gm1_row_time(pid: str, rid: str, body: Gm1TimeBody):
    """Her own start / stop for a row; snap = back to the moment the words are spoken."""
    from .give_minute import store

    store.edit_time(pid, rid, body.start, body.end, body.snap)
    return store.view(pid)


class Gm1TimerBody(BaseModel):
    t0: float | None = None
    off: bool | None = None
    reset: bool = False


@app.put("/api/projects/{pid}/gm1/timer")
def gm1_timer(pid: str, body: Gm1TimerBody):
    """When the countdown pill starts (her own time), off / on, or reset = right after the hook."""
    from .give_minute import store

    store.edit_timer(pid, body.t0, body.off, body.reset)
    return store.view(pid)


class Gm1LookBody(BaseModel):
    scale: float | None = None
    dx: float | None = None
    dy: float | None = None
    reset: bool = False
    piece: str = ""


@app.put("/api/projects/{pid}/gm1/row/{rid}/look")
def gm1_row_look(pid: str, rid: str, body: Gm1LookBody):
    """Her own size (scale) and position (dx / dy in % of the picture) for a row; reset = as designed."""
    from .give_minute import store

    store.edit_look(pid, rid, body.scale, body.dx, body.dy, body.reset, body.piece)
    return store.view(pid)


class Gm1TextBody(BaseModel):
    text: str = ""


@app.put("/api/projects/{pid}/gm1/row/{rid}/text")
def gm1_row_text(pid: str, rid: str, body: Gm1TextBody):
    """Her own text for a row; *word* marks the big word, empty = her spoken words again."""
    from .give_minute import store

    store.edit_text(pid, rid, body.text)
    return store.view(pid)


@app.post("/api/projects/{pid}/gm1/accept-all")
def gm1_accept_all(pid: str):
    from .give_minute import store

    store.accept_all(pid)
    return store.view(pid)


@app.post("/api/projects/{pid}/gm1/note")
def gm1_note(pid: str, body: Gm1NoteBody):
    from .give_minute import store

    store.add_note(pid, body.note)
    return store.view(pid)


@app.put("/api/projects/{pid}/gm1/sound")
def gm1_sound(pid: str, body: Gm1SoundBody):
    from .give_minute import store

    store.set_sound(pid, body.mode)
    return store.view(pid)


@app.put("/api/projects/{pid}/gm1/approve")
def gm1_approve(pid: str, body: Gm1ApproveBody):
    from .give_minute import store

    store.approve(pid, body.approved)
    return store.view(pid)


class Gm1PreviewBody(BaseModel):
    focus: float | None = None


@app.post("/api/projects/{pid}/gm1/preview")
def gm1_preview(pid: str, body: Gm1PreviewBody):
    """Bring the live preview up to date in the background (the moment she looks at first)."""
    from .give_minute import preview, store

    preview.request(pid, body.focus)
    return store.view(pid)


@app.get("/api/projects/{pid}/gm1/preview/{name}")
def gm1_preview_file(pid: str, name: str):
    from .give_minute import preview

    if not re.fullmatch(r"pv_\d+\.mp4", name) or not (preview.folder(pid) / name).exists():
        raise UserError("This preview does not exist any more.")
    return FileResponse(preview.folder(pid) / name, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@app.get("/api/projects/{pid}/gm1/frame")
def gm1_frame(pid: str, t: float = 0.0):
    """One picture of the current plan at this moment – at once, while the moving preview is still rendering."""
    from .give_minute import preview

    return FileResponse(preview.still(pid, t), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/projects/{pid}/gm1/file/{name}")
def gm1_file(pid: str, name: str, download: int = 0):
    from .give_minute import store

    f = store.file(pid, name)
    mt = {".jpg": "image/jpeg", ".png": "image/png", ".mp4": "video/mp4", ".mov": "video/quicktime"}.get(
        f.suffix.lower(), "application/octet-stream")
    return FileResponse(f, media_type=mt, filename=name if download else None,
                        headers={"Cache-Control": "no-store"})


# ---------- Karussell-Generator ----------

class CarouselDraftBody(BaseModel):
    topic: str = ""
    points: int = 5
    language: str = "en"
    project: str = ""  # optional: Video als Grundlage


class CarouselEditBody(BaseModel):
    topic: str | None = None
    cover_title: str | None = None
    teaser: str | None = None
    caption: str | None = None
    theme: str | None = None
    slides: list[dict] | None = None
    hashtags: list[str] | None = None


@app.get("/api/carousels")
def carousels():
    from . import carousel

    return {"carousels": carousel.list_all()}


@app.post("/api/carousels/{engine}")
def carousel_draft(engine: str, body: CarouselDraftBody):
    from . import carousel

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    source, lang = "", body.language if body.language in ("de", "en") else "en"
    if body.project:
        _, _, sentences = _cut_context(body.project)
        source = " ".join(s for _, s in sentences)
        lang = cutstore._transcript(body.project).get("language", lang)
    car = carousel.draft(engine, body.topic, body.points, lang, source)
    return carousel.render(car["id"])


@app.get("/api/carousel/{cid}")
def carousel_get(cid: str):
    from . import carousel

    return carousel.load(cid)


@app.put("/api/carousel/{cid}")
def carousel_edit(cid: str, body: CarouselEditBody):
    from . import carousel

    carousel.update(cid, body.model_dump())
    return carousel.render(cid)


@app.delete("/api/carousel/{cid}")
def carousel_delete(cid: str):
    from . import carousel

    carousel.delete(cid)
    return {"carousels": carousel.list_all()}


@app.get("/api/carousel/{cid}/file/{name}")
def carousel_file(cid: str, name: str):
    from . import carousel

    return FileResponse(carousel.file_path(cid, name), media_type="image/png", filename=name)


@app.get("/api/carousel/{cid}/zip")
def carousel_zip(cid: str):
    from fastapi.responses import Response

    from . import carousel

    return Response(carousel.zip_bytes(cid), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="carousel_{cid}.zip"'})


# ---------- Claude (Schnittstelle) ----------

class KeyBody(BaseModel):
    key: str


class ChatBody(BaseModel):
    messages: list[dict]
    language: str = "en"


@app.get("/api/einstellungen/claude")
def claude_settings(force: int = 0):
    from . import claude

    return claude.status(force=bool(force))          # also checks (at most every few minutes) that the key still works


@app.put("/api/einstellungen/claude")
def claude_save_key(body: KeyBody):
    from . import claude

    claude.save_key(body.key)
    return claude.status()


@app.delete("/api/einstellungen/claude")
def claude_delete_key():
    from . import claude

    claude.delete_key()
    return claude.status()


@app.post("/api/claude/chat")
def claude_chat(body: ChatBody):
    from . import claude

    return {"text": claude.chat(body.messages, claude.chat_system(body.language))}


@app.post("/api/projects/{pid}/reel-texte/claude")
def reel_texts_claude(pid: str, body: ReelIdeaBody):
    from . import captions, claude

    images = _reel_stills(pid)
    prompt, lang = _reel_prompt(pid, body.idea, body.language, bool(images))
    data = captions.parse(claude.ask_json(prompt, claude.REEL_SCHEMA, images=images), lang)
    res = _save_reel(pid, data, "claude", body.idea)
    res["cuts"] = _apply_scenes(pid, data)
    return res


@app.post("/api/projects/{pid}/youtube-texte/claude")
def youtube_texts_claude(pid: str):
    from . import claude, meta

    p = projects.load(pid)
    t, v, sentences = _cut_context(pid, rendered=True)
    prompt = meta.build_prompt(sentences, t.get("language", "de"), v["evaluation"]["new_duration"], p["name"])
    data = meta.parse(claude.ask_json(prompt, claude.YOUTUBE_SCHEMA), v["evaluation"]["new_duration"],
                      t.get("language", "en"))
    data["source"] = "claude"
    _meta_file(pid).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"prompt": prompt, "meta": data, "full_description": meta.full_description(data)}


# ---------- Reels aus YouTube-Videos ----------

class ClipSuggestBody(BaseModel):
    engine: str = "claude"  # claude | ollama
    feedback: str = ""


class ClipEditBody(BaseModel):
    title: str | None = None
    hook_text: str | None = None
    caption: str | None = None
    shorts_title: str | None = None
    hashtags: list[str] | None = None
    texts: list[str] | None = None
    subs: bool | None = None  # Untertitel ins Reel einbrennen


class PartsBody(BaseModel):
    parts: list[list[int]]
    pads: list[list[float]] | None = None


class RefineBody(BaseModel):
    wish: str


@app.get("/api/projects/{pid}/clip-sentences")
def clip_sentences(pid: str):
    """Alle Sätze des Videos (für "mehr dazunehmen / kürzen" bei einem Reel)."""
    from . import clips

    v = cutstore.view(pid)
    _, sent, _, _ = clips.context(cutstore._transcript(pid), v["cutlist"], v["evaluation"]["flags"])
    return {"sentences": [{"id": s["id"], "text": s["text"], "dur": round(s["dur"], 1), "t": round(s["t"], 1)}
                          for s in sent]}


class OwnClipBody(BaseModel):
    start: int  # erstes markiertes Wort
    end: int    # letztes markiertes Wort
    engine: str = "claude"  # "claude" | "ollama" | "none" (Texte selbst schreiben)


@app.post("/api/projects/{pid}/clips/own")
def own_clip(pid: str, body: OwnClipBody):
    """Reel aus einer selbst markierten Stelle; Claude schreibt Hook, Texte, Caption (Inhalt bleibt)."""
    from . import claude, clips

    t = cutstore._transcript(pid)
    v = cutstore.view(pid)
    c = clips.from_selection(t, v["cutlist"], v["evaluation"]["flags"], min(body.start, body.end),
                             max(body.start, body.end))
    note = ""
    if body.engine == "claude" and claude.available() or body.engine == "ollama":
        try:
            c = clips.write_texts(body.engine, t, c)
        except UserError as exc:  # Texte sind ein Zusatz – das Reel gibt es trotzdem
            note = str(exc)
    with clips._lock:
        data = clips.load(pid)
        data["clips"] = [c] + data["clips"]
        clips.save(pid, data)
    return {**data, "new": c["id"], "note": note}


@app.put("/api/projects/{pid}/clips/{cid}/parts")
def set_clip_parts(pid: str, cid: str, body: PartsBody):
    from . import clips

    v = cutstore.view(pid)
    words, sent, duration, tempo = clips.context(cutstore._transcript(pid), v["cutlist"], v["evaluation"]["flags"])
    with clips._lock:
        data = clips.load(pid)
        for k, c in enumerate(data["clips"]):
            if c["id"] == cid:
                data["clips"][k] = clips.apply_parts(c, body.parts, words, v["evaluation"]["flags"], sent,
                                                     duration, tempo, body.pads)
        return clips.save(pid, data)


class SegmentsBody(BaseModel):
    segments: list[list[float]]


@app.put("/api/projects/{pid}/clips/{cid}/segments")
def set_clip_segments(pid: str, cid: str, body: SegmentsBody):
    """Reel timeline: save Carina's own pieces (order, trims, splits) – no rendering needed to watch them."""
    from . import clips

    v = cutstore.view(pid)
    words, _sent, duration, _tempo = clips.context(cutstore._transcript(pid), v["cutlist"], v["evaluation"]["flags"])
    with clips._lock:
        data = clips.load(pid)
        for k, c in enumerate(data["clips"]):
            if c["id"] == cid:
                data["clips"][k] = clips.set_segments(c, body.segments, words, duration)
        return clips.save(pid, data)


@app.post("/api/projects/{pid}/clips/{cid}/refine/{engine}")
def refine_clip(pid: str, cid: str, engine: str, body: RefineBody):
    from . import clips

    if engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    if not body.wish.strip():
        raise UserError("Please write what Claude should change.")
    v = cutstore.view(pid)
    c = clips.get_clip(pid, cid)
    new = clips.refine_one(engine, cutstore._transcript(pid), v["cutlist"], v["evaluation"]["flags"], c, body.wish)
    with clips._lock:
        data = clips.load(pid)
        data["clips"] = [new if x["id"] == cid else x for x in data["clips"]]
        return clips.save(pid, data)


@app.get("/api/projects/{pid}/clips")
def get_clips(pid: str):
    from . import clips

    return clips.load(pid)


@app.post("/api/projects/{pid}/clips/vorschlagen")
def suggest_clips(pid: str, body: ClipSuggestBody):
    from . import clips

    if body.engine not in ("claude", "ollama"):
        raise UserError("Unknown AI.")
    t = cutstore._transcript(pid)
    v = cutstore.view(pid)
    data = clips.load(pid)
    keep = [c for c in data["clips"] if c.get("status") != "vorschlag"]  # freigegebene/gerenderte bleiben
    previous = [c for c in data["clips"] if c.get("status") == "vorschlag"] if body.feedback.strip() else None
    new = clips.suggest(body.engine, t, v["cutlist"], v["evaluation"]["flags"], body.feedback, previous)
    if body.feedback.strip():
        data.setdefault("feedback", []).append(body.feedback.strip())
    data["clips"] = keep + new
    return clips.save(pid, data)


@app.put("/api/projects/{pid}/clips/{cid}")
def edit_clip(pid: str, cid: str, body: ClipEditBody):
    from . import clips, meta

    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if "hashtags" in fields:
        fields["hashtags"] = meta.fix_hashtags(fields["hashtags"], cutstore._transcript(pid).get("language", "en"), [])
    clips.update_clip(pid, cid, **fields)
    return clips.load(pid)


@app.delete("/api/projects/{pid}/clips/{cid}")
def delete_clip(pid: str, cid: str):
    from . import clips

    with clips._lock:
        data = clips.load(pid)
        data["clips"] = [c for c in data["clips"] if c["id"] != cid]
        clips.save(pid, data)
    return data


@app.post("/api/projects/{pid}/clips/{cid}/render")
def render_clip(pid: str, cid: str):
    from . import clips

    c = clips.get_clip(pid, cid)
    if c.get("status") in ("warteschlange", "arbeitet"):
        raise UserError("This reel is already being rendered.")
    clips.update_clip(pid, cid, status="warteschlange", progress=0.0, message="Waiting …", error=None)
    jobs.enqueue_clip(pid, cid)
    return clips.load(pid)


# ---------- Selbst-Aktualisierung ----------

@app.get("/api/update/status")
def update_status(force: bool = False):
    from . import updater

    return updater.status(force)


def _anything_running() -> bool:
    """True while any job works: processing, rendering, reels, a "Give me 1 minute" job or preview, joining videos."""
    from . import clips as _clips
    from . import combine

    if any(v.get("on") for v in list(combine._state.values())):
        return True
    try:
        from .give_minute import preview as _pv
        from .give_minute import store as _gm
        with _pv._cv:
            if any(j.get("working") or j.get("want") for j in _pv._jobs.values()):
                return True
        if _gm.worker_alive() and any((_gm.load(p["id"]).get("job") or {}).get("status") in ("waiting", "running")
                                      for p in projects.list_all() if (_gm.pdir(p["id"]) / "state.json").exists()):
            return True
    except Exception:  # noqa: BLE001 – this check must never break updating
        pass
    clip_busy = any(c.get("status") in ("warteschlange", "arbeitet")
                    for p in projects.list_all() for c in _clips.load(p["id"]).get("clips", []))
    return clip_busy or any(p["status"] in ("warteschlange", "arbeitet")
               or (p.get("render") or {}).get("status") in ("warteschlange", "arbeitet") for p in projects.list_all())


@app.post("/api/update")
def update_now():
    from . import updater

    return updater.update_and_restart(_anything_running())


# ---------- Phone access, start with the PC, automatic updates ----------

class RemoteLoginBody(BaseModel):
    password: str = ""


class RemoteBody(BaseModel):
    phone: bool | None = None
    password: str | None = None
    auto_update: bool | None = None
    keep_awake: bool | None = None
    autostart: bool | None = None


def _remote_view(request: Request) -> dict:
    from . import remote

    listening = _LISTEN_HOST not in ("127.0.0.1", "localhost")
    return {**remote.settings(), "autostart": remote.autostart(), "listening": listening,
            "addresses": remote.addresses(config.PORT) if listening else [],
            "on_this_pc": remote.is_local(request.client.host if request.client else None)}


@app.get("/api/remote")
def remote_get(request: Request):
    return _remote_view(request)


@app.put("/api/remote")
def remote_put(request: Request, body: RemoteBody):
    """Change phone access / password / automatic start. Only possible at the PC itself, never from the phone."""
    from . import remote, updater

    if not remote.is_local(request.client.host if request.client else None):
        raise UserError("For safety this can only be changed at your PC, not from the phone.")
    before = remote.phone_enabled()
    if body.password:
        remote.set_password(body.password)
    remote.update(body.phone, body.auto_update, body.keep_awake)
    if body.autostart is not None:
        remote.set_autostart(body.autostart)
    out = _remote_view(request)
    out["restarting"] = False
    if remote.phone_enabled() != before:                 # listening on the network (or not) needs a restart
        if _anything_running():
            out["restart_needed"] = True
        else:
            import threading
            out["restarting"] = True
            threading.Timer(1.0, lambda: os._exit(updater.RESTART_CODE)).start()
    return out


@app.post("/api/remote/login")
def remote_login(request: Request, body: RemoteLoginBody):
    from . import remote

    token = remote.login(body.password, request.client.host if request.client else "?")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(remote.COOKIE, token, max_age=remote.TOKEN_DAYS * 86400, httponly=True, samesite="strict")
    return resp


@app.get("/login")
def remote_login_page():
    from fastapi.responses import HTMLResponse
    from . import remote

    return HTMLResponse(remote.LOGIN_PAGE, headers={"Cache-Control": "no-store"})


_LISTEN_HOST = config.HOST
_OPEN_PATHS = ("/login", "/api/remote/login", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png")


@app.middleware("http")
async def login_for_other_devices(request: Request, call_next):
    """This PC itself needs no login. Every other device (the phone) must be logged in with her password."""
    from . import remote

    host = request.client.host if request.client else None
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path != "/api/remote/login":
        remote.last_change = time.time()
    if not remote.is_local(host) and request.url.path not in _OPEN_PATHS:
        if not remote.phone_enabled():
            return JSONResponse({"fehler": "Phone access is switched off."}, status_code=403)
        if not remote.valid(request.cookies.get(remote.COOKIE)):
            if request.url.path.startswith("/api"):
                return JSONResponse({"fehler": "Please log in again.", "login": True}, status_code=401)
            from fastapi.responses import RedirectResponse
            return RedirectResponse("/login", status_code=303)
    return await call_next(request)


def _started_version() -> str:
    from . import updater
    global _STARTED_VERSION
    if _STARTED_VERSION is None:
        _STARTED_VERSION = updater.version()
    return _STARTED_VERSION


_STARTED_VERSION: str | None = None


@app.get("/api/engine")
def engine_info():
    """Welche Version dieser laufende Motor beim Start geladen hat (für start.bat: alten Motor ablösen)."""
    return {"version": _started_version(), "running": jobs.running()}


@app.post("/api/stop")
def stop_engine():
    """Motor beenden (start.bat ruft das auf, wenn noch eine alte Version läuft). Unterbrochene Arbeit läuft beim
    nächsten Start automatisch weiter."""
    import threading
    threading.Timer(0.5, lambda: os._exit(0)).start()
    return {"ok": True}


@app.get("/api/version")
def app_version():
    from . import updater

    return {"version": updater.version()}


@app.middleware("http")
async def no_cache_for_page(request: Request, call_next):
    """Die Seite selbst nie zwischenspeichern, damit nach einem Update sofort die neue Oberfläche kommt."""
    response = await call_next(request)
    if not request.url.path.startswith(("/api", "/assets")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# Unbekannte Adresse unter /api: meist läuft noch ein alter Motor mit neuer Oberfläche (nach "Git: Pull")
@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE"])
def unknown_api(rest: str):
    return JSONResponse({"fehler": "The running engine does not know this function yet. Please click "
                                   "\"Update now\" at the top or restart the app (start.bat)."},
                        status_code=404)


# ---------- Oberfläche ----------

if config.FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="oberflaeche")
else:
    @app.get("/")
    def no_frontend():
        return JSONResponse({"fehler": "The interface is missing (frontend/dist). Please use 'start.bat'."})


def run() -> None:
    import uvicorn

    import socket

    import json as _json
    import time as _time
    import urllib.request

    from . import remote

    global _LISTEN_HOST
    url = f"http://{config.HOST}:{config.PORT}"
    # phone access on → listen on the whole home network (every other device needs her password)
    _LISTEN_HOST = "0.0.0.0" if remote.phone_enabled() and config.HOST in ("127.0.0.1", "localhost") else config.HOST

    def busy() -> bool:
        with socket.socket() as sock:
            return sock.connect_ex((config.HOST, config.PORT)) == 0

    if busy():
        # Läuft schon. Gleiche Version → nur Browser öffnen. Ältere Version → ablösen, damit Updates wirken.
        mine = _started_version()
        try:
            with urllib.request.urlopen(url + "/api/engine", timeout=5) as r:
                theirs = _json.loads(r.read().decode()).get("version")
        except Exception:  # noqa: BLE001 – sehr alter Motor kennt /api/engine nicht
            theirs = None
        if theirs == mine:
            print(f"\n  The app is already running. Open {url}\n")
            if not os.environ.get("EDITOR_NO_BROWSER"):
                webbrowser.open(url)
            return
        print("\n  An older version of the app is still running – replacing it …")
        try:
            urllib.request.urlopen(urllib.request.Request(url + "/api/stop", method="POST"), timeout=5)
        except Exception:  # noqa: BLE001
            pass
        for _ in range(20):
            if not busy():
                break
            _time.sleep(0.5)
        if busy():
            print("\n  The old version could not be stopped automatically.\n"
                  "  Please open the Task Manager (Ctrl+Shift+Esc), end \"Python\" and start start.bat again.\n")
            webbrowser.open(url)
            return
    _started_version()
    print(f"\n  Carina's Video Editor is running:  {url}\n  Close this window to stop it.\n")
    if config.HOST in ("127.0.0.1", "localhost") and not os.environ.get("EDITOR_NO_BROWSER"):
        try:
            webbrowser.open(url)
        except Exception:
            pass
    if _LISTEN_HOST == "0.0.0.0":
        for a in remote.addresses(config.PORT):
            print(f"  On your phone ({'everywhere, with Tailscale' if a['kind'] == 'everywhere' else 'home Wi-Fi'}):  {a['url']}")
        print()
    uvicorn.run(app, host=_LISTEN_HOST, port=config.PORT, log_level="warning")


if __name__ == "__main__":
    run()
