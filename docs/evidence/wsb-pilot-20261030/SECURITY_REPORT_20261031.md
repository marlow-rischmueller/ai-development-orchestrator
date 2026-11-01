# Sicherheitsbericht Windows Sandbox (31.10.2026)

Für: Entscheidung über die Ausführung der 24 gespeicherten Worker-Antworten
(`PENDING_SANDBOX`). Grundlage: echter Pilot mit synthetischen Fällen,
[LIVE_RESULTS_20261031.md](LIVE_RESULTS_20261031.md). Codestand `0ba4b53`.

## Kurzantwort

**Heute noch nicht freigabereif – technisch ja, sobald zwei Bedingungen erfüllt sind.**

Die Abschottung selbst hat im echten Betrieb gehalten: kein Netzwerk, kein Zugriff auf
private Dateien, Zugangsdaten, AIDO-Daten, Repository oder DevShare, schreibgeschützte
Freigaben, frische VM je Lauf, zuverlässiges Stoppen bei Fehler, Zeitüberschreitung, Flut,
Abbruch und Strg+C. Für Code wie die 24 Worker-Antworten (von Modellen erzeugt, nicht gezielt
gegen AIDO gebaut) ist diese Grenze aus meiner Sicht **ausreichend**.

Vorher müssen erfüllt sein:

1. **Unabhängige Prüfung der vier sicherheitsrelevanten Korrekturen von heute**
   (`b170783`, `c4fd604`, `cedb961`, `0ba4b53`) durch das externe ChatGPT-Review
   **WSB7-EXT** ohne offenen hohen oder mittleren Befund. Die Codex-Freigabe WSB6 galt für
   `bcdb728` und deckt diese Änderungen nicht ab.
2. **Ausführungsanbindung für die 24 Antworten.** Der Pilot führt nur fest eingebaute
   synthetische Fälle aus. Für die echten Antworten fehlt noch ein Treiber (Antwort +
   Aufgabenvorlage → Projektkopie → Sandbox → Ergebnis in den Benchmark). Das ist neuer Code
   und braucht eigene Tests und ein eigenes Review. Erst danach ist die Ausführung möglich –
   und auch dann nur mit Ihrer ausdrücklichen Freigabe.

## Was live nachgewiesen ist

> **Korrektur 01.11.2026:** „keinen Netzwerkadapter“ beruhte am 31.10. nur auf der Abfrage
> **sichtbarer** Adapter. Mit `-IncludeHidden` zeigt der Gast vier versteckte Windows-
> Basisgeräte mit Status `Not Present` ([LIVE_DIAGNOSE_20261101.md](LIVE_DIAGNOSE_20261101.md)).
> Korrekte Aussage: „Keine nutzbaren oder unbekannten Netzwerkadapter nachgewiesen; vier exakt
> definierte, nicht vorhandene virtuelle Basisgeräte akzeptiert.“

