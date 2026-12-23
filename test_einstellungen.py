#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Tests ohne Netz: Einstellungen, automatisches Laden, Download-Warteschlange, Fehlerfälle.

Aufruf:  python3 test_einstellungen.py
Statt yt-dlp läuft ein kleines Ersatzprogramm, das dessen Ausgaben nachahmt.
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="ytformate_test_")
os.environ["XDG_CONFIG_HOME"] = TMP     # eigene Einstellungen, nicht die des Nutzers

# Optional: Pfad einer anderen Fassung als Argument (zum Vergleichen)
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ytformate.py")
loader = importlib.machinery.SourceFileLoader("ytformate", SRC)
yf = importlib.util.module_from_spec(importlib.util.spec_from_loader("ytformate", loader))
loader.exec_module(yf)
from PyQt6.QtCore import QItemSelectionModel, QMimeData, QSettings, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

FAKE = os.path.join(TMP, "yt-dlp")
CALLS = os.path.join(TMP, "calls.log")
SLEEP = f"77.{os.getpid()}"     # eindeutig, um den Unterprozess wiederzufinden
with open(FAKE, "w", encoding="utf-8") as fh:
    fh.write(f"#!{sys.executable}\nCALLS = {CALLS!r}\nSLEEP = {SLEEP!r}\n" + r'''
import json, subprocess, sys, time
a = sys.argv[1:]
with open(CALLS, "a") as fh:
    fh.write(json.dumps(a) + "\n")
url = a[-1]
def fmt(i, ext, v, ac, w=None, h=None):
    return {"format_id": i, "ext": ext, "vcodec": v, "acodec": ac, "width": w, "height": h, "tbr": 100}
if a == ["--version"]:
    print("2026.12.12")
elif "-j" in a:
    for u in a[a.index("--") + 1:]:
        time.sleep(0.1)
        if "PRIVAT" in u:
            continue
        big = "GROSS" in u
        mib = 1 << 20
        fs = [{**fmt("140", "m4a", "none", "mp4a.40.2"), "filesize": 2 * mib}, {**fmt("251", "webm", "none", "opus"), "filesize": mib},
              {**fmt("134", "mp4", "avc1", "none", 640, 360), "filesize": 9 * mib}, {**fmt("243", "webm", "vp9", "none", 640, 360), "filesize": 7 * mib}]
        if big:
            fs += [{**fmt("137", "mp4", "avc1", "none", 1920, 1080), "filesize": 50 * mib}, {**fmt("248", "webm", "vp9", "none", 1920, 1080), "filesize": 40 * mib}]
        print(json.dumps({"id": u[-11:], "original_url": u, "formats": fs}), flush=True)
elif "-J" in a:
    time.sleep(0.3)
    if "fehler" in url:
        print("ERROR: kaputt", file=sys.stderr); sys.exit(1)
    if "/shorts" in url and "@" in url or "liste" in url:
        yt = "@" in url
        base = "https://www.youtube.com/shorts/SHORT00000" if yt else "https://example.org/v/"
        print(json.dumps({"_type": "playlist", "title": "Liste", "entries": [
            {"id": f"SHORT00000{i}", "url": f"{base}{i}", "title": f"Kurz {i}",
             **({} if yt else {"upload_date": f"2026120{i}"})} for i in range(1, 4)]}))
    elif "direkt" in url:
        print(json.dumps({"id": "d", "title": "Direkt", "webpage_url": url, "formats": [
            {"format_id": "mp4", "ext": "mp4", "vcodec": None, "acodec": None}]}))
    else:
        vid = url[-11:]
        print(json.dumps({"id": vid, "title": "Video " + vid,
            "webpage_url": "https://www.youtube.com/watch?v=" + vid,
            "formats": [fmt("140", "m4a", "none", "mp4a.40.2"), fmt("251", "webm", "none", "opus"),
                        fmt("134", "mp4", "avc1", "none", 640, 360), fmt("137", "mp4", "avc1", "none", 1920, 1080),
                        fmt("313", "mp4", "av01", "none", 3840, 2160)]}))
else:
    print(f"[info] x: Downloading 1 format(s): {a[a.index('-f') + 1]}", flush=True)
    if "HAENGT" in url:
        subprocess.Popen(["sleep", SLEEP]); time.sleep(60)
    if "KAPUTT" in url:
        sys.stdout.buffer.write(b"\xff\xfe kein UTF-8\n"); sys.stdout.flush()
        print("ERROR: Video nicht da"); sys.exit(1)
    if "SUBS" in url:
        print("[info] x: Downloading subtitles: en, de", flush=True)
        print("WARNING: Unable to download video subtitles for 'en': HTTP Error 429", flush=True)
    for part in ("f137.mp4", "f140.m4a"):
        print(f"[download] Destination: /x/{part}", flush=True)
        for p in (10, 60, 100):
            print(f"[download]  {p}.0% of 10MiB at 2.00MiB/s ETA 00:03", flush=True)
            time.sleep(0.08)
    print("[Merger] Merging formats into x.mp4", flush=True)
    time.sleep(0.1)
''')
os.chmod(FAKE, os.stat(FAKE).st_mode | stat.S_IXUSR)
yf.YTDLP = FAKE
yf.COOKIES_DEFAULT = os.path.join(TMP, "keine.txt")
yf.CACHE_FILE = os.path.join(TMP, "dates.json")
yf.CHANNEL_CACHE_FILE = os.path.join(TMP, "channels.json")
yf._innertube_upload_date = lambda vid, ck="": "20261201"

QApplication.setOrganizationName("pg_test")
QApplication.setApplicationName("ytformate_opt")
app = QApplication(sys.argv[:1])
msgs = []
for name in ("warning", "critical", "information"):
    setattr(yf.QMessageBox, name, staticmethod(lambda *a, **k: msgs.append(a[1:3])))
fails = []


