# Worker-Tests: Sandbox-Untersuchung vom 30.10.2026

Status: technische Empfehlung, **keine Entscheidung oder Aktivierung eines neuen Backends**.
Basis: `ee0f7c26b25a27413a0b48a82a4e7643e27c2ad2`.
Die 24 gespeicherten Worker-Antworten bleiben ungetestet; es wurde keine davon ausgeführt.

## 1. Lokal nachgewiesen

- PowerShell findet zuerst
  `C:\Users\Darts\AppData\Local\Programs\OpenAI\Codex\bin\codex.exe`:
  **codex-cli 0.166.0**. Auch AIDOs `resolve_command("codex")` wählt diese Datei.
- Zusätzlich liegt unter `AppData\Roaming\npm\node_modules\@openai\codex` eine
  Paketinstallation mit `package.json`-Version **0.164.0**. Diese wird hier nicht gewählt;
  eine andere PATH-Reihenfolge in einem anderen AIDO-Prozess bleibt möglich.
- Die gespeicherte Codex-Auswahl ist `sandbox_mode="workspace-write"` und
  `[windows] sandbox="elevated"`. AIDO ersetzt für Testprozesse die Berechtigungen durch
  sein eigenes Profil `aido_isolated_v1`; es erbt nicht einfach das Sitzungsprofil.
- Mit **unverändertem** `CodexSandbox.wrap` aus der Basis und ausschließlich
  `python -c "print('AIDO_SAFE_LAUNCH_ONLY')"` endet 0.166.0 mit Exit 1:
  ``windows sandbox failed: elevated Windows sandbox requires effective `:root` read access``.
  Der Marker erscheint nicht. Der bisherige Fehler besteht also weiterhin.
- Dieselbe Diagnose innerhalb der äußeren Codex-Sitzungssandbox scheitert schon früher mit
  `Could not find home directory`. Erst die genehmigte Diagnose außerhalb dieser äußeren
  Sandbox zeigt den eigentlichen AIDO-Fehler. **Der Payload wurde dabei weiterhin durch das
  enge AIDO-Profil angefordert**, nicht ohne Isolation gestartet.
- Systemabfragen: Windows 11 Pro, Build **26200.9711**, 16,88 GB RAM (15,72 GiB),
  Intel i3-10100; `HypervisorPresent=true`. Die CPU-CIM-Felder für Firmwarevirtualisierung
  und SLAT melden gleichzeitig `false`; daraus lässt sich bei laufendem Hypervisor keine
  belastbare Aussage über die Aktivierbarkeit weiterer Features ableiten.
- `WindowsSandbox.exe`, `wsb.exe`, Docker und die geprüften Drittanbieter-VM-CLIs sind nicht
  auf PATH; die geprüften Dienste `vmms`, `vmcompute`, `WslService`, `LxssManager` wurden
  nicht gefunden. `wsl.exe` existiert als Systemprogramm, `wsl --status` meldet aber
  „Windows-Subsystem für Linux ist nicht installiert“. Kein Beleg für eine nutzbare VM.

Reproduktion: [Diagnoseskript](evidence/sandbox-20261030/diagnose.py), ausgeführt mit der
vorhandenen `.venv\Scripts\python.exe`, `PYTHONPATH=src`, im eigenen Worktree. Das Skript
speichert lokal `tmp/sandbox-diagnosis/result.json`. Es liest keine Zugangsdaten, ruft kein
Modell auf und startet keine Installation. Ein erneuter Aufruf schreibt nur Diagnosedaten.

Die Startverweigerung ist **kein bestandener Isolationstest**: Aktuell wurden keine
Datei-, Netzwerk- oder Kindprozessgarantien dieses Backends nachgewiesen. AIDOs vollständige
`verify_sandbox`-Proben wurden nicht wiederholt, weil bereits der Start scheitert.

## 2. Berechtigungsprofile auseinanderhalten

