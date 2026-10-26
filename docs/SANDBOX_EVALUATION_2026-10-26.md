# Windows-Isolation – Bewertung vom 26.10.2026 (Phase 0 der Ausbauphase 3)

**Status:** Empfehlung ausgesprochen, Installation vom Nutzer auf später verschoben. Es wurde
nichts installiert und keine Windows-Sicherheitseinstellung verändert. Die bestehende Isolation
bleibt aktiv; der Codex-Worker bleibt für isolierte Projekte gesperrt (in der GUI sichtbar).

## Rechner

Windows 11 Pro 26200, Intel i3-10100 (4 Kerne/8 Threads), 15,7 GB RAM, 175 GB frei. Hypervisor läuft
bereits (Speicher-Integrität/HVCI aktiv), Virtualisierung ist also nutzbar. WSL, Windows Sandbox
und Docker sind nicht installiert (`wsl --status`: nicht installiert; `WindowsSandbox.exe` fehlt).

## Ausgangslage

| Rolle / Schritt | Heute |
|---|---|
| Tests und Worker-Selbsttests | `codex sandbox` mit AIDO-Profil, durch 12 Proben belegt |
| Codex als Reviewer/Planer | ohne Shell-Werkzeug (kann nichts ausführen) |
| Codex als Worker | gesperrt: `codex exec` kann unter Windows keine eingeschränkten Leseprofile |
| Agenten-CLIs selbst | laufen mit den Rechten des Nutzers; nur ihre Werkzeuge sind beschränkt |

## Vergleich

| Option | Codex-Worker möglich? | CLI selbst isoliert? | Laufender Aufwand | Bewertung |
|---|---|---|---|---|
| **WSL2 mit eigener Distribution `aido-sandbox`** (keine Laufwerkseinbindung, keine Windows-Interop, Nutzer ohne sudo) | wahrscheinlich: unter Linux nutzt Codex Bubblewrap/Seccomp; muss mit den Proben belegt werden | ja, kein Zugriff auf Windows-Dateien und 127.0.0.1-Dienste (NAT) | gering, startet in Sekunden, bleibt bestehen | **empfohlen** |
| Windows Sandbox | nein (gleicher Codex-Fehler in Windows; Token und Netz müssten hinein) | nur für Einwegläufe | hoch: jedes Mal leer, keine Werkzeuge, eine Instanz, `wsb exec` ohne Ausgabe | nicht empfohlen |
| Docker Desktop | indirekt (braucht ohnehin WSL2) | ja, je Container | schwer: Dienst, RAM, Updates, Lizenzbedingungen | unnötig |
| Hyper-V-VM | ja | ja | sehr hoch (eigenes OS, Lizenz) | überdimensioniert |

## Empfehlung und Restrisiken

WSL2 mit eigener Distribution: Code-Austausch nur per Git-Bundle, Integration wie bisher unter
Windows mit unabhängigen Tests und Review. Restrisiken: Interop-Sperre ist Konfiguration, root in
der VM (Kernel-Exploit) könnte sie umgehen – daher Nutzer ohne root und Proben vor jedem Lauf; in der
VM liegt ein eigenes Codex-Token, das Codex' Linux-Sandbox vor den Agentenbefehlen verbergen muss
(Nachweis ausstehend; sonst bleibt der Codex-Worker gesperrt); die VM selbst braucht Internet für
die Codex-Anmeldung, die Agentenbefehle nicht.

## Nötige Schritte, wenn Sie zustimmen

1. Administrator-PowerShell: `wsl --install --no-distribution` (aktiviert „VM-Plattform“).
2. Windows neu starten; Claude-Sitzung danach mit `claude --continue` fortsetzen.
3. Ohne Admin (durch Claude): Distribution anlegen, `wsl.conf` sperren, Nutzer ohne sudo, Werkzeuge
   installieren, `.wslconfig` mit RAM-Grenze.
4. Einmal `codex login --device-auth` in der VM (Code im Browser eingeben).
5. Proben (Dateien, Schreiben, Netz, Token, Prozesse) – erst danach wird der Codex-Worker freigegeben.
