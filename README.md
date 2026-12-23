# yt-Formate

Deutschsprachige Oberfläche für [yt-dlp](https://github.com/yt-dlp/yt-dlp) unter Linux: Link einfügen,
Auflösung, Codec, Ton und Untertitel wählen, herunterladen – ein einzelnes Video oder alle Videos
eines Kanals aus einem Zeitraum.

*A German-language Linux GUI for yt-dlp (PyQt6): pick resolution, codec, audio and subtitles, and
download single videos or a whole channel filtered by date.*

![Hauptfenster mit Videoliste, Vorauswahl und Formaten](docs/hauptfenster.png)

## Funktionen

- Alle Formate eines Videos als sortierbare Tabelle, mit Größe, Codec und Sprache
- Bild und Ton werden automatisch zu einer Datei zusammengefügt, auch mit mehreren Tonspuren
- Kanäle und Playlists mit Datumsfilter; alle oder nur markierte Videos in einem Rutsch laden
- Untertitel in mehreren Sprachen, eingebettet oder als eigene Datei
- Fortschritt je Video; einzelne Downloads oder die ganze Liste abbrechen
- Eingebaute Hilfe (F1)

## Installation (Linux)

Nötig sind Python 3 mit PyQt6 (samt QtSvg), ein aktuelles yt-dlp, ffmpeg und deno. Manjaro/Arch:

```sh
sudo pacman -S python-pyqt6 qt6-svg ffmpeg deno yt-dlp
```

Paketnamen für andere Distributionen stehen in [linux/LINUX-ANLEITUNG.md](linux/LINUX-ANLEITUNG.md).
Dann:

```sh
git clone https://github.com/Patrick-Ric/yt-formate.git
cd yt-formate
sh linux/installieren.sh
```

Danach steht **yt-Formate** im Anwendungsmenü. Das Skript braucht keine Administratorrechte, lädt
nichts herunter und meldet fehlende Programme. `sh linux/installieren.sh --entfernen` entfernt die App
wieder; Videos und Einstellungen bleiben. Ohne Installation startet `python3 ytformate.py`.

Getestet unter Manjaro (KDE), auf anderen Distributionen noch nicht. Für Windows ist der Code
vorbereitet (Stellen mit `WINDOWS` in `ytformate.py`), dort aber noch nie gelaufen.

Bitte nur Videos laden, bei denen man das darf.

## Bedienung

1. **URL eingeben oder Link/Thumbnail aus dem Browser ins Fenster ziehen**
   (auch auf das URL-Feld). Akzeptiert: Video-/Kanal-/Playlist-URL, Browser-Tab,
   Link und YouTube-Thumbnails (`i.ytimg.com/vi/<ID>/…` wird automatisch zur
   Watch-URL). Kanalwurzeln wie `https://www.youtube.com/@kanal` werden
   automatisch auf den Videos-Tab (`/videos`) aufgelöst – yt-dlp würde sonst
   nur eine Liste von Playlists („… - Videos“, „… - Shorts“) liefern.
   **Eingefügte oder eingetippte Links werden automatisch geladen** (abschaltbar
   unter „Einstellungen…“), sonst Enter/Laden drücken → Formate erscheinen.
2. **Vorauswahl (Video+Audio in einer Datei):** Über der Formattabelle stehen
   die Menüs **Auflösung** (z. B. 1920x1080, 640x360, „kein Video (nur Audio)“ oder
   „(beste)“), **Video-Codec** (AV1, VP9, H.264), **Container** (automatisch, mp4,
   mkv, webm), darunter **Audio** (z. B. Opus, AAC (m4a)) und **Sprache** (z. B. de, en).
   Der Codec bestimmt die Effizienz (AV1 vor VP9 vor H.264), der Container ist nur
   die Verpackung. Fehlt der Codec in einer Auflösung, nimmt die App den
   effizientesten vorhandenen und schreibt das in die Planzeile.
   Neben „Sprache“ nimmt **+ weitere** zusätzliche Tonspuren in dieselbe Datei auf
   (.mkv, in VLC unter „Audio → Audiospur“ umschaltbar).
   Das Audiomenü nennt die Größe beim geladenen Video und markiert das sparsamste
   Format; das Codec-Menü sagt, welcher Codec am effizientesten ist.
   Darunter zeigt eine Zeile den geplanten Download, z. B.
   `Video 134 H.264 640x360 + Audio 251-1 Opus [de] → Zusammenführung .mkv · etwa 31 MiB`.
   Knopf **Video+Audio herunterladen** (bzw. **Audio herunterladen**) lädt genau
   diese Kombination; yt-dlp/ffmpeg führen Video- und Tonspur automatisch zu
   einer Datei zusammen. Standardwerte: beste Tonspur, H.264, Originalsprache,
   360p (Einstellung „Voreingestellte Auflösung“). Eigene Wahlen bleiben für weitere
   Videos und den nächsten Programmstart erhalten. Gibt es die gewählte Auflösung bei
   einem Video nicht, wird die nächstkleinere genommen. Container „automatisch“:
   H.264/AV1 + AAC → .mp4, VP9/AV1 + Opus → .webm, sonst .mkv. „webm“ geht nur mit
   VP9/AV1 + Opus, sonst wird es .mkv.
   **Die Formattabelle zeigt nur die Zeilen, die zur Vorauswahl passen.**
   Im **Video+Audio-Modus** (Auflösung „(beste)“ oder eine konkrete Auflösung)
   erscheinen ausschließlich Videozeilen – alle mit Typ **Video+Audio** und in
   der Spalte Audio-Codec z. B. `+ 140-1 AAC (m4a)` (die Tonspur, die automatisch
   ergänzt wird). „nur Audio“-Zeilen und Storyboards erscheinen dort nie.
   Nur bei Auflösung **„kein Video (nur Audio)“** zeigt die Tabelle
   ausschließlich Tonzeilen (Typ „nur Audio“). Die Zeile darüber nennt z. B.
   „4 von 53 Formaten“. Der Codec VP9 filtert auf VP9-Videozeilen,
   Sprache en auf passende Tonspuren; alles auf (egal)/(beste) zeigt alle
   Videozeilen.
3. **Formattabelle** (ID, Typ, Auflösung, FPS, Container, Codecs, kbit/s,
   Größe, Sprache/Hinweis) ist nach der Vorauswahl gefiltert. „Container“ nennt die
   fertige Datei, nicht die Quelle auf dem Server. Spaltenkopf
   anklicken = sortieren (Zahlen, Datum, Dauer, Größe numerisch; nochmal =
   umgekehrt). Ist eine Zeile angeklickt, lädt der grüne Haupt-Knopf (oder ein
   Doppelklick) diese Zeile statt der Vorauswahl; die Zeile links neben dem Knopf
   sagt immer, was geladen wird. Eine Änderung der Vorauswahl hebt das auf. Video-Zeilen werden dabei automatisch mit der
   gewählten Tonspur zusammengeführt (z. B. `-f 230+140-drc`), Tonzeilen im
   Nur-Ton-Modus exakt als ID (`-f 139-1`).
4. **Kanal-/Playlist-URL**: Videoliste mit Datum, Dauer, ID (sortierbar).
   Oben Zeitraum wählen: per **Schnellwahl** (z. B. „Jahr 2025“, gilt sofort) oder
   „Von“/„Bis“ eintippen und Enter. Im Kalender genügt es, Jahr oder Monat umzustellen.
   **Zeitraum übernehmen** ist blau, solange eine Änderung noch aussteht.
   **Titel erscheinen auf Deutsch** (YouTube-Titelsprache `de`; die Auswahl
   „Sprache“ in der Vorauswahl ist dagegen die Tonspur). Bei aktivem
   Datumsfilter lädt die App die Kanal-Liste **seitenweise** (neueste zuerst,
   48 Videos pro Seite) und prüft die Upload-Daten **parallel**. Sie stoppt,
   sobald ein voller 6er-Stapel komplett älter als „Von“ ist – die nächsten
   Seiten werden dann gar nicht mehr geladen (ein oben angepinntes altes Video
   bricht die Prüfung nicht mehr ab). Fortschritt z. B.
   „Prüfe Upload-Daten … 48 Videos, bis 23.10.2026“ (ohne fiktive Gesamtzahl),
   „Abbrechen“ stoppt sofort. Ergebnis: alle Videos des Zeitraums, ohne die
   restliche Kanalliste zu laden.
   - **Warmstart:** Kanal-Liste (`~/.cache/ytformate/channels.json`, 10 min
     frisch) und Upload-Daten (`~/.cache/ytformate/dates.json`) werden
     zwischengespeichert – der zweite Lauf ist praktisch sofort fertig.
   - **Früherer Zeitraum** („Von“ vor dem zuletzt geladenen Zeitraum): Die App
     blättert in der Liste weiter, statt von vorn zu beginnen.
   - **Filter abgewählt + „Zeitraum übernehmen“** lädt die vollständige
     Videoliste (ohne Datumsfilter).
5. **Alle Videos in einem Rutsch**: Sobald die Liste da ist, gilt die Vorauswahl für
   alle Videos; der grüne Knopf heißt dann **Alle N Videos herunterladen**.
   - Die Auflösung ist eine Obergrenze („bis 720p“), Codec und Ton sind Wünsche. Hat
     ein Video die Fassung nicht, nimmt yt-dlp die nächstbeste. Technisch ist das eine
     Sortierung statt fester IDs, z. B.
     `-f bestvideo+bestaudio/best -S lang,res:720,fps,vcodec:vp9,acodec:opus`.
   - Die Gesamtgröße schätzt die App grob aus bis zu sechs Videos (Größe je Sekunde mal
     Spieldauer). Das läuft im Hintergrund; herunterladen geht sofort. Sind Videos markiert,
     gilt die Größe nur für diese. Die Tabelle zeigt danach nur Fassungen, die in der
     Stichprobe vorkommen; fehlt die gewünschte, steht darüber, was stattdessen geladen wird.
   - Mehrere Zeilen markieren = nur diese; ein Video anklicken = dessen genaue Formate;
     **Markierung aufheben** führt zurück zu allen.
6. **Fortschritt**: Tabelle „Downloads“ mit einem Balken + Status pro Video
   (wartet / Tempo und Restzeit / führt zusammen … / fertig / Fehler /
   abgebrochen; bei „Fehler“ steht der Grund im Tooltip) und darunter der
   **Gesamt**-Balken über alle Videos. „Abbrechen“ in einer
   Zeile bricht nur dieses Video ab, „Alle Downloads abbrechen“ die ganze Liste.
   **Während eines Downloads kann weiter geladen und heruntergeladen werden** –
   neue Downloads reihen sich hinten ein.

## Fenster aufteilen

Untereinander in voller Breite: Videoliste (nur bei Kanal/Playlist), Formate und die Reiter
**Downloads** und **Protokoll**. Beschriftungen und Felder brechen bei wenig Platz in die nächste Zeile um (`FlowLayout`).

Zwischen den Bereichen liegen Griffe mit Punkten (Mauszeiger wird zum Doppelpfeil).
Ziehen ändert die Größen; die Aufteilung wird gespeichert. In der
Tabelle „Downloads“ sind auch Breite und Reihenfolge der Spalten mit der Maus änderbar.

## Untertitel

Knopf **Untertitel** in der Vorauswahl-Zeile (nach dem Laden eines Videos): zeigt
die Sprachen, die das Video wirklich hat – vom Kanal, automatisch erzeugt oder
automatisch übersetzt – mit Suchfeld und beliebig vielen Häkchen. Die Auswahl
gilt auch für weitere Videos und den nächsten Start.

- **ins Video einbetten** (Vorgabe): umschaltbar im VLC unter „Untertitel →
  Untertitelspur“. Bei MKV/WebM schaltet VLC die erste Sprache gleich ein, bei MP4
  nicht. **VLC braucht zum Anzeigen das Paket `vlc-plugin-freetype`**
  (Manjaro/Arch: `sudo pacman -S vlc-plugin-freetype`); ohne es sind die Spuren
  wählbar, aber es erscheint kein Text. Fehlt es, warnt die App im Hauptfenster und
  im Untertitel-Fenster.
- **als eigene Datei daneben**: `Titel [ID].de.vtt` usw.
- YouTube begrenzt die Untertitel-Abrufe („429 Too Many Requests“), vor allem bei
  übersetzten. Das Video wird dann trotzdem geladen; der Status meldet „Untertitel von
  YouTube abgelehnt“. Zwischen den Sprachen wartet yt-dlp deshalb 5 Sekunden.
- Bei „nur Audio“ gibt es keine Untertitel.

## Zielordner und Cookies

Zielordner oben wählbar (Standard `~/Downloads`). „Cookies verwenden“ lässt yt-dlp Cookies mitbenutzen (gegen
„Sign in to confirm“-Blockaden); welche, steht in den Einstellungen.

Der Knopf **Hilfe** (F1) erklärt alle Funktionen kurz in der App; die Texte stehen in
`hilfe.py`.

## Einstellungen (Knopf „Einstellungen…“ oder Strg+,)

- **Allgemein:** Link automatisch laden (an) · YouTube-Link aus der
  Zwischenablage übernehmen · Einzelvideo sofort herunterladen · Vorauswahl
  merken (an) · voreingestellte Auflösung (360p) · Titelsprache der Listen · nach dem Download
  benachrichtigen
- **Download:** Dateiname (Vorlagen oder eigene yt-dlp-Vorlage) · Unterordner je
  Kanal · Video als MP4/MKV · Nur-Audio als MP3/M4A/Opus · Metadaten und
  Titelbild einbetten · Untertitel · Geschwindigkeitsgrenze · weitere
  yt-dlp-Optionen
- **Cookies & yt-dlp:** Cookies aus Datei (Standard `~/Tartube/cookies.txt`) oder
  direkt aus dem Browser · yt-dlp-Version anzeigen und aktualisieren

Gespeichert in `~/.config/pg/ytformate.conf`.

Der Datumsfilter fragt Upload-Daten nur bei YouTube ab. Bei Listen anderer Seiten
wird gefiltert, soweit die Seite selbst ein Datum liefert.

Log/Protokoll unten zeigt den yt-dlp-Aufruf, den Fortschritt und Fehler.

## Technik

- PyQt6 (System: `python-pyqt6`), yt-dlp (`~/.local/bin/yt-dlp`),
  ffmpeg (`/usr/bin/ffmpeg`) für das Zusammenführen von Video+Audio.
- Sortierung über `QTableWidgetItem`-Unterklasse `SortItem` mit eigenem
  Sortierschlüssel; Zeile→Video-Zuordnung über `UserRole`-Index, damit sie
  auch nach dem Umsortieren stimmt.
- Upload-Daten werden pro Video parallel geholt: direkter YouTube-Abruf
  (player-Endpunkt, `microformat.playerMicroformatRenderer.uploadDate`, 6
  Threads; liefert auch Daten für Members-only-Videos) mit yt-dlp-Fallback
  (`--print "%(id)s|||%(upload_date)s"`, je 6 Videos). Ergebnis in
  `~/.cache/ytformate/dates.json`.
- Kanal-Liste: `--flat-playlist --extractor-args "youtube:lang=de"
  --playlist-items a-b -J` seitenweise (48), parallel dazu die Datums-Prüfung;
  Kanal-Cache in `~/.cache/ytformate/channels.json`.
- Qt läuft über X11/XWayland (`QT_QPA_PLATFORM=xcb`), unter Wayland also über
  XWayland; `QT_QPA_PLATFORM=wayland` lässt sich beim Start vorgeben.
- Alle yt-dlp-Aufrufe laufen über `start_ytdlp()` in einer eigenen Prozessgruppe;
  „Abbrechen“ beendet damit auch ein laufendes ffmpeg. Den Download-Aufruf baut
  `build_download_args()` aus den Einstellungen.
- Neue Einstellung: Eintrag in `OPTION_DEFAULTS` + gleichnamiges Feld in
  `SettingsDialog`; Laden und Speichern geht dann von selbst.
- Tests:
  - `python3 test_einstellungen.py` (ohne Netz, ca. 20 s: Einstellungen,
    Auto-Laden, Warteschlange, Abbrechen, Shorts, andere Seiten)
  - `QT_QPA_PLATFORM=offscreen python3 test_offscreen.py` (Drag&Drop,
    URL-Normalisierung, Sortierung, Vorauswahl-Planer, GUI-Menüs, „Alle Videos“,
    echter 2-Video-Batch-Download, echter Video+Audio-Merge-Download,
    Datums-Stopp inkl. angepinntem Video, Titelsprache/Extractor-Args,
    Kanal-Scan mit Cache/Paging/Abbrechen, Fehlerpfad; 129 Checks)
- Icon: `ytformate.svg` (Fenster, Anwendungsmenü, Schreibtisch).

## Lizenz

[GNU General Public License v3.0](LICENSE) oder neuer. yt-dlp, ffmpeg, deno und PyQt6 sind eigene
Projekte mit eigenen Lizenzen und nicht enthalten.
