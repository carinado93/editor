"""Arbeits-Warteschlange: Videos werden nacheinander verarbeitet (auch mehrere hintereinander)."""
from __future__ import annotations

import json
import queue
import threading
import traceback

import time

from . import clips, cutstore, gaze, media, projects, render, transcribe
from .errors import UserError, explain

class _JobQueue:
    """Warteschlange mit Vorrang: Rendern (Carina wartet darauf) vor Vorbereiten vor Hintergrund-Arbeiten."""
    PRIO = {"rendern": 0, "clip": 0, "vorbereiten": 1, "blick": 2, "buzz": 3, "nachhoeren": 3}

    def __init__(self):
        self._q: queue.PriorityQueue = queue.PriorityQueue()
        self._n = 0
        self._lock = threading.Lock()

    def put(self, job: tuple) -> None:
        if self is _queue and job[1] in BACKGROUND:
            _bg_queue.put(job)  # Hintergrund-Arbeiten blockieren nie das Rendern
            return
        with self._lock:
            self._n += 1
            self._q.put((self.PRIO.get(job[1], 1), self._n, job))

    def get(self) -> tuple:
        return self._q.get()[2]

    def task_done(self) -> None:
        self._q.task_done()

    def join(self) -> None:
        self._q.join()

    def empty(self) -> bool:
        return self._q.empty()


_queue = _JobQueue()
_bg_queue = _JobQueue()
BACKGROUND = {"blick", "buzz", "nachhoeren"}
_started = False

# Anteil der Schritte am Gesamtfortschritt
STEPS = [
    ("pruefen", "Checking video", 0.01),
    ("ton", "Preparing audio track", 0.04),
    ("vorschau", "Creating preview video", 0.25),
    ("transkript", "Creating transcript", 0.70),
]


def enqueue(pid: str) -> None:
    projects.update(pid, status="warteschlange", message="Waiting to be processed …", error=None)
    _queue.put((pid, "vorbereiten", {}))


def enqueue_render(pid: str, quality: str) -> None:
    p = projects.load(pid)
    if p["status"] != "fertig":
        raise UserError("The video is still being prepared. Please wait until it is done.")
    if (p.get("render") or {}).get("status") in ("warteschlange", "arbeitet"):
        raise UserError("The video is already being rendered.")
    if quality not in render.QUALITIES:
        raise UserError("Unknown quality.")
    job = f"{time.time():.6f}"
    media.CANCEL.discard(f"{pid}:rendern")
    projects.update(pid, render={"status": "warteschlange", "progress": 0.0, "message": "Waiting …",
                                 "error": None, "quality": quality, "job": job})
    _queue.put((pid, "rendern", {"quality": quality, "job": job}))


def enqueue_clip(pid: str, cid: str) -> None:
    job = f"{time.time():.6f}"
    media.CANCEL.discard(f"{pid}:{cid}")
    clips.update_clip(pid, cid, job=job)
    _queue.put((pid, "clip", {"cid": cid, "job": job}))


def _outdated(pid: str, kind: str, opts: dict) -> bool:
    """Wurde dieser Auftrag abgebrochen und inzwischen neu gestartet? Dann den alten nicht mehr ausführen."""
    try:
        if kind == "rendern":
            return (projects.load(pid).get("render") or {}).get("job") != opts.get("job")
        if kind == "clip":
            return clips.get_clip(pid, opts["cid"]).get("job") != opts.get("job")
    except Exception:
        return False
    return False


def _render_clip(pid: str, cid: str) -> None:
    from . import clips, config, cuts, gaze

    p = projects.load(pid)
    c = clips.get_clip(pid, cid)

    def rep(f: float, msg: str):
        media.check_cancel()
        clips.update_clip(pid, cid, status="arbeitet", progress=round(f, 3), message=msg)

    rep(0.0, "Starting …")
    t = json.loads(projects.path(pid, "transkript.json").read_text(encoding="utf-8"))
    v = cutstore.view(pid)
    gf = projects.path(pid, "blick.json")
    face = gaze.face_box(json.loads(gf.read_text(encoding="utf-8"))) if gf.exists() else None
    name = render.safe_name(c.get("title") or p["name"])
    out = projects.path(pid, "export") / f"reel_{name}_{time.strftime('%H%M%S')}.mp4"
    _CURRENT_OUT[pid + ":" + cid] = out
    res = render.render_clip(projects.path(pid, p["original_file"]), p["info"], c["segments"], out,
                             projects.path(pid, "cache"), cuts.flat_words(t), v["evaluation"]["flags"],
                             c.get("hook_text", ""), face, str(config.ROOT / "assets" / "fonts"), rep,
                             c.get("texts", []), [o for o in c.get("fx", []) if o.get("on", True)],
                             subs=c.get("subs", True))
    # auch auf den Desktop: SOCIAL MEDIA APP/Reels/<Projekt>/
    from . import outbox
    title = c.get("title") or "Reel"
    outbox.save("reels", out, f"{title}.mp4", sub=p["name"])
    if res.get("srt"):
        outbox.save("reels", out.parent / res["srt"], f"{title}.srt", sub=p["name"])
    clips.update_clip(pid, cid, status="fertig", progress=1.0, message="Done", file=res["file"],
                      size=res["size"], srt=res["srt"])