def check(cond, label):
    print(("OK   " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)


def wait(cond, timeout=8):
    t = time.time()
    while time.time() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def section(title, func):
    print("\n== " + title)
    try:
        func()
    except Exception as exc:    # alte Fassung: fehlende Funktionen
        check(False, f"{title}: {type(exc).__name__}: {exc}")


def calls():
    if not os.path.exists(CALLS):
        return []
    with open(CALLS) as fh:
        return [json.loads(ln) for ln in fh]


def sleepers():
    return subprocess.run(["pgrep", "-f", "sleep " + SLEEP], capture_output=True).returncode == 0


W = "https://www.youtube.com/watch?v="


def fresh(**opts):
    s = QSettings()
    s.clear()
    if hasattr(yf, "save_options"):
        yf.save_options(s, {**yf.OPTION_DEFAULTS, **opts})
    win = yf.MainWin()
    win.show()
    win.dest_edit.setText(os.path.join(TMP, "ziel"))
    win.von_edit.setDate(yf.QDate(2026, 12, 2))
    app.processEvents()
    return win


# ------------------------------------------------------------- frühere Fehler
def t_shorts():
    w = fresh()
    w.date_filter_chk.setChecked(False)
    w.url_edit.setText("https://www.youtube.com/@kanal/shorts")
    w.on_load_clicked()
    wait(lambda: w.video_table.rowCount() == 3 and not w.busy_loading())
    w.video_table.selectRow(0)
    check(wait(lambda: w.fmt_table.rowCount() > 0, 3), "Short in der Kanalliste anklicken zeigt Formate")
    w.video_table.selectRow(1)
    QTest.qWait(350)
    w.video_table.selectRow(2)      # umentscheiden, während Video 2 noch lädt
    check(wait(lambda: "SHORT000003" in w.info_label.text() and w.fmt_table.rowCount() > 0, 3),
          f"Schneller Wechsel: Formate gehören zum markierten Video ({w.info_label.text()!r})")
    w.close()


def t_other_sites():
    w = fresh()
    w.url_edit.setText("https://example.org/direkt.mp4")
    w.on_load_clicked()
    wait(lambda: not w.busy_loading())
    check(w.fmt_table.rowCount() == 1 and bool(w._plan) and w._plan["selector"] == "mp4",
          "Einzelvideo einer anderen Seite trotz aktivem Datumsfilter ladbar")
    w.url_edit.setText("https://example.org/liste")
    w.on_load_clicked()
    wait(lambda: not w.busy_loading() and w.video_table.rowCount())
    check(w.video_table.rowCount() == 2, f"Liste einer anderen Seite nach Datum gefiltert ({w.status_label.text()!r})")
    w.close()


def t_channel_cache():
    url = "https://www.youtube.com/@kanal/videos"
    ts = time.time() - 300
    ent = [{"id": f"V{i:010d}", "url": "x", "title": "t", "duration": 1} for i in range(3)]
    yf.save_channel_cache({url: {"ts": ts, "entries": ent, "complete": True},
                           "alt": {"ts": 5, "entries": []}})
    cw = yf.ChannelScanWorker(url, "20261101", "20261231", None)
    cw.run()
    c = yf.load_channel_cache()
    check(abs(c[url]["ts"] - ts) < 1, "Kanal-Cache läuft ab, auch wenn er zwischendurch benutzt wird")
    check("alt" not in c, "Abgelaufene Kanal-Listen werden entfernt")


def t_abort():
    w = fresh()
    w._start_download([(W + "HAENGT00000", "hängt")], "137+140")
    check(wait(sleepers, 4), "Unterprozess läuft")
    w.on_stop_download()
    check(wait(lambda: not w.busy_downloading(), 4), "Abbrechen beendet den Download sofort")
    check(not sleepers(), "Abbrechen beendet auch Unterprozesse (ffmpeg)")
    subprocess.run(["pkill", "-f", "sleep " + SLEEP])
    wait(lambda: not w.busy_downloading(), 4)
    check(w.dl_table.item(0, 3).text() == "abgebrochen", "Status 'abgebrochen'")
    check(not w.btn_stop_dl.isEnabled() and w.dl_table.cellWidget(0, 4) is None, "Danach keine aktiven Abbrechen-Knöpfe")

    # Einzelne Videos: ein wartendes und das laufende; der Rest läuft durch
    st = lambda: [w.dl_table.item(r, 3).text() for r in range(w.dl_table.rowCount())]
    jobs = [(W + v, v) for v in ("HAENGT00000", "AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC")]
    w._start_download(jobs, "137+140")
    check(wait(sleepers, 4) and w.btn_stop_dl.isEnabled() and w.btn_stop_dl.isVisible(), "Liste läuft, Knopf für alle ist aktiv")
    w.dl_table.cellWidget(2, 4).click()
    check(st()[2] == "abgebrochen" and w.busy_downloading() and sleepers(), f"Wartendes Video abgebrochen, laufendes nicht: {st()}")
    w.dl_table.cellWidget(0, 4).click()
    check(wait(lambda: not w.busy_downloading(), 6), "Laufendes Video abgebrochen, Liste läuft weiter bis zum Ende")
    app.processEvents()
    check(st() == ["abgebrochen", "fertig", "abgebrochen", "fertig"], f"Status: {st()}")
    check(not sleepers() and not any(BBB in c for c in map(str, calls()) for BBB in ("BBBBBBBBBBB",)), "Abgebrochenes Video wurde nie gestartet")
    check(w.tabs.tabText(0) == "Downloads (2 von 4 fertig, 2 abgebrochen)" and "2 Download(s) erfolgreich" in w.status_label.text(), f"{w.tabs.tabText(0)} | {w.status_label.text()}")
    check(w.overall_bar.value() == 100, "Gesamtbalken am Ende voll")
    # Ganze Liste
    w._start_download(jobs, "137+140")
    wait(sleepers, 4)
    w.btn_stop_dl.click()
    check(wait(lambda: not w.busy_downloading(), 4), "Ganze Liste mit einem Klick abgebrochen")
    app.processEvents()
    check(st() == ["abgebrochen"] * 4 and not sleepers(), f"Alle abgebrochen: {st()}")
    w._start_download(jobs[:1], "137+140")
    wait(sleepers, 4)
    w.dl_table.cellWidget(0, 4).click()
    wait(lambda: not w.busy_downloading(), 4)
    app.processEvents()
    check(w.status_label.text() == "Download abgebrochen.", f"Einziges Video abgebrochen: {w.status_label.text()}")
    w.close()


# ------------------------------------------------------------- Neues
def t_autoload():
    f = yf.is_complete_url
    for url, exp in [
        (W + "abc", False), (W + "ABCDEFGHIJK", True), ("youtu.be/ABCDEFGHIJK", True),
        ("www.youtube.com/@kanal", True), ("https://www.youtube.com/", False), ("https://www.youtube.com/@k", False),
        ("https://www.youtube.com/results?search_query=x", False), ("hallo welt", False),
        ("https://vimeo.com/123", True), ("https://vimeo.com", False), ("https://youtu.be/", False),
        ("--exec foo", False), ("https://www.youtube.com/playlist?list=PL1234567890", True),
    ]:
        check(f(url) is exp, f"vollständig={exp}: {url}")
    check(yf._normalize_drop_url("https://a.de/x?a=1&section=2&amp;b=3") == "https://a.de/x?a=1&section=2&b=3",
          "Parameter wie &section= bleiben unverändert")
    w = fresh()
    app.clipboard().setText(W + "AAAAAAAAAAA")
    w.url_edit.setFocus()
    w.url_edit.paste()
    check(wait(lambda: w.fmt_table.rowCount() > 0, 3), "Einfügen lädt ohne Klick auf 'Laden'")
    n = len(calls())
    w.url_edit.selectAll()
    w.url_edit.paste()
    QTest.qWait(500)
    check(len(calls()) == n, "Derselbe Link wird nicht doppelt geladen")
    # neuer Link, während noch geladen wird
    for v in ("BBBBBBBBBBB", "CCCCCCCCCCC"):
        app.clipboard().setText(W + v)
        w.url_edit.selectAll()
        w.url_edit.paste()
        QTest.qWait(250)
    check(wait(lambda: "CCCCCCCCCCC" in w.info_label.text(), 4), "Link während des Ladens wird danach geladen")
    # Tippen: erst nach Pause
    w.url_edit.clear()
    n = len(calls())
    QTest.keyClicks(w.url_edit, W + "DDDDDDDDDDD")
    QTest.qWait(500)
    check(len(calls()) == n, "Beim Tippen wird nicht vorschnell geladen")
    check(wait(lambda: "DDDDDDDDDDD" in w.info_label.text(), 4), "Getippter Link lädt nach kurzer Pause")
    msgs.clear()
    app.clipboard().setText("https://example.org/fehler")
    w.url_edit.selectAll()
    w.url_edit.paste()
    wait(lambda: "konnte nicht" in w.status_label.text(), 4)
    check(not msgs and "konnte nicht" in w.status_label.text(), "Auto-Laden meldet Fehler ohne Fenster")
    w.close()
    w = fresh(auto_load=False)
    n = len(calls())
    app.clipboard().setText(W + "EEEEEEEEEEE")
    w.url_edit.paste()
    QTest.qWait(600)
    check(len(calls()) == n, "Ausgeschaltet: Einfügen lädt nicht")
    w.close()
    w = fresh(clipboard_watch=True)
    w.activateWindow()
    w._last_clip = ""
    w._check_clipboard()
    check(wait(lambda: "EEEEEEEEEEE" in w.info_label.text(), 4), "Zwischenablage: YouTube-Link übernommen")
    app.clipboard().setText("https://bank.example.org/geheim")
    n = len(calls())
    w._check_clipboard()
    QTest.qWait(300)
    check(len(calls()) == n, "Zwischenablage: andere Adressen werden nicht angefasst")
    w.close()


def t_queue():
    w = fresh(auto_download=True)
    w.url_edit.setText(W + "AAAAAAAAAAA")
    w.on_load_clicked()
    check(wait(w.busy_downloading, 3), "Sofort-Download startet nach dem Laden")
    seen = []
    w.download_worker.item_progress.connect(lambda nr, p: seen.append((nr, p)))
    w._start_download([(W + "KAPUTT00000", "kaputt")], "137+140")
    w._start_download([(W + "KAPUTT00000", "kaputt")], "137+140")
    check(w.dl_table.rowCount() == 2, "Zweiter Download reiht sich ein, doppelter nicht")
    check(w.btn_load.isEnabled(), "Laden bleibt während des Downloads möglich")
    wait(lambda: not w.busy_downloading())
    app.processEvents()
    st = [w.dl_table.item(r, 3).text() for r in range(2)]
    check(st == ["fertig", "Fehler"], f"Status je Zeile: {st}")
    check("nicht da" in w.dl_table.item(1, 3).toolTip(), "Fehlergrund als Tooltip")
    p1 = [p for nr, p in seen if nr == 1]
    check(p1 == sorted(p1) and p1 and p1[-1] == 100, f"Balken springt bei Video+Ton nicht zurück: {p1}")
    log = w.log_view.toPlainText()
    check(" 60.0%" not in log and "100.0%" in log, "Protokoll ohne Prozent-Flut")
    w._start_download([(W + "AAAAAAAAAAA", "neu")], "137+140")
    check(wait(lambda: w.dl_table.rowCount() == 1 and w.dl_table.item(0, 3).text() == "fertig"),
          "Nach dem Ende startet eine neue Liste")
    w.close()


def t_args():
    o = dict(yf.OPTION_DEFAULTS)
    b = lambda audio=False, **k: yf.build_download_args("U", "S", "/z/100%(id)s", None, {**o, **k}, audio)
    a = b()
    check(a[-2:] == ["--", "U"] and a[a.index("-P") + 1] == "/z/100%(id)s", "Zielordner mit % bleibt unverändert")
    check("--merge-output-format" in b(merge_container="mkv"), "Container MKV")
    check("webm/mkv" in b(merge_container="webm") and "webm/mkv" not in b(merge_container="webm", embed_thumbnail=True),
          "Container WebM mit Ausweg MKV")
    check("-x" not in b(audio_convert="mp3") and "mp3" in b(True, audio_convert="mp3"), "MP3 nur bei Nur-Audio")
    check("-x" in b(True, embed_thumbnail=True), "Titelbild bei Nur-Audio: umpacken")
    check("--embed-subs" in b(subs_mode="embed") and "--embed-subs" not in b(True, subs_mode="embed"), "Untertitel nur bei Video")
    a = b(rate_limit=2.5, extra_args="--sponsorblock-remove 'sponsor'", channel_subdir=True, filename_template="%(title)s")
    check("2.5M" in a and "sponsor" in a and a[a.index("-o") + 1].endswith("/%(title)s.%(ext)s"), "Tempo, Zusatzoptionen, Unterordner")
    check(yf.cookie_args("browser:firefox") == ["--cookies-from-browser", "firefox"], "Browser-Cookies")


def t_dialog():
    w = fresh()
    d = yf.SettingsDialog(w.opts, w)
    check(d.options() == yf.OPTION_DEFAULTS, "Dialog zeigt und liefert Standardwerte")
    other = {k: (not v if isinstance(v, bool) else v) for k, v in yf.OPTION_DEFAULTS.items()}
    other.update(start_height=1080, title_lang="", filename_template="%(id)s.%(ext)s", merge_container="mkv",
                 audio_convert="mp3", subs_mode="embed", subs_langs="de", rate_limit=1.5, extra_args="--no-mtime",
                 cookies_source="browser", cookies_file="/x", cookies_browser="chromium")
    d.set_options(other)
    check(d.options() == other, "Alle Felder lassen sich setzen und auslesen")
    check(wait(lambda: "2026.12.12" in d.version_label.text(), 4), "yt-dlp-Version wird angezeigt")
    yf.save_options(QSettings(), d.options())
    QSettings().sync()
    check(yf.load_options(QSettings(QSettings().fileName(), QSettings.Format.IniFormat)) == other,
          "Einstellungen überstehen Speichern und Neuladen")
    d.extra_args.setText("--x 'offen")
    msgs.clear()
    d.accept()
    check(len(msgs) == 1 and d.result() == 0, "Offenes Anführungszeichen wird abgelehnt")
    d.reject()
    w.close()


def t_presets():
    w = fresh(start_height=1080, merge_container="mkv")
    w.url_edit.setText(W + "AAAAAAAAAAA")
    w.on_load_clicked()
    wait(lambda: not w.busy_loading())
    check(w.cmb_res.currentData() == "1920x1080", f"Voreinstellung 1080p: {w.cmb_res.currentData()}")
    check(".mkv" in w.plan_label.text(), "Vorschau nennt den eingestellten Dateityp")
    w.cmb_audio.setCurrentIndex(w.cmb_audio.findData("opus"))
    check(w._prefs["audio"] == "opus" and w._prefs["res"] is None, "Nur das geänderte Menü gilt als Wahl")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("640x360"))
    w.close()
    w = yf.MainWin()
    check(w._prefs["audio"] == "opus" and w._prefs["res"] == "640x360",
          "Vorauswahl samt Auflösung nach Neustart erhalten")
    fmts = [{"format_id": "1", "ext": "mp4", "vcodec": "a", "acodec": "none", "width": a, "height": b}
            for a, b in ((3840, 2160), (480, 360), (320, 240))]
    w._prefs["res"] = "640x360"
    w._fill_presets(fmts)
    check(w.cmb_res.currentData() == "480x360", f"Fehlende Auflösung: nächstkleinere statt 4K ({w.cmb_res.currentData()})")
    check(yf.fitting_resolution(["1080x1920", "720x1280"], 720) == "720x1280", "Hochkant: kurze Seite zählt")
    w.close()


