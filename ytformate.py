#!/usr/bin/python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""yt-Formate – kleine Qt6-GUI zum Anzeigen und Anklicken von yt-dlp-Formaten.

Funktionen:
  * Video-URL eingeben -> verfügbare Formate als Tabelle -> Zeile anklicken -> laden
  * Kanal-/Playlist-URL eingeben -> Videos (optional von Datum bis Datum) ->
    Video anklicken -> Formate -> Zeile anklicken -> laden
Abhängigkeiten: PyQt6, yt-dlp (im PATH oder ~/.local/bin/yt-dlp), ffmpeg (nur für
Kombi-Formate nötig). Sonst nichts.
"""
import html
import itertools
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

# Qt6 braucht hier X11/XWayland (das Wayland-Display ist mit GTK genauso
#   betroffen, siehe Tartube-Log) – xcb funktioniert zuverlässig.
WINDOWS = sys.platform == "win32"
APP_DIR = os.path.dirname(os.path.abspath(__file__))       # Quelltext und Symbol
# Als fertige EXE (PyInstaller) liegt der Quelltext in „_internal“, die EXE darüber.
PROGRAM_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else APP_DIR
TOOL_DIRS = (os.path.join(PROGRAM_DIR, "tools"), PROGRAM_DIR)
if WINDOWS:     # mitgelieferte yt-dlp.exe, ffmpeg.exe, ffprobe.exe, deno.exe zuerst finden
    os.environ["PATH"] = os.pathsep.join((*TOOL_DIRS, os.environ.get("PATH", "")))
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PyQt6.QtCore import QDate, QEvent, QLibraryInfo, QPoint, QRect, QSettings, QSize, QThread, QTimer, QTranslator, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontDatabase, QIcon, QKeySequence, QPainter, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QSplitterHandle,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from hilfe import HelpDialog


def find_ytdlp():
    for cand in (
        shutil.which("yt-dlp"),
        *(os.path.join(d, "yt-dlp.exe") for d in TOOL_DIRS),
        os.path.expanduser("~/.local/bin/yt-dlp"),
        "/usr/bin/yt-dlp",
        "/usr/local/bin/yt-dlp",
    ):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


YTDLP = find_ytdlp()
COOKIES_DEFAULT = os.path.expanduser("~/Tartube/cookies.txt")
CACHE_FILE = os.path.expanduser("~/.cache/ytformate/dates.json")
CHANNEL_CACHE_FILE = os.path.expanduser("~/.cache/ytformate/channels.json")
DATE_BATCH = 6  # so viele Videos pro Prüf-Stapel (Stopp-Regel "voller Stapel alt")
PAGE_SIZE = 48  # so viele Kanal-Videos pro yt-dlp-Listing-Seite
CHANNEL_CACHE_TTL = 600  # Sekunden: so lange gilt eine geladene Kanal-Liste als frisch
DATE_WORKERS = 6  # parallele HTTP-Abfragen für Upload-Daten
_TITLE_LANG = "de"  # Titelsprache der Kanallisten (nicht Tonspur!)
_INNERTUBE_URL = "https://www.youtube.com/youtubei/v1/player"
_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


# --------------------------------------------------------------------------
# Einstellungen (Dialog „Einstellungen…“), gespeichert über QSettings
# --------------------------------------------------------------------------
FILENAME_TEMPLATES = (
    ("Titel [ID]", "%(title).180B [%(id)s].%(ext)s"),
    ("Titel", "%(title).180B.%(ext)s"),
    ("Kanal - Titel [ID]", "%(channel,uploader|Unbekannt).60B - %(title).150B [%(id)s].%(ext)s"),
    ("Datum - Titel [ID]", "%(upload_date>%Y-%m-%d|ohne Datum)s - %(title).160B [%(id)s].%(ext)s"),
)
OPTION_DEFAULTS = {
    "auto_load": True,          # Link nach Eingabe/Einfügen selbst laden
    "clipboard_watch": False,   # YouTube-Link aus der Zwischenablage übernehmen
    "auto_download": False,     # Einzelvideo nach dem Laden sofort herunterladen
    "remember_preset": True,    # Vorauswahl über Programmstarts hinweg merken
    "start_height": 360,        # Auflösung, bis im Hauptfenster eine gewählt wird (0 = beste)
    "title_lang": "de",         # Titelsprache der Kanallisten
    "notify_done": False,
    "filename_template": FILENAME_TEMPLATES[0][1],
    "channel_subdir": False,
    "merge_container": "",      # "" = automatisch, sonst mp4/mkv/webm
    "audio_convert": "",        # "" = Original, sonst mp3/m4a/opus
    "embed_metadata": False,
    "embed_thumbnail": False,
    "subs_mode": "",            # "" | "file" | "embed"
    "subs_langs": "de,en",
    "subs_auto": True,          # fehlende durch automatisch erzeugte ersetzen
    "rate_limit": 0.0,          # MiB/s, 0 = unbegrenzt
    "extra_args": "",
    "cookies_source": "file",   # "file" | "browser"
    "cookies_file": COOKIES_DEFAULT,
    "cookies_browser": "firefox",
}


def load_options(settings):
    opts = {}
    for key, default in OPTION_DEFAULTS.items():
        try:
            opts[key] = settings.value("options/" + key, default, type=type(default))
        except TypeError:   # unlesbarer Wert in der Konfigurationsdatei
            opts[key] = default
    return opts


def save_options(settings, opts):
    for key in OPTION_DEFAULTS:
        settings.setValue("options/" + key, opts[key])


# --------------------------------------------------------------------------
# yt-dlp starten und beenden
# --------------------------------------------------------------------------
def start_ytdlp(args, stderr=subprocess.PIPE):
    """yt-dlp in eigener Prozessgruppe starten (Ausgabe immer als UTF-8 lesbar)."""
    if WINDOWS:     # ohne Konsolenfenster; Ausgabe dort sonst in der Windows-Zeichentabelle
        args = [args[0], "--encoding", "utf-8", *args[1:]]
        extra = {"creationflags": subprocess.CREATE_NO_WINDOW}
    else:
        extra = {"start_new_session": True}
    return subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr,
        encoding="utf-8", errors="replace", bufsize=1, **extra)


def kill_ytdlp(proc):
    """yt-dlp samt Unterprozessen (ffmpeg) beenden."""
    if proc is None or proc.poll() is not None:
        return
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        pass


def split_args(text):
    """Zusätzliche yt-dlp-Optionen zerlegen; unter Windows ist \\ ein normales Zeichen (Pfade)."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=False)
    lexer.whitespace_split = True
    lexer.commenters = ""
    if WINDOWS:
        lexer.escape = ""
    return list(lexer)


def cookie_args(cookies):
    """Cookie-Quelle (Dateipfad oder 'browser:<name>') -> yt-dlp-Argumente."""
    if not cookies:
        return []
    if cookies.startswith("browser:"):
        return ["--cookies-from-browser", cookies[len("browser:"):]]
    return ["--cookies", cookies]


def build_download_args(url, selector, dest_dir, cookies, opts, audio_only=False, sort=""):
    """Vollständiger yt-dlp-Aufruf für ein Video gemäß Einstellungen."""
    tmpl = opts["filename_template"].strip() or OPTION_DEFAULTS["filename_template"]
    if "%(ext)s" not in tmpl:
        tmpl += ".%(ext)s"
    if opts["channel_subdir"]:
        tmpl = "%(channel,uploader|Unbekannter Kanal)s/" + tmpl
    subs = bool(opts["subs_mode"]) and not audio_only
    args = [YTDLP, "--newline", "--no-playlist"]
    # Lehnt YouTube einen Untertitel ab, soll trotzdem das Video kommen (-i). Der
    #   Grund steht dann nur in einer Warnung, die der Worker auswertet.
    args += ["-i"] if subs else ["--no-warnings"]
    args += cookie_args(cookies)
    # Zielordner über -P: ein '%' im Ordnernamen bleibt so unverändert.
    args += ["-f", selector, "-P", dest_dir, "-o", tmpl]
    if sort:
        args += ["-S", sort]
    if audio_only:
        if opts["audio_convert"]:
            args += ["-x", "--audio-format", opts["audio_convert"], "--audio-quality", "0"]
        elif opts["embed_thumbnail"]:
            args += ["-x"]   # webm kann kein Titelbild -> verlustfrei nach .opus
    else:
        if opts["merge_container"] == "webm":
            # Passen die Codecs nicht in webm, nimmt yt-dlp die zweite Angabe.
            args += ["--merge-output-format", "mkv" if opts["embed_thumbnail"] else "webm/mkv"]
        elif opts["merge_container"]:
            args += ["--merge-output-format", opts["merge_container"],
                     "--remux-video", opts["merge_container"]]     # auch fertige Einzeldateien
        if subs:
            args += ["--write-subs" if opts["subs_mode"] == "file" else "--embed-subs"]
            if opts["subs_auto"]:
                args += ["--write-auto-subs"]
            # Pause zwischen den Sprachen: YouTube begrenzt die Zahl der Abrufe.
            args += ["--sleep-subtitles", "5"]
            args += ["--sub-langs", opts["subs_langs"].replace(" ", "") or "de,en"]
    multi_audio = any(alt.count("+") > 1 for alt in selector.split("/"))
    if multi_audio:
        args += ["--audio-multistreams"]
    if opts["embed_metadata"] or multi_audio:   # schreibt auch die Sprache jeder Tonspur
        args += ["--embed-metadata"]
    if opts["embed_thumbnail"]:
        args += ["--embed-thumbnail"]
    if opts["rate_limit"] > 0:
        args += ["-r", f"{opts['rate_limit']:g}M"]
    try:
        args += split_args(opts["extra_args"])
    except ValueError:      # offenes Anführungszeichen; der Dialog verhindert das
        pass
    return args + ["--", url]


# --------------------------------------------------------------------------
# kleine Helfer
# --------------------------------------------------------------------------
def fmt_duration(seconds):
    try:
        seconds = int(float(seconds))
    except (TypeError, ValueError):
        return ""
    if seconds <= 0:
        return ""
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_date(yyyymmdd):
    """'20261213' -> '13.12.2026'"""
    d = (yyyymmdd or "").strip()
    if len(d) == 8 and d.isdigit():
        return f"{d[6:8]}.{d[4:6]}.{d[0:4]}"
    return "–"


def is_youtube_url(url):
    try:
        host = (urllib.parse.urlsplit((url or "").strip()).hostname or "").lower()
    except ValueError:
        return False
    return host in ("youtu.be", "youtube.com", "youtube-nocookie.com") or host.endswith(
        (".youtube.com", ".youtube-nocookie.com")
    )


def is_single_video_url(url):
    """Heuristik: Einzelvideo (dann nie die ganze Playlist mitnehmen)."""
    u = (url or "").lower()
    if "youtu.be/" in u or re.search(r"/watch\?(?:[^#]*&)?v=", u):
        return True
    if re.search(r"/(?:shorts|live|embed|clip)/[^/?#]", u):
        return True
    return ("v=" in u and "/playlist" not in u and "list=" not in u
            and "/channel/" not in u and "/@" not in u)


_YT_COMPLETE_RE = re.compile(
    r"(?:[?&]v=|youtu\.be/|/shorts/|/live/|/embed/)[A-Za-z0-9_-]{11}(?![A-Za-z0-9_-])"
    r"|[?&]list=[A-Za-z0-9_-]{10,}"
    r"|youtube\.com/(?:@[^/?#]{3,}|channel/UC[A-Za-z0-9_-]{22}|c/[^/?#]{2,}|user/[^/?#]{2,})",
    re.I,
)


def is_complete_url(text):
    """Sieht der Text wie ein fertiger Link aus (für das automatische Laden)?"""
    u = _normalize_drop_url(text)
    if not re.fullmatch(r"https?://[^\s/]+\.[^\s/]{2,}/\S+", u, re.I):
        return False
    return bool(_YT_COMPLETE_RE.search(u)) if is_youtube_url(u) else True


def looks_like_playlist_url(url):
    u = (url or "").lower()
    return ("list=" in u) or ("/playlist" in u)


def load_date_cache():
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_date_cache(cache):
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        tmp = CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
        os.replace(tmp, CACHE_FILE)
    except Exception:
        pass


def load_channel_cache():
    try:
        with open(CHANNEL_CACHE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_channel_cache(cache):
    try:
        os.makedirs(os.path.dirname(CHANNEL_CACHE_FILE), exist_ok=True)
        tmp = CHANNEL_CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, ensure_ascii=False)
        os.replace(tmp, CHANNEL_CACHE_FILE)
    except Exception:
        pass


def _valid_date(dat):
    return isinstance(dat, str) and len(dat) == 8 and dat.isdigit()


def youtube_lang_args(url):
    """yt-dlp-Extra-Argumente für die gewünschte Titelsprache (nur YouTube)."""
    if _TITLE_LANG and is_youtube_url(url):
        return ["--extractor-args", f"youtube:lang={_TITLE_LANG}"]
    return []


def entries_from_flat_playlist(data):
    """Flache yt-dlp-Playlist-Antwort -> Einträge (id, url, title, duration, upload_date)."""
    entries = []
    for e in (data or {}).get("entries") or []:
        if not isinstance(e, dict) or e.get("_type") == "playlist":
            continue
        eid = e.get("id") or ""
        url = e.get("url") or ""
        if not url.startswith("http") and eid:
            url = f"https://www.youtube.com/watch?v={eid}"
        if not url:
            continue
        dat = str(e.get("upload_date") or "")
        if not _valid_date(dat) and isinstance(e.get("timestamp"), (int, float)):
            dat = datetime.fromtimestamp(e["timestamp"], timezone.utc).strftime("%Y%m%d")
        entries.append({
            "id": eid,
            "url": url,
            "title": e.get("title") or eid,
            "duration": e.get("duration"),
            "upload_date": dat if _valid_date(dat) else "",
        })
    return entries


def _entry_id(entry):
    """Video-ID aus Eintrag oder URL."""
    vid = str((entry or {}).get("id") or "").strip()
    if vid:
        return vid
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/)([A-Za-z0-9_-]{11})",
                  str((entry or {}).get("url") or ""))
    return m.group(1) if m else ""


def _cookie_header(cookie_path):
    """Netscape-cookies.txt -> 'name=value; …'-Header für YouTube."""
    if not cookie_path or not os.path.isfile(cookie_path):
        return ""
    pairs = []
    try:
        with open(cookie_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) < 7:
                    continue
                dom, name, val = parts[0].lower(), parts[5], parts[6]
                if "youtube.com" in dom and name:
                    pairs.append(f"{name}={val}")
    except Exception:
        return ""
    return "; ".join(pairs)


def _upload_date_from_microformat(data):
    """'2026-12-15T22:36:03-08:00' (YouTube-Zeitzone) -> UTC 'YYYYMMDD'."""
    mf = (data or {}).get("microformat") or {}
    pm = mf.get("playerMicroformatRenderer") or mf
    raw = pm.get("uploadDate") or pm.get("publishDate") or ""
    if not raw:
        return ""
    try:
        iso = str(raw).replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y%m%d")
    except Exception:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(raw))
        return "".join(m.groups()) if m else ""