| Profil / Umgebung | Lesen | Schreiben | Netzwerk | Einordnung |
|---|---|---|---|---|
| Diese direkte Codex-Sitzung | Laut Sitzungsprofil `:root` lesbar | Projekt und temporäre Wurzeln, zusätzliche geschützte Unterordner | eingeschränkt | Entwicklungsumgebung; kein Nachweis für sichere Worker-Tests |
| AIDO `aido_isolated_v1` | `:minimal`, Checkout, Python/venv und konfigurierte Runtime-Wurzeln | nur Checkout | explizit `enabled=false`, einschließlich Host-Loopback als Prüfziel | gewünschte Schutzgrenze; Start mit 0.166.0 verweigert |
| Codex-Standard `:workspace` / workspace-write | Kein Ersatz für AIDOs eingeschränkte Lese-Allowlist | Arbeitsbereich | abhängig von Profil/Backend | kein geeigneter Workaround durch Profilwechsel |
| `danger-full-access` / Hostrunner | Rechte des Benutzers | Rechte des Benutzers | Hostzugang | für gespeicherten Modellcode ausgeschlossen |

Ein `:root`-Lesegrant würde AIDOs Datenschutzgrenze aufheben. Einzelne Deny-Regeln sind kein
gleichwertiger Ersatz für die Allowlist. Keine solchen Grants wurden hinzugefügt. Die
historischen 0.165-Experimente in `docs/ollama/IMPLEMENTATION_STATUS.md` bleiben historische
Befunde; sie wurden nicht als heutiger Testnachweis übernommen.