def t_subs():
    info = {"subtitles": {"en": [{"name": "English"}], "live_chat": [{}]},
            "automatic_captions": {k: [{"name": n}] for k, n in (
                ("de", "German"), ("de-orig", "German (Original)"), ("en", "English"), ("xx", "Xxish"))}}
    subs = yf.available_subtitles(info)
    check(subs == [("en", "Englisch", "manual"), ("de", "Deutsch", "auto"), ("xx", "Xxish", "translated")],
          f"Verfügbare Untertitel eingeordnet: {subs}")
    check(yf.available_subtitles({}) == [] and yf.lang_name("pt-BR") == "Portugiesisch (BR)", "Leere Angaben, Namen")
    w = fresh()
    info.update(title="T", webpage_url=W + "AAAAAAAAAAA", formats=[
        {"format_id": "137", "ext": "mp4", "vcodec": "a", "acodec": "none", "width": 1920, "height": 1080},
        {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a"}])
    w._show_formats(info, W + "AAAAAAAAAAA")
    check(w.btn_subs.isEnabled() and "keine" in w.btn_subs.text(), "Knopf 'Untertitel' nach dem Laden aktiv")

    def choose(self):       # statt des Nutzers: Deutsch und Englisch anhaken, OK
        for it in self._items():
            if it.data(Qt.ItemDataRole.UserRole)[0] in ("de", "en"):
                it.setCheckState(Qt.CheckState.Checked)
        return yf.QDialog.DialogCode.Accepted
    orig = yf.SubtitleDialog.exec
    yf.SubtitleDialog.exec = choose
    w.btn_subs.click()
    yf.SubtitleDialog.exec = orig
    check(w.opts["subs_mode"] == "embed" and set(w.opts["subs_langs"].split(",")) == {"de", "en"},
          f"Auswahl übernommen, Vorgabe einbetten: {w.opts['subs_mode']} {w.opts['subs_langs']}")
    check("Untertitel Englisch, Deutsch" in w.plan_label.text(), f"Plan nennt Untertitel: {w.plan_label.text()!r}")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("audio"))
    check(not w.btn_subs.isEnabled() and "Untertitel" not in w.plan_label.text(), "Nur Audio: keine Untertitel")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("best"))
    d = yf.SubtitleDialog(subs, {**w.opts, "subs_langs": "de,fr"}, w)
    shown = lambda: [it.data(Qt.ItemDataRole.UserRole)[0] for it in d._items() if not it.isHidden()]
    check(shown() == ["fr", "de", "en", "xx"], f"Angehakte zuerst, fehlende bleiben sichtbar: {shown()}")
    d.search.setText("eng")
    check(shown() == ["en"], "Suche filtert")
    d.search.clear()
    d.auto_chk.setChecked(False)
    check(shown() == ["fr", "en"], "Ohne automatische: nur echte")
    d._clear()
    check(d.options() == {"subs_mode": ""}, "Nichts angehakt = keine Untertitel")
    d.reject()
    w._start_download([(W + "SUBS0000000", "x")], "137+140")
    wait(lambda: not w.busy_downloading())
    app.processEvents()
    st = w.dl_table.item(0, 3).text()
    check(st == "fertig, Untertitel von YouTube abgelehnt: en" and "fehlen Untertitel" in w.status_label.text(), f"Abgelehnte Untertitel: Video fertig, Hinweis im Status: {st!r}")
    w.close()


def t_sizes():
    M = 1048576
    f = yf.size_labels
    check(f([("mp4", 137 * M, 1), ("webm", 114 * M, 1)]) == ["mp4 – 137 MiB", "webm – 114 MiB · am sparsamsten"],
          "Kleinstes Format markiert")
    check(f([("mp4", 134 * M, 1), ("webm", 187 * M, 1)])[0].endswith("sparsamsten"), "mp4 markiert, wenn es kleiner ist")
    check("sparsam" not in "".join(f([("mp4", 137 * M, 1), ("webm", 40 * M, 2)])), "Verschiedene Auflösung: keine Markierung")
    check(f([("AAC (m4a)", 0, None), ("Opus", 0, None)])[1] == "Opus · meist sparsamer", "Opus ohne Größen: Hinweis")
    a = {"format_id": "137", "vcodec": "avc1.6", "acodec": "none", "ext": "mp4", "width": 1920, "height": 1080, "fps": 30, "filesize": 9 * M}
    b = {**a, "format_id": "270", "filesize": None, "tbr": 9999}
    check(yf.selector_size("270", [a, b]) == 9 * M, "m3u8-Variante: Größe vom direkten Gegenstück")
    check(yf.selector_size("270", [a, {**b, "format_note": "Premium"}]) == 0, "Premium-Fassung: Größe bleibt unbekannt")


def t_bulk():
    w = fresh(subs_mode="embed", subs_langs="de")
    started = []
    ids = ["GROSS000001", "GROSS000002", "KLEIN000003", "PRIVAT00004"]
    w.entries = [{"id": i, "url": W + i, "title": i, "duration": 60, "upload_date": "20261201"} for i in ids]
    w._show_channel_list(True)
    w._populate_video_table(w.entries)
    check(w._bulk and w.btn_plan.isEnabled() and w.btn_plan.text() == "Alle 4 Videos herunterladen",
          "Liste geladen: ohne weiteren Klick alles herunterladbar")
    res = [w.cmb_res.itemText(i) for i in range(w.cmb_res.count())]
    check(res[0] == "(beste)" and "bis 1080p" in res and res[-1].startswith("kein Video"), f"Auflösung als Obergrenze: {res}")
    check(w.cmb_res.currentText() == "bis 360p" and "Untertitel Deutsch (falls vorhanden)" in w.plan_label.text(), w.plan_label.text())
    real, w._start_download = w._start_download, lambda jobs, sel, sort="", label="": started.append((len(jobs), sel, sort, label))
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("1920x1080"))
    w.cmb_codec.setCurrentIndex(w.cmb_codec.findData("vp9"))
    w.cmb_audio.setCurrentIndex(w.cmb_audio.findData("opus"))
    w.btn_plan.click()
    check(started[-1][:3] == (4, "bestvideo+bestaudio/best", "lang,res:1080,fps,vcodec:vp9,acodec:opus"), f"Auftrag für alle: {started[-1]}")
    a = yf.build_download_args("U", started[-1][1], "/z", None, w.opts, False, started[-1][2])
    check(a[a.index("-S") + 1] == started[-1][2] and "-x" not in a, "Sortierung landet im yt-dlp-Aufruf")
    w.video_table.selectAll()
    check("4 markierte" in w.btn_plan.text() and w.btn_all.isEnabled(), "Markierte Videos zählen")
    w.btn_all.click()
    check(w.btn_plan.text().startswith("Alle 4") and not w.btn_all.isEnabled(), "Auswahl wieder für alle")

    check(wait(lambda: w.format_worker is None), "Stichprobe läuft von selbst und endet")
    check(len(w._scans) == 3 and len(w._sampled) == 4, "Ein nicht lesbares Video stört nicht")
    t = w.plan_label.text()
    # 41 + 41 + 8 MiB in 3 Minuten -> 4 Minuten = 120 MiB
    check("grob geschätzt 120 MiB" in t, t)
    rows = {(w.fmt_table.item(r, 2).text(), w.fmt_table.item(r, 5).text()): float(w.fmt_table.item(r, 8).text().split()[0]) for r in range(w.fmt_table.rowCount())}
    check(abs(rows[("360p", "VP9")] - 32) <= 2 and abs(rows[("360p", "H.264")] - 40) <= 2, f"Größenvergleich: {rows}")
    # Tabelle folgt der Markierung; nicht vorhandene Fassungen werden genannt
    w.video_table.clearSelection()
    w.video_table.selectRow(0)
    w.video_table.selectionModel().select(w.video_table.model().index(1, 0), QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    w._sel_timer.stop()
    r = next(r for r in range(w.fmt_table.rowCount()) if (w.fmt_table.item(r, 2).text(), w.fmt_table.item(r, 5).text()) == ("1080p", "VP9"))
    check(w.fmt_table.item(r, 8).text() == "82 MiB" and "grob geschätzt 82 MiB" in w.plan_label.text(), f"2 markiert: Tabelle {w.fmt_table.item(r, 8).text()} | {w.plan_label.text()}")
    check("2 markierte Videos" in w.info_label.text() and "2 markierte Videos zusammen (Spieldauer 2:00)" in w.hint_label.text(), w.hint_label.text())
    w.btn_all.click()
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("426x240"))
    check("240p mit VP9 gibt es hier nicht" in w.hint_label.text() and ("240p", "VP9") not in rows, f"{w.hint_label.text()} | {sorted(rows)}")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("1920x1080"))
    w._sampled.clear()
    long = [{"id": f"KLEIN{i:06}", "url": f"{W}KLEIN{i:06}", "title": "x", "duration": 60, "upload_date": ""} for i in range(200)]
    keep = w.shown_entries
    w._populate_video_table(long)
    check(wait(lambda: w.format_worker is None) and len(w._sampled) == 6, f"200 Videos: nur 6 angesehen ({len(w._sampled)})")
    w._populate_video_table(keep)
    wait(lambda: w.format_worker is None)
    check("Vorher prüfen ist nicht nötig" in w.info_label.text() and "lädt alle 4 Videos" in w.mark_label.text(), "Erklärung im Fenster")
    r = next(r for r in range(w.fmt_table.rowCount()) if (w.fmt_table.item(r, 2).text(), w.fmt_table.item(r, 5).text()) == ("360p", "H.264"))
    w.fmt_table.selectRow(r)
    wait(lambda: w.cmb_codec.currentData() == "avc", 2)
    check(w._bulk_choice()[:2] == ("640x360", "avc"), f"Zeile übernimmt Auflösung und Codec: {w.plan_label.text()}")
    check(not w.info_label.isHidden() and "▾" in w.guide_link.text(), "Anleitung zuerst ausgeklappt")
    w.guide_link.linkActivated.emit("#")
    check(w.info_label.isHidden() and not w.guide_link.isHidden() and "▸" in w.guide_link.text(), "Anleitung eingeklappt")
    w.fmt_table.itemDoubleClicked.emit(w.fmt_table.item(0, 0))
    check(len(started) == 1, "Doppelklick lädt nicht versehentlich alles")

    w.video_table.selectRow(2)
    check(wait(lambda: not w._bulk and w.current_info and w.fmt_table.rowCount() > 0), "Ein Video angeklickt: dessen Formate")
    check(w.btn_plan.text() == "Video+Audio herunterladen", "Haupt-Knopf lädt dann nur dieses")
    check(not w.info_label.isHidden() and w.guide_link.isHidden(), "Einzelnes Video: Titel sichtbar, kein Anleitungs-Link")
    w.btn_all.click()
    check(w.info_label.isHidden(), "Anleitung bleibt eingeklappt")
    check(w._bulk and w.cmb_codec.currentData() == "avc", "Ein Klick zurück zu allen, Auswahl bleibt")
    w._start_download = real
    w.btn_plan.click()
    check(w.dl_table.rowCount() == 4 and w.dl_table.item(0, 1).text().startswith("bis 360p · H.264"), f"Liste: {w.dl_table.item(0, 1).text()}")
    w.on_stop_download()
    wait(lambda: not w.busy_downloading())
    w.close()
    check(yf.size_class((1920, 804)) == 1080 and yf.size_class((1080, 1920)) == 1080 and yf.size_class((480, 360)) == 360, "Kinoformat, Hochkant, 4:3")


