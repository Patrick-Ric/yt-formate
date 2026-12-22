#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Offscreen-Test für ytformate.py (ohne sichtbares Fenster, mit etwas Netz).

Aufruf:  QT_QPA_PLATFORM=offscreen python3 test_offscreen.py
Testet: Drag&Drop, URL-Normalisierung (Kanalwurzel -> Videos-Tab), Sortierung,
Vorauswahl (Audioformat/Videoformat/Sprache/Auflösung) + Video+Audio-Plan,
"Alle Videos im Zeitraum laden", echten 2-Video-Batch-Download, echten
Merge-Download (Video+Audio), Datums-Stopp (inkl. angepinntes altes Video),
Fehlerpfad.
"""
import glob
import json
import os
import shutil
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ytformate as yf  # noqa: E402
from PyQt6.QtCore import QDate, QMimeData, Qt, QUrl  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

QApplication.setOrganizationName("pg_test")
QApplication.setApplicationName("ytformate_test")
app = QApplication(sys.argv)
yf.OPTION_DEFAULTS["start_height"] = 0   # diese Tests erwarten „(beste)“ als Vorgabe
yf.QSettings().clear()   # gemerkte Vorauswahl/Optionen früherer Testläufe verwerfen

fails = []


def check(cond, label):
    print(("OK   " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)


def wait(cond, timeout):
    t = time.time()
    while time.time() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def mime(urls=None, text=None, html_text=None, image=False):
    md = QMimeData()
    if urls:
        md.setUrls([QUrl(u) for u in urls])
    if text:
        md.setText(text)
    if html_text:
        md.setHtml(html_text)
    if image:
        md.setData("image/png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    return md


WATCH = "https://www.youtube.com/watch?v=JFTtyx2XEhY"

w = yf.MainWin()
w.show()
msgs = []
yf.QMessageBox.warning = staticmethod(lambda *a, **k: msgs.append(str(a[1:3])))
yf.QMessageBox.critical = staticmethod(lambda *a, **k: msgs.append(str(a[1:3])))
app.processEvents()

# ---------------------------------------------------------------- 1. Drag & Drop
print("\n== Drag & Drop")
thumb = "https://i.ytimg.com/vi/JFTtyx2XEhY/hqdefault.jpg?sqp=abc&rs=xyz"
check(yf.url_from_mimedata(mime(urls=[thumb]))[0] == WATCH, "Thumbnail-URL -> Watch-URL")
check(yf.url_from_mimedata(mime(text=WATCH))[0] == WATCH, "Text-URL übernommen")
check(yf.url_from_mimedata(mime(urls=["https://youtu.be/JFTtyx2XEhY"]))[0] == WATCH, "youtu.be-Kurzlink -> Watch-URL")
check(yf.url_from_mimedata(mime(html_text='<a href="%s"><img src="%s"></a>' % (WATCH, thumb)))[0] == WATCH, "HTML-Anker -> Watch-URL")
u_img, note_img = yf.url_from_mimedata(mime(image=True))
check(u_img is None and "Bild" in note_img, "nur Bilddaten -> sauber abgelehnt")
check(yf.url_from_mimedata(mime(text="kein link"))[0] is None, "Text ohne URL -> None")

calls = []
orig_load = w.on_load_clicked
w.on_load_clicked = lambda: calls.append(w.url_edit.text())
w._handle_drop_mime(mime(urls=[thumb]))
check(w.url_edit.text() == WATCH and calls == [WATCH], "Drop setzt URL-Feld und startet Laden")
w._handle_drop_mime(mime(image=True))
check(len(calls) == 1 and "Kein Link erkannt" in w.status_label.text(), "Drop ohne Link: Hinweis, kein Laden")
w.on_load_clicked = orig_load

# ---------------------------------------------------------------- 2. URL-Normalisierung
print("\n== Kanalwurzel-URLs")
cases = [
    ("https://www.youtube.com/@beispielkanal", "https://www.youtube.com/@beispielkanal/videos"),
    ("https://www.youtube.com/@beispielkanal/", "https://www.youtube.com/@beispielkanal/videos"),
    ("https://www.youtube.com/@beispielkanal?si=abc", "https://www.youtube.com/@beispielkanal/videos"),
    ("https://www.youtube.com/channel/UCOCahKBCEUuzDJawM7yN1dg", "https://www.youtube.com/channel/UCOCahKBCEUuzDJawM7yN1dg/videos"),
    ("https://www.youtube.com/c/name", "https://www.youtube.com/c/name/videos"),
    ("https://www.youtube.com/user/name", "https://www.youtube.com/user/name/videos"),
    ("https://www.youtube.com/@beispielkanal/videos", "https://www.youtube.com/@beispielkanal/videos"),
    ("https://www.youtube.com/@beispielkanal/shorts", "https://www.youtube.com/@beispielkanal/shorts"),
    (WATCH, WATCH),
    ("https://www.youtube.com/playlist?list=PL123", "https://www.youtube.com/playlist?list=PL123"),
]
for src, exp in cases:
    got = yf.normalize_channel_url(src)
    check(got == exp, f"normalize: {src} -> {got}")
root_data = {"_type": "playlist", "entries": [
    {"_type": "playlist", "title": "Beispielkanal - Shorts", "webpage_url": "https://www.youtube.com/@beispielkanal/shorts"},
    {"_type": "playlist", "title": "Beispielkanal - Videos", "webpage_url": "https://www.youtube.com/@beispielkanal/videos"},
]}
check(yf.MainWin._nested_playlist_target(root_data) == "https://www.youtube.com/@beispielkanal/videos",
      "Playlist-Liste (Kanalwurzel) -> Videos-Tab gewählt")
check(yf.MainWin._nested_playlist_target({"_type": "playlist", "entries": [{"id": "abc", "_type": "url", "title": "Video"}]}) is None,
      "normale Videoliste -> kein Auflösen nötig")

# ---------------------------------------------------------------- 3. Sortieren Kanaltabelle
print("\n== Sortierung Kanaltabelle")
entries = [
    {"id": "AAA", "url": "uA", "title": "Zebra", "duration": 60, "upload_date": "20261216"},
    {"id": "BBB", "url": "uB", "title": "alpha", "duration": 600, "upload_date": "20261214"},
    {"id": "CCC", "url": "uC", "title": "Charlie", "duration": 120, "upload_date": "20261215"},
]
w.entries = entries
w.date_filter_chk.setChecked(False)
w._populate_video_table(entries)
app.processEvents()
ids_now = lambda: [w.video_table.item(r, 3).text() for r in range(w.video_table.rowCount())]
check(ids_now() == ["AAA", "BBB", "CCC"], "Anfangsreihenfolge bleibt erhalten")
w.video_table.sortItems(1, Qt.SortOrder.AscendingOrder)
check(ids_now() == ["BBB", "CCC", "AAA"], "Sortierung Datum aufsteigend")
check([w._entry_for_row(r)["id"] for r in range(3)] == ids_now(), "Zeile->Eintrag passt nach Sortierung")
w.video_table.sortItems(2, Qt.SortOrder.AscendingOrder)
check(ids_now() == ["AAA", "CCC", "BBB"], "Sortierung Dauer numerisch (1:00 < 2:00 < 10:00)")
w.video_table.sortItems(2, Qt.SortOrder.DescendingOrder)
check(ids_now() == ["BBB", "CCC", "AAA"], "Sortierung Dauer absteigend")
w.video_table.sortItems(0, Qt.SortOrder.AscendingOrder)
check(ids_now() == ["BBB", "CCC", "AAA"], "Sortierung Titel alphabetisch (alpha < Charlie < Zebra)")

# ---------------------------------------------------------------- 4. Formate + Planer
print("\n== Formate/Vorauswahl (synthetische Daten)")
fake_formats = [
    {"format_id": "sb0", "ext": "mhtml", "format_note": "storyboard", "vcodec": "none", "acodec": "none"},
    {"format_id": "233-0", "ext": "mp4", "format_note": "[en] dubbed", "vcodec": "none", "acodec": "none"},
    {"format_id": "139-1", "ext": "m4a", "resolution": "audio only", "vcodec": "none", "acodec": "mp4a.40.5",
     "filesize": 5969980, "abr": 48.8, "format_note": "German (DE) original (default), low", "language": "de-DE"},
    {"format_id": "140-1", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "filesize_approx": 20_000_000,
     "abr": 129.5, "format_note": "German (DE) original (default), medium", "language": "de-DE"},
    {"format_id": "140-0", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "filesize_approx": 19_000_000,
     "abr": 129.5, "format_note": "English (US), medium", "language": "en-US"},
    {"format_id": "251-1", "ext": "webm", "vcodec": "none", "acodec": "opus", "filesize_approx": 13_000_000,
     "abr": 113.0, "format_note": "German (DE) original (default), medium", "language": "de-DE"},
    {"format_id": "251-0", "ext": "webm", "vcodec": "none", "acodec": "opus", "filesize_approx": 14_000_000,
     "abr": 118.8, "format_note": "English (US), medium", "language": "en-US"},
    {"format_id": "247", "ext": "webm", "width": 1280, "height": 720, "fps": 30, "vcodec": "vp9",
     "acodec": "none", "tbr": 1200, "filesize_approx": 40_000_000},
    {"format_id": "137", "ext": "mp4", "width": 1920, "height": 1080, "fps": 30, "vcodec": "avc1.640028",
     "acodec": "none", "tbr": 3000, "filesize": 100_000_000},
    {"format_id": "134", "ext": "mp4", "width": 640, "height": 360, "fps": 30, "vcodec": "avc1.4d401e",
     "acodec": "none", "tbr": 800, "filesize_approx": 6_000_000},
    {"format_id": "18", "ext": "mp4", "width": 640, "height": 360, "fps": 30, "vcodec": "avc1.42001e",
     "acodec": "mp4a.40.2", "tbr": 500, "filesize_approx": 5_000_000},
]
fake_info = {"title": "Fake", "channel": "Test", "upload_date": "20261213", "duration": 100,
             "webpage_url": WATCH, "formats": fake_formats}

# Planer direkt
pl = lambda *a: yf.build_download_plan(fake_formats, *a)
p = pl("opus", "avc", "de", "best")
check(p.get("selector") == "137+251-1" and p.get("kind") == "video+audio", f"Plan opus/mp4/de/best: {p.get('selector')}")
check("Zusammenführung .mkv" in p.get("preview", ""), f"Plan-Vorschau .mkv: {p.get('preview')}")
p = pl("aac", "avc", "de", "best")
check(p.get("selector") == "137+140-1" and ".mp4" in p.get("preview", ""), f"Plan aac/mp4/de/best: {p.get('selector')} ({p.get('preview')})")
p = pl("opus", "avc", "de", "640x360")
check(p.get("selector") == "134+251-1", f"Plan 640x360 -> Video 134: {p.get('selector')}")
p = pl("aac", "avc", "de", "640x360")
check(p.get("selector") == "134+140-1", f"Plan 640x360 aac -> 134+140-1: {p.get('selector')}")
p = pl("opus", "vp9", "en", "best")
check(p.get("selector") == "247+251-0" and p.get("kind") == "video+audio" and ".webm" in p.get("preview", ""),
      f"Plan opus/webm/en/best: {p.get('selector')} ({p.get('preview')})")
p = pl("opus", "vp9", "en", "audio")
check(p.get("selector") == "251-0" and p.get("kind") == "audio", f"Plan nur Audio opus/en/audio: {p.get('selector')} [{p.get('kind')}]")
p = pl("opus", "avc", "de", "audio")
check(p.get("selector") == "251-1" and "Ergebnis .webm" in p.get("preview", ""), f"Plan nur Audio opus/de: {p.get('selector')} | {p.get('preview')}")
p = pl("", "", "", "best")
check(p.get("selector") == "137+140-1", f"Plan egal/egal/egal/best: {p.get('selector')}")
p = pl("mp3", "avc", "de", "best")
check(bool(p.get("error")), f"Nicht vorhandenes Audioformat -> Fehler: {p.get('error')}")
p = pl("opus", "avc", "de", "4000x3000")
check(bool(p.get("error")), f"Nicht vorhandene Auflösung -> Fehler: {p.get('error')}")

# GUI: Tabelle füllen, Vorauswahl-Menüs + Filter (Video+Audio), sortieren
w._show_formats(fake_info, WATCH)
app.processEvents()
fids = lambda: [w.fmt_table.item(r, 0).text() for r in range(w.fmt_table.rowCount())]
typs = lambda: [w.fmt_table.item(r, 1).text() for r in range(w.fmt_table.rowCount())]

def set_presets(audio, video, lang, res):
    for cb, val in ((w.cmb_audio, audio), (w.cmb_codec, video), (w.cmb_lang, lang), (w.cmb_res, res)):
        idx = cb.findData(val)
        cb.setCurrentIndex(idx if idx >= 0 else 0)
    app.processEvents()

# Video+Audio-Modus: nur Videozeilen, IMMER als "Video+Audio", Tonspur automatisch ergänzt
check(fids() == ["137", "134", "18"], f"Standard (AAC/mp4/de/beste): nur Videozeilen: {fids()}")
check(typs() == ["Video+Audio"] * 3, f"Alle Zeilen Typ 'Video+Audio' (kein 'nur Video'): {typs()}")
check(all(t != "nur Audio" for t in typs()), "Keine 'nur Audio'-Zeile im Video+Audio-Modus")
check(w.fmt_table.item(fids().index("137"), 6).text() == "+ 140-1 AAC (m4a)",
      f"Automatisch ergänzte Tonspur in Audio-Codec-Spalte: {w.fmt_table.item(fids().index('137'), 6).text()!r}")
check("3 von 11 Formaten" in w.hint_label.text() and "Video+Audio" in w.hint_label.text(),
      f"Hinweis zeigt Filter + Video+Audio: {w.hint_label.text()[:80]!r}")

audio_items = [w.cmb_audio.itemText(i).split(' – ')[0] for i in range(w.cmb_audio.count())]
video_items = [w.cmb_codec.itemText(i) for i in range(w.cmb_codec.count())]
lang_items = [w.cmb_lang.itemText(i) for i in range(w.cmb_lang.count())]
res_items = [w.cmb_res.itemText(i) for i in range(w.cmb_res.count())]
print("   Audio:", audio_items, "| Video:", video_items, "| Sprache:", lang_items, "| Auflösung:", res_items)
check(audio_items == ["(egal)", "AAC (m4a)", "Opus"], "Audio-Menü: (egal), AAC (m4a), Opus")
check(video_items == ["automatisch (effizientester)", "VP9 (am effizientesten)", "H.264 (läuft überall)"], "Codec-Menü mit Effizienz-Hinweis")
check(lang_items == ["(egal)", "de", "en"], "Sprache-Menü: (egal), de, en")
check(res_items == ["(beste)", "1920x1080", "1280x720", "640x360", "kein Video (nur Audio)"], "Auflösung-Menü: beste, 1920x1080, 1280x720, 640x360, kein Video")
check(w.cmb_audio.currentData() == "aac" and w.cmb_codec.currentData() == "avc"
      and w.cmb_lang.currentData() == "de" and w.cmb_res.currentData() == "best",
      f"Standard-Vorauswahl: {w.cmb_audio.currentData()}/{w.cmb_codec.currentData()}/{w.cmb_lang.currentData()}/{w.cmb_res.currentData()}")
check(w._plan and w._plan["selector"] == "137+140-1" and ".mp4" in w.plan_label.text(), f"Plan nach Laden: {w._plan and w._plan['selector']} | {w.plan_label.text()}")
check(w.btn_plan.isEnabled() and w.btn_plan.text() == "Video+Audio herunterladen", f"Knopf 'Video+Audio herunterladen' aktiv: {w.btn_plan.text()!r}")

w.cmb_audio.setCurrentIndex(w.cmb_audio.findData("opus"))
app.processEvents()
check(w._plan and w._plan["selector"] == "137+251-1" and ".mkv" in w.plan_label.text(), f"Wechsel Opus -> 137+251-1/.mkv: {w._plan and w._plan['selector']}")
check(fids() == ["137", "134", "18"] and w.fmt_table.item(0, 6).text() == "+ 251-1 Opus",
      f"Opus: Videozeilen zeigen ergänzte Tonspur: {w.fmt_table.item(0, 6).text()!r}, Zeilen {fids()}")
w.cmb_res.setCurrentIndex(w.cmb_res.findData("640x360"))
app.processEvents()
check(w._plan and w._plan["selector"] == "134+251-1" and "640x360" in w.plan_label.text(), f"Auflösung 640x360 -> 134+251-1: {w._plan and w._plan['selector']}")
check(fids() == ["134", "18"], f"640x360: nur 640x360-Videozeilen, KEINE 'nur Audio'-Zeilen: {fids()}")
w.cmb_audio.setCurrentIndex(w.cmb_audio.findData("aac"))
app.processEvents()
check(fids() == ["134", "18"] and w.fmt_table.item(0, 6).text() == "+ 140-1 AAC (m4a)", f"640x360+AAC: Zeilen {fids()}, Ton {w.fmt_table.item(0, 6).text()!r}")
check(w._plan and w._plan["selector"] == "134+140-1" and ".mp4" in w.plan_label.text(), f"640x360 + AAC -> 134+140-1/.mp4: {w._plan and w._plan['selector']}")
w.cmb_codec.setCurrentIndex(w.cmb_codec.findData("vp9"))
app.processEvents()
check(fids() == ["134", "18"] and w._plan["selector"] == "134+140-1" and "VP9 gibt es in 640x360 nicht" in w.plan_label.text(),
      f"VP9 fehlt in 640x360: anderer Codec mit Hinweis: {fids()} | {w.plan_label.text()!r}")
w.cmb_res.setCurrentIndex(w.cmb_res.findData("best"))
app.processEvents()
check(fids() == ["247"] and w._plan and w._plan["selector"] == "247+140-1" and ".mkv" in w.plan_label.text(),
      f"Video=webm + beste: nur webm-Videozeile 247, Plan 247+140-1/.mkv: {fids()} / {w._plan and w._plan['selector']}")
w.cmb_audio.setCurrentIndex(w.cmb_audio.findData("opus"))
w.cmb_lang.setCurrentIndex(w.cmb_lang.findData("en"))
app.processEvents()
check(fids() == ["247"] and w.fmt_table.item(0, 6).text() == "+ 251-0 Opus"
      and w._plan and w._plan["selector"] == "247+251-0" and ".webm" in w.plan_label.text(),
      f"webm + Opus + en -> nur Videozeile 247 mit Ton 251-0, Plan 247+251-0/.webm: {fids()} / {w.fmt_table.item(0, 6).text()!r} / {w._plan and w._plan['selector']}")
w.cmb_res.setCurrentIndex(w.cmb_res.findData("audio"))
app.processEvents()
check(fids() == ["251-0"] and typs() == ["nur Audio"], f"'kein Video (nur Audio)': nur Tonzeilen: {fids()} {typs()}")
check(w._plan and w._plan["selector"] == "251-0" and w._plan["kind"] == "audio" and w.btn_plan.text() == "Audio herunterladen",
      f"'kein Video (nur Audio)' -> 251-0, Knopf 'Audio herunterladen': {w._plan and w._plan['selector']} / {w.btn_plan.text()!r}")
set_presets("", "", "", "audio")
check(fids() == ["139-1", "140-1", "140-0", "251-1", "251-0"] and all(t == "nur Audio" for t in typs()),
      f"Nur-Ton-Modus (alles egal): alle Tonzeilen: {fids()}")

# Video+Audio-Modus alles egal/beste -> alle Videozeilen (keine Tonzeilen, keine Storyboards)
set_presets("", "", "", "best")
check(fids() == ["247", "137", "134", "18"], f"(egal)/(beste): alle Videozeilen in yt-dlp-Reihenfolge: {fids()}")
check(all(t == "Video+Audio" for t in typs()), f"(egal)/(beste): alle als Video+Audio: {typs()}")
check("4 von 11 Formaten" in w.hint_label.text(), f"Hinweis 4/11: {w.hint_label.text()[:40]!r}")
w.fmt_table.sortItems(8, Qt.SortOrder.AscendingOrder)
sizes = [float(w.fmt_table.item(r, 8).text()) for r in range(w.fmt_table.rowCount()) if w.fmt_table.item(r, 8).text()]
check(sizes == sorted(sizes) and len(sizes) == 4, f"Größe numerisch aufsteigend ({len(sizes)} Werte) {sizes}")
w.fmt_table.sortItems(2, Qt.SortOrder.AscendingOrder)
res_rows = [(w.fmt_table.item(r, 0).text(), w.fmt_table.item(r, 2).text()) for r in range(w.fmt_table.rowCount())]
vid_rows = [fid for fid, res in res_rows if res in ("640x360", "1920x1080", "1280x720")]
check(set(vid_rows[:2]) == {"18", "134"} and vid_rows[2:] == ["247", "137"], f"Auflösung numerisch: {vid_rows}")
w.fmt_table.sortItems(0, Qt.SortOrder.AscendingOrder)
check(fids() == ["18", "134", "137", "247"], f"ID natürlich sortiert: {fids()}")
w.fmt_table.selectRow(fids().index("137"))
app.processEvents()
check(w.selected_format_id() == "137", "Zeile 137 ausgewählt")
sel137 = w._selected_row_selector()
check(sel137 == ("137+140-1", None), f"Zeile 137 (Video-only) wird als Video+Audio geladen: {sel137}")
captured = {}
orig_start = w._start_download
w._start_download = lambda jobs, fid: captured.update(jobs=jobs, fid=fid)
w.on_download_clicked()
check(captured.get("fid") == "137+140-1" and len(captured.get("jobs", [])) == 1, "Herunterladen-Knopf nutzt Kombi 137+140-1")
w._start_download = orig_start

# Filter + Sortierung: Sortierspalte bleibt beim Vorauswahl-Wechsel erhalten
w.fmt_table.sortItems(8, Qt.SortOrder.DescendingOrder)
w.cmb_audio.setCurrentIndex(w.cmb_audio.findData("aac"))
w.cmb_codec.setCurrentIndex(w.cmb_codec.findData("avc"))
w.cmb_lang.setCurrentIndex(w.cmb_lang.findData("de"))
w.cmb_res.setCurrentIndex(w.cmb_res.findData("640x360"))
app.processEvents()
check(fids() == ["134", "18"], f"Filter 640x360/AAC/de: {fids()} (Größe absteigend, Sortierung bleibt)")
check(w._plan and w._plan["selector"] == "134+140-1", f"Plan 640x360/AAC/de: {w._plan and w._plan['selector']}")
# zurück auf opus/mp4/de/best
set_presets("opus", "avc", "de", "best")
check(w._plan and w._plan["selector"] == "137+251-1", f"Zurück auf opus/mp4/de/best: {w._plan and w._plan['selector']}")
captured = {}
orig_start = w._start_download
w._start_download = lambda jobs, fid, sort="", label="": captured.update(jobs=jobs, fid=fid, sort=sort)
w.on_all_clicked()
w.on_plan_download_clicked()
check(w._bulk and captured.get("sort") == "lang,res,fps,vcodec:h264,acodec:opus" and len(captured.get("jobs", [])) == 3
      and captured["fid"] == "bestvideo+bestaudio[language^=de]/bestvideo+bestaudio/best",
      f"Haupt-Knopf lädt alle 3 Videos mit derselben Auswahl: {captured.get('fid')} | {captured.get('sort')}")
w._start_download = orig_start
w._show_formats(fake_info, WATCH)

# Echter Klick auf Video+Audio-Knopf (nur Verdrahtung, ohne Download)
captured.clear()
w._start_download = lambda jobs, fid: captured.update(jobs=jobs, fid=fid)
w.on_plan_download_clicked()
check(captured.get("fid") == "137+251-1" and len(captured.get("jobs", [])) == 1, "Vorauswahl-Knopf nutzt exakte Kombi '137+251-1'")
w._start_download = orig_start

# ---------------------------------------------------------------- 5. Echte Formate laden
print("\n== Kanalvideo anklicken -> Formate automatisch")
w._populate_video_table([{"id": "JFTtyx2XEhY", "url": WATCH, "title": "Midlife", "duration": 979, "upload_date": ""}])
w.video_table.selectRow(0)
check(w._sel_timer.isActive(), "Auswahl startet Timer")
ok = wait(lambda: not w._bulk and w.fmt_table.rowCount() > 0 and not w.busy_loading(), 45)
app.processEvents()
check(ok and w.fmt_table.rowCount() > 0, f"Formate automatisch geladen ({w.fmt_table.rowCount()} Zeilen, Vorauswahl-Filter aktiv)")
check(w._plan is not None and "+" in (w._plan or {}).get("selector", ""), f"Vorauswahl-Plan bei echten Formaten: {w._plan and w._plan.get('selector')} | {w.plan_label.text()}")
check(all(t == "Video+Audio" for t in typs()), f"Echte Video-Ansicht: alle Zeilen 'Video+Audio' ({set(typs())})")
w.fmt_table.selectRow(0)
app.processEvents()
rsel = w._selected_row_selector()
check(rsel[0] and "+" in rsel[0] and rsel[1] is None, f"Zeilen-Klick auf Videozeile ergibt Video+Audio-Ausdruck: {rsel}")
# Nur-Ton-Modus zeigt 139-1 (Tonzeile)
set_presets("aac", "mp4", "de", "audio")
check("139-1" in fids() and all(t == "nur Audio" for t in typs()), f"Nur-Ton-Modus (AAC/de): Tonzeilen inkl. 139-1 ({len(fids())} Zeilen)")
w.fmt_table.selectRow(fids().index("139-1"))
app.processEvents()
check(w.selected_format_id() == "139-1" and w._selected_row_selector() == ("139-1", None), "139-1 in echter Liste wählbar (nur Audio)")

# ---------------------------------------------------------------- 6. Echter Batch-Download
print("\n== Echter 2-Video-Batch-Download mit Fortschrittsbalken")
DEST = "/tmp/ytformate_test2"
shutil.rmtree(DEST, ignore_errors=True)
w.dest_edit.setText(DEST)
jobs = [
    ("https://www.youtube.com/watch?v=ecZfkjcfCZY", "Video eins"),
    ("https://www.youtube.com/watch?v=yVpfGpFnZyY", "Video zwei"),
]
w._start_download(jobs, "139-1")
app.processEvents()
check(w.dl_table.rowCount() == 2, "2 Zeilen in der Download-Tabelle")
check(w.dl_table.cellWidget(0, 2) is not None and w.dl_table.cellWidget(1, 2) is not None, "Balken pro Video vorhanden")
ok = wait(lambda: not w.busy_downloading(), 90)
for _ in range(30):
    app.processEvents()
    time.sleep(0.02)
check(ok, "Batch-Download abgeschlossen")
files = sorted(glob.glob(os.path.join(DEST, "*.m4a")))
check(len(files) == 2, f"2 Dateien geladen: {[os.path.basename(f) for f in files]}")
vals = [w.dl_table.cellWidget(r, 2).value() for r in range(2)]
stats = [w.dl_table.item(r, 3).text() for r in range(2)]
check(vals == [100, 100], f"Einzelbalken beide 100%: {vals}")
check(stats == ["fertig", "fertig"], f"Status beide 'fertig': {stats}")
check(w.overall_bar.value() == 100, f"Gesamtbalken 100%: {w.overall_bar.value()}")
check("Fertig: 2 Download(s) erfolgreich" in w.status_label.text(), f"Status: {w.status_label.text()!r}")
check(w.btn_load.isEnabled(), "Laden-Button wieder frei")

# ---------------------------------------------------------------- 7. Echter Merge-Download
print("\n== Echter Video+Audio-Merge-Download")
DEST_M = "/tmp/ytformate_test_merge"
shutil.rmtree(DEST_M, ignore_errors=True)
w.dest_edit.setText(DEST_M)
w._start_download([(WATCH, "Merge-Test")], "160+139-1")
ok = wait(lambda: not w.busy_downloading(), 90)
for _ in range(30):
    app.processEvents()
    time.sleep(0.02)
check(ok, "Merge-Download abgeschlossen")
mfiles = glob.glob(os.path.join(DEST_M, "*.mp4"))
check(len(mfiles) == 1 and os.path.getsize(mfiles[0]) > 5_000_000, f"Zusammengeführte .mp4-Datei vorhanden: {[os.path.basename(f) for f in mfiles]}")
check(w.dl_table.item(0, 3).text() == "fertig" and w.overall_bar.value() == 100, "Merge: Status fertig, Gesamt 100%")
check("Fertig: 1 Download(s) erfolgreich" in w.status_label.text(), f"Merge-Status: {w.status_label.text()!r}")

# ---------------------------------------------------------------- 8. Datums-Stopp (Cache)
print("\n== Datums-Stopp (inkl. angepinntes altes Video)")
cache = yf.load_date_cache()
new_ids = ["ecZfkjcfCZY", "yVpfGpFnZyY", "eC3RZhUZ8EU", "QY96NocjcDo"]  # 16.12., 15.12., 14.12., 17.11.
old_ids = ["PdIxPilbbgw"]  # 14.11. (< 17.11.)
if all(cache.get(i) for i in new_ids + old_ids):
    def run_scan(ids):
        entries = [{"id": i, "url": "x", "title": i, "duration": 1} for i in ids]
        dw = yf.DateScanWorker(entries, "20261117", "20261217", None, True)
        res = {}
        hints = []
        dw.progress.connect(lambda c, h: hints.append(h))
        dw.done.connect(lambda *a: res.setdefault("done", a))
        dw.start()
        wait(lambda: "done" in res, 10)
        app.processEvents()
        res["hints"] = hints
        return res.get("done"), hints

    # Angepinntes altes Video oben + neue Videos: darf NICHT sofort stoppen
    seq = [old_ids[0], new_ids[0], new_ids[1], new_ids[2], new_ids[3], old_ids[0],
           old_ids[0], old_ids[0], old_ids[0], old_ids[0], old_ids[0], old_ids[0]]
    d, hints = run_scan(seq)
    if d:
        results, unknown, abg, early, checked, total = d
        print(f"   Pinned-Fall: {len(results)} Treffer, early={early}, geprüft {checked}/{total}")
        check(early and checked == 12, "Angepinntes altes Video stoppt nicht zu früh (12/12 geprüft)")
        check(len(results) == 4 and all("20261117" <= e["upload_date"] <= "20261217" for e in results),
              f"Pinned-Fall: 4 Treffer im Zeitraum ({[e['upload_date'] for e in results]})")
        check(hints and all("Videos, bis " in h and "/" not in h for h in hints),
              f"Fortschritt ohne fiktive Gesamtzahl, mit ältestem Datum: {hints[:2]}")
    else:
        check(False, "DateScan done-Signal erhalten")
else:
    print("   SKIP: Cache-Daten fehlen")

# ---------------------------------------------------------------- 8b. Titelsprache + Kanal-Scan (offline)
print("\n== Titelsprache + schneller Kanal-Scan (offline)")
check(yf.youtube_lang_args("https://www.youtube.com/@x/videos") == ["--extractor-args", "youtube:lang=de"],
      "youtube_lang_args: YouTube -> youtube:lang=de")
check(yf.youtube_lang_args("https://vimeo.com/123") == [], "youtube_lang_args: andere Seite -> keine Extractor-Args")
flat = {"_type": "playlist", "title": "T", "entries": [
    {"_type": "playlist", "title": "Unterliste", "webpage_url": "https://www.youtube.com/@x/shorts"},
    {"id": "AAAAAAAAAAA", "url": "https://www.youtube.com/watch?v=AAAAAAAAAAA", "title": "Deutscher Titel", "duration": 12},
]}
es = yf.entries_from_flat_playlist(flat)
check(len(es) == 1 and es[0]["title"] == "Deutscher Titel" and es[0]["upload_date"] == "" and es[0]["duration"] == 12,
      f"entries_from_flat_playlist filtert Unterlisten, baut Einträge: {es}")
check(yf._upload_date_from_microformat({"microformat": {"playerMicroformatRenderer": {"uploadDate": "2026-12-15T22:36:03-08:00"}}}) == "20261216",
      "uploadDate mit Zeitzone -08:00 -> UTC 20261216")
check(yf._upload_date_from_microformat({"microformat": {"playerMicroformatRenderer": {"uploadDate": "2026-12-16T00:30:00+01:00"}}}) == "20261215",
      "uploadDate mit Zeitzone +01:00 -> UTC 20261215")
check(yf._upload_date_from_microformat({}) == "", "uploadDate fehlt -> leer")
cookie_tmp = "/tmp/ytformate_test_cookies.txt"
with open(cookie_tmp, "w") as fh:
    fh.write("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tabc123\n.example.org\tTRUE\t/\tTRUE\t0\tOTHER\tx\n")
check(yf._cookie_header(cookie_tmp) == "SID=abc123", f"Cookie-Header nur YouTube: {yf._cookie_header(cookie_tmp)!r}")
check(yf._cookie_header("/nonexistent") == "", "fehlende Cookie-Datei -> leerer Header")
chunk_cache = {"A": "20261210", "B": "20261211", "C": "20260101", "D": "20261212"}
old_chunk = [{"id": "A"}, {"id": "B"}, {"id": "C"}]
check(yf._chunk_is_old(old_chunk, chunk_cache, "20261212") is True, "_chunk_is_old: alle bekannt und älter -> True")
check(yf._chunk_is_old(old_chunk, chunk_cache, "20261211") is False, "_chunk_is_old: eines gleich 'von' -> False")
check(yf._chunk_is_old([{"id": "D"}, {"id": "X"}, {"id": "Y"}], chunk_cache, "20261212") is False,
      "_chunk_is_old: neues Video im Stapel -> False")
check(yf._chunk_is_old([{"id": "X"}, {"id": "Y"}], chunk_cache, "20261212") is False,
      "_chunk_is_old: ganz ohne bekannte Daten -> False")

# ChannelScanWorker warm (Kanal-Liste + Daten aus Cache, kein Netz)
chan_tmp = "/tmp/ytformate_test_channels.json"
date_tmp = "/tmp/ytformate_test_dates.json"
orig_ch, orig_dt = yf.CHANNEL_CACHE_FILE, yf.CACHE_FILE
try:
    yf.CHANNEL_CACHE_FILE, yf.CACHE_FILE = chan_tmp, date_tmp
    test_url = "https://www.youtube.com/@test/videos"
    test_ids = [f"V{i:010d}" for i in range(1, 15)]
    test_entries = [{"id": i, "url": f"https://www.youtube.com/watch?v={i}", "title": f"Titel {i}",
                     "duration": 60, "upload_date": ""} for i in test_ids]
    test_dates = {test_ids[0]: "20261216", test_ids[1]: "20261215", test_ids[2]: "20261214",
                  test_ids[3]: "20261213", test_ids[4]: "20261212", test_ids[5]: "20260101",  # angepinnt alt
                  test_ids[6]: "20261001", test_ids[7]: "20261002", test_ids[8]: "20261003",
                  test_ids[9]: "20261004", test_ids[10]: "20261005", test_ids[11]: "20261006",
                  test_ids[12]: "20261007", test_ids[13]: "20261008"}
    with open(chan_tmp, "w") as fh:
        json.dump({test_url: {"ts": time.time(), "title": "Testkanal - Videos",
                              "entries": test_entries, "complete": True, "total": 0}}, fh)
    with open(date_tmp, "w") as fh:
        json.dump(test_dates, fh)
    cw_res = {}
    cw_hints = []
    cw = yf.ChannelScanWorker(test_url, "20261101", "20261217", None, True)
    cw.progress.connect(lambda c, h: cw_hints.append(h))
    cw.done.connect(lambda *a: cw_res.setdefault("done", a))
    cw.fail.connect(lambda m: cw_res.setdefault("fail", m))
    cw.start()
    wait(lambda: "done" in cw_res or "fail" in cw_res, 10)
    app.processEvents()
    d = cw_res.get("done")
    check(d is not None, f"ChannelScanWorker done (kein Fehler): {cw_res.get('fail')}")
    if d:
        results, unknown, abg, early, checked, total, entries_all, title = d
        check(len(entries_all) == 14 and title == "Testkanal - Videos", f"ChannelScanWorker: Liste+Titel aus Cache ({len(entries_all)}, {title!r})")
        check(early and checked == 12 and abg is False, f"ChannelScanWorker: Stopp nach vollem alten Stapel (checked={checked}, early={early})")
        check(len(results) == 5 and [e["upload_date"] for e in results] == ["20261216", "20261215", "20261214", "20261213", "20261212"],
              f"ChannelScanWorker: 5 Treffer (angepinntes altes Video nicht dabei): {[e['upload_date'] for e in results]}")
        check(cw_hints and all("/" not in h for h in cw_hints) and any("Videos, bis " in h for h in cw_hints),
              f"ChannelScanWorker: Fortschritt ohne Gesamtzahl: {cw_hints[:2]}")

    # GUI-Warmlauf über MainWin (Kanalwurzel -> /videos, Zeitraumfilter an)
    w2 = yf.MainWin()
    w2.show()
    w2.url_edit.setText("https://www.youtube.com/@test")
    w2.von_edit.setDate(QDate(2026, 11, 1))
    w2.bis_edit.setDate(QDate(2026, 12, 17))
    w2.date_filter_chk.setChecked(True)
    w2.on_load_clicked()
    ok = wait(lambda: not w2.busy_loading() and "im Zeitraum" in w2.status_label.text(), 10)
    app.processEvents()
    check(ok and w2.video_table.rowCount() == 5, f"GUI-Warmlauf: 5 Zeilen im Zeitraum ({w2.status_label.text()!r})")
    check(len(w2.entries) == 14 and w2.entries_partial and w2.scan_von == "20261101",
          f"GUI-Warmlauf: Liste teilweise (14 geladen), scan_von={w2.scan_von}")
    check(w2.video_table.item(0, 0).text() == "Titel V0000000001", f"GUI-Warmlauf: Titel in Tabelle: {w2.video_table.item(0, 0).text()!r}")
    # Früherer Zeitraum -> Liste wird weitergeblättert (ChannelScanWorker, kein DateScanWorker)
    w2.von_edit.setDate(QDate(2026, 9, 1))
    started = []
    orig_scan = w2._start_channel_scan
    w2._start_channel_scan = lambda u: (started.append(u), orig_scan(u))
    w2.on_apply_range()
    ok = wait(lambda: not w2.busy_loading() and w2.video_table.rowCount() == 13, 10)
    app.processEvents()
    check(bool(started) and ok and w2.video_table.rowCount() == 13,
          f"Früherer Zeitraum: weitergeblättert, 13 Treffer ({w2.video_table.rowCount()}, {w2.status_label.text()!r})")
    w2._start_channel_scan = orig_scan
    # Filter abgewählt bei teilweiser Liste -> vollständige Liste über InfoWorker
    calls_info = []
    w2._start_info = lambda url, mode, flat=True: calls_info.append((url, mode, flat))
    w2.entries_partial = True   # Liste nur für Zeitraum geladen (z. B. nach frühem Stopp)
    w2.date_filter_chk.setChecked(False)
    w2.on_apply_range()
    check(calls_info == [("https://www.youtube.com/@test/videos", "url", True)],
          f"Filter aus bei teilweiser Liste -> komplette Liste wird geladen: {calls_info}")
    w2.close()
finally:
    yf.CHANNEL_CACHE_FILE, yf.CACHE_FILE = orig_ch, orig_dt
    for p in (chan_tmp, date_tmp, cookie_tmp):
        try:
            os.remove(p)
        except OSError:
            pass

# ---------------------------------------------------------------- 9. Fehlerpfad
print("\n== Fehlerpfad")
w.url_edit.setText("https://www.youtube.com/watch?v=AAAAAAAAAAA")
w.channel_group.setVisible(False)
w.on_load_clicked()
ok = wait(lambda: not w.busy_loading() and "Fehler" in w.status_label.text(), 40)
check(ok, "Fehlerpfad: Status 'Fehler…' und Worker frei")
check(len(msgs) >= 1, "Fehlerpfad: Hinweis-Dialog ausgelöst (gepatcht)")
check(w.btn_load.isEnabled(), "Laden-Button nach Fehler wieder aktiv")

print("\nERGEBNIS:", "ALLES OK" if not fails else f"FEHLER: {fails}")
w.close()
sys.exit(1 if fails else 0)