Die aktuelle [offizielle OpenAI-Dokumentation](https://learn.chatgpt.com/docs/windows/windows-sandbox)
unterscheidet MXC, elevated und unelevated. MXC ist Prozessisolation, keine vollständige VM.
Elevated benötigt vorbereitete lokale Sicherheitsmechanismen; unelevated bietet schwächere
Netzwerkisolation und keine gesperrten Lesepfade. Die Dokumentation nennt außerdem
Host-Loopback als MXC-Kompatibilitätsgrenze. Das reicht für AIDOs Schutzbedarf nicht als
Zusicherung: Netzwerk und eingeschränktes Lesen müssten unter dem **exakten AIDO-Profil**
erneut positiv und negativ geprüft werden. MXC wurde hier nicht umgestellt oder getestet;
die Buildnummer allein ist kein Verfügbarkeitsnachweis.

## 3. Technisch sinnvolle Alternativen

Alle Geschwindigkeitsangaben sind qualitative Erwartungen, **keine Messwerte**.
„Sicher“ setzt jeweils die beschriebene Konfiguration und bestandene Proben voraus;
Hypervisor-/Kernel-Sicherheitslücken bleiben ein Restrisiko.

| Möglichkeit | Garantien und Host-/Freigaberisiko | Automatisierung / Aufwand | Geschwindigkeit / Wartbarkeit | Windows-Voraussetzungen hier |
|---|---|---|---|---|
| Bestehendes Codex-Profil nach künftigem kompatiblem Fix | Sehr kleine Datei-Allowlist + Netzsperre wären passend; aktuell nicht ausführbar | bestehender Adapter, geringster Integrationsaufwand; Versionswechsel neu prüfen | erwartbar schnell; starke CLI-Abhängigkeit | 0.166.0 vorhanden, Fehler nachgewiesen |
| Codex MXC mit unverändert engem Profil | Nur Kandidat; Hostkernel und dokumentierte Loopback-Grenze; keine nachgewiesene Abschirmung von AIDO/LAN | mittlerer Prüfaufwand, keine automatische Backendauswahl zulassen | erwartbar schnell; abhängig von Windows-Rollout | Build passt zur dokumentierten Generation, konkrete Fähigkeit unbekannt |
| **Dedizierte Windows-VM ohne Netzadapter** | Eigener Gastkernel; keine Hostlaufwerke, Zwischenablage, Geräte-/Laufwerksumleitung, Tokens oder Shares. Host-LAN durch fehlende NIC unerreichbar | initial hoch; danach gut automatisierbar mit frischem Klon je Fall und Controller außerhalb des Gasts | Start/Reset langsamer als Prozesse; vorbereitetes Image vermeidet Paketinstallation je Fall; OS/Image müssen gepflegt werden | Pro und laufender Hypervisor vorhanden; Hyper-V-Verwaltung nicht nachgewiesen, Aktivierung separat entscheiden; Gastlizenz klären |
| Windows Sandbox mit gehärteter `.wsb` | Wegwerf-VM, Netz explizit aus; nur minimale Eingabe read-only. Jede beschreibbare Hostfreigabe erweitert die Angriffsfläche | für einen Batch brauchbar, `LogonCommand` automatisiert Start; belastbare Ergebnisrückgabe und Abbruch müssen entwickelt/geprüft werden | Start plus Offline-Pythonbereitstellung je Sitzung; Windows-Imagepflege geringer | unterstützte Pro-Edition vorhanden, nutzbare Installation nicht gefunden; Aktivierung separat entscheiden |
| Dedizierte Linux-VM, optional Container im Gast | Eigener Kernel, NIC aus, keine Hostmounts; dieselbe Trennung wie oben. Linux-Ergebnis ersetzt keinen Windows-Kompatibilitätstest | hoch beim ersten Image, danach gut skriptbar; keine Windows-Gastlizenz | kleiner Gast erwartbar sparsamer; reproduzierbare Images nötig | Hypervisor/VM-System separat freigeben, keines installiert |
| Dedizierte WSL2-Distribution | Standard mit Laufwerkszugriff/Interop/Netz genügt nicht. Auch ohne Automount sind Hostkommunikation, Root und gemeinsame WSL-Umgebung gesondert zu begrenzen | mittelhoch; strikte Distro-, Mount-, Interop- und Netzprüfung; keine Freigabe aus NAT allein ableiten | schnell und bequem; zusätzliche Windows-/WSL-Konfigurationsabhängigkeit | nicht installiert; kein automatischer nächster Schritt |
| Hyper-V-isolierte Windows-Container / Container in dedizierter VM | Eigener Utility-VM-Kernel möglich; keine Volumes, Docker-Socket, Geräte oder Hostnetz. Prozesscontainer allein teilen den Kernel | hoher Engine-/Imageaufwand für 24 Fälle | schnelle Klone nach Imageaufbau, erhebliche Wartungs-/Versionslast | Engine und passende Features nicht vorhanden/nachgewiesen |
| Separater Testrechner offline | Starke physische Trennung vom Arbeits-PC; keine Firmen-/Heimnetzverbindung oder Shares; Austauschmedien bleiben Angriffspfad | manueller Pilot leicht, dauerhafte Automatisierung aufwendiger | abhängig von Hardware, eigener Pflegebedarf | Verfügbarkeit unbekannt; ohne Neuinstallation am Arbeits-PC denkbar |

Ein eigener Worktree, venv, Benutzerkonto, statische Codeprüfung oder nur ein Timeout ist
allein keine geeignete Ausführungsisolation. Insbesondere verhindert ein venv weder
Dateizugriff noch Netzwerkzugriff. Statische Prüfung kann die Auswahl vorbereiten, ersetzt
aber keine objektiven Pytest-Ergebnisse.

Microsoft dokumentiert die VM-Grenze und unterstützten Editionen für
[Windows Sandbox](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/).
Ihre [Konfiguration](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file)
schaltet Netzwerk und Zwischenablage standardmäßig ein; beschreibbare Mappings wirken auf
den Host. Eine Pilotkonfiguration müsste Netzwerk, Zwischenablage, Audio/Video, Drucker
und vGPU ausschalten, Protected Client prüfen und ausschließlich einen minimalen read-only
Eingabeordner abbilden. Darin liegen nur exportierte Fälle und Offline-Werkzeuge, niemals
das Repository, Benutzerprofil oder ein Netzlaufwerk. Code wird zunächst auf die Gastdisk kopiert.

[Hyper-V-Installation](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/Install-Hyper-V),
[VM-Checkpoints](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/checkpoints?tabs=hyper-v-manager)
und [Integrationsdienste](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/integration-services)
begründen die VM-Option. Ein Checkpoint ist ein Wiederherstellungsmechanismus, keine
Netzwerk- oder Dateischutzregel. Wiederverwendung einer kompromittierten Sitzung zwischen
Fällen würde die Messungen kontaminieren.

[WSL-Netzwerkdokumentation](https://learn.microsoft.com/en-us/windows/wsl/networking)
beschreibt insbesondere Hostkommunikation und Mirrored-Mode-Loopback.
[Container-Isolationsmodi](https://learn.microsoft.com/en-us/virtualization/windowscontainers/manage-containers/hyperv-container)
unterscheiden ausdrücklich gemeinsamen Kernel und Hyper-V-Isolation. Daher wird die ältere
WSL-Empfehlung vom 26.10. hier für **unvertrauenswürdige Offline-Tests** enger gefasst.

## 4. Bevorzugte Lösung und Übergabeformat

**Empfehlung: Dateien/Patches aufbewahren und die Tests in einer dedizierten, offline
betriebenen Windows-VM ausführen.** Für wiederholbare Benchmark-Batches ist ein
zurücksetzbares vorbereitetes Image mit Python 3.13 und festgelegten Offline-Abhängigkeiten
die belastbarste Variante. Windows Sandbox ist eine sinnvolle einfachere Pilotoption für
diese 24 Fälle, wenn der Nutzer sie bevorzugt; die Codex-Startbeschränkung wäre dort
unerheblich, weil direkt Pytest im Gast läuft und kein Codex/Login benötigt wird.

Vorgeschlagener Ablauf, noch nicht implementiert:

1. Controller friert Aufgaben-ID, Aufgaben-/Fixture-Hash, Antwort-Hash, Basis-SHA und
   zugelassenen Testbefehl ein. Antworten sind ausschließlich Daten; kein Import, kein
   `pip install` aus Modellangaben und kein Test auf dem Host.
2. Dateioperationen validieren Pfade/Größen. Patch vorzugsweise erst im Gast anwenden;
   kein Modell-Archiv unkontrolliert auf dem Host entpacken. Aktuelle Protokollvalidierung
   weiterverwenden; keine Hooks oder Projektbefehle zur Vorbereitung ausführen.
3. Sauberen Gast je Fall erzeugen, Eingabe und gepinnte Python-/Pytest-Werkzeuge offline
   bereitstellen. NIC fehlt, kein Host-/LAN-Share, keine Anmeldedaten; Test läuft als
   unprivilegierter Gastnutzer mit Zeit-, Speicher- und Ausgabelimits.
4. Kontrollierte Tests inklusive versteckter Tests im Gast ausführen; interner Gast-Loopback
   darf funktionieren, solange Host/LAN unerreichbar bleiben. Controller erzwingt Abbruch
   und Gastverwerfung auch bei Kindprozessen, Hängern oder fehlender Rückmeldung.
5. Nur begrenzte Text-/JSON-Ergebnisse exportieren. Für WSB ist der Rückkanal ein offener
   Entwurfspunkt: kein bequemes breites Schreibmapping einführen. Bei einer VM möglichst
   Ergebnisdatenträger/Controllerkanal getrennt nutzen, keine Gastdisk ungeprüft auf dem Host
   mounten. Ausgabe bleibt untrusted: Links/Archive/Pfade nicht verfolgen oder ausführen.
6. Zuordnung zu Hashes, Image-/Python-/Pytest-Version und Testbefehl im Controller speichern.
   Fehlende/kaputte Resultate sind Infrastrukturfehler, kein Modellfehlschlag.

**Vor jeder Modellcode-Ausführung**: harmlose positive/negative Proben für Gastschreiben,
Hostdatei-/Benutzerprofilzugriff, Kindprozesse, Host-Loopback, Internet/DNS, LAN/SMB sowie
Timeout/Reset und Ergebnistransport. Für Netzwerkproben einen kontrollierten Canary-Endpunkt
verwenden, keine privaten Freigaben durchsuchen. Ohne NIC müssen Verbindungsversuche
scheitern; ein bloß nicht antwortender Zielserver beweist keine Sperre. Snapshot-Reset muss
einen absichtlich im vorherigen Fall erzeugten Canary entfernen.

Auch die Integrität der Bewertung ist separat zu prüfen: im selben Python-Prozess laufender
Modellcode kann Testausgaben beeinflussen. Die bestehende stdout-Zusammenfassung ist kein
kryptographischer Beweis. Feste Testsets, unabhängige Ergebniszuordnung und Review bleiben nötig.

Offen für den Nutzer: VM versus Windows-Sandbox-Pilot, Ressourcen/Gastlizenz und späteres
Ergebnisprotokoll. Keine Sicherheits-/Firewalländerung, Installation, Produktdatenänderung
oder neue Modellmessung wurde vorgenommen. Bis zur Entscheidung und bestandenen Proben
bleibt die Ausführung der gespeicherten Antworten gesperrt.