def t_range():
    w = fresh()
    w.entries = [{"id": "A" * 11, "url": W + "A" * 11, "title": "a", "duration": 1, "upload_date": "20261201"}]
    w._show_channel_list(True)
    applied = []
    w.on_apply_range = lambda: applied.append((w.von_edit.date().toString("yyyy-MM-dd"), w.bis_edit.date().toString("yyyy-MM-dd")))
    w._range_applied = (w.von_edit.date(), w.bis_edit.date())
    w._mark_range()
    check(not w.btn_apply_range.styleSheet(), "Unverändert: Knopf normal")
    e = w.von_edit
    e.setDate(yf.QDate(2024, 2, 29))
    e.setFocus()
    app.processEvents()
    QTest.mousePress(e, Qt.MouseButton.LeftButton, pos=e.rect().center().__class__(e.width() - 8, e.height() // 2))
    app.processEvents()
    cal = e.calendarWidget()
    cal.showPreviousYear()
    app.processEvents()
    check(e.date() == yf.QDate(2023, 2, 28), f"Kalender: nur Jahr umgestellt, übernommen: {e.date().toString('dd.MM.yyyy')}")
    pop = cal.window()
    if pop is not w:
        pop.close()
    app.processEvents()
    check(e.date() == yf.QDate(2023, 2, 28), "Bleibt nach dem Schließen des Kalenders")
    check(bool(w.btn_apply_range.styleSheet()), "Geänderter Zeitraum: Knopf hervorgehoben")
    i = w.cmb_range.findText("Jahr 2024")
    w.cmb_range.setCurrentIndex(i)
    w.cmb_range.activated.emit(i)
    check(applied[-1] == ("2024-01-01", "2024-12-31") and w.cmb_range.currentText() == "Jahr 2024", f"Schnellwahl: {applied}")
    w.close()


def t_codec():
    def v(i, codec, ext, h, **k):
        return {"format_id": i, "ext": ext, "vcodec": codec, "acodec": "none", "width": h * 16 // 9, "height": h, **k}
    fm = [v("134", "avc1.4d401e", "mp4", 360, filesize=9 << 20), v("230", "avc1.4d401e", "mp4", 360, tbr=9999),
          v("243", "vp9", "webm", 360, filesize=8 << 20), v("396", "av01.0.01M.08", "mp4", 360, filesize=7 << 20),
          v("605", "vp09.00.21.08", "mp4", 360, tbr=9999), v("401", "av01.0.12M.08", "mp4", 2160, filesize=99 << 20),
          {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 129, "filesize": 2 << 20},
          {"format_id": "251", "ext": "webm", "vcodec": "none", "acodec": "opus", "abr": 116, "filesize": 2 << 20}]
    w = fresh()
    w.settings.setValue("preset/video", "webm")     # Stand vor der Trennung
    w.close()
    w = yf.MainWin()
    check(w._prefs["codec"] == "vp9" and w.settings.value("preset/video") is None, "Alte Wahl webm wird zu VP9")
    w.show()
    w._show_formats({"title": "T", "formats": fm}, W)
    items = [w.cmb_codec.itemText(i) for i in range(w.cmb_codec.count())]
    check(items == ["automatisch (effizientester)", "AV1 (am effizientesten)", "VP9 (effizienter)", "H.264 (läuft überall)"], f"Codec-Menü: {items}")

    def plan(codec, audio, box):
        for cb, val in ((w.cmb_codec, codec), (w.cmb_audio, audio), (w.cmb_container, box)):
            cb.setCurrentIndex(cb.findData(val))
        return w._plan["selector"], w.plan_label.text().split("Zusammenführung ")[1].split(" ")[0]
    got = [plan(*c) for c in (("vp9", "opus", ""), ("vp9", "aac", ""), ("av1", "aac", ""), ("av1", "opus", ""), ("avc", "opus", ""),
                              ("vp9", "opus", "mp4"), ("avc", "aac", "mkv"), ("av1", "opus", "webm"), ("avc", "aac", "webm"), ("", "opus", ""))]
    check(got == [("243+251", ".webm"), ("243+140", ".mkv"), ("396+140", ".mp4"), ("396+251", ".webm"), ("134+251", ".mkv"),
                  ("243+251", ".mp4"), ("134+140", ".mkv"), ("396+251", ".webm"), ("134+140", ".mkv"), ("396+251", ".webm")],
          f"Codec und Container unabhängig wählbar: {got}")
    def column(codec, audio, box):
        plan(codec, audio, box)
        return sorted({(w.fmt_table.item(r, 5).text(), w.fmt_table.item(r, 4).text()) for r in range(w.fmt_table.rowCount())})
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("640x360"))
    alle = ("AV1", "H.264", "VP9")
    for box in ("mp4", "mkv"):
        got = column("", "opus", box)
        check(got == [(c, box) for c in alle], f"Spalte Container zeigt überall {box}: {got}")
    got = column("", "opus", "webm")
    check(got == [("AV1", "webm"), ("H.264", "mkv (webm geht nicht)"), ("VP9", "webm")], f"Spalte Container webm, wo es geht: {got}")
    tips = [w.fmt_table.item(r, 4).toolTip() for r in range(w.fmt_table.rowCount()) if w.fmt_table.item(r, 5).text() == "H.264"]
    check(tips and all("passt nicht in webm" in x for x in tips), "Hinweis, warum es mkv wird")
    both = {"format_id": "18", "ext": "mp4", "vcodec": "avc1.42001E", "acodec": "mp4a.40.2"}
    got = [(w._row_container(both, None)[0], "bleibt mp4" in w._row_container(both, None)[1])]
    w.opts = {**w.opts, "merge_container": "mkv"}
    got.append(w._row_container(both, None)[0])
    check(got == [("mp4", True), "mkv"], f"Fertige Datei vom Server: {got}")
    got = column("", "opus", "")
    check(got == [("AV1", "webm"), ("H.264", "mkv"), ("VP9", "webm")], f"Container automatisch: {got}")
    w.fmt_table.sortItems(4)
    w.fmt_table.selectRow(0)
    fid = w.selected_format_id()
    w.cmb_container.setCurrentIndex(w.cmb_container.findData("mp4"))
    check(w.selected_format_id() == fid and "Zusammenführung .mp4" in w.plan_label.text() and "webm" not in w.plan_label.text(),
          f"Angeklickte Zeile bleibt beim Wechsel: {w.plan_label.text()}")
    w.fmt_table.clearSelection()
    plan("avc", "aac", "webm")
    check("passt nicht in webm" in w.plan_label.text() and "etwa 11 MiB" in w.plan_label.text(), f"Planzeile: {w.plan_label.text()}")
    check(w.fmt_table.rowCount() == 2 and w.fmt_table.item(0, 5).text() == "H.264", "Tabelle filtert nach Codec und nennt ihn beim Namen")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("3840x2160"))
    check(w._plan["selector"] == "401+140" and "H.264 gibt es in 3840x2160 nicht" in w.plan_label.text()
          and w.cmb_codec.currentText() == "H.264 – nicht in 3840x2160", f"Codec fehlt in 4K: {w.plan_label.text()}")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("best"))
    check(w._plan["selector"] == "134+140" and "mit anderem Codec bis 2160p" in w.plan_label.text(), "Hinweis auf höhere Auflösung")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("audio"))
    check(not w.cmb_container.isEnabled(), "Nur Ton: Container gesperrt")
    w.close()
    w = yf.MainWin()
    check(w._prefs["codec"] == "avc" and w.opts["merge_container"] == "webm", "Codec und Container nach Neustart erhalten")
    w.close()