def _render(pid: str, quality: str) -> None:
    p = projects.load(pid)

    def rep(f: float, msg: str):
        media.check_cancel()
        projects.update(pid, render={**(projects.load(pid).get("render") or {}), "status": "arbeitet",
                                     "progress": round(f, 4), "message": msg})

    rep(0.0, "Rendering starts …")
    v = cutstore.view(pid)
    segments = v["evaluation"]["keep"]
    name = render.safe_name(p["name"])
    suffix = "reel" if p["mode"] == "reel" else "schnitt"
    out = projects.path(pid, "export") / f"{name}_{suffix}_{time.strftime('%Y%m%d-%H%M%S')}.mp4"
    _CURRENT_OUT[pid + ":rendern"] = out
    tf = projects.path(pid, "transkript.json")
    gf = projects.path(pid, "blick.json")
    from . import config, cuts
    options = {
        **v["cutlist"]["render_options"],
        "words": cuts.flat_words(json.loads(tf.read_text(encoding="utf-8"))),
        "flags": v["evaluation"]["flags"],
        "buzzwords": v["cutlist"].get("buzzwords", []),
        "overlays": [o for o in v["cutlist"].get("overlays", []) if o.get("on", True)],
        "speed": v["cutlist"].get("speed", []),
        "gaze": json.loads(gf.read_text(encoding="utf-8")) if gf.exists() else None,
        "fonts_dir": str(config.ROOT / "assets" / "fonts"),
    }
    result = render.render(projects.path(pid, p["original_file"]), p["info"], segments, out,
                           projects.path(pid, "cache"), quality, rep, options)
    # Schnittliste zum fertigen Video dazulegen (zum Nachvollziehen)
    (out.with_suffix(".schnitte.json")).write_text(
        json.dumps({"keep": segments, "settings": v["cutlist"]["settings"], "speed": v["cutlist"].get("speed", []),
                    "duration": result.get("duration")}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    # auch auf den Desktop: SOCIAL MEDIA APP/YouTube videos (bzw. Reels beim "Reel veredeln")
    from . import outbox
    kind = "reels" if p["mode"] == "reel" else "youtube"
    nice = f"{p['name']} {time.strftime('%Y-%m-%d %H-%M')}"
    outbox.save(kind, out, f"{nice}.mp4")
    for extra in [result.get("srt")] + list(result.get("extra") or []):
        if isinstance(extra, str) and (out.parent / extra).exists() and extra.endswith(".srt"):
            outbox.save(kind, out.parent / extra, f"{nice}.srt")
    exports = (projects.load(pid).get("exports") or []) + [{**result, "created": time.time(), "fingerprint": v.get("fingerprint")}]
    projects.update(pid, exports=exports,
                    render={"status": "fertig", "progress": 1.0, "message": "Done", "error": None,
                            "quality": quality, "file": result["file"]})


def _process(pid: str) -> None:
    p = projects.load(pid)
    src = projects.path(pid, p["original_file"])
    done = 0.0

    def stage(key: str):
        nonlocal done
        label, weight = next((l, w) for k, l, w in STEPS if k == key)
        base = done

        def report(f: float, msg: str | None = None):
            projects.update(pid, status="arbeitet", step=key, progress=round(base + weight * f, 4),
                            message=msg or label)
        report(0.0)
        done += weight
        return report

    rep = stage("pruefen")
    info = media.probe(src)
    thumb = projects.path(pid, "bild.jpg")
    if not thumb.exists():
        media.thumbnail(src, thumb, min(1.0, info["duration"] / 2))
    projects.update(pid, info=info)  # erst jetzt, damit das Vorschaubild schon da ist
    rep(1.0)

    wav = projects.path(pid, "ton.wav")
    rep = stage("ton")
    silent = not info["has_audio"]
    if silent and p["mode"] == "youtube":
        raise UserError("The video has no audio track. For the YouTube rough cut the app needs your voice. "
                        "For silent clips please choose the mode \"Enhance a reel\".")
    if not silent and not wav.exists():
        media.extract_audio(src, wav, info, lambda f: rep(f))

    # Vorschau-Video und Transkript laufen gleichzeitig (Video-Chip und Spracherkennung stören sich kaum).
    base = done
    w_proxy = next(w for k, _, w in STEPS if k == "vorschau")
    w_trans = next(w for k, _, w in STEPS if k == "transkript")
    state = {"proxy": 0.0, "trans": 0.0, "msg": "Preparing transcript …"}
    lock = threading.Lock()

    def push():
        with lock:
            f_p, f_t, msg = state["proxy"], state["trans"], state["msg"]
        extra = f" · preview video {f_p:.0%}" if f_p < 1 else ""
        projects.update(pid, status="arbeitet", step="transkript" if f_p >= 1 else "vorschau",
                        progress=round(base + w_proxy * f_p + w_trans * f_t, 4), message=msg + extra)

    def on_proxy(f: float):
        with lock:
            changed = int(f * 100) != int(state["proxy"] * 100)
            state["proxy"] = f
        if changed:
            push()

    def on_trans(f: float, msg: str):
        with lock:
            state["trans"], state["msg"] = f, msg
        push()

    proxy = projects.path(pid, "vorschau.mp4")
    proxy_error: list[BaseException] = []

    def proxy_job():
        try:
            if not proxy.exists():
                media.make_proxy(src, proxy, info, on_proxy)
            on_proxy(1.0)
        except BaseException as exc:  # noqa: BLE001
            proxy_error.append(exc)

    t = threading.Thread(target=proxy_job, daemon=True, name="vorschau")
    t.start()
    settings = p.get("settings", {})
    if silent:  # stummer Clip (Reel): kein Transkript, Texte kommen aus Carinas Idee/Prompt
        lang = settings.get("language", "auto")
        result = {"language": lang if lang in ("de", "en") else "en", "model": "-", "device": "-",
                  "duration": info["duration"], "segments": [], "silent": True}
        on_trans(1.0, "Kein Ton – Texte kommen aus deiner Idee")
    else:
        result = transcribe.transcribe(wav, projects.path(pid, "cache"), settings.get("model", "auto"),
                                       settings.get("language", "auto"), on_trans)
    if t.is_alive():
        on_trans(1.0, "Transcript done, preview video is still being created")
    t.join()
    if proxy_error:
        raise proxy_error[0]
    projects.path(pid, "transkript.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    words = sum(len(s["words"]) for s in result["segments"])
    if p["mode"] in ("youtube", "reel"):
        cutstore.create(pid, result)  # Schnittvorschläge (Reel: Texte, ohne Schnitte) gleich mit berechnen
        projects.update(pid, status="arbeitet", step="blick", progress=0.97, message="Gaze detection …")
        _gaze(pid)
        _bg_queue.put((pid, "buzz", {}))  # Animationen/Buzzwords im Hintergrund planen (blockiert nichts)
    if projects.load(pid).get("from_idea"):  # Reel aus einer Idee: Texte + Effekte gleich von Claude
        from . import idea_reel
        try:
            note = idea_reel.auto_texts(pid, lambda m: projects.update(pid, status="arbeitet", progress=0.98,
                                                                       message=m))
        except Exception as exc:  # noqa: BLE001 – Reel ist trotzdem fertig, Texte kann sie selbst anstoßen
            traceback.print_exc()
            note = f"Claude could not write the texts automatically ({explain(exc)}). Press “Write with Claude” below."
        projects.update(pid, idea_note=note)
    projects.update(pid, status="fertig", step="", progress=1.0, message="Done",
                    transcript={"language": result["language"], "model": result["model"],
                                "device": result["device"], "words": words})


def _gaze(pid: str) -> None:
    """Blick-Erkennung auf dem Vorschau-Video. Fehler hier stoppen nichts (ist nur ein Zusatz)."""
    out = projects.path(pid, "blick.json")
    if out.exists():
        try:
            if json.loads(out.read_text(encoding="utf-8")).get("version") == gaze.VERSION:
                return
        except ValueError:
            pass
    try:
        def rep(f: float):
            p = projects.load(pid)
            if p["status"] == "arbeitet":
                projects.update(pid, message=f"Gaze detection ({f:.0%})")
        data = gaze.analyze(projects.path(pid, "vorschau.mp4"), rep)
        out.write_text(json.dumps(data), encoding="utf-8")
        cutstore.refresh(pid)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def _gaze_current(pid: str) -> bool:
    f = projects.path(pid, "blick.json")
    try:
        return f.exists() and json.loads(f.read_text(encoding="utf-8")).get("version") == gaze.VERSION
    except ValueError:
        return False


def _relisten_needed(p: dict) -> bool:
    if p["mode"] != "youtube" or not projects.path(p["id"], "ton.wav").exists():
        return False
    try:
        t = json.loads(projects.path(p["id"], "transkript.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    from . import relisten
    return bool(t.get("segments")) and t.get("relisten", 0) < relisten.VERSION


def _relisten(pid: str) -> None:
    """Ältere Projekte: versteckte Retakes und "äh"s nachträglich finden (einmalig)."""
    from . import cuts, relisten
    p = projects.load(pid)
    if not _relisten_needed(p):
        return
    tf = projects.path(pid, "transkript.json")
    t = json.loads(tf.read_text(encoding="utf-8"))
    status = {k: p.get(k) for k in ("status", "message", "progress")}
    try:
        def rep(f: float, msg: str):
            projects.update(pid, message=f"{msg} ({f:.0%})")
        transcribe.relisten_existing(projects.path(pid, "ton.wav"), t, rep)
        new_words = cuts.flat_words(t)
        old_to_new = [k for k, w in enumerate(new_words) if not w.get("neu")]
        tf.write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
        cutstore.remap_words(pid, old_to_new)
        cutstore.refresh(pid)
        if p.get("transcript"):
            projects.update(pid, transcript={**p["transcript"], "words": len(new_words)})
    except Exception:  # noqa: BLE001 – Zusatz, darf nichts kaputt machen
        traceback.print_exc()
    finally:
        projects.update(pid, message=status["message"] or "Done")


def _buzz(pid: str) -> None:
    try:
        p = projects.load(pid)
        if p["mode"] == "youtube":
            if p["status"] == "arbeitet":
                projects.update(pid, message="Planning animations …")
            cutstore.auto_animations(pid)  # YouTube: Animationen im Stil von Carinas eigenem Schnitt
            return
        cutstore.auto_buzzwords(pid)
    except Exception:  # noqa: BLE001 – Zusatzfunktion, darf nichts stoppen
        traceback.print_exc()


RUNNING: dict[str, dict] = {}  # was die App gerade macht (für "Wartet …" in der Oberfläche)


def running() -> list[dict]:
    out = []
    for lane, job in list(RUNNING.items()):
        try:
            name = projects.load(job["pid"])["name"]
        except Exception:  # noqa: BLE001
            name = job["pid"]
        out.append({"lane": lane, "project": job["pid"], "name": name, "kind": job["kind"],
                    "seconds": int(time.time() - job["started"])})
    return out


_CURRENT_OUT: dict[str, Path] = {}  # halbfertige Datei des laufenden Auftrags (wird beim Abbrechen gelöscht)


def job_key(pid: str, kind: str, opts: dict | None = None) -> str:
    return f"{pid}:{opts['cid']}" if kind == "clip" and opts else f"{pid}:{kind}"


def cancel(pid: str, cid: str | None = None) -> None:
    """Final render (oder Reel) abbrechen – egal ob er wartet oder schon läuft."""
    from . import clips
    media.CANCEL.add(f"{pid}:{cid}" if cid else f"{pid}:rendern")
    # wartet er noch? Dann gleich als abgebrochen zeigen (der Arbeiter überspringt ihn später)
    if cid:
        c = clips.get_clip(pid, cid)
        if c.get("status") == "warteschlange":
            clips.update_clip(pid, cid, status="vorschlag", progress=0.0, message="Cancelled", error=None)
    else:
        r = projects.load(pid).get("render") or {}
        if r.get("status") == "warteschlange":
            projects.update(pid, render={**r, "status": "abgebrochen", "message": "Cancelled", "error": None})


def _cleanup(key: str) -> None:
    out = _CURRENT_OUT.pop(key, None)
    if out is None:
        return
    for f in out.parent.glob(out.stem + "*"):  # halbfertiges Video + Zwischendateien (.tmp, .fx, .srt …)
        try:
            f.unlink()
        except OSError:
            pass


def _worker(q: "_JobQueue | None" = None) -> None:
    q = q or _queue
    lane = "main" if q is _queue else "background"
    while True:
        pid, kind, opts = q.get()
        RUNNING[lane] = {"pid": pid, "kind": kind, "started": time.time()}
        key = job_key(pid, kind, opts)
        media.set_job(key)
        try:
            if kind in ("rendern", "clip") and _outdated(pid, kind, opts):
                continue  # finally räumt auf
            if key in media.CANCEL:
                raise media.Cancelled()
            if kind == "rendern":
                _render(pid, opts["quality"])
            elif kind == "clip":
                _render_clip(pid, opts["cid"])
            elif kind == "blick":
                _gaze(pid)
                _buzz(pid)
            elif kind == "buzz":
                _buzz(pid)
            elif kind == "nachhoeren":
                _relisten(pid)
            else:
                _process(pid)
        except media.Cancelled:
            _cleanup(key)
            try:
                if kind == "clip":
                    from . import clips
                    clips.update_clip(pid, opts["cid"], status="vorschlag", progress=0.0, message="Cancelled",
                                      error=None)
                elif kind == "rendern":
                    r = projects.load(pid).get("render") or {}
                    projects.update(pid, render={**r, "status": "abgebrochen", "message": "Cancelled", "error": None})
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001 – alles abfangen und verständlich anzeigen
            traceback.print_exc()
            try:
                if kind == "clip":
                    from . import clips
                    clips.update_clip(pid, opts["cid"], status="fehler", error=explain(exc), message="Error")
                elif kind == "rendern":
                    r = projects.load(pid).get("render") or {}
                    projects.update(pid, render={**r, "status": "fehler", "error": explain(exc), "message": "Error"})
                elif kind == "vorbereiten":
                    projects.update(pid, status="fehler", error=explain(exc), message="Error")
                # Hintergrund-Arbeiten (Blick, Animationen, Nachhören): nur protokollieren, Projekt bleibt fertig
            except Exception:
                pass
        finally:
            media.set_job(None)
            media.CANCEL.discard(key)
            _CURRENT_OUT.pop(key, None)
            RUNNING.pop(lane, None)
            q.task_done()


def start() -> None:
    """Startet die Warteschlange und setzt unterbrochene Projekte fort."""
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_worker, daemon=True, name="verarbeitung").start()
    threading.Thread(target=_worker, args=(_bg_queue,), daemon=True, name="hintergrund").start()
    for p in reversed(projects.list_all()):
        # Reels, deren Rendern beim letzten Mal unterbrochen wurde, wieder freigeben (sonst bleibt der Knopf gesperrt)
        try:
            data = clips.load(p["id"])
            stuck = [c for c in data.get("clips", []) if c.get("status") in ("warteschlange", "arbeitet")]
            for c in stuck:
                c.update(status="vorschlag", progress=0.0, message="", error=None)
            if stuck:
                clips.save(p["id"], data)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        if (p.get("render") or {}).get("status") in ("warteschlange", "arbeitet"):
            # Rendern wurde unterbrochen (App geschlossen): freigeben, sonst bleibt "Final render" gesperrt
            projects.update(p["id"], render={**p["render"], "status": "fehler",
                                             "error": "Rendering was interrupted (app closed). Please start it again."})
        if p["status"] in ("warteschlange", "arbeitet"):
            enqueue(p["id"])
        elif p["status"] == "fertig" and p["mode"] in ("youtube", "reel") and not _gaze_current(p["id"]):
            _queue.put((p["id"], "blick", {}))  # ältere Projekte bekommen die Blick-Erkennung nachträglich
        elif p["status"] == "fertig" and p["mode"] in ("youtube", "reel"):
            if _relisten_needed(p):
                _queue.put((p["id"], "nachhoeren", {}))  # ältere Projekte: versteckte Retakes nachträglich finden
            _queue.put((p["id"], "buzz", {}))  # einmalig automatische Buzzwords (macht nichts, wenn schon erledigt)

