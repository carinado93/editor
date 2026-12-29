# Fortschritt

## Stand: 8. November 2026

> **15 Dec 2026 (Thumbnail tab: "Give me 1 minute" is the main design):** Her two published thumbnails (STARTING OVER, ANXIETY) are now the default design of the Thumbnail tab, with her own photos. One renderer for both places: `backend/editor_app/give_minute/thumbnail.py` (`compose(photo, options, face, mask, width)`); `give_minute/extras.thumbnail` (the mode's own thumbnail) only calls it. Look: her photo on one side (only scaled/moved/cropped, never recoloured or mirrored), the other side = a strip of the same photo without her, stretched + blurred (never the whole picture), there a left-aligned block: italic "give me 1 minute…" (Cormorant, brown #4A3A30), Anton brown middle line(s), topic huge in lilac #7A649E on one or two lines. Automatic: text side (she clearly on one side → other side; she near the middle → the brighter, calmer photo edge; her choice / "Flip sides" wins), face at about 3/4 of the width, line breaks and sizes fitted against her person mask so the text never touches her or leaves the picture and the topic is as large as fits; readability check (contrast of each line against what is behind it → a soft light veil on the text side only, never on her, plus a warning if still low; warning when the topic's letters get under 22 px at 320 px wide). Thumbnail tab (`frontend/src/ThumbGm1.tsx`, `ThumbMaker.tsx`): upload on the start page → preview at once (placeholder "YOUR TOPIC" until she types; no download with the placeholder); fields topic / middle line (two quick choices) / small line; text side, text size, text up/down, photo zoom, photo left/right, up/down, lighten; live preview + feed sizes 320 px and 168 px; "Download JPG" = 1920×1080 under 2 MB (also on the Desktop). Photos used before (other thumbnails, project thumbnails, Give-me-1-minute photos) can be picked again. Opened from a project with a Give-me-1-minute plan the topic and her promise line are prefilled. The older designs (botanical, blurred photo, my colours, AI) are unchanged behind "Other designs". API: `PUT /api/thumbmaker/{wid}/gm1`, `POST …/gm1/final`, `GET /api/thumbmaker/photos`, `POST …/photo/use`. Tests: `backend/tests/test_thumb_gm1.py`. Known differences to her two originals: the two brown lines are left-aligned (in her ANXIETY thumbnail they are centred to each other), "ANXIETY" is plain Anton (hers is about 6 % wider) and the photo sits up to ~50 px differently; all adjustable with the sliders.
>
> **26 Nov 2026 (CapCut-style labels and examples):** Every symbol button now has a tooltip "Name – what it does" (styled bubble, `Tooltips` in `frontend/src/Pickers.tsx`; any `title="Name – explanation"` is shown that way, symbol-only buttons without a title get a default text). Plain dropdowns for choices with a look were replaced by `ExamplePicker` (grid with categories, search and one example per option): effect type (example picture of each effect on the project's own video, new endpoint `GET /api/projects/{pid}/effects/example/{type}`, cached in `fx_beispiele/`), Video Studio font (her title text in each font), title animation in/out (looping), colour look (her first clip with an approximate CSS look), caption style, transitions (animated A→B), shot mask shape, shot text template (new endpoint `GET /api/studio/template-example/{tpl}`), reel text animation, combine transitions, reel cover colour.
>
> **10 Nov 2026:** The whole app interface is now in English (all pages, buttons, hints, plus the progress, error and warning messages from the engine). The prompts sent to Claude/Ollama are unchanged, so texts are still written in German or English as chosen. From now on, notes are in English.

**Phase:** Meilenstein 3 fertig (Blick, Zoom, Ton, Untertitel, Buzzwords). Wartet auf Carinas Test und OK für Meilenstein 4.

### Erledigt
- [x] Recherche → `RESEARCH.md`
- [x] Bauplan mit 7 Meilensteinen → `BAUPLAN.md` (Carina hat ihn am 8.11. freigegeben)
- [x] Eigenes Repo `carinado93/editor`
- [x] **Meilenstein 1**
  - `start.bat` (installiert beim ersten Start uv, Python 3.12, ffmpeg und, bei Nvidia-Karte, die CUDA-Bibliotheken)
  - Upload per Drag&Drop in 8-MB-Stücken (mehrere GB, mehrere Dateien nacheinander), Projektliste, Modus-Wahl
  - Vorschau-Video 540p (NVENC, wenn verfügbar) und Transkript laufen **gleichzeitig**
  - Transkript: faster-whisper mit Wort-Zeitstempeln, Sprache automatisch, GPU → `large-v3-turbo`, sonst `small`,
    automatischer Wechsel auf den Prozessor, falls die Grafikkarte nicht klappt
  - Lange Videos (z. B. 20 Min) in ~10-Min-Stücken, geschnitten an leisen Stellen; jedes Stück wird gespeichert,
    nach Abbruch geht es dort weiter
  - Review-Ansicht: Player + Transkript, Klick auf Wort springt hin, aktuelles Wort wird hervorgehoben,
    unsichere Wörter gepunktet
  - Deutsche Fehlermeldungen, README in einfachem Deutsch, 3 automatische Tests (`uv run --group dev pytest`)
  - Test mit Carinas Video (DJI, 2:44, 1512×2688, HEVC 60 fps, 1,1 GB): Upload → fertig in ca. 3 Min auf einem
    4-Kern-Prozessor ohne Grafikkarte. Transkript Englisch, 294 Wörter, alle Retakes sind im Text erhalten.

- [x] **Meilenstein 2** (YouTube-Rohschnitt)
  - `cuts.py`: Retakes (Neuanfang mit denselben Wörtern, letzte Version bleibt, mehrere Anläufe → nur der letzte),
    Signalwörter (nur wenn allein gesprochen), doppelte/abgebrochene Wörter, Füllwörter (Schalter pro Wort),
    Pausen kürzen (locker 0,75→0,5 s / normal 0,45→0,3 s / straff 0,3→0,18 s)
  - Carinas Regeln (8.11.): max. **5 s Sprechen** zwischen erstem Versuch und Neuanfang (Denkpausen zählen nicht),
    wiederholte ganze Sätze werden immer geschnitten (sie wiederholt Sätze nie absichtlich).
    Zwei gleiche Wörter zählen nur am Satz-/Teilsatzanfang (sonst Fehltreffer wie „in the … in the“).
  - `cutstore.py`: schnitte.json pro Projekt, nicht-destruktiv, Rückgängig (50 Schritte), Einstellungen neu berechnen
    behält manuelle Änderungen
  - Review-UI: farbig durchgestrichen nach Grund, Vorschläge gestrichelt, Pausen-Kästchen, Auswahl + Löschen/Zurücknehmen,
    Entf / Strg+Z / Leertaste, Tempo-Knöpfe, Vorschau überspringt Schnitte live, Zeitleiste
  - `render.py`: Schnittkanten auf ganze Bilder gerundet (Bild/Ton bleiben synchron), Ton per numpy mit 10-ms-Blenden
    (keine Knackser), Video per ffmpeg `select`, H.264 CRF 18 (NVENC cq 19), AAC 192k, 1080p/4K/Original
  - Test mit Carinas Video: 2:44 → 1:09, alle Retakes raus, Bild und Ton exakt gleich lang (69,903 s),
    keine Knackser an 17 Schnittkanten, erneute Transkription des Ergebnisses: kein angeschnittenes Wort
  - 17 automatische Tests

- [x] Carina hat getestet (8.11.): Grafikkarte wird genutzt, Schnitte passen bei eigenem Video.
- [x] **Meilenstein 3**
  - `gaze.py`: MediaPipe Face Landmarker (Blendshapes + Kopfhaltung), 5 Bilder/s auf dem Vorschau-Video,
    Kalibrierung per Median, Ereignisse ≥ 1,5 s → Erkennung „blick“ (immer nur Vorschlag). Speichert auch
    Gesichtsposition (Zoom-Ausschnitt, Text-Platzierung) und Lächeln/Augen zu (für Thumbnails in M4).
    Test: 2:44-Video in 16 s analysiert, 4 Stellen gefunden (3 klar richtig, 1 grenzwertig).
    Ältere Projekte bekommen die Analyse beim App-Start nachträglich.
  - Render: Zoom-Wechsel per `zoompan` (pro Abschnitt 100/108/115 %, Gesicht als Mittelpunkt), Ton: Kompressor +
    `loudnorm` 2-Pass auf −14 LUFS (gemessen: −14,0 LUFS, −1,3 dBTP), optional `afftdn`
  - `subtitles.py`: SRT (immer bei „srt“/„einbrennen“), eingebrannt per ASS/libass mit Poppins SemiBold auf Creme-Box,
    Karaoke optional; Buzzwords als Pop-Animation (Cormorant Garamond Bold, tiefes Lila auf Flieder),
    Hochformat: Untertitel 70 % Höhe, Buzzwords unter dem Gesicht; Querformat: Buzzwords neben dem Gesicht
  - `llm.py`: Ollama (gemma3:12b) schlägt Buzzwords vor (ca. eins pro 15 s), verständliche Meldung, wenn Ollama nicht läuft
  - Schriften in `assets/fonts` (OFL-Lizenzen liegen bei)
  - UI: Buzzword-Knopf, lila Blick-Vorschläge, Render-Optionen, Text-Vorschau direkt über dem Video
  - 20 automatische Tests

- [x] **Thumbnail maker (17 Nov 2026, merged to main after Carina's OK)**
  - New "Thumbnail" page (`#/thumbnail`) plus a "🎨 Thumbnail maker" button in every YouTube project (step-thumb card;
    the existing frame suggestions and CoverStudio stay unchanged).
  - Flow: photo (upload or one of 12 video frames) → cut-out (`fx.Segmenter` + GrabCut refine, finger/hair fix) →
    background description + "Suggest" (Claude: 3 backgrounds + 3 two-word titles, proposals only) → 3 versions
    ("3 backgrounds, same title" or "1 background, 3 titles") → grid with a 360 px phone preview → edit title, layout,
    text behind/in front, doodles, drag/arrow/size for her and for the title, "New background" for one version →
    download one PNG or a zip of all 3 (also saved in the project folder and in the Desktop outbox).
  - `image_gen.py`: `generate(prompt, w, h)`; providers: Pollinations (free, no key, default), Higgsfield
    (`api.higgsfield.ai`, model `bytedance/seedream/v4/text-to-image`, key `HF_KEY=id:secret` in `.env`,
    set in Settings → Thumbnail backgrounds), or "frame". Any failure/offline → blurred, darkened frame of her own
    photo (different crop per version). Prompt suffix always added (photorealistic, no people/text/logos, empty top).
    Cost shown before generating. Neither Pollinations nor Higgsfield could be reached from the dev container, so
    the real API calls are untested; the Higgsfield price (~$0.03/image) is an estimate.
  - `thumbmaker.py`: 1280×720 PNG < 2 MB; dark top ramp; her big, soft shadow, never graded; Poppins Black white word 1,
    lilac play tag #B79CE0, Cormorant Garamond Bold Italic word 2 with lilac brush underline; layouts top / two /
    side / auto; tries scale × lower × font size until text avoids face and (behind mode) ≥70 % of each word and
    the first letter stay visible, otherwise warns. Draw order bg → text (behind) → her → text (front) → tag → doodles.
  - `thumbstore.py` + `/api/thumbmaker/*` endpoints, `/api/einstellungen/image-gen`.
  - Tests `tests/test_thumbmaker.py`: fake generator (size, words not on face box, PNG < 2 MB, 3 versions) and the
    "text behind me" pixel check (opaque cut-out stays on top, ≥70 % visible). 79 tests pass.
  - "My colours" mode (Carina's wish, 17 Nov): 3 versions, each a soft gradient of 2 of her colours – lilac #C9B3EC +
    dusty rose #E8B9B7, pink + yellow #FAE8A5, yellow + lilac – with blurred light circles, fine grain and a plum top for
    the white title (`image_gen.colour_background`). Local, free, no AI; it is the default mode. Pink = dusty rose measured from her
    meditation thumbnails (pill #E8B9B7, light blush #F2D6D2), now also in the brand skill. Extra pairs white #FEF8F3 + pink and lilac + white;
    she picks a pair for each of the 3 versions (defaults lilac+pink, pink+yellow, yellow+lilac) and can switch per version.
  - "My own background, blurred" mode (Carina's wish, 17 Nov, reference: George Alexander-style thumbnails – real room,
    soft, person sharp): her photo's background with her removed first (cv2 inpaint of the cut-out mask, `cut_box` saved
    in state) and Gaussian blur 6 / 12 / 22 px for the 3 versions; no colour change. Pickable per version too.
  - Tested with Carina's own photo (17 Nov, desk + microphone, raised hand): fingers, nails, glasses, hair and mic are
    clean. Fixes from that test: (1) the segmenter takes her red armchair and plant leaves as "person" → new eraser /
    bring-back brush on the cut-out (`POST /photo/fix`, full mask kept as mask.png / mask_auto.png, versions re-render);
    (2) uncertain edge pixels no longer kept as a semi-transparent room veil (alpha remap 0.3–0.75 in `refine_mask`);
    (3) sizing by face height (≤38 % of H) and up to 1.15·W wide, so wide photos (arms out) stay big; (4) sides where
    she is cut off in the photo (`cut_box` touches the edge) are snapped to the frame edge; (5) no plum shadow behind her on her own blurred room (only the text uses lilac), edge snap tolerance 1.2 %;
    (6) if "text behind me"
    cannot keep ≥70 % of each word, the title goes in front of her with a note instead of hiding letters.

- [ ] **Video Studio – step 2 MVP (18 Nov 2026, branch `video-studio`, waiting for Carina's drone clips + OK)**
  - Plan approved (CapCut replacement: Drone Cutter + clip editor, 9 build steps). New menu entry "Video Studio"
    (`#/studio`), code in `backend/editor_app/video_studio/` and `frontend/src/video-studio/StudioPage.tsx`.
  - Drone Cutter MVP, working end to end:
    - chunked upload of 1..N clips (drag to reorder);
    - analysis (cv2 histogram + phase-correlation scene cuts, sharpness relative to the clip, shake, exposure,
      colourfulness, hero/transit/direction);
    - numpy beat tracker (±2 ms on a click track, BPM via regression);
    - planner (reel 1.5–3 s shots, hook = best/hero shot ≥ title length; YouTube 4–10 s; exact length to the frame;
      cuts on beats, ±25 % fallback; no frame used twice; slow-motion stretch + warning if footage is too short);
    - colour looks baked into one 33³ .cube (lut3d / haldclut fallback; 11 own looks, Natural+ default,
      skin protection);
    - location intro title (Montserrat ExtraLight, caps, 0.62→0.45 em tracking, fade in/out, shadow, optional subtitle,
      live CSS preview);
    - music library `assets/music/` (auto BPM/mood/best start, loop, fades, duck under title, own upload with
      Content-ID warning);
    - render: segments → concat → title + music, preview 540 px, final 1080×1920 / 1920×1080 / 4K, NVENC or x264;
      Desktop outbox.
  - Colour exception to the "never colour-grade" rule recorded in CLAUDE.md (her answer: "I need color grade on it").
  - Tested on a synthetic 45 s drone clip (`test-media/synthetic_drone.mp4`: push-in, fast pan, shaky, dark, blurred,
    reveal): all 7 sections detected; shaky/dark/blurred rejected; 15 s reel = 450 frames exactly; final
    1080×1920 H.264 + AAC 20 MB; 26 s for analysis + preview on the container CPU.
  - Tests: `tests/test_video_studio.py` (13). Suite total 94 passed.
  - Limitations / next: centre crop for 9:16 (smart reframing = step 9); hard cuts only (transitions = step 4);
    no speed ramps yet (step 3); not yet tested on her real DJI footage (D-Log, 4K HEVC); music library empty until
    she adds tracks.

- [x] **Video Studio – steps 3–8 (18/19 Nov 2026, branch `video-studio`)**
  - "Both" output: reel 9:16 + YouTube 16:9 (HD/4K) planned and rendered in one go; plans/renders stored per format
    (old single-plan projects migrate on load).
  - Step 3:
    - speed ramps (`speed.py`: hero/montage/bullet/flash curves, eased, rendered as 12 constant-speed pieces;
      minterpolate optical-flow slow motion in the final);
    - auto ramp on the best calm shots (not the hook);
    - transit shots 2×;
    - timeline per format (swap/move/speed/ramp/transition per shot, thumbnails);
    - "Update preview" re-renders the existing plan with the current colour/title/outro/transition settings.
  - Step 4:
    - transitions (`transitions.py`, xfade chain centred on the beat cut, all inputs normalised to one timebase);
    - auto mode: reel mostly cuts, match-cut swipe by direction, zoom into hero, dissolve; YouTube dissolves +
      dip to black;
    - title animations in (tracking/fade/rise/letters/blur) and out (fade/sink/none);
    - outro text (e.g. account).
  - Step 5/6:
    - per-shot panel with Filters (all looks rendered on her own frame, before/after slider, strength,
      .cube import), Adjust, HSL, Effects (sharpen/clarity/vignette/grain/denoise/deflicker/stabilize via vidstab),
      Crop & zoom (position + zoom keyframe start→end), apply to all;
    - per-shot LUT bake;
    - auto-reframe for vertical (saliency window);
    - brightness matching across shots;
    - "Drone crisp".
  - 19 Nov additions:
    - curves (5-point RGB/R/G/B) and colour wheels (shadows/midtones/highlights) baked into the LUT;
    - masks (`masks.py`: linear/mirror/circle/rectangle/heart/star/sky, feather/invert/rotate) rendered with
      maskedmerge (graded copy inside the mask);
    - auto captions (`captions.py`: Whisper → ASS clean/bold/karaoke/boxed, filler words dropped, .srt next to the
      final, needs keep_audio);
    - local AI tools in `ai_tools.py`: background blur/colour behind people (MediaPipe), object removal in a box
      (cv2 inpaint), enhance (CAS).
    - Still need an external provider or a large model: upscaling (Real-ESRGAN), SAM2/LaMa object removal,
      extend, remix, AI stylize, relight, lip-sync, eye contact.
  - Step 7 (partly): text templates (location pin, cinematic, caption, subscribe, thank you); loudness normalise
    −14 LUFS. Auto captions not added to Video Studio (drone clips have no speech; the project editor already has
    Whisper subtitles).
  - Step 8 (partly): 25 transitions; HSL per colour. Curves, colour wheels and masks are not built yet.
  - Step 9: ready: stabilize, denoise, deflicker, optical flow, auto-reframe. The generative tools are listed in
    `video_studio/ai_tools.py` with engines and licences, but not built yet: enhance, object removal, matting,
    extend, remix, stylize, relight, lip-sync, eye contact.
  - Tested on her DJI Mini 4 Pro clip (4K HEVC, 3:54): both formats, swap, look/text edits + update preview.
  - Tests: 23 in `test_video_studio.py`.
  - Fixed on main 18 Nov: Windows LUT path escaping (`C\:`) made Generate fail.

### Wartet auf Carina
- [ ] Neue Version holen (Git: Pull), ein Video mit Buzzwords + eingebrannten Untertiteln rendern und sagen, ob Stil,
  Größe und Position passen
- [ ] OK für Meilenstein 4
- [ ] Ein deutsches Testvideo (für Füllwörter wie „äh/ähm“) und eines mit Blick ins Script

- [x] 8.11.: Carina sah keine Buzzwords (sie mussten von Hand gesetzt werden). Jetzt automatisch: nach dem Transkript
  bzw. beim App-Start für bestehende Projekte einmalig Ollama-Vorschlag, sonst eingebaute Regeln (`buzz.py`:
  Themenwörter, Zahlen, starke Wörter, ca. alle 15 s, keine Wiederholung). Von Hand gesetzte werden nie überschrieben.

- [x] 8.11.: Render-Fehler bei Carina „Unrecognized option 'filter_complex_script'“: ihr ffmpeg (Gyan, 7/8) kennt die
  alte Option nicht mehr → App erkennt die Version und nutzt `-/filter_complex datei`. (Konnte ffmpeg 8 hier nicht
  selbst ausführen, Test mit nachgestellten Versionsangaben.)
- [x] 8.11.: Laute ohne Wort („meah“, „mh“, Schmatzer): `noises.py` findet sie am Ton (fast so laut wie Sprache,
  mit Stille davor und danach, damit Wortenden nie abgeschnitten werden) und schneidet sie heraus. Anzeige „🔊 Laut“,
  per Klick behaltbar. Neue Füllwörter: meh, mäh, mh, mmh, ehm, äm, uhm (eh/ah standardmäßig aus).
- [x] 8.11.: „meah“ bei 2:14 kam direkt nach „someone.“ ohne Stille → Regel jetzt: Lautstärke sinkt nach dem Wort
  ≥ 10 dB ab und steigt wieder an = eigener Laut (ein Wortende klingt nur aus). MediaPipe-`tongueOut` ist immer 0
  und Mund-Werte schlagen auch beim Sprechen an → für Grimassen unbrauchbar (Zunge wird nur genutzt, falls je > 0).

### Offen / Ideen
- Blick-Stellen mit Zoom „überdecken“ statt schneiden (aktuell nur Schneiden als Vorschlag)
- Buzzword-Varianten (Durchstreichen, Wort-Slam, Karte) kommen mit der Vorlagen-Bibliothek (M6) auch für YouTube

### Neu geplant
- **M6c Inspiration → eigene Version** (vorgemerkt für nächste Woche): Screenshots/Bildschirmaufnahme eines fremden
  Reels hochladen → App erkennt Aufbau, Takt, Text-Stil → baut daraus eine Vorlage mit Carinas eigenen Clips und
  Worten (nie 1:1). Bilderkennung über Gemma 3 (Ollama) oder claude.ai.
- **Captions & Hashtags für YouTube, Reels und Karussells** (Wunsch 8.11.): gemeinsamer Baustein, Hashtag-Sammlung
  aus ihren Beispielen in `vorlagen/hashtags.json`. Offen: Anzahl Hashtags (Vorgabe „genau 5“ vs. ~20 im
  Karussell-Beispiel als erster Kommentar).
- **M6b Karussell-Generator** (Wunsch 8.11.): Prompt → Folien im bisherigen Stil + Caption. Erste Beispiele erhalten,
  Stil in `docs/KARUSSELL_STIL.md`. Carina schickt weitere Beispiele.
- **M4b Thumbnail- & Cover-Generator** (Wunsch 8.11.): Standbild aus dem Video → Thumbnail/Reel-Cover im Stil ihrer
  bisherigen. Beispiele erhalten (8.11.), Stil festgehalten in `docs/THUMBNAIL_STIL.md`.

- [x] **Meilenstein 4** (YouTube-Paket)
  - `meta.py`: Auftrag mit Leitplanken (Prävention, keine Heilversprechen, Hinweis „keine Diagnose oder Therapie“),
    Zeiten im geschnittenen Video; Ollama oder claude.ai-Kopierweg; Prüfung: 3 Titel, Kapitel ab 0:00 mit ≥ 10 s
    Abstand, Warnung bei Heilversprechen-Wörtern; Beschreibung + Kapitel + Hashtags zum Kopieren
  - `thumbs.py`: 6 Bild-Vorschläge (Augen offen, Blick in Kamera, Lächeln, Gesichtsgröße, Schärfe, ≥ 5 s Abstand,
    nur aus behaltenen Stellen), volle Auflösung aus dem Original
  - UI „YouTube-Paket“ unter der Schnittansicht; 29 automatische Tests
  - Ollama-Weg hier nicht testbar (läuft nur auf Carinas PC); claude.ai-Weg mit einer Test-Antwort geprüft

- [x] 8.11.: **Immer genau 5 Hashtags** (auch YouTube). App lernt neue Hashtags selbst (daten/hashtags_gelernt.json,
  nicht im Git), Grundsammlung `vorlagen/hashtags.json`.
- [x] 8.11.: DaVinci-Export entfernt (keine Programme, die Carina nicht hat).
- [x] **M4b Thumbnail- & Cover-Generator** (`covers.py`, Pillow):
  - YouTube „Aussage“ 1280×720: Creme-Rosa links, fette Versalien (Poppins ExtraBold als Ersatz, bis Carina ihre
    Canva-Schrift nennt), *Schlüsselwort* rosa und größer, weinrote Pille, Carina rechts mit weicher Blende, Aquarell
  - YouTube „Meditation“: Foto mit Creme-Blende links, Serif-Titel, kursiver Untertitel, Pille + Label, Name-Fuß
  - Reel-Cover 1080×1920: Farbschleier lila/hell/oliv, Cormorant zentriert über/unter dem Gesicht, Rotation wird
    gemerkt (daten/einstellungen.json, Start: hell)
  - 3 Varianten aus den 3 besten Standbildern, JPEG < 2 MB; UI „Thumbnail gestalten“ im YouTube-Paket

- [x] **M5 Reel-Modus B1 „Veredeln“**
  - Keine Schnitte (`no_cuts`), Ton wird 1:1 übernommen (`-c:a copy`), kein Zoom, keine Lautstärke-Änderung,
    Format bleibt (nur auf 1080 Breite verkleinert); Bitrate automatisch so, dass die Datei < 30 MB bleibt
  - Hook-Karte (ASS: Creme-Box, Cormorant SemiBold 92 px, *Akzent* lila-kursiv), Safe Zone y 280–1250 / x 90–900,
    über dem Gesicht wenn Platz, sonst darunter; Versprecher im Hook werden automatisch entfernt; ≥ 4,4 s
  - Buzzwords nie gleichzeitig mit der Hook-Karte; Blick-Analyse + automatische Buzzwords auch im Reel-Modus
  - `captions.py`: Caption nach Carinas Aufbau, genau 5 Hashtags (lernt neue dazu), Cover-Text, Shorts-Titel,
    Prüfung (Heilversprechen, „keine Diagnose/Therapie“), Ollama oder claude.ai-Kopierweg
  - UI: Reel-Paket (Texte im Video, Caption-Editor, Reel-Cover mit Rotation), Vorschau zeigt Hook-Karte live
  - Test mit dem 2:44-Video als Reel: Länge gleich, Ton unverändert (AAC 317 kbit/s übernommen), Hook + Buzzwords ok.
    Größe war 30,8 MB → Berechnung korrigiert (normale Reels ≤ 90 s liegen weit darunter).
  - 37 automatische Tests

- [x] 8.11.: **Reels ohne Sprechen mit eigener Idee/Prompt**: Feld „Deine Idee“ im Reel-Paket (+ Sprache EN/DE).
  Daraus: Szenen-Texte (max. Cliplänge/4,4 s, höchstens 6), Caption, 5 Hashtags, Cover-Text, Shorts-Titel
  (Ollama oder claude.ai). Szenen kommen erst nach „Passt – ins Video übernehmen“ ins Video (Freigabe).
  Clips ohne Tonspur: kein Transkript, Render ohne Ton. Auch bei Clips mit Sprechen kann eine Idee mitgegeben werden.

- [x] 8.11.: Carina: zu viel Handarbeit → **Weg B** gewählt (claude.ai-Abo, kein API-Geld):
  Knopf „Mit Claude erstellen“ öffnet claude.ai/new?q=<Auftrag> (Auftrag zusätzlich in der Zwischenablage),
  Carina drückt Enter + „Kopieren“, die App liest beim Zurückwechseln die Zwischenablage und übernimmt die Antwort
  automatisch (Einfügefeld nur noch als Notlösung). Ob claude.ai das ?q= wirklich ins Feld schreibt, konnte ich
  hier nicht prüfen (claude.ai nicht erreichbar) → Fallback Strg+V.
  Claude-API (ganz automatisch, ca. 3–8 $/Monat) als spätere Option angeboten, nicht gebaut.
- [x] 8.11.: **„Jetzt aktualisieren“-Knopf** (`updater.py`): git fetch alle 15 Min, Klick → git pull --ff-only →
  Motor endet mit Code 3 → start.bat macht uv sync und startet neu (ohne neuen Browser-Tab) → Seite lädt neu.
  Seite wird nie zwischengespeichert (kein Strg+F5 mehr). Nicht während Verarbeitung/Rendern.
- **Arbeitsregel (8.11.): Carina will gefragt werden, bevor ich etwas umbaue oder entferne.**
- [x] 8.11.: Weg B (claude.ai + Zwischenablage) scheiterte im Browser (leerer Tab, Kopieren blockiert, alter Motor).
  Carina wollte Claude direkt in der App → claude.ai lässt sich nicht einbetten → **Entscheidung: Claude-API**
  (ca. 3–8 $/Monat). `claude.py`: Schlüssel in `.env` (per Einstellungen-Seite, wird mit Mini-Anfrage geprüft),
  Claude Opus 5.5, JSON-Schema-Antworten, Ausweichen bei Ablehnung (`fallbacks: "default"`, sonst normaler Aufruf).
  „Mit Claude erstellen“ in Reel-/YouTube-Paket (ein Klick), Ollama als „Kostenlos mit Ollama“ daneben,
  neuer Bereich **„Social Media Content“** (Chat mit Carinas Regeln/Stil), Seite **„Einstellungen“**.
  claude.ai-Kopierweg entfernt (durch API ersetzt). Echter Aufruf mit gültigem Schlüssel noch nicht getestet
  (kein Schlüssel hier); falscher Schlüssel → echte 401 von Anthropic → verständliche Meldung (getestet).

- [x] 9.11.: **Reels aus YouTube-Videos** (`clips.py`, `render.render_clip`, UI „Reels aus diesem Video“):
  Claude (Opus 5.5, effort high) oder Ollama wählen aus dem bereinigten Transkript (Sätze mit genauen Längen)
  so viele starke 15–20-s-Reels wie es gibt, Hook zuerst, Stücke aus beliebigen Stellen in beliebiger Reihenfolge.
  Prüfung: Länge 10–26 s (Hinweis außerhalb 15–20), keine doppelt laufenden Momente, genau 5 Hashtags.
  Verfeinerung per Wunsch-Text (bisherige Vorschläge gehen mit). Render: Stücke per trim/concat in freier Reihenfolge,
  Ton per numpy mit Blenden + −14 LUFS, Querformat ohne Zoom mittig mit schwarzen Balken (Video endet bei y=1250,
  Hook im oberen Balken, Untertitel unten im Video), Hochformat voll; Karaoke-Untertitel; < 30 MB; SRT dazu.
  Getestet: Hochformat-Clip aus Carinas Video (Hook-Karte, Karaoke, −14 LUFS, A/V gleich lang), Querformat-Test
  mit Balken, Ablauf in der Oberfläche mit nachgestellter KI-Antwort. 53 Tests.

- [x] 9.11.: Carina: Reels ohne Text verstehen keinen Kontext → **Hook ab Sekunde 0 + weitere Texte mit
  Animationen** (Pop, Karte, Wort für Wort, Gleiten; wechseln sich ab, je 4,4–6 s). „Mit Claude erstellen“ (Klick,
  Carinas Wahl b) legt Hook + Texte direkt ins Video; Claude/Ollama bekommen 5 Standbilder aus dem Clip (versteht
  auch Clips ohne Sprechen, Idee optional). Warnung vor dem Rendern ohne Text. Reels aus YouTube-Videos bekommen
  zusätzlich 2–3 Einblendungen nach dem Hook. Getestet: Animationen im gerenderten Reel sichtbar.
- [x] 9.11.: Thumbnails: Hintergrund war „shitty“ (Flecken hinter dem Text, Text lief ins Foto/abgeschnitten) →
  saubere helle Fläche, Aquarell nur Ecke oben links + Pinselstrich unten, Foto genau rechte Hälfte, Text nur links
  und automatisch so groß, dass nichts abgeschnitten wird; „*WORT*?“ bleibt zusammen (Carinas Wahl: nachbauen).

- [x] 16.11.: **Studio effects from the "Day in my life" training** (`fx_studio.py`, new group "E" in the effects panel,
  Claude/Ollama may suggest them too, not ticked by default): battery (brain battery + Low Battery popup), codechips,
  nightfall (sun → moon, clock counts), logoff (glitch + "logging off…"), sportpill (stopwatch pill), ringtimer
  (meditation), savedcard ("WORKOUT SAVED" + cursor click), subscribe (lilac iris + subscribe/like buttons),
  heartcover (THANK YOU behind her + lilac heart covers the screen), sharestats (Strava-style "Share Activity" ending).
  New fonts Titan One, Fredoka, Inter (OFL). All know-how as Claude Code skills in `.claude/skills/` + `CLAUDE.md`.
  73 tests pass. Not yet in the app as effects (need multi-clip/plate support): rope + sticker flies into her,
  placed-down with clean plate, split screen, seamless mirror cut, language versions of a finished edit.
- [x] 16.11.: **Studio transitions + language versions.** "Join videos" has 4 new transitions
  (`transitions_studio.py`, rendered as their own seam clip between the trimmed clips, shown as "Transition" in the
  clip list): split (lilac split screen, then B grows to full screen), rope (A freezes, a rope with her sticker from
  B drops in, cursor click, sticker flies into the real video), placed (empty room, she is lowered in from above;
  room = last frame of A if A ends on the empty room, else built from B — warns in the log if it isn't clean),
  iris (lilac circle). Claude's transition planner knows them. Language version (`translate.py`, effects panel):
  Claude/Ollama proposes a translation table, Carina edits and approves, texts are swapped, originals stay saved
  and can be restored. The seamless mirror match cut stays a Claude Code workflow (skill
  `carina-seamless-match-cut`) because every pair of clips needs hand-picked frames. 76 tests pass.

### Nächster Schritt
M6 Vorlagen-Bibliothek + B2 (Reel aus Idee), M6b Karussell-Generator, M7 Politur. Carina wählt die Reihenfolge.

### Entscheidungen
- 8.11.: **Keine Programme, die Carina nicht schon hat** (kein DaVinci). DaVinci-Export (FCPXML/EDL) wieder entfernt.
  Nachbearbeitung nur in CapCut (MP4 + SRT). Vorhanden: CapCut, Canva, Ollama, claude.ai-Abo, Metricool.
- 8.11.: **So wenig bezahlen wie möglich.** Keine kostenpflichtigen Dienste einbauen.
- 8.11.: **Ollama ist installiert (Modell `gemma3:12b`).** Ollama automatisch für einfache Texte (Kapitel, Tags,
  Beschreibung, Caption-Entwurf, Retake-Zweitmeinung); für Hooks und Reel-Skripte zusätzlich „in claude.ai
  verbessern“ (Kopieren & Einfügen, eigenes Abo). Claude API nur optional.
- 8.11.: Canva und CapCut sind vorhanden. Die App braucht sie nicht, liefert aber MP4 + SRT für CapCut und ein
  Cover ohne Text für Canva.
- 8.11.: Google Fonts sind ok.
- 8.11.: PC: Nvidia GeForce RTX 5070 Laptop (dazu AMD Radeon 610M). Manche Videos sind ~20 Min lang.
- Whisper-Einstellung: `condition_on_previous_text=True` (richtige Satzzeichen) + `hallucination_silence_threshold=2`.
  Getestet: Wiederholungen bleiben trotzdem im Transkript.

### Notizen für die nächste Sitzung
- Testvideo „DJI_20261106152128_0126_D.MP4“ liegt in Carinas Google-Drive-Ordner. Es eignet sich sehr gut für M2:
  „I decided to make a, I decided to make a …“, viermal „so make sure to“, „So here it is. So here it is.“,
  „then then“, „uh“.
- Retake-Logik aus `carinado93/app: tools/audio/clean_recordings.py` (Signalwörter + Satzanfang-Vergleich) wiederverwenden.
- RTX 5070 ist eine Blackwell-Karte: Falls CTranslate2 sie nicht unterstützt, fällt die App auf den Prozessor zurück.
  Dann prüfen, ob eine neuere CTranslate2-Version hilft.
- Cover-Rotation: zuletzt lila → nächstes Cover **hell**, dann oliv.
- Arbeitsumgebung „Carina Video-Editor“ erlaubt Google Drive und Hugging Face (für Testvideos und Modelle).

## 26 Nov 2026 – Thumbnail maker: own blurred photo, new shadows, clean cut-out
- Default background is now Carina's ORIGINAL photo, heavily blurred (`thumbmaker.own_blur_background`): width 1280×1.4,
  crop around cx 0.55/0.50/0.45 (she right/centre/left, left = mirrored), cy 0.45, Gaussian 70, brightness ×0.90,
  contrast ×0.75, text-side darkening #1E181A (22 %, centre layout 20 % on both edges, middle 40 % free), vignette ≤10 %,
  mean brightness forced into 45–85 %. Built per render from where she actually stands. AI backgrounds only on the
  separate "🤖 AI" buttons; "My colours" stays.
- "Own photo, blurred" + layout auto = 3 versions like her reference thumbnails: she right / centre / left.
- Shadow behind her: #281E1E 20 %, blur 30, offset +14/+10 (no purple). Text shadow: #230F2D 70 %, blur 10, +3/+5.
- New `thumb_cutout.py`: IS-Net isnet-general-use (rembg's model + pre-processing, run directly with onnxruntime –
  the rembg package itself would pull in opencv-python-headless, which clashes with opencv-contrib) + pymatting
  closed-form alpha matting, then ALWAYS: holes (small filled, big enclosed → transparent), leftover bright/grey
  background near the edge removed (inside protected; extra guard: must look like the nearby background so white
  clothes survive), soft light glow around the hair removed, alpha open/erode/largest piece/head close+open+blur/
  body open+close+blur, colour decontamination (pymatting foreground estimate + inside colour). Automatic fringe test,
  up to 3 rounds with stronger cleanup, otherwise a warning in the UI. `check_sheet()` makes the zoom sheet on #5A4646.
- 360 px phone check → warning if a word gets too small.
- New dependency: pymatting (numba, scipy). Model downloads to modelle/ on first use (~170 MB); falls back to the
  MediaPipe mask when offline.
- Tests: brightness range, text-side darkening, shadow colour, no white fringe, small/big holes, largest piece,
  3 own-blur looks with face free. 116 tests pass.
- Limit: tested on her 3 reference thumbnails (no original photo in the repo). These already contain an old light
  halo around the head, a little of it stays in the test; check with a real original photo.
- Follow-up 26 Nov: cut-out also removes an opaque light band / grey patches at the hair outline (colour closer to
  the wall than to her hair), face + glasses protected; test added.
- Effects: text fields are now multi-line (Enter = new line); `fx.wrap` honours "\n" for all text effects
  (typewriter etc.).
- Enter = new line in EVERY effect: all effect text fields are multi-line boxes; new `textlines.py` teaches Pillow's
  text/textlength/textbbox/getlength/getbbox to handle "\n" (only where Pillow would otherwise raise), so every drawer
  (incl. studio group E) draws line breaks. In list boxes Enter = next item, "//" = line break inside one item.
  Titles may be up to 200 characters. Test renders every effect with line breaks.
- Cards / steps / scores: new `fx.fit_wrap` shrinks the font until every line (even one long word like
  ANGSZUSTÄNDE) fits inside the card – nothing sticks out of the box any more.
- Tested on 2 real photos (white curtain + home office): no white at the hair. New: small holes are only filled if
  they look like her (a gap showing a plant stays transparent); small green bits (plant leaves, also enclosed between
  hand and microphone) are removed (big green areas such as green clothes stay); areas removed on purpose are never
  refilled by the hole filling.
- YouTube texts: chapter times now come from the LAST RENDERED video (export/*.schnitte.json of the newest MP4: its
  keep ranges + time-lapse/slow-motion ranges + real duration), not from the current draft. The render now also
  stores speed + duration next to the video; older renders fall back to the current speed ranges. The panel says
  which video the times come from. Without any render: current edit (now also with time-lapse taken into account).

## 27 Nov 2026 – CapCut library ("baue alles von CapCut ein")
All drawn from scratch in Carina's colours/fonts – no CapCut assets (templates, sticker images, LUTs).
- Text templates, group T (`fx_text.py`, 14): stamp, starburst badge, block lines, neon, speech bubble, brush stroke,
  highlighter, outline words, glitch, washi tape, sticky note, scribble underline, letters pop, gradient title.
- Stickers, group S (`fx_stickers.py`, 12): hand-drawn circle/arrow, countdown, hearts, sparkles, tick, cross, bell,
  smiley (happy/wow/sad/love/wink), question marks, lightning, pixel censor box.
- Video effects, group V (`fx_vfx.py`, 15): confetti, light leak, lens flare, glitter dust, laser, radial glow, photo
  develop, zoom pulse, shake, RGB split, flash, old film, VHS, blur in, heart frame.
- All movable/sizable, colour dots, Enter = new line; registered in fx.TYPES + effects.DESCRIBE; every-effect test
  covers them. Claude does not use T/S/V by default (palette unticked) – Carina adds them herself.
- Filters (Video Studio, colour rule exception): 39 new looks with CapCut-like moods, own names/values, 9 categories;
  filter grid has category chips + search.
- Transitions (Video Studio): 25 more xfade transitions (49 total), all checked against ffmpeg 6.1.
- Cut editor: "Add an effect yourself" is now a CapCut-style browser – tabs (Text, Stickers, Effects, …), search,
  tiles with a preview picture (`/api/effects/sample/{type}.jpg`, cached), click = choose, double-click = add.

## 28 Nov 2026 – CapCut-style workspace + reel editing
- Cut editor layout: video (with cut timeline) fixed on the left, tabs on the right (Cut · Effects · Render ·
  Reels & texts); each column scrolls by itself, the page doesn't. Tabs are hidden, not unmounted (no lost edits).
  Ask-Claude box moved into the Cut tab. Narrow screens fall back to one column.
- Reels: new reel timeline (`ReelTimeline`): every piece as a block – select, move, trim start/end ±1/±5 s,
  split in the middle or at the big video's position, duplicate, delete, add 5 s from the big video's position.
  Saved instantly (`PUT /clips/{cid}/segments`, `clips.set_segments`, order kept, render uses the same pieces).
- "▶ Play reel in the big video": plays exactly the reel pieces in the main player – no rendering.
- Sentence editor (still there): per part start/end ±1/±5 s (`pads`, `clips._pad`), "add at the start (as hook)".
- One player, live effects: the big player now shows the saved effects live (`GET /effects/live/{fid}`: the effect
  drawn on the CUT video – only kept parts – 540p/15 fps, cached by content in cache/fxlive, prebuilt in the
  background, overlaid and synced in finished-video time). Effects autosave 1.5 s after a change. The separate
  "Your finished video" player is gone (exports: ▶ watch opens in a new tab). Effect track under the cut timeline
  (overlapping effects in their own lanes); click = open that effect in the Effects tab.
- Effects tab: the add-browser comes first, Claude/styles collapsed; every effect is one compact line
  (thumbnail, time, type, text) – click opens the editor (one at a time). Checked in a real browser (Playwright)
  with a test project: tabs, live stamp over the video, track, compact list, open editor, render tab.

## 1 Dec 2026 – fixes + botanical thumbnail look
- Effects end exactly where typed: the end field is finished-video time and is now converted with toOrig (before:
  start + typed length in original time → effects ended early when cuts were inside). New effects too.
- "N effects / Saved" bar no longer sticky. Preview proxy 720p + better quality (was 540p cq30 → pixelated);
  live effect previews 720p/25 fps; "preview blurry? make it sharper" rebuilds an old project's preview.
- Video card + staircase headline: drag editor – drag the video card and every text line anywhere (`card`,
  `line_xy`, kept on save), video size slider; dragged lines appear quickly instead of one by one.
- Thumbnail "🌿 My channel look" (`thumb_botanical.py`): cream, watercolour washes + leaves (upper/lower left),
  waves + thin accent line at the bottom, big uppercase text left (word 1 dark green, word 2 highlighted), yellow
  brush underline + shine doodle, her cut-out right (no shadow, photo-border edge faded). Colour schemes combo /
  lilac / yellow / green, chosen per version. Brand colours measured from her example (lilac #BA84B4,
  yellow #FDCA55, dark green #424A22) – replace with the exact website palette when she sends it.
- Botanical look v2 (after her GPT example "STOP ASKING WHAT'S WRONG"): no cut-out any more – her real photo
  (room, plant, window) fills the right side and fades softly into the cream (fade stops before her hair/face),
  so there are no cut-out edges at all. Rows coloured like the example: word 1 olive green, first rows of word 2
  dark brown, last row highlighted (lilac/yellow/green by scheme); long rows split into one word per row when
  that makes the text bigger. Falls back to the cut-out when no original photo is stored.
- Botanical look v3 – exactly like her two references ("SEI CRINGE" lilac and pink): `compose_reference` – her photo
  covers the WHOLE thumbnail (room continued to the left in its own wall colour when the photo is too narrow),
  slightly lifted/airy, face softly lit (her explicit wish), cream fade behind the text; only 1 watercolour patch,
  2 sprigs with long leaves (line-art leaves in pink), 1 wave + lighter band running smoothly into the bottom edge,
  thin gold arc; pink scheme added (brown main word + brown doodle, coral-pink highlight).
- Botanical v4 ("background still cut in half"): the photo now fills the whole frame – the room behind her is
  filled in where she stands (inpaint with a generous margin), softly out of focus, and continued to the left with
  mirrored copies; she stays sharp on top via the cut-out mask (same photo underneath → no visible edges). Only a
  light, smooth cream veil (max 66 % at the far left) behind the text, so the room shows everywhere.
- Botanical v5: she is never see-through – the cream veil, tint and airy lift only touch the room (mask), the title stops before her hair/hands (mask-based right edge).
- Botanical v6 (1:1 with references, nothing see-through): room turned into a calm high-key cream surface (shapes faintly kept, solid cream behind the title), she natural and solid, leaves/waves/watercolour patch opaque.
- Cut-out keeps only her (`thumb_cutout.only_person`: IS-Net matte limited to the MediaPipe person zone) – desk/chair gone; edges where the photo itself cuts her off fade out in the botanical look.

## 2 Dec 2026 – Recording mode (Aufnahme-Modus) for screen recordings
- `frontend/src/demo.ts`: on/off via Settings › "Recording mode" or `?demo=1` / `?demo=0` (stored in localStorage).
  Display only – no request, file or project setting is changed. A MutationObserver rewrites visible TEXT nodes
  (and title tooltips): Windows/Unix paths → `C:\Videos\mein-video.mp4`, file names → mein-video.mp4 / mein-bild.png,
  e-mails → creator@example.com, her name / handles → "Creator"; links, downloads and form values keep the real
  names. Project names that are just the file name show as "Mein Video" (`displayName`). console.* silenced;
  engine info, transcript tech line, update banner hidden; header subtitle neutral; small "● Recording mode" pill.
- Calm fade-ins for panels/cards/banners, smooth progress (respects prefers-reduced-motion); no shake/glitch.
- Cut timeline now colours removed parts by reason (pauses, slips/retakes, no eye contact, filler, by you) with a
  legend and removed seconds (all modes). In recording mode: big "Before → After −x %" card + "Make the thumbnail →".
- Tested in a real browser with a sample video (upload → progress → timeline → thumbnail): no name/path leaks,
  0 console messages; ?demo=0 shows everything as before.
- 7 Dec: Windows 'PermissionError [WinError 5] Zugriff verweigert' on project.json: new `fsutil` – unique temp names, os.replace retried for ~3 s (scanner/OneDrive/indexer holding the file), then direct-write fallback; used for project/cut/clip/studio state and media/render temp files. Tests added.

## 15 Dec 2026 – Cut detection after her test (retakes, false "doubled", pauses, lost "and") + cutting on the timeline
- Retakes (`cuts.py`): the LAST take always stays complete. A repeat inside the next sentence is no retake any more
  (`_moved_on`: "… isn't proof that you have failed. It's proof that you have …" used to strike "proof that you have
  failed. It's" in the good take); a retake may only replace an earlier winner from that take's first word; chain
  links that are just the middle of a longer repeat are ignored (`_part_of_longer_repeat` – her pauses made
  "crying in the car" look like a sentence start, which cut into take 2).
- False positives: "no" only counts as a self-correction when it stands alone (`_has_correction`; "what can I say no
  to?" was cut because of it); a finished sentence whose next sentence merely starts the same ("What can I … ? What
  can I … ?") is dropped (≤ 50 % repeated) or only a suggestion (< 70 %); whole short words are never "broken-off
  words" ("we went", "so some", "be because" – `COMMON_SHORT_WORDS`).
- Pauses: new `silence.py` measures real silence in `ton.wav` (20 ms frames like `noises.py`; voice = louder than
  noise floor + 5…10 dB AND voiced/periodic ≥ 0.42, or within 14 dB of her speech level). `cuts.timeline(…,
  silences)` shortens every silent stretch longer than the tempo limit (normal: > 0.45 s → 0.30 s) even when the
  recognised word times hide it (stretched words), and never cuts through sound: quiet speech missing from the
  transcript stays, breathing counts as silence. Stored as `silences` in schnitte.json (not sent to the browser, not
  part of undo); older projects are measured once on load. Without sound the old word-time rule applies.
- Kept words next to a cut: a cut never starts before a kept word ends / ends after the next begins; words shorter
  than 0.2 s keep ≥ 0.12 s of air; "sounds without words" longer than 0.7 s are treated as speech when sound info exists.
- Manual cuts (`time_cuts`): removed exactly as set (ms), overlapping ranges merge, clamped to the video
  (`cutstore.clean_time_cuts`), minimum 20 ms. New `frontend/src/CutTimeline.tsx` under the player: drag to mark a
  part or "Split here" twice + click the piece → "Cut this part out" (Del); click a cut → drag handles, exact fields
  (m:ss.mmm), ±10 ms / ±1 frame, restore, undo; zoom (buttons, slider, Ctrl+wheel, up to 1 px = 1 ms), time ruler,
  horizontal scroll, playhead kept in view. The old "Cut by time" box stays and shows the same cuts.
- Tests: `tests/test_cut_feedback.py` (synthetic words and synthetic sound – her real project was not available).
  Browser check (Chromium/Playwright) with a synthetic project: mark/cut, handles (also zoomed), fields, split,
  restore, undo – no console errors.

### 2026-12-15 – Pauses stayed in after the sound check (her feedback: "it got worse")
- `silence.py` (VERSION 2, maps are re-measured on load): voice threshold is now relative to her speech level
  (max(floor + 6 dB, speech − 26 dB)) instead of "just above the noise floor"; with noise-suppressed audio the floor is
  near zero and hall/breath/artefacts counted as voice, so pauses were not shortened. MIN_VOICE 0.06 → 0.12 s.
- `cuts.timeline`: if the word times say "pause" and the sound map shows no silence at all in that gap, the old
  word-time rule applies (never worse than before). In such a gap every silent piece is shortened to the tempo target.
- Not verified on her real audio (not available here).

### 2026-12-15 – Pauses still stayed in: real cause found with real speech
- Reproduced end to end with real recordings (transcribed with the app's own speech recognition): the recogniser
  often reports the next word a bit before the voice really starts, so the silence reaches into that word.
  `cuts.timeline` (`silent_runs`) then postponed the pause to the next word pair, where it was never cut. Now it is
  only postponed when the silence runs through the whole word.
- `silence.py` VERSION 3: a sound without any voiced part (breath, rustle, click) is not speech, even when loud.
- Check on the real-speech sample: every pause between sentences is shortened; speech the recogniser missed stays.

### 2026-12-15 – Pauses with a sigh / sound stayed in (her screenshots of the real project)
- Her decision: where the transcript has no word, the whole pause is shortened, also with a sigh, breath or other
  sound in it. `cuts.timeline`: a word-time gap above the tempo limit is cut by the old rule again; the sound map
  only moves the cut edges (`_voice_edges`, at most 0.4 s) so a word's tail/onset stays. The sound map alone decides
  only for stretched words (gap by word times below the limit).
- "Sounds without words" are cut again whatever their length (the 0.7 s limit from the earlier change is gone).
- Consequence: quiet speech the recogniser missed inside such a pause is cut too; she can keep a pause with its chip.

### 2026-12-15 – "Pick" heard as "ick"; pause swallowed by a stretched word
- `cuts.timeline`: when the sound sets a cut edge at the voiced part, 0.14 s of air stays for unvoiced onsets/offsets
  (`ONSET_AIR`); after a mid-sentence pause at least 0.10 s stays before the next word (was 0.05).
- A word with an implausibly long time (> 0.35 s + 0.09 s per letter) has swallowed a pause: the silent parts inside it
  are cut as one pause, also with a sigh between them (`stretched` in `silent_runs`).
- Tested with synthetic sound only; not checked on her real project.

### 2026-12-15 – New mode "Give me 1 minute" (branch `give-me-1-minute`, not merged)
- Spec + her reference code and the two approved examples: `vorlagen/give-me-1-minute/`. Fonts for the look in
  `assets/fonts/` (Anton, Inter variable; licence file next to them). Cormorant was already there.
- Backend `backend/editor_app/give_minute/`: `srt` (parse, word times by character share, alignment with
  faster-whisper word times), `analysis` (face box over time with MediaPipe, converted to the Haar-like box the
  approved gaps were tuned on; dark-object grid), `draw` + `effects` (16 effect types + 6 cutaway variants, all
  values in 3840×2160 reference pixels and scaled), `masks` (isnet-general-use AND dilated/blurred u2net_human_seg,
  curve, PNG cache per frame, only for giant-word sections), `render` (layer order cutaway → camera → behind →
  front → timer; H.264, 11.5 Mbit/s at 4K, original AAC copied, faststart), `builders` + `planner` (rules and
  Claude give word spans + effect, builders make the timeline with real word times; mix/tempo checks;
  `daten/give-minute/history.json`, `feedback_rules.json`), `sound` (synthesised music + sounds, second file,
  loudnorm −14 LUFS), `extras` (thumbnail 1920×1080, titles, description, 5 hashtags, tags), `store` (projects in
  `daten/give-minute/<id>/`, jobs). API under `/api/gm1`. UI: tab "Give me 1 minute" (`frontend/src/give-minute/`).
- Order is enforced in the store: plan → test stills → her tick → render. Any change to the plan removes the tick.
- These effects are NOT in `fx.TYPES` / the editor's effects panel: they need word times and the face track of the
  whole video. They have their own `give_minute.effects.TYPES` + `DESCRIBE`; test frame in `tests/test_effects.py`,
  details in `tests/test_give_minute.py`.
- Checked with her real video `startingover.mp4` + `1209.srt` and the approved plan
  (`vorlagen/give-me-1-minute/timeline_starting_over.json`) against her target video at 32 timestamps: layout,
  sizes, colours, masks and timer match closely. Known small differences: the flip cutaway's first line is centred
  (target: a little more to the right), "and now there's a voice" sits a few pixels higher, frame 0 shows "give"
  already (target fades in).
- Not built: reel cover 1080×1920 (`10_reel_cover.py`), RobustVideoMatting test, anxiety plan in the new timeline
  format (only as planner example). The Claude planner path is tested with a fake answer only (no key here).
- Open for Carina: frame-0 text vs fade-in; thumbnail from a video frame is only a fallback (her photo is better);
  face-box calibration comes from one video; `scipy` (music) is used via pymatting, not listed in pyproject.

### 2026-12-15 – "Give me 1 minute" moved into the project's Effects tab (branch `give-me-1-minute`)
- Her decision: no separate top-level tab and no separate upload. The tab, its route and the standalone `/api/gm1`
  routes are gone. The mode opens from a card at the top of a project's Effects tab
  (`frontend/src/give-minute/GiveMinutePanel.tsx`, used in `ProjectView.tsx`; the normal effects list stays mounted
  underneath). API now under `/api/projects/{pid}/gm1/…`; data in `<project>/gm1/`.
- Input (`give_minute/source.py`): the project's original with her cuts applied, rendered once with the normal cut
  render (`render.render`, no zoom / subtitles / loudness / noise filter) into `gm1/schnitt.mp4` as a near-lossless
  intermediate (new optional `encoder` option in `render.py`, default unchanged). It is re-rendered only when the kept
  ranges change. Words come from the project's transcript, without struck words, moved onto the cut time line with
  `subtitles.TimeMap`. The original file is only read.
- Stale rule: the plan stores a signature of original + kept ranges + struck words. If she changes a cut afterwards,
  the panel shows a red note and stills / OK / row edits / render / thumbnail are refused until "Suggest a new plan".
  Taking the change back makes the plan valid again.
- What is combined (also written in the panel): her cuts + the Give-me-1-minute layers. NOT combined: stickers and
  text effects of the Effects tab, subtitles/highlighted words, time-lapse ranges, zoom at cuts, sound polish. Reason:
  the masks for the giant words behind her need the clean picture. The normal render is untouched.
- Text pieces: a new piece at sentence end, new transcript segment, a cut in the middle of speech, a comma; pieces
  over 10 words are split near the middle at a comma or before and/but/because/so (a fixed split after word 10 tore
  the hook sentence apart and gave the topic "YOU").
- Dropped: SRT upload (its times belong to the uncut video and to another wording; not cheap to do right). `srt.py`
  stays for the examples and tests. Wrong words from speech recognition are corrected in the project's transcript or
  with the note field.
- Checked on her `startingover.mp4` (1280-wide copy) as a project with one time cut ("Guess what?") and one struck
  sentence: whole flow in Chromium; the rendered video was transcribed again and its word times compared with the
  plan's: 169 of 169 words found, median difference 0.007 s, 95 % under 0.04 s, cut words not heard.
- Known limits: with cuts the video is encoded twice (CRF 13 intermediate, then the final) and the cut sound is
  re-encoded once by the cut render (AAC 192k); without cuts the sound is copied. The check line still says
  "original" where it means her cut video. Frame 0, thumbnail photo and reel cover: unchanged, still open with her.
### 2026-12-15 – Cut timeline rebuilt like the CapCut desktop timeline (branch `capcut-timeline`, not merged)
- Her complaint: the thin bar + "Marked part" row with eight nudge buttons was "super not user friendly"; she wants it
  as in CapCut. `frontend/src/CutTimeline.tsx` is rewritten, helpers in `frontend/src/timelineApi.ts`, styles are a new
  block `.cct-*` at the end of `styles.css` (the old `.ctl-*` rules are unused now, left in place for a clean merge).
- Dark panel, icon toolbar (undo, redo, split, delete left, delete right, delete; tooltips name the shortcut), time
  ruler, white playhead with handle (click / drag on ruler or track scrubs the player), tall clip track with filmstrip
  and waveform, zoom − / slider / + / fit at the right (up to 1 px = 1 ms, Ctrl+wheel zooms at the mouse, wheel scrolls
  sideways, the track follows the playhead while playing).
- The video is shown as clips. Split at the playhead (button, Ctrl+B), click = select, Del / Backspace = remove,
  Q / W = remove left / right of the playhead inside the clip, drag a clip edge = trim (player shows the frame at the
  edge, tooltip with m:ss.mmm). A selected edge gets a compact readout (type a time, ← → = one frame); the row of
  nudge buttons is gone. Arrow keys step the video one frame otherwise (Shift = 10). Space is still handled by
  ProjectView. Shortcuts do nothing while a text field has the focus; a click outside the timeline drops its selection.
- Two views (switch "All | Result", remembered in localStorage): "All" = original time axis, removed parts stay as
  dimmed, striped pieces in their reason colour (`.rm-*`); click one → "Bring back" (button, Enter). "Result" = removed
  parts collapsed, the track is the finished video; split / delete / trim work there too (time mapping via `keep`).
- Everything she removes is still `time_cuts` (original time, `PUT /cuts/time`), so the "Cut by time" box and the
  transcript stay in sync. A clip edge can be dragged outwards only into one of her own cuts (that cut gets shorter);
  an automatic cut is brought back as a whole.
- Splits live only in the timeline (not saved, gone after a reload); they are undo / redo steps in the right order
  together with the engine's steps (`undo_depth` in the cut view tells which came last).
- Backend: `cutstore.redo` + `POST /cuts/redo` (redo stack next to the history, emptied by any new step; the view has
  `can_redo`, `undo_depth`). `cutstore.restore_range` + `POST /cuts/restore-range` brings back one automatic part in
  ONE undo step (switches the suggestion off, keeps hand-deleted words and the pauses in it); the trimmed start / end
  of the recording cannot be brought back this way (message points to the pace "keep all pauses").
  New `editor_app/filmstrip.py`: `GET /timeline/filmstrip` (answers at once, sprite `cache/filmstrip.jpg` is made in a
  background thread from the 720p preview, key frames only, max. 900 tiles, 72 px high), `GET /timeline/filmstrip.jpg`,
  `GET /timeline/waveform` (peaks of `ton.wav`, 100 per second, base64, cached in `cache/waveform.json`).
  Tests: `tests/test_timeline_capcut.py`.
- `ProjectView.tsx`: only the `<CutTimeline …>` mount changed (it now gets `id`, all `removed` parts, `run`, the effect
  blocks as `fx` instead of children).
- Different from CapCut: one video track only, clips cannot be moved or reordered (dragging on the track scrubs);
  no snapping, no select-tool menu, no multi-selection; the filmstrip has one picture per second (per `step` for
  long videos), so at high zoom neighbouring tiles repeat.
- Checked in Chromium (Playwright) with a synthetic project and a 1280-wide copy of her "Starting over" clip.
  Not checked: a long recording (30 min+) for speed, Windows, a touch screen.
- `frontend/dist` is rebuilt on this branch; after merging with other frontend branches it must be built again.

### 2026-12-15 – Cut first, then texts and effects (her wish)
- New step in the Cut tab of YouTube projects: "✓ My cut is finished → texts & effects" (`cutstore.set_cut_done`,
  `POST /cuts/done`, field `cut_done` in schnitte.json; not an undo step). Until then the Effects and Reels & texts tabs
  show "First finish your cut"; Render stays open. New projects start with `cut_done = False`; older projects and reels
  count as finished.
- The automatic animation suggestions (`auto_animations`) now run when the cut is finished (in the background), not at
  import, so they refer to the finished cut.
- While the Cut tab is open the player and timeline show no texts/effects (clean picture for cutting).

### 2026-12-15 – "Undo this cut" did nothing on words removed by a timeline cut
- `cutstore.set_words(cut=False)` now also opens the time cut over the restored words (carves the word's time out of
  `time_cuts`, one undo step). Before, only the manual word list changed and the word stayed cut.

### 2026-12-15 – "Give me 1 minute": live preview on the left, Claude errors said plainly, start/stop per row (branch `give-me-1-minute`)
**Live preview** (`give_minute/preview.py`, `frontend/src/give-minute/GiveMinutePreview.tsx`, `bus.ts`)
- While the panel is open the big player shows the cut video WITH the layers of the current plan (960 px wide, original
  sound, cut timeline). Closing the panel brings the normal player back (ProjectView only hides its content).
- Built from 4 s windows. Key per window = hash of (cut signature + size, the timeline entries that overlap the window,
  and entries overlapping those, e.g. the punch-in under a text). Only windows whose key changed are rendered again, in a
  background thread (`give-minute-preview`), the window under the playhead first; then all pieces are joined with
  stream copy to `gm1/preview/pv_<version>.mp4`. The plain cut video is used for windows that are not ready yet, so
  she can play after about 13 s; an old piece stays in place until the new one is ready (hatched on the bar, badge in
  the player, and a single-frame still of the new look when paused). Old pieces are cleaned (3 older versions per window
  stay, so "swap back" is instant). Writes go through `fsutil`.
- Person masks for the giant words are made for every 3rd frame into the shared `gm1/masks` cache (the final render
  fills the gaps and reuses them), not at preview size: one cache instead of two.
- Measured on her 57 s test video (1280×720 copy, 54.2 s after cuts, 14 windows, 4 CPUs, no GPU): first playable file
  13 s; complete first preview 219 s (128 masks ≈ 1.3 s each are most of it); swap of one row without new masks: still
  after 0.8 s, moving preview 2–3 s; delete 2–4 s; moving a row's start 2–3 s; swap TO a giant word (new masks) ≈ 60 s.
- Gate: her explicit OK before the full-quality render stays. The 12 test stills are now optional (folded away); the OK
  is possible with stills OR a complete preview.
- Routes: `POST …/gm1/preview`, `GET …/gm1/preview/{pv_N.mp4}`, `GET …/gm1/frame?t=`.

**Claude** (`claude.py`, `planner.py`, Settings)
- `claude.ClaudeError` with a code (auth, billing, network, timeout, overloaded, model, refusal, unreadable …) and one
  plain sentence per case, used by every feature that calls Claude; the full error goes to the server console.
- Settings re-checks the key when the page opens (cheap call, cached 5 minutes): "⚠ This key is no longer valid" /
  "no credit left" / "could not be checked" instead of the old permanent green tick.
- Planner: `plan.llm = {asked, ok, code, reason, attempts, filled}`; one retry for temporary errors (not for auth /
  billing); answers with code fences, text around the JSON or a cut-off end are repaired; missing rows are filled from
  the rules instead of dropping the whole plan; a builder crash falls back with reason "build". Found on the way: an
  emphasised LAST word crashed `builders._pop` (duplicate `size`), which silently threw away Claude plans – fixed.
- The banner states the real reason and offers "Open Settings" / "Top up" / "Try again with Claude".
- Not verified here: a real Claude call (no key in the sandbox); all paths are tested with a fake client.

**Start / stop per row, word-accurate** (`planner.finish/verify/reanchor/retime`, `builders.screen_parts`)
- Every row shows start – stop and has the same controls as the normal effects (`TimeRange`: type a time, "← now" for
  start and stop) plus −0.1 s / +0.1 s and "↺ snap to the words". Blocks on the bar under the preview can be dragged
  (move) and resized at their edges. Route: `PUT …/gm1/row/{rid}/time` `{start?, end?, snap?}`.
- Default: a row starts when its first word is spoken, each word pops when it is spoken, and the row stays until the
  next row starts. Her own start is stored as a shift `dt` (all words keep their rhythm), her own stop as `end`; a row
  moved later keeps all its words by default. Snap removes both. The hook's times are fixed.
- Speech check after every plan (Claude or rules) and after every edit: words on screen that are not spoken in the row's
  sentence, texts that appear before / long after their word, words outside start–stop, visible < 0.8 s, still visible
  when the next row starts. `reanchor` rebuilds drifting rows from the transcript; what still does not fit is shown as
  ⚠ in the row instead of being rendered silently at a wrong time.
- "Text on screen" is now listed in the order it appears, nothing merged (two "the" stay two), the giant word has a
  dark chip. (Before, the giant word was listed first and repeated words were dropped: "STRONG ONE · the · one · who …".)
- Open: drag on the bar is coarse for a 1-minute video (about 13 px per second) – typing is the exact way; no automatic
  refresh of the preview from the Cut tab (a changed cut needs a new plan, as before).

## 15 Dec 2026 – Give me 1 minute: play button + hook times (her report "i cannot change anything like play")

- Cause: while a preview part was not up to date, the still picture of the new look lay over the whole `<video>`,
  including its own controls – no visible play button. Now the still leaves the control bar free (bottom 46 px) and
  the preview has its own **▶ Play / ❚❚ Pause** button under the plan strip (`.gm1-pv-play`); a click on the picture
  plays / pauses too.
- The progress line says what the job is doing right now (`status().detail`: finding her in the picture x of y,
  first-time helper file ~170 MB, drawing the effects) and that the video can already be played.
- Hook row: start and stop time are editable like every other row (`planner.finish` / `retime`; items of the hook
  are clipped to her times; snap brings the rule back). Frame-0 text stays the default.
- Not checked on Windows / her 60 fps original; why her PC stayed at "0 of 17" is not known – the new detail text
  should show it.

## 15 Dec 2026 – Give me 1 minute: her own text per row

- Every row (hook too) has a "Text" field under it, prefilled with her spoken words (`*word*` = emphasised word).
  Saved with Enter / on leaving the field; "↺ my spoken words" brings the transcript back.
- `builders.respell` lays her text over the times of the spoken words (same count → 1:1, else spread over the same
  stretch); `planner.own_words` / `retext`; row field `say`; route `PUT /gm1/row/{rid}/text`.
- The hook only takes the same number of words (the template needs the word positions). The speech check does not
  flag her own words as "not spoken". Stars only matter in effects that use `strongest()` (giant word, smash, stamp …);
  brown cards pick their big word by position.

## 15 Dec 2026 – Give me 1 minute: her own size and position per row

- Under every row: Size − / + (10 % steps, 40–250 %) and Position ← → ↑ ↓ (3 % of the picture per click),
  "↺ as designed". Row field `adj` {scale, dx, dy}; `planner.relook`, `PUT /gm1/row/{rid}/look`.
- Generic in `render.draw_item`: an adjusted element is drawn on black and on white, the difference gives its
  alpha, the layer is scaled around the middle of the finished element (cached, so it does not wander while words
  come in) and shifted. No effect code was touched; giant words stay behind her (the layer goes in before the mask).
  Camera effects (punch, blur push) are not adjusted. She can push text out of the picture – no clamp yet.
- Checked on stills: hook, giant word + word pop, brown card. Dragging directly on the preview is not built.

## 15 Dec 2026 – Give me 1 minute: no tiny text, countdown start, single pieces, split card

Her report on a 2688×1512 / 60 fps close-up: stack and word-pop text was shrunk to unreadable, "I cannot change
anything", the split card cut "what can I say no to / what can I delegate" wrongly, and she wants the countdown start.
- `effects.MIN_FIT = 0.62`: word pops beside her are never shrunk below it – first the room up to her cheek is used,
  then the block goes under her face. `_rows` (cards) breaks the longest row in two instead of shrinking further.
  `stack_tl` wraps long lines and takes her other side when the left is narrow. Fixed-position items (`xy`) keep the
  old rule (the "never over the face" test needs it).
- Split card: two clauses with the same beginning → beginning small on both sides, the answers big.
- Countdown line above the plan table: start time (typed or "← now"), back to "right after the hook", off / on.
  `plan["timer"]`, `planner.timer_start`, `PUT /gm1/timer`. Music still uses `hook_end`.
- Single pieces: `adj_parts` per row; every element is a piece, a split card has two (left / right band of the
  picture, `render._region`). UI: "Move or resize single pieces" under the row.
- Errors of the panel also show in a fixed toast bottom right (she may have had an error out of sight – not
  reproduced here; the buttons work in Chromium on the test project).
- The still picture over the preview is clipped (not squeezed) above the control bar.
- Not possible yet: dragging on the preview; pieces inside other cards (J, flip, stairs …) move only together.

## 15 Dec 2026 – Give me 1 minute: her own pieces with " / ", kept words keep their time

- `builders.respell` matches her text to the spoken words (difflib): a word she keeps stays on its spoken moment,
  so she can simply delete words; new words sit between their neighbours. " / " starts a new piece (`brk` on the
  word) – `pieces()` and the flip card follow it (first piece = front, the rest = rows of the back).
- `pieces()`: a bare list of things ("work family people's problems everything") → one piece each, a possessive
  stays with its noun. Paper notes take up to 4.
- Giant word: the small lead-in shows up to 8 words (was 4: "it's not" was dropped from "it's not you it's what
  you're CARRYING").

## 23 Dec 2026 – Give me 1 minute: job progress always in sight

- The progress bar of the plan / stills / render job sat only at the top of the panel; at "2 · Your OK and the full
  video" she saw a greyed button and nothing else. New `JobBar` (bar, %, message, spinner, running time, rough time
  left, Cancel): at the top, under the render button, and in a fixed bar at the bottom while a job runs.

## 23 Dec 2026 – Join videos: progress bar and Stop

- "Join videos" showed only a greyed button ("about as long as the videos"). Now a bar with step 1 of 2 (copying
  into the app, per cent of bytes) and step 2 of 2 (joining, per cent from ffmpeg), running time, rough time left,
  and "■ Stop".
- `combine._state` per draft, `GET /api/combine/{did}/progress`, `POST /api/combine/{did}/stop`. Stop kills ffmpeg
  through the progress callback (`media.Cancelled`) and removes the draft copies; her originals are never touched.
  A studio transition that is being built is finished first (checked between the steps).
- Tried in Chromium with two 90 s test clips; not tried with her 17 GB file.

## 23 Dec 2026 – Phone access, start with the PC, automatic updates (her wish: "a mobile app, no more start.bat")

Her decision: the PC does the work, the phone is the remote control (her Strato package is shared webspace – no
Python / ffmpeg there; a rented server was not wanted for now).
- `remote.py` + Settings card "📱 Phone & automatic start":
  - Start with the PC: a .vbs in the Windows Startup folder runs start.bat minimised (`EDITOR_NO_BROWSER=1`).
  - Automatic updates: every 10 min, only when nothing runs (`main._anything_running`) and nothing was changed for
    10 min → the existing `updater.update_and_restart`. The page reloads itself when the version changes.
  - Keep the PC awake while the app runs (`SetThreadExecutionState`).
  - Phone access: the engine listens on 0.0.0.0; every device except this PC needs her password (pbkdf2 hash in
    daten/fernzugriff.json, cookie for 60 days, 5 wrong tries → 5 min wait). Settings can only be changed at the PC.
    Shows the home Wi-Fi address and, when Tailscale runs (100.64/10), the address for everywhere.
- Home-screen icon: `frontend/public/manifest.webmanifest`, icon-192/512, Apple tags. Login page served by the backend.
- Phone layout: header is one swipeable row of tabs, no PC status line, 16 px form fields.
- Checked here on Linux: login flow from a non-local address, pages at iPhone size. NOT checked: anything on Windows
  (Startup script, firewall prompt, keep awake), Tailscale, a real phone. Plain http: fine inside her Wi-Fi and
  through Tailscale; the phone shows it as a home-screen shortcut, not a full offline app.
- Waking a sleeping PC from far away is not possible without another device that is always on.

## 29 Dec 2026 – "Effect should stop at 2 s, in the download it ran until 5 s"

Reproduced here: a headline 0–2 s renders exactly 0–2 s (plain and with a cut before it), so the render is right.
Most likely she downloaded a video rendered before she changed the stop time – nothing told her. New: every
finished video stores the state it was made from (`cutstore.view()["fingerprint"]`: kept ranges, effects that are on,
speed, buzzwords, render options). In the Render tab a video from another state shows "⚠ Made before your last
changes … render again". Videos rendered before this change have no fingerprint and show no warning.