def t_layout():
    w = fresh()
    w.resize(1200, 950)
    w._show_formats({"title": "T", "formats": [
        {"format_id": str(h), "ext": "mp4", "vcodec": "a", "acodec": "none", "width": h * 16 // 9, "height": h}
        for h in (240, 360, 480, 720, 1080, 2160)]}, W)
    check(w.cmb_res.currentData() == "640x360", f"Voreingestellt ist 360p: {w.cmb_res.currentText()}")
    app.processEvents()
    at = lambda cb: cb.mapTo(w.format_group, cb.rect().topLeft())
    pos = [(at(cb).y(), at(cb).x()) for cb in (w.cmb_res, w.cmb_codec, w.cmb_container, w.cmb_audio, w.cmb_lang, w.btn_subs)]
    check([(round(y, -1), x) for y, x in pos] == sorted((round(y, -1), x) for y, x in pos),
          f"Reihenfolge: Auflösung, Codec, Container, Ton, Sprache, Untertitel {pos}")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("best"))
    w._fill_presets(w._formats)
    check(w.cmb_res.currentData() == "best", "Bewusst gewähltes „(beste)“ bleibt")
    h = w.splitter.handle(2)
    check(h.cursor().shape() == Qt.CursorShape.SplitVCursor and h.height() >= 10 and h.isVisible(),
          "Griff sichtbar, Doppelpfeil als Mauszeiger")
    before = w.splitter.sizes()
    c = h.rect().center()
    QTest.mousePress(h, Qt.MouseButton.LeftButton, pos=c)
    QTest.mouseMove(h, c.__class__(c.x(), c.y() - 60))
    QTest.mouseRelease(h, Qt.MouseButton.LeftButton, pos=c)
    after = w.splitter.sizes()
    check(after[1] < before[1] and after[2] > before[2], f"Ziehen verändert die Höhen: {before} -> {after}")
    w._show_channel_list(True)
    app.processEvents()
    def spots():
        app.processEvents()
        a, b, c = ((lambda p, z: (p.x(), p.y(), z.width(), z.height()))(x.mapTo(w, x.rect().topLeft()), x)
                   for x in (w.channel_group, w.format_group, w.tabs))
        return a, b, c
    a, b, c3 = spots()
    check(a[0] == b[0] == c3[0] and a[2] == b[2] > 1150 and a[1] + a[3] <= b[1] and b[1] + b[3] <= c3[1],
          f"Untereinander in voller Breite: Videos, Formate, Downloads {a, b, c3}")
    check(all(w.splitter.handle(i).isVisible() for i in (1, 2)), "Mit Videoliste: beide Griffe sichtbar")
    check(not any(w.fmt_table.isColumnHidden(c) for c in range(10)), "Einzelnes Video: alle Spalten sichtbar")
    for width, height in ((900, 700), (1366, 720), (1920, 1040)):
        w.resize(width, height)
        a, b, c3 = spots()
        low = max(x.mapTo(w.format_group, x.rect().bottomLeft()).y() for x in (w.btn_plan, w.btn_subs, w.cmb_res))
        check((w.width(), w.height()) == (width, height) and b[2] >= width - 20 and low < w.fmt_table.y(),
              f"Passt in {width}x{height}, nichts überlappt: {w.width()}x{w.height()} {a, b, c3}")
    w.resize(1200, 950)
    app.processEvents()
    check([w.tabs.tabText(i) for i in (0, 1)] == ["Downloads", "Protokoll"], "Protokoll als Reiter hinter den Downloads")
    w._show_channel_list(False)
    app.processEvents()
    check(w.channel_group.isHidden() and w.format_group.width() > 1150, "Einzelnes Video: Formate in voller Breite")
    kept = list(w._split_sizes["video"])
    head = w.dl_table.horizontalHeader()
    x, y, old = head.sectionViewportPosition(1) - 1, head.height() // 2, head.sectionSize(0)
    P = c.__class__
    QTest.mouseMove(head.viewport(), P(x, y))
    QTest.mousePress(head.viewport(), Qt.MouseButton.LeftButton, pos=P(x, y))
    QTest.mouseMove(head.viewport(), P(x - 40, y))
    QTest.mouseMove(head.viewport(), P(x - 90, y))
    QTest.mouseRelease(head.viewport(), Qt.MouseButton.LeftButton, pos=P(x - 90, y))
    width = head.sectionSize(0)
    check(width <= old - 80, f"Downloads: Spaltenbreite mit der Maus geändert: {old} -> {width}")
    check(head.length() == head.viewport().width(), "Downloads: Spalten füllen die Breite")
    head.moveSection(3, 1)
    formats = w._formats
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("1920x1080"))
    w.close()
    w = yf.MainWin()
    check(w._split_sizes["video"] == kept, "Aufteilung bleibt nach Neustart")
    head = w.dl_table.horizontalHeader()
    check(head.sectionSize(0) == width and head.visualIndex(3) == 1, "Downloads: Spalten bleiben nach Neustart")
    w._show_formats({"title": "T", "formats": formats}, W)
    check(w.cmb_res.currentData() == "1920x1080", "Geänderte Auflösung bleibt nach Neustart")
    w._show_formats({"title": "T", "formats": formats[:3]}, W)
    w._show_formats({"title": "T", "formats": formats}, W)
    check(w.cmb_res.currentData() == "1920x1080", "Kleineres Video dazwischen ändert die Wahl nicht")
    orig = yf.SettingsDialog
    try:
        class Dlg(orig):
            def exec(self):
                self.start_height.setCurrentIndex(self.start_height.findData(480))
                return yf.QDialog.DialogCode.Accepted
        yf.SettingsDialog = Dlg
        w.on_settings_clicked()
    finally:
        yf.SettingsDialog = orig
    check(w.cmb_res.currentText().endswith("480") and w.settings.value("preset/res") is None,
          f"Neue Voreinstellung wirkt sofort: {w.cmb_res.currentText()}")
    w.close()


