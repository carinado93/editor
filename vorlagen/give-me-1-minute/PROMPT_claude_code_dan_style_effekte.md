# Prompt für Claude Code: neuer Modus „Give me 1 minute“ (Dan-Martell-Stil) für meine Video-Editor-App

> So benutzen: Den ganzen Ordner (referenz-code + beispiel_*.json + beispiel_*.srt) in mein App-Projekt kopieren, dann alles zwischen ---START--- und ---ENDE--- in Claude Code einfügen.

---START---

Du kennst meine Video-Editor-App (Carina Video Studio, FastAPI + React, PIL/numpy + ffmpeg Renderer, `style.json`, Effekt-Bibliothek). Baue jetzt einen **neuen Modus C: „Give me 1 minute“** dazu. Das ist mein neues Serien-Format: 1-Minuten-Motivationsvideos im Stil von Dan Martell („Give me 58 sec… I'll DELETE your fear of rejection“), in meinen Farben.

Im Ordner `referenz-code/` liegt funktionierender Python-Code, mit dem zwei Videos (Anxiety, Starting over) fertig gebaut und von mir freigegeben wurden. **Nimm ihn als Referenz für Look, Timing und Parameter** und baue daraus saubere, wiederverwendbare Module. Nicht blind kopieren: aufräumen, parametrisieren, testen.

- `01_basis_helfer_render.py`: Schriften, Text-Rendering mit Glow (`rich`), Alpha-Blend, Masken laden, Topo-Hintergrund, Cutaways
- `02/03_anxiety_*.py`: Anxiety-Video (Wort-Pops um den Kopf, riesige Wörter hinter mir, Treppe, Flip-Cutaway, Blur-Push, Smash)
- `04_starting_over_neue_effekte.py`: neue Effekte (Papierzettel, Stempel, Ladebalken, Buchseite, Zähler, Scribble, Checkliste, Split-Screen, Standort-Pin)
- `05_masken_isnet_plus_u2net.py`: präzise Personen-Maske (WICHTIG, siehe unten)
- `07_gesichts_tracking.py`: Gesichtsbox pro Zeit (Haar-Cascade; du darfst MediaPipe nehmen, wenn besser)
- `08_musik_und_sounds.py`: Musik + Sounds selbst synthetisiert
- `09_thumbnail.py`, `10_reel_cover.py`: Thumbnail und Reel-Cover

## 1. Ablauf in der App (Modus C)
1. Upload: mein fertig geschnittenes Video (16:9, 4K oder 1080p, ca. 60 s) + die SRT aus CapCut (englische Auto-Untertitel).
2. App liest die SRT, schätzt **Wort-Zeitstempel** (Zeichen-Anteil innerhalb jedes SRT-Eintrags; besser: faster-whisper mit word_timestamps, wenn verfügbar).
3. App analysiert das Video: Gesichtsbox über die Zeit (geglättet, Median ±0,5 s), freie Flächen links/rechts vom Kopf, wo Mikrofon/dunkle Objekte sind (dort keinen braunen Text hin).
4. **Effekt-Plan vorschlagen** (Tabelle: Zeit, gesprochene Worte, Effekt, Text auf dem Bild). Ich gebe frei oder ändere. **Kein Rendern ohne meine Freigabe.**
5. Test-Standbilder (8–16 Frames als Kachel) zeigen, dann erst das ganze Video rendern.
6. Ausgabe: Video (Original-Format, Original-Länge, Original-Ton), optional Musik/Sounds als zweite Version, Thumbnail, Titelvorschläge (SEO), Beschreibung, 5 Hashtags, YouTube-Tags.

## 2. Timeline als JSON
Jeder Effekt ist ein Eintrag: `{type, t0, t1, params}`. Wort-Elemente haben pro Wort eigene Zeit + Stil. Renderer geht Frame für Frame: erst Cutaway prüfen, sonst Kamera (Punch-In/Blur-Push), dann „hinter mir“-Ebene mit Maske, dann Vordergrund-Elemente, zuletzt Timer.

## 3. Die Effekte (Bibliothek, mit freigegebenen Werten, Maße für 3840x2160)
**Farben**: Lila #7A649E (Hauptakzent, statt Dans Rot), Hellflieder #CDBFE0 (Akzent auf braunem Grund, Unterstriche), Braun #4A3A30 (Text auf hellem Hintergrund, Cutaway-Hintergrund), Creme #F4EEE4 (Text auf Braun, Glow hinter braunem Text), Oliv #6B6F3A (kleine Linien).
**Schriften**: Anton (riesige Wörter, Smash), Inter 750 (Sans-Zeilen), Cormorant Garamond Italic 600 (kleine elegante Zeilen, Schlüsselwörter). Brauner Text auf Footage bekommt immer einen cremefarbenen weichen Glow (MaxFilter + Blur ~22 px), sonst ist er auf hellen Fenstern nicht lesbar.

1. **WORT-POPS um den Kopf** (`wordpop`): Wörter erscheinen einzeln zur gesprochenen Zeit mit Blur-In (Unschärfe 14→0 in 0,16 s, leicht von unten). Anker `left` (rechtsbündig bis Gesicht-links minus Abstand), `right` (ab Gesicht-rechts plus Abstand), `low` (zentriert über Brust, Mitte x≈2330 statt Bildmitte, wegen Mikrofon links), `xy`. Zeilenumbruch automatisch innerhalb der freien Breite. Stile pro Wort: `blur`, `drop` (fällt von oben), `rise` (steigt von unten), `smash`.
2. **RIESENWORT HINTER MIR** (`giant_behind`): Anton, volle Breite, **immer komplett im Bild** (max. Breite = Bildbreite − 260 px, nie abgeschnitten), Mitte y≈760, Pop 1,10→1,0 in 0,14 s. Mehrwortig: Layout fest auf den ganzen Satz rechnen und Wörter einzeln einblenden (sonst springen sie). Kleine Italic-Zeile oben links darüber (wie Dans „AND I'LL“). Variante `bottom` (unten bündig, wächst langsam, wie Dans „comfort“). Variante `dx` (seitlich versetzt, wenn ein kurzes Wort sonst ganz hinter mir verschwindet).
3. **SMASH** (`smash`): ein Wort fliegt groß rein (Skala 1,9→1,0 in 0,12 s), Lila Anton, vor mir; optional kurzer Impact-Zoom 1,0→1,04 auf das Footage (kein Wackeln).
4. **SCHREIBMASCHINE unten mittig** (`typewriter_low`): ganze Zeile tippt sich mit lila Cursor, Tippen fertig nach ~60–80 % der Sprechzeit, damit die Zeile danach steht. Sparsam einsetzen (max. 3–4 pro Video).
5. **STAPEL oben links** (`stack_tl`): Zeilen erscheinen nacheinander mit Blur von links, wie Dans „You get rejected / You readjust / You rise“. Rechter Rand = Gesicht-links minus (halbe Gesichtsbreite+60)×Zoom − 200, damit es auch bei Punch-In nicht ins Gesicht ragt; zu lange Zeilen automatisch verkleinern.
6. **CUTAWAY braun mit Topo-Linien** (`cutaway`): Hintergrund #4A3A30 + feine cremefarbene Höhenlinien (16 % Deckkraft) + Vignette, einmal berechnen und cachen. Varianten:
   - `flip` (wie „Rejection isn't“): Italic + Anton-Wort mit hellflieder Unterstrich → ganze Zeile kippt 90° (0,22 s, Bewegungsunschärfe) senkrecht an den linken Rand + senkrechter Strich → neue Zeile fällt Wort für Wort rein, kleine Fortsetzung („to leave“) darunter.
   - `stairs` (wie „no no yes“): Stufen von links unten nach rechts oben, Linien hellflieder 10 px, Label über jeder Stufe, neueste Stufe hellflieder; letzte Stufe = großes Anton-Wort (z. B. „LIVE“). **Mit `flip` auf demselben Screen kombinierbar**, alles bleibt stehen, bis der Abschnitt endet (so konnte ich alles lesen).
   - `J` (wie „You've never gotten better when things were easy“): Sans + riesiges Italic-Wort + Anton-Wort in Lila nebeneinander.
   - `letters` (wie „F E A R“): Buchstaben erscheinen einzeln weit gesperrt, rücken dann zu einem Wort zusammen, Italic-Zeile darüber.
   - `split`: senkrechte Linie in der Mitte, links klein („staying is easy“), rechts groß („leaving takes GUTS“).
   - `book`: cremefarbene Buchseite, „PAGE 1“ wird durchgestrichen, Seite dreht sich (Breite × cos, Richtung Buchrücken, abdunkeln), darunter „chapter TWO“ + Text wie Buchzeilen.
7. **BLUR-PUSH** (`blur_push`): Zoom um einen Punkt 1,0→1,28–1,35 über den Abschnitt, Unschärfe blendet ab Wortzeit ein (Blur auf 1/8 Größe rechnen), große halbtransparente Wörter (80 %), Schlüsselwort riesig Italic in Lila (wie Dans „yourself“). Zoompunkt so wählen, dass ich zur Seite rutsche und Platz für Text entsteht (z. B. Richtung Fenster bei „window“).
8. **PUNCH-IN** (`punch`): harter Zoom 1,08–1,22 **um die Gesichtsmitte** (dann bleibt das Gesicht an seinem Platz und es gibt nie schwarze Ränder).
9. **PAPIERZETTEL** (`paper_notes`): cremefarbene Zettel mit lila Washi-Tape, leicht gedreht (−5/+4/−3°), fliegen von rechts rein und pinnen sich; bei einem Stichwort fallen alle mit Schwerkraft + Drehung raus.
10. **STEMPEL** (`stamp`): Anton in abgerundetem Rahmen, −10 bis −12° gedreht, leicht „abgenutzt“ (zufällige Löcher), knallt rein 1,8→1,0 („LYING“ auf der riesigen 0, „FAIL“ + Durchstreichen).
11. **LADEBALKEN** (`loading`): „evolving…“ Italic + Balken braun umrandet, füllt sich lila 0→100 % mit Prozentzahl.
12. **ZÄHLER** (`counter`): Zahl rollt schnell hoch bis Zielwert („10 YEARS“), darunter Wort wird durchgestrichen und durch neues ersetzt („corporate career“ → „coach.“ als Smash).
13. **SCRIBBLE** (`scribble`): Wort erscheint groß, wird dann per Zickzack-Linie (lila, 16 px) von Hand durchgekritzelt.
14. **CHECKLISTE** (`checklist`): Kästchen (lila Rand) + Haken zeichnet sich in zwei Strichen, Zeile pro Punkt, Italic-Schlusszeile in Lila.
15. **STANDORT-PIN** (`pin`): lila Pin fällt auf ein Wort („HERE.“).
16. **TIMER** (`timer`): nur eine cremefarbene Pille mit lila Rand und „53 sec“ in Lila Anton, unten rechts. **Startet nach dem Hook** (wenn ich den Hook-Satz beendet habe) und **zählt genau bis 0 am Videoende** (Startwert = Restlänge). Nichts anderes in der Pille. Alle anderen Elemente halten Abstand zu dieser Ecke.

## 4. Hook-Vorlage (fest für die Serie)
„give me“ links vom Kopf + „one“ rechts → auf „minute“: kleine Italic „give me one“ oben links + riesiges **MINUTE** hinter mir (Lila) → „and I will“ Italic oben links + riesiges **CHANGE** hinter mir (Braun) → „how you feel about / your perception about“ in Anton vor mir über der Brust, Wort für Wort → riesiges Themenwort hinter mir (Lila, z. B. **ANXIETY**, **STARTING OVER**), bleibt stehen bis zum nächsten Abschnitt. Erstes Bild (Frame 0) hat schon Text.

## 5. Masken (das war mein größter Kritikpunkt)
- Masken nur für Abschnitte mit Riesenwort hinter mir berechnen und pro Frame cachen.
- **isnet-general-use** (scharfe Haarkanten) **UND** dilatierte, weichgezeichnete **u2net_human_seg**-Maske kombinieren (Minimum). Nur u2net war zu weich (Halo um den Kopf, Buchstaben „verschwammen“), nur isnet erfasste Bilderrahmen an der Wand. Danach Kurve `clip((m-0.35)/0.35)`.
- Prüfen: Kachel aus Nahaufnahmen am Kopfrand, bevor gerendert wird.
- Optional testen: RobustVideoMatting für zeitlich stabilere Masken.

## 6. Lesbarkeit (meine Regeln aus dem Feedback)
- Jedes Element bleibt stehen, bis das nächste im gleichen Bereich kommt. Mindestens ~1,2 s sichtbar, lieber Abschnitte stapeln als ersetzen.
- Nicht zu viele Effekte gleichzeitig; pro Satz eine Idee.
- Nie über Gesicht, nie abgeschnitten am Bildrand, nicht hinter dem Timer, kein brauner Text über dem schwarzen Mikrofon.
- Nur meine gesprochenen Worte auf den Karten (kleine Grammatik-Korrektur ok, z. B. „doesn't“ statt „don't“).

## 7. Sound (optional, zweite Version)
- Musik: motivierend + leicht spannend (Moll-Akkordfolge Am–F–C–G, pulsierender Bass, ab ~8 s Arpeggio, ab ~20 s leichte Kick, Riser vor dem Schlusswort, Fade-in/out), ca. 12–15 dB unter der Stimme, am Ende loudnorm −14 LUFS.
- **Sounds nur bei großen Momenten** (ca. 15–20 pro Minute, nicht bei jedem Wort!): weicher Boom bei Riesenwort, Stempel-Sound, 1x Papier rein + 1x Fallen, Seite umblättern, Whoosh in jeden Cutaway, Hit bei 3–4 Smashes, sanfter Swell bei neuem Abschnitt (max. alle 3 s). KEINE Tipp-Klicks pro Wort, keine Swishes bei jedem Zoom.
- Schalter in der App: „ohne Sound / nur Musik / Musik + Sounds“.

## 8. Thumbnail + Cover
- YouTube-Thumbnail 1920x1080: mein Foto (eigenes Foto, nicht KI), ich auf einer Seite, Blick Richtung Text; Hintergrund aus dem eigenen Foto verlängert (nur Vorhang/Wand-Streifen strecken + weichzeichnen, nie das ganze Bild, sonst Geister-Gesichter). Text: kleine Italic „give me 1 minute…“, darunter Anton Braun „I'LL CHANGE HOW YOU FEEL ABOUT“, Themenwort riesig in Lila. Unter 2 MB.
- Reel-Cover 1080x1920 nach `10_reel_cover.py` (Foto natürlich, Verlauf oben, Inter Tight 900 weiß lowercase, Sparkles, Squiggle, rosa Stern).

## 9. Abnahme vor jedem Export
- Dauer = Original, Ton = Original (oder Mix), Format = Original.
- Kachel mit Frames an jedem Effektwechsel ansehen.
- Export H.264, 4K, ~11,5 Mbit/s (ca. 85–100 MB pro Minute), AAC, faststart.

## 10. Automatische Effekt-Vorschläge (die App denkt selbst mit)
Die App soll bei jedem neuen Video dieses Typs **von sich aus** einen kompletten Effekt-Plan vorschlagen, ohne dass ich jeden Effekt beschreiben muss. Baue dafür einen **Auto-Planer**: Regeln + LLM (Anthropic API), der aus SRT/Transkript den Timeline-JSON erzeugt.

**Lernbeispiele** (im Ordner, als Few-Shot an das LLM geben): `beispiel_anxiety.srt` + `beispiel_timeline_anxiety.json` und `beispiel_starting_over.srt` + `beispiel_timeline_starting_over.json`. Das sind die freigegebenen Pläne: So soll jeder neue Plan aussehen.

**Regeln, welcher Satz welchen Effekt bekommt:**
- Hook („give me 1 minute … I will change …“) → immer die Hook-Vorlage aus Abschnitt 4.
- **Themenwort / Schlüsselbegriff** des Videos und das stärkste Wort eines Satzes → Riesenwort hinter mir.
- **Aufzählung** (3+ Dinge: „you quit the job, ended a relationship, moved cities“, „before you start, before you apply…“) → Papierzettel, Stapel oben links oder Treppe (bei Steigerung/Wiederholung mit gleichem Anfang → Treppe).
- **Gegensatz / Umdeutung** („X isn't Y, it's Z“, „not … but …“, „I wasn't new, I was new here“) → Flip-Cutaway oder Durchstreichen → neues Wort.
- **Vergleich zweier Seiten** („staying is easy, leaving takes guts“) → Split-Screen.
- **Falsche Überzeugung / innere Stimme** („that voice is lying“, „you think you failed“) → Stempel (LYING, FAIL, WRONG …).
- **Zahl / Zeitraum** („10 years“, „zero“, „91 %“) → Zähler oder riesige Zahl hinter mir.
- **Prozess / Entwicklung** („evolving“, „growing“, „healing takes time“) → Ladebalken.
- **Metapher** (Buch/Kapitel, Fenster, Weg, Treppe …) → passendes Bild-Element (Buchseite, Blur-Push Richtung Fenster, Stufen …). Wenn eine Metapher im Text steckt: immer bildlich umsetzen.
- **Fähigkeiten / Beweise** („I knew how to …“) → Checkliste mit Haken.
- **Etwas wird verworfen** („from scratch“, „lose years“) → Scribble oder Durchstreichen.
- **Ort / „hier“** → Standort-Pin.
- **Lauter, emotionaler Moment** (ein Wort mit Betonung, Ausruf) → Smash.
- **Lange, ruhige Erklärsätze** → Schreibmaschine unten (max. 3–4 pro Video) oder Wort-Pops links/rechts vom Kopf.
- **Schlusssatz** → Riesenwort hinter mir + elegante Italic-Zeile (wie Dans Ende).
- Punch-Ins auf Satzanfänge mit Gewicht (alle 6–10 s einer), 4–5 Cutaways pro Minute, 1–2 Blur-Pushes.

**Mischung & Tempo (automatisch prüfen):**
- Kein Effekttyp mehr als 2x hintereinander, jeder Abschnitt anders, ca. alle 3–5 s etwas Neues.
- Pro Video mindestens 3 „neue“ Elemente, die im letzten Video nicht vorkamen (Liste der bisherigen Videos in `history.json` führen), damit die Serie nicht langweilig wird.
- Lesbarkeit aus Abschnitt 6 hat immer Vorrang vor Effekten.

**Ausgabe des Planers:** Tabelle für mich (Zeit | gesprochene Worte | Effekt | Text auf dem Bild | Warum) + 2–3 Alternativ-Ideen für die wichtigsten Stellen. Ich kann pro Zeile annehmen, tauschen („nimm statt Stempel einen Smash“) oder löschen. Erst danach Standbilder, dann Render.

**Lernen:** Wenn ich etwas ändere oder ablehne, speichere es in `feedback_rules.json` (z. B. „zu viele Sounds“, „staying statt saying“, „Text zu schnell weg“) und beachte es beim nächsten Plan automatisch.

## 11. Arbeitsweise
Erst Plan, dann Standbilder, dann Render. Einfaches Deutsch. `PROGRESS.md` führen. Fehlende Infos fragen, nicht raten.

---ENDE---
