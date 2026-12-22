#!/bin/sh
# yt-Formate für den aktuellen Benutzer einrichten (ohne Administratorrechte).
#   ./installieren.sh              installieren oder aktualisieren
#   ./installieren.sh --entfernen  Programm wieder entfernen (Videos und Einstellungen bleiben)
set -eu

SRC=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ ! -f "$SRC/ytformate.py" ]; then SRC=$(dirname -- "$SRC"); fi     # im Git-Projekt eine Ebene höher
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
BIN=$HOME/.local/bin
APP=$DATA/ytformate
START=$BIN/yt-formate
MENU=$DATA/applications/yt-formate.desktop
ICON=$DATA/icons/hicolor/scalable/apps/yt-formate.svg

refresh() {     # Menü neu einlesen, wo es das Werkzeug gibt
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$DATA/applications" >/dev/null 2>&1 || true
    fi
}

if [ "${1:-}" = "--entfernen" ]; then
    rm -f "$APP/ytformate.py" "$APP/hilfe.py" "$APP/ytformate.svg" "$APP/README.md" "$START" "$MENU" "$ICON"
    rm -rf "$APP/__pycache__"
    rmdir "$APP" 2>/dev/null || true
    refresh
    echo "yt-Formate ist entfernt. Videos und Einstellungen (~/.config/pg/ytformate.conf) bleiben erhalten."
    exit 0
fi

PATH=$BIN:$PATH
export PATH
# Eigene virtuelle Umgebung (falls PyQt6 per pip installiert wurde), sonst das System-Python
PY=python3
if [ -x "$APP/venv/bin/python" ]; then PY=$APP/venv/bin/python; fi

missing=0
need() {
    echo "FEHLT: $1"
    missing=1
}
"$PY" -c 'import PyQt6.QtWidgets, PyQt6.QtSvg' 2>/dev/null || need "PyQt6 mit QtSvg (Python-Bibliothek für die Oberfläche)"
command -v yt-dlp >/dev/null 2>&1 || need "yt-dlp (lädt die Videos)"
command -v ffmpeg >/dev/null 2>&1 || need "ffmpeg (fügt Bild und Ton zusammen)"
command -v ffprobe >/dev/null 2>&1 || need "ffprobe (gehört zu ffmpeg)"
command -v deno >/dev/null 2>&1 || need "deno (braucht yt-dlp, um alle YouTube-Formate zu finden)"

mkdir -p "$APP" "$BIN" "$(dirname "$MENU")" "$(dirname "$ICON")"
for f in ytformate.py hilfe.py ytformate.svg README.md; do
    cp "$SRC/$f" "$APP/$f"
done
cp "$SRC/ytformate.svg" "$ICON"

cat >"$START" <<START_EOF
#!/bin/sh
# ~/.local/bin zuerst: dort liegt meist das neuere yt-dlp
PATH="\$HOME/.local/bin:\$PATH"
export PATH
exec "$PY" "$APP/ytformate.py" "\$@"
START_EOF
chmod 755 "$START"

cat >"$MENU" <<MENU_EOF
[Desktop Entry]
Type=Application
Name=yt-Formate
Comment=Videos und Kanäle in gewünschter Auflösung herunterladen
Exec="$START"
Icon=$ICON
Terminal=false
StartupNotify=true
StartupWMClass=ytformate
Categories=AudioVideo;Video;
Keywords=YouTube;Video;Download;yt-dlp;
MENU_EOF
refresh

echo "yt-Formate ist eingerichtet: im Anwendungsmenü unter „yt-Formate“ oder mit $START"
if [ "$missing" = 1 ]; then
    echo "Damit alles funktioniert, bitte noch die oben genannten Programme installieren (siehe LINUX-ANLEITUNG.md)."
    exit 2
fi
