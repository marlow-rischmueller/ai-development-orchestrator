# Windows-Sandbox-Pilot – Live-Vorprüfung 31.10.2026

Branch `feat/windows-sandbox-pilot-20261030`, HEAD `c9cf7ef` (Code `bcdb728`, WSB6 APPROVED).
Nutzer hat das Feature `Containers-DisposableClientVM` aktiviert und neu gestartet.
Freigabe des Nutzers: ausschließlich echter Pilot mit synthetischen Fällen, 4 GB RAM.

## Ergebnis: Pilot nicht startbar – `wsb.exe` fehlt

| Prüfung (normaler Benutzer, nicht erhöht) | Ergebnis |
|---|---|
| Windows 11 Pro 25H2, Build 26200.9711 | – |
| `C:\Windows\System32\WindowsSandbox.exe` | **vorhanden**, Dateiversion 10.0.26100.9949 (Inbox-Version) |
| `C:\Windows\System32\wsb.exe` | fehlt |
| `%LOCALAPPDATA%\Microsoft\WindowsApps\wsb.exe` (App-Alias) | fehlt |
| `Get-AppxPackage *Sandbox*` (aktueller Benutzer) | kein Paket |
| `winget list --name Sandbox` | kein Paket |
| laufende Sandbox | keine |
| `.venv\Scripts\python.exe -m aido.sandbox.wsb_pilot check` | `windows_sandbox_exe: true`, `wsb_cli: null`, `available: false`, `tools_ready: true`, Exitcode 0 |

Das Backend verwendet nach Review WSB1 bewusst **nur** `wsb.exe` (Start liefert eine Id,
Stopp genau diese Id); einen Rückfall auf `WindowsSandbox.exe` gibt es nicht. Deshalb wurde
**keine** Sandbox gestartet, auch nicht von Hand (eine Standard-Sandbox ohne `.wsb` hätte
Netzwerk und Zwischenablage aktiv).

Nicht ausgeführt: `run`, keine gespeicherte Worker-Antwort, kein Ollama-Aufruf, keine
Installation, keine Änderung an Windows-Einstellungen.

Kleiner Befund: Der Hinweistext von `check` nennt bei fehlender CLI pauschal „Feature nicht
aktiviert“, obwohl hier das Feature aktiv und nur die CLI fehlt. Nur Textausgabe; keine
Auswirkung auf die Sicherheitslogik. Nicht geändert (kein Pilot-Code ohne Review).

## Nächster Schritt

Nutzerentscheidung, wie `wsb.exe` bereitgestellt wird (siehe Sitzungsbericht/Resume).
