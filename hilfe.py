# -*- coding: utf-8 -*-
"""Hilfefenster von yt-Formate: links die Themen, rechts eine kurze Erklärung."""
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QListWidget, QSplitter, QTextBrowser, QVBoxLayout,
)

TOPICS = (
    ("Erste Schritte", """
<ol>
<li>Link eines Videos ins URL-Feld einfügen oder aus dem Browser ins Fenster ziehen.
Er wird automatisch geladen.</li>
<li>Bei <b>Vorauswahl</b> Auflösung, Video-Codec, Container, Ton und Sprache einstellen. Die Zeile
darunter zeigt, was geladen wird.</li>
<li><b>Video+Audio herunterladen</b> drücken. Die Datei landet im <b>Zielordner</b>, der oben
im Fenster steht.</li>
</ol>
<p>Es gehen auch viele andere Seiten als YouTube.</p>"""),
    ("Formate und Vorauswahl", """
<p>YouTube speichert Bild und Ton getrennt. Die App lädt beides und fügt es zu einer Datei
zusammen.</p>
<ul>
<li><b>Auflösung:</b> Voreingestellt ist 360p. Eine andere Wahl merkt sich die App. „(beste)“ nimmt die größte. „kein Video (nur Audio)“ lädt nur den Ton.</li>
<li><b>Video-Codec:</b> So ist das Bild gespeichert. Für dieselbe Bildqualität braucht <b>AV1</b> am
wenigsten Platz, dann <b>VP9</b>, dann <b>H.264</b>. H.264 läuft dafür auf jedem Gerät, AV1 nur auf
neueren flüssig. YouTube legt die Datenrate selbst fest, deshalb ist die Datei des effizientesten
Codecs nicht immer die kleinste. Die Zeile unter den Menüs nennt die ungefähre Größe.</li>
<li><b>Container:</b> Nur die Verpackung und Dateiendung, praktisch ohne Einfluss auf Größe und
Qualität. <b>mp4</b> läuft überall, <b>mkv</b> nimmt alles auf, <b>webm</b> geht nur mit VP9 oder AV1
und Opus-Ton (sonst wird es mkv). „Automatisch“ wählt den passenden.</li>
<li><b>Audio:</b> Opus ist bei gleicher Klangqualität meist sparsamer. AAC (m4a) läuft
dafür fast überall.</li>
<li><b>Sprache:</b> Tonspur, falls das Video mehrere hat. Mit <b>+ weitere</b> kommen
zusätzliche Sprachen in dieselbe Datei. In VLC umschalten unter
<i>Audio → Audiospur</i>.</li>
</ul>
<p>Der grüne Knopf lädt genau das, was links neben ihm steht. Wer es genauer will, klickt in
der Tabelle eine Zeile an: Dann lädt er diese Zeile (oder Doppelklick). Eine Änderung der
Vorauswahl hebt das wieder auf. Ein Klick auf einen Spaltenkopf sortiert.</p>"""),
    ("Kanäle und Playlists", """
<p>Bei einem Kanal- oder Playlist-Link erscheint eine Videoliste.</p>
<ul>
<li><b>Schnellwahl:</b> setzt den Zeitraum mit einem Klick, z. B. „letzte 30 Tage“ oder „Jahr 2025“.</li>
<li><b>Von / Bis:</b> Datum eintippen und Enter drücken. Im Kalender genügt es, Jahr oder Monat
umzustellen. Danach <b>Zeitraum übernehmen</b>; der Knopf ist blau, solange das noch aussteht.</li>
<li><b>Alle auf einmal:</b> Sobald die Liste da ist, gilt die Auswahl unten für alle Videos. Auflösung,
Codec und Ton einstellen und den grünen Knopf drücken.</li>
<li><b>„bis 720p“</b> heißt: höchstens 720p. Hat ein Video die gewünschte Fassung nicht, nimmt die App
die nächstbeste. Kein Video wird deswegen ausgelassen.</li>
<li><b>Grob geschätzte Größe:</b> Die App sieht sich im Hintergrund bis zu sechs Videos an und rechnet
hoch. Das kann um ein Drittel danebenliegen. Darauf warten muss man nicht. Sind Videos markiert, gilt die Größe nur für diese.</li>
<li><b>Anleitung ▾</b> rechts oben im Bereich „Formate“ klappt den Erklärtext ein oder aus.</li>
<li><b>Tabelle:</b> zeigt nur Fassungen, die in diesen Videos vorkommen. Fehlt die gewünschte, steht
darüber, was stattdessen geladen wird.</li>
<li><b>Nur einige:</b> mit Strg oder Umschalt markieren. <b>Nur eines:</b> anklicken, dann erscheinen
seine genauen Formate. <b>Markierung aufheben</b> führt zurück zu allen.</li>
</ul>"""),
    ("Untertitel", """
<p>Sobald ein Video geladen ist, lassen sich beim Knopf <b>Untertitel</b> eine oder mehrere
Sprachen anhaken.</p>
<ul>
<li><b>Eingebettet:</b> Die Untertitel stecken in der Videodatei. In VLC umschalten unter
<i>Untertitel → Untertitelspur</i>.</li>
<li><b>VLC zeigt trotz gewählter Spur keinen Text?</b> Unter Manjaro und Arch fehlt dann
meist das Paket <code>vlc-plugin-freetype</code>. VLC nach dem Installieren neu starten.
Ob es fehlt, zeigt die App auch direkt im Hauptfenster, sobald Untertitel gewählt sind.</li>
<li><b>Eigene Datei:</b> liegt neben dem Video.</li>
<li><b>Automatisch erzeugte</b> enthalten oft Fehler. </li>
<li><b>„Von YouTube abgelehnt“:</b> YouTube begrenzt die Abrufe. Das Video ist dann vollständig,
enthält aber diese Untertitel nicht. Später erneut versuchen, am besten mit nur einer Sprache.</li>
</ul>"""),
    ("Downloads und Fehler", """
<ul>
<li>Während eines Downloads können weitere gestartet werden. Sie reihen sich hinten ein.</li>
<li><b>Abbrechen</b> in einer Zeile stoppt nur dieses Video, die übrigen laufen weiter.
<b>Alle Downloads abbrechen</b> stoppt die ganze Liste. Angefangene Dateien werden beim nächsten
Versuch normalerweise fortgesetzt.</li>
<li>Steht bei einem Video <b>Fehler</b>, zeigt der Mauszeiger darauf den Grund. Mehr steht
unten im Reiter <b>Protokoll</b>.</li>
<li>Schlagen plötzlich viele Downloads fehl, hilft oft
<i>Einstellungen → Cookies &amp; yt-dlp → Aktualisieren</i>.</li>
<li>Verlangt die Meldung eine Anmeldung („Sign in …“): siehe Thema <b>Cookies</b>.</li>
</ul>"""),
    ("Cookies", """
<p><b>Kurz: Für normale öffentliche Videos sind Cookies nicht nötig.</b> Der Haken
„Cookies verwenden“ kann dann aus bleiben.</p>
<p>Mit Cookies ruft die App eine Seite so ab, als wäre man dort angemeldet. Das hilft bei:</p>
<ul>
<li>Meldungen wie „Sign in to confirm you're not a bot“</li>
<li>Videos mit Altersbeschränkung</li>
<li>privaten Videos und Videos nur für Mitglieder, auf die das eigene Konto
Zugriff hat</li>
</ul>
<p><b>Der Haken ist gesetzt, bringt aber nichts?</b> Dann enthält die Cookie-Datei
wahrscheinlich keine gültige Anmeldung, zum Beispiel weil sie abgelaufen ist. Die App lädt
dann ohne Anmeldung. Abhilfe: unter <i>Einstellungen → Cookies &amp; yt-dlp</i> auf
„direkt aus dem Browser“ umstellen und den Browser wählen, in dem man angemeldet ist.</p>
<p><b>Welches Konto wird benutzt?</b> Aus dem Browser normalerweise das, das dort auf
youtube.com oben rechts zu sehen ist; aus einer Datei das Konto, das beim Exportieren aktiv
war. Die App selbst kennt das Konto nicht.</p>
<p><b>Vorsicht:</b> Die Cookie-Datei nie weitergeben, sie kann Zugang zum Konto geben. Bei
sehr vielen Downloads kann YouTube das Konto vorübergehend einschränken.</p>"""),
    ("Einstellungen: Allgemein", """
<ul>
<li><b>Link automatisch laden:</b> ohne Klick auf „Laden“.</li>
<li><b>Link aus der Zwischenablage:</b> übernimmt einen kopierten YouTube-Link, sobald man
in dieses Fenster wechselt.</li>
<li><b>Sofort herunterladen:</b> startet bei einzelnen Videos den Download ohne weiteren Klick.</li>
<li><b>Vorauswahl merken:</b> gilt auch nach dem nächsten Programmstart.</li>
<li><b>Voreingestellte Auflösung:</b> gilt, bis im Hauptfenster eine andere gewählt wird; zu Beginn 360p.</li>
<li><b>Titelsprache:</b> Sprache der Videotitel in Listen, nicht des Tons.</li>
<li><b>Nach dem Download:</b> Benachrichtigung zeigen oder Zielordner öffnen.</li>
</ul>"""),
    ("Einstellungen: Download", """
<ul>
<li><b>Dateiname:</b> Vorlage wählen. Mit [ID] können gleichnamige Videos nicht
verwechselt werden.</li>
<li><b>Unterordner je Kanal:</b> sortiert die Dateien nach Kanal.</li>
<li><b>Video speichern als:</b> MP4 oder MKV, ohne Qualitätsverlust.</li>
<li><b>Nur-Audio speichern als:</b> MP3 läuft überall, kostet aber etwas Qualität.</li>
<li><b>Einbetten:</b> schreibt Titel, Kanal und Kapitel sowie das Vorschaubild in die Datei.</li>
<li><b>Geschwindigkeit höchstens:</b> lässt Bandbreite für anderes übrig.</li>
<li><b>Weitere yt-dlp-Optionen:</b> für Fortgeschrittene. <code>--sponsorblock-remove
sponsor</code> schneidet zum Beispiel bekannte Werbeblöcke heraus.</li>
</ul>"""),
    ("Fenster aufteilen", """
<p>Unten wechseln die Reiter zwischen <b>Downloads</b> und <b>Protokoll</b>.</p>
<p>Zwischen den farbigen Bereichen liegen Griffe mit Punkten. Dort wird der Mauszeiger zum
Doppelpfeil: ziehen macht den einen Bereich größer und den anderen kleiner. Die Aufteilung
bleibt gespeichert.</p>
<p>In der Tabelle <b>Downloads</b> lassen sich auch die Spalten ändern: Die Linie zwischen zwei
Spaltenköpfen ziehen ändert die Breite, den Spaltenkopf selbst ziehen die Reihenfolge.</p>"""),
    ("Tastenkürzel", """
<table cellpadding="4">
<tr><td><b>Enter</b> im URL-Feld</td><td>Link laden</td></tr>
<tr><td><b>Strg+,</b></td><td>Einstellungen</td></tr>
<tr><td><b>F1</b></td><td>diese Hilfe</td></tr>
</table>"""),
)


class HelpDialog(QDialog):
    def __init__(self, parent=None, topic=""):
        super().__init__(parent)
        self.setWindowTitle("Hilfe")
        self.resize(820, 540)
        self.topics = QListWidget()
        self.topics.addItems([title for title, _ in TOPICS])
        self.text = QTextBrowser()
        self.topics.currentRowChanged.connect(self._show)
        split = QSplitter()
        split.addWidget(self.topics)
        split.addWidget(self.text)
        split.setStretchFactor(1, 1)
        split.setSizes([220, 600])
        buttons = QDialogButtonBox()
        buttons.addButton("Schließen", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(self.reject)
        root = QVBoxLayout(self)
        root.addWidget(split, 1)
        root.addWidget(buttons)
        self.show_topic(topic)

    def show_topic(self, topic):
        titles = [title for title, _ in TOPICS]
        self.topics.setCurrentRow(titles.index(topic) if topic in titles else 0)

    def _show(self, row):
        title, body = TOPICS[row]
        self.text.setHtml(f"<h2>{title}</h2>{body}")
