# Sichere Worker-Testausführung – Entscheidungsvorlage (30.10.2026)

**Status (30.10.2026, abends): Entscheidung getroffen – Windows Sandbox als Pilot (a),
4 GB RAM, nur synthetische Testprojekte.** Umsetzung und Stand:
[WINDOWS_SANDBOX_PILOT.md](../WINDOWS_SANDBOX_PILOT.md). Das Windows-Feature ist noch nicht
aktiviert (Freigabe/Neustart durch den Nutzer offen); die 24 gespeicherten Worker-Antworten
und die neuen Worker-Messungen bleiben ohne gesonderte Freigabe unausgeführt.

*Ursprünglicher Status:* Vorschlag, wartet auf Ihre Entscheidung. Es wurde nichts
installiert, keine Windows-Einstellung geändert und keine der 24 gespeicherten
Worker-Antworten ausgeführt.

Grundlage: eigene Diagnose (Claude) und die unabhängige Untersuchung von Codex
(`codex/sandbox-reviewer-v2-20261030`, [Bericht](../SANDBOX_INVESTIGATION_2026-10-30.md)).
Die Fakten der Codex-Untersuchung wurden nachgeprüft (Version, Fehlerbild, Dateihash,
Windows-Build, Feature-Zustände).

## 1. Was heute feststeht

| Punkt | Befund |
|---|---|
| Codex CLI | **0.166.0** (Desktop-Installation, von AIDO gewählt); daneben eine alte npm-Installation **0.164.0** |
| AIDO-Sandbox (Codex-Profil) | startet weiterhin nicht: „elevated Windows sandbox requires effective `:root` read access“. AIDO verweigert korrekt – kein Modellcode läuft |
| Workaround „`:root` lesbar machen“ | **ausgeschlossen**: Modellcode könnte dann alle Ihre Dateien lesen |
| Rechner | Windows 11 Pro 26200, i3-10100 (4 Kerne), 16 GB RAM, Hypervisor aktiv |
| Installiert | **nichts davon**: Windows Sandbox, Hyper-V-Verwaltung, WSL, Docker sind aus bzw. fehlen |

Ja – das gewünschte Verfahren ist möglich: Das lokale Modell liefert seine Änderungen als
Dateien (AIDO prüft Pfade und schreibt sie), die Antworten bleiben auf DevShare, und AIDO
führt Pytest automatisch **in einer getrennten Wegwerf-Umgebung ohne Netzwerk** aus. Der
Testcode sieht dort nur eine Kopie des Testprojekts, nicht DevShare, nicht Ihr Profil,
keine Zugangsdaten.

## 2. Vergleich in Kürze

Bewertung: ●●● gut · ●● mittel · ● schwach. Geschwindigkeiten sind Erwartungen, keine Messungen.

| Möglichkeit | Sicherheit | Einrichtung | Wartung | Tempo | Automatisierbar | Codex-Versionen egal? | Für AIDO-Worker wiederverwendbar |
|---|---|---|---|---|---|---|---|
| **Windows Sandbox** (Wegwerf-VM von Windows) | ●●● eigener Kernel, Netzwerk ganz aus, nur ausdrücklich eingebundene Ordner | ●●● ein Windows-Feature (Admin + Neustart) | ●●● keine eigene Windows-Kopie, kein Lizenzthema | ●● Start je Fall (Sekunden bis ~1 min) | ●● über `wsb`-Befehle; Rückgabeweg muss erprobt werden | ja | ●● gut für Tests ohne Internet; nur eine Sandbox gleichzeitig |
| **Eigene Hyper-V-VM** (Windows-Gast ohne Netzadapter) | ●●● eigener Kernel, kein Netzadapter | ● Hyper-V aktivieren, Windows im Gast installieren, Lizenz | ● Gast-Updates, Image pflegen | ●● nach Reset schnell, Reset dauert | ●●● PowerShell Direct ohne Netzwerk | ja | ●●● dauerhaft vorbereitete Werkzeuge, später parallel möglich |
| Codex-CLI-Sandbox (bisher) | ●●● wenn sie liefe | ●●● nichts zu tun | ● bricht mit CLI-Updates | ●●● sehr schnell | ●●● vorhanden | **nein** | ●●● – aber derzeit **nicht nutzbar** |
| Codex „unelevated“ / MXC | ● keine gesperrten Lesepfade bzw. Loopback-Lücke dokumentiert | ●● | ● | ●●● | ●● | nein | ungeeignet |
| WSL2 / Linux-VM | ●● nur mit sorgfältiger Härtung (Laufwerke, Interop, Netz) | ●● | ●● | ●●● | ●● | ja | ● Linux statt Windows – Windows-Pfadfälle (z. B. W-H2) nicht prüfbar |
| Docker / Container | ●● Windows-Container teilen sonst den Kernel | ● Docker Desktop + WSL2/Hyper-V | ● | ●●● | ●● | ja | ●● viel Ballast für diesen Zweck |
| Separater Offline-PC | ●●● physisch getrennt | ● Hardware nötig | ● | ●● | ● meist manuell | ja | ● |
| Cloud-Runner (z. B. GitHub Actions) | ●● gut isoliert, aber Code verlässt das Heimnetz | ●● | ●● | ●● | ●● | ja | ● Konto/Token-Fragen, nicht empfohlen |
| Ohne Isolation auf dem Host | – | – | – | – | – | – | **ausgeschlossen** |