| Schutzziel | Nachweis (live) |
|---|---|
| Kein Netzwerk | Gast hat **keinen** Netzwerkadapter; DNS, Internet (TCP 443/53), Router, Host-SMB (445) und ein Host-Canary-Listener sind aus dem Gast und aus einem Kindprozess blockiert; der Listener zählte 0 Verbindungen; dieselben Ziele sind vom Host aus erreichbar (Gegenprobe) |
| Private Host-Dateien | Zwei Canary-Dateien mit Zufallsnamen/-inhalt (Pilot-Wurzel, Profil) im Gast unsichtbar; Profil, Dokumente, AIDO-Datenordner, `.codex\auth.json`, `.claude\.credentials.json`, Repository unsichtbar; Hash der Canaries unverändert |
| DevShare | `Z:\` im Gast nicht vorhanden; kein Netzwerkadapter; `192.168.178.41` ist kein Probenziel (kein Paketmitschnitt) |
| Eingeschränkte Freigaben | Genau drei Ordner; Schreiben in Eingabe und Werkzeuge → `PermissionError`; Hashes von Eingabe, Projektquelle und Werkzeugordner vor/nach jedem Lauf gleich; nur der leere Ergebnisordner ist beschreibbar |
| vGPU | aus (keine Grafikkarte im Gast) – erst nach Korrektur `cedb961` (siehe unten) |
| Frische Umgebung | Marker des vorigen Laufs fehlen (`fresh`) |
| Fehler/Zeitlimits | Testfehler korrekt; Gast-Zeitlimit (Prozessbaum beendet); Host-Wachhund stoppt einen hängenden Gast; 50 MB Ausgabeflut → Stopp; gefälschtes Ergebnis mit falscher Lauf-Id abgelehnt |
| Sichere Beendigung | Jeder der 13 Pilot-Starts und 3 Diagnose-Starts endete mit verifiziertem Stopp; Abbruch und Strg+C stoppen zuerst und melden dann; danach `wsb list` leer, `tasklist` nur mit residentem Broker |
| Ressourcen | 4 GB Gast-RAM (gemessen 4094 MB), Host behielt ≥ 9,3 GB frei |

## Was der Pilot gefunden und korrigiert hat

1. **vGPU war trotz Konfiguration an (hoch).** Das Element hieß `<VGpu>`; Windows Sandbox
   erwartet `<vGPU>` und ignoriert Unbekanntes kommentarlos. Der Gast sah die
   Host-Grafikkarte (`Intel(R) UHD Graphics 630`) – größere Angriffsfläche über den
   Grafiktreiber des Hosts. Korrigiert; die Konfigurationsprüfung akzeptiert jetzt nur noch
   exakt geschriebene Elemente, und der Pilot gilt nur als bestanden, wenn im Gast keine
   Hardware-Grafikkarte erscheint. Die sechs vorherigen Code-Reviews hatten das nicht
   erkannt – ein Beleg dafür, dass Live-Prüfungen nötig sind.
2. **Gast-Runner startete nie.** `LogonCommand` wird bei `wsb start` ohne Anmeldung nicht
   ausgeführt. Jetzt startet der Host den fest vorgegebenen Runner per `wsb exec` gezielt in
   der eigenen Sandbox-Id (als SYSTEM im Gast, ohne Fenster und ohne RDP-Sitzung).
3. **Start dauerhaft verweigert.** Der Hintergrunddienst der neuen Sandbox-App galt als
   „laufende Sandbox“. Korrigiert; Fenster-/Sitzungsprozesse und `wsb list` werden weiter
   geprüft.
4. **Werkzeug-Integritätsprüfung schlug an** (Bytecode-Caches aus einem früheren
   Host-Selbsttest). Die Prüfung hat korrekt blockiert; die Caches wurden entfernt, der
   Digest entspricht wieder genau dem Manifest.

## Verbleibende Risiken

| Risiko | Bewertung für die 24 Antworten |
|---|---|
| **Ergebnis fälschbar** (`forged-valid`): Testcode kann ein gültiges „passed“ schreiben | Bekannte Grenze. Betrifft die **Aussagekraft** der Messung, nicht die Sicherheit des Hosts. Empfehlung: Antworten vor dem Lauf automatisch auf Zugriffe auf `C:\aido\out`, `result.json`, `done`, `job.json` durchsuchen und Treffer gesondert ausweisen; Ergebnisse bleiben Evidenz |
| Gast läuft als SYSTEM | Nur innerhalb der Wegwerf-VM; die Grenze ist die VM |
| Plattenfüllung über den Ergebnisordner zwischen zwei Prüfungen (2 s) | Begrenzt, nicht verhindert; live 50 MB vor dem Stopp; Host hat ~179 GB frei |
| Lücke in Hypervisor/Windows Sandbox | Restrisiko jeder VM-Lösung; Windows aktuell halten |
| Andere Prozesse desselben Windows-Benutzers | gelten als vertrauenswürdig (Vertrauensgrenze §5.9 der Pilotdoku) |
| Änderung durch ein späteres App-Update (Ausgabeformat, Elementnamen) | Parser und Audit sind streng; Abweichungen führen zum Abbruch, nicht zu einem schwächeren Lauf. Vor jeder Ausführungsserie `check` und `pass-probes` erneut laufen lassen |
| Zwischenablage/Drucker/Audio | per Konfiguration aus; ohne RDP-Sitzung gibt es keinen Kanal dafür; nicht aktiv getestet |

## Empfehlung

1. Externes Review **WSB7-EXT** durchführen (Paket liegt bereit).
2. Danach den Ausführungstreiber für die 24 Antworten bauen, offline testen und ebenfalls
   extern prüfen lassen.
3. Vor der Ausführungsserie: `check` und `run --cases pass-probes`; dann Ausführung nur nach
   Ihrer ausdrücklichen Freigabe, einzeln nacheinander, 4 GB, ohne Netzwerk.
4. Langfristig für AIDO-Dauerbetrieb weiterhin eine eigene Hyper-V-VM mit
   fälschungssicherem Rückkanal erwägen (Pilotdoku §7).