def t_windows():
    """Nachgestellt: welche Aufrufe unter Windows entstehen (kein echtes Windows)."""
    from types import SimpleNamespace
    calls, sp = [], yf.subprocess
    fake = SimpleNamespace(**{k: getattr(sp, k) for k in ("PIPE", "DEVNULL", "STDOUT")}, CREATE_NO_WINDOW=0x08000000,
                           Popen=lambda a, **k: calls.append((a, k)), run=lambda a, **k: calls.append((a, k)))
    yf.subprocess, yf.WINDOWS = fake, True
    try:
        yf.start_ytdlp(["yt-dlp.exe", "-j", "URL"])
        yf.kill_ytdlp(SimpleNamespace(pid=42, poll=lambda: None))
    finally:
        yf.subprocess, yf.WINDOWS = sp, False
    check(calls[0][0][:3] == ["yt-dlp.exe", "--encoding", "utf-8"] and "start_new_session" not in calls[0][1]
          and calls[0][1]["creationflags"], f"Start ohne Konsolenfenster, UTF-8: {calls[0][0]}")
    yf.WINDOWS = True
    win = yf.split_args(r'--ffmpeg-location "C:\Meine Tools\bin" -r 2M')
    yf.WINDOWS = False
    check(win == ["--ffmpeg-location", r"C:\Meine Tools\bin", "-r", "2M"], f"Windows-Pfade in Zusatzoptionen: {win}")
    check(yf.split_args("a 'b c' d\\ e #f") == ["a", "b c", "d e", "#f"], "Linux: Anführungszeichen und Leerzeichen wie bisher")
    code = "import sys; sys.frozen=True; sys.executable='/prog/yt-Formate'; sys.path.insert(0, sys.argv[1]); import ytformate as y; print(y.PROGRAM_DIR, y.TOOL_DIRS[0], y.APP_DIR == sys.argv[1])"
    out = subprocess.run([sys.executable, "-B", "-c", code, os.path.dirname(yf.__file__)], capture_output=True, text=True).stdout.split()
    check(out == ["/prog", "/prog/tools", "True"], f"Als fertige EXE: Hilfsprogramme neben der EXE {out}")
    check(calls[1][0] == ["taskkill", "/F", "/T", "/PID", "42"], f"Abbrechen: {calls[1][0]}")
    code = "import sys, os, shutil, subprocess, tempfile, urllib.request, concurrent.futures; sys.platform='win32'; os.environ.pop('QT_QPA_PLATFORM', None); src=open(sys.argv[1], encoding='utf-8').read(); exec(compile(src.split('from PyQt6.QtCore')[0], 'x', 'exec'), {'__file__': sys.argv[1], '__name__': 'x'}); print(os.environ.get('QT_QPA_PLATFORM'))"
    out = subprocess.run([sys.executable, "-B", "-c", code, yf.__file__], capture_output=True, text=True)
    check(out.stdout.strip() == "None", f"Keine Linux-Anzeigeart erzwungen: {out.stdout.strip()} {out.stderr[-200:]}")