Der Ollama-PC kommt für Testausführungen nicht in Frage (Modellcode gehört nicht auf den
Modellserver).

## 3. Empfehlung

**Windows Sandbox als neues, eigenes Test-Backend von AIDO** – mit einer engen,
festen Konfiguration und AIDOs Proben vor jeder Nutzung. Die Codex-Sandbox bleibt als
Backend erhalten; AIDO erkennt automatisch über `verify_sandbox`, falls eine künftige
Codex-Version wieder funktioniert.

Begründung:

1. **Gleich starke Grenze wie eine VM** (eigener Kernel), Netzwerk vollständig aus – damit
   ist auch DevShare (SMB) unerreichbar, ebenso 127.0.0.1 (AIDO) und das Internet.
2. **Immer frisch:** jede Sitzung beginnt leer, Reste eines Falls können den nächsten nicht
   beeinflussen; nichts muss zurückgesetzt oder gepflegt werden.
3. **Geringster Aufwand und keine Lizenzfrage** (nutzt Ihr installiertes Windows).
4. **Unabhängig von Codex-Updates.**
5. **Windows-Semantik bleibt erhalten** (wichtig für Pfadaufgaben).

Codex empfiehlt eine eigene Hyper-V-VM als belastbarste Dauerlösung und Windows Sandbox
als Pilot. Der Unterschied ist eine Abwägung, kein Sicherheitswiderspruch: Die VM bietet
dauerhaft vorbereitete Werkzeuge und Parallelbetrieb, kostet aber Einrichtung, Lizenz und
Pflege. Mein Vorschlag: mit Windows Sandbox beginnen; das Übergabeformat (Dateien rein,
begrenztes JSON-Ergebnis raus) so bauen, dass später eine VM dasselbe Protokoll nutzen kann.

### Vorgesehene Konfiguration (wird erst nach Ihrer Freigabe gebaut)

- Netzwerk, Zwischenablage, Audio/Video, Drucker, vGPU **aus**; geschützter Modus an.
- Eingebunden nur: ein **schreibgeschützter** Ordner mit dem Testfall (Fixture + Antwort +
  verdeckte Tests) und ein schreibgeschütztes Python 3.13 mit Pytest (offline); ein
  **leerer, eigener Ergebnisordner** je Fall. Nie: Repository, Benutzerprofil, DevShare.
- Tests laufen im Gast unter dem Gastkonto mit Zeitlimit; AIDO beendet die Sandbox danach
  immer. Ergebnis: eine begrenzte JSON-Datei, die AIDO als nicht vertrauenswürdig behandelt
  (Größenlimit, keine Links/Archive folgen).
- **Vor jeder Nutzung** AIDOs Proben in der Sandbox: Lesen außerhalb, Benutzerprofil,
  Zugangsdateien, Schreiben außerhalb, Internet, DNS, 127.0.0.1, **DevShare/SMB**, Kindprozess,
  Zeitlimit und „frischer Start löscht Reste“. Ein erfolgreicher Start allein zählt nicht.
- Danach zuerst die Referenzlösungen (Gegenprobe), dann die 24 gespeicherten Antworten,
  dann die neue Worker-Stufe – jeweils nur nach bestandenen Proben.

## 4. Ihre Entscheidungen

1. **Isolation:** (a) Windows Sandbox *(empfohlen)* · (b) eigene Hyper-V-VM · (c) auf eine
   funktionierende Codex-Version warten (Worker-Tests bleiben blockiert) · (d) separater PC.
2. Bei (a) oder (b): Darf ich nach Ihrer Aktivierung des Windows-Features (Administrator-
   PowerShell, Neustart – das machen Sie selbst) das AIDO-Backend und die Proben bauen?
3. Dürfen nach **bestandenen** Proben die 24 gespeicherten Worker-Antworten und danach die
   neuen Worker-Benchmarks (`qwen3-coder:30b`, `qwen3.8:27b`) ausgeführt werden?
4. Arbeitsspeicher für die Sandbox: Vorschlag höchstens 4 GB.