def _innertube_upload_date(vid, cookie_header=""):
    """Upload-Datum eines Videos direkt über YouTubes player-Endpunkt (schnell)."""
    payload = {
        "context": {"client": {
            "clientName": "WEB", "clientVersion": "2.20241201.00.00",
            "hl": _TITLE_LANG or "de", "gl": "DE",
        }},
        "videoId": vid,
    }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": _UA,
        "Accept-Language": "de-DE,de;q=0.9",
        "Origin": "https://www.youtube.com",
    }
    if cookie_header:
        headers["Cookie"] = cookie_header
    req = urllib.request.Request(
        _INNERTUBE_URL, data=json.dumps(payload).encode("utf-8"),
        headers=headers, method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    return _upload_date_from_microformat(data)


def _ytdlp_upload_dates(vids, cookie_path, proc_cb=None):
    """Fallback: Upload-Daten per yt-dlp (--print) für wenige Videos."""
    if not vids or not YTDLP:
        return {}
    args = [YTDLP, "--no-warnings", "--ignore-errors", "--skip-download",
            "--no-playlist"]
    args += cookie_args(cookie_path)
    args += ["--print", "%(id)s|||%(upload_date)s", "--"]
    args += [f"https://www.youtube.com/watch?v={v}" for v in vids]
    found = {}
    try:
        proc = start_ytdlp(args, stderr=subprocess.DEVNULL)
        if proc_cb is not None:
            proc_cb(proc)
        out, _ = proc.communicate()
    except Exception:
        return found
    for line in (out or "").splitlines():
        parts = line.split("|||")
        if len(parts) >= 2:
            vid = parts[0].strip()
            dat = parts[1].strip()
            if vid and _valid_date(dat):
                found[vid] = dat
    return found


def fetch_upload_dates(vids, cookie_path, stop_cb=None, proc_cb=None):
    """Upload-Daten (YYYYMMDD) für viele Video-IDs parallel holen.

    Schneller direkter Abruf über den YouTube-player-Endpunkt (liefert auch
    Daten für Members-only-Videos); was so nicht kommt, holt yt-dlp nach.
    """
    found = {}
    vids = [v for v in dict.fromkeys(vids) if v]
    if not vids:
        return found
    cookie_header = _cookie_header(cookie_path)
    wave_size = DATE_WORKERS * 2
    for i in range(0, len(vids), wave_size):
        if stop_cb is not None and stop_cb():
            return found
        wave = vids[i:i + wave_size]
        with ThreadPoolExecutor(max_workers=DATE_WORKERS) as ex:
            futs = {ex.submit(_innertube_upload_date, v, cookie_header): v for v in wave}
            for fut in as_completed(futs):
                try:
                    dat = fut.result()
                except Exception:
                    dat = ""
                if _valid_date(dat):
                    found[futs[fut]] = dat
    if stop_cb is not None and stop_cb():
        return found
    missing = [v for v in vids if v not in found]
    for i in range(0, len(missing), DATE_BATCH):
        if stop_cb is not None and stop_cb():
            break
        found.update(_ytdlp_upload_dates(missing[i:i + DATE_BATCH], cookie_path, proc_cb))
    return found


def clean_error(text):
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    lines = [ln for ln in lines if not ln.startswith("WARNING:")]
    return "\n".join(lines[-6:]) if lines else ""


def num_key(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return -1.0


def natural_key(text):
    """Sortierschlüssel, der Zahlen in IDs natürlich ordnet (2 < 10)."""
    parts = re.split(r"(\d+)", str(text or "").lower())
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in parts if p)


def res_key(res):
    nums = [int(x) for x in re.findall(r"\d+", str(res or ""))]
    return tuple(nums) if nums else (-1,)


def _youtube_thumb_to_watch(url):
    """i.ytimg.com/vi/<ID>/… oder img.youtube.com/vi/<ID>/… -> Watch-URL."""
    m = re.search(
        r"(?:i\.ytimg\.com|img\.youtube\.com)/vi(?:e)?/([A-Za-z0-9_-]{11})/", url
    )
    if m:
        return f"https://www.youtube.com/watch?v={m.group(1)}"
    m = re.search(r"youtu\.be/([A-Za-z0-9_-]{11})", url)
    if m:
        return f"https://www.youtube.com/watch?v={m.group(1)}"
    return url


def _normalize_drop_url(url):
    # Nur &amp; auflösen: html.unescape() würde z. B. '&section=' zu '§ion=' machen.
    u = (url or "").strip().replace("&amp;", "&")
    if u.startswith("//"):
        u = "https:" + u
    elif re.match(r"(?:www\.|(?:m\.)?youtube\.com/|youtu\.be/)", u, re.I):
        u = "https://" + u
    if u.lower().startswith(("http://", "https://")):
        u = _youtube_thumb_to_watch(u)
    return u


_HTML_URL_RE = re.compile(
    r'https?://(?:www\.|m\.)?(?:'
    r'youtube\.com/(?:watch\?[^"\'\s<>]+|shorts/[A-Za-z0-9_-]{6,}|live/[A-Za-z0-9_-]{6,})'
    r'|youtu\.be/[A-Za-z0-9_-]{6,}'
    r'|(?:i\.ytimg\.com|img\.youtube\.com)/vi(?:e)?/[A-Za-z0-9_-]{6,}/[^"\'\s<>]+'
    r')',
    re.I,
)


def url_from_mimedata(md):
    """Aus Drag-&-Drop-Daten die passende Video-/Kanal-URL holen.

    Unterstützt: Link-Liste (Browser-Tab/Link/Thumbnail), Text-URL und HTML
    (Anker mit Watch-Link). YouTube-Thumbnail-URLs (i.ytimg.com/vi/<ID>/…)
    werden in die Watch-URL umgewandelt.

    Rückgabe: (url oder None, hinweis)
    """
    cands = []
    try:
        if md.hasUrls():
            for u in md.urls():
                s = u.toString()
                if s.lower().startswith(("http://", "https://")):
                    cands.append(s)
        if md.hasText():
            t = md.text().strip()
            if t.lower().startswith(("http://", "https://")):
                cands.append(t)
        if md.hasHtml():
            for m in _HTML_URL_RE.finditer(md.html()):
                cands.append(m.group(0))
    except Exception:
        pass
    seen = set()
    final = []
    for c in cands:
        n = _normalize_drop_url(c)
        if n.lower().startswith(("http://", "https://")) and n not in seen:
            seen.add(n)
            final.append(n)
    if final:
        return final[0], ""
    try:
        if md.hasImage() or any(str(f).startswith("image/") for f in md.formats()):
            return None, "nur Bilddaten ohne Link"
    except Exception:
        pass
    return None, "keine URL gefunden"


class SortItem(QTableWidgetItem):
    """Tabellenzelle mit eigenem Sortierschlüssel (Zahlen/Daten korrekt)."""

    def __init__(self, text, key):
        super().__init__(str(text))
        self._sort_key = key

    def __lt__(self, other):
        try:
            return self._sort_key < other._sort_key
        except Exception:
            return super().__lt__(other)


# --------------------------------------------------------------------------
# URL-Normalisierung (Kanalwurzel -> Videos-Tab) und Format-Planer
# --------------------------------------------------------------------------
_CHANNEL_ROOT_RE = re.compile(
    r"^(?P<base>https?://(?:www\.|m\.)?youtube\.com/"
    r"(?:@[^/?#]+|channel/[^/?#]+|c/[^/?#]+|user/[^/?#]+))"
    r"/?(?:\?[^#]*)?(?:#.*)?$",
    re.I,
)


def normalize_channel_url(url):
    """Kanalwurzel (ohne Tab) auf den Videos-Tab zeigen lassen.

    yt-dlp liefert bei /@handle sonst eine Liste von Playlists
    ('… - Videos', '… - Shorts') statt der Videos.
    """
    u = (url or "").strip()
    m = _CHANNEL_ROOT_RE.match(u)
    if m:
        return m.group("base") + "/videos"
    return u


def _num0(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def lang_base(lang):
    """'de-DE' -> 'de'; '' wenn kein Sprach-Tag vorhanden."""
    return (lang or "").strip().replace("_", "-").split("-")[0].lower()


def format_dims(f):
    w, h = f.get("width"), f.get("height")
    if isinstance(w, (int, float)) and isinstance(h, (int, float)) and w and h:
        return (int(w), int(h))
    m = re.match(r"(\d+)x(\d+)", str(f.get("resolution") or ""))
    if m:
        return (int(m.group(1)), int(m.group(2)))
    return (0, 0)


def stream_kind(f):
    """'audio' | 'video' | 'both' | 'sb' | 'none'"""
    v = (f.get("vcodec") or "none").lower()
    a = (f.get("acodec") or "none").lower()
    ext = (f.get("ext") or "").lower()
    note = (f.get("format_note") or "").lower()
    if ext == "mhtml" or "storyboard" in note:
        return "sb"
    if f.get("vcodec") is None and f.get("acodec") is None and ext:
        # Codecs unbekannt (Direktlinks, viele Seiten außer YouTube)
        return "audio" if ext in ("mp3", "m4a", "aac", "ogg", "opus", "flac", "wav") else "both"
    if v == "none" and a == "none":
        return "none"
    if v != "none" and a != "none":
        return "both"
    return "video" if v != "none" else "audio"


def audio_family_info(f):
    """(Schlüssel, Anzeigename, yt-dlp-Filter) für einen Audio-Stream."""
    ac = (f.get("acodec") or "").lower()
    ext = (f.get("ext") or "").lower()
    if ac.startswith("opus"):
        return "opus", "Opus", "[acodec^=opus]"
    if ac.startswith("mp4a") or ac.startswith("aac"):
        label = "AAC (m4a)" if ext in ("m4a", "mp4") else "AAC"
        return "aac", label, "[acodec^=mp4a]"
    if ac.startswith("mp3"):
        return "mp3", "MP3", "[acodec^=mp3]"
    if "vorbis" in ac:
        return "vorbis", "Vorbis", "[acodec^=vorbis]"
    key = ac.split(".")[0] or "?"
    return key, key, (f"[acodec^={key}]" if key and key != "?" else "")


# Schlüssel: (Anzeigename, Name in yt-dlps Sortierung, Rang der Effizienz)
VIDEO_CODECS = {
    "av1": ("AV1", "av01", 3),
    "vp9": ("VP9", "vp9", 2),
    "hevc": ("H.265", "h265", 2),
    "avc": ("H.264", "h264", 1),
    "vp8": ("VP8", "vp8", 0),
}


def video_codec(f):
    """Codec-Schlüssel eines Formats ('av1', 'vp9', 'avc', …) oder '' (unbekannt)."""
    name = str(f.get("vcodec") or "none").lower().split(".")[0]
    if name == "none":
        return ""
    if name.startswith("av"):
        return "avc" if name.startswith("avc") else "av1"
    if name.startswith("vp"):
        return name.replace("0", "")
    if name.startswith(("hev", "hvc", "h265")):
        return "hevc"
    return "avc" if name.startswith("h264") else name


def codec_name(key):
    return VIDEO_CODECS[key][0] if key in VIDEO_CODECS else key


def codec_rank(key):
    return VIDEO_CODECS[key][2] if key in VIDEO_CODECS else -1


def codecs_at(formats, res_key):
    """Codecs, die es in dieser Auflösung gibt ('best' = irgendwo)."""
    return {video_codec(f) for f in formats or []
            if isinstance(f, dict) and stream_kind(f) in ("video", "both")
            and (res_key in ("best", "audio", "") or "%dx%d" % format_dims(f) == res_key)} - {""}


def codec_labels(keys, res_name, available):
    """Menütexte: welcher Codec ist unter den vorhandenen am effizientesten?"""
    ranks = sorted({codec_rank(k) for k in available if codec_rank(k) >= 0})
    out = []
    for key in keys:
        if key not in available:
            hint = f" – nicht in {res_name}"
        elif key == "avc":
            hint = " (läuft überall)"
        elif len(ranks) > 1 and codec_rank(key) == ranks[-1]:
            hint = " (am effizientesten)"
        elif len(ranks) > 1 and codec_rank(key) > ranks[0]:
            hint = " (effizienter)"
        else:
            hint = ""
        out.append(codec_name(key) + hint)
    return out


CONTAINERS = [
    ("automatisch", "", "Nimmt den Container, der zu Bild und Ton passt."),
    ("mp4 (läuft überall)", "mp4", "Spielt auf fast jedem Gerät, auch auf Fernsehern und Handys."),
    ("mkv (nimmt alles auf)", "mkv", "Jeder Codec, mehrere Tonspuren und Untertitel. Gut für VLC und PC."),
    ("webm (für Browser)", "webm", "Nur mit VP9 oder AV1 und Opus-Ton möglich, sonst wird es mkv."),
]

# So benennt yt-dlp die Codecs beim Zusammenführen
_MP4_CODECS = {"av1", "hevc", "avc1", "h264", "mp4a", "ac-4", "ec-3"}
_WEBM_CODECS = {"av1", "vp9", "vp8", "opus"}


def merged_ext(vformat, aformat):
    """Container, den yt-dlp beim Zusammenführen von sich aus verwendet."""
    codecs = {str(c or "").split(".")[0].replace("0", "").lower()
              for c in (vformat.get("vcodec"), aformat.get("acodec"))}
    if codecs <= _MP4_CODECS:
        return "mp4"
    if codecs <= _WEBM_CODECS:
        return "webm"
    ve = (vformat.get("ext") or "").lower()
    ae = (aformat.get("ext") or "").lower()
    if ve == "mp4" and ae in ("m4a", "mp4"):
        return "mp4"
    return ve if ve and ve == ae else "mkv"


def result_ext(ext, kind, opts):
    """Endung der fertigen Datei; ext = Endung ohne besondere Einstellungen."""
    if not opts:
        return ext
    if kind == "audio":
        if opts["audio_convert"]:
            return opts["audio_convert"]
        return "opus" if opts["embed_thumbnail"] and ext == "webm" else ext
    container = opts["merge_container"]
    if container in ("mp4", "mkv"):
        return container
    if container == "webm" and ext != "webm":
        return "mkv"        # diese Codecs passen nicht in webm
    return "mkv" if opts["embed_thumbnail"] and ext == "webm" else ext


_LANG_NAMES = {
    "ar": "Arabisch", "bg": "Bulgarisch", "bs": "Bosnisch", "ca": "Katalanisch",
    "cs": "Tschechisch", "da": "Dänisch", "de": "Deutsch", "el": "Griechisch",
    "en": "Englisch", "es": "Spanisch", "et": "Estnisch", "fa": "Persisch",
    "fi": "Finnisch", "fil": "Filipino", "fr": "Französisch", "he": "Hebräisch",
    "hi": "Hindi", "hr": "Kroatisch", "hu": "Ungarisch", "id": "Indonesisch",
    "it": "Italienisch", "iw": "Hebräisch", "ja": "Japanisch", "ko": "Koreanisch",
    "la": "Latein", "lb": "Luxemburgisch", "lt": "Litauisch", "lv": "Lettisch",
    "nl": "Niederländisch", "no": "Norwegisch", "pl": "Polnisch", "pt": "Portugiesisch",
    "ro": "Rumänisch", "ru": "Russisch", "sk": "Slowakisch", "sl": "Slowenisch",
    "sq": "Albanisch", "sr": "Serbisch", "sv": "Schwedisch", "th": "Thailändisch",
    "tr": "Türkisch", "uk": "Ukrainisch", "vi": "Vietnamesisch", "zh": "Chinesisch",
}


def lang_name(code, fallback=""):
    """'de' -> 'Deutsch', 'pt-BR' -> 'Portugiesisch (BR)', sonst Name von yt-dlp."""
    base, _sep, rest = code.partition("-")
    if base in _LANG_NAMES:
        return _LANG_NAMES[base] + (f" ({rest})" if rest else "")
    return fallback or code


def split_langs(text):
    return [p.strip() for p in (text or "").split(",") if p.strip()]


def available_subtitles(info):
    """Untertitel eines Videos: Liste (Sprachkürzel, Name, Art).

    Art: 'manual' (vom Kanal), 'auto' (automatisch erzeugt, gesprochene Sprache)
    oder 'translated' (von YouTube daraus maschinell übersetzt).
    """
    if (info or {}).get("bulk"):    # viele Videos: übliche Sprachen anbieten
        first_ones = ("de", "en")
        codes = sorted(_LANG_NAMES, key=lambda c: (c not in first_ones, _LANG_NAMES[c]))
        return [(c, lang_name(c), "any") for c in codes if c != "iw"]

    def name(code, tracks):
        first = next((t for t in tracks or [] if isinstance(t, dict)), {})
        return lang_name(code, first.get("name") or "")

    manual = {k: v for k, v in ((info or {}).get("subtitles") or {}).items()
              if k != "live_chat"}
    auto = (info or {}).get("automatic_captions") or {}
    originals = {k[:-len("-orig")] for k in auto if k.endswith("-orig")}
    out = [(k, name(k, v), "manual") for k, v in manual.items()]
    for k, v in auto.items():
        base = k[:-len("-orig")] if k.endswith("-orig") else k
        if base in manual or (base != k and base in auto):
            continue        # vom Kanal vorhanden bzw. schon unter dem Kurzcode dabei
        # Ohne '-orig'-Kennzeichen (andere Seiten, ältere Videos) gilt nichts als übersetzt.
        kind = "auto" if base in originals or not originals else "translated"
        out.append((k, name(base, v), kind))
    order = {"manual": 0, "auto": 1, "translated": 2}
    return sorted(out, key=lambda t: (order[t[2]], t[1].casefold()))


def is_audio_selector(selector, formats):
    """Lädt dieser -f-Ausdruck nur eine Tonspur?"""
    if selector.startswith("bestaudio"):
        return True
    return any(
        stream_kind(f) == "audio" for f in formats or []
        if isinstance(f, dict) and str(f.get("format_id") or "") == selector
    )


def _known_size(f):
    return _num0(f.get("filesize") or f.get("filesize_approx"))


def stream_size(f, formats):
    """Größe eines Formats in Bytes (0 = unbekannt).

    Für m3u8-Streams nennt YouTube keine Größe, und deren Bitrate ist nur ein
    Spitzenwert. Dieselbe Fassung gibt es aber meist als direkten Download.
    """
    if _known_size(f) or stream_kind(f) != "video":
        return _known_size(f)
    if "premium" in str(f.get("format_note") or "").lower():
        return 0        # höhere Bitrate, kein Gegenstück

    def version(x):
        codec = str(x.get("vcodec") or "").split(".")[0].replace("vp09", "vp9")
        return stream_kind(x), codec, format_dims(x), round(_num0(x.get("fps")))
    return max((_known_size(x) for x in formats
                if isinstance(x, dict) and version(x) == version(f)), default=0)


def selector_size(selector, formats):
    """Größe der Dateien eines exakten Ausdrucks wie '137+251' in Bytes (0 = unbekannt)."""
    by_id = {str(f.get("format_id") or ""): f for f in formats or [] if isinstance(f, dict)}
    parts = [stream_size(by_id.get(i, {}), formats) for i in selector.split("+")]
    return sum(parts) if all(parts) else 0


def fmt_size(size):
    mib = size / 1048576
    return f"{mib / 1024:.1f} GiB" if mib >= 1024 else f"{mib:.0f} MiB" if mib >= 10 else f"{mib:.1f} MiB"


SAVING_HINTS = {"Opus": " · meist sparsamer"}


def size_labels(choices):
    """[(Name, Bytes, Auflösung)] -> Menütexte; der kleinste wird als sparsam markiert.

    Verglichen wird nur bei gleicher Auflösung und erst ab 3 % Unterschied.
    """
    known = sorted(size for _n, size, _d in choices if size)
    same_dims = len(choices) > 1 and len({dims for _n, _s, dims in choices}) == 1
    all_known = len(known) == len(choices)
    comparable = same_dims and all_known and known[0] < known[1] * 0.97
    out = []
    for name, size, _dims in choices:
        text = f"{name} – {fmt_size(size)}" if size else name
        if comparable and size == known[0]:
            text += " · am sparsamsten"
        elif same_dims and not all_known and name in SAVING_HINTS:
            text += SAVING_HINTS[name]      # Größen fehlen: allgemeiner Hinweis
        out.append(text)
    return out


def fitting_resolution(dim_keys, max_height):
    """Größte Auflösung bis max_height ('WxH', Hochkant zählt die kurze Seite) oder ''."""
    fits = [k for k in dim_keys if min(map(int, k.split("x"))) <= max_height]
    return max(fits, key=lambda k: min(map(int, k.split("x")))) if fits else ""


def _audio_family_index(formats):
    """Audio-only-Streams und die vorkommenden Audioformate (Schlüssel)."""
    audio_only = [f for f in formats or []
                  if isinstance(f, dict) and stream_kind(f) == "audio"]
    return audio_only, {audio_family_info(f)[0] for f in audio_only}


def pick_audio_stream(formats, audio_choice, lang):
    """Beste passende Audio-only-Spur zur Vorauswahl (Familie/Sprache) oder None."""
    audio_only, fam_info = _audio_family_index(formats)
    want_fam = audio_choice or ""
    if want_fam and want_fam not in fam_info:
        return None
    cands = []
    for f in audio_only:
        key, _label, _filt = audio_family_info(f)
        if want_fam and key != want_fam:
            continue
        fl = lang_base(f.get("language"))
        if lang and fl and fl != lang:
            continue
        cands.append((f, fl))
    if not cands:
        return None
    if lang:
        exact = [(f, fl) for f, fl in cands if fl == lang]
        if exact:
            cands = exact
    best = max(
        cands,
        key=lambda t: (
            _num0(t[0].get("abr") or t[0].get("tbr")),
            _num0(t[0].get("filesize") or t[0].get("filesize_approx")),
        ),
    )
    return best[0]


def extra_audio_streams(formats, audio_choice, lang, extra_langs):
    """Zusätzliche Tonspuren: je Sprache die beste, nur wenn es die Sprache wirklich gibt."""
    out = []
    for code in extra_langs:
        f = pick_audio_stream(formats, audio_choice, code) if lang and code != lang else None
        if f is not None and lang_base(f.get("language")) == code:
            out.append(f)
    return out


def download_selector_for_format(f, audio_choice, lang, formats):
    """Exakter -f-Ausdruck für eine angeklickte Tabellenzeile.

    Video-only-Zeilen werden automatisch mit der gewählten Tonspur kombiniert
    (Video ohne Ton wird nie angeboten). Rückgabe: (selector|None, fehler|None).
    """
    kind = stream_kind(f)
    fid = str(f.get("format_id") or "")
    if kind in ("audio", "both"):
        return (fid or None), None
    if kind == "video":
        af = pick_audio_stream(formats, audio_choice, lang)
        if af is None:
            return None, "Kein passender Audio-Stream für die gewählte Tonspur/Sprache."
        return f"{fid}+{af.get('format_id')}", None
    return None, "Dieses Format kann nicht heruntergeladen werden."


def build_download_plan(formats, audio_choice, codec, lang, res_key, opts=None,
                        extra_langs=()):
    """Aus der Vorauswahl einen Download-Plan bauen.

    audio_choice: 'opus'/'aac'/… oder '' für egal
    codec:        'avc'/'vp9'/'av1'/… oder '' für den effizientesten
    lang:         Sprach-Basis ('de') oder '' für egal
    res_key:      'best' | 'audio' | 'WxH'

    Rückgabe dict mit:
      selector        exakte Format-ID(s) für das aktuelle Video, z. B. '137+251-1'
      preview         Text für die Statuszeile
      kind            'audio' | 'video+audio'
    oder dict(error=…).
    """
    audio_only, video_only, both = [], [], []
    for f in formats or []:
        if not isinstance(f, dict):
            continue
        k = stream_kind(f)
        if k == "audio":
            audio_only.append(f)
        elif k == "video":
            video_only.append(f)
        elif k == "both":
            both.append(f)

    # ---- Audio-Filter (Familie/Endung) bestimmen
    _audio_only_all, fam_info = _audio_family_index(formats)
    want_fam = audio_choice or ""
    if want_fam and want_fam not in fam_info:
        return {"error": f"Audioformat „{want_fam}“ kommt bei diesem Video nicht vor."}

    def pick_audio():
        return pick_audio_stream(formats, want_fam, lang)

    def pick_video():
        def ok(f):
            if codec and video_codec(f) != codec:
                return False
            if lang:
                fl = lang_base(f.get("language"))
                if fl and fl != lang:
                    return False
            if res_key not in ("best", "audio", ""):
                want = None
                try:
                    a, b = res_key.lower().split("x", 1)
                    want = (int(a), int(b))
                except ValueError:
                    want = None
                if want and format_dims(f) != want:
                    return False
            return True

        def q(f):
            _w, h = format_dims(f)
            return (
                h,
                _num0(f.get("fps")),
                codec_rank(video_codec(f)),
                # Direkter Download vor gleichwertigem Stream (dessen Bitrate ist ein Spitzenwert)
                bool(_known_size(f)) or "premium" in str(f.get("format_note") or "").lower(),
                _num0(f.get("tbr")),
                _num0(f.get("filesize") or f.get("filesize_approx")),
            )

        cand = [f for f in video_only if ok(f)]
        if cand:
            return max(cand, key=q), False
        cand = [f for f in both if ok(f)]
        if cand:
            return max(cand, key=q), True
        return None, False

    # ---- Nur Audio
    if res_key == "audio" or (not video_only and not both):
        af = pick_audio()
        if af is None:
            return {"error": "Kein passender Audio-Stream für Audioformat/Sprache."}
        aid = str(af.get("format_id") or "")
        ext = (af.get("ext") or "").lower()
        _key, fam_label, _f = audio_family_info(af)
        fl = lang_base(af.get("language"))
        br = af.get("abr") or af.get("tbr")
        br_s = f"{br:.0f} kbit/s" if isinstance(br, (int, float)) and br else ""
        lang_s = f"[{fl}]" if fl else ""
        preview = " ".join(
            p for p in (
                f"Audio {aid}",
                f"{fam_label}/{ext}" if ext else fam_label,
                br_s,
                lang_s,
                f"Ergebnis .{result_ext(ext, 'audio', opts)}" if ext else "",
            ) if p
        )
        return {"selector": aid, "preview": preview, "kind": "audio"}

    # ---- Video+Audio
    vf, v_is_both = pick_video()
    if vf is None:
        return {"error": "Kein passender Video-Stream für Codec/Auflösung/Sprache."}
    vid = str(vf.get("format_id") or "")
    w, h = format_dims(vf)
    vext = (vf.get("ext") or "").lower()
    vfps = vf.get("fps")
    fps_s = f"{vfps:.0f} fps" if isinstance(vfps, (int, float)) and vfps else ""
    vdesc = " ".join(p for p in (
        f"Video {vid}",
        codec_name(video_codec(vf)) or vext,
        f"{w}x{h}" if w and h else "",
        fps_s,
    ) if p)

    if v_is_both:
        preview = vdesc + " · Video+Audio in einer Datei"
        if opts and opts["merge_container"] in ("mp4", "mkv"):
            preview += f" → .{opts['merge_container']}"
        return {"selector": vid,
                "preview": preview, "kind": "video+audio"}

    af = pick_audio()
    if af is None:
        return {"error": "Kein passender Audio-Stream für Audioformat/Sprache."}
    aid = str(af.get("format_id") or "")
    _key, fam_label, _f = audio_family_info(af)
    fl = lang_base(af.get("language"))
    abr = af.get("abr") or af.get("tbr")
    abr_s = f"{abr:.0f} kbit/s" if isinstance(abr, (int, float)) and abr else ""
    adesc = " ".join(p for p in (
        f"Audio {aid}",
        fam_label,
        abr_s,
        f"[{fl}]" if fl else "",
    ) if p)
    extras = extra_audio_streams(formats, want_fam, lang, extra_langs)
    # Mehrere Tonspuren packt yt-dlp in .mkv, sofern kein Dateityp vorgegeben ist.
    out_ext = result_ext("mkv" if extras else merged_ext(vf, af), "video", opts)
    for f in extras:
        adesc += f" + Audio {f.get('format_id')} [{lang_base(f.get('language'))}]"
    preview = f"{vdesc} + {adesc} → Zusammenführung .{out_ext}"
    if opts and opts["merge_container"] == "webm" and out_ext != "webm":
        preview += " (passt nicht in webm)"
    ids = [vid, aid] + [str(f.get("format_id")) for f in extras]
    return {"selector": "+".join(ids),
            "preview": preview, "kind": "video+audio"}


# --------------------------------------------------------------------------
# Eine Auswahl für viele Videos
#
# Statt fester Format-IDs bekommt yt-dlp eine Wunschliste (-S): "höchstens 720p,
# möglichst VP9, möglichst Opus". Was ein Video nicht hat, wird durch die
# nächstbeste Fassung ersetzt. So passt eine Auswahl immer für alle Videos.
# --------------------------------------------------------------------------
BULK_SIZES = {2160: 3840, 1440: 2560, 1080: 1920, 720: 1280, 480: 854, 360: 640, 240: 426, 144: 256}
BULK_LANGS = ("de", "en", "es", "fr", "it", "pt", "pl", "tr", "ru", "uk", "ar", "hi", "ja", "ko")
SAMPLE_SIZE = 6     # so viele Videos liest die App, um die Gesamtgröße zu schätzen
SCAN_KEYS = ("format_id", "ext", "vcodec", "acodec", "width", "height", "resolution", "fps",
             "tbr", "abr", "filesize", "filesize_approx", "format_note", "language")


def size_class(dims):
    """(1920, 804) oder (1080, 1920) -> 1080: übliche Bezeichnung der Auflösung."""
    want = max(min(dims), max(dims) * 9 / 16) - 8
    return min((h for h in BULK_SIZES if h >= want), default=2160)


def res_height(res_key):
    """'1280x720' -> 720, 'best'/'audio' -> 0."""
    return size_class(tuple(map(int, res_key.split("x")))) if "x" in res_key else 0


def _bulk_video(height, codec):
    return {"format_id": f"{height}p-{codec}", "ext": "webm" if codec in ("vp9", "vp8") else "mp4",
            "vcodec": VIDEO_CODECS[codec][1] if codec in VIDEO_CODECS else codec,
            "acodec": "none", "width": BULK_SIZES[height], "height": height}


def slim_formats(formats):
    """Nur das Nötige je Format merken; Größe gleichwertiger Fassungen übernehmen."""
    out = []
    for f in formats or []:
        if isinstance(f, dict) and stream_kind(f) in ("audio", "video", "both"):
            out.append({k: f.get(k) for k in SCAN_KEYS})
            out[-1]["filesize"] = stream_size(f, formats) or None
    return out


def bulk_formats():
    """Auswählbare Formate für viele Videos: alles, was YouTube üblicherweise anbietet."""
    out = [_bulk_video(h, c) for h in BULK_SIZES
           for c in ("av1", "vp9", "avc") if c != "avc" or h <= 1080]
    for key, ext, codec, abr in (("aac", "m4a", "mp4a.40.2", 129), ("opus", "webm", "opus", 128)):
        for lang in ("", *BULK_LANGS):
            out.append({"format_id": f"{key}-{lang}", "ext": ext, "vcodec": "none",
                        "acodec": codec, "abr": abr, "language": lang or None})
    return out


def build_bulk_selection(res_key, codec, audio, lang, extra_langs=()):
    """(-f-Ausdruck, -S-Sortierung) für beliebig viele Videos."""
    lang_filter = f"[language^={lang}]" if lang else ""
    sort = ["lang"]
    if res_key != "audio":
        height = res_height(res_key)
        sort += [f"res:{height}" if height else "res", "fps"]
        if codec:
            sort.append("vcodec:" + (VIDEO_CODECS[codec][1] if codec in VIDEO_CODECS else codec))
    if audio:
        sort.append("acodec:" + audio)
    if res_key == "audio":
        alts = [f"bestaudio{lang_filter}", "bestaudio"]
    else:
        alts = []
        extras = [c for c in extra_langs if c != lang][:4] if lang else []
        # Fehlt einem Video eine der Sprachen, greift die nächste Kombination mit weniger.
        for n in range(len(extras), 0, -1):
            for combo in itertools.combinations(extras, n):
                alts.append(f"bestvideo+bestaudio{lang_filter}"
                            + "".join(f"+bestaudio[language^={c}]" for c in combo))
        alts += [f"bestvideo+bestaudio{lang_filter}", "bestvideo+bestaudio", "best"]
    return "/".join(dict.fromkeys(alts)), ",".join(sort)


def bulk_video(formats, res_key, codec):
    """Welche Bildspur nimmt yt-dlp mit der Sortierung aus build_bulk_selection()?"""
    height = res_height(res_key)
    rank = codec_rank(codec) if codec else 9

    def key(f):
        h = min(format_dims(f))
        r = codec_rank(video_codec(f))
        return ((1, h) if not height or h <= height else (0, -h),
                round(_num0(f.get("fps"))),
                (1, r) if r <= rank else (0, -r), _known_size(f) > 0, _num0(f.get("tbr")))
    return max((f for f in formats if stream_kind(f) == "video"), key=key, default=None)


def version_of(f):
    """(Auflösung, Codec) einer Bildspur, z. B. (720, "vp9")."""
    return size_class(format_dims(f)), video_codec(f)


def bulk_size(formats, res_key, codec, audio, lang):
    """Wie groß wird dieses Video mit der Auswahl? (Bytes, 0 = unbekannt)"""
    af = pick_audio_stream(formats, audio, lang) or pick_audio_stream(formats, audio, "") \
        or pick_audio_stream(formats, "", lang) or pick_audio_stream(formats, "", "")
    a_size = _known_size(af) if af else 0
    if res_key == "audio":
        return a_size
    video = bulk_video(formats, res_key, codec)
    v_size = _known_size(video) if video else 0
    return v_size + a_size if v_size and a_size else 0


# --------------------------------------------------------------------------
# Worker: Video-/Kanal-Informationen holen (yt-dlp -J)
# --------------------------------------------------------------------------
class YtdlpThread(QThread):
    """Basis aller Worker: hält den laufenden yt-dlp-Prozess und kann ihn beenden."""

    def __init__(self):
        super().__init__()
        self._stop = False
        self._proc = None

    def stop(self):
        self._stop = True
        kill_ytdlp(self._proc)

    def _set_proc(self, proc):
        self._proc = proc
        if self._stop:      # stop() kam genau während des Prozessstarts
            kill_ytdlp(proc)


class InfoWorker(YtdlpThread):
    ok = pyqtSignal(dict, str)   # daten, mode
    fail = pyqtSignal(str, str)  # meldung, mode

    def __init__(self, url, cookie_path, mode, flat=True):
        super().__init__()
        self.url = url
        self.cookie_path = cookie_path
        self.mode = mode
        self.flat = flat

    def run(self):
        args = [YTDLP, "--no-warnings"]
        args += cookie_args(self.cookie_path)
        if self.flat:
            args += ["--flat-playlist"]
            args += youtube_lang_args(self.url)
        if is_single_video_url(self.url):
            args += ["--no-playlist"]
        args += ["-J", "--", self.url]
        try:
            self._set_proc(start_ytdlp(args))
            out, err = self._proc.communicate()
        except Exception as exc:  # z. B. yt-dlp nicht da
            if not self._stop:
                self.fail.emit(str(exc), self.mode)
            return
        if self._stop:
            return
        if self._proc.returncode != 0:
            self.fail.emit(
                clean_error(err) or f"yt-dlp endete mit Code {self._proc.returncode}",
                self.mode,
            )
            return
        try:
            data = json.loads(out)
        except Exception as exc:
            self.fail.emit(f"yt-dlp-Antwort nicht lesbar: {exc}", self.mode)
            return
        if not isinstance(data, dict):
            self.fail.emit("yt-dlp hat zu diesem Link nichts gefunden.", self.mode)
            return
        self.ok.emit(data, self.mode)


# --------------------------------------------------------------------------
# Worker: Upload-Daten der Kanal-Videos holen und Zeitraum filtern
# --------------------------------------------------------------------------
def _progress_hint(checked, oldest):
    hint = f"Prüfe Upload-Daten … {checked} Videos"
    if oldest:
        hint += f", bis {fmt_date(oldest)}"
    return hint


def _chunk_is_old(chunk, cache, von):
    """Stopp-Regel: voller Stapel und alle bekannten Daten < 'von'."""
    known = [cache.get(_entry_id(e), "") for e in chunk]
    known = [d for d in known if _valid_date(d)]
    return bool(known) and all(d < von for d in known)


class DateScanWorker(YtdlpThread):
    progress = pyqtSignal(int, str)   # geprüft, Hinweistext (ohne fiktive Gesamtzahl)
    # treffer, ohne_datum(geprüft), abgebrochen, früh_gestoppt, geprüft, gesamt
    done = pyqtSignal(list, int, bool, bool, int, int)

    def __init__(self, entries, von, bis, cookie_path, early_stop):
        super().__init__()
        self.entries = entries          # Liste von dicts (id, url, title, duration)
        self.von = von                  # 'YYYYMMDD'
        self.bis = bis                  # 'YYYYMMDD'
        self.cookie_path = cookie_path
        self.early_stop = early_stop    # Kanal: neueste zuerst -> abbrechen möglich

    def run(self):
        cache = load_date_cache()
        total = len(self.entries)
        stop_early = False
        b = 0
        oldest = ""
        while b < total and not self._stop:
            batch = self.entries[b:b + DATE_BATCH]
            need = [e for e in batch if not _valid_date(cache.get(_entry_id(e), ""))]
            vids = [_entry_id(e) for e in need if _entry_id(e)]
            if vids:
                found = fetch_upload_dates(vids, self.cookie_path,
                                           stop_cb=lambda: self._stop,
                                           proc_cb=self._set_proc)
                cache.update(found)
                if self._stop:
                    break
            b = min(b + DATE_BATCH, total)
            for e in batch:
                dat = cache.get(_entry_id(e), "")
                if _valid_date(dat) and (not oldest or dat < oldest):
                    oldest = dat
            self.progress.emit(b, _progress_hint(b, oldest))
            if self.early_stop and len(batch) == DATE_BATCH:
                # Kanal-Videoliste ist neueste-zuerst. Erst stoppen, wenn ein
                #   VOLLER Stapel komplett älter als 'von' ist – ein oben
                #   angepinntes altes Video darf den Lauf nicht abbrechen.
                if _chunk_is_old(batch, cache, self.von):
                    stop_early = True
                    break
            if b % (DATE_BATCH * 5) == 0:
                save_date_cache(cache)
        save_date_cache(cache)

        abgebrochen = self._stop
        # Nur die tatsächlich bearbeiteten Einträge auswerten (bei Abbruch
        #   bzw. frühem Stopp nach dem ersten zu alten Video).
        scope = self.entries[:b]
        results = []
        unknown = 0
        for e in scope:
            dat = cache.get(_entry_id(e), "")
            if _valid_date(dat):
                if self.von <= dat <= self.bis:
                    e2 = dict(e)
                    e2["upload_date"] = dat
                    results.append(e2)
            else:
                unknown += 1
        self.done.emit(results, unknown, abgebrochen, stop_early, b, total)


class ChannelScanWorker(YtdlpThread):
    """Kanal-Videos seitenweise (neueste zuerst) laden und Zeitraum filtern.

    Lädt die Kanal-Liste in Blöcken (PAGE_SIZE) über yt-dlp --playlist-items a-b
    und prüft die Upload-Daten parallel. Ein voller 6er-Stapel komplett älter
    als 'von' beendet den Lauf (die nächste Seite wird gar nicht mehr geholt).
    """
    progress = pyqtSignal(int, str)   # geprüft, Hinweistext
    fail = pyqtSignal(str)
    # treffer, ohne_datum, abgebrochen, früh_gestoppt, geprüft, gesamt(bekannt oder 0),
    # alle geladenen Einträge, Kanal-/Playlist-Titel
    done = pyqtSignal(list, int, bool, bool, int, int, list, str)
    single = pyqtSignal(dict)         # Link war doch ein Einzelvideo -> dessen Daten

    def __init__(self, url, von, bis, cookie_path, early_stop=True, page_size=PAGE_SIZE):
        super().__init__()
        self.url = url
        self.von = von
        self.bis = bis
        self.cookie_path = cookie_path
        self.early_stop = early_stop
        self.page_size = page_size
        self.total_known = 0
        self.complete = False
        self.list_error = ""   # Fehler beim Nachladen weiterer Seiten

    def _fetch_page(self, start, end):
        """Eine Listing-Seite holen -> (data, fehlertext)."""
        args = [YTDLP, "--no-warnings"]
        args += cookie_args(self.cookie_path)
        args += ["--flat-playlist"]
        args += youtube_lang_args(self.url)
        args += ["--playlist-items", f"{start}-{end}", "-J", "--", self.url]
        try:
            self._set_proc(start_ytdlp(args))
            out, err = self._proc.communicate()
        except Exception as exc:
            return None, str(exc)
        if self._stop:
            return None, ""
        if self._proc.returncode != 0:
            return None, clean_error(err) or f"yt-dlp endete mit Code {self._proc.returncode}"
        try:
            data = json.loads(out)
        except Exception as exc:
            return None, f"yt-dlp-Antwort nicht lesbar: {exc}"
        if not isinstance(data, dict):
            return None, "yt-dlp hat zu diesem Link nichts gefunden."
        return data, ""

    def run(self):
        cache = load_date_cache()
        all_entries = []
        seen = set()
        title = ""
        next_start = 1
        processed = 0
        checked = 0
        oldest = ""
        aborted = False
        stopped_early = False
        list_ts = time.time()   # Alter der Liste; bleibt beim Lesen aus dem Cache erhalten
        cc = load_channel_cache().get(self.url)
        if cc and (time.time() - float(cc.get("ts") or 0) < CHANNEL_CACHE_TTL):
            list_ts = float(cc["ts"])
            all_entries = [dict(e) for e in cc.get("entries") or [] if e.get("id")]
            seen = {e["id"] for e in all_entries}
            title = cc.get("title") or ""
            self.complete = bool(cc.get("complete"))
            self.total_known = int(cc.get("total") or 0)
            next_start = len(all_entries) + 1
            if all_entries:
                self.progress.emit(0, f"Kanal-Liste aus Cache ({len(all_entries)} Videos)")

        def check_range(entries):
            nonlocal processed, checked, oldest, aborted, stopped_early
            for i in range(0, len(entries), DATE_BATCH):
                if self._stop:
                    aborted = True
                    return
                chunk = entries[i:i + DATE_BATCH]
                need = [e for e in chunk if not _valid_date(cache.get(_entry_id(e), ""))]
                vids = [_entry_id(e) for e in need if _entry_id(e)]
                if vids:
                    found = fetch_upload_dates(vids, self.cookie_path,
                                               stop_cb=lambda: self._stop,
                                               proc_cb=self._set_proc)
                    cache.update(found)
                    if self._stop:
                        aborted = True
                        return
                processed += len(chunk)
                checked = processed
                for e in chunk:
                    dat = cache.get(_entry_id(e), "")
                    if _valid_date(dat) and (not oldest or dat < oldest):
                        oldest = dat
                self.progress.emit(checked, _progress_hint(checked, oldest))
                if self.early_stop and len(chunk) == DATE_BATCH:
                    if _chunk_is_old(chunk, cache, self.von):
                        stopped_early = True
                        return
                if checked % (DATE_BATCH * 10) == 0:
                    save_date_cache(cache)

        while True:
            if processed < len(all_entries):
                check_range(all_entries[processed:])
                if aborted or stopped_early:
                    break
            if self._stop:
                aborted = True
                break
            if self.complete:
                break
            end = next_start + self.page_size - 1
            data, err = self._fetch_page(next_start, end)
            if self._stop:
                aborted = True
                break
            if err:
                if not all_entries:
                    save_date_cache(cache)
                    self.fail.emit(err)
                    return
                self.list_error = err
                break  # Nachladen fehlgeschlagen: mit dem bisherigen Stand weiter
            if "entries" not in data and not all_entries:
                self.single.emit(data)
                return
            if not title:
                title = data.get("title") or ""
            if data.get("playlist_count"):
                self.total_known = int(data.get("playlist_count"))
            page_entries = entries_from_flat_playlist(data)
            new = []
            for e in page_entries:
                if e["id"] not in seen:
                    seen.add(e["id"])
                    new.append(e)
            if not page_entries or not new:
                self.complete = True
                break
            all_entries.extend(new)
            next_start += len(new)
            if len(data.get("entries") or []) < self.page_size:
                self.complete = True

        save_date_cache(cache)
        # Abgelaufene Listen dabei gleich entfernen, sonst wächst die Datei endlos.
        listing = {
            u: c for u, c in load_channel_cache().items()
            if time.time() - float(c.get("ts") or 0) < CHANNEL_CACHE_TTL
        }
        listing[self.url] = {
            "ts": list_ts, "title": title, "entries": all_entries,
            "complete": self.complete, "total": self.total_known,
        }
        save_channel_cache(listing)

        scope = all_entries[:processed]
        results = []
        unknown = 0
        for e in scope:
            dat = cache.get(_entry_id(e), "")
            if _valid_date(dat):
                if self.von <= dat <= self.bis:
                    e2 = dict(e)
                    e2["upload_date"] = dat
                    results.append(e2)
            else:
                unknown += 1
        self.done.emit(results, unknown, aborted, stopped_early, processed,
                       self.total_known, all_entries, title)


class FormatScanWorker(YtdlpThread):
    """Formate weniger Videos lesen (Stichprobe, drei yt-dlp nebeneinander)."""
    found = pyqtSignal(str, list)     # adresse, Formate
    PARALLEL = 3

    def __init__(self, entries, cookies):
        super().__init__()
        self.entries = list(entries)
        self.cookies = cookies
        self._procs = []

    def stop(self):
        self._stop = True
        for proc in list(self._procs):
            kill_ytdlp(proc)

    def run(self):
        with tempfile.TemporaryDirectory(prefix="ytformate_") as tmp, \
                ThreadPoolExecutor(max_workers=self.PARALLEL) as ex:
            for i in range(self.PARALLEL):
                part = self.entries[i::self.PARALLEL]
                if part:
                    ex.submit(self._scan, part, self._own_cookies(tmp, i))

    def _own_cookies(self, tmp, i):
        """yt-dlp schreibt die Cookie-Datei zurück: jeder Prozess braucht eine eigene."""
        if not self.cookies or self.cookies.startswith("browser:"):
            return self.cookies
        path = os.path.join(tmp, f"cookies{i}.txt")
        shutil.copyfile(self.cookies, path)
        os.chmod(path, 0o600)
        return path

    def _scan(self, entries, cookies):
        urls = {e["url"] for e in entries}
        by_id = {e["id"]: e["url"] for e in entries}
        proc = start_ytdlp(
            [YTDLP, "--no-warnings", "-i", "--no-playlist", "--ignore-no-formats-error",
             *cookie_args(cookies), "-j", "--", *[e["url"] for e in entries]],
            stderr=subprocess.DEVNULL)
        self._procs.append(proc)
        if self._stop:
            kill_ytdlp(proc)
        for line in proc.stdout:
            try:
                data = json.loads(line)
            except ValueError:
                continue
            url = data.get("original_url")
            url = url if url in urls else by_id.get(data.get("id"))
            if url and not self._stop:
                self.found.emit(url, slim_formats(data.get("formats")))
        proc.wait()


# --------------------------------------------------------------------------
# Worker: Download mit gewähltem Format (-f <format_id>)
# --------------------------------------------------------------------------
class DownloadWorker(YtdlpThread):
    line = pyqtSignal(str)
    item = pyqtSignal(int, int, str)      # nr, anzahl, titel
    item_progress = pyqtSignal(int, int)  # nr, 0..100
    item_info = pyqtSignal(int, str)      # nr, Statustext (Tempo, Zusammenführen …)
    item_error = pyqtSignal(int, str)     # nr, letzte Fehlermeldung
    item_done = pyqtSignal(int, bool)     # nr, erfolgreich
    item_note = pyqtSignal(int, str)      # nr, Hinweis zu einem fertigen Download
    item_skipped = pyqtSignal(int)        # nr, einzeln abgebrochen
    done = pyqtSignal(int, int)           # erfolgreich, fehler

    PROGRESS_RE = re.compile(
        r"\[download\]\s+([0-9]+(?:\.[0-9]+)?)%"
        r"(?:.*?\sat\s+([0-9.]+\s*\w+/s)(?:\s+ETA\s+([0-9:]+))?)?"
    )
    FILE_RE = re.compile(
        r"\[download\] (?:Destination: (.+)|(.+) has already been downloaded)$"
    )
    FORMATS_RE = re.compile(r"Downloading \d+ format\(s\): (\S+)")
    SUBS_FOUND_RE = re.compile(r"^\[info\] .*: Downloading subtitles: (.+)$")
    SUBS_FAILED_RE = re.compile(r"Unable to download video subtitles for '([^']+)'")
    SUB_EXTS = (".vtt", ".srt", ".ttml", ".ass", ".lrc", ".json3", ".srv1", ".srv2", ".srv3")
    PHASES = {
        "[Merger]": "führt zusammen …",
        "[ExtractAudio]": "wandelt um …",
        "[EmbedSubtitle]": "bettet Untertitel ein …",
        "[EmbedThumbnail]": "bettet ein …",
        "[Metadata]": "bettet ein …",
    }

    def __init__(self, jobs):
        super().__init__()
        self.jobs = list(jobs)            # Liste (titel, yt-dlp-Argumente)
        self._lock = threading.Lock()
        self._closed = False
        self._skipped = set()             # Nummern einzeln abgebrochener Downloads
        self._current = 0

    def skip(self, nr):
        """Nur diesen Download abbrechen; die übrigen laufen weiter. True, wenn er gerade läuft."""
        with self._lock:
            self._skipped.add(nr)
            running = nr == self._current
        if running:
            kill_ytdlp(self._proc)
        return running

    def add_jobs(self, jobs):
        """Weitere Downloads anhängen; False, wenn der Worker gerade endet."""
        with self._lock:
            if self._closed or self._stop:
                return False
            self.jobs.extend(jobs)
            return True

    def _next_job(self, index):
        with self._lock:
            if self._stop or index >= len(self.jobs):
                self._closed = True
                return None, 0
            return self.jobs[index], len(self.jobs)

    def run(self):
        ok = fail = nr = 0
        while True:
            job, count = self._next_job(nr)
            if job is None:
                break
            nr += 1
            title, args = job
            with self._lock:
                self._current = nr
                skipped = nr in self._skipped
            if skipped:
                self.item_skipped.emit(nr)
                continue
            self.item.emit(nr, count, title)
            self.item_progress.emit(nr, 0)
            self.line.emit("$ " + " ".join(shlex.quote(a) for a in args))
            try:
                self._set_proc(start_ytdlp(args, stderr=subprocess.STDOUT))
            except Exception as exc:
                self.line.emit(f"FEHLER beim Start: {exc}")
                self.item_error.emit(nr, str(exc))
                fail += 1
                self.item_done.emit(nr, False)
                continue
            if nr in self._skipped:     # Abbruch kam genau während des Starts
                kill_ytdlp(self._proc)
            got_subs, refused = self._follow_output(nr)
            rc = self._proc.wait()
            if self._stop:
                break
            if rc != 0 and nr in self._skipped:
                self.line.emit(f"abgebrochen: {title}")
                self.item_skipped.emit(nr)
                continue
            self.item_done.emit(nr, rc == 0)
            if rc == 0:
                ok += 1
                self.line.emit(f"✓ fertig: {title}")
                wanted = split_langs(args[args.index("--sub-langs") + 1]) if "--sub-langs" in args else []
                missing = [c for c in wanted
                           if re.fullmatch(r"[A-Za-z0-9-]+", c) and c not in got_subs]
                absent = [c for c in missing if c not in refused]
                notes = []
                if refused:
                    notes.append("Untertitel von YouTube abgelehnt: " + ", ".join(sorted(refused)))
                if absent:
                    notes.append("ohne Untertitel " + ", ".join(absent))
                if notes:
                    self.item_note.emit(nr, "; ".join(notes))
            else:
                fail += 1
                self.line.emit(f"✗ fehlgeschlagen (Code {rc}): {title}")
        with self._lock:
            self._closed = True
        self.done.emit(ok, fail)

    def _follow_output(self, nr):
        """Ausgabe mitlesen: Protokoll, Fortschritt über alle Spuren, Arbeitsschritt."""
        streams = 1       # Video + Ton getrennt = 2 Dateien, zusammen 100 %
        finished = -1     # Nummer der laufenden Datei (0-basiert)
        is_sub = False
        subs = set()      # tatsächlich geladene Untertitelsprachen
        refused = set()   # vorhanden, aber vom Server abgelehnt (429)
        for raw in self._proc.stdout:
            raw = raw.rstrip("\r\n")
            if not raw:
                continue
            m = self.PROGRESS_RE.search(raw)
            if m:
                pct = float(m.group(1))
                if pct >= 100:
                    self.line.emit(raw)
                if not is_sub:
                    total = (max(0, finished) + pct / 100.0) / streams
                    self.item_progress.emit(nr, min(100, int(total * 100)))
                    if m.group(2) and pct < 100:
                        eta = f", noch {m.group(3)}" if m.group(3) else ""
                        self.item_info.emit(nr, m.group(2) + eta)
                continue
            self.line.emit(raw)
            m = self.SUBS_FOUND_RE.search(raw)
            if m:
                subs.update(split_langs(m.group(1)))
                continue
            m = self.SUBS_FAILED_RE.search(raw)
            if m:
                subs.discard(m.group(1))
                refused.add(m.group(1))
                continue
            m = self.FORMATS_RE.search(raw)
            if m:
                streams = m.group(1).count("+") + 1
                continue
            m = self.FILE_RE.search(raw)
            if m:
                is_sub = (m.group(1) or m.group(2)).endswith(self.SUB_EXTS)
                if not is_sub:
                    finished = min(finished + 1, streams - 1)
                continue
            if raw.startswith("ERROR:"):
                self.item_error.emit(nr, raw)
                continue
            phase = self.PHASES.get(raw.split(" ", 1)[0])
            if phase:
                self.item_info.emit(nr, phase)
        return subs, refused


class CommandWorker(YtdlpThread):
    """Kurzer yt-dlp-Aufruf (Version, Aktualisierung) ohne die Oberfläche zu blockieren."""
    result = pyqtSignal(bool, str)

    def __init__(self, args):
        super().__init__()
        self.args = args

    def run(self):
        try:
            self._set_proc(start_ytdlp(self.args, stderr=subprocess.STDOUT))
            out, _ = self._proc.communicate()
        except Exception as exc:
            self.result.emit(False, str(exc))
            return
        if not self._stop:
            self.result.emit(self._proc.returncode == 0, out.strip())


# --------------------------------------------------------------------------
# URL-Eingabefeld mit Drag-&-Drop (Browser-Link / Thumbnail)
# --------------------------------------------------------------------------
class DropLineEdit(QLineEdit):
    def __init__(self, drop_callback, parent=None):
        super().__init__(parent)
        self._drop_callback = drop_callback
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        url, _ = url_from_mimedata(event.mimeData())
        if url:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        self._drop_callback(event.mimeData())
        event.acceptProposedAction()


# --------------------------------------------------------------------------
# Einstellungen-Dialog
# --------------------------------------------------------------------------
class SettingsDialog(QDialog):
    def __init__(self, opts, parent=None, updates_allowed=True):
        super().__init__(parent)
        self.setWindowTitle("Einstellungen")
        self._workers = set()
        self._updates_allowed = updates_allowed

        tabs = QTabWidget()
        tabs.addTab(self._tab_general(), "Allgemein")
        tabs.addTab(self._tab_download(), "Download")
        tabs.addTab(self._tab_access(), "Cookies && yt-dlp")

        buttons = QDialogButtonBox()
        self.btn_ok = buttons.addButton("OK", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Abbrechen", QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_reset = buttons.addButton("Standardwerte", QDialogButtonBox.ButtonRole.ResetRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.btn_reset.clicked.connect(lambda: self.set_options(OPTION_DEFAULTS))

        root = QVBoxLayout(self)
        root.addWidget(tabs)
        root.addWidget(buttons)
        self.set_options(opts)
        self._run_command(["--version"], self._on_version)

    # ---- Aufbau
    @staticmethod
    def _combo(items, tip=""):
        cb = QComboBox()
        for label, value in items:
            cb.addItem(label, value)
        cb.setToolTip(tip)
        return cb

    @staticmethod
    def _check(text, tip=""):
        chk = QCheckBox(text)
        chk.setToolTip(tip)
        return chk

    def _tab_general(self):
        self.auto_load = self._check(
            "Link nach dem Eingeben oder Einfügen automatisch laden",
            "Sobald im URL-Feld ein vollständiger Link steht, wird er geladen –\n"
            "ohne Klick auf „Laden“.")
        self.clipboard_watch = self._check(
            "YouTube-Link aus der Zwischenablage übernehmen",
            "Beim Wechsel in dieses Fenster wird ein kopierter YouTube-Link\n"
            "übernommen und geladen. Andere Adressen werden nicht beachtet.")
        self.auto_download = self._check(
            "Einzelvideo nach dem Laden sofort herunterladen",
            "Startet den Download mit der Vorauswahl, sobald die Formate geladen sind.\n"
            "Gilt nicht für Kanäle und Playlists.")
        self.remember_preset = self._check(
            "Vorauswahl für den nächsten Programmstart merken",
            "Audio, Video, Sprache und Auflösung bleiben auch nach dem Beenden erhalten.")
        self.start_height = self._combo(
            [("beste", 0), ("2160p (4K)", 2160), ("1440p", 1440), ("1080p (Full HD)", 1080),
             ("720p (HD)", 720), ("480p", 480), ("360p", 360)],
            "Gilt, solange im Hauptfenster keine andere Auflösung gewählt wurde.\n"
            "Hat ein Video sie nicht, wird die nächstkleinere genommen. Eine Änderung hier\n"
            "ersetzt die zuletzt im Hauptfenster gewählte Auflösung.")
        self.title_lang = self._combo(
            [("Deutsch", "de"), ("Englisch", "en"), ("Französisch", "fr"), ("Spanisch", "es"),
             ("Italienisch", "it"), ("wie von yt-dlp geliefert", "")],
            "Sprache der Videotitel in Kanal- und Playlist-Listen (nicht die Tonspur).")
        self.notify_done = self._check(
            "Benachrichtigung anzeigen", "Nur wenn dieses Fenster gerade nicht im Vordergrund ist.\n"
            "Unter Windows wird das Symbol in der Taskleiste hervorgehoben.")
        page = QWidget()
        form = QFormLayout(page)
        form.addRow("Laden:", self.auto_load)
        form.addRow("", self.clipboard_watch)
        form.addRow("", self.auto_download)
        form.addRow("Vorauswahl:", self.remember_preset)
        form.addRow("Voreingestellte Auflösung:", self.start_height)
        form.addRow("Titelsprache:", self.title_lang)
        form.addRow("Nach dem Download:", self.notify_done)
        return page

    def _tab_download(self):
        self.filename_template = self._combo(
            FILENAME_TEMPLATES,
            "Vorlage wählen oder eine eigene yt-dlp-Vorlage eintippen.\n"
            "Ohne [ID] gelten zwei Videos mit gleichem Titel als dieselbe Datei.")
        self.filename_template.setEditable(True)
        self.filename_template.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.filename_template.setMinimumWidth(380)
        self.channel_subdir = self._check(
            "Unterordner je Kanal anlegen", "Zielordner/Kanalname/Datei")
        self.merge_container = self._combo(
            [(label, value) for label, value, _tip in CONTAINERS],
            "Verpackung der Videodatei, dieselbe Auswahl wie im Hauptfenster.\n"
            "Es wird nur umverpackt, nicht neu kodiert.")
        self.audio_convert = self._combo(
            [("Original behalten", ""), ("MP3", "mp3"), ("M4A (AAC)", "m4a"), ("Opus", "opus")],
            "Gilt bei „kein Video (nur Audio)“. MP3 spielt überall, kostet durch das\n"
            "Umwandeln aber etwas Qualität.")
        self.embed_metadata = self._check(
            "Titel, Kanal, Datum und Kapitel in die Datei schreiben")
        self.embed_thumbnail = self._check(
            "Vorschaubild als Titelbild einbetten",
            "WebM kann kein Titelbild enthalten: solche Videos werden als .mkv,\n"
            "Tonspuren als .opus gespeichert (ohne Qualitätsverlust).")
        self.subs_mode = self._combo(
            SUBTITLE_MODES,
            "Die Sprachen lassen sich bequemer im Hauptfenster anhaken\n"
            "(Knopf „Untertitel“, sobald ein Video geladen ist).")
        self.subs_langs = QLineEdit()
        self.subs_langs.setToolTip("Sprachkürzel mit Komma, z. B. de,en")
        self.subs_auto = self._check(
            "sonst automatisch erzeugte nehmen",
            "Viele Videos haben nur automatisch erzeugte Untertitel. YouTube lehnt deren\n"
            "Abruf manchmal ab; das Video wird dann ohne diese Sprache geladen.")
        self.rate_limit = QDoubleSpinBox()
        self.rate_limit.setRange(0.0, 1000.0)
        self.rate_limit.setDecimals(1)
        self.rate_limit.setSingleStep(0.5)
        self.rate_limit.setSuffix(" MiB/s")
        self.rate_limit.setSpecialValueText("unbegrenzt")
        self.extra_args = QLineEdit()
        self.extra_args.setPlaceholderText("z. B. --sponsorblock-remove sponsor")
        self.extra_args.setToolTip("Werden an jeden Download-Aufruf von yt-dlp angehängt.")
        self.subs_mode.currentIndexChanged.connect(self._sync_enabled)

        page = QWidget()
        form = QFormLayout(page)
        form.addRow("Dateiname:", self.filename_template)
        form.addRow("", self.channel_subdir)
        form.addRow("Container (Videodatei):", self.merge_container)
        form.addRow("Nur-Audio speichern als:", self.audio_convert)
        form.addRow("Einbetten:", self.embed_metadata)
        form.addRow("", self.embed_thumbnail)
        form.addRow("Untertitel:", self.subs_mode)
        form.addRow("Untertitel-Sprachen:", self.subs_langs)
        form.addRow("", self.subs_auto)
        form.addRow("Geschwindigkeit höchstens:", self.rate_limit)
        form.addRow("Weitere yt-dlp-Optionen:", self.extra_args)
        return page

    def _tab_access(self):
        self.cookies_source = self._combo(
            [("aus einer Datei", "file"), ("direkt aus dem Browser", "browser")],
            "Wird nur benutzt, wenn im Hauptfenster „Cookies verwenden“ angehakt ist.")
        self.cookies_source.currentIndexChanged.connect(self._sync_enabled)
        self.cookies_file = QLineEdit()
        self.btn_cookies_file = QPushButton("Wählen…")
        self.btn_cookies_file.clicked.connect(self._choose_cookies)
        row = QHBoxLayout()
        row.addWidget(self.cookies_file, 1)
        row.addWidget(self.btn_cookies_file)
        self.cookies_browser = self._combo(
            [("Firefox", "firefox"), ("Google Chrome", "chrome"), ("Chromium", "chromium"),
             ("Brave", "brave"), ("Vivaldi", "vivaldi"), ("Opera", "opera"), ("Edge", "edge")])
        self.version_label = QLabel("wird ermittelt …")
        self.btn_update = QPushButton("Aktualisieren")
        self.btn_update.setToolTip(
            "Führt „yt-dlp -U“ aus. Hilft oft, wenn YouTube-Downloads plötzlich fehlschlagen.")
        self.btn_update.clicked.connect(self._update_ytdlp)
        if not self._updates_allowed:
            self.btn_update.setEnabled(False)
            self.btn_update.setToolTip("Erst möglich, wenn kein Laden und kein Download läuft.")
        vrow = QHBoxLayout()
        vrow.addWidget(self.version_label, 1)
        vrow.addWidget(self.btn_update)
        page = QWidget()
        form = QFormLayout(page)
        self.btn_cookie_help = QPushButton("Wozu Cookies?")
        self.btn_cookie_help.clicked.connect(lambda: HelpDialog(self, "Cookies").exec())
        crow = QHBoxLayout()
        crow.addWidget(self.cookies_source)
        crow.addStretch(1)
        crow.addWidget(self.btn_cookie_help)
        form.addRow("Cookies:", crow)
        form.addRow("Cookie-Datei:", row)
        form.addRow("Browser:", self.cookies_browser)
        form.addRow("yt-dlp:", vrow)
        return page

    # ---- Werte
    def set_options(self, opts):
        for key in OPTION_DEFAULTS:
            field, value = getattr(self, key), opts[key]
            if isinstance(field, QCheckBox):
                field.setChecked(value)
            elif isinstance(field, QDoubleSpinBox):
                field.setValue(value)
            elif isinstance(field, QLineEdit):
                field.setText(value)
            else:
                i = field.findData(value)
                if i < 0 and field.isEditable():
                    field.setEditText(value)
                else:
                    field.setCurrentIndex(max(0, i))
        self._sync_enabled()

    def options(self):
        opts = {}
        for key in OPTION_DEFAULTS:
            field = getattr(self, key)
            if isinstance(field, QCheckBox):
                opts[key] = field.isChecked()
            elif isinstance(field, QDoubleSpinBox):
                opts[key] = field.value()
            elif isinstance(field, QLineEdit):
                opts[key] = field.text().strip()
            elif field.isEditable() and field.findText(field.currentText()) < 0:
                opts[key] = field.currentText().strip()      # eigene Vorlage
            elif field.isEditable():
                opts[key] = field.itemData(field.findText(field.currentText()))
            else:
                opts[key] = field.currentData()
        return opts

    def _sync_enabled(self, *_):
        if not hasattr(self, "cookies_browser"):
            return      # Aufbau noch nicht fertig
        subs = bool(self.subs_mode.currentData())
        self.subs_langs.setEnabled(subs)
        self.subs_auto.setEnabled(subs)
        browser = self.cookies_source.currentData() == "browser"
        self.cookies_file.setEnabled(not browser)
        self.btn_cookies_file.setEnabled(not browser)
        self.cookies_browser.setEnabled(browser)

    def _choose_cookies(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Cookie-Datei wählen", self.cookies_file.text(),
            "Cookie-Dateien (*.txt);;Alle Dateien (*)")
        if path:
            self.cookies_file.setText(path)

    def accept(self):
        opts = self.options()
        try:
            split_args(opts["extra_args"])
        except ValueError:
            QMessageBox.warning(self, "Weitere yt-dlp-Optionen",
                                "In den Optionen fehlt ein schließendes Anführungszeichen.")
            return
        tmpl = opts["filename_template"]
        if tmpl and not re.search(r"%\([^)]+\)", tmpl):
            QMessageBox.warning(
                self, "Dateiname",
                "Die Vorlage enthält keinen Platzhalter wie %(title)s – alle Videos "
                "bekämen denselben Dateinamen.")
            return
        super().accept()

    # ---- yt-dlp-Version / Aktualisierung
    def _run_command(self, args, slot):
        w = CommandWorker([YTDLP] + args)
        self._workers.add(w)
        w.result.connect(slot)
        w.finished.connect(lambda: self._workers.discard(w))
        w.start()

    def _on_version(self, ok, text):
        self.version_label.setText(f"Version {text}" if ok else "Version nicht lesbar")

    def _update_ytdlp(self):
        self.btn_update.setEnabled(False)
        self.btn_ok.setEnabled(False)
        self.version_label.setText("wird aktualisiert …")
        self._run_command(["-U"], self._on_updated)

    def _on_updated(self, ok, text):
        self.btn_update.setEnabled(True)
        self.btn_ok.setEnabled(True)
        show = QMessageBox.information if ok else QMessageBox.warning
        show(self, "yt-dlp aktualisieren", text[-1500:] or "Keine Ausgabe von yt-dlp.")
        self._run_command(["--version"], self._on_version)

    def done(self, result):
        if not self.btn_ok.isEnabled():
            return      # Aktualisierung läuft: nicht mittendrin abbrechen
        for w in list(self._workers):
            w.stop()
            w.wait(3000)
        super().done(result)


# --------------------------------------------------------------------------
# Untertitel-Auswahl für das geladene Video
# --------------------------------------------------------------------------
SUBTITLE_MODES = (
    ("keine", ""),
    ("ins Video einbetten (im VLC umschaltbar)", "embed"),
    ("als eigene Datei daneben", "file"),
)


VLC_PLUGIN_DIRS = ("/usr/lib/vlc/plugins", "/usr/lib64/vlc/plugins",
                   "/usr/lib/x86_64-linux-gnu/vlc/plugins",
                   "/usr/lib/aarch64-linux-gnu/vlc/plugins")
VLC_PACKAGE = "vlc-plugin-freetype"


def vlc_hint():
    """(Hinweistext, fehlt): VLC zeichnet Untertitel nur mit seinem Freetype-Modul.

    Manjaro/Arch liefern es als eigenes Paket, andere Systeme meist gleich mit.
    """
    if not sys.platform.startswith("linux"):
        return "", False        # dort bringt VLC das Modul immer mit
    need = f"VLC zeigt Untertitel nur mit dem Zusatzpaket {VLC_PACKAGE} an"
    command = f"sudo pacman -S {VLC_PACKAGE}"
    dirs = [d for d in VLC_PLUGIN_DIRS if os.path.isdir(d)]
    if any(os.path.exists(os.path.join(d, "text_renderer", "libfreetype_plugin.so")) for d in dirs):
        return f"Hinweis: {need}. Hier ist es installiert ✓", False
    if dirs:
        return (f"⚠ {need}. Es fehlt auf diesem Rechner! Im Terminal eingeben: {command}  "
                "– danach VLC neu starten."), True
    return f"Hinweis: {need} (Manjaro/Arch: {command}).", False


def show_vlc_hint(label):
    text, missing = vlc_hint()
    label.setText(text)
    label.setStyleSheet("background: #ffe2b8; color: #7a2e00; border: 1px solid #d9822b;"
                        " border-radius: 4px; padding: 4px; font-weight: bold;" if missing else "")


def vlc_hint_label():
    label = QLabel()
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    show_vlc_hint(label)
    if not label.text():
        label.hide()
    return label


class SubtitleDialog(QDialog):
    KINDS = {
        "manual": "vom Kanal",
        "auto": "automatisch erzeugt",
        "translated": "automatisch übersetzt",
        "missing": "bei diesem Video nicht vorhanden",
        "any": "falls vorhanden",
    }

    def __init__(self, subs, opts, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Untertitel wählen")
        self.resize(460, 480)
        chosen = split_langs(opts["subs_langs"]) if opts["subs_mode"] else []
        known = {code for code, _name, _kind in subs}
        subs = [(c, lang_name(c), "missing") for c in chosen if c not in known] + subs

        self.search = QLineEdit()
        self.search.setPlaceholderText("Sprache suchen …")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.auto_chk = QCheckBox("Auch automatisch erzeugte und übersetzte")
        self.auto_chk.setToolTip(
            "Automatisch übersetzte Untertitel lehnt YouTube häufig ab. Das Video wird\n"
            "dann trotzdem geladen, nur ohne diese Sprache.")
        self.auto_chk.setChecked(opts["subs_auto"])
        self.auto_chk.toggled.connect(self._filter)

        self.list = QListWidget()
        # Angehakte zuerst, danach vom Kanal / erzeugt / übersetzt
        for code, name, kind in sorted(subs, key=lambda t: t[0] not in chosen):
            it = QListWidgetItem(f"{name}  –  {self.KINDS[kind]}")
            it.setData(Qt.ItemDataRole.UserRole, (code, kind))
            it.setToolTip(f"Sprachkürzel: {code}")
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable
                        | Qt.ItemFlag.ItemIsSelectable)
            it.setCheckState(
                Qt.CheckState.Checked if code in chosen else Qt.CheckState.Unchecked)
            self.list.addItem(it)
        self.list.itemActivated.connect(self._toggle)
        self.empty_label = QLabel()
        self.empty_label.setWordWrap(True)

        self.mode = QComboBox()
        for label, value in SUBTITLE_MODES[1:]:
            self.mode.addItem(label, value)
        self.mode.setCurrentIndex(max(0, self.mode.findData(opts["subs_mode"])))
        form = QFormLayout()
        form.addRow("Speichern:", self.mode)

        buttons = QDialogButtonBox()
        buttons.addButton("OK", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Abbrechen", QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_none = buttons.addButton("Keine", QDialogButtonBox.ButtonRole.ResetRole)
        self.btn_none.setToolTip("Alle Häkchen entfernen")
        self.btn_none.clicked.connect(self._clear)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(self.search)
        root.addWidget(self.list, 1)
        root.addWidget(self.empty_label)
        root.addWidget(self.auto_chk)
        root.addLayout(form)
        self.vlc_label = vlc_hint_label()
        root.addWidget(self.vlc_label)
        root.addWidget(buttons)
        self._filter()

    def _items(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def _filter(self, *_):
        text = self.search.text().strip().casefold()
        visible = 0
        for it in self._items():
            code, kind = it.data(Qt.ItemDataRole.UserRole)
            show = (text in it.text().casefold() or text == code.casefold()) and (
                self.auto_chk.isChecked() or kind in ("manual", "missing", "any"))
            it.setHidden(not show)
            visible += show
        self.empty_label.setVisible(not visible)
        if text:
            self.empty_label.setText("Keine passende Sprache gefunden.")
        elif self.list.count():
            self.empty_label.setText("Der Kanal hat keine eigenen Untertitel hinterlegt.")
        else:
            self.empty_label.setText("Dieses Video hat keine Untertitel.")

    @staticmethod
    def _toggle(item):
        on = item.checkState() == Qt.CheckState.Checked
        item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)

    def _clear(self):
        for it in self._items():
            it.setCheckState(Qt.CheckState.Unchecked)

    def options(self):
        """Änderungen für die Einstellungen (nichts angehakt = keine Untertitel)."""
        langs = []
        for it in self._items():
            code, kind = it.data(Qt.ItemDataRole.UserRole)
            allowed = self.auto_chk.isChecked() or kind in ("manual", "missing", "any")
            if allowed and it.checkState() == Qt.CheckState.Checked:
                langs.append(code)
        if not langs:
            return {"subs_mode": ""}
        return {"subs_mode": self.mode.currentData(), "subs_langs": ",".join(langs),
                "subs_auto": self.auto_chk.isChecked()}


# Farbe je Bereich: Rahmen und Titel kräftig, Fläche nur getönt
PANEL_COLORS = {
    "panel_link": "#5b6b7d",
    "panel_channel": "#1f6fb2",
    "panel_formats": "#7a4fb5",
    "panel_downloads": "#1b7f3b",
    "panel_log": "#96660f",
}


def mix(base, accent, share):
    """Farbe zwischen base und accent (share = Anteil von accent) als '#rrggbb'."""
    a, b = QColor(base), QColor(accent)
    return QColor(*(round(x + (y - x) * share) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))).name()


def style_panel(widget, name):
    """Bereich einfärben; vom Fensterhintergrund abgeleitet, passt so auch zu dunklen Designs."""
    accent = PANEL_COLORS[name]
    window = widget.palette().color(QPalette.ColorRole.Window)
    fill, border = mix(window, accent, 0.13), mix(window, accent, 0.65)
    widget.setObjectName(name)
    box = f"background: {fill}; border: 2px solid {border}; border-radius: 6px;"
    if isinstance(widget, QGroupBox):
        widget.setStyleSheet(
            f"QGroupBox#{name} {{ {box} margin-top: 12px; padding-top: 10px; }}"
            f"QGroupBox#{name}::title {{ subcontrol-origin: margin; subcontrol-position: top left;"
            f" left: 12px; padding: 3px 12px; border-radius: 4px; background: {accent}; color: white; }}"
        )
        font = widget.font()
        font.setBold(True)
        widget.setFont(font)
        plain = QApplication.font()
        for child in widget.findChildren(QWidget):      # nur der Titel soll fett sein
            if not child.testAttribute(Qt.WidgetAttribute.WA_SetFont):
                child.setFont(plain)
    else:
        widget.setStyleSheet(f"QFrame#{name} {{ {box} }}")


class GripHandle(QSplitterHandle):
    """Sichtbarer Griff: Punkte in der Mitte, unter der Maus farbig."""

    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setToolTip("Ziehen, um die Bereiche größer oder kleiner zu machen")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)      # neu zeichnen bei Maus darüber

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        pal = self.palette()
        mid = self.rect().center()
        if self.underMouse():
            p.setBrush(pal.color(QPalette.ColorRole.Highlight))
            p.drawRoundedRect(self.rect().adjusted(2, 1, -2, -1), 4, 4)
            p.setBrush(pal.color(QPalette.ColorRole.HighlightedText))
        else:
            p.setBrush(QColor(mix(pal.color(QPalette.ColorRole.Window),
                                  pal.color(QPalette.ColorRole.WindowText), 0.55)))
        for i in range(-3, 4):
            p.drawEllipse(mid.x() + i * 11 - 2, mid.y() - 2, 5, 5)


class GripSplitter(QSplitter):
    def __init__(self):
        super().__init__(Qt.Orientation.Vertical)
        self.setHandleWidth(12)
        self.setChildrenCollapsible(False)

    def createHandle(self):
        return GripHandle(self.orientation(), self)


class FlowLayout(QLayout):
    """Nebeneinander; was nicht mehr in die Breite passt, rutscht in die nächste Zeile."""

    def __init__(self):
        super().__init__()
        self._list = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(8)

    def addItem(self, item):
        self._list.append(item)

    def count(self):
        return len(self._list)

    def itemAt(self, i):
        return self._list[i] if 0 <= i < len(self._list) else None

    def takeAt(self, i):
        return self._list.pop(i) if 0 <= i < len(self._list) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self._list:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect, move):
        rows, x = [[]], 0
        for item in self._list:
            if item.isEmpty():      # ausgeblendet
                continue
            size = item.sizeHint()
            if rows[-1] and x + size.width() > rect.width():
                rows.append([])
                x = 0
            rows[-1].append((item, x, size))
            x += size.width() + self.spacing()
        y = rect.y()
        for row in rows:
            height = max((size.height() for _i, _x, size in row), default=0)
            if move:
                for item, x, size in row:
                    width = min(size.width(), rect.width())
                    item.setGeometry(QRect(QPoint(rect.x() + x, y + (height - size.height()) // 2),
                                           QSize(width, size.height())))
            y += height + self.spacing() // 2
        return max(0, y - self.spacing() // 2 - rect.y())


def group(*widgets):
    """Zusammengehöriges (Beschriftung + Feld), das beim Umbrechen beisammenbleibt."""
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        row.addWidget(QLabel(w) if isinstance(w, str) else w)
    return box


class PanelBox(QGroupBox):
    """Bereich, dessen Mindesthöhe die umgebrochenen Zeilen mitzählt."""

    def minimumSizeHint(self):
        size, layout = super().minimumSizeHint(), self.layout()
        if layout is not None and layout.hasHeightForWidth() and self.width() > 0:
            more = layout.minimumHeightForWidth(self.contentsRect().width()) - layout.minimumSize().height()
            size.setHeight(size.height() + max(0, more))
        return size

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()


class NoteLabel(QLabel):
    """Text, der nur Platz braucht, solange er etwas zu sagen hat."""

    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        self.hide()

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


TAB_STYLE = f"""
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 4px 14px; margin-right: 4px; border-radius: 4px; }}
QTabBar::tab:!selected {{ background: palette(midlight); }}
QTabBar::tab:first:selected {{ background: {PANEL_COLORS["panel_downloads"]}; color: white; font-weight: bold; }}
QTabBar::tab:last:selected {{ background: {PANEL_COLORS["panel_log"]}; color: white; font-weight: bold; }}
"""
MAIN_BUTTON_STYLE = """
QPushButton { background: #1b7f3b; color: white; font-weight: bold;
              padding: 8px 20px; border: none; border-radius: 5px; }
QPushButton:hover { background: #22994a; }
QPushButton:pressed { background: #14602c; }
QPushButton:focus { outline: none; border: 2px solid #8fd6a6; padding: 6px 18px; }
QPushButton:disabled { background: #c9d3cc; color: #7b857e; }
"""


# --------------------------------------------------------------------------
# Hauptfenster
# --------------------------------------------------------------------------
class CheckMenu(QMenu):
    """Menü, das beim Anhaken offen bleibt."""

    def mouseReleaseEvent(self, event):
        action = self.activeAction()
        if action is not None and action.isCheckable():
            action.trigger()
        else:
            super().mouseReleaseEvent(event)


class MainWin(QWidget):
    NAME_ROLE = Qt.ItemDataRole.UserRole + 1    # Menüeintrag ohne Größenangabe

    def __init__(self):
        super().__init__()
        self.settings = QSettings()
        self.setWindowTitle("yt-Formate – verfügbare Formate ansehen & laden")
        room = QApplication.primaryScreen().availableGeometry()     # passt auf jeden Bildschirm
        self.resize(min(1280, room.width() * 9 // 10), min(860, room.height() * 9 // 10))
        self.setAcceptDrops(True)   # Link/Thumbnail aus dem Browser hierher ziehen

        self.info_worker = None
        self.date_worker = None
        self.channel_worker = None
        self.download_worker = None
        self.entries = []          # alle Kanal-Einträge
        self.entries_partial = False  # Liste nur teilweise geladen (Zeitraum-Scan)
        self.scan_von = ""         # "Von"-Datum, bis zu dem die Liste reicht
        self.shown_entries = []    # die in der Tabelle angezeigten
        self.fmt_source_url = None
        self.current_info = None
        self._pending_fmt_url = None
        self._workers = set()      # hält jeden Thread am Leben, bis er wirklich fertig ist
        self._list_url = ""        # Adresse der geladenen Kanal-/Playlist-Liste
        self._last_url = ""        # zuletzt geladene Adresse (kein doppeltes Auto-Laden)
        self._pending_url = ""     # während des Ladens eingegeben -> danach laden
        self._load_was_auto = False
        self._last_clip = ""
        self._url_len = 0
        self._dl_count = 0
        self._dl_notes = 0         # Downloads, bei denen Untertitel fehlen
        self._dl_active = set()    # (url, Format) der wartenden/laufenden Downloads
        self._dl_keys = []         # dasselbe je Tabellenzeile
        self._dl_late = []         # Aufträge, die genau beim Beenden des Workers kamen
        self._dl_cancelled = False
        self._bulk = False         # Auswahl gilt für die ganze Liste statt für ein Video
        self._scans = {}           # Adresse -> Formate der Videos aus der Stichprobe
        self._sampled = set()      # Adressen, die schon in einer Stichprobe waren
        self.format_worker = None
        self._range_applied = None # Zeitraum, für den die Liste gilt
        self._plan = None
        self._prefs = {"audio": None, "codec": None, "lang": None, "res": None}
        self._formats = []
        self._extra_langs = []     # zusätzliche Tonspuren neben „Sprache“
        self._fmt_shown = 0
        self._fmt_total = 0
        self._sel_timer = QTimer(self)
        self._sel_timer.setSingleShot(True)
        self._sel_timer.setInterval(250)
        self._sel_timer.timeout.connect(self._load_formats_for_selection)

        self._auto_timer = QTimer(self)
        self._auto_timer.setSingleShot(True)
        self._auto_timer.timeout.connect(self._auto_load)

        self._build_ui()
        self._restore_settings()
        self._update_buttons()

    # ---------------- UI ----------------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 6)
        root.setSpacing(6)
        self.link_panel = QFrame()
        top = QVBoxLayout(self.link_panel)
        root.addWidget(self.link_panel)

        # URL-Zeile
        row = QHBoxLayout()
        row.addWidget(QLabel("URL – oder Link/Thumbnail aus dem Browser hierher ziehen:"))
        self.url_edit = DropLineEdit(self._handle_drop_mime)
        self.url_edit.setPlaceholderText(
            "https://www.youtube.com/watch?v=…   oder   https://www.youtube.com/@kanal/videos   "
            "(Link oder Video-Thumbnail aufs Fenster ziehen)"
        )
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.returnPressed.connect(self.on_load_clicked)
        self.url_edit.textEdited.connect(self.on_url_edited)
        self.url_edit.textChanged.connect(self._remember_url_len)
        row.addWidget(self.url_edit, 1)
        self.btn_load = QPushButton("Laden")
        self.btn_load.setToolTip("Formate (bei Video-URL) oder Videoliste (bei Kanal-URL) holen")
        self.btn_load.clicked.connect(self.on_load_clicked)
        row.addWidget(self.btn_load)
        self.btn_settings = QPushButton("Einstellungen…")
        self.btn_settings.setShortcut(QKeySequence("Ctrl+,"))
        self.btn_settings.setToolTip("Automatisches Laden, Dateinamen, Untertitel, Cookies … (Strg+,)")
        self.btn_settings.clicked.connect(self.on_settings_clicked)
        row.addWidget(self.btn_settings)
        self.help_dialog = None
        self.btn_help = QPushButton("Hilfe")
        self.btn_help.setShortcut(QKeySequence("F1"))
        self.btn_help.setToolTip("Kurze Erklärung aller Funktionen (F1)")
        self.btn_help.clicked.connect(self.on_help_clicked)
        row.addWidget(self.btn_help)
        top.addLayout(row)

        # Zielordner + Cookies
        row = QHBoxLayout()
        row.addWidget(QLabel("Zielordner:"))
        self.dest_edit = QLineEdit()
        row.addWidget(self.dest_edit, 1)
        self.btn_dest = QPushButton("Ordner wählen…")
        self.btn_dest.clicked.connect(self.on_choose_dest)
        row.addWidget(self.btn_dest)
        self.cookies_chk = QCheckBox("Cookies verwenden")
        row.addWidget(self.cookies_chk)
        top.addLayout(row)

        # Untereinander in voller Breite: Videoliste, Formate, Downloads/Protokoll (Reiter)
        self.splitter = GripSplitter()
        root.addWidget(self.splitter, 1)

        # ---- Kanal-Box ----
        self.channel_group = PanelBox("Kanal / Playlist – Videos im Zeitraum")
        gl = QVBoxLayout(self.channel_group)

        drow = FlowLayout()
        self.date_filter_chk = QCheckBox("Nach Datum filtern")
        self.date_filter_chk.setChecked(True)
        self.date_filter_chk.setToolTip(
            "Datum = Upload-Datum aus den Video-Metadaten (yt-dlp).\n"
            "Kanäle werden von den neuesten Videos rückwärts geprüft, bis das "
            "'Von'-Datum erreicht ist – ältere Videos werden nicht mehr abgefragt."
        )
        drow.addWidget(self.date_filter_chk)
        self.von_edit = QDateEdit(QDate.currentDate().addMonths(-1))
        self.von_edit.setCalendarPopup(True)
        self.von_edit.setDisplayFormat("dd.MM.yyyy")
        drow.addWidget(group("Von:", self.von_edit))
        self.bis_edit = QDateEdit(QDate.currentDate())
        self.bis_edit.setCalendarPopup(True)
        self.bis_edit.setDisplayFormat("dd.MM.yyyy")
        drow.addWidget(group("Bis:", self.bis_edit))
        for edit in (self.von_edit, self.bis_edit):
            edit.setToolTip("Eintippen und Enter drücken. Im Kalender genügt es, Jahr oder Monat\n"
                            "umzustellen; der Tag bleibt gleich.")
            edit.calendarWidget().currentPageChanged.connect(
                lambda year, month, cal=edit.calendarWidget(): self._take_calendar_page(cal, year, month))
            edit.dateChanged.connect(self._on_range_edited)
            edit.lineEdit().returnPressed.connect(self.on_apply_range)
        self.cmb_range = QComboBox()
        self.cmb_range.setToolTip("Zeitraum mit einem Klick wählen; er wird sofort übernommen.")
        self.cmb_range.addItem("Schnellwahl …")
        for label in ("letzte 7 Tage", "letzte 30 Tage", "letzte 3 Monate", "letzte 12 Monate",
                      "dieses Jahr"):
            self.cmb_range.addItem(label)
        for year in range(QDate.currentDate().year() - 1, 2004, -1):
            self.cmb_range.addItem(f"Jahr {year}", year)
        self.cmb_range.activated.connect(self.on_quick_range)
        drow.addWidget(self.cmb_range)
        self.btn_apply_range = QPushButton("Zeitraum übernehmen")
        self.btn_apply_range.clicked.connect(self.on_apply_range)
        drow.addWidget(self.btn_apply_range)
        self.btn_cancel_scan = QPushButton("Abbrechen")
        self.btn_cancel_scan.clicked.connect(self.on_cancel_scan)
        self.btn_cancel_scan.hide()
        drow.addWidget(self.btn_cancel_scan)
        gl.addLayout(drow)
        self.scan_label = NoteLabel()
        gl.addWidget(self.scan_label)

        self.video_table = QTableWidget(0, 4)
        self.video_table.setHorizontalHeaderLabels(["Titel", "Datum", "Dauer", "Video-ID"])
        self.video_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.video_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.video_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.video_table.setAlternatingRowColors(True)
        self.video_table.verticalHeader().setVisible(False)
        hh = self.video_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.video_table.setMinimumHeight(62)
        self.video_table.itemSelectionChanged.connect(self.on_video_selection_changed)
        gl.addWidget(self.video_table, 1)

        self.mark_label = QLabel()
        self.mark_label.setWordWrap(True)
        self.btn_all = QPushButton("Markierung aufheben")
        self.btn_all.setToolTip("Danach gilt die Auswahl wieder für alle Videos der Liste.")
        self.btn_all.clicked.connect(self.on_all_clicked)
        arow = QHBoxLayout()
        arow.addWidget(self.mark_label, 1)
        arow.addWidget(self.btn_all)
        gl.addLayout(arow)

        self.channel_group.setVisible(False)
        self.splitter.addWidget(self.channel_group)

        # ---- Format-Box ----
        self.format_group = PanelBox("Formate")
        fl = QVBoxLayout(self.format_group)

        self.info_label = QLabel("Noch keine URL geladen.")
        self.info_label.setWordWrap(True)
        self.info_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        fl.addWidget(self.info_label)

        self.hint_label = QLabel(
            "Geladen wird die Vorauswahl. Wer es genauer will, klickt in der Tabelle eine "
            "Zeile an. Spaltenkopf anklicken = sortieren."
        )
        self.hint_label.setWordWrap(True)
        # Kurzanleitung für viele Videos: ein Klick klappt sie ein oder aus (wird gemerkt)
        self.guide_link = QLabel()
        self.guide_link.setToolTip("Erklärung zum Herunterladen vieler Videos ein- oder ausklappen")
        self.guide_link.linkActivated.connect(self.on_guide_toggled)
        self.guide_link.hide()
        hint_row = QHBoxLayout()
        hint_row.addWidget(self.hint_label, 1)
        hint_row.addWidget(self.guide_link, 0, Qt.AlignmentFlag.AlignTop)
        fl.addLayout(hint_row)

        # ---- Vorauswahl, das Wichtigste zuerst ----
        pre = FlowLayout()
        self.cmb_res = QComboBox()
        self.cmb_res.setToolTip(
            "„kein Video (nur Audio)“ lädt nur die Tonspur.\n"
            "Sonst wird aus Video + Audio automatisch eine Datei "
            "zusammengeführt (yt-dlp/ffmpeg).\n"
            "Die Formattabelle unten zeigt nur die passenden Zeilen."
        )
        pre.addWidget(group("Auflösung:", self.cmb_res))
        self.cmb_codec = QComboBox()
        self.cmb_codec.setToolTip(
            "So ist das Bild gespeichert. Davon hängt ab, wie viel Platz es braucht.\n"
            "Für dieselbe Bildqualität: AV1 am wenigsten, dann VP9, dann H.264.\n"
            "H.264 läuft dafür auf jedem Gerät, AV1 nur auf neueren flüssig.\n"
            "YouTube legt die Datenrate selbst fest. Deshalb ist nicht bei jedem Video die\n"
            "Datei des effizientesten Codecs auch die kleinste; die Zeile darunter nennt die Größe.")
        pre.addWidget(group("Video-Codec:", self.cmb_codec))
        self.cmb_container = QComboBox()
        self.cmb_container.setToolTip(
            "Nur die Verpackung für Bild, Ton und Untertitel (Dateiendung).\n"
            "Auf Größe und Bildqualität hat sie praktisch keinen Einfluss.")
        for label, value, tip in CONTAINERS:
            self.cmb_container.addItem(label, value)
            self.cmb_container.setItemData(
                self.cmb_container.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.cmb_container.setEnabled(False)
        self.cmb_container.currentIndexChanged.connect(self.on_container_changed)
        pre.addWidget(group("Container:", self.cmb_container))
        self.cmb_audio = QComboBox()
        self.cmb_audio.setToolTip(
            "Tonformat. Opus ist bei gleicher Klangqualität meist sparsamer als AAC;\n"
            "AAC (m4a) läuft dafür auf mehr Geräten. Die Größen gelten für dieses Video.")
        pre.addWidget(group("Audio:", self.cmb_audio))
        self.cmb_lang = QComboBox()
        self.cmb_lang.setToolTip("Sprach-Tag der Tonspur, z. B. de oder en")
        self.btn_langs = QPushButton("+ weitere")
        self.btn_langs.setEnabled(False)
        self.btn_langs.clicked.connect(self.on_langs_clicked)
        pre.addWidget(group("Sprache:", self.cmb_lang, self.btn_langs))
        self.btn_subs = QPushButton("keine")
        self.btn_subs.setEnabled(False)
        self.btn_subs.clicked.connect(self.on_subs_clicked)
        pre.addWidget(group("Untertitel:", self.btn_subs))
        pre.addWidget(QLabel("Der Codec bestimmt die Effizienz, der Container ist nur die Verpackung."))
        for cb in (self.cmb_audio, self.cmb_codec, self.cmb_lang, self.cmb_res, self.cmb_container):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        fl.addLayout(pre)

        plan_row = QHBoxLayout()
        self.plan_label = QLabel("Vorauswahl erscheint nach dem Laden eines Videos.")
        self.plan_label.setWordWrap(True)
        plan_row.addWidget(self.plan_label, 1)
        # Der eine Haupt-Knopf: lädt, was links daneben beschrieben ist.
        self.btn_plan = QPushButton("Video+Audio herunterladen")
        self.btn_plan.setToolTip(
            "Lädt genau das, was links beschrieben ist: die angeklickte Tabellenzeile "
            "oder,\nwenn keine angeklickt ist, die Vorauswahl."
        )
        self.btn_plan.setStyleSheet(MAIN_BUTTON_STYLE)
        self.btn_plan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plan.clicked.connect(self.on_plan_download_clicked)
        plan_row.addWidget(self.btn_plan)
        fl.addLayout(plan_row)
        self.vlc_label = vlc_hint_label()       # nur sichtbar, wenn Untertitel gewählt sind
        self.vlc_label.hide()
        fl.addWidget(self.vlc_label)
        for cb in (self.cmb_audio, self.cmb_codec, self.cmb_lang, self.cmb_res):
            cb.setEnabled(False)
            cb.currentIndexChanged.connect(self.on_preset_changed)

        self.fmt_table = QTableWidget(0, 10)
        self.fmt_table.setHorizontalHeaderLabels(
            ["ID", "Typ", "Auflösung", "FPS", "Container", "Video-Codec",
             "Audio-Codec", "kbit/s", "Größe (MiB)", "Sprache / Hinweis"]
        )
        self.fmt_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fmt_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.fmt_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fmt_table.setAlternatingRowColors(True)
        self.fmt_table.verticalHeader().setVisible(False)
        fh = self.fmt_table.horizontalHeader()
        fh.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        for c in range(9):
            fh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(9, QHeaderView.ResizeMode.Stretch)
        self.fmt_table.setMinimumHeight(62)
        self.fmt_table.itemSelectionChanged.connect(self.on_format_row_changed)
        self.fmt_table.itemDoubleClicked.connect(self.on_format_double_clicked)
        fl.addWidget(self.fmt_table, 1)

        self.splitter.addWidget(self.format_group)

        # ---- Downloads: Tabelle mit einem Balken pro Video + Gesamtbalken ----
        self.download_group = QFrame()
        dl = QVBoxLayout(self.download_group)
        self.dl_table = QTableWidget(0, 5)
        self.dl_table.setHorizontalHeaderLabels(["Video", "Format", "Fortschritt", "Status", ""])
        self.dl_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.dl_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.dl_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.dl_table.setAlternatingRowColors(True)
        self.dl_table.verticalHeader().setVisible(False)
        self.dl_table.setMinimumHeight(60)
        # Spalten mit der Maus: Trennlinie ziehen = Breite, Spaltenkopf ziehen = Reihenfolge
        dh = self.dl_table.horizontalHeader()
        dh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        dh.setSectionsMovable(True)
        dh.setMinimumSectionSize(50)
        dh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        dh.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.dl_table.setColumnWidth(4, 104)        # Knopf „Abbrechen“ je Video
        for col, width in enumerate((480, 160, 180)):
            self.dl_table.setColumnWidth(col, width)
        dh.setToolTip("Breite ändern: Linie zwischen zwei Spalten ziehen.\n"
                      "Reihenfolge ändern: Spaltenkopf ziehen.")
        dl.addWidget(self.dl_table, 1)

        prow = QHBoxLayout()
        prow.addWidget(QLabel("Gesamt:"))
        self.overall_bar = QProgressBar()
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)
        self.overall_bar.setTextVisible(True)
        self.overall_bar.setMaximumHeight(18)
        prow.addWidget(self.overall_bar, 1)
        self.btn_stop_dl = QPushButton("Alle Downloads abbrechen")
        self.btn_stop_dl.setToolTip("Bricht das laufende Video und alle wartenden ab.")
        self.btn_stop_dl.setEnabled(False)
        self.btn_stop_dl.clicked.connect(self.on_stop_download)
        prow.addWidget(self.btn_stop_dl)
        dl.addLayout(prow)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(TAB_STYLE)
        self.tabs.addTab(self.download_group, "Downloads")
        self.splitter.addWidget(self.tabs)

        # ---- Protokoll ----
        self.log_group = QFrame()
        ll = QVBoxLayout(self.log_group)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(4000)
        self.log_view.setMinimumHeight(40)
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        f.setPointSize(9)
        self.log_view.setFont(f)
        ll.addWidget(self.log_view)
        self.tabs.addTab(self.log_group, "Protokoll")

        self.status_label = QLabel("Bereit.")
        # Lange Titel dürfen das Fenster nicht breiter machen
        self.status_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        root.addWidget(self.status_label)

        for layout in (top, gl, fl, dl, ll):
            layout.setContentsMargins(9, 7, 9, 8)
        for i, share in enumerate((3, 5, 2)):       # Verteilung beim Vergrößern des Fensters
            self.splitter.setStretchFactor(i, share)
        self.splitter.splitterMoved.connect(self._remember_split)
        # Höhen der Bereiche, getrennt gemerkt: mit und ohne Videoliste
        self._split_sizes = {"channel": [240, 340, 180], "video": [0, 500, 230]}
        for widget, name in ((self.link_panel, "panel_link"), (self.channel_group, "panel_channel"),
                             (self.format_group, "panel_formats"),
                             (self.download_group, "panel_downloads"), (self.log_group, "panel_log")):
            style_panel(widget, name)

    # ---------------- Aufteilung ----------------
    def _split_mode(self):
        return "video" if self.channel_group.isHidden() else "channel"

    def _remember_split(self, *_):
        self._split_sizes[self._split_mode()] = self.splitter.sizes()

    def _apply_split(self):
        self.splitter.setSizes(self._split_sizes[self._split_mode()])

    def _show_channel_list(self, on):
        if self.channel_group.isHidden() == on:
            self.channel_group.setVisible(on)
            self._apply_split()

    # ---------------- Einstellungen ----------------
    def _restore_settings(self):
        dest = self.settings.value("dest_dir", os.path.expanduser("~/Downloads"))
        self.dest_edit.setText(str(dest))
        self.cookies_chk.setChecked(self.settings.value(
            "use_cookies", os.path.isfile(COOKIES_DEFAULT), type=bool))
        self.date_filter_chk.setChecked(self.settings.value("date_filter", True, type=bool))
        self._apply_options(load_options(self.settings))
        if self.opts["remember_preset"]:
            old = self.settings.value("preset/video")       # früher: Container statt Codec
            if old is not None:
                if self.settings.value("preset/codec") is None:
                    self.settings.setValue("preset/codec", {"webm": "vp9", "mp4": "avc"}.get(old, ""))
                self.settings.remove("preset/video")
            for key in self._prefs:
                val = self.settings.value("preset/" + key)
                self._prefs[key] = None if val is None else str(val)
            self._extra_langs = split_langs(self.settings.value("preset/extra_langs", "", type=str))
        for mode, default in self._split_sizes.items():
            try:
                sizes = [int(x) for x in self.settings.value("panes_" + mode) or []]
            except (TypeError, ValueError):
                sizes = []
            if len(sizes) == len(default):
                self._split_sizes[mode] = sizes
        self._apply_split()
        columns = self.settings.value("dl_columns5")
        if columns is not None:
            self.dl_table.horizontalHeader().restoreState(columns)
        geo = self.settings.value("geometry")
        if geo is not None:
            try:
                self.restoreGeometry(geo)
            except Exception:
                pass

    def _apply_options(self, opts):
        global _TITLE_LANG
        self.opts = opts
        if opts["title_lang"] != _TITLE_LANG:
            _TITLE_LANG = opts["title_lang"]
            save_channel_cache({})      # Listen mit Titeln in der alten Sprache verwerfen
        if opts["cookies_source"] == "browser":
            tip = f"Aus dem Browser: {opts['cookies_browser']}"
        else:
            tip = f"Datei: {opts['cookies_file']}"
            if not os.path.isfile(os.path.expanduser(opts["cookies_file"])):
                tip += " (nicht vorhanden)"
        self.cookies_chk.setToolTip(tip + "\nÄndern unter „Einstellungen…“.")

    def on_help_clicked(self):
        """Hilfe neben dem Hauptfenster offen lassen, damit man mitlesen kann."""
        if self.help_dialog is None:
            self.help_dialog = HelpDialog(self)
        self.help_dialog.show()
        self.help_dialog.raise_()
        self.help_dialog.activateWindow()

    def on_settings_clicked(self):
        dlg = SettingsDialog(
            self.opts, self,
            updates_allowed=not self.busy_loading() and not self.busy_downloading(),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            opts = dlg.options()
            save_options(self.settings, opts)
            if not opts["remember_preset"]:
                self.settings.remove("preset")
            if opts["start_height"] != self.opts["start_height"]:
                self._prefs["res"] = None       # neue Voreinstellung ersetzt die alte Wahl
                self.settings.remove("preset/res")
                self._apply_options(opts)
                if self.current_info:
                    self._fill_presets(self._formats)
                    self._render_format_table()
            self._apply_options(opts)
            self._update_plan()
        dlg.deleteLater()

    def closeEvent(self, event):
        if self.busy_downloading() and not QApplication.instance().isSavingSession():
            answer = QMessageBox.question(
                self, "Download läuft",
                "Es wird noch heruntergeladen. Trotzdem beenden?\n"
                "Angefangene Dateien werden beim nächsten Versuch fortgesetzt.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.settings.setValue("dest_dir", self.dest_edit.text().strip())
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("dl_columns5", self.dl_table.horizontalHeader().saveState())
        for mode, sizes in self._split_sizes.items():
            self.settings.setValue("panes_" + mode, sizes)
        self.settings.setValue("use_cookies", self.cookies_chk.isChecked())
        self.settings.setValue("date_filter", self.date_filter_chk.isChecked())
        self._dl_late.clear()
        self._pending_url = ""
        self.hide()
        for w in list(self._workers):
            w.stop()
        for w in list(self._workers):
            w.wait(10000)       # laufende Netzabfragen enden spätestens nach 8 s
        event.accept()

    # ---------------- Helfer ----------------
    def _run_worker(self, worker, on_finished):
        self._workers.add(worker)
        worker.finished.connect(on_finished)
        worker.start()

    def _worker_finished(self, worker):
        self._workers.discard(worker)
        if worker is not None:
            worker.deleteLater()

    def cookie_path(self):
        """Cookie-Quelle für yt-dlp: Dateipfad, 'browser:<name>' oder None."""
        if not self.cookies_chk.isChecked():
            return None
        if self.opts["cookies_source"] == "browser":
            return "browser:" + self.opts["cookies_browser"]
        path = os.path.expanduser(self.opts["cookies_file"])
        return path if os.path.isfile(path) else None

    def log(self, text):
        self.log_view.appendPlainText(str(text))
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def status(self, text):
        self.status_label.setText(text)

    def busy_loading(self):
        return (
            (self.info_worker is not None and self.info_worker.isRunning())
            or (self.date_worker is not None and self.date_worker.isRunning())
            or (self.channel_worker is not None and self.channel_worker.isRunning())
        )

    def busy_downloading(self):
        return self.download_worker is not None and self.download_worker.isRunning()

    def _selected_format_obj(self):
        """Angeklickte Zeile eines einzelnen Videos -> Format-dict (auch nach dem Sortieren)."""
        return None if self._bulk else self._format_row()

    def _format_row(self):
        rows = self.fmt_table.selectionModel().selectedRows()
        if not rows:
            return None
        it = self.fmt_table.item(rows[0].row(), 0)
        if it is None:
            return None
        idx = it.data(Qt.ItemDataRole.UserRole)
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return None
        if 0 <= idx < len(self._formats):
            return self._formats[idx]
        return None

    def _selected_row_selector(self):
        """Exakter -f-Ausdruck für die gewählte Zeile (Video-Zeilen immer mit Ton)."""
        f = self._selected_format_obj()
        if f is None:
            return None, None
        audio_choice, _codec, lang, _res_sel = self.current_preset()
        sel, err = download_selector_for_format(f, audio_choice, lang, self._formats)
        if sel and "+" in sel:
            for x in extra_audio_streams(self._formats, audio_choice, lang, self._extra_langs):
                sel += f"+{x.get('format_id')}"
        return sel, err

    def selected_format_id(self):
        rows = self.fmt_table.selectionModel().selectedRows()
        if not rows:
            return None
        row = rows[0].row()
        it = self.fmt_table.item(row, 0)
        return it.text().strip() if it else None

    def _entry_for_row(self, row):
        """Zeile -> Kanal-Eintrag (funktioniert auch nach dem Sortieren)."""
        it = self.video_table.item(row, 0)
        if it is None:
            return None
        idx = it.data(Qt.ItemDataRole.UserRole)
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return None
        if 0 <= idx < len(self.shown_entries):
            return self.shown_entries[idx]
        return None

    def selected_video_entries(self):
        rows = sorted({i.row() for i in self.video_table.selectionModel().selectedRows()})
        out = []
        for r in rows:
            e = self._entry_for_row(r)
            if e is not None:
                out.append(e)
        return out

    @staticmethod
    def _enable_sorting(table):
        """Sortieren erlauben, ohne die aktuelle Reihenfolge zu verändern."""
        table.setSortingEnabled(False)
        table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        table.setSortingEnabled(True)

    def _update_buttons(self):
        loading = self.busy_loading()
        self.btn_load.setEnabled(not loading)
        self.btn_apply_range.setEnabled(bool(self.entries) and not loading)
        self.date_filter_chk.setEnabled(not loading)
        self.cmb_range.setEnabled(not loading)
        self.btn_plan.setEnabled(bool(self._selected_format_obj() or self._plan) and not loading)
        n = len(self.shown_entries)
        marked = len(self.selected_video_entries())
        self.btn_all.setEnabled(n > 0 and (not self._bulk or marked > 0))
        if not n:
            text = ""
        elif marked == 1:
            text = "<b>1 Video angeklickt:</b> Unten stehen nur dessen Formate."
        elif marked:
            text = f"<b>{marked} Videos markiert:</b> Der grüne Knopf lädt nur diese."
        else:
            text = (f"<b>Nichts markiert:</b> Der grüne Knopf lädt alle {n} Videos. "
                    "Nur einige? Mit Strg oder Umschalt markieren.")
        self.mark_label.setText(text)

    # ---------------- Drag & Drop aus dem Browser ----------------
    def dragEnterEvent(self, event):
        url, _ = url_from_mimedata(event.mimeData())
        if url:
            event.acceptProposedAction()
            if not self.busy_loading() and not self.busy_downloading():
                self.status("Link loslassen, um ihn zu laden …")
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        if not self.busy_loading() and not self.busy_downloading():
            self.status("Bereit.")

    def dropEvent(self, event):
        self._handle_drop_mime(event.mimeData())
        event.acceptProposedAction()

    def _handle_drop_mime(self, md):
        """Ziel für Drop aus Browser (Link, Tab, Thumbnail) – auch im Test nutzbar."""
        url, note = url_from_mimedata(md)
        if not url:
            self.status("Kein Link erkannt – bitte Video-/Kanal-Link oder Video-Thumbnail ziehen.")
            self.log("Drag & Drop ohne verwertbare URL: " + note)
            return
        self.url_edit.setText(url)
        self.log("Per Drag & Drop übernommen: " + url + (f" ({note})" if note else ""))
        self._load_or_queue()

    # ---------------- Automatisches Laden ----------------
    def _remember_url_len(self, text):
        # Läuft nach textEdited: on_url_edited sieht dort noch die vorige Länge.
        self._url_len = len(text)

    def on_url_edited(self, text):
        self._auto_timer.stop()
        if self.opts["auto_load"] and is_complete_url(text):
            # Eingefügt: sofort. Getippt: erst nach einer Pause, sonst zu früh.
            pasted = abs(len(text) - self._url_len) > 1
            self._auto_timer.start(150 if pasted else 1200)

    def _auto_load(self):
        if normalize_channel_url(_normalize_drop_url(self.url_edit.text())) != self._last_url:
            self._load_or_queue(auto=True)

    def _load_or_queue(self, auto=False):
        """URL-Feld laden; läuft gerade noch eine Abfrage, direkt danach."""
        if self.busy_loading():
            self._pending_url = self.url_edit.text()
            self.status("Link übernommen – wird geladen, sobald die laufende Abfrage fertig ist.")
            return
        self.on_load_clicked()
        self._load_was_auto = auto

    def _load_pending(self):
        """Nach dem Ende einer Abfrage: inzwischen eingegebenen Link laden."""
        url, self._pending_url = self._pending_url, ""
        if url and url == self.url_edit.text() and not self.busy_loading():
            self.on_load_clicked()
            return True
        return False

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            QTimer.singleShot(100, self._check_clipboard)

    def _check_clipboard(self):
        if not self.opts["clipboard_watch"] or not self.isActiveWindow():
            return
        text = QApplication.clipboard().text().strip()
        if text == self._last_clip or len(text) > 2000:
            return
        self._last_clip = text
        url = _normalize_drop_url(text)
        if (is_youtube_url(url) and is_complete_url(url)
                and normalize_channel_url(url) != self._last_url):
            self.url_edit.setText(url)
            self._load_or_queue(auto=True)

    # ---------------- URL laden ----------------
    def on_load_clicked(self):
        self._auto_timer.stop()
        self._load_was_auto = False
        if self.busy_loading():
            return
        url = normalize_channel_url(_normalize_drop_url(self.url_edit.text()))
        if not url:
            return
        if url != self.url_edit.text().strip():
            self.url_edit.setText(url)
        self._last_url = url
        self._pending_url = ""
        if not self.busy_downloading():
            self.log_view.clear()
        if (self.date_filter_chk.isChecked() and is_youtube_url(url)
                and not is_single_video_url(url)):
            self.log("Lade Kanal-Videos (neueste zuerst): " + url)
            self.status("Lade Kanal-Videos …")
            self._start_channel_scan(url)
        else:
            self.log("Lade Informationen: " + url)
            self.status("Lade Informationen …")
            self._start_info(url, "url", flat=True)
        self._update_buttons()

    def _start_info(self, url, mode, flat=True):
        self.info_worker = InfoWorker(url, self.cookie_path(), mode, flat=flat)
        self.info_worker.ok.connect(self.on_info_ok)
        self.info_worker.fail.connect(self.on_info_fail)
        self._run_worker(self.info_worker, self._on_info_finished)

    def _on_info_finished(self):
        w = self.sender()
        self._worker_finished(w)
        if self.info_worker is w:
            self.info_worker = None
        if not self._load_pending() and w is not None and w.mode == "video":
            # Wurde während des Ladens ein anderes Video angeklickt?
            sel = self.selected_video_entries()
            if len(sel) == 1 and sel[0]["url"] not in (w.url, self.fmt_source_url):
                self._sel_timer.start()
        self._update_buttons()

    def _show_load_error(self, msg):
        """Fehler melden; beim automatischen Laden ohne störendes Fenster."""
        self._last_url = ""     # derselbe Link darf erneut versucht werden
        self.log("FEHLER: " + msg)
        if self._load_was_auto:
            self.status("Link konnte nicht geladen werden – Einzelheiten im Protokoll.")
        else:
            self.status("Fehler beim Laden der Informationen.")
            QMessageBox.warning(self, "yt-dlp-Fehler", msg[:1500])

    def on_info_fail(self, msg, mode):
        self._show_load_error(msg)

    def on_info_ok(self, data, mode):
        w = self.sender()
        requested = w.url if isinstance(w, InfoWorker) else ""
        if mode == "url":
            nested = self._nested_playlist_target(data)
            if nested:
                self.log("Kanal-Adresse aufgelöst → Videos-Tab: " + nested)
                self.url_edit.setText(nested)
                self._last_url = nested
                self._start_info(nested, "url", flat=True)
                return
            if data.get("_type") == "playlist" or "entries" in data:
                self._list_url = requested or self.url_edit.text().strip()
                self._set_channel_data(data)
            else:
                self._show_single_video(data, requested or self.url_edit.text().strip())
        else:  # 'video' (Klick in Kanalliste)
            # Mit der angefragten Adresse vergleichen: webpage_url weicht z. B. bei
            #   Shorts ab (/shorts/ID wird zu /watch?v=ID).
            src = requested or data.get("webpage_url") or self.fmt_source_url
            if self._bulk or (self._pending_fmt_url and src and src != self._pending_fmt_url):
                return  # veraltete Antwort (inzwischen anderes Video gewählt)
            self._pending_fmt_url = None
            self._show_formats(data, src)

    def _show_single_video(self, data, url):
        self._show_channel_list(False)
        self._show_formats(data, url)
        if self.opts["auto_download"] and self._plan:
            self._download_plan()

    @staticmethod
    def _nested_playlist_target(data):
        """Falls yt-dlp bei einer Kanalwurzel Playlists liefert: Videos-Tab finden."""
        entries = data.get("entries") or []
        nested = [
            e for e in entries
            if isinstance(e, dict) and e.get("_type") == "playlist"
        ]
        if not nested:
            return None
        for e in nested:
            wu = str(e.get("webpage_url") or "")
            title = str(e.get("title") or "").strip().lower()
            if wu.rstrip("/").endswith("/videos") or title.endswith("videos"):
                if wu:
                    return wu
        return str(nested[0].get("webpage_url") or "") or None

    def _set_channel_data(self, data):
        entries = entries_from_flat_playlist(data)
        self.entries = entries
        self.entries_partial = False
        self.scan_von = ""
        self.fmt_source_url = None
        self.current_info = None
        self.fmt_table.setRowCount(0)
        self._pending_fmt_url = None
        self._clear_format_info()
        self._show_channel_list(True)
        title = data.get("title") or "Playlist"
        self.log(f"{len(entries)} Videos in „{title}“ gefunden.")
        if not entries:
            self._populate_video_table([])
            self.status("Keine Videos gefunden.")
            return
        if self.date_filter_chk.isChecked() and is_youtube_url(self._list_url):
            self._start_date_scan()
        elif self.date_filter_chk.isChecked():
            self._show_foreign_list()
        else:
            cache = load_date_cache()
            for e in entries:
                e["upload_date"] = e["upload_date"] or cache.get(e["id"], "")
            self._populate_video_table(entries)
            self.status(f"{len(entries)} Videos (ohne Datumsfilter).")
        self._update_buttons()

    def _show_foreign_list(self):
        """Liste einer anderen Seite: nach Datum filtern, soweit die Seite eines liefert."""
        rng = self._read_range()
        if rng is None:
            return
        von, bis = rng
        shown = [e for e in self.entries
                 if not e["upload_date"] or von <= e["upload_date"] <= bis]
        unknown = sum(1 for e in shown if not e["upload_date"])
        self._populate_video_table(shown)
        text = f"{len(shown)} von {len(self.entries)} Videos"
        if unknown:
            text += f", davon {unknown} ohne Datum (die Seite nennt keines)"
        self.status(text + ".")
        self._update_buttons()

    def _clear_format_info(self):
        self.info_label.setText("Kein Video ausgewählt.")
        self._reset_presets()

    # ---------------- Datums-Filter ----------------
    @staticmethod
    def _take_calendar_page(calendar, year, month):
        """Im Kalender nur Jahr oder Monat umgestellt: gleich übernehmen, Tag beibehalten."""
        old = calendar.selectedDate()
        if (old.year(), old.month()) != (year, month):
            calendar.setSelectedDate(
                QDate(year, month, min(old.day(), QDate(year, month, 1).daysInMonth())))

    def _on_range_edited(self, *_):
        self.cmb_range.setCurrentIndex(0)
        self._mark_range()

    def _mark_range(self):
        """Knopf hervorheben, solange der Zeitraum noch nicht übernommen ist."""
        changed = (bool(self.entries) and self.date_filter_chk.isChecked()
                   and self._range_applied != (self.von_edit.date(), self.bis_edit.date()))
        self.btn_apply_range.setStyleSheet(
            "background: #1f6fb2; color: white; font-weight: bold; padding: 5px 10px;"
            " border-radius: 4px;" if changed else "")

    def on_quick_range(self, index):
        today = QDate.currentDate()
        year = self.cmb_range.itemData(index)
        if index <= 0:
            return
        bis = today
        if year:
            von, bis = QDate(year, 1, 1), QDate(year, 12, 31)
        else:
            von = (today.addDays(-7), today.addDays(-30), today.addMonths(-3), today.addMonths(-12),
                   QDate(today.year(), 1, 1))[index - 1]
        self.von_edit.setDate(von)
        self.bis_edit.setDate(bis)
        self.cmb_range.setCurrentIndex(index)
        self.date_filter_chk.setChecked(True)
        self.on_apply_range()

    def _read_range(self):
        von = self.von_edit.date().toString("yyyyMMdd")
        bis = self.bis_edit.date().toString("yyyyMMdd")
        if von > bis:
            QMessageBox.warning(self, "Zeitraum", "Das „Von“-Datum liegt nach dem „Bis“-Datum.")
            return None
        self._range_applied = (self.von_edit.date(), self.bis_edit.date())
        self._mark_range()
        return von, bis

    def _channel_url(self):
        # Die geladene Liste zählt, nicht ein inzwischen eingetippter anderer Link.
        url = self._list_url or normalize_channel_url(self.url_edit.text().strip())
        if url and not is_single_video_url(url):
            return url
        return ""

    def _start_channel_scan(self, url):
        """Kanal-Videos seitenweise laden und dabei den Zeitraum filtern."""
        if self.channel_worker is not None and self.channel_worker.isRunning():
            return
        rng = self._read_range()
        if rng is None:
            self.status("Bitte Zeitraum prüfen: „Von“ liegt nach „Bis“.")
            return
        von, bis = rng
        early = not looks_like_playlist_url(url)
        self._list_url = url
        self.scan_von = von
        self.btn_cancel_scan.show()
        self.scan_label.setText("Lade Kanal-Videos (neueste zuerst) …")
        self.status("Lade Kanal-Videos …")
        self.log(
            f"Zeitraum {fmt_date(von)} – {fmt_date(bis)}: neueste Videos zuerst, "
            "ältere werden nur bei Bedarf geladen."
        )
        self.channel_worker = ChannelScanWorker(
            url, von, bis, self.cookie_path(), early
        )
        self.channel_worker.progress.connect(self.on_channel_progress)
        self.channel_worker.done.connect(self.on_channel_done)
        self.channel_worker.fail.connect(self.on_channel_fail)
        self.channel_worker.single.connect(self.on_channel_single)
        self._run_worker(self.channel_worker, self._on_channel_finished)
        self._update_buttons()

    def _on_channel_finished(self):
        w = self.sender()
        self._worker_finished(w)
        if self.channel_worker is w:
            self.channel_worker = None
        self._load_pending()
        self._update_buttons()

    def on_channel_progress(self, checked, hint):
        self.scan_label.setText(hint)
        self.status(hint)

    def on_channel_fail(self, msg):
        self.btn_cancel_scan.hide()
        self.scan_label.setText("")
        self._show_load_error(msg)

    def on_channel_single(self, data):
        """Der Link war kein Kanal, sondern ein einzelnes Video."""
        self.btn_cancel_scan.hide()
        self.scan_label.setText("")
        self._show_single_video(data, self._list_url)

    def on_channel_done(self, results, unknown, abgebrochen, stopped_early,
                        checked, total_known, entries_all, title):
        self.btn_cancel_scan.hide()
        self.scan_label.setText("")
        self.entries = entries_all
        list_error = self.channel_worker.list_error if self.channel_worker else ""
        self.entries_partial = bool(abgebrochen or stopped_early or list_error)
        if abgebrochen or list_error:
            # Zeitraum nicht vollständig geprüft: „Zeitraum übernehmen“ lädt dann weiter.
            self.scan_von = "99999999"
        self.fmt_source_url = None
        self.current_info = None
        self.fmt_table.setRowCount(0)
        self._pending_fmt_url = None
        self._clear_format_info()
        self._show_channel_list(True)
        title = title or "Playlist"
        self.log(
            f"{len(entries_all)} Videos geladen („{title}“), {checked} auf Datum "
            f"geprüft, {len(results)} im Zeitraum."
        )
        self._populate_video_table(results)
        extra = f", {unknown} ohne Datum" if unknown else ""
        if abgebrochen:
            text = f"Abgebrochen – {len(results)} Videos im Zeitraum ({checked} geprüft{extra})."
        elif stopped_early:
            text = (f"{len(results)} Videos im Zeitraum ({checked} Videos geprüft, "
                    f"ältere nicht mehr geladen{extra}).")
        else:
            text = f"{len(results)} Videos im Zeitraum ({checked} geprüft{extra})."
        if list_error:
            text += " Liste unvollständig – „Zeitraum übernehmen“ versucht es erneut."
            self.log("FEHLER beim Nachladen der Liste: " + list_error)
        self._show_scan_result(results, text)

    def _show_scan_result(self, results, text):
        self.status(text)
        self.log("Datums-Prüfung: " + text)
        if not results:
            self.info_label.setText(
                "Keine Videos im gewählten Zeitraum. Anderes Datum wählen oder "
                "Filter abwählen und „Zeitraum übernehmen“ drücken."
            )
        self._update_buttons()

    def on_apply_range(self):
        if not self.entries or self.busy_loading():
            return
        url = self._channel_url()
        if not self.date_filter_chk.isChecked():
            if self.entries_partial and url:
                # Die Liste war nur für den Zeitraum geladen -> jetzt komplett holen.
                self.log("Filter abgewählt – lade die vollständige Videoliste …")
                self.status("Lade Informationen …")
                self._start_info(url, "url", flat=True)
                self._update_buttons()
                return
            self._populate_video_table(self.entries)
            self.status(f"{len(self.entries)} Videos (ohne Datumsfilter).")
            self._update_buttons()
            return
        rng = self._read_range()
        if rng is None:
            self.status("Bitte Zeitraum prüfen: „Von“ liegt nach „Bis“.")
            return
        von, bis = rng
        if url and not is_youtube_url(url):
            self._show_foreign_list()
            return
        if self.entries_partial and url and von < self.scan_von:
            # Früherer Zeitraum braucht weitere Seiten -> weiterblättern.
            self._start_channel_scan(url)
            return
        self._start_date_scan()

    def _start_date_scan(self):
        if self.date_worker is not None and self.date_worker.isRunning():
            return
        rng = self._read_range()
        if rng is None:
            self.date_worker = None
            return
        von, bis = rng
        early = not looks_like_playlist_url(self._channel_url())
        self.btn_cancel_scan.show()
        self.scan_label.setText("Prüfe Upload-Daten …")
        self.status("Prüfe Upload-Daten der Videos …")
        if early:
            self.log(
                f"Prüfe Upload-Daten (Zeitraum {fmt_date(von)} – {fmt_date(bis)}), "
                "neueste zuerst …"
            )
        else:
            self.log(
                f"Prüfe Upload-Daten (Zeitraum {fmt_date(von)} – {fmt_date(bis)}) "
                f"für {len(self.entries)} Videos …"
            )
        self.date_worker = DateScanWorker(
            self.entries, von, bis, self.cookie_path(), early
        )
        self.date_worker.progress.connect(self.on_date_progress)
        self.date_worker.done.connect(self.on_date_done)
        self._run_worker(self.date_worker, self._on_date_finished)
        self._update_buttons()

    def _on_date_finished(self):
        w = self.sender()
        self._worker_finished(w)
        if self.date_worker is w:
            self.date_worker = None
        self._load_pending()
        self._update_buttons()

    def on_date_progress(self, checked, hint):
        hint = hint or f"Prüfe Upload-Daten … {checked} Videos"
        self.scan_label.setText(hint)
        self.status(hint)

    def on_cancel_scan(self):
        if self.channel_worker is not None and self.channel_worker.isRunning():
            self.scan_label.setText("Breche ab …")
            self.channel_worker.stop()
        if self.date_worker is not None and self.date_worker.isRunning():
            self.scan_label.setText("Breche ab …")
            self.date_worker.stop()

    def on_date_done(self, results, unknown, abgebrochen, stopped_early, checked, total):
        self.btn_cancel_scan.hide()
        self.scan_label.setText("")
        self._populate_video_table(results)
        extra = f", {unknown} ohne Datum" if unknown else ""
        if abgebrochen:
            text = f"Abgebrochen – {len(results)} Videos im Zeitraum ({checked} geprüft{extra})."
        elif stopped_early:
            text = (f"{len(results)} Videos im Zeitraum ({checked} Videos "
                    f"geprüft, ältere nicht mehr abgefragt{extra}).")
        else:
            text = f"{len(results)} Videos im Zeitraum ({checked} geprüft{extra})."
        self._show_scan_result(results, text)

    def _populate_video_table(self, entries):
        self.shown_entries = list(entries)
        self._sel_timer.stop()
        t = self.video_table
        t.setSortingEnabled(False)
        t.blockSignals(True)
        t.setRowCount(0)
        t.setRowCount(len(entries))
        for r, e in enumerate(entries):
            title = str(e.get("title") or e.get("id") or "")
            dat = str(e.get("upload_date") or "").strip()
            dur = e.get("duration")
            vid = str(e.get("id") or "")
            date_key = int(dat) if (len(dat) == 8 and dat.isdigit()) else -1
            items = [
                SortItem(title, title.casefold()),
                SortItem(fmt_date(dat), date_key),
                SortItem(fmt_duration(dur), num_key(dur)),
                SortItem(vid, vid.casefold()),
            ]
            items[0].setToolTip(str(e.get("url") or ""))
            items[0].setData(Qt.ItemDataRole.UserRole, r)   # Index in shown_entries
            for c, it in enumerate(items):
                t.setItem(r, c, it)
        t.blockSignals(False)
        self._enable_sorting(t)
        t.scrollToTop()
        if self.format_worker is not None:
            self.format_worker.stop()       # galt der vorigen Liste
        self._mark_range()
        if entries:
            self._enter_bulk()
            self._start_sample()
            self._update_plan()
        elif self._bulk:
            self._clear_format_info()

    # ---------------- Formate holen / anzeigen ----------------
    def on_video_selection_changed(self):
        self._sel_timer.stop()
        rows = self.selected_video_entries()
        w = self.info_worker
        if w is not None and w.mode == "video" and [e["url"] for e in rows] != [w.url]:
            w.stop()        # andere Auswahl -> _on_info_finished lädt ggf. das neue Video
        if len(rows) != 1 and self._bulk:
            self._show_bulk_info()      # andere Videos, gleiche Auswahl
            self._render_format_table()
            self._update_plan()
        elif len(rows) != 1:
            self._enter_bulk()      # keines oder mehrere markiert
        elif not self.busy_loading():
            self._sel_timer.start()
        self._update_buttons()

    # ---------------- Eine Auswahl für viele Videos ----------------
    def _bulk_targets(self):
        """Markierte Videos, sonst alle angezeigten."""
        return self.selected_video_entries() or self.shown_entries

    def _enter_bulk(self):
        """Vorauswahl auf die ganze Liste (bzw. die markierten Videos) beziehen."""
        if not self.shown_entries:
            return
        self._bulk = True
        self.fmt_source_url = None
        self._pending_fmt_url = None
        self._formats = bulk_formats()
        self.current_info = {"bulk": True, "formats": self._formats}
        self._show_bulk_info()
        self._fill_presets(self._formats)
        self._render_format_table()
        self._update_plan()

    def _bulk_name(self):
        n = len(self._bulk_targets())
        if self.selected_video_entries():
            return f"{n} markierte Videos" if n > 1 else "Markiertes Video"
        return f"Alle {n} Videos" if n > 1 else "Das Video"

    def _show_bulk_info(self):
        self.info_label.setText(
            f"<b>{self._bulk_name()} auf einmal laden:</b> "
            "1. Auflösung, Codec und Ton einstellen oder so lassen. "
            "2. Grünen Knopf drücken. Fertig.<br>"
            "Vorher prüfen ist nicht nötig: Hat ein Video die gewünschte Fassung nicht, nimmt die "
            "App von selbst die nächstbeste.")
        self._show_guide()

    def _show_guide(self):
        """Eingeklappt bleibt bei vielen Videos nur der Link „Anleitung“ übrig."""
        is_open = self.settings.value("guide_open", True, type=bool)
        self.info_label.setVisible(is_open or not self._bulk)
        self.guide_link.setVisible(self._bulk)
        self.guide_link.setText(f'<a href="#">Anleitung {"▾" if is_open else "▸"}</a>')

    def on_guide_toggled(self, *_):
        self.settings.setValue("guide_open", not self.settings.value("guide_open", True, type=bool))
        self._show_guide()

    def _start_sample(self):
        """Einige Videos im Hintergrund ansehen, um die Gesamtgröße hochzurechnen."""
        if self.format_worker is not None or not self._bulk:
            return
        timed = [e for e in self.shown_entries if _num0(e.get("duration"))]
        last = SAMPLE_SIZE - 1      # gleichmäßig über die Liste verteilt
        picks = sorted({round(i * (len(timed) - 1) / last) for i in range(SAMPLE_SIZE)}) if timed else []
        todo = [timed[i] for i in picks if timed[i]["url"] not in self._sampled]
        if not todo:
            return
        self._sampled.update(e["url"] for e in todo)
        w = self.format_worker = FormatScanWorker(todo, self.cookie_path())
        w.found.connect(self.on_formats_found)
        self._run_worker(w, self._on_formats_finished)

    def on_all_clicked(self):
        self.video_table.blockSignals(True)
        self.video_table.clearSelection()
        self.video_table.blockSignals(False)
        self.on_video_selection_changed()

    def on_formats_found(self, url, formats):
        self._scans[url] = formats

    def _on_formats_finished(self):
        w = self.sender()
        self._worker_finished(w)
        if self.format_worker is w:
            self.format_worker = None
        self._start_sample()        # inzwischen andere Liste geladen?
        if self._bulk:
            self._render_format_table()
            self._update_plan()

    def _bulk_choice(self):
        """Wie current_preset(), aber der Codec bleibt Wunsch, auch wenn er nicht überall da ist."""
        audio, _codec, lang, res = self.current_preset()
        return res, self.cmb_codec.currentData() or "", audio, lang

    def _update_bulk_plan(self, subs_text):
        res, codec, audio, lang = self._bulk_choice()
        targets = self._bulk_targets()
        n, marked = len(targets), bool(self.selected_video_entries())
        height = res_height(res)
        audio_text = self.cmb_audio.itemData(self.cmb_audio.currentIndex(), self.NAME_ROLE) or "bester Ton"
        if lang:
            audio_text += f" [{lang}]"
        if res == "audio":
            text = "nur Ton: " + audio_text
        else:
            text = " · ".join([f"bis {height}p" if height else "beste Auflösung",
                               codec_name(codec) or "effizientester Codec", audio_text])
            video = next((f for f in self._formats if stream_kind(f) == "video"
                          and (not codec or video_codec(f) == codec)), {})
            sound = pick_audio_stream(self._formats, audio, "") or {}
            text += " → ." + result_ext(merged_ext(video, sound), "video", self.opts)
        selector, sort = build_bulk_selection(res, codec, audio, lang, self._extra_langs)
        self._plan = {"selector": selector, "sort": sort, "preview": text,
                      "kind": "audio" if res == "audio" else "video+audio"}
        self.plan_label.setText(
            f"→ {n} {'markierte' if marked else ''} Video{'s' if n != 1 else ''}: ".replace("  ", " ")
            + text + self._estimate_text(targets, res, codec, audio, lang)
            + (subs_text + " (falls vorhanden)" if subs_text else ""))
        if marked:
            self.btn_plan.setText(f"{n} markierte Videos herunterladen" if n > 1 else "Markiertes Video herunterladen")
        else:
            self.btn_plan.setText(f"Alle {n} Videos herunterladen" if n > 1 else "Video herunterladen")
        self._update_buttons()

    def _estimate(self, entries, *choice):
        """Gesamtgröße aus der Stichprobe hochgerechnet: Bytes je Sekunde mal Spieldauer."""
        exact, size, seconds = {}, 0, 0
        for e in self.shown_entries:
            formats = self._scans.get(e["url"])
            one = bulk_size(formats, *choice) if formats else 0
            if one:
                exact[e["url"]] = one
                size += one
                seconds += _num0(e.get("duration"))
        known = [_num0(e.get("duration")) for e in entries if _num0(e.get("duration"))]
        if not seconds or not known:
            return 0
        average = sum(known) / len(known)       # für Videos ohne Angabe der Dauer
        value = sum(exact.get(e["url"]) or size / seconds * (_num0(e.get("duration")) or average)
                    for e in entries) / 1048576
        step = 10 ** max(0, len(str(int(value))) - 2)
        return round(value / step) * step * 1048576     # zwei Stellen: genauer ist es nicht

    def _estimate_text(self, targets, *choice):
        size = self._estimate(targets, *choice)
        if size:
            return f" · zusammen grob geschätzt {fmt_size(size)}"
        return " · Größe wird geschätzt …" if self.format_worker is not None else ""

    def _render_bulk_table(self):
        """Übersicht für viele Videos; die Zeile der aktuellen Auswahl ist markiert."""
        res, codec, audio, lang = self._bulk_choice()
        rows = [(i, f) for i, f in enumerate(self._formats) if stream_kind(f) == "video"]
        targets = self._bulk_targets()
        scans = [] if self.format_worker is not None else self._sample_formats()
        offered = {version_of(f) for formats in scans for f in formats if stream_kind(f) == "video"}
        wish, missing = (res_height(res), codec), ""
        if any(version_of(f) in offered for _i, f in rows):
            # Nur zeigen, was es bei diesen Videos wirklich gibt.
            rows = [(i, f) for i, f in rows if version_of(f) in offered]
            if wish[0] and codec and wish not in offered:
                got = Counter(version_of(bulk_video(fs, res, codec)) for fs in scans
                              if bulk_video(fs, res, codec))
                real = got.most_common(1)[0][0]
                missing = (f"<b>{wish[0]}p mit {codec_name(codec)} gibt es hier nicht. Geladen wird "
                           f"{'meist ' if len(got) > 1 else ''}{real[0]}p mit {codec_name(real[1])}.</b> ")
                wish = real
        self._fmt_total = self._fmt_shown = len(rows)
        sound = self.cmb_audio.itemData(self.cmb_audio.currentIndex(), self.NAME_ROLE) or "bester Ton"
        notes = {"av1": "am effizientesten, flüssig auf neueren Geräten", "vp9": "effizienter als H.264",
                 "avc": "läuft überall"}
        t = self.fmt_table
        t.setSortingEnabled(False)
        t.blockSignals(True)
        t.setRowCount(0)
        t.setRowCount(len(rows))
        chosen = -1
        for r, (idx, f) in enumerate(rows):
            key = "%dx%d" % format_dims(f)
            size = self._estimate(targets, key, video_codec(f), audio, lang)
            vals = [("", 0), ("Video+Audio", ""), (f"{f['height']}p", f["height"]), ("", 0),
                    ("", ""), (codec_name(video_codec(f)), ""), ("+ " + sound, ""), ("", 0),
                    (fmt_size(size) if size else "", size), (notes.get(video_codec(f), ""), "")]
            for c, (text, sort_key) in enumerate(vals):
                it = SortItem(text, sort_key if sort_key != "" else text.casefold())
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole, idx)
                elif c == 8 and size:
                    it.setToolTip(f"{self._bulk_name()} zusammen mit Ton, aus einigen Videos hochgerechnet")
                t.setItem(r, c, it)
            if version_of(f) == wish:
                chosen = r
        t.clearSelection()
        if chosen >= 0:
            t.selectRow(chosen)
        t.blockSignals(False)
        self._enable_sorting(t)
        QTimer.singleShot(0, self._scroll_to_format)
        length = fmt_duration(sum(_num0(e.get("duration")) for e in targets))
        self.hint_label.setText(
            missing + f"Größe geschätzt für {self._bulk_name()[0].lower() + self._bulk_name()[1:]} zusammen"
            + (f" (Spieldauer {length})" if length else "")
            + ". Zeile anklicken = übernehmen.")

    def _scroll_to_format(self):
        self.fmt_table.scrollTo(self.fmt_table.currentIndex())

    def _sample_formats(self):
        """Formate der bereits angesehenen Videos aus der aktuellen Liste."""
        return [self._scans[e["url"]] for e in self.shown_entries if self._scans.get(e["url"])]

    def on_format_row_changed(self):
        if self._bulk:
            # Erst nach dem Klick umbauen, sonst verschwindet die Zeile unter der Maus.
            QTimer.singleShot(0, self._take_bulk_row)
        else:
            self._update_plan()

    def _take_bulk_row(self):
        f = self._format_row() if self._bulk else None
        if f is None:
            return
        self.cmb_res.setCurrentIndex(self.cmb_res.findData("%dx%d" % format_dims(f)))
        self.cmb_codec.setCurrentIndex(self.cmb_codec.findData(video_codec(f)))

    def _download_bulk(self):
        jobs = [(e["url"], e.get("title") or e["url"]) for e in self._bulk_targets()]
        if self._plan and jobs:
            self.log(f"Auswahl für {len(jobs)} Video(s): {self._plan['preview']}")
            self._start_download(jobs, self._plan["selector"], self._plan["sort"], self._plan["preview"])

    def _load_formats_for_selection(self):
        if self.busy_loading():
            return
        sel = self.selected_video_entries()
        if len(sel) != 1:
            return
        e = sel[0]
        if self.fmt_source_url == e["url"]:
            return
        self._load_was_auto = False
        self._bulk = False
        self.info_label.setText(f"Lade Formate für: <b>{html.escape(e['title'])}</b> …")
        self.fmt_table.setRowCount(0)
        self.current_info = None
        self._pending_fmt_url = e["url"]
        self._reset_presets()
        self.status("Lade Formate …")
        self._start_info(e["url"], "video", flat=False)
        self._update_buttons()

    def _show_formats(self, info, source_url):
        self._bulk = False
        self._show_guide()
        self.current_info = info
        self.fmt_source_url = source_url
        title = info.get("title") or "?"
        channel = info.get("channel") or info.get("uploader") or ""
        up = info.get("upload_date") or ""
        dur = fmt_duration(info.get("duration"))
        bits = [html.escape(b) for b in [channel] if b]
        if up:
            bits.append(fmt_date(up))
        if dur:
            bits.append(dur)
        extra = " · ".join(bits)
        self.info_label.setText(
            f"<b>{html.escape(title)}</b>" + (f"<br>{extra}" if extra else "")
        )

        formats = info.get("formats") or []
        self._formats = list(formats)
        self._fill_presets(formats)
        self._render_format_table()
        self._update_plan()
        self.log(f"{len(formats)} Formate für „{title}“ geladen.")
        self.status(
            f"{self._fmt_shown} von {self._fmt_total} Formaten entsprechen der Vorauswahl."
        )

    def _format_matches_preset(self, f):
        """Passt eine Formatzeile zur aktuellen Vorauswahl?

        Auflösung 'kein Video (nur Audio)' -> ausschließlich Tonzeilen.
        Sonst (Video+Audio) -> ausschließlich Videozeilen; 'nur Audio'-Zeilen
        und Storyboards erscheinen dort nie.
        """
        audio_choice, codec, lang, res_sel = self.current_preset()
        kind = stream_kind(f)
        if kind not in ("audio", "video", "both"):
            return False
        fl = lang_base(f.get("language"))
        lang_ok = (not lang) or (not fl) or (fl == lang)
        if res_sel == "audio":
            if kind != "audio":
                return False
            fam = audio_family_info(f)[0]
            return (not audio_choice or fam == audio_choice) and lang_ok
        # Video+Audio-Modus
        if kind == "audio":
            return False
        if not lang_ok:
            return False
        if codec and video_codec(f) != codec:
            return False
        if res_sel not in ("best", ""):
            try:
                a, b = res_sel.lower().split("x", 1)
                if format_dims(f) != (int(a), int(b)):
                    return False
            except ValueError:
                return False
        return True

    def _update_filter_info(self):
        if self._fmt_total:
            mode_audio = self.cmb_audio.isEnabled() and self.current_preset()[3] == "audio"
            if mode_audio:
                extra = "Nur-Ton-Modus: es werden nur Tonspuren angeboten."
            else:
                extra = "Video+Audio wird zusammengefügt."
            self.hint_label.setText(
                f"{self._fmt_shown} von {self._fmt_total} Formaten passen. "
                f"{extra} Spaltenkopf = sortieren."
            )
        else:
            self.hint_label.setText(
                "Video-Zeilen werden mit der gewählten Tonspur (Audio/Sprache) kombiniert. "
                "Spaltenkopf anklicken = sortieren."
            )
        if self._fmt_total and not self.busy_downloading():
            self.status(
                f"{self._fmt_shown} von {self._fmt_total} Formaten entsprechen der Vorauswahl."
            )

    def _render_format_table(self):
        """Formattabelle gemäß Vorauswahl filtern/zeichnen (Sortierung bleibt)."""
        for col in (0, 3, 4, 7):    # ID, FPS, Container, kbit/s: nur bei einem einzelnen Video sinnvoll
            self.fmt_table.setColumnHidden(col, self._bulk)
        self.fmt_table.horizontalHeaderItem(8).setText("Größe zus." if self._bulk else "Größe (MiB)")
        if self._bulk:
            self._render_bulk_table()
            return
        formats = self._formats or []
        presets_ready = self.cmb_audio.isEnabled()
        shown = []
        for idx, f in enumerate(formats):
            if not isinstance(f, dict):
                f = {}
            if (not presets_ready) or self._format_matches_preset(f):
                shown.append((idx, f))
        self._fmt_total = len(formats)
        self._fmt_shown = len(shown)

        audio_choice, _codec, lang, res_sel = self.current_preset()
        mode_audio = presets_ready and res_sel == "audio"
        added_audio = None
        if presets_ready and not mode_audio:
            added_audio = pick_audio_stream(formats, audio_choice, lang)
        added_id = str(added_audio.get("format_id") or "") if added_audio else ""
        added_label = audio_family_info(added_audio)[1] if added_audio else ""

        t = self.fmt_table
        hdr = t.horizontalHeader()
        prev_sec = hdr.sortIndicatorSection()
        prev_ord = hdr.sortIndicatorOrder()
        t.setSortingEnabled(False)
        t.blockSignals(True)
        t.setRowCount(len(shown))
        for r, (orig_idx, f) in enumerate(shown):
            fid = str(f.get("format_id") or "")
            kind = stream_kind(f)
            vcodec = f.get("vcodec") or "none"
            acodec = f.get("acodec") or "none"
            note = f.get("format_note") or ""
            ext = f.get("ext") or ""
            flang = f.get("language") or ""
            # Video-Zeilen werden IMMER als Video+Audio angeboten
            typ = "nur Audio" if kind == "audio" else "Video+Audio"
            res = f.get("resolution") or ""
            if res in ("audio only", "None"):
                res = ""
            if not res and f.get("width") and f.get("height"):
                res = f"{f['width']}x{f['height']}"
            fps = f.get("fps")
            fps_s = f"{fps:.0f}" if isinstance(fps, (int, float)) and fps else ""
            br = f.get("tbr")
            if not br:
                br = f.get("abr") if kind == "audio" else f.get("vbr")
            br_s = f"{br:.0f}" if isinstance(br, (int, float)) and br else ""
            size = f.get("filesize") or f.get("filesize_approx")
            size_s = f"{size / 1048576:.2f}" if isinstance(size, (int, float)) and size else ""
            info_txt = " ".join(
                p for p in (f"[{flang}]" if flang else "", note) if p
            ).strip()
            vc_s = codec_name(video_codec(f))
            ac_s = "" if acodec == "none" else str(acodec)
            ac_tip = ac_s
            if kind == "video" and presets_ready:
                # Video-only-Zeile: Tonspur wird beim Herunterladen ergänzt
                if added_audio is not None:
                    ac_s = f"+ {added_id} {added_label}"
                    ac_tip = f"Wird mit Tonspur {added_id} ({added_label}) zusammengeführt."
                else:
                    ac_s = "– kein Ton"
                    ac_tip = "Keine passende Tonspur zur Vorauswahl gefunden."
            vals = [
                (fid, natural_key(fid)),
                (typ, typ.casefold()),
                (res, res_key(res)),
                (fps_s, num_key(fps)),
                (ext, ext.casefold()),
                (vc_s, vc_s.casefold()),
                (ac_s, ac_s.casefold()),
                (br_s, num_key(br)),
                (size_s, num_key(size)),
                (info_txt, info_txt.casefold()),
            ]
            for c, (v, key) in enumerate(vals):
                it = SortItem(str(v), key)
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole, orig_idx)
                    tip = f"Format-Code: {fid}\n{f.get('format') or ''}"
                    if kind == "video" and added_id:
                        tip += f"\nHerunterladen als Video+Audio: -f {fid}+{added_id}"
                    it.setToolTip(tip.strip())
                elif c == 5 and vc_s:
                    it.setToolTip(f"Genaue Bezeichnung: {vcodec}")
                elif c == 6 and ac_tip:
                    it.setToolTip(ac_tip)
                elif c == 9:
                    it.setToolTip(info_txt)
                t.setItem(r, c, it)
        t.clearSelection()
        t.blockSignals(False)
        self._enable_sorting(t)
        if 0 <= prev_sec < t.columnCount():
            t.sortItems(prev_sec, prev_ord)
        self._update_filter_info()

    # ---------------- Vorauswahl (Auflösung/Codec/Container/Ton/Sprache) ----------------
    def current_preset(self):
        """(Audio, Codec, Sprache, Auflösung). Codec '' = der effizienteste vorhandene;
        auch dann, wenn es den gewählten in dieser Auflösung nicht gibt."""
        codec = self.cmb_codec.currentData() or ""
        res = self.cmb_res.currentData() or "best"
        if codec and codec not in codecs_at(self._formats, res):
            codec = ""
        return (self.cmb_audio.currentData() or "", codec,
                self.cmb_lang.currentData() or "", res)

    def on_container_changed(self, *_):
        self.opts = {**self.opts, "merge_container": self.cmb_container.currentData()}
        save_options(self.settings, self.opts)
        self._update_plan()

    def _sync_container(self):
        cb = self.cmb_container
        cb.blockSignals(True)
        cb.setCurrentIndex(max(0, cb.findData(self.opts["merge_container"])))
        cb.blockSignals(False)
        cb.setEnabled(bool(self._formats) and self.cmb_res.currentData() != "audio")

    def _reset_presets(self):
        self._bulk = False
        self._show_guide()
        self._plan = None
        self._formats = []
        self._fmt_shown = 0
        self._fmt_total = 0
        self.plan_label.setText("Die Auswahl erscheint, sobald Formate geladen sind.")
        self._update_filter_info()
        for cb in (self.cmb_audio, self.cmb_codec, self.cmb_lang, self.cmb_res):
            cb.blockSignals(True)
            cb.clear()
            cb.blockSignals(False)
            cb.setEnabled(False)
        self.btn_subs.setEnabled(False)
        self.btn_langs.setEnabled(False)

    def on_preset_changed(self, *_):
        # Benutzerwahl merken (gilt dann beim nächsten Video, falls verfügbar)
        if not self.current_info:
            return
        # Nur das geänderte Menü ist eine Benutzerwahl, die anderen bleiben automatisch.
        combos = {"audio": self.cmb_audio, "codec": self.cmb_codec,
                  "lang": self.cmb_lang, "res": self.cmb_res}
        for key, cb in combos.items():
            if cb is self.sender():
                self._prefs[key] = cb.currentData() or ""
                if self.opts["remember_preset"]:
                    self.settings.setValue("preset/" + key, self._prefs[key])
        self._render_format_table()
        self._update_plan()

    def _fill_presets(self, formats):
        audio_only, video_only, both = [], [], []
        for f in formats or []:
            k = stream_kind(f)
            if k == "audio":
                audio_only.append(f)
            elif k == "video":
                video_only.append(f)
            elif k == "both":
                both.append(f)

        fams = {}
        for f in audio_only:
            key, label, _ = audio_family_info(f)
            fams.setdefault(key, label)
        codecs = sorted({video_codec(f) for f in video_only + both} - {""},
                        key=lambda k: (-codec_rank(k), k))
        langs = sorted({
            lang_base(f.get("language"))
            for f in formats or []
            if lang_base(f.get("language"))
        })
        dims = {}
        for f in video_only + both:
            w, h = format_dims(f)
            if w and h:
                key = f"{w}x{h}"
                dims[key] = max(dims.get(key, 0.0), _num0(f.get("fps")))
        dim_keys = sorted(
            dims, key=lambda k: (-int(k.split("x")[1]), -int(k.split("x")[0]))
        )

        def best_audio_family():
            if not audio_only:
                return ""
            best = max(audio_only, key=lambda f: (
                _num0(f.get("abr") or f.get("tbr")),
                _num0(f.get("filesize") or f.get("filesize_approx")),
            ))
            return audio_family_info(best)[0]

        orig_lang = ""
        for f in audio_only:
            if "original" in (f.get("format_note") or "").lower() and lang_base(f.get("language")):
                orig_lang = lang_base(f.get("language"))
                break

        rec_codec = "avc" if "avc" in codecs else ""

        p = self._prefs or {}
        want = {
            "audio": p.get("audio") if p.get("audio") is not None else best_audio_family(),
            "codec": p.get("codec") if p.get("codec") is not None else rec_codec,
            "lang": p.get("lang") if p.get("lang") is not None else orig_lang,
            "res": p.get("res") if p.get("res") is not None else "best",
        }
        if want["audio"] and want["audio"] not in fams:
            want["audio"] = best_audio_family()
        if want["codec"] and want["codec"] not in codecs:
            want["codec"] = rec_codec
        if want["lang"] and want["lang"] not in langs:
            want["lang"] = orig_lang if orig_lang in langs else ""
        if want["res"] not in ("best", "audio", "") and want["res"] not in dims:
            # Gewünschte Auflösung gibt es hier nicht -> nächstkleinere statt „beste“
            height = res_height(want["res"]) if self._bulk else min(
                int(x) for x in want["res"].split("x"))
            want["res"] = fitting_resolution(dim_keys, height) or (dim_keys or ["best"])[-1]
        elif p.get("res") is None and self.opts["start_height"] and dim_keys:
            want["res"] = fitting_resolution(dim_keys, self.opts["start_height"]) or dim_keys[-1]

        for cb in (self.cmb_audio, self.cmb_codec, self.cmb_lang, self.cmb_res):
            cb.blockSignals(True)
            cb.clear()
        self.cmb_audio.addItem("(egal)", "")
        for key in sorted(fams, key=lambda k: fams[k]):
            self.cmb_audio.addItem(fams[key], key)
            self.cmb_audio.setItemData(self.cmb_audio.count() - 1, fams[key], self.NAME_ROLE)
        self.cmb_codec.addItem("automatisch (effizientester)", "")
        for key in codecs:
            self.cmb_codec.addItem(codec_name(key), key)
        self.cmb_lang.addItem("(egal)", "")
        for l in langs:
            self.cmb_lang.addItem(l, l)
        self.cmb_res.addItem("(beste)", "best")
        for k in dim_keys:
            self.cmb_res.addItem(k, k)
        self.cmb_res.addItem("kein Video (nur Audio)", "audio")

        if self._bulk:
            self.cmb_lang.setItemText(0, "Original")
            for i, key in enumerate(dim_keys, 1):
                self.cmb_res.setItemText(i, f"bis {res_height(key)}p")

        def sel(cb, val):
            i = cb.findData(val)
            cb.setCurrentIndex(i if i >= 0 else 0)

        sel(self.cmb_audio, want["audio"])
        sel(self.cmb_codec, want["codec"])
        sel(self.cmb_lang, want["lang"])
        sel(self.cmb_res, want["res"])
        for cb in (self.cmb_audio, self.cmb_codec, self.cmb_lang, self.cmb_res):
            cb.blockSignals(False)
            cb.setEnabled(True)

    def _audio_langs(self):
        return sorted({lang_base(f.get("language")) for f in self._formats
                       if isinstance(f, dict) and stream_kind(f) == "audio"} - {""}, key=lang_name)

    def _langs_menu(self):
        """Menü mit allen Tonspur-Sprachen außer der unter „Sprache“ gewählten."""
        menu = CheckMenu(self)
        for code in self._audio_langs():
            if code == self.cmb_lang.currentData():
                continue
            act = menu.addAction(f"{lang_name(code)} ({code})")
            act.setCheckable(True)
            act.setChecked(code in self._extra_langs)
            act.toggled.connect(lambda on, c=code: self._toggle_extra_lang(c, on))
        return menu

    def on_langs_clicked(self):
        menu = self._langs_menu()
        menu.exec(self.btn_langs.mapToGlobal(self.btn_langs.rect().bottomLeft()))
        menu.deleteLater()

    def _toggle_extra_lang(self, code, on):
        self._extra_langs = [c for c in self._extra_langs if c != code] + ([code] if on else [])
        if self.opts["remember_preset"]:
            self.settings.setValue("preset/extra_langs", ",".join(self._extra_langs))
        self._update_plan()

    def _update_langs_button(self):
        lang, res = self.current_preset()[2:]
        langs = self._audio_langs()
        have = [c for c in self._extra_langs if c in langs and c != lang]
        usable = bool(lang) and len(set(langs) - {lang}) > 0 and res != "audio"
        self.btn_langs.setEnabled(usable)
        self.btn_langs.setText("+ " + ", ".join(have) if usable and have else "+ weitere")
        if usable:
            tip = ("Weitere Tonspuren in dieselbe Datei aufnehmen.\n"
                   "In VLC umschalten unter „Audio → Audiospur“.")
        elif res == "audio":
            tip = "Mehrere Tonspuren gibt es nur zusammen mit einem Video."
        elif len(langs) > 1:
            tip = "Zuerst links die Hauptsprache wählen."
        else:
            tip = "Dieses Video hat nur eine Tonspur-Sprache."
        self.btn_langs.setToolTip(tip)

    def on_subs_clicked(self):
        dlg = SubtitleDialog(available_subtitles(self.current_info), self.opts, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.opts = {**self.opts, **dlg.options()}
            save_options(self.settings, self.opts)
            self._update_plan()
        dlg.deleteLater()

    def _update_subs_button(self):
        """Knopf „Untertitel“ beschriften. Rückgabe: Zusatz für die Plan-Zeile."""
        has_video = bool(self.current_info and self.current_info.get("formats"))
        audio = self.current_preset()[3] == "audio"
        self.btn_subs.setEnabled(has_video and not audio)
        langs = split_langs(self.opts["subs_langs"]) if self.opts["subs_mode"] else []
        text = ", ".join(langs[:4]) + (f" +{len(langs) - 4}" if len(langs) > 4 else "")
        self.btn_subs.setText(text + " …" if langs else "keine …")
        if audio:
            self.btn_subs.setToolTip("Untertitel gibt es nur zusammen mit einem Video.")
            return ""
        self.btn_subs.setToolTip("Untertitelsprachen auswählen, die mitgeladen werden sollen")
        if not langs or not has_video:
            return ""
        usable = {c for c, _n, kind in available_subtitles(self.current_info)
                  if kind == "manual" or self.opts["subs_auto"]}
        have = [lang_name(c) for c in langs if c in usable]
        lack = [lang_name(c) for c in langs if c not in usable]
        out = " + Untertitel " + ", ".join(have) if have else ""
        if lack:
            out += f" (Untertitel {', '.join(lack)} nicht vorhanden)"
        return out

    def _update_size_hints(self):
        """Audio-Menü mit Größen, Codec-Menü mit Effizienz-Hinweisen beschriften."""
        formats = self._formats
        lang = self.current_preset()[2]
        choices = []
        for i in range(1, self.cmb_audio.count()):      # Eintrag 0 ist „(egal)“
            f = pick_audio_stream(formats, self.cmb_audio.itemData(i), lang) or {}
            size = _num0(f.get("filesize") or f.get("filesize_approx"))
            choices.append((self.cmb_audio.itemData(i, self.NAME_ROLE), size, None))
        for i, text in enumerate(size_labels(choices), 1):
            self.cmb_audio.setItemText(i, text)
        res = self.cmb_res.currentData() or "best"
        keys = [self.cmb_codec.itemData(i) for i in range(1, self.cmb_codec.count())]
        available = codecs_at(formats, res)
        res_name = f"{res_height(res)}p" if self._bulk else res
        for i, (key, text) in enumerate(zip(keys, codec_labels(keys, res_name, available)), 1):
            self.cmb_codec.setItemText(i, text)
            size = 0
            if self._bulk:
                continue
            if res != "audio" and key in available:
                plan = build_download_plan(formats, "", key, lang, res)
                size = selector_size(plan.get("selector", "").split("+")[0], formats)
            self.cmb_codec.setItemData(
                i, f"Bild bei diesem Video: {fmt_size(size)}" if size else None,
                Qt.ItemDataRole.ToolTipRole)

    def _codec_note(self, res_key):
        """Hinweis, wenn der gewählte Codec nicht (oder nur kleiner) verfügbar ist."""
        chosen = self.cmb_codec.currentData() or ""
        if not chosen or res_key == "audio":
            return ""
        if chosen not in codecs_at(self._formats, res_key):
            return f" ({codec_name(chosen)} gibt es in {res_key} nicht)"
        if res_key != "best":
            return ""
        tops = {}
        for f in self._formats:
            if isinstance(f, dict) and stream_kind(f) in ("video", "both"):
                key = video_codec(f)
                tops[key] = max(tops.get(key, 0), format_dims(f)[1])
        best = max(tops.values(), default=0)
        return f" (mit anderem Codec bis {best}p)" if best > tops.get(chosen, 0) else ""

    def _update_plan(self):
        self._sync_container()
        subs_text = self._update_subs_button()
        if subs_text:
            show_vlc_hint(self.vlc_label)
        self.vlc_label.setVisible(bool(subs_text and self.vlc_label.text()))
        info = self.current_info
        if not info or not info.get("formats"):
            self._plan = None
            self.plan_label.setText("Vorauswahl erscheint nach dem Laden eines Videos.")
            self._update_buttons()
            return
        self._update_size_hints()
        self._update_langs_button()
        self._update_container_column()
        if self._bulk:
            self._update_bulk_plan(subs_text)
            return
        audio_choice, codec, lang, res_key = self.current_preset()
        plan = build_download_plan(
            info.get("formats") or [], audio_choice, codec, lang, res_key, self.opts,
            self._extra_langs
        )
        self._plan = plan if not plan.get("error") else None
        row = self._selected_format_obj()
        audio = bool(plan) and plan.get("kind") == "audio"
        if row is not None:
            text = self._row_preview(row) + self._size_text(self._selected_row_selector()[0]) + subs_text
            audio = stream_kind(row) == "audio"
        elif self._plan:
            text = ("→ " + plan["preview"] + self._codec_note(res_key)
                    + self._size_text(plan["selector"]) + subs_text)
        else:
            text = plan["error"]
        self.plan_label.setText(text)
        self.btn_plan.setText("Audio herunterladen" if audio else "Video+Audio herunterladen")
        self._update_buttons()

    def _size_text(self, selector):
        size = selector_size(selector, self._formats) if selector else 0
        return f" · etwa {fmt_size(size)}" if size else ""

    def _row_container(self, f, added_audio):
        """(Container der fertigen Datei, Erklärung) für eine Zeile der Formattabelle."""
        kind = stream_kind(f)
        ext = (f.get("ext") or "").lower()
        chosen = self.opts["merge_container"]
        if kind == "audio":
            return result_ext(ext, "audio", self.opts), f"Tonspur auf dem Server: {ext}"
        if kind != "video" or added_audio is None:
            # Bild und Ton stecken schon in einer Datei; nur mp4/mkv packt yt-dlp um.
            out = chosen if chosen in ("mp4", "mkv") else ext
            tip = f"Datei auf dem Server: {ext}"
            if chosen == "webm" and out != "webm":
                tip += f"\nBild und Ton sind schon verpackt und passen nicht in webm, es bleibt {out}."
            return out, tip
        audio_choice, _codec, lang, _res = self.current_preset()
        extras = extra_audio_streams(self._formats, audio_choice, lang, self._extra_langs)
        out = result_ext("mkv" if extras else merged_ext(f, added_audio), "video", self.opts)
        tip = (f"Container der fertigen Datei: {out}\n"
               f"Auf dem Server: Bild {ext}, Ton {added_audio.get('ext') or '?'}")
        if chosen == "webm" and out != "webm":
            tip += "\nDiese Kombination passt nicht in webm, deshalb wird es mkv."
        return out, tip

    def _update_container_column(self):
        """Spalte „Container“ an Container, Ton und Sprachen anpassen (Zeilenwahl bleibt)."""
        t = self.fmt_table
        if self._bulk or not self._formats:
            return
        audio_choice, _codec, lang, res = self.current_preset()
        added = None if res == "audio" else pick_audio_stream(self._formats, audio_choice, lang)
        sorting = t.isSortingEnabled()
        t.setSortingEnabled(False)      # sonst springen Zeilen während der Schleife
        t.blockSignals(True)
        for r in range(t.rowCount()):
            f = self._formats[t.item(r, 0).data(Qt.ItemDataRole.UserRole)]
            out, tip = self._row_container(f if isinstance(f, dict) else {}, added)
            it = SortItem(out + (" (webm geht nicht)" if self.opts["merge_container"] == "webm" and out != "webm"
                          and res != "audio" else ""), out)
            it.setToolTip(tip)
            t.setItem(r, 4, it)
        t.blockSignals(False)
        t.setSortingEnabled(sorting)

    def _row_preview(self, f):
        """Beschreibung der angeklickten Tabellenzeile für die Plan-Zeile."""
        kind = stream_kind(f)
        w, h = format_dims(f)
        ext = (f.get("ext") or "").lower()
        fid = f.get("format_id")
        if kind == "audio":
            return (f"→ Angeklickte Zeile: Audio {fid} {audio_family_info(f)[1]}, "
                    f"Ergebnis .{result_ext(ext, 'audio', self.opts)}")
        text = f"→ Angeklickte Zeile: Video {fid} {codec_name(video_codec(f)) or ext}" + (f" {w}x{h}" if w and h else "")
        if kind == "video":
            audio_choice, _v, lang, _r = self.current_preset()
            af = pick_audio_stream(self._formats, audio_choice, lang)
            if af is None:
                return text + " – keine passende Tonspur zur Vorauswahl"
            text += (f" + Audio {af.get('format_id')} {audio_family_info(af)[1]}"
                     f" → Zusammenführung .{self._row_container(f, af)[0]}")
        best = max((format_dims(x)[1] for x in self._formats
                    if isinstance(x, dict) and stream_kind(x) in ("video", "both")), default=0)
        if h and best > h:
            text += f" (es gibt auch bis {best}p)"
        return text

    def on_plan_download_clicked(self):
        """Haupt-Knopf: angeklickte Zeile laden, sonst die Vorauswahl."""
        if self.busy_loading():
            return
        if self._bulk:
            self._download_bulk()
        elif self._selected_format_obj() is not None:
            self.on_download_clicked()
        else:
            self._download_plan()

    def _download_plan(self):
        if not self._plan:
            return
        info = self.current_info or {}
        url = info.get("webpage_url") or self.fmt_source_url
        if not url:
            return
        self.log("Vorauswahl: " + self._plan["preview"])
        self._start_download([(url, info.get("title") or url)], self._plan["selector"])

    # ---------------- Zielordner ----------------
    def on_choose_dest(self):
        cur = self.dest_edit.text().strip() or os.path.expanduser("~/Downloads")
        d = QFileDialog.getExistingDirectory(self, "Zielordner wählen", cur)
        if d:
            self.dest_edit.setText(d)

    # ---------------- Download ----------------
    def _dest_dir(self):
        return os.path.expanduser(self.dest_edit.text().strip() or "~/Downloads")

    def _prepare_dest(self):
        dest = self._dest_dir()
        try:
            os.makedirs(dest, exist_ok=True)
        except Exception as exc:
            QMessageBox.warning(self, "Zielordner", f"Kann Ordner nicht anlegen:\n{dest}\n{exc}")
            return None
        return dest

    def on_format_double_clicked(self, item):
        # Doppelklick = sofort herunterladen; nicht bei der Auswahl für viele Videos
        if not self._bulk:
            self.on_download_clicked()

    def on_download_clicked(self):
        if self.busy_loading():
            return
        fid, err = self._selected_row_selector()
        if err:
            self.log("Download nicht möglich: " + err)
            QMessageBox.warning(self, "Format", err)
            return
        if not fid:
            return
        info = self.current_info or {}
        url = info.get("webpage_url") or self.fmt_source_url
        if not url:
            return
        jobs = [(url, info.get("title") or url)]
        self._start_download(jobs, fid)

    def _set_dl_status(self, row, text):
        it = self.dl_table.item(row, 3)
        if it is not None:
            it.setText(text)

    def _start_download(self, jobs, selector, sort="", label=""):
        """Downloads starten bzw. an die laufende Liste anhängen.

        sort: yt-dlp-Sortierung (-S), wenn eine Auswahl für viele Videos gilt."""
        dest = self._prepare_dest()
        if not dest:
            return
        fid = label or selector     # Anzeige und Erkennung doppelter Aufträge
        fresh = [(u, t) for u, t in jobs if (u, fid) not in self._dl_active]
        if not fresh:
            self.status("Dieser Download steht schon in der Liste.")
            return
        audio_only = is_audio_selector(selector, self._formats)
        cookies = self.cookie_path()
        tasks = [
            (title or url,
             build_download_args(url, selector, dest, cookies, self.opts, audio_only, sort))
            for url, title in fresh
        ]
        self.log(f"Download mit Format {fid}: {len(fresh)} Video(s) nach {dest}")
        if self.busy_downloading():
            if self.download_worker.add_jobs(tasks):
                self._add_download_rows(fresh, fid)
                self.status(f"{len(fresh)} Video(s) an die Download-Liste angehängt.")
            else:
                self._dl_late.append((fresh, fid, tasks))   # Worker endet gerade
            return
        self._launch_downloads(fresh, fid, tasks)

    def _launch_downloads(self, jobs, fid, tasks):
        self._dl_count = 0
        self._dl_notes = 0
        self._dl_cancelled = False
        self._dl_active.clear()
        self._dl_keys.clear()
        self.overall_bar.setValue(0)
        self.dl_table.setRowCount(0)
        self._add_download_rows(jobs, fid)
        self.status(f"Starte Download ({fid}) …")
        self.btn_stop_dl.setEnabled(True)
        w = self.download_worker = DownloadWorker(tasks)
        w.line.connect(self.log)
        w.item.connect(self.on_download_item)
        w.item_progress.connect(self.on_item_progress)
        w.item_info.connect(self.on_item_info)
        w.item_error.connect(self.on_item_error)
        w.item_done.connect(self.on_item_done)
        w.item_note.connect(self.on_item_note)
        w.item_skipped.connect(self.on_item_skipped)
        w.done.connect(self.on_download_done)
        self._run_worker(w, self._on_download_finished)
        self._update_buttons()

    def _add_download_rows(self, jobs, fid):
        first = self.dl_table.rowCount()
        self.dl_table.setRowCount(first + len(jobs))
        self._dl_count += len(jobs)
        for i, (url, title) in enumerate(jobs, first):
            self._dl_active.add((url, fid))
            self._dl_keys.append((url, fid))
            it_t = QTableWidgetItem(title or url)
            it_t.setToolTip(url)
            self.dl_table.setItem(i, 0, it_t)
            self.dl_table.setItem(i, 1, QTableWidgetItem(fid))
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setTextVisible(True)
            bar.setFormat("%p%")
            self.dl_table.setCellWidget(i, 2, bar)
            self.dl_table.setItem(i, 3, QTableWidgetItem("wartet"))
            stop = QPushButton("Abbrechen")
            stop.setToolTip("Nur dieses Video abbrechen; die übrigen werden weiter geladen.")
            stop.setStyleSheet("padding: 2px 8px;")
            stop.clicked.connect(lambda _=False, row=i: self.on_stop_one(row))
            self.dl_table.setCellWidget(i, 4, stop)
        self._show_dl_count()
        self.tabs.setCurrentIndex(0)

    def _show_dl_count(self):
        states = [self.dl_table.item(r, 3).text() for r in range(self.dl_table.rowCount())]
        done, failed, skipped = (sum(t.startswith(word) for t in states)
                                 for word in ("fertig", "Fehler", "abgebrochen"))
        self.tabs.setTabText(0, "Downloads" + (
            f" ({done} von {len(states)} fertig" + (f", {failed} Fehler" if failed else "")
            + (f", {skipped} abgebrochen" if skipped else "") + ")" if states else ""))

    def _on_download_finished(self):
        w = self.sender()
        self._worker_finished(w)
        if self.download_worker is w:
            self.download_worker = None
        self.btn_stop_dl.setEnabled(False)
        late, self._dl_late = self._dl_late, []
        for jobs, fid, tasks in late:
            if self.busy_downloading():
                self.download_worker.add_jobs(tasks)
                self._add_download_rows(jobs, fid)
            else:
                self._launch_downloads(jobs, fid, tasks)
        self._update_buttons()

    def on_stop_one(self, row):
        """Knopf „Abbrechen“ in einer Zeile: nur dieses Video."""
        if self.busy_downloading():
            if self.download_worker.skip(row + 1):      # läuft gerade: yt-dlp muss erst enden
                self.dl_table.cellWidget(row, 4).setEnabled(False)
                self._set_dl_status(row, "wird abgebrochen …")
            else:
                self._set_dl_status(row, "abgebrochen")
                self._close_row(row)

    def on_item_skipped(self, nr):
        self._set_dl_status(nr - 1, "abgebrochen")
        self._item_over(nr)

    def _close_row(self, row):
        """Zeile ist erledigt: Knopf weg, derselbe Download darf neu gestartet werden."""
        stop = self.dl_table.cellWidget(row, 4)
        if stop is not None:
            stop.hide()
            self.dl_table.removeCellWidget(row, 4)
            self._dl_active.discard(self._dl_keys[row])
        self._show_dl_count()

    def _item_over(self, nr):
        """Download nr ist vorbei (fertig, Fehler oder abgebrochen)."""
        self._close_row(nr - 1)
        self.overall_bar.setValue(int((nr / max(1, self._dl_count)) * 100))

    def on_item_info(self, nr, text):
        if self._row_open(nr - 1):
            self._set_dl_status(nr - 1, text)

    def _row_open(self, row):
        """Läuft oder wartet noch und wird nicht gerade abgebrochen."""
        stop = self.dl_table.cellWidget(row, 4)
        return stop is not None and stop.isEnabled()

    def on_item_note(self, nr, note):
        self._set_dl_status(nr - 1, f"fertig, {note}")
        it = self.dl_table.item(nr - 1, 3)
        if it is not None:
            it.setToolTip("Bild und Ton sind vollständig, aber diese Untertitel sind NICHT in der "
                          "Datei.\nAbgelehnt heißt: YouTube lässt gerade keine weiteren "
                          "Untertitel-Abrufe zu.\nSpäter erneut versuchen, am besten mit nur einer Sprache.")
            it.setForeground(QColor("#b34700"))
        self._dl_notes += 1

    def on_item_error(self, nr, msg):
        it = self.dl_table.item(nr - 1, 3)
        if it is not None:
            it.setToolTip(msg)      # Grund beim Überfahren von „Fehler“

    def on_download_item(self, nr, count, title):
        self.status(f"Lade {nr}/{count}: {title}")
        if self._row_open(nr - 1):
            self._set_dl_status(nr - 1, "lädt …")
        self.dl_table.scrollToItem(self.dl_table.item(nr - 1, 0))
        self.overall_bar.setValue(int(((nr - 1) / max(1, count)) * 100))

    def on_item_progress(self, nr, pct):
        bar = self.dl_table.cellWidget(nr - 1, 2)
        if bar is not None:
            bar.setValue(int(pct))
        count = max(1, self._dl_count)
        self.overall_bar.setValue(int((((nr - 1) + pct / 100.0) / count) * 100))

    def on_item_done(self, nr, ok):
        bar = self.dl_table.cellWidget(nr - 1, 2)
        if bar is not None:
            bar.setValue(100 if ok else 0)
        self._set_dl_status(nr - 1, "fertig" if ok else "Fehler")
        self._item_over(nr)

    def on_download_done(self, ok, fail):
        self._dl_active.clear()
        if self._dl_cancelled:
            for r in range(self.dl_table.rowCount()):
                it = self.dl_table.item(r, 3)
                if it is not None and not it.text().startswith(("fertig", "Fehler")):
                    it.setText("abgebrochen")
                self._close_row(r)
            self.status(f"Download abgebrochen: {ok} fertig, {fail} fehlgeschlagen.")
        elif ok and not fail:
            self.status(f"Fertig: {ok} Download(s) erfolgreich." + (
                f" Bei {self._dl_notes} fehlen Untertitel – siehe Status." if self._dl_notes else ""))
        elif ok and fail:
            self.status(f"Fertig: {ok} erfolgreich, {fail} fehlgeschlagen.")
        elif not fail:
            self.status("Download abgebrochen.")
        else:
            self.status(f"Download fehlgeschlagen ({fail}). Siehe Protokoll.")
        self.log(f"Download beendet: {ok} erfolgreich, {fail} fehlgeschlagen.")
        if not self._dl_cancelled:
            if self.opts["notify_done"] and not self.isActiveWindow():
                self._notify(self.status_label.text())
        self._update_buttons()

    def _notify(self, text):
        QApplication.alert(self)        # Symbol in der Taskleiste hervorheben (überall möglich)
        if shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "-a", "yt-Formate", "-i", "video-x-generic",
                              "yt-Formate", text])

    def on_stop_download(self):
        if self.download_worker is not None and self.download_worker.isRunning():
            self._dl_cancelled = True
            self._dl_late.clear()
            self.status("Breche Download ab …")
            self.download_worker.stop()


def main():
    if not YTDLP:
        app = QApplication(sys.argv)
        QMessageBox.critical(
            None, "yt-Formate",
            "yt-dlp wurde nicht gefunden.\n\nBitte installieren oder in den PATH "
            "legen (Linux: z. B. ~/.local/bin/yt-dlp, Windows: yt-dlp.exe in den Ordner „tools“ neben dem Programm).",
        )
        return 1
    QApplication.setOrganizationName("pg")
    QApplication.setApplicationName("ytformate")
    app = QApplication(sys.argv)
    if WINDOWS:
        app.setStyle("Fusion")      # farbige Bereiche sehen damit überall gleich aus
    app.setApplicationDisplayName("yt-Formate")
    app.setWindowIcon(QIcon(os.path.join(APP_DIR, "ytformate.svg")))
    german = QTranslator(app)       # Knöpfe wie „Ja“ und „Abbrechen“ in Qt-Dialogen
    if german.load("qtbase_de", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(german)
    win = MainWin()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