def t_vlc_hint():
    old = yf.VLC_PLUGIN_DIRS
    try:
        w = fresh(subs_mode="embed", subs_langs="de")
        info = {"title": "T", "formats": [{"format_id": "1", "ext": "mp4", "vcodec": "a", "acodec": "b",
                                           "width": 640, "height": 360}]}
        d = os.path.join(TMP, "vlc")
        os.makedirs(os.path.join(d, "text_renderer"))
        yf.VLC_PLUGIN_DIRS = (d,)
        w._show_formats(info, W)
        check(w.vlc_label.isVisible() and "pacman -S vlc-plugin-freetype" in w.vlc_label.text()
              and "fehlt" in w.vlc_label.text(), "Paket fehlt: Warnung im Hauptfenster")
        dlg = yf.SubtitleDialog([], w.opts, w)
        check("fehlt" in dlg.vlc_label.text(), "Paket fehlt: Warnung im Untertitel-Fenster")
        dlg.deleteLater()
        open(os.path.join(d, "text_renderer", "libfreetype_plugin.so"), "w").close()
        w._update_plan()
        check(w.vlc_label.isVisible() and "installiert ✓" in w.vlc_label.text(), "Paket da: Hinweis mit Häkchen")
        w.opts["subs_mode"] = ""
        w._update_plan()
        check(not w.vlc_label.isVisible(), "Ohne Untertitel kein Hinweis")
        w.opts["subs_mode"] = "embed"
        linux, yf.sys.platform = yf.sys.platform, "win32"
        try:
            w._update_plan()
            hidden = not w.vlc_label.isVisible()
        finally:
            yf.sys.platform = linux
        check(hidden, "Unter Windows kein Paket-Hinweis")
    finally:
        yf.VLC_PLUGIN_DIRS = old
    w.close()


