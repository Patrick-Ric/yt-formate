# yt-Formate unter Linux einrichten (Anleitung für die KI)

Diese Datei richtet sich an eine KI, die auf einem **Linux-Rechner** arbeitet. Die App ist ein
Python-Programm und muss nicht gebaut werden: fehlende Programme besorgen, Skript ausführen,
ausprobieren. Der Mensch am Rechner muss nicht programmieren können: kurz und auf Deutsch erklären.

## 1. Ziel

- „yt-Formate“ steht im Anwendungsmenü und startet per Klick.
- yt-dlp, ffmpeg und deno sind da und aktuell genug für YouTube.
- Die Prüfliste in Abschnitt 6 ist wirklich ausprobiert.

## 2. Ausgangslage

- Entwickelt und getestet unter **Manjaro** (KDE, Wayland mit XWayland) mit Python 3.14,
  PyQt6 6.12.1 und yt-dlp 2026.12.12.
- Auf anderen Distributionen ist die App **noch nicht getestet**. Paketnamen unten vor dem Installieren mit
  der Paketsuche prüfen.
- `installieren.sh` richtet nur für den aktuellen Benutzer ein, braucht kein `sudo` und lädt nichts
  herunter. Es meldet, was fehlt.

| Datei | Zweck |
|---|---|
| `ytformate.py`, `hilfe.py`, `ytformate.svg` | die App |
| `installieren.sh` | einrichten, aktualisieren, mit `--entfernen` wieder entfernen |
| `README.md` | Bedienung und Technik im Detail |
| `test_einstellungen.py`, `test_offscreen.py` | Tests, siehe Abschnitt 7 |

## 3. Fehlende Programme

Zuerst feststellen, was schon da ist (`/etc/os-release`, `yt-dlp --version`, `ffmpeg -version`,
`deno --version`, `python3 -c "import PyQt6.QtSvg"`). Dann einmal gesammelt fragen, bevor etwas
installiert wird. Befehle mit `sudo` gibt der Mensch selbst frei.

| Distribution | Pakete |
|---|---|
| Arch, Manjaro | `python-pyqt6 qt6-svg ffmpeg deno yt-dlp` |
| Debian, Ubuntu, Mint | `python3-pyqt6 python3-pyqt6.qtsvg ffmpeg libxcb-cursor0` |
| Fedora | `python3-pyqt6 ffmpeg` (volles ffmpeg über RPM Fusion) |
| openSUSE | `python3-PyQt6 ffmpeg` |

**PyQt6 zu alt oder nicht im Angebot?** Virtuelle Umgebung genau hier anlegen, das Skript und der
Starter benutzen sie dann von selbst:

```sh
python3 -m venv ~/.local/share/ytformate/venv
~/.local/share/ytformate/venv/bin/pip install PyQt6
```

**yt-dlp muss aktuell sein.** Bei Debian, Ubuntu und Mint ist das Paket meist zu alt. Dann die
offizielle Datei `yt-dlp` von https://github.com/yt-dlp/yt-dlp/releases/latest nehmen, Prüfsumme mit
`SHA2-256SUMS` vergleichen, nach `~/.local/bin/yt-dlp` legen und ausführbar machen. Vorteil: Der Knopf
„Einstellungen → Cookies & yt-dlp → Aktualisieren“ funktioniert. Bei einem Paket der
Distribution kommen Aktualisierungen über die Paketverwaltung.

**deno** braucht yt-dlp als JavaScript-Umgebung, sonst fehlen YouTube-Formate. Wo es kein Paket
gibt: `deno-x86_64-unknown-linux-gnu.zip` von https://github.com/denoland/deno/releases/latest
(für ARM die `aarch64`-Datei), Prüfsumme vergleichen, `deno` nach `~/.local/bin` legen.

Nur Paketverwaltung, PyPI und diese beiden GitHub-Seiten benutzen.

## 4. Einrichten

```sh
sh installieren.sh            # im ZIP-Paket
sh linux/installieren.sh      # im GitHub-Projekt
```

Das Skript kopiert die App nach `~/.local/share/ytformate`, legt den Starter
`~/.local/bin/yt-formate` an und trägt sie ins Menü ein. Meldet es `FEHLT: …` (Rückgabewert 2), das
Fehlende installieren und das Skript erneut ausführen. Danach wird der entpackte Ordner nicht mehr
gebraucht. Wer ein Symbol auf dem Desktop möchte, kopiert
`~/.local/share/applications/yt-formate.desktop` dorthin.

## 5. Mögliche Stolpersteine

| Anzeichen | Ursache und Abhilfe |
|---|---|
| Startet nicht, „could not load the Qt platform plugin xcb“ | unter Debian/Ubuntu fehlt meist `libxcb-cursor0` |
| Startet nicht unter reinem Wayland | die App nutzt X11 über XWayland; dieses installieren oder testweise `QT_QPA_PLATFORM=wayland yt-formate` |
| Startet aus dem Menü nicht | `~/.local/bin/yt-formate` im Terminal ausführen, dort steht der Fehler |
| Nur wenige YouTube-Formate | deno fehlt oder yt-dlp ist zu alt |
| Bild und Ton bleiben zwei Dateien | ffmpeg fehlt |
| Eingebettete Untertitel in VLC nicht sichtbar | unter Arch/Manjaro fehlt meist das Paket `vlc-plugin-freetype` |
| „429 Too Many Requests“ | YouTube bremst; später mit weniger Videos versuchen |
| Fehler beim Start mit altem PyQt6 | neueres PyQt6 über die virtuelle Umgebung aus Abschnitt 3 |

## 6. Prüfliste

- [ ] Start über das Anwendungsmenü, Symbol stimmt.
- [ ] YouTube-Link einfügen: Formate bis zur höchsten Auflösung erscheinen.
- [ ] Link aus dem Browser ins Fenster ziehen.
- [ ] Ein kurzes Video in 360p laden: eine Datei mit Bild und Ton im Zielordner.
- [ ] Kanal-Link: Liste erscheint, Schnellwahl des Zeitraums wirkt.
- [ ] Zwei kurze Videos laden und eines davon abbrechen: Das andere läuft weiter.
- [ ] App neu starten: Auswahl und Zielordner sind erhalten.

Nur wenige kurze Videos laden, sonst bremst YouTube.

## 7. Falls am Quelltext etwas geändert werden muss

Aussehen und Bedienung sollen so bleiben; nur Fehler beheben. Danach beide Tests ausführen
(je unter zwei Minuten) und `installieren.sh` erneut starten:

```sh
QT_QPA_PLATFORM=offscreen python3 test_einstellungen.py     # ohne Netz, braucht pgrep und pkill
QT_QPA_PLATFORM=offscreen python3 test_offscreen.py         # mit Netz, lädt kurze Videos nach /tmp
```

Einstellungen liegen in `~/.config/pg/ytformate.conf`, der Zwischenspeicher in
`~/.cache/ytformate/`. Beim Entfernen bleiben Einstellungen und Videos erhalten.

PyQt6 steht unter der GPL v3: Bei Weitergabe den Quelltext mitgeben. Das ist hier ohnehin der Fall.