def t_main_button():
    w = fresh()
    w.url_edit.setText(W + "AAAAAAAAAAA")
    w.on_load_clicked()
    wait(lambda: not w.busy_loading())
    got = []
    w._start_download = lambda jobs, fid, *_: got.append(fid)
    check(not hasattr(w, "btn_download") and w.btn_plan.isEnabled(), "Nur noch ein Knopf zum Herunterladen")
    check("background" in w.btn_plan.styleSheet() and not w.btn_load.isDefault(), "Haupt-Knopf ist farbig, Laden nicht mehr")
    w.btn_plan.click()
    check(got[-1:] == [w._plan["selector"]], f"Ohne angeklickte Zeile: Vorauswahl {got}")
    for r in range(w.fmt_table.rowCount()):
        if w.fmt_table.item(r, 0).text() == "134":
            w.fmt_table.selectRow(r)
    text = w.plan_label.text()
    check("Angeklickte Zeile: Video 134" in text and "bis 2160p" in text, f"Zeile beschrieben, bessere Qualität genannt: {text!r}")
    w.btn_plan.click()
    check(got[-1].startswith("134+"), f"Mit angeklickter Zeile: diese Zeile {got}")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("1920x1080"))
    w.btn_plan.click()
    check(got[-1].startswith("137+") and "Angeklickte" not in w.plan_label.text(), "Neue Vorauswahl hebt die Zeile auf")
    w._populate_video_table([{"id": c * 11, "url": W + c * 11, "title": c, "duration": 1} for c in "ABC"])
    w.video_table.selectAll()
    check(w.btn_plan.text() == "3 markierte Videos herunterladen", f"Mehrere markiert: {w.btn_plan.text()}")
    w.btn_plan.click()
    check(got[-1].startswith("bestvideo+"), "Markierte Videos nehmen die gemeinsame Auswahl")
    w.close()


def t_audio_langs():
    def a(i, lang):
        return {"format_id": i, "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "language": lang, "abr": 128}
    fm = [a("1", "de-DE"), a("2", "en-US"), a("3", "fr"),
          {"format_id": "9", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "width": 640, "height": 360}]
    w = fresh()
    w._show_formats({"title": "T", "webpage_url": W + "AAAAAAAAAAA", "formats": fm}, "x")
    check(not w.btn_langs.isEnabled(), "Ohne Hauptsprache kein '+ weitere'")
    w.cmb_lang.setCurrentIndex(w.cmb_lang.findData("de"))
    m = w._langs_menu()
    check([x.text() for x in m.actions()] == ["Englisch (en)", "Französisch (fr)"], "Menü zeigt die übrigen Sprachen")
    m.show()
    for act in m.actions():
        QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(act).center())
    check(m.isVisible() and w._extra_langs == ["en", "fr"], "Mehrere anhaken, Menü bleibt offen")
    m.close()
    check(w._plan["selector"] == "9+1+2+3" and ".mkv" in w.plan_label.text(), f"Plan: {w.plan_label.text()}")
    b = yf.build_bulk_selection("best", "", "", "de", w._extra_langs)[0].split("/")
    check(b[0].count("+") == 3 and b[-2:] == ["bestvideo+bestaudio", "best"], "Mehrere Videos: Rückfall, wenn eine Sprache fehlt")
    w.fmt_table.selectRow(0)
    check(w._selected_row_selector()[0] == "9+1+2+3", "Tabellenzeile lädt alle Tonspuren")
    args = yf.build_download_args("U", w._plan["selector"], "/z", None, w.opts)
    check("--audio-multistreams" in args and "--embed-metadata" in args, "yt-dlp-Schalter gesetzt")
    check("--audio-multistreams" not in yf.build_download_args("U", "9+1", "/z", None, w.opts), "Eine Tonspur: wie bisher")
    w.cmb_lang.setCurrentIndex(w.cmb_lang.findData("en"))
    check(w._plan["selector"] == "9+2+3", "Hauptsprache kommt nicht doppelt")
    w.cmb_res.setCurrentIndex(w.cmb_res.findData("audio"))
    check(not w.btn_langs.isEnabled() and "+" not in w._plan["selector"], "Nur Audio: eine Tonspur")
    w.close()
    check(yf.MainWin()._extra_langs == ["en", "fr"], "Auswahl nach Neustart erhalten")


def t_help():
    w = fresh()
    w.btn_help.click()
    d = w.help_dialog
    check(d.isVisible() and "Erste Schritte" in d.text.toPlainText(), "Hilfe öffnet sich")
    n = d.topics.count()
    texts = []
    for r in range(n):
        d.topics.setCurrentRow(r)
        texts.append(d.text.toPlainText())
    check(len(set(texts)) == n and all(len(t) > 60 for t in texts), f"{n} Themen mit eigenem Text")
    d.reject()
    w.btn_help.click()
    check(w.help_dialog is d and d.isVisible(), "Hilfe lässt sich erneut öffnen")
    w.close()


section("Shorts und schneller Videowechsel", t_shorts)
section("Andere Seiten als YouTube", t_other_sites)
section("Kanal-Cache", t_channel_cache)
section("Abbrechen", t_abort)
if len(sys.argv) < 2:
    section("Automatisches Laden", t_autoload)
    section("Warteschlange und Fortschritt", t_queue)
    section("yt-dlp-Aufruf", t_args)
    section("Einstellungen-Dialog", t_dialog)
    section("Vorauswahl", t_presets)
    section("Untertitel", t_subs)
    section("Haupt-Knopf", t_main_button)
    section("Codec und Container", t_codec)
    section("Alle Videos in einem Rutsch", t_bulk)
    section("Zeitraum", t_range)
    section("Aufteilung und Voreinstellung", t_layout)
    section("VLC-Hinweis", t_vlc_hint)
    section("Windows", t_windows)
    section("Hilfe", t_help)
    section("Mehrere Tonspuren", t_audio_langs)
    section("Größenhinweise", t_sizes)

yf.shutil.rmtree(TMP, ignore_errors=True)
print("\nERGEBNIS:", "ALLES OK" if not fails else f"FEHLER: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)
